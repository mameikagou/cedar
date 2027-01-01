"""Separate portfolio snapshot importer into Cedar PostgreSQL; never invoked by HTTP."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from dataclasses import astuple, dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import mean, stdev
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from cedar_api.config import database_url, runtime_value
from cedar_api.portfolio import (
    SCHEMA_STATEMENTS,
    HalfPeriodReturn,
    PortfolioDataError,
    PositionDriver,
    StrategyHistory,
    YearlyReturn,
)

IMPORTER_VERSION = 3
LOCK_KEY = 0x434544415250  # CEDARP
DEFAULT_USDM_RUNS_DIR = Path("/srv/qrant-runs/usdm_paper")
TAKER_FEE_ESTIMATE_RATE = 0.0005

CRYPTO = ("BTCUSDT", "ETHUSDT")
US_INDEX = ("SPYUSDT", "QQQUSDT")
V31_LEGS = {
    "leg1": ("BTC/ETH 趋势", CRYPTO),
    "leg2": ("跨资产 ETF 趋势", ("QQQUSDT", "XAUUSDT", "CLUSDT", "EWYUSDT", "SOXXUSDT")),
    "leg5": ("资金费率反转", CRYPTO),
    "leg11": ("多空比反转", CRYPTO),
    "leg12": ("韩股开盘反转", ("SAMSUNGUSDT", "SKHYNIXUSDT")),
    "leg20": ("ETH/BTC 价差", CRYPTO),
    "leg21": ("期权到期日反转", US_INDEX),
    "leg22": ("月末股债再平衡", US_INDEX),
}


@dataclass(frozen=True)
class ComputedPosition:
    account_id: str
    symbol: str
    route: str
    quantity: float
    avg_price: float | None
    mark_price: float | None
    notional: float
    unrealized_pnl: float | None


def compute_period_stats(
    returns: list[float], *, annualize: bool = False
) -> tuple[float, float | None, float]:
    nav = peak = 1.0
    max_drawdown = 0.0
    for daily in returns:
        nav *= 1 + daily
        peak = max(peak, nav)
        max_drawdown = max(max_drawdown, 1 - nav / peak)
    total = nav ** (365 / len(returns)) - 1 if annualize else nav - 1
    volatility = stdev(returns) if len(returns) > 1 else 0
    sharpe = mean(returns) * math.sqrt(365) / volatility if volatility else None
    return total, sharpe, max_drawdown


def build_history_from_benchmark_csv(csv_path: Path) -> StrategyHistory:
    with csv_path.open(encoding="utf-8", newline="") as handle:
        points = [
            (datetime.fromisoformat(row["timestamp_utc"]).date(), float(row["equity"]))
            for row in csv.DictReader(handle)
        ]
    if len(points) < 2 or any(not math.isfinite(value) or value <= 0 for _, value in points):
        raise PortfolioDataError("历史净值缺失或无效。")
    by_year: dict[int, list[float]] = {}
    returns = []
    for (start, previous), (end, current) in pairwise(points):
        if (end - start).days != 1:
            raise PortfolioDataError("历史净值日期不连续。")
        daily = current / previous - 1
        returns.append(daily)
        by_year.setdefault(end.year, []).append(daily)
    yearly = []
    for year, values in reversed(by_year.items()):
        total, sharpe, drawdown = compute_period_stats(values)
        yearly.append(
            YearlyReturn(
                year=year,
                totalReturn=total,
                sharpe=sharpe,
                maxDrawdown=drawdown,
            )
        )
    midpoint = len(returns) // 2
    halves = []
    if midpoint >= 2:
        for label, left, right in (("前半段", 0, midpoint), ("后半段", midpoint, len(returns))):
            cagr, sharpe, drawdown = compute_period_stats(returns[left:right], annualize=True)
            halves.append(
                HalfPeriodReturn(
                    label=label,
                    startDate=points[left][0].isoformat(),
                    endDate=points[right][0].isoformat(),
                    cagr=cagr,
                    sharpe=sharpe,
                    maxDrawdown=drawdown,
                )
            )
    overall_cagr, overall_sr, overall_mdd = compute_period_stats(returns, annualize=True)
    return StrategyHistory(
        basis="历史回测",
        startDate=points[0][0].isoformat(),
        endDate=points[-1][0].isoformat(),
        cagr=overall_cagr,
        sharpe=overall_sr,
        maxDrawdown=overall_mdd,
        yearly=yearly,
        halves=halves,
    )


def replay_real_positions(
    account_id: str,
    orders: list[tuple[str, str, float, float, float | None, float | None, str]],
    marks: dict[str, float],
) -> tuple[list[ComputedPosition], float]:
    lots: dict[str, tuple[float, float | None]] = {}
    references = {}
    fees = 0.0
    for symbol, side, filled, price, reconciled, reference, status in orders:
        if reference:
            references[symbol] = reference
        if status not in ("FILLED", "PARTIALLY_FILLED"):
            continue
        previous, average = lots.get(symbol, (0.0, None))
        quantity = previous + (filled if side == "BUY" else -filled)
        if reconciled is not None:
            quantity = reconciled
        if abs(quantity) < 1e-12:
            quantity = 0.0
        # 成交价缺失时仍计入数量，直到平仓或反向开仓才能重新确定成本。
        if previous * quantity <= 0:
            average = price or None
        elif abs(quantity) > abs(previous):
            if average is None or not price:
                average = None
            else:
                average += (price - average) * abs(quantity - previous) / abs(quantity)
        lots[symbol] = quantity, average
        fees += filled * price * TAKER_FEE_ESTIMATE_RATE

    positions = []
    for symbol, (quantity, average) in lots.items():
        if not quantity:
            continue
        mark = marks.get(symbol)
        reference = mark or references.get(symbol)
        if not reference:
            raise PortfolioDataError(f"{symbol} 缺少估值价格。")
        pnl = (mark - average) * quantity if mark and average else None
        positions.append(
            ComputedPosition(
                account_id,
                symbol,
                "REAL",
                quantity,
                average,
                mark,
                quantity * reference,
                pnl,
            )
        )
    return positions, fees


def read_positions(src, key, account_id, marks):
    orders = src.execute(
        """SELECT symbol, side, coalesce(filled_qty, 0), coalesce(price, 0),
                  substring(detail from 'reconciled_qty=([-0-9.]+)')::float8,
                  substring(detail from 'ref_price=([0-9.]+)')::float8, status
           FROM usdm_paper.orders
           WHERE mode = %s AND account_tag = %s AND route = 'REAL'
           ORDER BY recorded_ms, client_order_id""",
        key,
    ).fetchall()
    positions, fees = replay_real_positions(account_id, orders, marks)
    rows = src.execute(
        """SELECT p.symbol, p.quantity, p.average_price, (s.state ->> p.symbol)::float8
           FROM usdm_paper.shadow_positions p
           LEFT JOIN usdm_paper.slot_runtime_state s
             ON s.mode = p.mode AND s.account_tag = p.account_tag AND s.slot_key = 'shadow_marks'
           WHERE p.mode = %s AND p.account_tag = %s AND p.quantity <> 0""",
        key,
    )
    for symbol, quantity, average, mark in rows:
        mark = mark or marks.get(symbol)
        if not mark:
            raise PortfolioDataError(f"{symbol} 缺少标记价。")
        positions.append(
            ComputedPosition(
                account_id,
                symbol,
                "SHADOW",
                quantity,
                average,
                mark,
                quantity * mark,
                quantity * (mark - average),
            )
        )
    return positions, fees


def read_attribution(src, key):
    states = dict(
        src.execute(
            """SELECT slot_key, state FROM usdm_paper.slot_runtime_state
               WHERE mode = %s AND account_tag = %s""",
            key,
        )
    )
    # 目标数量也会出现在未成交的调仓决策中，须使用下单当时的净值和风控档位。
    rows = src.execute(
        """WITH latest AS (
               SELECT DISTINCT ON (symbol) symbol, mode, account_tag, recorded_ms,
                      substring(detail from 'target_qty=([-0-9.]+)')::float8 AS qty,
                      substring(detail from 'ref_price=([0-9.]+)')::float8 AS price
               FROM usdm_paper.orders
               WHERE mode = %s AND account_tag = %s AND symbol = ANY(%s)
                 AND detail ~ 'target_qty=[-0-9.]+' AND detail ~ 'ref_price=[0-9.]+'
               ORDER BY symbol, recorded_ms DESC, client_order_id DESC
           )
           SELECT symbol, qty * price / unified_equity, risk_state
           FROM latest JOIN LATERAL (
               SELECT unified_equity, risk_state FROM usdm_paper.equity_snapshots
               WHERE mode = latest.mode AND account_tag = latest.account_tag
                 AND ts_utc_ms <= latest.recorded_ms
               ORDER BY ts_utc_ms DESC LIMIT 1
           ) snapshot ON unified_equity > 0""",
        (*key, list(CRYPTO)),
    )
    return states, {symbol: (weight, risk) for symbol, weight, risk in rows}


def strategy_prefix(account_id: str) -> str:
    return account_id.replace("binance-usdm-", "v31-")


def leg_contributions(symbol, signal, states):
    underlying = {"XAUUSDT": "GLD", "CLUSDT": "USO"}.get(symbol, symbol.removesuffix("USDT"))
    leg21 = states.get("leg21_runtime", {})
    sources = {
        "leg1": states.get("leg1_runtime", {}).get("last_weights"),
        "leg2": states.get("leg2_runtime", {}).get("raw_weights", signal.get("leg2_weights")),
        "leg5": signal.get("leg5_weights"),
        "leg11": states.get("leg11_runtime", {}).get("last_weights"),
        "leg12": states.get("leg12_runtime", {}).get("last_weights"),
        "leg20": states.get("leg20_runtime", {}).get("last_weights"),
        "leg21": leg21.get(
            "last_weights", leg21.get("after_close_weights", signal.get("leg21_weights"))
        ),
        "leg22": states.get("leg22_runtime", {}).get(
            "after_close_weights", signal.get("leg22_weights")
        ),
    }
    contributions = {}
    for leg, raw in sources.items():
        if raw is None:
            continue
        weight = raw.get(symbol, raw.get(underlying))
        if weight is not None:
            contributions[leg] = weight * signal["leg_weights"][leg]
    return contributions


def position_drivers(position, account, signal, states, targets) -> list[PositionDriver]:
    symbol = position.symbol
    weights = states.get("position_attribution", {}).get(symbol)
    estimated = None
    if weights is None:
        risk = account["risk_state"]
        raw = leg_contributions(symbol, signal, states)
        scale = 0.5 if risk == "DE_RISK_HALF" else 1.0
        weights = {leg: value * scale for leg, value in raw.items()}
        target, order_risk = targets.get(symbol, (None, None))
        allowed = ("NORMAL", "DE_RISK_HALF")
        if (
            symbol in CRYPTO
            and risk in allowed
            and order_risk in allowed
            and states.get("leg1_runtime", {}).get("last_weights") is None
            and raw.keys() == {"leg5", "leg11", "leg20"}
        ):
            order_scale = 0.5 if order_risk == "DE_RISK_HALF" else 1.0
            residual = (target / order_scale - sum(raw.values())) * scale
            if abs(residual) >= 0.005 * scale:
                weights["leg1"] = residual
                estimated = "leg1"
        if symbol in V31_LEGS["leg12"][1] and "leg12" not in raw and account["equity"] > 0:
            weights["leg12"] = position.notional / account["equity"]
            estimated = "leg12"

    prefix = strategy_prefix(position.account_id)
    drivers = [
        PositionDriver(
            strategyId=f"{prefix}-{leg}",
            name=V31_LEGS[leg][0] if leg in V31_LEGS else leg,
            weight=weight,
            direction="long" if weight > 0 else "short",
            estimated=leg == estimated,
        )
        for leg, weight in weights.items()
        if abs(weight) >= 0.002
    ]
    return sorted(drivers, key=lambda item: abs(item.weight), reverse=True)


def strategy_rows(account, signal, history, initial_equity):
    equity = account["equity"]
    strategy_id = strategy_prefix(account["account_id"])
    weights = signal["leg_weights"]
    multiplier = signal["port_mult"]
    symbols = sorted(set().union(*(symbols for _, symbols in V31_LEGS.values())))
    common = {"account_id": account["account_id"], "mode": account["mode"]}
    yield common | {
        "strategy_id": strategy_id,
        "parent_id": None,
        "name": "v3.1 八腿永续组合",
        "symbols": Jsonb(symbols),
        "budget_weight": 1.0,
        "allocated_capital": equity,
        "target_notional": equity * multiplier,
        "actual_notional": account["gross_notional"],
        "period_return": equity / initial_equity - 1 if initial_equity > 0 else None,
        "history_json": history,
        "sort_order": 0,
    }
    # 同一合约的多个信号净额成交，无法把账户实仓拆为各策略的独立持仓。
    for index, (leg_id, (name, symbols)) in enumerate(V31_LEGS.items(), 1):
        weight = weights[leg_id]
        yield common | {
            "strategy_id": f"{strategy_id}-{leg_id}",
            "parent_id": strategy_id,
            "name": name,
            "symbols": Jsonb(symbols),
            "budget_weight": weight / multiplier if multiplier else 0,
            "allocated_capital": None,
            "target_notional": equity * weight,
            "actual_notional": None,
            "period_return": None,
            "history_json": None,
            "sort_order": index,
        }


def curve_return_24h(curve: list[tuple]) -> float | None:
    # 与 24H 图使用同一条采样曲线，起点包含窗口边界。
    _, latest, equity, *_ = curve[-1]
    cutoff = latest - timedelta(hours=24)
    for _, timestamp, base_equity, *_ in curve:
        if timestamp >= cutoff and base_equity is not None and base_equity > 0:
            return equity / base_equity - 1.0
    return None


def read_account(src, key, marks):
    raw_mode, tag = key
    account_id = f"binance-usdm-{raw_mode}"
    mode, name = ("paper", "模拟盘") if raw_mode == "demo" else ("live", "实盘")
    if tag != "default":
        account_id += f"-{tag}"
    # 每 15 分钟保留首笔，并保留最新一笔净值。
    curve = src.execute(
        """WITH samples AS (
               SELECT *, row_number() OVER (
                   PARTITION BY ts_utc_ms / 900000 ORDER BY ts_utc_ms
               ) AS seq, max(ts_utc_ms) OVER () AS latest
               FROM usdm_paper.equity_snapshots WHERE mode = %s AND account_tag = %s
           )
           SELECT %s::text, to_timestamp(ts_utc_ms / 1000.0), unified_equity, risk_state,
                  peak_equity, dd_from_peak, mmr
           FROM samples WHERE seq = 1 OR ts_utc_ms = latest ORDER BY ts_utc_ms""",
        (*key, account_id),
    ).fetchall()
    _, sampled, equity, risk, peak, drawdown, mmr = curve[-1]
    positions, fees = read_positions(src, key, account_id, marks)
    funding = src.execute(
        """SELECT coalesce(sum(amount), 0) FROM usdm_paper.shadow_funding_events
           WHERE mode = %s AND account_tag = %s""",
        key,
    ).fetchone()[0]
    account = {
        "account_id": account_id,
        "mode": mode,
        "name": f"币安 USD-M {name}",
        "equity": equity,
        "peak_equity": peak,
        "dd_from_peak": drawdown,
        "ret_24h": curve_return_24h(curve),
        "mmr": mmr,
        "risk_state": risk,
        "sampled_at": sampled,
        "funding_net": funding,
        "fee_estimated": fees,
        "gross_notional": sum(abs(pos.notional) for pos in positions),
        "net_notional": sum(pos.notional for pos in positions),
    }
    return account, curve, positions


def _read_usdm_source(reader_dsn: str, runs_dir: Path):
    signal = json.loads((runs_dir / "signal_snapshot.json").read_text(encoding="utf-8"))
    history = build_history_from_benchmark_csv(runs_dir / "v31_drift_benchmark.csv")
    accounts, curves, positions, strategies = [], [], [], []
    summary = {"signal_at": signal["computed_at_utc"], "history_end": history.endDate}
    with psycopg.connect(reader_dsn, connect_timeout=5) as src:
        src.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        marks = dict(
            src.execute(
                """SELECT DISTINCT ON (symbol) symbol, mark_price
               FROM usdm_paper.market_funding WHERE mark_price > 0
               ORDER BY symbol, funding_time DESC"""
            ).fetchall()
        )
        keys = src.execute(
            """SELECT DISTINCT mode, account_tag FROM usdm_paper.equity_snapshots
               WHERE mode IN ('demo', 'live') ORDER BY mode, account_tag"""
        ).fetchall()
        for key in keys:
            account, curve, holdings = read_account(src, key, marks)
            accounts.append(account)
            curves.extend(row[:4] for row in curve)
            states, targets = read_attribution(src, key)
            for position in holdings:
                drivers = position_drivers(position, account, signal, states, targets)
                drivers_json = Jsonb([item.model_dump() for item in drivers])
                positions.append((*astuple(position), drivers_json))
            strategies.extend(
                strategy_rows(account, signal, Jsonb(history.model_dump()), curve[0][2])
            )
    return accounts, curves, positions, strategies, summary


def persist_portfolio(
    connection: psycopg.Connection,
    accounts: list[dict[str, Any]],
    curves: list[tuple],
    positions: list[tuple],
    strategies: list[dict[str, Any]],
    source_summary: dict[str, Any],
) -> None:
    if not accounts:
        raise PortfolioDataError("拒绝用空账户快照覆盖 Cedar 组合数据。")
    now = datetime.now(UTC)
    with connection.transaction():
        connection.execute("DELETE FROM portfolio_positions")
        connection.execute("DELETE FROM portfolio_equity_points")
        connection.execute("DELETE FROM portfolio_strategies")
        connection.execute("DELETE FROM portfolio_accounts")
        with connection.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO portfolio_accounts (
                       account_id, broker, mode, name, currency, status, equity,
                       peak_equity, dd_from_peak, ret_24h, mmr, gross_notional, net_notional,
                       risk_state, funding_net, fee_estimated, sampled_at
                   ) VALUES (
                       %(account_id)s, 'binance', %(mode)s, %(name)s, 'USDT', 'active',
                       %(equity)s, %(peak_equity)s, %(dd_from_peak)s, %(ret_24h)s, %(mmr)s,
                       %(gross_notional)s, %(net_notional)s, %(risk_state)s,
                       %(funding_net)s, %(fee_estimated)s, %(sampled_at)s
                   )""",
                accounts,
            )
            cursor.executemany(
                """INSERT INTO portfolio_equity_points (account_id, ts, equity, risk_state)
                   VALUES (%s, %s, %s, %s)""",
                curves,
            )
            cursor.executemany(
                """INSERT INTO portfolio_positions (
                       account_id, symbol, route, quantity, avg_price, mark_price, notional,
                       unrealized_pnl, drivers_json
                   ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                positions,
            )
            cursor.executemany(
                """INSERT INTO portfolio_strategies (
                       strategy_id, parent_id, account_id, broker, mode, name,
                       subtitle, status, currency, symbols, budget_weight,
                       allocated_capital, target_notional, actual_notional,
                       period_return, capacity_status,
                       capacity_note, history_json, sort_order
                   ) VALUES (
                       %(strategy_id)s, %(parent_id)s, %(account_id)s, 'binance',
                       %(mode)s, %(name)s, '', 'active', 'USDT', %(symbols)s, %(budget_weight)s,
                       %(allocated_capital)s, %(target_notional)s, %(actual_notional)s,
                       %(period_return)s, 'unmeasured', '',
                       %(history_json)s, %(sort_order)s
                   )""",
                strategies,
            )
        connection.execute(
            """INSERT INTO portfolio_sync (
                   sync_key, synced_at, checked_at, source_summary, importer_version
               ) VALUES ('default', %s, %s, %s, %s)
               ON CONFLICT (sync_key) DO UPDATE SET
                   synced_at = EXCLUDED.synced_at,
                   checked_at = EXCLUDED.checked_at,
                   source_summary = EXCLUDED.source_summary,
                   importer_version = EXCLUDED.importer_version""",
            (now, now, Jsonb(source_summary), IMPORTER_VERSION),
        )


def sync_portfolio() -> dict[str, Any]:
    target_dsn = database_url()
    reader_dsn = runtime_value("CEDAR_LAKE_READER_DATABASE_URL")
    runs_dir = Path(runtime_value("CEDAR_USDM_RUNS_DIR") or str(DEFAULT_USDM_RUNS_DIR))
    if not target_dsn or not reader_dsn:
        raise PortfolioDataError("组合导入的 Cedar 数据库或只读来源尚未配置。")
    with psycopg.connect(target_dsn, autocommit=True, connect_timeout=5) as connection:
        db_row = connection.execute("SELECT current_database()").fetchone()
        if not db_row or db_row[0] != "cedar":
            raise PortfolioDataError("导入目标数据库必须是 cedar。")
        lock_row = connection.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()
        if not lock_row or not lock_row[0]:
            return {"status": "busy"}
        try:
            with connection.transaction():
                for statement in SCHEMA_STATEMENTS:
                    connection.execute(statement)
            accounts, curves, positions, strategies, source_summary = _read_usdm_source(
                reader_dsn, runs_dir
            )
            persist_portfolio(connection, accounts, curves, positions, strategies, source_summary)
        finally:
            connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
    return {
        "status": "imported",
        "accounts": len(accounts),
        "equity_points": len(curves),
        "positions": len(positions),
        "strategies": len(strategies),
        "history_end": source_summary["history_end"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import portfolio snapshots into Cedar PostgreSQL."
    )
    parser.parse_args()
    try:
        print(sync_portfolio())
    except Exception as error:
        logging.error(
            "Cedar portfolio import failed (%s); previous snapshot retained", type(error).__name__
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
