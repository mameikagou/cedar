import hashlib
import json
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from cedar_api import import_earnings, lake_reader
from cedar_api.earnings import EarningsDataError, EarningsService
from cedar_api.import_earnings import (
    CONSENSUS,
    DAILY,
    ETF,
    LEDGER,
    MEMBERS,
    PRICE_COLUMNS,
    REACTIONS,
    SEGMENTS,
    adjusted_prices,
    build_payload,
    ledger_rows,
    provenance,
    read_rows,
)
from cedar_api.lake_reader import LakeDataError, LakeObject, LakeVersion, open_verified_parquet
from cedar_api.main import app

NOW = datetime(2026, 9, 30, 22, tzinfo=UTC)
DAY = NOW.date()
MEMBER = dict(
    group_type="peer_chain",
    group_name="ai_compute_chain",
    segment="gpu",
    symbol="NVDA",
    display_name="AI 算力链",
    known_at=NOW,
)
PRICE = dict(
    symbol="NVDA", session_date=DAY, open=100.0, high=120.0, low=90.0, close=110.0, volume=30
)


def version(path, rows, *, statistics=True):
    pq.write_table(pa.Table.from_pylist(rows), path, write_statistics=statistics, row_group_size=2)
    obj = LakeObject(
        path.name, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size, len(rows)
    )
    return LakeVersion(uuid4(), obj.content_hash, NOW, len(rows), (obj,))


@pytest.mark.parametrize("statistics", [True, False])
def test_symbol_filter_verifies_matches_on_the_open_file(tmp_path, statistics):
    rows = [{"symbol": symbol} for symbol in ("AA", "ZZ", "NVDA")]
    path = tmp_path / "symbols.parquet"
    obj = version(path, rows, statistics=statistics).objects[0]
    with open_verified_parquet(tmp_path, obj, ("symbol",), target_symbols={"NVDA"}) as parquet:
        assert parquet.read().to_pylist() == rows
    wrong = replace(obj, content_hash="0" * 64)
    with open_verified_parquet(tmp_path, wrong, ("symbol",), target_symbols={"AMD"}) as parquet:
        assert parquet is None
    with (
        pytest.raises(LakeDataError, match="校验和"),
        open_verified_parquet(tmp_path, wrong, ("symbol",), target_symbols={"NVDA"}),
    ):
        pass
    data = bytearray(path.read_bytes())
    data[12] ^= 1
    path.write_bytes(data)
    with (
        pytest.raises(LakeDataError, match="校验和"),
        open_verified_parquet(tmp_path, obj, ("symbol",)),
    ):
        pass
    root = tmp_path / "root"
    root.mkdir()
    (root / obj.relative_path).symlink_to(path)
    with pytest.raises(LakeDataError, match="越界"), open_verified_parquet(root, obj, ("symbol",)):
        pass


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("-inf"), float("nan")])
def test_invalid_prices(tmp_path, monkeypatch, value):
    monkeypatch.setenv("CEDAR_LAKE_ROOT", str(tmp_path))
    prices = version(tmp_path / "prices.parquet", [dict(PRICE, provider_adj_close=value)])
    with pytest.raises(EarningsDataError, match="价格"):
        adjusted_prices(read_rows(prices, PRICE_COLUMNS))
    with pytest.raises(EarningsDataError, match="价格"):
        adjusted_prices([dict(PRICE, close=value, provider_adj_close=99)])


def test_missing_adjusted_close_uses_raw_price():
    assert adjusted_prices([dict(PRICE, provider_adj_close=None)]) == [
        dict(PRICE, adjustment_basis="provider_total_return")
    ]


def test_subset_import_requires_explicit_database(monkeypatch, tmp_path):
    config = tmp_path / "runtime.env"
    config.write_text("CEDAR_DATABASE_URL=invalid", encoding="utf-8")
    monkeypatch.setenv("CEDAR_ENV_FILE", str(config))
    monkeypatch.delenv("CEDAR_DATABASE_URL", raising=False)
    with pytest.raises(EarningsDataError, match="CEDAR_DATABASE_URL"):
        import_earnings.sync_earnings(symbols=("NVDA",))


