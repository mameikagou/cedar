import { createFileRoute } from '@tanstack/react-router'
import { StrategyDetailView } from '@/components/views/StrategyDetailView'
import { usePortfolioStrategy } from '@/hooks/api/usePortfolio'

export const Route = createFileRoute('/portfolio/$strategyId')({
  component: StrategyDetailPage,
})

function StrategyDetailPage() {
  const { strategyId } = Route.useParams()
  const detail = usePortfolioStrategy(strategyId)

  return (
    <StrategyDetailView
      data={detail.data}
      loading={detail.isPending}
      refreshing={detail.isFetching}
      error={detail.error && 'status' in detail.error && detail.error.status === 404
        ? '未找到该策略。'
        : detail.error ? '策略详情暂时不可用，请稍后重试。' : undefined}
      onRefresh={() => {
        void detail.refetch()
      }}
    />
  )
}
