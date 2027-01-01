import { Link } from '@tanstack/react-router'
import {
  changeColor,
  driverAmount,
  formatMoney,
  formatSignedMoney,
  formatSignedPercent,
  referencePrice,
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
                  <dl className={cn(columns, 'grid grid-cols-2 items-start gap-x-4 gap-y-3 px-4 py-3.5 text-xs @min-[46rem]:py-3')}>
                    <div className="min-w-0">
                      <dt className={label}>合约</dt>
                      <dd className="flex items-center gap-1.5">
                        <span className={cn('h-3.5 w-0.5 shrink-0', isLong ? 'bg-positive' : 'bg-negative')} aria-hidden="true" />
                        <span className="truncate font-mono text-sm font-semibold">{position.symbol}</span>
                        <span className={cn('shrink-0 text-[11px] font-medium', isLong ? 'text-positive' : 'text-negative')}>
                          {isLong ? '多' : '空'}
                        </span>
                      </dd>
                    </div>
                    <div
                      className={cn(
                        'col-span-2 min-w-0 @min-[46rem]:col-span-1',
                        position.drivers.length === 0 && 'hidden @min-[46rem]:block',
                      )}
                    >
                      <dt className={label}>策略</dt>
                      <dd className="space-y-1 @min-[46rem]:max-w-60">
                        {position.drivers.length === 0 ? (
                          <span className="text-text-muted">—</span>
                        ) : (
                          position.drivers.map((driver) => (
                            <DriverRow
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

function DriverRow({ driver, equity, active, color }: {
  driver: PositionDriver
  equity: number | null
  active: boolean
  color?: string
}) {
  const content = (
    <>
      <span className={cn(
        'min-w-0 wrap-anywhere underline-offset-4 group-hover:text-text-primary group-hover:underline',
        active ? 'font-medium text-text-primary' : 'text-text-secondary',
      )}>
        {color && <span className={cn('mr-1.5 inline-block size-1.5 rounded-full align-middle', color)} aria-hidden="true" />}
        {driver.name}
      </span>
      <DriverValue driver={driver} equity={equity} />
    </>
  )
  const row = 'items-baseline justify-between gap-3 text-xs leading-snug'
  return (
    <>
      <Link
        to="/portfolio/$strategyId"
        params={{ strategyId: driver.strategyId }}
        className={cn(row, 'group hidden min-w-11 @min-[46rem]:flex pointer-coarse:min-h-11')}
      >
        {content}
      </Link>
      <span className={cn(row, 'flex @min-[46rem]:hidden')}>{content}</span>
    </>
  )
}

export function DriverValue({ driver, equity }: { driver: PositionDriver; equity: number | null }) {
  const amount = driverAmount(driver, equity)
  const value = amount ?? signedWeight(driver)
  return (
    <span className={cn('whitespace-nowrap font-mono tabular-nums', changeColor(value))}>
      {driver.estimated && '约'}
      {amount == null ? formatSignedPercent(value, 1) : formatSignedMoney(amount, undefined, 0)}
    </span>
  )
}
