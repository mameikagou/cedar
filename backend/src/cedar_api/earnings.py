"""Cedar 财报快照的只读查询和响应格式。"""

import re
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from uuid import UUID

from psycopg import AsyncCursor
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, JsonValue
from pydantic.alias_generators import to_camel

EARNINGS_SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS earnings_sync (
        dataset_key TEXT PRIMARY KEY, source_version UUID NOT NULL, source_hash TEXT NOT NULL,
        source_published_at TIMESTAMPTZ NOT NULL, row_count INTEGER NOT NULL,
        fetched_at TIMESTAMPTZ NOT NULL, checked_at TIMESTAMPTZ NOT NULL,
        importer_version INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS earnings_sector_membership (
        group_type TEXT NOT NULL, group_name TEXT NOT NULL, segment TEXT NOT NULL,
        symbol TEXT NOT NULL, display_name TEXT NOT NULL, known_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (group_type, group_name, segment, symbol)
    )""",
    """CREATE TABLE IF NOT EXISTS earnings_ledger_rows (
        symbol TEXT NOT NULL, cik TEXT NOT NULL, period_kind TEXT NOT NULL, period_start DATE,
        period_end DATE NOT NULL, fiscal_year INTEGER, fiscal_period TEXT, metric TEXT NOT NULL,
        value DOUBLE PRECISION, unit TEXT NOT NULL, taxonomy TEXT, derivation TEXT NOT NULL,
        status TEXT NOT NULL, components_json JSONB, accession TEXT, tag TEXT, form TEXT,
        filed_date DATE, known_at TIMESTAMPTZ NOT NULL, source_provider TEXT NOT NULL,
        PRIMARY KEY (symbol, period_end, metric)
    )""",
    """CREATE INDEX IF NOT EXISTS earnings_ledger_recent
       ON earnings_ledger_rows (symbol, period_end DESC)""",
    """CREATE TABLE IF NOT EXISTS earnings_reactions (
        symbol TEXT NOT NULL, report_date DATE NOT NULL, year INTEGER, fiscal_quarter_ending TEXT,
        street_eps_estimates BIGINT, release_accession TEXT, release_form TEXT,
        release_accepted_at TIMESTAMPTZ, timing_basis TEXT, anchor_session DATE, base_session DATE,
        street_eps_actual DOUBLE PRECISION, street_eps_forecast DOUBLE PRECISION,
        street_eps_surprise_pct DOUBLE PRECISION, pre_excess_60d DOUBLE PRECISION,
        dist_52w_high DOUBLE PRECISION, ret_t1 DOUBLE PRECISION, ret_t3 DOUBLE PRECISION,
        qqq_t1 DOUBLE PRECISION, qqq_t3 DOUBLE PRECISION, excess_t1 DOUBLE PRECISION,
        excess_t3 DOUBLE PRECISION, gap_pct DOUBLE PRECISION, intraday_pct DOUBLE PRECISION,
        volume_ratio DOUBLE PRECISION, lb_rev_estimate DOUBLE PRECISION,
        lb_rev_actual DOUBLE PRECISION, lb_rev_surprise_pct DOUBLE PRECISION,
        lb_next_q_rev_rev_pct DOUBLE PRECISION, lb_next_fy_rev_rev_pct DOUBLE PRECISION,
        lb_status TEXT, lb_pre_known_at TIMESTAMPTZ, lb_post_known_at TIMESTAMPTZ,
        call_document_id TEXT, ledger_period_end DATE, status TEXT, known_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (symbol, report_date)
    )""",
    """CREATE INDEX IF NOT EXISTS earnings_reactions_recent
       ON earnings_reactions (symbol, report_date DESC)""",
    """CREATE TABLE IF NOT EXISTS earnings_segments (
        symbol TEXT NOT NULL, period_end DATE NOT NULL, fiscal_year INTEGER, fiscal_period TEXT,
        category TEXT NOT NULL, segment_id TEXT NOT NULL, segment_name TEXT, value DOUBLE PRECISION,
        currency TEXT, status TEXT, known_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (symbol, period_end, category, segment_id)
    )""",
    """CREATE TABLE IF NOT EXISTS earnings_consensus (
        symbol TEXT NOT NULL, fiscal_year INTEGER NOT NULL, fiscal_period TEXT NOT NULL,
        metric TEXT NOT NULL, estimate DOUBLE PRECISION, actual DOUBLE PRECISION,
        is_released BOOLEAN, currency TEXT, known_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (symbol, fiscal_year, fiscal_period, metric)
    )""",
    """CREATE TABLE IF NOT EXISTS earnings_us_daily (
        symbol TEXT NOT NULL, session_date DATE NOT NULL, open DOUBLE PRECISION NOT NULL,
        high DOUBLE PRECISION NOT NULL, low DOUBLE PRECISION NOT NULL,
        close DOUBLE PRECISION NOT NULL, volume BIGINT NOT NULL, adjustment_basis TEXT NOT NULL,
        CHECK (open > 0 AND high >= GREATEST(open, close) AND low <= LEAST(open, close)
               AND low > 0 AND volume >= 0), PRIMARY KEY (symbol, session_date)
    )""",
)


class EarningsDataError(RuntimeError):
    pass


class EarningsNotFoundError(EarningsDataError):
    pass


class InvalidSymbolError(ValueError):
    pass


class ResponseModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, allow_inf_nan=False)


class Dataset(ResponseModel):
    dataset_key: str
    source_version: UUID
    source_published_at: datetime
    row_count: int


class Sync(ResponseModel):
    synced_at: datetime
    stale: bool
    datasets: list[Dataset]


class Group(ResponseModel):
    group_type: str
    group_name: str
    segments: list[str]
    symbol_count: int
    symbols: list[str]


class Membership(ResponseModel):
    group_type: str
    group_name: str
    segment: str


class EarningsChainsResponse(ResponseModel):
    chains: list[Group]
    sync: Sync


class MetricValue(ResponseModel):
    value: float | None
    unit: str
    status: str
    derivation: str
    source_provider: str
    components: JsonValue


class Period(ResponseModel):
    period_end: date
    fiscal_year: int | None
    fiscal_period: str | None
    source_provider: str


class Quarter(Period):
    period_kind: str
    form: str | None
    filed_date: date | None
    accession: str | None
    metrics: dict[str, MetricValue]


class TrendPoint(Period):
    revenue: float | None = None
    revenue_yoy: float | None = None
    operating_margin: float | None = None
    gross_margin: float | None = None
    operating_cash_flow: float | None = None
    capex: float | None = None
    fcf_margin_ttm: float | None = None


class Reaction(ResponseModel):
    symbol: str
    report_date: date
    year: int | None
    fiscal_quarter_ending: str | None
    street_eps_estimates: int | None
    release_accession: str | None
    release_form: str | None
    release_accepted_at: datetime | None
    timing_basis: str | None
    anchor_session: date | None
    base_session: date | None
    street_eps_actual: float | None
    street_eps_forecast: float | None
    street_eps_surprise_pct: float | None
    pre_excess_60d: float | None
    dist_52w_high: float | None
    ret_t1: float | None
    ret_t3: float | None
    qqq_t1: float | None
    qqq_t3: float | None
    excess_t1: float | None
    excess_t3: float | None
    gap_pct: float | None
    intraday_pct: float | None
    volume_ratio: float | None
    lb_rev_estimate: float | None
    lb_rev_actual: float | None
    lb_rev_surprise_pct: float | None
    lb_next_q_rev_rev_pct: float | None
    lb_next_fy_rev_rev_pct: float | None
    lb_status: str | None
    lb_pre_known_at: datetime | None
    lb_post_known_at: datetime | None
    call_document_id: str | None
    ledger_period_end: date | None
    status: str | None
    known_at: datetime


class OverviewItem(ResponseModel):
    symbol: str
    display_name: str
    segment: str
    latest_period_end: date | None
    latest_fiscal_year: int | None
    latest_fiscal_period: str | None
    source_provider: str | None
    metrics: dict[str, MetricValue]
    latest_reaction: Reaction | None
    quarter_trend: list[TrendPoint]


class EarningsOverviewResponse(ResponseModel):
    group: Group
    sync: Sync
    items: list[OverviewItem]


class Segment(ResponseModel):
    segment_id: str
    segment_name: str | None
    value: float | None
    currency: str | None
    status: str | None
    known_at: datetime


class SegmentGroup(ResponseModel):
    period_end: date
    fiscal_year: int | None
    fiscal_period: str | None
    category: str
    items: list[Segment]


class Consensus(ResponseModel):
    fiscal_year: int
    fiscal_period: str
    metric: str
    estimate: float | None
    actual: float | None
    is_released: bool | None
    currency: str | None
    known_at: datetime


class BenchmarkPoint(ResponseModel):
    time: date
    close: float


class UsCandle(BenchmarkPoint):
    open: float
    high: float
    low: float
    volume: int


PRICE_ADJUSTMENT_BASIS = "provider_total_return"


class PriceSeries(ResponseModel):
    symbol: str
    adjustment_basis: str = PRICE_ADJUSTMENT_BASIS
    candles: list[UsCandle]
    benchmark_symbol: str = "QQQ"
    benchmark_closes: list[BenchmarkPoint]


class EarningsSymbolDetailResponse(ResponseModel):
    symbol: str
    display_name: str
    memberships: list[Membership]
    sync: Sync
    quarters: list[Quarter]
    reactions: list[Reaction]
    segments: list[SegmentGroup]
    consensus: list[Consensus]
    price_series: PriceSeries


def normalize_symbol(symbol: str) -> str:
    symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,12}", symbol):
        raise InvalidSymbolError("证券代码格式错误。")
    return symbol


def build_chains(
    sync_rows: list[dict], members: list[dict], as_of: datetime
) -> EarningsChainsResponse:
    if not sync_rows or not members:
        raise EarningsDataError("财报数据尚未导入。")
    sync = Sync(
        synced_at=max(row["fetched_at"] for row in sync_rows),
        stale=as_of - min(row["checked_at"] for row in sync_rows) > timedelta(days=1),
        datasets=sorted(sync_rows, key=lambda row: row["dataset_key"]),
    )
    groups = defaultdict(list)
    for row in members:
        groups[row["group_type"], row["group_name"]].append(row)
    chains = []
    for (group_type, group_name), rows in sorted(groups.items()):
        symbols = sorted({row["symbol"] for row in rows})
        chains.append(
            Group(
                group_type=group_type,
                group_name=group_name,
                segments=sorted({row["segment"] for row in rows}),
                symbol_count=len(symbols),
                symbols=symbols,
            )
        )
    return EarningsChainsResponse(chains=chains, sync=sync)


def find_group(chains: EarningsChainsResponse, group_type: str, group_name: str) -> Group:
    for group in chains.chains:
        if (group.group_type, group.group_name) == (group_type, group_name):
            return group
    raise EarningsNotFoundError("财报分组不存在。")


def _quarters(rows: list[dict], limit: int) -> list[Quarter]:
    periods = defaultdict(list)
    for row in rows:
        periods[row["period_end"]].append(row)
    kind = "quarter" if any(row["period_kind"] == "quarter" for row in rows) else "annual"
    quarters = []
    for end in sorted(periods, reverse=True):
        reports = [row for row in periods[end] if row["period_kind"] == kind]
        if not reports:
            continue
        # 同一期可能包含多种来源，报表信息取营收行，每项指标各自保留来源。
        report = min(reports, key=lambda row: (row["metric"] != "revenue", row["metric"]))
        metrics = {
            row["metric"]: MetricValue(**row, components=row["components_json"])
            for row in sorted(periods[end], key=lambda row: row["metric"])
            if row["period_kind"] in (kind, "instant", "ttm")
        }
        quarters.append(Quarter(**report, metrics=metrics))
        if len(quarters) == limit:
            break
    return quarters


def build_overview(
    sync: Sync, group: Group, members: list[dict], ledger: list[dict], reactions: list[dict]
) -> EarningsOverviewResponse:
    by_symbol = defaultdict(list)
    for row in ledger:
        by_symbol[row["symbol"]].append(row)
    latest_reaction = {}
    snapshot_date = sync.synced_at.astimezone(UTC).date()
    for row in sorted(reactions, key=lambda row: row["report_date"]):
        if row["report_date"] <= snapshot_date:
            latest_reaction[row["symbol"]] = row
    items = []
    for member in sorted(members, key=lambda row: (row["segment"], row["symbol"])):
        if (member["group_type"], member["group_name"]) != (group.group_type, group.group_name):
            continue
        symbol = member["symbol"]
        quarters = _quarters(by_symbol[symbol], 5)
        latest = quarters[0] if quarters else None
        trend = []
        for quarter in reversed(quarters):
            if quarter.period_kind == "quarter":
                values = {key: metric.value for key, metric in quarter.metrics.items()}
                trend.append(
                    TrendPoint(**quarter.model_dump(include=set(Period.model_fields)), **values)
                )
        items.append(
            OverviewItem(
                **member,
                latest_period_end=latest.period_end if latest else None,
                latest_fiscal_year=latest.fiscal_year if latest else None,
                latest_fiscal_period=latest.fiscal_period if latest else None,
                source_provider=latest.source_provider if latest else None,
                metrics=latest.metrics if latest else {},
                latest_reaction=latest_reaction.get(symbol),
                quarter_trend=trend,
            )
        )
    return EarningsOverviewResponse(sync=sync, group=group, items=items)


def _segment_groups(rows: list[dict]) -> list[SegmentGroup]:
    ends = sorted({row["period_end"] for row in rows}, reverse=True)[:5]
    rows = sorted(rows, key=lambda row: (row["category"], row["segment_id"]))
    groups = []
    for end in ends:
        period = (row for row in rows if row["period_end"] == end)
        for _, values in groupby(period, key=lambda row: row["category"]):
            items = list(values)
            groups.append(SegmentGroup(**items[0], items=items))
    return groups


def build_detail(
    sync: Sync, symbol: str, payload: dict[str, list[dict]]
) -> EarningsSymbolDetailResponse:
    def selected(table: str, code: str = symbol) -> list[dict]:
        return [row for row in payload[table] if row["symbol"] == code]

    memberships = sorted(
        selected("earnings_sector_membership"),
        key=lambda row: (row["group_type"], row["group_name"], row["segment"]),
    )
    if not memberships:
        raise EarningsNotFoundError("该股票尚未导入。")
    candles = sorted(selected("earnings_us_daily"), key=lambda row: row["session_date"])[-180:]
    benchmark = sorted(selected("earnings_us_daily", "QQQ"), key=lambda row: row["session_date"])[
        -180:
    ]
    return EarningsSymbolDetailResponse(
        symbol=symbol,
        display_name=memberships[0]["display_name"],
        memberships=memberships,
        sync=sync,
        quarters=_quarters(selected("earnings_ledger_rows"), 8),
        reactions=sorted(
            selected("earnings_reactions"), key=lambda row: row["report_date"], reverse=True
        )[:8],
        segments=_segment_groups(selected("earnings_segments")),
        consensus=sorted(
            selected("earnings_consensus"),
            key=lambda row: (row["fiscal_year"], row["fiscal_period"], row["metric"]),
        ),
        price_series=PriceSeries(
            symbol=symbol,
            candles=[UsCandle(time=row["session_date"], **row) for row in candles],
            benchmark_closes=[BenchmarkPoint(time=row["session_date"], **row) for row in benchmark],
        ),
    )


async def initialize_earnings(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as connection:
        for statement in EARNINGS_SCHEMA_STATEMENTS:
            await connection.execute(statement)


async def read_details(
    cursor: AsyncCursor, members: list[dict], symbols: list[str]
) -> dict[str, list[dict]]:
    payload = {"earnings_sector_membership": members}
    for table in (
        "earnings_ledger_rows",
        "earnings_reactions",
        "earnings_segments",
        "earnings_consensus",
        "earnings_us_daily",
    ):
        codes = [*symbols, "QQQ"] if table == "earnings_us_daily" else symbols
        await cursor.execute(f"SELECT * FROM {table} WHERE symbol = ANY(%s)", (codes,))
        payload[table] = await cursor.fetchall()
    return payload


class EarningsService:
    def __init__(self, pool: AsyncConnectionPool):
        self.pool = pool

    @asynccontextmanager
    async def snapshot(self):
        async with self.pool.connection() as connection, connection.transaction():
            await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            async with connection.cursor(row_factory=dict_row) as cursor:
                await cursor.execute("SELECT * FROM earnings_sync")
                sync = await cursor.fetchall()
                await cursor.execute("SELECT * FROM earnings_sector_membership")
                members = await cursor.fetchall()
                yield cursor, build_chains(sync, members, datetime.now(UTC)), members

    async def list_chains(self) -> EarningsChainsResponse:
        async with self.snapshot() as (_, chains, _):
            return chains

    async def overview(
        self, *, group_type: str = "peer_chain", group_name: str = "ai_compute_chain"
    ) -> EarningsOverviewResponse:
        async with self.snapshot() as (cursor, chains, members):
            group = find_group(chains, group_type, group_name)
            await cursor.execute(
                "SELECT * FROM earnings_ledger_rows WHERE symbol = ANY(%s)", (group.symbols,)
            )
            ledger = await cursor.fetchall()
            await cursor.execute(
                "SELECT * FROM earnings_reactions WHERE symbol = ANY(%s)", (group.symbols,)
            )
            reactions = await cursor.fetchall()
        return build_overview(chains.sync, group, members, ledger, reactions)

    async def symbol_detail(self, symbol: str) -> EarningsSymbolDetailResponse:
        symbol = normalize_symbol(symbol)
        async with self.snapshot() as (cursor, chains, members):
            payload = await read_details(cursor, members, [symbol])
        return build_detail(chains.sync, symbol, payload)
