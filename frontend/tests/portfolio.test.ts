import { describe, expect, test } from 'bun:test'
import {
  drawdownSeries,
  driverAmount,
  filterCurveByRange,
  formatLeverage,
  formatMoney,
  formatNormalizedWeights,
  formatSignedPercent,
  leverageCap,
  leverageRatio,
  longShortSplit,
  netBiasLabel,
  referencePrice,
  riskStateLabel,
  riskStateTone,
  signedWeight,
  totalNotional,
  unrealizedPnlTotal,
} from '../src/lib/portfolio'
import type { EquityPoint, PositionItem } from '../src/hooks/api/usePortfolio'

const positions: PositionItem[] = [
  {
    accountId: 'demo', symbol: 'ETHUSDT', quantity: 1.05, avgPrice: 1577.91, markPrice: 1599.39,
    notional: 1679.36, unrealizedPnl: 22.55,
    drivers: [{ strategyId: 'leg20', name: 'ETH/BTC 价差', weight: 0.224, direction: 'long', estimated: false }],
  },
  {
    accountId: 'demo', symbol: 'BTCUSDT', quantity: -0.021, avgPrice: null, markPrice: null,
    notional: -1037.26, unrealizedPnl: null,
    drivers: [{ strategyId: 'leg1', name: 'BTC/ETH 趋势', weight: 0.06, direction: 'short', estimated: true }],
  },
]

describe('portfolio helpers', () => {
  test('filters equity points by timeframe window', () => {
    const base = Date.parse('2027-01-01T00:00:00Z')
    const points: EquityPoint[] = [0, 24, 48, 72].map((hours) => ({
      ts: new Date(base + hours * 3600_000).toISOString(),
      equity: 5000 + hours,
      unitNav: null,
    }))
    expect(filterCurveByRange(points, '24h')).toHaveLength(2)
    expect(filterCurveByRange([points[0], points[3]], '24h')).toEqual([points[3]])
    expect(filterCurveByRange(points, 'all')).toHaveLength(4)
  })

  test('displays the eight strategy weights as exactly 100.00% by largest remainder', () => {
    const weights = [
      0.07266842020889878, 0.255330037836208, 0.04900022704311095, 0.08435093532766812,
      0.125, 0.18865037958411415, 0.125, 0.1,
    ]
    expect(formatNormalizedWeights(weights)).toEqual([
      '7.27%', '25.53%', '4.90%', '8.44%', '12.50%', '18.86%', '12.50%', '10.00%',
    ])
    expect(formatNormalizedWeights([0.6, null, 0.4])).toEqual(['60.00%', '—', '40.00%'])
    expect(formatNormalizedWeights([0.5, 0.3])).toEqual(['50.00%', '30.00%'])
  })

  test('formats signed percentages, money and risk states', () => {
    expect(formatMoney(4991.125, 'USDT')).toBe('4,991.13 USDT')
    expect(formatMoney(null, 'USD')).toBe('—')
    expect(formatSignedPercent(0.2399)).toBe('+23.99%')
    expect(formatSignedPercent(-0.0058)).toBe('-0.58%')
    expect(riskStateLabel('REDUCE_ONLY')).toBe('仅减仓')
  })

  test('derives leverage and net bias from account values', () => {
    expect(leverageRatio(4597.37, 5005.42)).toBeCloseTo(0.9185, 4)
    expect(leverageRatio(4597.37, null)).toBeNull()
    expect(leverageRatio(null, 5005.42)).toBeNull()
    expect(leverageRatio(4597.37, 0)).toBeNull()
    expect(formatLeverage(0.9185)).toBe('0.92×')
    expect(formatLeverage(null)).toBe('—')
    expect(leverageCap([{ parentId: null, targetNotional: 12513.55 }], 5005.42)).toBeCloseTo(2.5, 2)
    expect(leverageCap([{ parentId: null, targetNotional: 0 }], 5005.42)).toBeNull()
    expect(netBiasLabel(1396.13, 5005.42)).toBe('偏多 28%')
    expect(netBiasLabel(-1396.13, 5005.42)).toBe('偏空 28%')
    expect(netBiasLabel(0, 5005.42)).toBe('中性')
    expect(netBiasLabel(1396.13, null)).toBeNull()
  })

  test('counts only top-level strategies toward the leverage cap', () => {
    const strategies = [
      { parentId: null, targetNotional: 10000 },
      { parentId: 'parent', targetNotional: 6000 },
      { parentId: 'parent', targetNotional: 4000 },
      { parentId: null, targetNotional: 2500 },
    ]
    expect(leverageCap(strategies, 5000)).toBe(2.5)
  })

  test('splits long and short exposure and totals unrealized pnl', () => {
    expect(longShortSplit(positions)).toEqual({ long: 1679.36, short: 1037.26 })
    expect(totalNotional(positions)).toBeCloseTo(2716.62, 2)
    expect(unrealizedPnlTotal(positions)).toBeCloseTo(22.55, 2)
    expect(unrealizedPnlTotal([positions[1]])).toBeNull()
    expect(unrealizedPnlTotal([])).toBeNull()
  })

  test('converts driver weights into signed amounts', () => {
    const [spread, trend] = positions.map((position) => position.drivers[0])
    expect(signedWeight(spread)).toBe(0.224)
    expect(signedWeight(trend)).toBe(-0.06)
    expect(driverAmount(spread, 5000)).toBeCloseTo(1120, 6)
    expect(driverAmount(trend, 5000)).toBeCloseTo(-300, 6)
    expect(driverAmount(trend, null)).toBeNull()
  })

  test('falls back to a reference price only when the mark price is missing', () => {
    expect(referencePrice(positions[0])).toBeNull()
    expect(referencePrice(positions[1])).toBeCloseTo(49393.33, 2)
    expect(referencePrice({ markPrice: null, quantity: 0, notional: -100 })).toBeNull()
  })

  test('computes drawdown against the account peak or the running peak', () => {
    const points = [100, 90, 95].map((equity, index) => ({
      ts: new Date(Date.parse('2027-01-01T00:00:00Z') + index * 3600_000).toISOString(),
      equity,
      unitNav: null,
    }))
    const againstPeak = drawdownSeries(points, 100)
    expect(againstPeak[0]).toBe(0)
    expect(againstPeak[1]).toBeCloseTo(-0.1, 10)
    expect(againstPeak[2]).toBeCloseTo(-0.05, 10)
    const runningPeak = drawdownSeries([points[1], points[0], points[2]], null)
    expect(runningPeak[0]).toBe(0)
    expect(runningPeak[1]).toBe(0)
    expect(runningPeak[2]).toBeCloseTo(-0.05, 10)
    const newHigh = drawdownSeries([points[0], { ...points[1], equity: 120 }], 100)
    expect(newHigh[0]).toBe(0)
    expect(newHigh[1]).toBe(0)
  })

  test('maps risk states to display tones', () => {
    expect(riskStateTone('NORMAL')).toBe('positive')
    expect(riskStateTone('DE_RISK_HALF')).toBe('warning')
    expect(riskStateTone('REDUCE_ONLY')).toBe('warning')
    expect(riskStateTone('HARD_STOP')).toBe('negative')
    expect(riskStateTone('UNKNOWN')).toBe('muted')
  })
})
