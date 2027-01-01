"""按账户把只读发布视图中的完整快照同步到 Cedar。"""

import argparse
import logging

import psycopg
from psycopg.types.json import Jsonb

from cedar_api.config import database_url, runtime_value
from cedar_api.portfolio import SCHEMA_STATEMENTS, PortfolioDataError

LOCK_KEY = 0x434544415250
CONTRACT_VERSION = 1
COLUMNS = {
    "portfolio_accounts": (
        "account_id broker venue mode market_group name currency calendar status equity unit_nav "
        "peak_equity dd_from_peak ret_primary ret_primary_label mmr gross_notional net_notional "
        "risk_state funding_net fee_realized fee_estimated sampled_at stale_after_utc "
        "snapshot_meta sort_order"
    ).split(),
    "portfolio_equity_points": "account_id ts equity unit_nav risk_state".split(),
    "portfolio_positions": (
        "account_id symbol route quantity avg_price mark_price notional unrealized_pnl drivers_json"
    ).split(),
    "portfolio_strategies": (
        "strategy_id parent_id account_id broker mode name subtitle status currency symbols "
        "budget_weight allocated_capital target_notional actual_notional period_return "
        "capacity_status capacity_verified_usd capacity_note history_json sort_order"
    ).split(),
}


def copy_account(source, target, account_id: str) -> None:
    with target.cursor() as cursor:
        for table, columns in COLUMNS.items():
            fields = ", ".join(columns)
            rows = source.execute(
                f"SELECT {fields} FROM api.{table} WHERE account_id = %s", (account_id,)
            ).fetchall()
            placeholders = ", ".join(["%s"] * len(columns))
            insert = f"INSERT INTO {table} ({fields}) VALUES ({placeholders})"
            if table == "portfolio_accounts":
                if len(rows) != 1:
                    raise PortfolioDataError("发布快照缺少唯一账户。")
                updates = ", ".join(f"{col} = EXCLUDED.{col}" for col in columns[1:])
                insert += f" ON CONFLICT (account_id) DO UPDATE SET {updates}"
            else:
                cursor.execute(f"DELETE FROM {table} WHERE account_id = %s", (account_id,))
            cursor.executemany(
                insert,
                (
                    tuple(
                        Jsonb(value) if isinstance(value, dict | list) else value for value in row
                    )
                    for row in rows
                ),
            )


def sync_accounts(source, target, *, force: bool = False) -> dict[str, int]:
    result = {"imported": 0, "skipped": 0, "failed": 0}
    publications = source.execute(
        """SELECT account_id, source_as_of, published_at, contract_version, publisher_meta
           FROM api.portfolio_publish_status ORDER BY account_id"""
    ).fetchall()
    for account_id, as_of, published, version, meta in publications:
        try:
            # 源端保存点隔离单户读取异常，目标端每户独立提交数据和同步时间。
            with source.transaction(), target.transaction():
                if version != CONTRACT_VERSION:
                    raise PortfolioDataError("不支持的组合数据版本。")
                previous = target.execute(
                    "SELECT source_as_of, published_at FROM portfolio_sync WHERE account_id = %s",
                    (account_id,),
                ).fetchone()
                if previous and previous[0] is not None:
                    last_as_of, last_published = previous
                    skip = as_of < last_as_of
                    if as_of == last_as_of and last_published is not None:
                        skip = published < last_published or (
                            published == last_published and not force
                        )
                    if skip:
                        result["skipped"] += 1
                        continue
                copy_account(source, target, account_id)
                target.execute(
                    """INSERT INTO portfolio_sync (
                           sync_key, account_id, source_as_of, published_at, contract_version,
                           synced_at, checked_at, source_summary, importer_version
                       ) VALUES (%s, %s, %s, %s, %s, now(), now(), %s, 4)
                       ON CONFLICT (account_id) DO UPDATE SET
                           source_as_of = EXCLUDED.source_as_of,
                           published_at = EXCLUDED.published_at,
                           contract_version = EXCLUDED.contract_version, synced_at = now(),
                           checked_at = now(), source_summary = EXCLUDED.source_summary,
                           importer_version = EXCLUDED.importer_version""",
                    (account_id, account_id, as_of, published, version, Jsonb(meta)),
                )
            result["imported"] += 1
        except Exception as error:
            logging.error("组合账户 %s 同步失败 (%s)", account_id, type(error).__name__)
            result["failed"] += 1
    return result


def sync_portfolio(*, force: bool = False) -> dict:
    target_dsn = database_url()
    reader_dsn = runtime_value("CEDAR_LAKE_READER_DATABASE_URL")
    if not target_dsn or not reader_dsn:
        raise PortfolioDataError("组合导入的 Cedar 数据库或只读来源尚未配置。")
    with psycopg.connect(target_dsn, autocommit=True, connect_timeout=5) as target:
        if target.execute("SELECT current_database()").fetchone()[0] != "cedar":
            raise PortfolioDataError("导入目标数据库必须是 cedar。")
        if not target.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
            return {"status": "busy"}
        with target.transaction():
            for statement in SCHEMA_STATEMENTS:
                target.execute(statement)
        with psycopg.connect(reader_dsn, connect_timeout=5) as source:
            source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            return sync_accounts(source, target, force=force)


def main() -> None:
    parser = argparse.ArgumentParser(description="同步组合账户快照")
    parser.add_argument("--force", action="store_true", help="重新导入同一时点的快照")
    args = parser.parse_args()
    try:
        result = sync_portfolio(force=args.force)
    except Exception as error:
        logging.error("组合导入失败 (%s)", type(error).__name__)
        raise SystemExit(1) from None
    print(result)
    if result.get("failed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
