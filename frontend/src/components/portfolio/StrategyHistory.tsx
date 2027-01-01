import { changeColor, formatPercent, formatSignedPercent } from '@/lib/portfolio'
import type { StrategyHistory as History } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  history: History
}

export function StrategyHistory({ history }: Props) {
  const maxAbs = Math.max(...history.yearly.map((row) => Math.abs(row.totalReturn)), 1e-4)
  const hasNegative = history.yearly.some((row) => row.totalReturn < 0)
  // 有负收益年份时以 0 为基准线上下分列，全正年份保持底部齐平向上。
  const baseline = hasNegative ? 50 : 100
  const span = hasNegative ? 50 : 100
  return (
    <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-serif text-lg font-medium">{history.basis}</h2>
        <span className="text-xs text-text-muted">{history.startDate} – {history.endDate}</span>
      </div>
      <dl className="mt-4 grid grid-cols-3 gap-2 text-xs text-text-muted">
        <div>
          <dt>年化收益</dt>
          <dd className={cn('mt-1 font-mono text-base sm:text-lg', changeColor(history.cagr))}>{formatSignedPercent(history.cagr)}</dd>
        </div>
        <div>
          <dt>夏普比率</dt>
          <dd className="mt-1 font-mono text-base text-text-primary sm:text-lg">{history.sharpe?.toFixed(2) ?? '—'}</dd>
        </div>
        <div>
          <dt>最大回撤</dt>
          <dd className="mt-1 font-mono text-base text-negative sm:text-lg">{formatPercent(history.maxDrawdown)}</dd>
        </div>
      </dl>

      {history.yearly.length > 0 && (
        <div className="mt-6 overflow-x-auto">
          <ul className="flex gap-2 sm:gap-3">
            {history.yearly.map((row) => {
              const height = Math.abs(row.totalReturn) / maxAbs * span
              const top = row.totalReturn >= 0 ? baseline - height : baseline
              return (
                <li key={row.year} className="flex min-w-12 flex-1 flex-col items-center text-center">
                  <span className={cn('font-mono text-[11px] tabular-nums sm:text-xs', changeColor(row.totalReturn))}>
                    {formatSignedPercent(row.totalReturn, 1)}
                  </span>
                  <svg
                    viewBox="0 0 1 100"
                    preserveAspectRatio="none"
                    className="mx-auto mt-1.5 block h-28 w-full max-w-9"
                    aria-hidden="true"
                  >
                    {hasNegative && (
                      <line
                        x1="0"
                        x2="1"
                        y1={baseline}
                        y2={baseline}
                        className="stroke-border-subtle"
                        strokeWidth="1"
                        vectorEffect="non-scaling-stroke"
                      />
                    )}
                    <rect
                      x="0"
                      y={top}
                      width="1"
                      height={height}
                      className={row.totalReturn >= 0 ? 'fill-positive' : 'fill-negative'}
                    />
                  </svg>
                  <span className="mt-2 font-mono text-xs font-medium">{row.year}</span>
                  <span className="mt-1 text-[10px] leading-tight text-text-muted sm:text-[11px]">
                    夏普 {row.sharpe?.toFixed(2) ?? '—'}<br />回撤 {formatPercent(row.maxDrawdown, 1)}
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        {history.halves.map((half) => (
          <div key={half.label} className="rounded-lg bg-bg-canvas p-3 text-xs">
            <h3 className="flex items-baseline justify-between gap-2 font-medium">
              <span>{half.label}年化收益</span>
              <span className={cn('font-mono', changeColor(half.cagr))}>{formatSignedPercent(half.cagr)}</span>
            </h3>
            <p className="mt-2 text-text-muted">{half.startDate} – {half.endDate}</p>
            <p className="mt-1 text-text-secondary">夏普 {half.sharpe?.toFixed(2) ?? '—'} · 最大回撤 {formatPercent(half.maxDrawdown)}</p>
          </div>
        ))}
      </div>
    </section>
  )
}
