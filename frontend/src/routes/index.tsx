import { createFileRoute } from '@tanstack/react-router'
import { PortfolioView } from '@/components/views/PortfolioView'

export const Route = createFileRoute('/')({
  validateSearch: (search): { mode?: 'live'; account_id?: string } => ({
    mode: search.mode === 'live' ? 'live' : undefined,
    account_id: typeof search.account_id === 'string' ? search.account_id : undefined,
  }),
  component: PortfolioView,
})
