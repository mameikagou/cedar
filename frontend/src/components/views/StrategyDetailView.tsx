import { useMemo } from 'react'
import { Link } from '@tanstack/react-router'
import { ArrowLeft, Moon, RefreshCw, Sun } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { WorkspaceSidebar } from '@/components/kline/WorkspaceSidebar'
import { Positions } from '@/components/portfolio/Positions'
import { StrategyHistory } from '@/components/portfolio/StrategyHistory'
import { StrategyLegs } from '@/components/portfolio/StrategyLegs'
import { useTheme } from '@/hooks/interaction/useTheme'
import type { StrategyDetail } from '@/hooks/api/usePortfolio'
import {
  LEG_DOT_CLASSES,
  changeColor,
  formatBeijingTime,
  formatMoney,
  formatPercent,
  formatSignedPercent,
} from '@/lib/portfolio'
import { cn } from '@/lib/utils'

interface Props {
  data?: StrategyDetail
  loading: boolean
  refreshing: boolean
  error?: string
  onRefresh: () => void
}

export function StrategyDetailView({ data, loading, refreshing, error, onRefresh }: Props) {
  const { theme, toggle } = useTheme()
  const strategy = data?.strategy
  const parent = strategy?.parentId
  const legColors = useMemo(
    () => new Map((data?.children ?? []).map((child, index) => [
      child.strategyId,
      LEG_DOT_CLASSES[index % LEG_DOT_CLASSES.length],
    ])),
    [data?.children],
  )
  const backClass = 'flex min-h-11 items-center gap-2 text-sm text-text-secondary hover:text-accent'

  return (
    <div className="min-h-dvh bg-bg-canvas">
      <WorkspaceSidebar />
      <div className="min-w-0 lg:ml-(--workspace-sidebar-width)">
        <header className="flex min-h-16 items-center justify-between gap-2 border-b border-border-subtle bg-bg-surface px-4 sm:px-7">
          {parent ? (
            <Link to="/portfolio/$strategyId" params={{ strategyId: parent }} className={backClass}>
              <ArrowLeft size={18} />返回组合
            </Link>
          ) : (
            <Link to="/" search={{ mode: strategy?.mode === 'live' ? 'live' : undefined, account_id: strategy?.accountId }} className={backClass}>
              <ArrowLeft size={18} />返回总览
            </Link>
          )}
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="icon" onClick={toggle} aria-label={theme === 'light' ? '切换深色模式' : '切换浅色模式'}>
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
            </Button>
            <Button variant="ghost" size="icon" disabled={refreshing} onClick={onRefresh} aria-label="刷新策略详情">
              <RefreshCw size={17} className={cn(refreshing && 'animate-spin')} />
            </Button>
          </div>
        </header>

        <main className="mx-auto max-w-4xl space-y-6 px-3 py-5 sm:px-7 sm:py-7">
          {loading && <p role="status" className="py-16 text-center text-sm text-text-muted">正在加载策略详情…</p>}
          {error && <p role="alert" className="py-8 text-center text-sm text-text-secondary">{error}</p>}
          {data && strategy && (
            <>
              <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
                <div className="flex flex-wrap justify-between gap-2 text-xs text-text-muted">
                  <span>{data.account.name}</span>
                  <time className={cn(data.account.stale && 'text-error')}>
                    {data.account.stale ? '数据延迟 · ' : ''}截至 {formatBeijingTime(data.account.sampledAt)}
                  </time>
                </div>
                <h1 className="mt-3 font-serif text-2xl font-medium sm:text-3xl">{strategy.name}</h1>
                <dl className={cn('mt-5 grid grid-cols-2 gap-4 text-xs text-text-muted', !parent && 'sm:grid-cols-4')}>
                  <div>
                    <dt>{parent ? '预算权重' : '当前资金'}</dt>
                    <dd className="mt-1 font-mono text-base text-text-primary">
                      {parent ? formatPercent(strategy.budgetWeight) : formatMoney(strategy.allocatedCapital)}
                    </dd>
                  </div>
                  <div>
                    <dt>仓位上限 · {strategy.currency}</dt>
                    <dd className="mt-1 font-mono text-base text-text-primary">{formatMoney(strategy.targetNotional)}</dd>
                  </div>
                  {!parent && (
                    <>
                      <div>
                        <dt>当前持仓</dt>
                        <dd className="mt-1 font-mono text-base text-text-primary">{formatMoney(strategy.actualNotional)}</dd>
                      </div>
                      <div>
                        <dt>运行收益</dt>
                        <dd className={cn('mt-1 font-mono text-base', changeColor(strategy.periodReturn))}>
                          {formatSignedPercent(strategy.periodReturn)}
                        </dd>
                      </div>
                    </>
                  )}
                </dl>
                <div className="mt-5 flex flex-wrap gap-1.5">
                  {strategy.symbols.map((symbol) => (
                    <span key={symbol} className="rounded-md bg-bg-canvas px-2 py-1 font-mono text-xs text-text-secondary">{symbol}</span>
                  ))}
                </div>
              </section>

              {data.history && <StrategyHistory history={data.history} />}
              {data.children.length > 0 && (
                <StrategyLegs children={data.children} positions={data.positions} equity={data.account.equity ?? null} />
              )}
              <Positions
                positions={data.positions}
                currency={data.account.currency}
                equity={data.account.equity ?? null}
                activeStrategyId={parent ? strategy.strategyId : undefined}
                legColors={legColors}
                title={parent ? '组合中相关合约的持仓' : '组合持仓'}
              />
            </>
          )}
        </main>
      </div>
    </div>
  )
}
