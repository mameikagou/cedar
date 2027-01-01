import { Link, useRouterState } from '@tanstack/react-router'
import { BriefcaseBusiness, ChartCandlestick, ChevronRight, TreePine } from 'lucide-react'
import { cn } from '@/lib/utils'

export function WorkspaceSidebar() {
  const pathname = useRouterState({ select: (state) => state.location.pathname })
  const isKline = pathname.startsWith('/kline')
  const isPortfolio = !isKline

  return (
    <aside
      aria-label="导航栏"
      className="fixed inset-y-0 left-0 z-20 hidden w-(--workspace-sidebar-width) flex-col border-r border-border-subtle bg-bg-surface px-4 py-7 lg:flex"
    >
      <Link to="/" className="mb-10 flex min-h-11 items-center gap-3 px-2 text-accent">
        <TreePine size={30} strokeWidth={1.5} />
        <span className="text-lg font-semibold tracking-[.18em]">CEDAR</span>
      </Link>
      <nav aria-label="主导航" className="flex flex-col gap-1.5">
        <Link
          to="/"
          aria-current={isPortfolio ? 'page' : undefined}
          className={cn(
            'flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm transition-colors',
            isPortfolio
              ? 'border-l-2 border-accent bg-bg-selected font-medium text-accent'
              : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary',
          )}
        >
          <BriefcaseBusiness size={18} />
          模拟与实盘
          <ChevronRight size={14} className="ml-auto" />
        </Link>
        <Link
          to="/kline"
          aria-current={isKline ? 'page' : undefined}
          className={cn(
            'flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm transition-colors',
            isKline
              ? 'border-l-2 border-accent bg-bg-selected font-medium text-accent'
              : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary',
          )}
        >
          <ChartCandlestick size={18} />
          K 线研究
          <ChevronRight size={14} className="ml-auto" />
        </Link>
      </nav>
    </aside>
  )
}
