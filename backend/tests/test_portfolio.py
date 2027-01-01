import json
import sqlite3
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from cedar_api.import_portfolio import COLUMNS, sync_accounts
from cedar_api.main import app
from cedar_api.portfolio import PortfolioService


class SyncDatabase:
    """在内存中实际执行逐户替换、唯一约束和事务回滚。"""

    def __init__(self, db):
        self.db = db

    def transaction(self):
        return self.db

    def cursor(self):
        return nullcontext(self)

    def execute(self, query, params=()):
        values = [json.dumps(v.obj) if isinstance(v, Jsonb) else v for v in params]
        return self.db.execute(query.replace("%s", "?"), values)

    def executemany(self, query, rows):
        self.db.executemany(query.replace("%s", "?"), rows)


def test_account_sync_is_atomic_and_monotonic():
    with sqlite3.connect(":memory:") as source, sqlite3.connect(":memory:") as target:
        source.execute("ATTACH ':memory:' AS api")
        source.execute(
            "CREATE TABLE api.portfolio_publish_status "
            "(account_id, source_as_of, published_at, contract_version, publisher_meta)"
        )
        target.create_function("now", 0, lambda: datetime.now(UTC).isoformat())
        target.execute(
            "CREATE TABLE portfolio_sync (sync_key, account_id UNIQUE, source_as_of, "
            "published_at, contract_version, synced_at, checked_at, "
            "source_summary, importer_version)"
        )
        for table, columns in COLUMNS.items():
            fields = ", ".join(columns)
            source.execute(f"CREATE TABLE api.{table} ({fields})")
            target.execute(f"CREATE TABLE {table} ({fields}, UNIQUE(account_id))")
        for account in ("a", "b"):
            source.execute(
                "INSERT INTO api.portfolio_publish_status VALUES (?, 1, 1, 1, NULL)", (account,)
            )
            source.execute(
                "INSERT INTO api.portfolio_accounts (account_id, equity) VALUES (?, 100)",
                (account,),
            )
            source.execute(
                "INSERT INTO api.portfolio_positions (account_id, quantity) VALUES (?, 2)",
                (account,),
            )
        reader, writer = SyncDatabase(source), SyncDatabase(target)
        target.execute("INSERT INTO portfolio_sync (account_id, source_as_of) VALUES ('a', NULL)")
        assert sync_accounts(reader, writer)["imported"] == 2
        source.execute("UPDATE api.portfolio_accounts SET equity = 101")
        assert sync_accounts(reader, writer)["skipped"] == 2
        assert sync_accounts(reader, writer, force=True)["imported"] == 2

        source.execute("UPDATE api.portfolio_publish_status SET published_at = 2")
        source.execute("UPDATE api.portfolio_accounts SET equity = 102")
        assert sync_accounts(reader, writer)["imported"] == 2
        source.execute("UPDATE api.portfolio_publish_status SET published_at = 1")
        source.execute("UPDATE api.portfolio_accounts SET equity = 103")
        assert sync_accounts(reader, writer)["skipped"] == 2
        assert sync_accounts(reader, writer, force=True)["skipped"] == 2
        assert target.execute(
            "SELECT equity, published_at FROM portfolio_accounts "
            "JOIN portfolio_sync USING (account_id)"
        ).fetchall() == [(102, 2), (102, 2)]

        source.execute("UPDATE api.portfolio_publish_status SET source_as_of = 2")
        source.execute("UPDATE api.portfolio_positions SET quantity = 3")
        source.execute("INSERT INTO api.portfolio_positions (account_id, quantity) VALUES ('a', 4)")
        source.commit()
        assert sync_accounts(reader, writer) == {"imported": 1, "failed": 1, "skipped": 0}
        rows = target.execute(
            "SELECT account_id, equity, quantity, source_as_of FROM portfolio_accounts "
            "JOIN portfolio_positions USING (account_id) JOIN portfolio_sync USING (account_id) "
            "ORDER BY account_id"
        ).fetchall()
        assert rows == [("a", 102, 2, 1), ("b", 103, 3, 2)]
        source.execute("UPDATE api.portfolio_publish_status SET source_as_of = 0")
        assert sync_accounts(reader, writer, force=True)["skipped"] == 2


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
        if query.startswith("SET TRANSACTION"):
            return
        if "FROM portfolio_accounts" in query:
            key = "mode" if "WHERE mode" in query else "account_id"
            self.rows = [row for row in self.accounts if row[key] == params[0]]
        elif "FROM portfolio_strategies" in query and "WHERE strategy_id" in query:
            self.rows = [row for row in self.strategies if row["strategy_id"] == params[0]]
        else:
            assert "WHERE account_id = %s" in query
            if "FROM portfolio_strategies" in query:
                rows = self.strategies
                if "AND parent_id = %s" in query:
                    rows = [row for row in rows if row["parent_id"] == params[1]]
                elif "AND parent_id IS NULL" in query:
                    rows = [row for row in rows if row["parent_id"] is None]
            elif "FROM portfolio_positions" in query:
                rows = self.positions
            else:
                assert "FROM portfolio_equity_points" in query
                rows = self.accounts
            self.rows = [row for row in rows if row["account_id"] == params[0]]

    async def fetchone(self):
        return next(iter(self.rows), None)

    async def fetchall(self):
        return self.rows


