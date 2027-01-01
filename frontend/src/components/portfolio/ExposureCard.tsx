import {
  formatLeverage,
  formatMoney,
  formatPercent,
  formatSignedMoney,
  leverageCap,
  leverageRatio,
  longShortSplit,
} from '@/lib/portfolio'
import type { AccountSummary, PositionItem, StrategySummary } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  account: AccountSummary
  positions: readonly PositionItem[]
  strategies: readonly StrategySummary[]
}

export function ExposureCard({ account, positions, strategies }: Props) {
  const { long, short } = longShortSplit(positions)
  const gross = long + short
  const longShare = gross > 0 ? long / gross * 100 : 0
  const leverage = leverageRatio(account.grossNotional, account.equity)
  const cap = leverageCap(strategies, account.equity)
  const rows = [...positions].sort((a, b) => Math.abs(b.notional) - Math.abs(a.notional))
  const maxAbs = rows.length ? Math.abs(rows[0].notional) : 0

  return (
    <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
      <h2 className="font-serif text-lg font-medium">持仓结构</h2>
      {rows.length === 0 ? (
        <p className="mt-3 text-sm text-text-muted">暂无持仓</p>
      ) : (
        <>
          <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="mt-4 block h-1.5 w-full" aria-hidden="true">
            <rect x="0" y="0" width={longShare} height="1" className="fill-positive" />
            <rect x={longShare} y="0" width={100 - longShare} height="1" className="fill-negative" />
          </svg>
          <div className="mt-2 flex justify-between gap-3 text-xs">
            <span className="text-positive">
              多 {formatMoney(long, undefined, 0)} · {formatPercent(gross > 0 ? long / gross : null, 1)}
            </span>
            <span className="text-negative">
              空 {formatMoney(short, undefined, 0)} · {formatPercent(gross > 0 ? short / gross : null, 1)}
            </span>
          </div>

          <div className="mt-5 flex flex-wrap items-baseline justify-between gap-2 text-xs text-text-secondary">
            <span>
              当前杠杆 <span className="font-mono text-sm text-text-primary tabular-nums">{formatLeverage(leverage)}</span>
            </span>
            {cap != null && <span>上限 {formatLeverage(cap)}</span>}
          </div>
          {cap != null && leverage != null && (
            <div className="relative mt-2 h-[3px] w-full bg-bg-selected">
              <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="block h-full w-full" aria-hidden="true">
                <rect x="0" y="0" width={Math.min(100, leverage / cap * 100)} height="1" className="fill-accent" />
              </svg>
              <span className="absolute -inset-y-[3px] right-0 w-px bg-text-muted" aria-hidden="true" />
            </div>
          )}

          <ul className="mt-5 space-y-2.5">
            {rows.map((row, index) => {
              const width = maxAbs > 0 ? Math.abs(row.notional) / maxAbs * 50 : 0
              return (
                <li
                  key={`${row.symbol}-${index}`}
                  className="grid grid-cols-[5.5rem_minmax(0,1fr)_5rem] items-center gap-3 text-xs"
                >
                  <span className="truncate font-mono text-text-secondary">{row.symbol}</span>
                  <span className="relative block h-1.5 w-full">
                    <span className="absolute -inset-y-[2px] left-1/2 w-px bg-border-subtle" aria-hidden="true" />
                    <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="block h-full w-full" aria-hidden="true">
                      <rect
                        x={row.notional >= 0 ? 50 : 50 - width}
                        y="0"
                        width={width}
                        height="1"
                        className={row.notional >= 0 ? 'fill-positive' : 'fill-negative'}
                      />
                    </svg>
                  </span>
                  <span className={cn('text-right font-mono tabular-nums', row.notional >= 0 ? 'text-positive' : 'text-negative')}>
                    {formatSignedMoney(row.notional, undefined, 0)}
                  </span>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </section>
  )
}
