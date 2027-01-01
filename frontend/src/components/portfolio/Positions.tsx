import { Link } from '@tanstack/react-router'
import {
  changeColor,
  driverAmount,
  formatMoney,
  formatSignedMoney,
  formatSignedPercent,
  referencePrice,
  signalBadge,
  signedWeight,
  totalNotional,
  unrealizedPnlTotal,
} from '@/lib/portfolio'
import type { PositionDriver, PositionItem } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  positions: PositionItem[]
  title: string
  currency: string
  equity: number | null
  activeStrategyId?: string
  legColors?: ReadonlyMap<string, string>
}

const columns = '@min-[46rem]:grid-cols-[7rem_minmax(0,1fr)_repeat(5,auto)]'
const cell = 'min-w-0 @min-[46rem]:text-right'
const label = 'text-text-muted @min-[46rem]:sr-only'

export function Positions({ positions, title, currency, equity, activeStrategyId, legColors }: Props) {
  const pnlTotal = unrealizedPnlTotal(positions)
  return (
    <section className="@container">
      <h2 className="font-serif text-lg font-medium">{title}</h2>
      <div className="mt-3 overflow-hidden rounded-xl border border-border-subtle bg-bg-surface">
        <div className={cn(columns, 'hidden gap-x-4 border-b border-border-subtle px-4 py-3 text-xs text-text-muted @min-[46rem]:grid')}>
          <span>合约</span>
          <span>策略</span>
          <span className="text-right">数量</span>
          <span className="text-right">均价</span>
          <span className="text-right">当前价</span>
          <span className="text-right">持仓金额</span>
          <span className="text-right">盈亏</span>
        </div>
        {positions.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-text-muted">暂无持仓</p>
        ) : (
          <ul className="divide-y divide-border-subtle">
            {positions.map((position, index) => {
              const reference = referencePrice(position)
              const isLong = position.notional >= 0
              return (
                <li key={`${position.symbol}-${index}`}>
                  <dl className={cn(columns, 'grid grid-cols-2 gap-x-4 gap-y-3 px-4 py-3.5 text-xs @min-[46rem]:py-3')}>
                    <div className="min-w-0">
                      <dt className={label}>合约</dt>
                      <dd className="flex items-center gap-1.5 font-mono text-sm font-semibold">
                        <span
                          className={cn(
                            'inline-flex size-5 shrink-0 items-center justify-center rounded-full text-[11px]',
                            isLong ? 'bg-bg-positive-soft text-positive' : 'bg-bg-negative-soft text-negative',
                          )}
                        >
                          {isLong ? '多' : '空'}
                        </span>
                        <span className="truncate">{position.symbol}</span>
                      </dd>
                    </div>
                    <div
                      className={cn(
                        'col-span-2 min-w-0 @min-[46rem]:col-span-1',
                        position.drivers.length === 0 && 'hidden @min-[46rem]:block',
                      )}
                    >
                      <dt className={label}>策略</dt>
                      <dd className="flex flex-wrap items-center gap-1.5">
                        {position.drivers.length === 0 ? (
                          <span className="text-text-muted">—</span>
                        ) : (
                          position.drivers.map((driver) => (
                            <DriverChip
                              key={driver.strategyId}
                              driver={driver}
                              equity={equity}
                              active={driver.strategyId === activeStrategyId}
                              color={legColors?.get(driver.strategyId)}
                            />
                          ))
                        )}
                      </dd>
                    </div>
                    <div className={cell}>
                      <dt className={label}>数量</dt>
                      <dd className="font-mono tabular-nums">{formatMoney(position.quantity, undefined, 4)}</dd>
                    </div>
                    <div className={cell}>
                      <dt className={label}>均价</dt>
                      <dd className="font-mono tabular-nums">{formatMoney(position.avgPrice, undefined, 4)}</dd>
                    </div>
                    <div className={cell}>
                      <dt className={label}>当前价</dt>
                      <dd className="font-mono tabular-nums">
                        {reference == null
                          ? formatMoney(position.markPrice, undefined, 4)
                          : <span className="text-[11px] text-text-muted">参考 {formatMoney(reference)}</span>}
                      </dd>
                    </div>
                    <div className={cell}>
                      <dt className={label}>持仓金额</dt>
                      <dd className={cn('font-mono tabular-nums', isLong ? 'text-positive' : 'text-negative')}>
                        {formatSignedMoney(position.notional)}
                      </dd>
                    </div>
                    <div className="col-start-2 row-start-1 min-w-0 @min-[46rem]:col-auto @min-[46rem]:row-auto @min-[46rem]:text-right">
                      <dt className={label}>盈亏</dt>
                      <dd className={cn('font-mono tabular-nums', changeColor(position.unrealizedPnl))}>
                        {formatSignedMoney(position.unrealizedPnl)}
                      </dd>
                    </div>
                  </dl>
                </li>
              )
            })}
          </ul>
        )}
        {positions.length > 0 && (
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-t border-border-subtle px-4 py-3 text-xs text-text-secondary">
            <span>
              {positions.length} 个持仓 · 总持仓{' '}
              <span className="font-mono text-text-primary tabular-nums">{formatMoney(totalNotional(positions))}</span> {currency}
            </span>
            <span>
              浮盈 <span className={cn('font-mono tabular-nums', changeColor(pnlTotal))}>{formatSignedMoney(pnlTotal)}</span>
              {pnlTotal != null && <> {currency}</>}
            </span>
          </div>
        )}
      </div>
    </section>
  )
}

function DriverChip({ driver, equity, active, color }: {
  driver: PositionDriver
  equity: number | null
  active: boolean
  color?: string
}) {
  const weight = signedWeight(driver)
  const amount = driverAmount(driver, equity)
  const content = (
    <>
      {color && <span className={cn('size-1.5 shrink-0 rounded-full', color)} aria-hidden="true" />}
      <span className="truncate">{driver.name}</span>
      <span>{driver.direction === 'short' ? '空' : '多'}</span>
      <span className="font-mono tabular-nums">
        {driver.estimated && '约'}
        {amount == null ? formatSignedPercent(weight, 1) : formatSignedMoney(amount, undefined, 0)}
      </span>
    </>
  )
  const className = cn(signalBadge(weight), 'max-w-full text-[11px]', active && 'ring-2 ring-accent')
  return (
    <>
      <Link
        to="/portfolio/$strategyId"
        params={{ strategyId: driver.strategyId }}
        className={cn(className, 'hidden min-w-11 py-1 @min-[46rem]:flex pointer-coarse:min-h-11')}
      >
        {content}
      </Link>
      <span className={cn(className, '@min-[46rem]:hidden')}>{content}</span>
    </>
  )
}
