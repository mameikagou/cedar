import type { EquityPoint } from '@/hooks/api/usePortfolio'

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

export function riskStateLabel(state: string): string {
  if (state === 'NORMAL') return '正常'
  if (state === 'DE_RISK_HALF') return '半仓降险'
  if (state === 'REDUCE_ONLY') return '仅减仓'
  if (state === 'HARD_STOP') return '熔断'
  return '未知'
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
