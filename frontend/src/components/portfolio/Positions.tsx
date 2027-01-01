import type { PositionItem } from '@/hooks/api/usePortfolio'
import { changeColor, formatMoney, formatSignedMoney } from '@/lib/portfolio'
import { cn } from '@/lib/utils'

const labels = ['合约', '持仓量', '开仓均价', '标记价', '名义敞口', '浮动盈亏']

export function Positions({ positions, title }: { positions: PositionItem[]; title: string }) {
  return (
    <section aria-label={title} className="space-y-3">
      <h2 className="text-sm font-medium">{title} · USDT</h2>
      <div className="divide-y divide-border-subtle rounded-xl border border-border-subtle bg-bg-surface">
        {!positions.length && <p className="p-6 text-center text-sm text-text-muted">暂无持仓</p>}
        {positions.length > 0 && (
          <div className="hidden grid-cols-6 gap-2 px-5 py-3 text-right text-xs text-text-muted md:grid">
            {labels.map((label) => <span key={label} className="first:text-left">{label}</span>)}
          </div>
        )}
        {positions.map((position, rowIndex) => {
          const { symbol, quantity, avgPrice, markPrice, notional, unrealizedPnl } = position
          const values = [
            symbol, formatSignedMoney(quantity, undefined, 4), formatMoney(avgPrice, undefined, 4),
            markPrice == null && quantity !== 0
              ? <span className="text-text-muted" title="暂无实时标记价，按最新订单参考价估算名义敞口">参考 {formatMoney(notional / quantity)}</span>
              : formatMoney(markPrice, undefined, 4),
            formatSignedMoney(notional), formatSignedMoney(unrealizedPnl),
          ]
          return (
            <dl key={`${position.accountId}:${symbol}:${rowIndex}`} className="grid grid-cols-2 gap-x-2 gap-y-3 px-4 py-4 text-xs md:grid-cols-6 md:px-5">
              {values.map((value, index) => (
                <div key={labels[index]} className="even:text-right md:text-right md:first:text-left">
                  <dt className="mb-1 text-text-muted md:sr-only">{labels[index]}</dt>
                  <dd className={cn('font-mono tabular-nums', index === 1 && changeColor(quantity), index === 5 && changeColor(unrealizedPnl))}>{value}</dd>
                </div>
              ))}
            </dl>
          )
        })}
      </div>
    </section>
  )
}
