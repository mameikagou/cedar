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
  if (state === 'REDUCE_ONLY') return '只减仓'
  if (state === 'HARD_STOP') return '停止交易'
  return '未知'
}

export function changeColor(value: number | null | undefined) {
  if (!value) return 'text-text-muted'
  return value > 0 ? 'text-(--chart-up)' : 'text-(--chart-down)'
}
