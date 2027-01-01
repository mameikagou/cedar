import { createFileRoute } from '@tanstack/react-router'
import { useKline } from '@/hooks/api/useKline'
import { KlineView } from '@/components/views/KlineView'

export const Route = createFileRoute('/kline')({ component: KlinePage })

function KlinePage() {
  const market = useKline()
  return (
    <KlineView
      snapshot={market.data}
      loading={market.isPending}
      refreshing={market.isFetching}
      error={market.error ? '行情暂时不可用，请稍后重试。' : undefined}
      onRefresh={() => {
        void market.refetch()
      }}
    />
  )
}
