import { createFileRoute } from '@tanstack/react-router'
import { PortfolioView } from '@/components/views/PortfolioView'

export const Route = createFileRoute('/')({
  validateSearch: (search): { mode?: 'live' } => search.mode === 'live' ? { mode: 'live' } : {},
  component: PortfolioView,
})
