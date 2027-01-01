import { Link } from '@tanstack/react-router'
import { ArrowLeft, ChevronRight, Moon, RefreshCw, Sun } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { WorkspaceSidebar } from '@/components/kline/WorkspaceSidebar'
import { Positions } from '@/components/portfolio/Positions'
import { useTheme } from '@/hooks/interaction/useTheme'
import type { StrategyDetail } from '@/hooks/api/usePortfolio'
import {
  changeColor, formatBeijingTime, formatMoney, formatNormalizedWeights, formatPercent, formatSignedPercent, signalBadge,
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
  const history = data?.history
  const parent = strategy?.parentId
  const weights = formatNormalizedWeights(data?.children.map((child) => child.budgetWeight) ?? [])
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
                  <time className={cn(data.account.stale && 'text-error')}>{data.account.stale ? '数据延迟 · ' : ''}截至 {formatBeijingTime(data.account.sampledAt)}</time>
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
                    <dt>目标敞口 · {strategy.currency}</dt>
                    <dd className="mt-1 font-mono text-base text-text-primary">{formatMoney(strategy.targetNotional)}</dd>
                  </div>
                  {!parent && <>
                    <div><dt>当前敞口</dt><dd className="mt-1 font-mono text-base text-text-primary">{formatMoney(strategy.actualNotional)}</dd></div>
                    <div><dt>运行收益</dt><dd className={cn('mt-1 font-mono text-base', signalBadge(strategy.periodReturn))}>{formatSignedPercent(strategy.periodReturn)}</dd></div>
                  </>}
                </dl>
                <div className="mt-5 flex flex-wrap gap-1.5">
                  {strategy.symbols.map((symbol) => (
                    <span key={symbol} className="rounded-md bg-bg-canvas px-2 py-1 font-mono text-xs text-text-secondary">{symbol}</span>
                  ))}
                </div>
              </section>

              {history && (
                <section className="rounded-xl border border-border-subtle bg-bg-surface p-4 sm:p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-medium">{history.basis}</h2>
                    <span className="text-xs text-text-muted">{history.startDate} – {history.endDate}</span>
                  </div>
                  <dl className="my-5 grid grid-cols-3 gap-2 text-xs text-text-muted [&_dd]:font-semibold">
                    <div><dt>年化收益</dt><dd className={cn('mt-1 font-mono text-sm sm:text-lg', changeColor(history.cagr))}>{formatSignedPercent(history.cagr)}</dd></div>
                    <div><dt>夏普比率</dt><dd className="mt-1 font-mono text-sm text-text-primary sm:text-lg">{history.sharpe?.toFixed(2) ?? '—'}</dd></div>
                    <div><dt>最大回撤</dt><dd className="mt-1 font-mono text-sm text-negative sm:text-lg">{formatPercent(history.maxDrawdown)}</dd></div>
                  </dl>
                  <table className="w-full text-right text-xs tabular-nums sm:text-sm">
                    <thead className="text-text-muted">
                      <tr><th className="py-2 text-left font-normal">年份</th><th className="font-normal">收益</th><th className="font-normal">夏普</th><th className="font-normal">最大回撤</th></tr>
                    </thead>
                    <tbody className="font-mono">
                      {history.yearly.map((row) => (
                        <tr key={row.year} className="border-t border-border-subtle">
                          <th className="py-3 text-left font-medium">{row.year}</th>
                          <td className={changeColor(row.totalReturn)}>{formatSignedPercent(row.totalReturn)}</td>
                          <td>{row.sharpe?.toFixed(2) ?? '—'}</td>
                          <td>{formatPercent(row.maxDrawdown)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    {history.halves.map((half) => (
                      <div key={half.label} className="rounded-lg bg-bg-canvas p-3 text-xs">
                        <h3 className="flex justify-between gap-2 font-medium">
                          {half.label}年化收益
                          <span className={cn('font-mono', changeColor(half.cagr))}>{formatSignedPercent(half.cagr)}</span>
                        </h3>
                        <p className="mt-2 text-text-muted">{half.startDate} – {half.endDate}</p>
                        <p className="mt-1 text-text-secondary">夏普 {half.sharpe?.toFixed(2) ?? '—'} · 最大回撤 {formatPercent(half.maxDrawdown)}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {data.children.length > 0 && (
                <section className="space-y-3">
                  <h2 className="text-sm font-medium">策略分配</h2>
                  <div className="divide-y divide-border-subtle rounded-xl border border-border-subtle bg-bg-surface">
                    {data.children.map((child, index) => (
                      <Link key={child.strategyId} to="/portfolio/$strategyId" params={{ strategyId: child.strategyId }}
                        className="flex items-center gap-2 px-4 py-3.5 hover:bg-bg-hover">
                        <span className="flex-1 text-sm font-medium">
                          {child.name}
                          {child.budgetWeight != null && (
                            <svg aria-hidden="true" viewBox="0 0 100 4" preserveAspectRatio="none" className="mt-2 h-1 w-full max-w-sm rounded-full">
                              <rect width="100" height="4" className="fill-border-subtle" />
                              <rect width={Math.min(100, Math.max(0, child.budgetWeight * 100))} height="4" className="fill-accent" />
                            </svg>
                          )}
                        </span>
                        <span className="space-y-1 text-right font-mono text-xs tabular-nums">
                          <span className="block">权重 {weights[index]}</span>
                          <span className="block text-text-muted">目标 {formatMoney(child.targetNotional, child.currency)}</span>
                        </span>
                        <ChevronRight size={15} className="shrink-0 text-text-muted" />
                      </Link>
                    ))}
                  </div>
                </section>
              )}
              <Positions positions={data.positions} currency={data.account.currency} activeStrategyId={parent ? strategy.strategyId : undefined}
                title={parent ? '组合中相关合约的持仓' : '组合持仓'} />
            </>
          )}
        </main>
      </div>
    </div>
  )
}
