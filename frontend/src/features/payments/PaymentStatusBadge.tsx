import { Icon } from '../../components/ui/Icon'
import { Alert, Badge } from '../../components/ui/Primitives'
import type { PaymentMilestoneStatus } from '../../types/paymentMilestone'
import { paymentStatusVisual } from './paymentHelpers'

export function PaymentStatusBadge({ status }: { status: PaymentMilestoneStatus }) {
  const visual = paymentStatusVisual(status)
  return (
    <Badge
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-badge border px-2.5 py-0.5 text-[12px] font-semibold ${visual.classes}`}
    >
      {visual.icon && <Icon name={visual.icon} size={13} />}
      <span>{visual.label}</span>
    </Badge>
  )
}

export function NonSettlementBanner({ compact = false }: { compact?: boolean }) {
  return (
    <Alert
      role="note"
      aria-label="Authorization workflow disclaimer"
      className={`flex items-start gap-3 rounded-record border border-survey-blue-700/40 bg-survey-blue-100/70 text-graphite-900 ${
        compact ? 'px-3.5 py-2.5 text-[12.5px]' : 'px-4 py-3 text-[13px]'
      }`}
    >
      <Icon
        name="shield"
        size={compact ? 16 : 18}
        className="mt-0.5 shrink-0 text-survey-blue-700"
      />
      <div className="min-w-0 leading-[19px]">
        <p className="font-semibold text-graphite-900">
          Authorization Workflow Only — Non-Custodial &amp; Non-Settlement
        </p>
        <p className="mt-0.5 text-graphite-700">
          InfraPulse records eligibility checks and internal approvals in Indian Rupees (INR / ₹)
          only. It does not hold contractor funds, execute bank transfers, manage escrow, or settle
          payments. AI screening never authorizes payments.
        </p>
      </div>
    </Alert>
  )
}
