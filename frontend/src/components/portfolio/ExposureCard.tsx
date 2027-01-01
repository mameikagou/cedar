import { StrategyLegs } from '@/components/portfolio/StrategyLegs'
import {
  changeColor,
  formatLeverage,
  formatMoney,
  formatPercent,
  formatSignedMoney,
  formatSignedPercent,
  leverageCap,
  leverageRatio,
  longShortSplit,
} from '@/lib/portfolio'
import type { AccountSummary, PositionItem, StrategySummary } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  account: AccountSummary
  positions: readonly PositionItem[]
  topStrategies: readonly StrategySummary[]
  activeStrategy?: StrategySummary
  childStrategies: readonly StrategySummary[]
  onSelect: (strategyId: string) => void
}

export function ExposureCard({ account, positions, topStrategies, activeStrategy, childStrategies, onSelect }: Props) {
  if (!activeStrategy && !positions.length) return null
  const { long, short } = longShortSplit(positions)
  const gross = long + short
  const longShare = gross > 0 ? long / gross * 100 : 0
  const leverage = leverageRatio(account.grossNotional, account.equity)
  const cap = leverageCap(topStrategies, account.equity)
  const maxAbs = Math.max(0, ...positions.map((position) => Math.abs(position.notional)))

  return (
    <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
      {topStrategies.length > 1 && (
        <div role="group" aria-label="策略切换" className="mb-4 flex gap-6 overflow-x-auto border-b border-border-subtle">
          {topStrategies.map((strategy) => (
            <button
              key={strategy.strategyId}
              type="button"
              aria-pressed={strategy === activeStrategy}
              onClick={() => onSelect(strategy.strategyId)}
              className={cn(
                'min-h-11 min-w-11 shrink-0 border-b-2 px-1 text-sm',
                strategy === activeStrategy ? 'border-accent font-medium text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary',
              )}
            >
              {strategy.name}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-2">
        <h2 className="wrap-anywhere font-serif text-lg font-medium">{activeStrategy?.name ?? '持仓结构'}</h2>
        {activeStrategy && (
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-xs text-text-muted">
            <span>{activeStrategy.symbols.length} 个合约</span>
            <span>· 运行收益 <span className={cn('font-mono tabular-nums', changeColor(activeStrategy.periodReturn))}>
              {formatSignedPercent(activeStrategy.periodReturn)}
            </span></span>
            {activeStrategy.capacityVerifiedUsd != null && (
              <span>· 策略容量 {formatMoney(activeStrategy.capacityVerifiedUsd, 'USD', 0)}</span>
            )}
          </div>
        )}
      </div>
      {positions.length > 0 && (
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

          <ul aria-label="持仓结构" className="mt-5 grid gap-x-10 gap-y-2.5 md:grid-cols-2">
            {positions.map((row, index) => {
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
      {childStrategies.length > 0 && (
        <StrategyLegs
          className="mt-5 border-t border-border-subtle pt-5"
          children={childStrategies}
          positions={positions}
          equity={account.equity}
        />
      )}
    </section>
  )
}
