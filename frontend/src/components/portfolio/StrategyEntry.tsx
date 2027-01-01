import { Link } from '@tanstack/react-router'
import { ChevronRight } from 'lucide-react'
import { changeColor, formatMoney, formatSignedPercent } from '@/lib/portfolio'
import type { StrategySummary } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  strategies: readonly StrategySummary[]
}

export function StrategyEntry({ strategies }: Props) {
  return (
    <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
      <h2 className="font-serif text-lg font-medium">策略</h2>
      {strategies.length === 0 ? (
        <p className="mt-3 text-sm text-text-muted">暂无策略</p>
      ) : (
        <ul className="mt-3 divide-y divide-border-subtle">
          {strategies.map((strategy) => (
            <li key={strategy.strategyId}>
              <Link
                to="/portfolio/$strategyId"
                params={{ strategyId: strategy.strategyId }}
                className="flex flex-col gap-3 py-3.5 transition-colors first:pt-1 last:pb-1 hover:text-accent sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-serif text-base font-medium">{strategy.name}</p>
                  <p className="mt-1 text-xs text-text-muted">{strategy.symbols.length} 个合约</p>
                </div>
                <dl className="grid grid-cols-3 gap-x-5 text-xs sm:shrink-0">
                  <div>
                    <dt className="text-text-muted">当前资金</dt>
                    <dd className="mt-1 font-mono text-sm tabular-nums">{formatMoney(strategy.allocatedCapital)}</dd>
                  </div>
                  <div>
                    <dt className="text-text-muted">运行收益</dt>
                    <dd className={cn('mt-1 font-mono text-sm tabular-nums', changeColor(strategy.periodReturn))}>
                      {formatSignedPercent(strategy.periodReturn)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-muted">策略容量</dt>
                    <dd className="mt-1 font-mono text-sm tabular-nums">
                      {strategy.capacityVerifiedUsd == null ? '未测定' : formatMoney(strategy.capacityVerifiedUsd)}
                    </dd>
                  </div>
                </dl>
                <ChevronRight size={18} className="hidden shrink-0 text-accent sm:block" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