def test_invalid_bounds_and_components():
    price = dict(PRICE, provider_adj_close=99)
    with pytest.raises(EarningsDataError, match="高低价"):
        adjusted_prices([dict(price, low=101)])
    with pytest.raises(EarningsDataError, match="高低价"):
        adjusted_prices([dict(price, high=109)])
    with pytest.raises(EarningsDataError, match="成交量"):
        adjusted_prices([dict(price, volume=-1)])
    with pytest.raises(EarningsDataError, match="components_json"):
        ledger_rows(
            [dict(symbol="NVDA", period_end=DAY, period_kind="quarter", components_json="{")]
        )


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDAR_LAKE_ROOT", str(tmp_path))
    base = dict(symbol="NVDA", period_end=DAY, fiscal_year=2026, fiscal_period="Q3", known_at=NOW)
    metric = dict(
        base,
        cik="1",
        period_kind="quarter",
        period_start=None,
        metric="revenue",
        value=11.0,
        unit="USD",
        taxonomy=None,
        derivation="reported",
        status="ok",
        components_json='[{"value":11}]',
        accession=None,
        tag=None,
        form="10-Q",
        filed_date=DAY,
        source_provider="sec",
    )
    ledger = [dict(metric, period_end=DAY - timedelta(days=90 * index)) for index in range(13)]
    ledger.extend(
        [
            dict(metric, period_kind="annual", period_end=date(2020, 12, 31)),
            dict(metric, period_kind="instant", metric="net_cash", value=float("nan")),
            dict(metric, period_kind="ttm", metric="fcf_margin_ttm", value=0.35),
            dict(metric, metric="revenue_yoy", value=float("inf")),
            dict(
                metric,
                symbol="ARM",
                period_kind="annual",
                form="20-F",
                source_provider="longbridge",
            ),
        ]
    )
    segment = dict(
        base,
        category="business",
        segment_id="1",
        segment_name="DC",
        value=9.0,
        currency="USD",
        status="ok",
    )
    consensus = dict(
        base, metric="eps", estimate=5.0, actual=None, is_released=False, currency="USD"
    )
    old = NOW - timedelta(days=1)
    reaction = dict.fromkeys(import_earnings.COLUMNS[REACTIONS])
    reaction.update(symbol="NVDA", report_date=DAY, known_at=NOW, ret_t1=0.2, status="ok")
    sources = {
        MEMBERS: [
            MEMBER,
            dict(MEMBER, symbol="ARM", segment="ip"),
            dict(MEMBER, group_type="sector", group_name="chips"),
        ],
        LEDGER: ledger,
        REACTIONS: [reaction, dict(reaction, report_date=DAY + timedelta(days=1), ret_t1=None)],
        SEGMENTS: [segment, dict(segment, known_at=old, value=7.0)],
        CONSENSUS: [
            dict(consensus, known_at=old, estimate=2.0),
            consensus,
            dict(consensus, fiscal_year=None),
            dict(consensus, fiscal_period=None),
        ],
        DAILY: [
            dict(PRICE, provider_adj_close=99.0),
            dict(PRICE, session_date=DAY - timedelta(days=420)),
            dict(PRICE, symbol="OTHER"),
        ],
        ETF: [dict(PRICE, symbol="QQQ", provider_adj_close=107.8), dict(PRICE, symbol="SPY")],
    }
    versions = {key: version(tmp_path / f"{key}.parquet", rows) for key, rows in sources.items()}
    members = list(read_rows(versions[MEMBERS], import_earnings.COLUMNS[MEMBERS]))
    return {**build_payload(versions, members), "earnings_sync": provenance(versions, NOW)}


def test_projection_windows_snapshots_and_prices(snapshot):
    rows = snapshot["earnings_ledger_rows"]
    assert len({row["period_end"] for row in rows if row["period_kind"] == "quarter"}) == 12
    assert any(row["period_end"] == date(2020, 12, 31) for row in rows)
    assert [row["value"] for row in rows if row["metric"] in ("net_cash", "revenue_yoy")] == [
        None,
        None,
    ]
    assert [row["value"] for row in snapshot["earnings_segments"]] == [9.0]
    assert [row["estimate"] for row in snapshot["earnings_consensus"]] == [5.0]
    stock, benchmark = snapshot["earnings_us_daily"]
    assert stock == dict(
        PRICE, open=90, high=108, low=81, close=99, adjustment_basis="provider_total_return"
    )
    assert benchmark["close"] == 107.8
    assert benchmark["volume"] == PRICE["volume"]
    assert benchmark["adjustment_basis"] == "provider_total_return"


