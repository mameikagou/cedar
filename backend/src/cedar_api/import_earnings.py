"""从已发布的数据湖对象导入财报，或只读导出前端样本。"""

import argparse
import asyncio
import json
import logging
import math
import os
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from itertools import chain
from pathlib import Path

import psycopg
import pyarrow as pa
import pyarrow.compute as pc
from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from cedar_api.config import database_url, runtime_value
from cedar_api.earnings import (
    EARNINGS_SCHEMA_STATEMENTS,
    PRICE_ADJUSTMENT_BASIS,
    EarningsDataError,
    EarningsService,
    Reaction,
    ResponseModel,
    build_chains,
    build_detail,
    build_overview,
    find_group,
    normalize_symbol,
    read_details,
)
from cedar_api.lake_reader import (
    LakeDataError,
    LakeVersion,
    open_verified_parquet,
    resolve_dataset_version,
)

EARNINGS_LOCK_KEY = 0x434544415245
IMPORTER_VERSION = 1
MEMBERS = "us_equity.sector_membership"
LEDGER = "us_equity.earnings_display_ledger"
REACTIONS = "us_equity.earnings_reactions"
SEGMENTS = "us_equity.longbridge_segments"
CONSENSUS = "us_equity.longbridge_consensus"
DAILY = "us_equity.daily_1d_consolidated"
ETF = "us_equity.etf_daily_1d"
CONTRACTS = {
    MEMBERS: 1,
    LEDGER: 1,
    REACTIONS: 1,
    SEGMENTS: 1,
    CONSENSUS: 1,
    DAILY: 1,
    ETF: 9,
}
PRICE_COLUMNS = (
    "symbol",
    "session_date",
    "open",
    "high",
    "low",
    "close",
    "provider_adj_close",
    "volume",
)
COLUMNS = {
    MEMBERS: ("group_type", "group_name", "segment", "symbol", "display_name", "known_at"),
    LEDGER: (
        "symbol",
        "cik",
        "period_kind",
        "period_start",
        "period_end",
        "fiscal_year",
        "fiscal_period",
        "metric",
        "value",
        "unit",
        "taxonomy",
        "derivation",
        "status",
        "components_json",
        "accession",
        "tag",
        "form",
        "filed_date",
        "known_at",
        "source_provider",
    ),
    REACTIONS: tuple(Reaction.model_fields),
    SEGMENTS: (
        "symbol",
        "period_end",
        "fiscal_year",
        "fiscal_period",
        "category",
        "segment_id",
        "segment_name",
        "value",
        "currency",
        "status",
        "known_at",
    ),
    CONSENSUS: (
        "symbol",
        "fiscal_year",
        "fiscal_period",
        "metric",
        "estimate",
        "actual",
        "is_released",
        "currency",
        "known_at",
    ),
    DAILY: PRICE_COLUMNS,
    ETF: PRICE_COLUMNS,
}


def resolve_versions() -> dict[str, LakeVersion]:
    reader_dsn = runtime_value("CEDAR_LAKE_READER_DATABASE_URL")
    if not reader_dsn:
        raise EarningsDataError("数据湖只读入口尚未配置。")
    return {
        key: resolve_dataset_version(reader_dsn, key, (contract,))
        for key, contract in CONTRACTS.items()
    }


def read_rows(
    version: LakeVersion,
    columns: tuple[str, ...],
    symbols: set[str] | None = None,
    since: date | None = None,
) -> Iterator[dict]:
    root = Path(runtime_value("CEDAR_LAKE_ROOT") or "/srv/qrant-data/datasets")
    targets = pa.array(sorted(symbols)) if symbols else None
    for obj in version.objects:
        with open_verified_parquet(root, obj, columns, target_symbols=symbols) as parquet:
            if parquet is None:
                continue
            for batch in parquet.iter_batches(columns=list(columns)):
                if since is not None:
                    batch = batch.filter(pc.greater_equal(batch["session_date"], since))
                if targets is not None:
                    batch = batch.filter(pc.is_in(batch["symbol"], value_set=targets))
                for index, field in enumerate(batch.schema):
                    # 复权收盘价只有源值为 null 时才能回退，非有限值交给价格校验拒绝。
                    if field.name != "provider_adj_close" and pa.types.is_floating(field.type):
                        values = batch.column(index)
                        batch = batch.set_column(
                            index, field, pc.if_else(pc.is_finite(values), values, None)
                        )
                yield from batch.to_pylist()


def recent_periods(rows: Iterable[dict], limit: int, *, keep_annual: bool = False) -> list[dict]:
    periods = defaultdict(set)
    annual = {}
    selected = []
    for row in rows:
        symbol, end = row["symbol"], row["period_end"]
        periods[symbol].add(end)
        if keep_annual and row["period_kind"] == "annual":
            annual[symbol] = max(end, annual.get(symbol, end))
        selected.append(row)
    dates = {symbol: set(sorted(ends, reverse=True)[:limit]) for symbol, ends in periods.items()}
    for symbol, end in annual.items():
        dates[symbol].add(end)
    return [row for row in selected if row["period_end"] in dates[row["symbol"]]]


