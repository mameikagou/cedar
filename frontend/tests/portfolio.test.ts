import { describe, expect, test } from 'bun:test'
import {
  filterCurveByRange,
  formatMoney,
  formatNormalizedWeights,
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
})
