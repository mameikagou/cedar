import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from psycopg_pool import AsyncConnectionPool, PoolTimeout
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from cedar_api.config import database_url, frontend_directory, revision
from cedar_api.earnings import (
    EarningsChainsResponse,
    EarningsDataError,
    EarningsNotFoundError,
    EarningsOverviewResponse,
    EarningsService,
    EarningsSymbolDetailResponse,
    InvalidSymbolError,
    initialize_earnings,
)
from cedar_api.market import MarketDataError, MarketService, MarketSnapshot, initialize_market
from cedar_api.portfolio import (
    InvalidPortfolioModeError,
    PortfolioDataError,
    PortfolioNotFoundError,
    PortfolioOverviewResponse,
    PortfolioService,
    StrategyDetailResponse,
    initialize_portfolio,
)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    dsn = database_url()
    if not dsn:
        application.state.db_pool = None
        application.state.market = None
        application.state.earnings = None
        application.state.portfolio = None
        yield
        return
    async with AsyncConnectionPool(
        dsn,
        min_size=1,
        max_size=5,
        open=False,
        timeout=3,
        kwargs={"connect_timeout": 5, "options": "-c statement_timeout=5000"},
        check=AsyncConnectionPool.check_connection,
    ) as pool:
        await pool.wait(timeout=10)
        application.state.db_pool = pool
        await asyncio.gather(
            initialize_market(pool),
            initialize_earnings(pool),
            initialize_portfolio(pool),
        )
        application.state.earnings = EarningsService(pool)
        application.state.market = MarketService(pool)
        application.state.portfolio = PortfolioService(pool)
        yield


app = FastAPI(title="Cedar API", version="0.1.0", lifespan=lifespan)


class HealthResponse(BaseModel):
    status: str
    service: str
    revision: str


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="cedar-api", revision=revision())


@app.get("/api/market/kline", response_model=MarketSnapshot, tags=["market"])
async def kline(request: Request) -> MarketSnapshot:
    service = request.app.state.market
    if service is None:
        raise HTTPException(status_code=503, detail="行情暂时不可用。")
    try:
        return await service.snapshot()
    except MarketDataError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(status_code=503, detail="行情暂时不可用。") from None


async def earnings_service(request: Request) -> AsyncIterator[EarningsService]:
    service = request.app.state.earnings
    if service is None:
        raise HTTPException(status_code=503, detail="财报数据库尚未配置。")
    try:
        yield service
    except InvalidSymbolError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except EarningsNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except EarningsDataError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(status_code=503, detail="财报数据库暂时不可用。") from None


EarningsDependency = Annotated[EarningsService, Depends(earnings_service)]


@app.get("/api/earnings/chains", tags=["earnings"])
async def earnings_chains(service: EarningsDependency) -> EarningsChainsResponse:
    return await service.list_chains()


@app.get("/api/earnings/overview", tags=["earnings"])
async def earnings_overview(
    service: EarningsDependency,
    group_type: str = "peer_chain",
    group_name: str = "ai_compute_chain",
) -> EarningsOverviewResponse:
    return await service.overview(group_type=group_type, group_name=group_name)


@app.get("/api/earnings/{symbol}", tags=["earnings"])
async def earnings_detail(symbol: str, service: EarningsDependency) -> EarningsSymbolDetailResponse:
    return await service.symbol_detail(symbol)


async def portfolio_service(request: Request) -> AsyncIterator[PortfolioService]:
    service = request.app.state.portfolio
    if service is None:
        raise HTTPException(status_code=503, detail="组合数据暂时不可用。")
    try:
        yield service
    except InvalidPortfolioModeError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except PortfolioNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except PortfolioDataError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(status_code=503, detail="组合数据暂时不可用。") from None


PortfolioDependency = Annotated[PortfolioService, Depends(portfolio_service)]


@app.get("/api/portfolio/overview", tags=["portfolio"])
async def portfolio_overview(
    service: PortfolioDependency,
    mode: str = "paper",
    account_id: str | None = None,
) -> PortfolioOverviewResponse:
    return await service.overview(mode=mode, account_id=account_id)


@app.get("/api/portfolio/strategies/{strategy_id}", tags=["portfolio"])
async def portfolio_strategy_detail(
    strategy_id: str,
    service: PortfolioDependency,
) -> StrategyDetailResponse:
    return await service.strategy_detail(strategy_id)


@app.get("/api/ready", tags=["health"])
async def ready(request: Request) -> dict[str, str]:
    pool = request.app.state.db_pool
    if pool is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        async with pool.connection() as connection:
            await connection.execute("SELECT 1")
    except (psycopg.Error, PoolTimeout):
        raise HTTPException(status_code=503, detail="Database is unavailable") from None
    return {"status": "ok", "database": "connected"}


class SPAStaticFiles(StaticFiles):
    """Serve client routes on refresh without hiding missing API or asset URLs."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            if error.status_code != 404 or path == "api" or path.startswith("api/"):
                raise
            if Path(path).suffix or path.startswith("assets/"):
                raise
            return await super().get_response("index.html", scope)


web_directory = frontend_directory()
if web_directory.is_dir():
    app.mount("/", SPAStaticFiles(directory=web_directory, html=True), name="frontend")
