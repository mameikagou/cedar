"""Product-facing portfolio contracts and read-only queries against Cedar PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import AliasGenerator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_snake

PortfolioMode = Literal["paper", "live"]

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
        ret_24h DOUBLE PRECISION,
        mmr DOUBLE PRECISION,
        gross_notional DOUBLE PRECISION,
        net_notional DOUBLE PRECISION,
        risk_state TEXT NOT NULL,
        funding_net DOUBLE PRECISION,
        fee_estimated DOUBLE PRECISION,
        sampled_at TIMESTAMPTZ NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS portfolio_equity_points (
        account_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        equity DOUBLE PRECISION NOT NULL,
        risk_state TEXT NOT NULL,
        PRIMARY KEY (account_id, ts)
    )""",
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
)


class PortfolioDataError(Exception):
    pass


class StrategyNotFoundError(Exception):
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
    name: str
    currency: str
    equity: float
    peakEquity: float
    ddFromPeak: float
    ret24h: float | None
    mmr: float | None
    grossNotional: float
    netNotional: float
    riskState: str
    sampledAt: datetime


class EquityPoint(PortfolioRow):
    ts: datetime
    equity: float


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
    maxDrawdown: float


class HalfPeriodReturn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    label: str
    startDate: str
    endDate: str
    cagr: float
    sharpe: float | None = None
    maxDrawdown: float


class StrategyHistory(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    basis: str
    startDate: str
    endDate: str
    cagr: float
    sharpe: float | None = None
    maxDrawdown: float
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


class PortfolioOverviewResponse(BaseModel):
    mode: PortfolioMode
    stale: bool
    accounts: list[AccountSummary]
    equityCurve: list[EquityPoint]
    strategies: list[StrategySummary]
    positions: list[PositionItem]


class StrategyDetailResponse(BaseModel):
    stale: bool
    strategy: StrategySummary
    account: AccountSummary
    children: list[StrategySummary]
    positions: list[PositionItem]
    history: StrategyHistory | None


async def initialize_portfolio(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(statement)


def is_stale(accounts: list[AccountSummary]) -> bool:
    cutoff = datetime.now(UTC) - timedelta(minutes=30)
    return any(account.sampledAt < cutoff for account in accounts)


class PortfolioService:
    def __init__(self, pool: AsyncConnectionPool):
        self.pool = pool

    async def _snapshot(self, *, mode: str | None = None, strategy_id: str | None = None):
        async with self.pool.connection() as connection, connection.transaction():
            await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            async with connection.cursor(row_factory=dict_row) as cursor:
                await cursor.execute("SELECT 1 FROM portfolio_sync WHERE sync_key = 'default'")
                if not await cursor.fetchone():
                    raise PortfolioDataError("暂无组合数据。")
                if strategy_id is None:
                    await cursor.execute(
                        "SELECT * FROM portfolio_strategies WHERE mode = %s AND parent_id IS NULL "
                        "ORDER BY sort_order, strategy_id",
                        (mode,),
                    )
                else:
                    await cursor.execute(
                        "SELECT * FROM portfolio_strategies WHERE strategy_id = %s "
                        "OR parent_id = %s ORDER BY sort_order",
                        (strategy_id, strategy_id),
                    )
                rows = await cursor.fetchall()
                strategies = [StrategySummary.model_validate(row) for row in rows]
                if strategy_id is not None:
                    target = next(
                        (i for i, item in enumerate(strategies) if item.strategyId == strategy_id),
                        None,
                    )
                    if target is None:
                        raise StrategyNotFoundError("未找到该策略。")
                    strategy = strategies.pop(target)
                    history = rows[target]["history_json"]
                    account_ids = [strategy.accountId]
                elif not strategies:
                    return PortfolioOverviewResponse(
                        mode=mode,
                        stale=False,
                        accounts=[],
                        strategies=[],
                        positions=[],
                        equityCurve=[],
                    )
                else:
                    account_ids = [item.accountId for item in strategies]
                await cursor.execute(
                    "SELECT * FROM portfolio_accounts WHERE account_id = ANY(%s) "
                    "ORDER BY account_id",
                    (account_ids,),
                )
                accounts = [AccountSummary.model_validate(row) for row in await cursor.fetchall()]
                if not accounts:
                    raise PortfolioDataError("暂无账户数据。")
                await cursor.execute(
                    "SELECT * FROM portfolio_positions WHERE account_id = ANY(%s) "
                    "ORDER BY abs(notional) DESC, symbol",
                    (account_ids,),
                )
                positions = [PositionItem.model_validate(row) for row in await cursor.fetchall()]
                if strategy_id is not None:
                    return StrategyDetailResponse(
                        stale=is_stale(accounts),
                        strategy=strategy,
                        account=accounts[0],
                        children=strategies,
                        positions=[
                            pos
                            for pos in positions
                            if pos.symbol in strategy.symbols
                            or any(driver.strategyId == strategy_id for driver in pos.drivers)
                        ],
                        history=history,
                    )
                await cursor.execute(
                    "SELECT ts, equity FROM portfolio_equity_points WHERE account_id = ANY(%s) "
                    "ORDER BY ts",
                    (account_ids[:1],),
                )
                return PortfolioOverviewResponse(
                    mode=mode,
                    stale=is_stale(accounts),
                    accounts=accounts,
                    strategies=strategies,
                    positions=positions,
                    equityCurve=await cursor.fetchall(),
                )

    async def overview(self, mode: str = "paper") -> PortfolioOverviewResponse:
        if mode not in ("paper", "live"):
            raise InvalidPortfolioModeError("请选择模拟盘或实盘。")
        return await self._snapshot(mode=mode)

    async def strategy_detail(self, strategy_id: str) -> StrategyDetailResponse:
        return await self._snapshot(strategy_id=strategy_id)
