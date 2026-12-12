"""在 PostgreSQL 会话临时表上验证财报快照整体提交和回滚。"""

import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from cedar_api.earnings import EARNINGS_SCHEMA_STATEMENTS
from cedar_api.import_earnings import CONTRACTS, persist_earnings
from cedar_api.lake_reader import LakeVersion


@pytest.mark.skipif(not os.environ.get("CEDAR_TEST_DATABASE_URL"), reason="Local PostgreSQL opt-in")
def test_earnings_atomic_replacement():
    now = datetime.now(UTC)
    versions = {key: LakeVersion(uuid4(), "a" * 64, now, 1, ()) for key in CONTRACTS}
    updated = {key: LakeVersion(uuid4(), "b" * 64, now, 1, ()) for key in CONTRACTS}
    member = dict(
        group_type="sector",
        group_name="chips",
        segment="",
        symbol="NVDA",
        display_name="Chips",
        known_at=now,
    )
    candle = dict(
        symbol="NVDA",
        session_date=now.date(),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=10,
        adjustment_basis="provider_total_return",
    )
    payload = {
        "earnings_sector_membership": [member],
        "earnings_ledger_rows": [
            dict(
                symbol="NVDA",
                cik="1",
                period_kind="quarter",
                period_end=now.date(),
                metric="revenue",
                value=5,
                unit="USD",
                derivation="reported",
                status="ok",
                components_json=[{"value": 5}],
                known_at=now,
                source_provider="sec",
            )
        ],
        "earnings_reactions": [dict(symbol="NVDA", report_date=now.date(), known_at=now)],
        "earnings_segments": [
            dict(
                symbol="NVDA",
                period_end=now.date(),
                category="business",
                segment_id="1",
                known_at=now,
            )
        ],
        "earnings_consensus": [
            dict(symbol="NVDA", fiscal_year=2026, fiscal_period="3", metric="eps", known_at=now)
        ],
        "earnings_us_daily": [candle],
    }
    with psycopg.connect(os.environ["CEDAR_TEST_DATABASE_URL"], autocommit=True) as connection:
        connection.execute("SET search_path TO pg_temp")
        for statement in EARNINGS_SCHEMA_STATEMENTS:
            connection.execute(statement.replace("CREATE TABLE", "CREATE TEMP TABLE"))

        def snapshot():
            return {
                table: connection.execute(f"SELECT * FROM pg_temp.{table} ORDER BY 1").fetchall()
                for table in [*payload, "earnings_sync"]
            }

        persist_earnings(connection, versions, payload)
        before = snapshot()
        assert len(before["earnings_sync"]) == 7
        assert connection.execute(
            "SELECT components_json FROM earnings_ledger_rows"
        ).fetchone() == ([{"value": 5}],)
        replacement = {table: [] for table in payload}
        replacement["earnings_sector_membership"] = [dict(member, symbol="AMD")]
        replacement["earnings_us_daily"] = [dict(candle, high=8)]
        with pytest.raises(psycopg.errors.CheckViolation):
            persist_earnings(connection, updated, replacement)
        assert snapshot() == before
        replacement["earnings_us_daily"] = [dict(candle, symbol="AMD")]
        persist_earnings(connection, updated, replacement)
        after = snapshot()
        assert after["earnings_sync"] != before["earnings_sync"]
        assert after["earnings_ledger_rows"] == []
        assert after["earnings_us_daily"][0][0] == "AMD"
