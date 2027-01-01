"""Product-facing portfolio contracts and read-only queries against Cedar PostgreSQL."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import AfterValidator, AliasGenerator, BaseModel, ConfigDict, Field, computed_field
from pydantic.alias_generators import to_snake

PortfolioMode = Literal["paper", "live"]
Drawdown = Annotated[float, AfterValidator(lambda value: value or 0.0)]

SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS portfolio_accounts (
        account_id TEXT PRIMARY KEY,
        broker TEXT NOT NULL,
        mode TEXT NOT NULL CHECK (mode IN ('paper', 'live')),
        name TEXT NOT NULL,
        currency TEXT NOT NULL,
        status TEXT NOT NULL,
        equity DOUBLE PRECISION,
        peak_equity DOUBLE PRECISION,
        dd_from_peak DOUBLE PRECISION,
        mmr DOUBLE PRECISION,
        gross_notional DOUBLE PRECISION,
        net_notional DOUBLE PRECISION,
        risk_state TEXT NOT NULL,
        funding_net DOUBLE PRECISION,
        fee_estimated DOUBLE PRECISION,
        sampled_at TIMESTAMPTZ NOT NULL
    )""",
    """ALTER TABLE portfolio_accounts
       ADD COLUMN IF NOT EXISTS venue TEXT,
       ADD COLUMN IF NOT EXISTS market_group TEXT,
       ADD COLUMN IF NOT EXISTS calendar TEXT,
       ADD COLUMN IF NOT EXISTS unit_nav DOUBLE PRECISION,
       ADD COLUMN IF NOT EXISTS ret_primary DOUBLE PRECISION,
       ADD COLUMN IF NOT EXISTS ret_primary_label TEXT,
       ADD COLUMN IF NOT EXISTS fee_realized DOUBLE PRECISION,
       ADD COLUMN IF NOT EXISTS stale_after_utc TIMESTAMPTZ,
       ADD COLUMN IF NOT EXISTS snapshot_meta JSONB,
       ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0""",
    """CREATE TABLE IF NOT EXISTS portfolio_equity_points (
        account_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        equity DOUBLE PRECISION NOT NULL,
        risk_state TEXT NOT NULL,
        PRIMARY KEY (account_id, ts)
    )""",
    """ALTER TABLE portfolio_equity_points ADD COLUMN IF NOT EXISTS unit_nav DOUBLE PRECISION""",
    """CREATE TABLE IF NOT EXISTS portfolio_positions (
        account_id TEXT NOT NULL,
        symbol TEXT NOT NULL,
        route TEXT NOT NULL,
        quantity DOUBLE PRECISION NOT NULL,
        avg_price DOUBLE PRECISION,
        mark_price DOUBLE PRECISION,
        notional DOUBLE PRECISION NOT NULL,
        unrealized_pnl DOUBLE PRECISION,
        drivers_json JSONB NOT NULL DEFAULT '[]'::jsonb,
        PRIMARY KEY (account_id, symbol, route)
    )""",
    """ALTER TABLE portfolio_positions
       ADD COLUMN IF NOT EXISTS drivers_json JSONB NOT NULL DEFAULT '[]'::jsonb""",
    """CREATE TABLE IF NOT EXISTS portfolio_strategies (
        strategy_id TEXT PRIMARY KEY,
        parent_id TEXT,
        account_id TEXT,
        broker TEXT NOT NULL,
        mode TEXT NOT NULL,
        name TEXT NOT NULL,
        subtitle TEXT NOT NULL,
        status TEXT NOT NULL,
        currency TEXT NOT NULL,
        symbols JSONB NOT NULL,
        budget_weight DOUBLE PRECISION,
        allocated_capital DOUBLE PRECISION,
        target_notional DOUBLE PRECISION,
        actual_notional DOUBLE PRECISION,
        period_return DOUBLE PRECISION,
        capacity_status TEXT NOT NULL,
        capacity_verified_usd DOUBLE PRECISION,
        capacity_note TEXT NOT NULL,
        history_json JSONB,
        sort_order INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS portfolio_sync (
        sync_key TEXT PRIMARY KEY,
        synced_at TIMESTAMPTZ NOT NULL,
        checked_at TIMESTAMPTZ NOT NULL,
        source_summary JSONB NOT NULL,
        importer_version INTEGER NOT NULL
    )""",
    """ALTER TABLE portfolio_sync
       ADD COLUMN IF NOT EXISTS account_id TEXT,
       ADD COLUMN IF NOT EXISTS source_as_of TIMESTAMPTZ,
       ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ,
       ADD COLUMN IF NOT EXISTS contract_version INTEGER""",
    """CREATE UNIQUE INDEX IF NOT EXISTS portfolio_sync_account ON portfolio_sync (account_id)""",
)


class PortfolioDataError(Exception):
    pass


class PortfolioNotFoundError(Exception):
    pass


class InvalidPortfolioModeError(Exception):
    pass


class PortfolioRow(BaseModel):
    model_config = ConfigDict(
        allow_inf_nan=False,
        alias_generator=AliasGenerator(validation_alias=to_snake),
        populate_by_name=True,
    )


class AccountSummary(PortfolioRow):
    accountId: str
    broker: str
    venue: str | None
    marketGroup: str | None
    calendar: str | None
    status: str
    name: str
    currency: str
    equity: float | None
    unitNav: float | None
    peakEquity: float | None
    ddFromPeak: Drawdown | None
    retPrimary: float | None
    retPrimaryLabel: str | None
    mmr: float | None
    grossNotional: float | None
    netNotional: float | None
    riskState: str
    sampledAt: datetime
    staleAfterUtc: datetime | None

    @computed_field
    @property
    def stale(self) -> bool:
        deadline = self.staleAfterUtc or self.sampledAt + timedelta(minutes=30)
        return datetime.now(UTC) > deadline


