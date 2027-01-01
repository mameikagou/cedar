import {
  RISK_STEPS,
  changeColor,
  formatLeverage,
  formatMoney,
  formatPercent,
  formatSignedMoney,
  formatSignedPercent,
  leverageRatio,
  netBiasLabel,
  riskStateLabel,
  riskStateTone,
} from '@/lib/portfolio'
import type { AccountSummary } from '@/hooks/api/usePortfolio'
import { cn } from '@/lib/utils'

interface Props {
  account: AccountSummary
}

const TONE_CLASSES = {
  positive: 'bg-positive',
  warning: 'bg-warning',
  negative: 'bg-negative',
  muted: 'bg-text-muted',
} as const

export function AccountMetrics({ account }: Props) {
  const leverage = leverageRatio(account.grossNotional, account.equity)
  const tone = riskStateTone(account.riskState)
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3">
      <Metric
        label={account.retPrimaryLabel ?? '24 小时收益'}
        value={formatSignedPercent(account.retPrimary)}
        color={changeColor(account.retPrimary)}
      />
      <Metric label="当前回撤" value={formatPercent(account.ddFromPeak)} color={changeColor(account.ddFromPeak)} />
      <Metric label="保证金率" value={formatPercent(account.mmr)} />
      <div>
        <dt className="text-xs text-text-muted">风控</dt>
        <dd className="mt-1.5 flex items-center gap-1.5 text-base font-medium">
          <span className={cn('size-1.5 rounded-full', TONE_CLASSES[tone])} aria-hidden="true" />
          {riskStateLabel(account.riskState)}
        </dd>
        <dd className="mt-1 flex gap-1" aria-hidden="true">
          {RISK_STEPS.map((step) => (
            <span
              key={step.state}
              className={cn('h-1 flex-1 rounded-full', step.state === account.riskState ? TONE_CLASSES[tone] : 'bg-border-subtle')}
            />
          ))}
        </dd>
        <dd className="mt-1 hidden gap-1 text-[10px] text-text-muted sm:flex" aria-hidden="true">
          {RISK_STEPS.map((step) => (
            <span key={step.state} className="flex-1 truncate">{step.short}</span>
          ))}
        </dd>
      </div>
      <Metric
        label="总持仓"
        value={formatMoney(account.grossNotional)}
        sub={leverage == null ? null : `${formatLeverage(leverage)} 杠杆`}
      />
      <Metric
        label="净仓位"
        value={formatSignedMoney(account.netNotional)}
        color={changeColor(account.netNotional)}
        sub={netBiasLabel(account.netNotional, account.equity)}
      />
    </dl>
  )
}

function Metric({ label, value, color = 'text-text-primary', sub }: {
  label: string
  value: string
  color?: string
  sub?: string | null
}) {
  return (
    <div>
      <dt className="text-xs text-text-muted">{label}</dt>
      <dd className={cn('mt-1.5 font-mono text-lg font-medium tabular-nums', color)}>{value}</dd>
      {sub && <dd className="mt-1 text-[11px] text-text-muted">{sub}</dd>}
    </div>
  )
}
