import { useMemo, useState } from 'react'
import { Link, useSearch } from '@tanstack/react-router'
import { Moon, RefreshCw, Sun, TreePine } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DrawdownChart } from '@/components/charts/DrawdownChart'
import { EquityChart } from '@/components/charts/EquityChart'
import { WorkspaceSidebar } from '@/components/kline/WorkspaceSidebar'
import { AccountMetrics } from '@/components/portfolio/AccountMetrics'
import { AccountTabs } from '@/components/portfolio/AccountTabs'
import { ExposureCard } from '@/components/portfolio/ExposureCard'
import { Positions } from '@/components/portfolio/Positions'
import { StrategyHistory } from '@/components/portfolio/StrategyHistory'
import { useTheme } from '@/hooks/interaction/useTheme'
import { usePortfolioOverview, type EquityPoint } from '@/hooks/api/usePortfolio'
import {
  EQUITY_RANGES,
  changeColor,
  filterCurveByRange,
  formatBeijingTime,
  formatMoney,
  formatSignedMoney,
  formatSignedPercent,
  legColorsFor,
  type EquityRange,
} from '@/lib/portfolio'
import { cn } from '@/lib/utils'

export function PortfolioView() {
  const { theme, toggle } = useTheme()
  const search = useSearch({ from: '/' })
  const mode = search.mode ?? 'paper'
  const overview = usePortfolioOverview(mode, search.account_id)
  const { data } = overview
  const account = data?.accounts.find((item) => item.accountId === data.selectedAccountId)
  const [strategyId, setStrategyId] = useState<string>()
  const topStrategies = data?.strategies.filter((strategy) => strategy.parentId == null) ?? []
  const activeStrategy = topStrategies.find((strategy) => strategy.strategyId === strategyId) ?? topStrategies[0]
  const childStrategies = data?.strategies.filter((strategy) => strategy.parentId === activeStrategy?.strategyId) ?? []
  const [range, setRange] = useState<EquityRange>('all')
  const [hovered, setHovered] = useState<EquityPoint>()
  const curve = useMemo(
    () => filterCurveByRange(data?.equityCurve ?? [], range),
    [data?.equityCurve, range],
  )
  const point = hovered && curve.includes(hovered) ? hovered : curve.at(-1)
  const start = curve[0]?.equity
  const delta = point && start != null && start > 0 ? point.equity - start : null

  return (
    <div className="min-h-dvh bg-bg-canvas">
      <WorkspaceSidebar />
      <div className="min-w-0 lg:ml-(--workspace-sidebar-width)">
        <header className="flex min-h-16 flex-wrap items-center justify-between gap-1 border-b border-border-subtle bg-bg-surface px-3 sm:px-7">
          <Link to="/kline" className="flex min-h-11 min-w-11 items-center gap-2 text-sm text-accent lg:hidden">
            <TreePine size={20} className="hidden sm:block" />K 线
          </Link>
          <span className="hidden text-sm text-text-secondary lg:block">组合监控</span>
          <div className="flex items-center gap-1">
            <nav aria-label="账户类型" className="flex gap-2">
              {(['paper', 'live'] as const).map((item) => (
                <Link key={item} to="/" search={item === 'live' ? { mode: item } : {}}
                  activeOptions={{ exact: true }}
                  className={cn('flex min-h-11 min-w-11 items-center justify-center border-b-2 px-2 text-xs font-medium',
                    mode === item ? 'border-accent text-text-primary' : 'border-transparent text-text-muted hover:text-text-primary')}>
                  {item === 'paper' ? '模拟盘' : '实盘'}
                </Link>
              ))}
            </nav>
            <Button variant="ghost" size="icon" onClick={toggle} aria-label={theme === 'light' ? '切换深色模式' : '切换浅色模式'}>
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
            </Button>
            <Button variant="ghost" size="icon" disabled={overview.isFetching} onClick={() => void overview.refetch()} aria-label="刷新组合">
              <RefreshCw size={17} className={cn(overview.isFetching && 'animate-spin')} />
            </Button>
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-3 py-5 sm:px-7 sm:py-7">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h1 className="font-serif text-2xl font-medium tracking-tight sm:text-3xl">
              {mode === 'paper' ? '模拟盘总览' : '实盘总览'}
            </h1>
            {account && <time className={cn('text-xs', account.stale ? 'text-error' : 'text-text-muted')}>
              {account.stale ? '数据延迟 · ' : ''}截至 {formatBeijingTime(account.sampledAt)}
            </time>}
          </div>
          {data && <div className="mt-3"><AccountTabs accounts={data.accounts} selectedId={data.selectedAccountId} mode={mode} /></div>}

          {overview.isError && (
            <div role="alert" className="mt-5 flex items-center justify-between gap-2 rounded-xl border border-border-subtle bg-bg-surface p-4 text-sm">
              组合数据暂时不可用。
              <Button variant="outline" onClick={() => void overview.refetch()}>重试</Button>
            </div>
          )}
          {overview.isPending && <p role="status" className="py-16 text-center text-sm text-text-muted">正在加载组合…</p>}
          {data && !account && (
            <p className="mt-5 rounded-xl border border-border-subtle bg-bg-surface py-16 text-center text-sm text-text-muted">
              {mode === 'live' ? '暂无实盘数据' : '暂无模拟盘数据'}
            </p>
          )}

          {data && account && (
            <div className="mt-5 space-y-5">
              <section aria-label="账户净值" className="rounded-xl border border-border-subtle bg-bg-surface">
                <div className="grid gap-5 border-b border-border-subtle p-4 sm:p-6 xl:grid-cols-[minmax(0,19rem)_minmax(0,1fr)]">
                  <div>
                    <p className="text-sm text-text-muted">{account.name}</p>
                    <p className="mt-2 font-serif text-4xl font-medium tabular-nums sm:text-[44px]">
                      {formatMoney(account.equity)} <span className="font-mono text-sm text-text-muted">{account.currency}</span>
                    </p>
                    <p className="mt-2 text-xs text-text-muted">峰值 {formatMoney(account.peakEquity)}</p>
                  </div>
                  <AccountMetrics account={account} />
                </div>
                <div className="p-4 sm:p-6">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-medium">净值走势</h2>
                      {point && <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs tabular-nums">
                        <span className="text-text-muted">{formatBeijingTime(point.ts)}</span>
                        <span>{formatMoney(point.equity)}</span>
                        {delta != null && (
                          <span className={cn('font-mono font-medium tabular-nums', changeColor(delta))}>
                            {formatSignedMoney(delta)} ({formatSignedPercent(delta / start)})
                          </span>
                        )}
                      </p>}
                    </div>
                    <div className="flex rounded-lg bg-bg-canvas p-1">
                      {EQUITY_RANGES.map(({ id, label }) => (
                        <button key={id} type="button" aria-pressed={range === id}
                          onClick={() => { setHovered(undefined); setRange(id) }}
                          className={cn('min-h-11 min-w-11 rounded-md px-3 font-mono text-xs',
                            range === id ? 'bg-bg-surface font-medium text-accent' : 'text-text-muted hover:text-text-primary')}>
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>
                  {curve.length >= 2 ? (
                    <>
                      <EquityChart points={curve} theme={theme} onHover={setHovered} peak={account.peakEquity} />
                      <DrawdownChart points={curve} peak={account.peakEquity} active={point} />
                    </>
                  ) : <p className="py-12 text-center text-sm text-text-muted">该时段暂无连续净值</p>}
                </div>
              </section>

              <ExposureCard
                account={account}
                positions={data.positions}
                topStrategies={topStrategies}
                activeStrategy={activeStrategy}
                childStrategies={childStrategies}
                onSelect={setStrategyId}
              />
              <Positions
                positions={data.positions}
                title="当前持仓"
                currency={account.currency}
                equity={account.equity}
                legColors={legColorsFor(childStrategies)}
              />
              {activeStrategy?.history && <StrategyHistory history={activeStrategy.history} />}
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