@pytest.fixture
def portfolio_client(monkeypatch):
    pool = PortfolioPool()
    now = datetime.now(UTC)
    first = {
        "account_id": "a",
        "mode": "paper",
        "broker": "binance",
        "venue": "demo",
        "calendar": "24/7",
        "market_group": "crypto",
        "status": "active",
        "name": "模拟盘",
        "currency": "USDT",
        "equity": 100,
        "unit_nav": None,
        "peak_equity": None,
        "dd_from_peak": None,
        "ret_primary": None,
        "ret_primary_label": "24H 收益",
        "mmr": None,
        "gross_notional": 50,
        "net_notional": -50,
        "risk_state": "NORMAL",
        "sampled_at": now - timedelta(hours=1),
        "stale_after_utc": now + timedelta(hours=1),
        "ts": now,
    }
    second = dict(first, account_id="b", currency="USD", equity=200, stale_after_utc=None)
    pool.accounts = [dict(first, account_id="closed", status="closed"), first, second]
    parent = {
        "strategy_id": "parent",
        "parent_id": None,
        "account_id": "a",
        "mode": "paper",
        "name": "组合",
        "currency": "USDT",
        "symbols": ["BTCUSDT"],
        "budget_weight": None,
        "allocated_capital": 100,
        "target_notional": None,
        "actual_notional": 50,
        "period_return": None,
        "capacity_verified_usd": None,
        "history_json": {
            "basis": "回测",
            "startDate": "2025-01-01",
            "endDate": "2026-01-01",
            "cagr": 0.1,
            "maxDrawdown": -0.12,
            "yearly": [{"year": 2025, "totalReturn": 0.1, "maxDrawdown": -0.0}],
            "halves": [],
        },
    }
    pool.strategies = [
        parent,
        dict(parent, strategy_id="child", parent_id="parent", history_json=None),
        dict(parent, account_id="b", strategy_id="other", currency="USD"),
    ]
    position = {
        "account_id": "a",
        "symbol": "BTCUSDT",
        "quantity": -1,
        "notional": -50,
        "avg_price": None,
        "mark_price": None,
        "unrealized_pnl": None,
        "drivers_json": [
            {"strategyId": "child", "name": "趋势", "weight": -0.248, "direction": "short"}
        ],
    }
    pool.positions = [position, dict(position, account_id="b", drivers_json=[])]
    monkeypatch.setenv("CEDAR_DATABASE_URL", "")
    with TestClient(app) as client:
        monkeypatch.setattr(app.state, "portfolio", PortfolioService(pool))
        yield client, pool


def test_portfolio_overview(portfolio_client):
    client, pool = portfolio_client
    path = "/api/portfolio/overview"
    paper = client.get(path).json()
    assert paper["selectedAccountId"] == "a"
    assert [row["accountId"] for row in paper["accounts"]] == ["closed", "a", "b"]
    assert [row["stale"] for row in paper["accounts"]] == [False, False, True]
    assert paper["accounts"][1]["retPrimary"] is None
    assert paper["equityCurve"][0]["equity"] == 100
    parent, child = paper["strategies"]
    assert parent["strategyId"] == "parent" and parent["parentId"] is None
    assert parent["history"]["cagr"] == 0.1
    assert parent["history"]["yearly"][0]["year"] == 2025
    assert child["strategyId"] == "child" and child["parentId"] == parent["strategyId"]
    assert child["history"] is None
    assert paper["positions"][0]["markPrice"] is None
    assert paper["positions"][0]["drivers"][0]["weight"] == -0.248
    pool.accounts[2]["sampled_at"] = datetime.now(UTC)
    pool.accounts[2]["stale_after_utc"] = datetime.now(UTC) - timedelta(seconds=5)
    other = client.get(path, params={"account_id": "b"}).json()
    assert other["selectedAccountId"] == "b" and other["accounts"][2]["stale"]
    assert [row["equity"] for row in other["equityCurve"]] == [200]
    assert [row["strategyId"] for row in other["strategies"]] == ["other"]
    assert [row["accountId"] for row in other["positions"]] == ["b"]
    live = client.get(path, params={"mode": "live"}).json()
    assert live["selectedAccountId"] is None and live["accounts"] == []
    assert client.get(path, params={"mode": "live", "account_id": "a"}).status_code == 404
    assert client.get(path, params={"mode": "invalid"}).status_code == 400


def test_pending_account_with_null_balances_keeps_active_account_selected(portfolio_client):
    client, pool = portfolio_client
    pool.accounts[0].update(status="pending", equity=None, gross_notional=None, net_notional=None)
    response = client.get("/api/portfolio/overview")
    assert response.status_code == 200
    overview = response.json()
    assert overview["selectedAccountId"] == "a"
    pending = overview["accounts"][0]
    assert pending["status"] == "pending"
    assert all(pending[key] is None for key in ("equity", "grossNotional", "netNotional"))


def test_portfolio_strategy_detail(portfolio_client):
    client, pool = portfolio_client
    path = "/api/portfolio/strategies"
    response = client.get(f"{path}/parent")
    assert response.status_code == 200
    detail = response.json()
    assert detail["strategy"]["strategyId"] == "parent"
    assert [item["strategyId"] for item in detail["children"]] == ["child"]
    assert [item["accountId"] for item in detail["positions"]] == ["a"]
    assert detail["history"]["maxDrawdown"] == -0.12
    assert str(detail["history"]["yearly"][0]["maxDrawdown"]) == "0.0"
    assert client.get(f"{path}/missing").status_code == 404
    pool.accounts.clear()
    assert client.get(f"{path}/parent").status_code == 503