def ledger_rows(rows: Iterable[dict]) -> list[dict]:
    ledger = recent_periods(rows, 12, keep_annual=True)
    for row in ledger:
        if row["components_json"] is not None:
            try:
                components = json.loads(row["components_json"])
                json.dumps(components, allow_nan=False)
            except (ValueError, TypeError):
                raise EarningsDataError("财报指标 components_json 不是合法 JSON。") from None
            row["components_json"] = components
    return ledger


def latest_rows(rows: Iterable[dict], keys: tuple[str, ...]) -> list[dict]:
    latest = {}
    for row in rows:
        key = tuple(row[name] for name in keys)
        if key not in latest or row["known_at"] > latest[key]["known_at"]:
            latest[key] = row
    return list(latest.values())


def adjusted_prices(prices: Iterable[dict]) -> list[dict]:
    result = []
    for row in prices:
        adjusted = row.copy()
        close = row["close"]
        adj_close = adjusted.pop("provider_adj_close")
        if adj_close is None:
            adj_close = close
        for price in (close, adj_close, row["open"], row["high"], row["low"]):
            if price is None or not math.isfinite(price) or price <= 0:
                raise EarningsDataError("日线价格无效。")
        ratio = adj_close / close
        for field in ("open", "high", "low"):
            # 收在最高或最低价时，避免浮点乘除误差使收盘价越界。
            price = adj_close if row[field] == close else row[field] * ratio
            if not math.isfinite(price) or price <= 0:
                raise EarningsDataError("日线价格无效。")
            adjusted[field] = price
        adjusted["close"] = adj_close
        if adjusted["high"] < max(adjusted["open"], adj_close) or adjusted["low"] > min(
            adjusted["open"], adj_close
        ):
            raise EarningsDataError("日线高低价范围无效。")
        volume = row["volume"]
        if volume is None or not math.isfinite(volume) or volume < 0:
            raise EarningsDataError("日线成交量无效。")
        adjusted["adjustment_basis"] = PRICE_ADJUSTMENT_BASIS
        result.append(adjusted)
    return result


def build_payload(
    versions: dict[str, LakeVersion],
    members: list[dict],
    lookback_days: int = 420,
) -> dict[str, list[dict]]:
    targets = {row["symbol"] for row in members}
    if not targets or lookback_days <= 0:
        raise EarningsDataError("导入股票集合或行情日期范围为空。")
    # 以已发布的行情版本为基准，同一版本在不同日期重建时窗口一致。
    since = versions[DAILY].published_at.date() - timedelta(days=lookback_days - 1)

    def rows(key: str) -> Iterator[dict]:
        codes = {"QQQ"} if key == ETF else targets
        start = since if key in (DAILY, ETF) else None
        return read_rows(versions[key], COLUMNS[key], codes, start)

    segments = latest_rows(rows(SEGMENTS), ("symbol", "period_end", "category", "segment_id"))
    consensus = latest_rows(
        (row for row in rows(CONSENSUS) if row["fiscal_year"] is not None and row["fiscal_period"]),
        ("symbol", "fiscal_year", "fiscal_period", "metric"),
    )
    return {
        "earnings_sector_membership": members,
        "earnings_ledger_rows": ledger_rows(rows(LEDGER)),
        "earnings_reactions": list(rows(REACTIONS)),
        "earnings_segments": recent_periods(segments, 8),
        "earnings_consensus": consensus,
        "earnings_us_daily": adjusted_prices(chain(rows(DAILY), rows(ETF))),
    }


def provenance(versions: dict[str, LakeVersion], now: datetime) -> list[dict]:
    return [
        dict(
            dataset_key=key,
            source_version=version.version_id,
            source_hash=version.content_hash,
            source_published_at=version.published_at,
            row_count=version.row_count,
            fetched_at=now,
            checked_at=now,
            importer_version=IMPORTER_VERSION,
        )
        for key, version in versions.items()
    ]


def persist_earnings(
    connection: psycopg.Connection, versions: dict[str, LakeVersion], payload: dict[str, list[dict]]
) -> None:
    tables = {**payload, "earnings_sync": provenance(versions, datetime.now(UTC))}
    with connection.transaction(), connection.cursor() as cursor:
        for table, rows in tables.items():
            name = sql.Identifier(table)
            cursor.execute(sql.SQL("DELETE FROM {}").format(name))
            if not rows:
                continue
            fields = tuple(rows[0])
            columns = sql.SQL(", ").join(map(sql.Identifier, fields))
            with cursor.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(name, columns)) as copy:
                for row in rows:
                    values = [row[field] for field in fields]
                    if table == "earnings_ledger_rows" and row["components_json"] is not None:
                        values[fields.index("components_json")] = Jsonb(row["components_json"])
                    copy.write_row(values)


