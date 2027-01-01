import { drawdownSeries, formatSignedPercent } from '@/lib/portfolio'
import type { EquityPoint } from '@/hooks/api/usePortfolio'

interface Props {
  points: readonly EquityPoint[]
  peak: number | null
  active?: EquityPoint
}

const WIDTH = 1000
const HEIGHT = 40

export function DrawdownChart({ points, peak, active }: Props) {
  const series = drawdownSeries(points, peak)
  if (series.length < 2) return null
  const depth = Math.max(...series.map((value) => Math.abs(value)), 1e-4)
  const step = WIDTH / (series.length - 1)
  const line = series
    .map((value, index) => {
      const x = (index * step).toFixed(1)
      const y = (1 + Math.abs(value) / depth * (HEIGHT - 2)).toFixed(1)
      return `${index ? 'L' : 'M'}${x} ${y}`
    })
    .join('')
  const activeIndex = active ? points.findIndex((point) => point.ts === active.ts) : -1
  const current = series[activeIndex >= 0 ? activeIndex : series.length - 1]

  return (
    <div className="mt-2">
      <div className="flex items-baseline justify-between gap-3 text-[11px] text-text-muted">
        <span>较峰值回撤</span>
        <span className="font-mono tabular-nums text-negative">{formatSignedPercent(current)}</span>
      </div>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        className="mt-1 block h-10 w-full"
        role="img"
        aria-label="较峰值回撤"
      >
        <rect x="0" y="0" width={WIDTH} height="1" className="fill-border-subtle" />
        <path d={`${line}L${WIDTH} 0L0 0Z`} className="fill-bg-negative-soft" />
        <path d={line} className="fill-none stroke-negative" strokeWidth="1.1" vectorEffect="non-scaling-stroke" />
      </svg>
    </div>
  )
}
