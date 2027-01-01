from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cedar_api.import_portfolio import (
    ComputedPosition,
    build_history_from_benchmark_csv,
    curve_return_24h,
    position_drivers,
    replay_real_positions,
)
from cedar_api.main import app
from cedar_api.portfolio import PortfolioService


def test_etf_drivers_use_runtime_weights_and_keep_offsetting_legs():
    signal = {
        "leg_weights": {"leg2": 0.5, "leg21": 0.3, "leg22": 0.25},
        "leg2_weights": {"GLD": 0.1},
        "leg21_weights": {"QQQ": 0.001, "SPY": 0},
        "leg22_weights": {"QQQ": 0.5, "SPY": 0.5},
    }
    states = {"leg2_runtime": {"raw_weights": {"GLD": -0.16, "QQQ": -0.02}}}
    account = {"risk_state": "NORMAL"}
    for symbol, expected in [
        ("XAUUSDT", [-0.08]),
        ("SPYUSDT", [0.125]),
        ("QQQUSDT", [0.125, -0.01]),
    ]:
        position = ComputedPosition("binance-usdm-demo", symbol, "REAL", 1, 1, 1, 1, 0)
        drivers = position_drivers(position, account, signal, states, {})
        assert [item.weight for item in drivers] == expected
        assert all(not item.estimated for item in drivers)
    assert drivers[0].strategyId == "v31-demo-leg22"
    assert drivers[1].direction == "short"


@pytest.mark.parametrize(
    ("symbol", "risk", "order_risk", "target", "expected"),
    [
        ("BTCUSDT", "NORMAL", "NORMAL", -0.2, [-0.25, 0.08, -0.05, 0.02]),
        ("BTCUSDT", "DE_RISK_HALF", "NORMAL", -0.2, [-0.125, 0.04, -0.025, 0.01]),
        ("ETHUSDT", "NORMAL", "DE_RISK_HALF", -0.1, [-0.25, 0.08, -0.05, 0.02]),
        ("ETHUSDT", "DE_RISK_HALF", "DE_RISK_HALF", -0.136, [-0.125, -0.025, 0.01, 0.004]),
        ("ETHUSDT", "DE_RISK_HALF", "DE_RISK_HALF", -0.138, [-0.125, -0.025, 0.01]),
        ("BTCUSDT", "REDUCE_ONLY", "NORMAL", -0.2, [-0.25, -0.05, 0.02]),
        ("BTCUSDT", "NORMAL", "HARD_STOP", -0.2, [-0.25, -0.05, 0.02]),
    ],
)
def test_crypto_drivers_respect_risk_and_lot_rounding(symbol, risk, order_risk, target, expected):
    position = ComputedPosition("binance-usdm-demo", symbol, "REAL", -1, 1, 1, -1, 0)
    signal = {
        "leg_weights": {"leg5": 0.1, "leg11": 0.2, "leg20": 0.5},
        "leg5_weights": {symbol: -0.5},
    }
    states = {
        "leg11_runtime": {"last_weights": {symbol: 0.1}},
        "leg20_runtime": {"last_weights": {symbol: -0.5}},
    }
    drivers = position_drivers(
        position, {"risk_state": risk}, signal, states, {symbol: (target, order_risk)}
    )
    assert [item.weight for item in drivers] == pytest.approx(expected)
    assert all(item.estimated == item.strategyId.endswith("-leg1") for item in drivers)


def test_direct_attribution_overrides_estimate_and_is_not_scaled_twice():
    position = ComputedPosition("binance-usdm-demo", "SAMSUNGUSDT", "REAL", 2, 5, 5, 10, 0)
    account = {"risk_state": "DE_RISK_HALF", "equity": 100}
    (fallback,) = position_drivers(position, account, {}, {}, {})
    assert fallback.estimated and fallback.weight == 0.1
    states = {"position_attribution": {"SAMSUNGUSDT": {"leg12": 0.12, "leg99": -0.03}}}
    direct, extra = position_drivers(position, account, {}, states, {})
    assert not direct.estimated and direct.weight == 0.12
    assert extra.name == "leg99" and extra.weight == -0.03


def test_trend_runtime_takes_precedence_over_order_target():
    position = ComputedPosition("binance-usdm-demo", "ETHUSDT", "REAL", 1, 1, 1, 1, 0)
    states = {"leg1_runtime": {"last_weights": {"ETHUSDT": 0.4}}}
    signal = {"leg_weights": {"leg1": 0.2}}
    (driver,) = position_drivers(
        position, {"risk_state": "DE_RISK_HALF"}, signal, states, {"ETHUSDT": (0.3, "NORMAL")}
    )
    assert driver.weight == pytest.approx(0.04)
    assert driver.direction == "long" and not driver.estimated


