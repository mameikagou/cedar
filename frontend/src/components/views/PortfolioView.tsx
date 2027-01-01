import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { ChevronRight, Moon, RefreshCw, Sun, TreePine } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { EquityChart } from '@/components/charts/EquityChart'
import { WorkspaceSidebar } from '@/components/kline/WorkspaceSidebar'
import { Positions } from '@/components/portfolio/Positions'
import { useTheme } from '@/hooks/interaction/useTheme'
import { usePortfolioOverview, type EquityPoint } from '@/hooks/api/usePortfolio'
import {
  changeColor, EQUITY_RANGES, filterCurveByRange, formatBeijingTime, formatMoney,
  formatPercent, formatSignedMoney, formatSignedPercent, riskStateLabel, signalBadge, type EquityRange,
} from '@/lib/portfolio'
import { cn } from '@/lib/utils'

export function PortfolioView() {
  const { theme, toggle } = useTheme()
  const search = useSearch({ from: '/' })
  const navigate = useNavigate({ from: '/' })
  const mode = search.mode ?? 'paper'
  const overview = usePortfolioOverview(mode, search.account_id)
  const { data } = overview
  const account = data?.accounts.find((item) => item.accountId === data.selectedAccountId)
  const [range, setRange] = useState<EquityRange>('all')
  const [hovered, setHovered] = useState<EquityPoint>()
  const curve = useMemo(
    () => filterCurveByRange(data?.equityCurve ?? [], range),
    [data?.equityCurve, range],
  )
  const point = hovered && curve.includes(hovered) ? hovered : curve.at(-1)
  const start = curve[0]?.equity
  const delta = point && start != null && start > 0 ? point.equity - start : null
  const metrics = account ? [
    [account.retPrimaryLabel ?? '收益', formatSignedPercent(account.retPrimary), signalBadge(account.retPrimary)],
    ['较峰值回撤', formatPercent(account.ddFromPeak), (account.ddFromPeak ?? 0) < 0 ? 'text-warning' : ''],
    ['维持保证金率', formatPercent(account.mmr)],
    ['风控状态', riskStateLabel(account.riskState), cn(signalBadge(account.riskState),
      'font-sans before:size-1.5 before:rounded-full before:bg-current')],
    ['名义总敞口', formatMoney(account.grossNotional)],
    ['净敞口', formatSignedMoney(account.netNotional), changeColor(account.netNotional)],
  ] : []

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
            <nav aria-label="账户类型" className="flex rounded-full border border-border-subtle bg-bg-canvas p-0.5">
              {(['paper', 'live'] as const).map((item) => (
                <Link key={item} to="/" search={item === 'live' ? { mode: item } : {}}
                  activeOptions={{ exact: true }}
                  className={cn('flex min-h-11 min-w-11 items-center justify-center rounded-full px-3 text-xs font-medium',
                    mode === item ? 'bg-accent text-text-inverse' : 'text-text-muted hover:text-text-primary')}>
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

        <main className="mx-auto max-w-6xl space-y-5 px-3 py-5 sm:px-7 sm:py-7">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h1 className="font-serif text-2xl font-medium tracking-tight sm:text-3xl">
              {mode === 'paper' ? '模拟盘总览' : '实盘总览'}
            </h1>
            {data && data.accounts.length > 1 && (
              <select aria-label="选择账户" className="min-h-11 max-w-full rounded-lg border border-border-subtle bg-bg-surface px-3 text-sm"
                value={data.selectedAccountId ?? ''}
                onChange={(event) => void navigate({ search: { ...search, account_id: event.target.value } })}>
                {!account && <option value="" disabled>选择账户</option>}
                {data.accounts.map((item) => <option key={item.accountId} value={item.accountId}>{item.name}</option>)}
              </select>
            )}
            {account && <time className={cn('text-xs', account.stale ? 'text-error' : 'text-text-muted')}>
              {account.stale ? '数据延迟 · ' : ''}截至 {formatBeijingTime(account.sampledAt)}
            </time>}
          </div>
          {overview.isError && (
            <div role="alert" className="flex items-center justify-between gap-2 rounded-xl border border-border-subtle bg-bg-surface p-4 text-sm">
              组合数据暂时不可用。
              <Button variant="outline" onClick={() => void overview.refetch()}>重试</Button>
            </div>
          )}
          {overview.isPending && <p role="status" className="py-16 text-center text-sm text-text-muted">正在加载组合…</p>}
          {data && !account && (
            <p className="rounded-xl border border-border-subtle bg-bg-surface py-16 text-center text-sm text-text-muted">
              {mode === 'live' ? '暂无实盘数据' : '暂无模拟盘数据'}
            </p>
          )}
          {data && account && (
            <>
              <section aria-label="账户净值" className="rounded-xl border border-border-subtle bg-bg-surface">
                <div className="grid items-center gap-5 border-b border-border-subtle p-4 sm:p-6 xl:grid-cols-[1fr_2fr]">
                  <div>
                    <p className="text-sm text-text-muted">{account.name}</p>
                    <p className="mt-2 font-serif text-3xl font-medium tabular-nums sm:text-4xl">
                      {formatMoney(account.equity)} <span className="font-mono text-sm text-text-muted">{account.currency}</span>
                    </p>
                    <p className="mt-2 text-xs text-text-muted">峰值 {formatMoney(account.peakEquity)}</p>
                  </div>
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3">
                    {metrics.map(([label, value, color]) => (
                      <div key={label}>
                        <dt className="text-xs text-text-muted">{label}</dt>
                        <dd className={cn('mt-1 font-mono text-sm tabular-nums sm:text-base', color)}>{value}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
                <div className="p-4 sm:p-6">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-medium">净值走势</h2>
                      {point && <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs tabular-nums">
                        <span className="text-text-muted">{formatBeijingTime(point.ts)}</span>
                        <span>{formatMoney(point.equity)}</span>
                        {delta != null && <span className={signalBadge(delta)}>{formatSignedMoney(delta)} ({formatSignedPercent(delta / start)})</span>}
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
                  {curve.length >= 2 ? <EquityChart points={curve} theme={theme} onHover={setHovered} />
                    : <p className="py-12 text-center text-sm text-text-muted">该时段暂无连续净值</p>}
                </div>
              </section>

              {data.strategies.map((strategy) => (
                <Link key={strategy.strategyId} to="/portfolio/$strategyId" params={{ strategyId: strategy.strategyId }}
                  className="flex items-center gap-3 rounded-xl border border-border-subtle bg-bg-surface p-4 hover:border-accent sm:p-6">
                  <div className="flex flex-1 flex-wrap items-center justify-between gap-4">
                    <div>
                      <h2 className="font-serif text-lg font-medium">{strategy.name}</h2>
                      <p className="mt-1 text-xs text-text-muted">{strategy.symbols.length} 个合约</p>
                    </div>
                    <dl className="flex flex-wrap gap-x-6 gap-y-3 text-xs sm:gap-x-10">
                      <div><dt className="text-text-muted">当前资金</dt><dd className="mt-1 font-mono text-sm">{formatMoney(strategy.allocatedCapital)}</dd></div>
                      <div><dt className="text-text-muted">运行收益</dt><dd className={cn('mt-1 font-mono text-sm', signalBadge(strategy.periodReturn))}>{formatSignedPercent(strategy.periodReturn)}</dd></div>
                      <div><dt className="text-text-muted">策略容量</dt><dd className="mt-1 text-sm">{strategy.capacityVerifiedUsd == null ? '未测定' : formatMoney(strategy.capacityVerifiedUsd)}</dd></div>
                    </dl>
                  </div>
                  <ChevronRight size={18} className="shrink-0 text-accent" />
                </Link>
              ))}
              <Positions positions={data.positions} title="当前持仓" currency={account.currency} />
            </>
          )}
        </main>
      </div>
    </div>
  )
}
