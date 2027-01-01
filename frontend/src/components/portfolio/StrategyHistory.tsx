import { changeColor, formatPercent, formatSignedPercent } from '@/lib/portfolio'
import type { StrategyHistory as History } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  history: History
}

export function StrategyHistory({ history }: Props) {
  const maxAbs = Math.max(...history.yearly.map((row) => Math.abs(row.totalReturn)), 1e-4)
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
        <ul className="mt-6 flex gap-3">
          {history.yearly.map((row) => {
            const height = Math.abs(row.totalReturn) / maxAbs * 100
            return (
              <li key={row.year} className="flex min-w-0 flex-1 flex-col">
                <span className={cn('font-mono text-[11px] tabular-nums sm:text-xs', changeColor(row.totalReturn))}>
                  {formatSignedPercent(row.totalReturn, 1)}
                </span>
                <svg viewBox="0 0 1 100" preserveAspectRatio="none" className="mx-auto mt-1.5 block h-28 w-9" aria-hidden="true">
                  <rect
                    x="0"
                    y={100 - height}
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