class EquityPoint(PortfolioRow):
    ts: datetime
    equity: float
    unitNav: float | None


class PositionDriver(BaseModel):
    strategyId: str
    name: str
    weight: float
    direction: Literal["long", "short"]
    estimated: bool = False


class PositionItem(PortfolioRow):
    accountId: str
    symbol: str
    quantity: float
    avgPrice: float | None
    markPrice: float | None
    notional: float
    unrealizedPnl: float | None
    drivers: list[PositionDriver] = Field(default_factory=list, validation_alias="drivers_json")


class YearlyReturn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    year: int
    totalReturn: float
    sharpe: float | None = None
    maxDrawdown: Drawdown


class HalfPeriodReturn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    label: str
    startDate: str
    endDate: str
    cagr: float
    sharpe: float | None = None
    maxDrawdown: Drawdown


class StrategyHistory(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    basis: str
    startDate: str
    endDate: str
    cagr: float
    sharpe: float | None = None
    maxDrawdown: Drawdown
    yearly: list[YearlyReturn]
    halves: list[HalfPeriodReturn]


class StrategySummary(PortfolioRow):
    strategyId: str
    parentId: str | None
    accountId: str
    mode: PortfolioMode
    name: str
    currency: str
    symbols: list[str]
    budgetWeight: float | None
    allocatedCapital: float | None
    targetNotional: float | None
    actualNotional: float | None
    periodReturn: float | None
    capacityVerifiedUsd: float | None
    history: StrategyHistory | None = Field(default=None, validation_alias="history_json")


class PortfolioOverviewResponse(BaseModel):
    mode: PortfolioMode
    selectedAccountId: str | None
    accounts: list[AccountSummary]
    equityCurve: list[EquityPoint]
    strategies: list[StrategySummary]
    positions: list[PositionItem]


class StrategyDetailResponse(BaseModel):
    strategy: StrategySummary
    account: AccountSummary
    children: list[StrategySummary]
    positions: list[PositionItem]
    history: StrategyHistory | None


async def initialize_portfolio(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(statement)


class PortfolioService:
    def __init__(self, pool: AsyncConnectionPool):
        self.pool = pool

    @asynccontextmanager
    async def _snapshot(self):
        async with self.pool.connection() as connection, connection.transaction():
            await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            async with connection.cursor(row_factory=dict_row) as cursor:
                yield cursor

    @staticmethod
    async def _positions(cursor, account_id: str) -> list[PositionItem]:
        await cursor.execute(
            "SELECT * FROM portfolio_positions WHERE account_id = %s "
            "ORDER BY abs(notional) DESC, symbol, route",
            (account_id,),
        )
        return [PositionItem.model_validate(row) for row in await cursor.fetchall()]

    async def overview(
        self, mode: str = "paper", account_id: str | None = None
    ) -> PortfolioOverviewResponse:
        if mode not in ("paper", "live"):
            raise InvalidPortfolioModeError("请选择模拟盘或实盘。")
        async with self._snapshot() as cursor:
            await cursor.execute(
                "SELECT * FROM portfolio_accounts WHERE mode = %s ORDER BY sort_order, account_id",
                (mode,),
            )
            accounts = [AccountSummary.model_validate(row) for row in await cursor.fetchall()]
            if account_id is None:
                account_id = next(
                    (item.accountId for item in accounts if item.status == "active"), None
                )
            elif not any(item.accountId == account_id for item in accounts):
                raise PortfolioNotFoundError("未找到该账户。")
            if account_id is None:
                return PortfolioOverviewResponse(
                    mode=mode,
                    selectedAccountId=None,
                    accounts=accounts,
                    strategies=[],
                    positions=[],
                    equityCurve=[],
                )
            await cursor.execute(
                "SELECT * FROM portfolio_strategies WHERE account_id = %s "
                "ORDER BY sort_order, strategy_id",
                (account_id,),
            )
            strategies = await cursor.fetchall()
            await cursor.execute(
                "SELECT ts, equity, unit_nav FROM portfolio_equity_points "
                "WHERE account_id = %s ORDER BY ts",
                (account_id,),
            )
            return PortfolioOverviewResponse(
                mode=mode,
                selectedAccountId=account_id,
                accounts=accounts,
                strategies=strategies,
                equityCurve=await cursor.fetchall(),
                positions=await self._positions(cursor, account_id),
            )

    async def strategy_detail(self, strategy_id: str) -> StrategyDetailResponse:
        async with self._snapshot() as cursor:
            await cursor.execute(
                "SELECT * FROM portfolio_strategies WHERE strategy_id = %s", (strategy_id,)
            )
            row = await cursor.fetchone()
            if not row:
                raise PortfolioNotFoundError("未找到该策略。")
            strategy = StrategySummary.model_validate(row)
            await cursor.execute(
                "SELECT * FROM portfolio_accounts WHERE account_id = %s", (strategy.accountId,)
            )
            account = await cursor.fetchone()
            if not account:
                raise PortfolioDataError("暂无账户数据。")
            await cursor.execute(
                "SELECT * FROM portfolio_strategies WHERE account_id = %s AND parent_id = %s "
                "ORDER BY sort_order, strategy_id",
                (strategy.accountId, strategy_id),
            )
            children = await cursor.fetchall()
            positions = await self._positions(cursor, strategy.accountId)
            return StrategyDetailResponse(
                strategy=strategy,
                account=account,
                children=children,
                positions=[
                    pos
                    for pos in positions
                    if pos.symbol in strategy.symbols
                    or any(driver.strategyId == strategy_id for driver in pos.drivers)
                ],
                history=strategy.history,
            )
