import { describe, expect, test } from 'bun:test'
import {
  filterCurveByRange,
  formatMoney,
  formatSignedPercent,
  riskStateLabel,
} from '../src/lib/portfolio'
import type { EquityPoint } from '../src/hooks/api/usePortfolio'

describe('portfolio helpers', () => {
  test('filters equity points by timeframe window', () => {
    const base = Date.parse('2027-01-01T00:00:00Z')
    const points: EquityPoint[] = [0, 24, 48, 72].map((hours) => ({
      ts: new Date(base + hours * 3600_000).toISOString(),
      equity: 5000 + hours,
    }))
    expect(filterCurveByRange(points, '24h')).toHaveLength(2)
    expect(filterCurveByRange([points[0], points[3]], '24h')).toEqual([points[3]])
    expect(filterCurveByRange(points, 'all')).toHaveLength(4)
  })

  test('formats signed percentages, money and risk states', () => {
    expect(formatMoney(4991.125, 'USDT')).toBe('4,991.13 USDT')
    expect(formatMoney(null, 'USD')).toBe('—')
    expect(formatSignedPercent(0.2399)).toBe('+23.99%')
    expect(formatSignedPercent(-0.0058)).toBe('-0.58%')
    expect(riskStateLabel('REDUCE_ONLY')).toBe('只减仓')
  })
})