def test_curve_return_24h_uses_window_start_after_intraday_rally() -> None:
    latest = datetime(2027, 1, 1, tzinfo=UTC)
    curve = [
        ("demo", latest - timedelta(hours=hours), equity)
        for hours, equity in [(25, 90), (24, 100), (6, 110), (0, 108)]
    ]
    assert curve_return_24h(curve) == pytest.approx(0.08)


def test_replay_real_positions_handles_flip_partial_close_and_fees() -> None:
    fills = [
        ("ETHUSDT", "BUY", 2.0, 1500.0, None, None, "FILLED"),
        ("ETHUSDT", "SELL", 0.5, 1600.0, None, None, "FILLED"),
        ("BTCUSDT", "SELL", 0.1, 50000.0, None, None, "FILLED"),
        ("BTCUSDT", "BUY", 0.2, 49000.0, None, None, "FILLED"),
    ]
    positions, fee_est = replay_real_positions(
        "binance-usdm-demo", fills, {"ETHUSDT": 1620.0, "BTCUSDT": 49500.0}
    )
    by_sym = {pos.symbol: pos for pos in positions}
    eth = by_sym["ETHUSDT"]
    assert eth.quantity == pytest.approx(1.5)
    assert eth.avg_price == pytest.approx(1500.0)
    assert eth.unrealized_pnl == pytest.approx(180.0)

    btc = by_sym["BTCUSDT"]
    assert btc.quantity == pytest.approx(0.1)
    assert btc.avg_price == pytest.approx(49000.0)
    assert btc.unrealized_pnl == pytest.approx(50.0)
    assert fee_est == pytest.approx((3000 + 800 + 5000 + 9800) * 0.0005)


def test_replay_real_positions_handles_legacy_zero_price_fills() -> None:
    fills = [
        ("XAUUSDT", "SELL", 0.157, 0.0, None, None, "FILLED"),
        ("XAUUSDT", "BUY", 0.041, 3592.9, None, None, "FILLED"),
        ("BTCUSDT", "BUY", 0.02, 0.0, None, None, "FILLED"),
        ("BTCUSDT", "SELL", 0.05, 49000.0, None, None, "FILLED"),
    ]
    positions, _ = replay_real_positions(
        "binance-usdm-demo", fills, {"XAUUSDT": 3590.0, "BTCUSDT": 49500.0}
    )
    by_sym = {pos.symbol: pos for pos in positions}
    xau = by_sym["XAUUSDT"]
    assert xau.quantity == pytest.approx(-0.116)
    assert xau.avg_price is None
    assert xau.unrealized_pnl is None
    assert xau.notional == pytest.approx(-0.116 * 3590.0)

    btc = by_sym["BTCUSDT"]
    assert btc.quantity == pytest.approx(-0.03)
    assert btc.avg_price == pytest.approx(49000.0)
    assert btc.unrealized_pnl == pytest.approx(-15.0)


def test_benchmark_history_computes_yearly_and_halves(tmp_path: Path) -> None:
    csv_path = tmp_path / "bench.csv"
    rows = [
        "timestamp_utc,equity,gross_leverage,top1_share",
        "2024-12-30T00:00:00Z,1.00,0.5,0.5",
        "2024-12-31T00:00:00Z,1.02,0.5,0.5",
        "2025-01-01T00:00:00Z,1.05,0.5,0.5",
        "2025-01-02T00:00:00Z,1.03,0.5,0.5",
        "2025-01-03T00:00:00Z,1.08,0.5,0.5",
        "2025-01-04T00:00:00Z,1.10,0.5,0.5",
    ]
    csv_path.write_text("\n".join(rows), encoding="utf-8")
    history = build_history_from_benchmark_csv(csv_path)
    assert history is not None
    assert history.startDate == "2024-12-30"
    assert history.endDate == "2025-01-04"
    assert [item.year for item in history.yearly] == [2025, 2024]
    assert len(history.halves) == 2
    assert history.halves[0].label == "前半段"
    assert history.halves[1].label == "后半段"
    assert history.maxDrawdown == pytest.approx(1 - 1.03 / 1.05)
    assert history.yearly[0].totalReturn == pytest.approx(1.10 / 1.02 - 1)
    assert history.cagr == pytest.approx(1.10 ** (365 / 5) - 1)
    first, second = history.halves
    assert first.endDate == second.startDate == "2025-01-01"
    assert first.cagr == pytest.approx(1.05 ** (365 / 2) - 1)
    assert second.cagr == pytest.approx((1.10 / 1.05) ** (365 / 3) - 1)


