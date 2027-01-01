import { Link } from '@tanstack/react-router'
import type { AccountSummary, PortfolioMode } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  accounts: readonly AccountSummary[]
  selectedId: string | null
  mode: PortfolioMode
}

export function AccountTabs({ accounts, selectedId, mode }: Props) {
  if (accounts.length === 0) return null
  return (
    <nav aria-label="账户切换" className="flex gap-6 overflow-x-auto border-b border-border-subtle">
      {accounts.map((account) => (
        <Link
          key={account.accountId}
          to="/"
          search={mode === 'live' ? { mode: 'live' as const, account_id: account.accountId } : { account_id: account.accountId }}
          aria-current={account.accountId === selectedId ? 'page' : undefined}
          className={cn(
            '-mb-px flex min-h-11 shrink-0 items-center gap-2 border-b-2 px-1 text-sm transition-colors',
            account.accountId === selectedId
              ? 'border-accent font-medium text-text-primary'
              : 'border-transparent text-text-secondary hover:text-text-primary',
          )}
        >
          <span>{account.name}</span>
          <span className="text-xs text-text-muted">{account.currency}</span>
        </Link>
      ))}
    </nav>
  )
}