class ProductPool:
    """只在数据库边界提供临时 Parquet 经过实际导入逻辑得到的产品行。"""

    def __init__(self, tables):
        self.tables = tables
        self.queries = []

    def connection(self):
        return nullcontext(self)

    def transaction(self):
        return nullcontext()

    def cursor(self, *, row_factory):
        return nullcontext(self)

    async def execute(self, query, params=None):
        self.queries.append(query)
        if query.startswith("SET TRANSACTION"):
            return
        assert query.startswith("SELECT ")
        table = query.split()[3]
        self.rows = self.tables[table]
        if params:
            self.rows = [row for row in self.rows if row["symbol"] in params[0]]

    async def fetchall(self):
        return self.rows


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CEDAR_DATABASE_URL", "")
    with TestClient(app) as http:
        yield http


def test_http_contract_read_only(client, snapshot, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("HTTP 请求访问了数据湖或导入器")

    for module in (lake_reader, import_earnings):
        monkeypatch.setattr(module, "open_verified_parquet", forbidden)
        monkeypatch.setattr(module, "resolve_dataset_version", forbidden)
    monkeypatch.setattr(import_earnings, "sync_earnings", forbidden)
    pool = ProductPool(snapshot)
    app.state.earnings = EarningsService(pool)
    responses = []
    for path in ("chains", "overview", "%20nvda%20", "ARM"):
        pool.queries.clear()
        response = client.get(f"/api/earnings/{path}")
        assert response.status_code == 200
        assert pool.queries[0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        assert not any("api.dataset" in query for query in pool.queries)
        json.dumps(response.json(), allow_nan=False)
        responses.append(response.json())
    chains, overview, nvda, arm = responses
    assert [group["groupType"] for group in chains["chains"]] == ["peer_chain", "sector"]
    assert chains["chains"][0]["symbolCount"] == 2
    assert len(chains["sync"]["datasets"]) == 7
    assert chains["sync"]["datasets"][0]["sourceVersion"]
    assert overview["group"] == chains["chains"][0]
    item, foreign = overview["items"]
    assert item["latestReaction"]["retT1"] == 0.2
    assert item["latestPeriodEnd"] == DAY.isoformat()
    assert item["metrics"]["net_cash"]["value"] is None
    assert item["metrics"]["revenue"]["components"] == [{"value": 11}]
    trend = item["quarterTrend"]
    assert len(trend) == 5 and trend[-1]["fcfMarginTtm"] == 0.35
    assert trend[0]["periodEnd"] < trend[-1]["periodEnd"]
    assert foreign["quarterTrend"] == [] and foreign["sourceProvider"] == "longbridge"
    assert arm["quarters"][0]["periodKind"] == "annual"
    assert nvda["symbol"] == "NVDA" and len(nvda["memberships"]) == 2
    assert len(nvda["quarters"]) == 8 and nvda["quarters"][0]["metrics"] == item["metrics"]
    assert nvda["segments"][0]["items"][0]["value"] == 9
    assert nvda["consensus"][0]["estimate"] == 5
    assert nvda["priceSeries"]["adjustmentBasis"] == "provider_total_return"
    assert nvda["priceSeries"]["candles"][0]["volume"] == 30
    assert nvda["priceSeries"]["candles"][0]["close"] == 99
    assert nvda["priceSeries"]["benchmarkCloses"][0]["close"] == 107.8


def test_http_errors(client, snapshot, monkeypatch):
    for path in ("chains", "overview", "NVDA"):
        assert client.get(f"/api/earnings/{path}").status_code == 503
    pool = ProductPool(dict(snapshot, earnings_sync=[]))
    app.state.earnings = EarningsService(pool)
    for path in ("chains", "overview", "NVDA"):
        assert client.get(f"/api/earnings/{path}").status_code == 503
    pool.tables = snapshot
    assert client.get("/api/earnings/NVDA!").status_code == 400
    assert client.get("/api/earnings/MISSING").status_code == 404
    assert client.get("/api/earnings/overview?group_name=unknown").status_code == 404

    def unavailable():
        raise psycopg.OperationalError("private-dsn")

    monkeypatch.setattr(pool, "connection", unavailable)
    response = client.get("/api/earnings/chains")
    assert response.status_code == 503 and "private-dsn" not in response.text