def sync_earnings(
    *, force: bool = False, symbols: tuple[str, ...] | None = None, lookback_days: int = 420
) -> dict:
    if symbols is not None and not os.environ.get("CEDAR_DATABASE_URL"):
        raise EarningsDataError("子集导入会替换全部财报，请在进程环境中指定 CEDAR_DATABASE_URL。")
    dsn = database_url()
    if not dsn:
        raise EarningsDataError("财报数据库尚未配置。")
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as connection:
        if connection.execute("SELECT current_database()").fetchone()[0] != "cedar":
            raise EarningsDataError("目标不是 Cedar 数据库，拒绝写入。")
        if not connection.execute(
            "SELECT pg_try_advisory_lock(%s)", (EARNINGS_LOCK_KEY,)
        ).fetchone()[0]:
            return {"status": "busy"}
        with connection.transaction():
            for statement in EARNINGS_SCHEMA_STATEMENTS:
                connection.execute(statement)
        versions = resolve_versions()
        if not force and symbols is None:
            existing = connection.execute(
                "SELECT dataset_key, source_version, source_hash, importer_version "
                "FROM earnings_sync"
            ).fetchall()
            expected = [
                (key, version.version_id, version.content_hash, IMPORTER_VERSION)
                for key, version in versions.items()
            ]
            # 调试导入只含部分成员，下次全量同步必须恢复完整快照。
            if (
                sorted(existing) == sorted(expected)
                and connection.execute(
                    "SELECT count(*) FROM earnings_sector_membership"
                ).fetchone()[0]
                == versions[MEMBERS].row_count
            ):
                connection.execute("UPDATE earnings_sync SET checked_at = now()")
                return {"status": "unchanged"}
        requested = None if symbols is None else {normalize_symbol(code) for code in symbols}
        members = list(read_rows(versions[MEMBERS], COLUMNS[MEMBERS], requested))
        payload = build_payload(versions, members, lookback_days)
        persist_earnings(connection, versions, payload)
        return {"status": "imported", "rows": {table: len(rows) for table, rows in payload.items()}}


async def fixtures_from_database(symbols: tuple[str, ...]):
    dsn = database_url()
    if not dsn:
        raise EarningsDataError("财报数据库尚未配置。")
    async with AsyncConnectionPool(dsn, min_size=1, max_size=1, open=False) as pool:
        async with EarningsService(pool).snapshot() as (cursor, chains, members):
            group = find_group(chains, "peer_chain", "ai_compute_chain")
            payload = await read_details(cursor, members, [*group.symbols, *symbols])
            return chains, group, payload


def export_fixtures(directory: Path, symbols: tuple[str, ...], from_lake_only: bool) -> int:
    if from_lake_only:
        versions = resolve_versions()
        members = list(read_rows(versions[MEMBERS], COLUMNS[MEMBERS]))
        published_at = max(version.published_at for version in versions.values())
        chains = build_chains(provenance(versions, published_at), members, published_at)
        group = find_group(chains, "peer_chain", "ai_compute_chain")
        targets = set(group.symbols).union(symbols)
        payload = build_payload(versions, [row for row in members if row["symbol"] in targets])
    else:
        chains, group, payload = asyncio.run(fixtures_from_database(symbols))
    overview = build_overview(
        chains.sync,
        group,
        payload["earnings_sector_membership"],
        payload["earnings_ledger_rows"],
        payload["earnings_reactions"],
    )
    fixtures: dict[str, ResponseModel] = {"chains": chains, "overview-ai_compute_chain": overview}
    for symbol in symbols or group.symbols:
        fixtures[f"symbol-{symbol}"] = build_detail(chains.sync, symbol, payload)
    directory.mkdir(parents=True, exist_ok=True)
    for name, model in fixtures.items():
        (directory / f"{name}.json").write_text(
            model.model_dump_json(by_alias=True), encoding="utf-8"
        )
    return len(fixtures)


def main() -> None:
    parser = argparse.ArgumentParser(description="同步 Cedar 财报快照或只读导出前端样本")
    parser.add_argument("--force", action="store_true", help="强制重建快照")
    parser.add_argument("--symbols", help="以逗号分隔的股票代码，导入时将整库财报替换为该子集")
    parser.add_argument("--export-fixture", type=Path, help="只读导出到指定目录")
    parser.add_argument("--from-lake-only", action="store_true", help="仅从数据湖构造导出样本")
    args = parser.parse_args()
    if args.from_lake_only and not args.export_fixture:
        parser.error("--from-lake-only 必须配合 --export-fixture 使用")
    symbols = None
    if args.symbols is not None:
        try:
            symbols = tuple(normalize_symbol(code) for code in args.symbols.split(","))
        except ValueError as error:
            parser.error(str(error))
    try:
        if not args.export_fixture:
            print(sync_earnings(force=args.force, symbols=symbols))
            return
        count = export_fixtures(args.export_fixture, symbols or (), args.from_lake_only)
        print({"status": "exported", "files": count})
    except (EarningsDataError, LakeDataError) as error:
        logging.error("%s", error)
        raise SystemExit(1) from None
    except Exception as error:
        logging.error("财报导入或导出失败 (%s)", type(error).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
