import { Link } from '@tanstack/react-router'
import { ChevronRight } from 'lucide-react'
import {
  LEG_DOT_CLASSES,
  LEG_FILL_CLASSES,
  driverAmount,
  formatMoney,
  formatNormalizedWeights,
  formatSignedMoney,
  formatSignedPercent,
  signedWeight,
} from '@/lib/portfolio'
import type { PositionItem, StrategySummary } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  children: readonly StrategySummary[]
  positions: readonly PositionItem[]
  equity: number | null
}

interface Chip {
  key: string
  symbol: string
  direction: string
  estimated: boolean
  amount: number | null
  weight: number
}

export function StrategyLegs({ children, positions, equity }: Props) {
  const weights = formatNormalizedWeights(children.map((child) => child.budgetWeight))
  const totalWeight = children.reduce((total, child) => total + (child.budgetWeight ?? 0), 0)
  const share = (child: StrategySummary) => (totalWeight > 0 ? (child.budgetWeight ?? 0) / totalWeight * 100 : 0)

  return (
    <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
      <h2 className="font-serif text-lg font-medium">子策略权重</h2>
      <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="mt-4 block h-1 w-full" aria-hidden="true">
        {children.map((child, index) => (
          <rect
            key={child.strategyId}
            x={children.slice(0, index).reduce((offset, item) => offset + share(item), 0)}
            y="0"
            width={share(child)}
            height="1"
            className={LEG_FILL_CLASSES[index % LEG_FILL_CLASSES.length]}
          />
        ))}
      </svg>
      <ul className="mt-3 divide-y divide-border-subtle">
        {children.map((child, index) => (
          <li key={child.strategyId}>
            <Link
              to="/portfolio/$strategyId"
              params={{ strategyId: child.strategyId }}
              className="grid gap-x-4 gap-y-2 py-3.5 transition-colors hover:text-accent sm:grid-cols-[minmax(0,1.5fr)_8rem_minmax(0,1.6fr)] sm:items-center"
            >
              <div className="min-w-0">
                <span className="flex items-center gap-2">
                  <span className={cn('size-2 shrink-0 rounded-full', LEG_DOT_CLASSES[index % LEG_DOT_CLASSES.length])} aria-hidden="true" />
                  <span className="truncate text-sm font-medium">{child.name}</span>
                </span>
                <span className="mt-1 block truncate font-mono text-[11px] text-text-muted">{child.symbols.join(' · ')}</span>
              </div>
              <div className="sm:text-right">
                <span className="block font-mono text-sm tabular-nums">{weights[index]}</span>
                {child.budgetWeight != null && (
                  <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="mt-1.5 block h-[3px] w-full" aria-hidden="true">
                    <rect width="100" height="1" className="fill-border-subtle" />
                    <rect width={Math.min(100, Math.max(0, child.budgetWeight * 100))} height="1" className="fill-accent" />
                  </svg>
                )}
                <span className="mt-1 block text-[11px] text-text-muted">仓位上限 {formatMoney(child.targetNotional, child.currency, 0)}</span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <LegChips legId={child.strategyId} positions={positions} equity={equity} />
                <ChevronRight size={15} className="ml-auto shrink-0 text-text-muted" aria-hidden="true" />
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

function LegChips({ legId, positions, equity }: { legId: string; positions: readonly PositionItem[]; equity: number | null }) {
  const chips: Chip[] = positions.flatMap((position) => position.drivers
    .filter((driver) => driver.strategyId === legId)
    .map((driver) => ({
      key: `${position.symbol}-${driver.strategyId}`,
      symbol: position.symbol,
      direction: driver.direction === 'short' ? '空' : '多',
      estimated: driver.estimated,
      amount: driverAmount(driver, equity),
      weight: signedWeight(driver),
    })))
  if (chips.length === 0) {
    return <span className="text-[11px] text-text-muted">当前无持仓由该策略驱动</span>
  }
  return (
    <>
      {chips.map((chip) => (
        <span
          key={chip.key}
          className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle px-2 py-0.5 text-[11px]"
        >
          <span className="font-mono">{chip.symbol}</span>
          <span>{chip.direction}</span>
          <span className="font-mono tabular-nums">
            {chip.estimated && '约'}
            {chip.amount == null ? formatSignedPercent(chip.weight, 1) : formatSignedMoney(chip.amount, undefined, 0)}
          </span>
        </span>
      ))}
    </>
  )
}
