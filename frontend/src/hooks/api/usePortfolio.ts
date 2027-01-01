import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { apiGet } from '@/api/client'

export type PortfolioMode = 'paper' | 'live'

const accountSummarySchema = z.object({
  accountId: z.string(),
  broker: z.string(),
  venue: z.string().nullable(),
  marketGroup: z.string().nullable(),
  calendar: z.string().nullable(),
  status: z.string(),
  name: z.string(),
  currency: z.string(),
  equity: z.number().nullable(),
  unitNav: z.number().nullable(),
  peakEquity: z.number().nullable(),
  ddFromPeak: z.number().nullable(),
  retPrimary: z.number().nullable(),
  retPrimaryLabel: z.string().nullable(),
  mmr: z.number().nullable(),
  grossNotional: z.number().nullable(),
  netNotional: z.number().nullable(),
  riskState: z.string(),
  sampledAt: z.string().datetime({ offset: true }),
  staleAfterUtc: z.string().datetime({ offset: true }).nullable(),
  stale: z.boolean(),
})

const equityPointSchema = z.object({
  ts: z.string().datetime({ offset: true }),
  equity: z.number(),
  unitNav: z.number().nullable(),
})

const positionItemSchema = z.object({
  accountId: z.string(),
  symbol: z.string(),
  quantity: z.number(),
  avgPrice: z.number().nullable(),
  markPrice: z.number().nullable(),
  notional: z.number(),
  unrealizedPnl: z.number().nullable(),
  drivers: z.array(z.object({
    strategyId: z.string(),
    name: z.string(),
    weight: z.number(),
    direction: z.enum(['long', 'short']),
    estimated: z.boolean(),
  })),
})

const yearlyReturnSchema = z.object({
  year: z.number().int(),
  totalReturn: z.number(),
  sharpe: z.number().nullable(),
  maxDrawdown: z.number(),
})

const halfPeriodReturnSchema = z.object({
  label: z.string(),
  startDate: z.string(),
  endDate: z.string(),
  cagr: z.number(),
  sharpe: z.number().nullable(),
  maxDrawdown: z.number(),
})

const strategyHistorySchema = z.object({
  basis: z.string(),
  startDate: z.string(),
  endDate: z.string(),
  cagr: z.number(),
  sharpe: z.number().nullable(),
  maxDrawdown: z.number(),
  yearly: z.array(yearlyReturnSchema),
  halves: z.array(halfPeriodReturnSchema),
})

const strategySummarySchema = z.object({
  strategyId: z.string(),
  parentId: z.string().nullable(),
  accountId: z.string(),
  mode: z.enum(['paper', 'live']),
  name: z.string(),
  currency: z.string(),
  symbols: z.array(z.string()),
  budgetWeight: z.number().nullable(),
  allocatedCapital: z.number().nullable(),
  targetNotional: z.number().nullable(),
  actualNotional: z.number().nullable(),
  periodReturn: z.number().nullable(),
  capacityVerifiedUsd: z.number().nullable(),
  history: strategyHistorySchema.nullable(),
})

const overviewSchema = z.object({
  mode: z.enum(['paper', 'live']),
  selectedAccountId: z.string().nullable(),
  accounts: z.array(accountSummarySchema),
  equityCurve: z.array(equityPointSchema),
  strategies: z.array(strategySummarySchema),
  positions: z.array(positionItemSchema),
})

const strategyDetailSchema = z.object({
  strategy: strategySummarySchema,
  account: accountSummarySchema,
  children: z.array(strategySummarySchema),
  positions: z.array(positionItemSchema),
  history: strategyHistorySchema.nullable(),
})

export type AccountSummary = z.infer<typeof accountSummarySchema>
export type EquityPoint = z.infer<typeof equityPointSchema>
export type PositionItem = z.infer<typeof positionItemSchema>
export type PositionDriver = PositionItem['drivers'][number]
export type StrategySummary = z.infer<typeof strategySummarySchema>
export type StrategyHistory = z.infer<typeof strategyHistorySchema>
export type StrategyDetail = z.infer<typeof strategyDetailSchema>

export function usePortfolioOverview(mode: PortfolioMode, accountId?: string) {
  return useQuery({
    queryKey: ['portfolio', 'overview', mode, accountId],
    queryFn: async ({ signal }) =>
      overviewSchema.parse(await apiGet('/portfolio/overview', { mode, account_id: accountId }, signal)),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    retry: 1,
  })
}

export function usePortfolioStrategy(strategyId: string) {
  return useQuery({
    queryKey: ['portfolio', 'strategy', strategyId],
    queryFn: async ({ signal }) =>
      strategyDetailSchema.parse(
        await apiGet(`/portfolio/strategies/${encodeURIComponent(strategyId)}`, undefined, signal, 15000),
      ),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    retry: 1,
  })
}
