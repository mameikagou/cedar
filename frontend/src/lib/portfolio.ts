import type { EquityPoint, PositionDriver, PositionItem, StrategySummary } from '@/hooks/api/usePortfolio'

export type EquityRange = '24h' | '7d' | '30d' | 'all'

export const EQUITY_RANGES: readonly { id: EquityRange; label: string }[] = [
  { id: '24h', label: '24H' },
  { id: '7d', label: '7D' },
  { id: '30d', label: '30D' },
  { id: 'all', label: '全部' },
]

export function filterCurveByRange(points: readonly EquityPoint[], range: EquityRange): EquityPoint[] {
  if (!points.length || range === 'all') return [...points]
  const latestMs = Date.parse(points[points.length - 1].ts)
  const windowMs = { '24h': 1, '7d': 7, '30d': 30 }[range] * 86_400_000
  const cutoff = latestMs - windowMs
  return points.filter((point) => Date.parse(point.ts) >= cutoff)
}

export function formatMoney(value: number | null | undefined, currency?: string, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const formatted = value.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  return currency ? `${formatted} ${currency}` : formatted
}

export function formatSignedMoney(value: number | null | undefined, currency?: string, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const prefix = value > 0 ? '+' : ''
  return `${prefix}${formatMoney(value, currency, digits)}`
}

export function formatPercent(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—'
  return `${(value * 100).toFixed(digits)}%`
}

export function formatNormalizedWeights(weights: readonly (number | null)[], digits = 2): string[] {
  const sum = weights.reduce<number>((total, weight) => total + (weight ?? 0), 0)
  if (!weights.every((weight) => weight != null) || Math.abs(sum - 1) >= 1e-4) {
    return weights.map((weight) => formatPercent(weight, digits))
  }
  // 先向下取整，再按余数从大到小分配剩余的百分比末位。
  const units = 100 * 10 ** digits
  const quotas = weights.map((weight) => weight / sum * units)
  const rounded = quotas.map(Math.floor)
  const remaining = units - rounded.reduce((total, value) => total + value, 0)
  const order = quotas.map((quota, index) => ({ index, remainder: quota - rounded[index] }))
    .sort((a, b) => b.remainder - a.remainder)
  for (const { index } of order.slice(0, remaining)) rounded[index]++
  return rounded.map((value) => formatPercent(value / units, digits))
}

export function formatSignedPercent(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const pct = value * 100
  return `${pct > 0 ? '+' : ''}${pct.toFixed(digits)}%`
}

export function formatBeijingTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export const RISK_STEPS = [
  { state: 'NORMAL', label: '正常', short: '正常' },
  { state: 'DE_RISK_HALF', label: '半仓降险', short: '半仓' },
  { state: 'REDUCE_ONLY', label: '仅减仓', short: '仅减仓' },
  { state: 'HARD_STOP', label: '熔断', short: '熔断' },
] as const

export function riskStateLabel(state: string): string {
  return RISK_STEPS.find((step) => step.state === state)?.label ?? '未知'
}

export function riskStateTone(state: string): 'positive' | 'warning' | 'negative' | 'muted' {
  if (state === 'NORMAL') return 'positive'
  if (state === 'DE_RISK_HALF' || state === 'REDUCE_ONLY') return 'warning'
  if (state === 'HARD_STOP') return 'negative'
  return 'muted'
}

export function changeColor(value: number | null | undefined) {
  if (!value) return 'text-text-muted'
  return value > 0 ? 'text-positive' : 'text-negative'
}

export function signalBadge(value: number | string | null) {
  const base = 'inline-flex w-fit items-center gap-1.5 rounded-full border px-2 py-0.5 font-semibold'
  if (value === 'DE_RISK_HALF') return base + ' border-border-warning-soft bg-bg-warning-soft text-warning'
  if (!value) return base + ' border-border-subtle text-text-muted'
  if (value === 'NORMAL' || (typeof value === 'number' && value > 0)) {
    return base + ' border-border-positive-soft bg-bg-positive-soft text-positive'
  }
  return base + ' border-border-negative-soft bg-bg-negative-soft text-negative'
}

export function formatLeverage(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  return `${value.toFixed(2)}×`
}

export function leverageRatio(grossNotional: number | null, equity: number | null): number | null {
  if (grossNotional == null || equity == null || !(equity > 0)) return null
  return grossNotional / equity
}

export function leverageCap(strategies: readonly StrategySummary[], equity: number | null): number | null {
  if (equity == null || !(equity > 0)) return null
  const cap = strategies.reduce((total, item) => total + (item.targetNotional ?? 0), 0)
  return cap > 0 ? cap / equity : null
}

export function netBiasLabel(netNotional: number | null, equity: number | null): string | null {
  if (netNotional == null || equity == null || !(equity > 0)) return null
  const share = netNotional / equity
  if (share === 0) return '中性'
  return `${share > 0 ? '偏多' : '偏空'} ${formatPercent(Math.abs(share), 0)}`
}

export function longShortSplit(positions: readonly PositionItem[]): { long: number; short: number } {
  let long = 0
  let short = 0
  for (const position of positions) {
    if (position.notional > 0) long += position.notional
    if (position.notional < 0) short -= position.notional
  }
  return { long, short }
}

export function totalNotional(positions: readonly PositionItem[]): number {
  return positions.reduce((total, position) => total + Math.abs(position.notional), 0)
}

export function unrealizedPnlTotal(positions: readonly PositionItem[]): number | null {
  const known = positions.flatMap((position) => (position.unrealizedPnl == null ? [] : [position.unrealizedPnl]))
  if (known.length === 0) return null
  return known.reduce((total, value) => total + value, 0)
}

export function signedWeight(driver: Pick<PositionDriver, 'weight' | 'direction'>): number {
  return driver.direction === 'short' ? -Math.abs(driver.weight) : Math.abs(driver.weight)
}

export function driverAmount(driver: Pick<PositionDriver, 'weight' | 'direction'>, equity: number | null): number | null {
  if (equity == null || !Number.isFinite(equity)) return null
  return signedWeight(driver) * equity
}

export function referencePrice(position: Pick<PositionItem, 'markPrice' | 'quantity' | 'notional'>): number | null {
  if (position.markPrice != null || position.quantity === 0 || position.notional === 0) return null
  return Math.abs(position.notional / position.quantity)
}

export function drawdownSeries(points: readonly EquityPoint[], peakEquity: number | null): number[] {
  const fixedPeak = peakEquity != null && peakEquity > 0 ? peakEquity : null
  let runningPeak = fixedPeak ?? -Infinity
  return points.map((point) => {
    runningPeak = Math.max(runningPeak, point.equity)
    if (!(runningPeak > 0)) return 0
    return Math.min(0, point.equity / runningPeak - 1)
  })
}

// 子策略色板按 children 顺序循环取用；类名必须写成字面量，Tailwind 才扫得到。
export const LEG_DOT_CLASSES = [
  'bg-leg-1', 'bg-leg-2', 'bg-leg-3', 'bg-leg-4', 'bg-leg-5', 'bg-leg-6', 'bg-leg-7', 'bg-leg-8',
]

export const LEG_FILL_CLASSES = [
  'fill-leg-1', 'fill-leg-2', 'fill-leg-3', 'fill-leg-4', 'fill-leg-5', 'fill-leg-6', 'fill-leg-7', 'fill-leg-8',
]