def test_reconciled_quantity_and_reference_price():
    orders = [
        ("XAUUSDT", "SELL", 0.15, 0.0, -0.157, None, "FILLED"),
        ("XAUUSDT", "BUY", 0.041, 3592.9, -0.116, 3592.74, "PARTIALLY_FILLED"),
        ("XAUUSDT", "BUY", 0.1, 3592.0, 0.0, 3592.0, "REJECTED"),
        ("XAUUSDT", "BUY", 0.1, 3591.0, 0.0, 3591.56, "CANCELED"),
    ]
    positions, fees = replay_real_positions("demo", orders, {})
    assert fees == pytest.approx(0.041 * 3592.9 * 0.0005)
    (position,) = positions
    assert position.quantity == -0.116
    assert position.mark_price is None
    assert position.notional == pytest.approx(-0.116 * 3591.56)
    assert position.unrealized_pnl is None


def test_portfolio_unavailable(monkeypatch):
    monkeypatch.setenv("CEDAR_DATABASE_URL", "")
    with TestClient(app) as client:
        for path in ("/api/portfolio/overview", "/api/portfolio/strategies/v31-demo"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json()["detail"] == "组合数据暂时不可用。"


class PortfolioPool:
    def connection(self):
        return nullcontext(self)

    def transaction(self):
        return nullcontext()

    def cursor(self, *, row_factory):
        return nullcontext(self)

    async def execute(self, query, params=None):
        self.query = query
        self.params = params

    async def fetchone(self):
        assert "FROM portfolio_sync" in self.query
        return (1,)

    async def fetchall(self):
        if "FROM portfolio_strategies" in self.query:
            if self.params == ("paper",):
                return [self.parent]
            if self.params == ("parent", "parent"):
                return [self.child, self.parent]
            return []
        assert self.params == (["demo"],)
        if "FROM portfolio_accounts" in self.query:
            return self.accounts
        return []


@pytest.fixture
def portfolio_client(monkeypatch):
    pool = PortfolioPool()
    pool.parent = {
        "strategy_id": "parent",
        "parent_id": None,
        "account_id": "demo",
        "mode": "paper",
        "name": "组合",
        "currency": "USDT",
        "symbols": ["BTCUSDT"],
        "budget_weight": None,
        "allocated_capital": 100,
        "target_notional": None,
        "actual_notional": 0,
        "period_return": None,
        "capacity_verified_usd": None,
        "history_json": None,
    }
    pool.child = {**pool.parent, "strategy_id": "child", "parent_id": "parent"}
    pool.accounts = [
        {
            "account_id": "demo",
            "name": "模拟盘",
            "currency": "USDT",
            "equity": 100,
            "peak_equity": 100,
            "dd_from_peak": 0,
            "ret_24h": None,
            "mmr": None,
            "gross_notional": 0,
            "net_notional": 0,
            "risk_state": "NORMAL",
            "sampled_at": datetime.now(UTC),
        }
    ]
    monkeypatch.setenv("CEDAR_DATABASE_URL", "")
    with TestClient(app) as client:
        monkeypatch.setattr(app.state, "portfolio", PortfolioService(pool))
        yield client, pool


def test_portfolio_overview(portfolio_client):
    client, _ = portfolio_client
    path = "/api/portfolio/overview"
    paper = client.get(path, params={"mode": "paper"})
    assert paper.status_code == 200
    assert paper.json()["accounts"][0]["equity"] == 100
    assert paper.json()["strategies"][0]["strategyId"] == "parent"
    live = client.get(path, params={"mode": "live"})
    assert live.status_code == 200
    assert live.json() == {
        "mode": "live",
        "stale": False,
        "accounts": [],
        "strategies": [],
        "positions": [],
        "equityCurve": [],
    }
    assert client.get(path, params={"mode": "invalid"}).status_code == 400


def test_portfolio_strategy_detail(portfolio_client):
    client, pool = portfolio_client
    path = "/api/portfolio/strategies"
    response = client.get(f"{path}/parent")
    assert response.status_code == 200
    assert response.json()["strategy"]["strategyId"] == "parent"
    assert [item["strategyId"] for item in response.json()["children"]] == ["child"]
    assert client.get(f"{path}/missing").status_code == 404
    pool.accounts.clear()
    assert client.get(f"{path}/parent").status_code == 503
