import { Link } from '@tanstack/react-router'
import type { PositionItem } from '@/hooks/api/usePortfolio'
import { changeColor, formatMoney, formatSignedMoney, formatSignedPercent, signalBadge } from '@/lib/portfolio'
import { cn } from '@/lib/utils'

const columns = '@min-[46rem]:grid-cols-[7rem_1fr_4.75rem_5.25rem_5.25rem_5.25rem_4.5rem]'
const labels = ['合约', '决策策略', '持仓量', '开仓均价', '标记价', '名义敞口', '浮动盈亏']

interface Props {
  positions: PositionItem[]
  title: string
  currency: string
  activeStrategyId?: string
}

export function Positions({ positions, title, currency, activeStrategyId }: Props) {
  return (
    <section aria-label={title} className="@container space-y-3">
      <h2 className="text-sm font-medium">{title} · {currency}</h2>
      <div className="divide-y divide-border-subtle rounded-xl border border-border-subtle bg-bg-surface">
        {!positions.length && <p className="p-6 text-center text-sm text-text-muted">暂无持仓</p>}
        {positions.length > 0 && (
          <div className={cn(columns, 'hidden gap-2 px-4 py-3 text-right text-xs text-text-muted @min-[46rem]:grid')}>
            {labels.map((label, index) => <span key={label} className={index < 2 ? 'text-left' : ''}>{label}</span>)}
          </div>
        )}
        {positions.map((position, rowIndex) => {
          const { symbol, quantity, avgPrice, markPrice, notional, unrealizedPnl, drivers } = position
          const values = [
            [formatSignedMoney(quantity, undefined, 4), changeColor(quantity)],
            [formatMoney(avgPrice, undefined, 4)],
            [markPrice == null && quantity !== 0 && notional !== 0
              ? <span className="text-text-muted">参考 {formatMoney(Math.abs(notional / quantity))}</span>
              : formatMoney(markPrice, undefined, 4)],
            [formatSignedMoney(notional), changeColor(notional)],
            [formatSignedMoney(unrealizedPnl), cn('font-semibold', changeColor(unrealizedPnl))],
          ] as const
          return (
            <dl key={`${position.accountId}:${symbol}:${rowIndex}`} className={cn(columns,
              'grid grid-cols-2 items-center gap-x-2 gap-y-3 p-4 text-xs @min-[46rem]:py-2')}>
              <div>
                <dt className="sr-only">合约</dt>
                <dd className="flex items-center gap-1.5 font-mono font-semibold">
                  {symbol}
                  <span className={cn(signalBadge(quantity), 'px-1.5 font-sans')}>{quantity > 0 ? '多' : '空'}</span>
                </dd>
              </div>
              <div className="col-span-2 @min-[46rem]:col-span-1">
                <dt className="sr-only">决策策略</dt>
                <dd className="flex flex-wrap gap-1.5">
                  {!drivers.length && <span className="text-text-muted">暂无策略归因</span>}
                  {drivers.map((driver, index) => {
                    const signedWeight = driver.direction === 'short' ? -Math.abs(driver.weight) : Math.abs(driver.weight)
                    const chip = (
                      <span className={cn(signalBadge(signedWeight), 'tabular-nums',
                        index > 0 && 'bg-transparent font-normal',
                        activeStrategyId === driver.strategyId && 'ring-2 ring-accent ring-offset-1 ring-offset-bg-surface')}>
                        {driver.name}
                        <span className="font-mono">{driver.estimated && '约'}{formatSignedPercent(signedWeight, 1)}</span>
                      </span>
                    )
                    return (
                      <div key={driver.strategyId}>
                        <span className="@min-[46rem]:hidden">{chip}</span>
                        <Link to="/portfolio/$strategyId" params={{ strategyId: driver.strategyId }}
                          className="hidden min-w-11 items-center py-1 hover:underline pointer-coarse:min-h-11 @min-[46rem]:flex">
                          {chip}
                        </Link>
                      </div>
                    )
                  })}
                </dd>
              </div>
              {values.map(([value, color], index) => (
                <div key={labels[index + 2]} className="even:text-right last:col-start-2 last:row-start-1 last:text-right @min-[46rem]:text-right @min-[46rem]:last:col-auto @min-[46rem]:last:row-auto">
                  <dt className="mb-1 text-text-muted @min-[46rem]:sr-only">{labels[index + 2]}</dt>
                  <dd className={cn('font-mono tabular-nums', color)}>{value}</dd>
                </div>
              ))}
            </dl>
          )
        })}
      </div>
    </section>
  )
}
