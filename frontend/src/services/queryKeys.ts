/** Shared prefix for every filtered page of the append-only project ledger. */
export const projectAuditKey = (projectId: string | undefined) =>
  ['project-audit-events', projectId] as const

/** Shared prefix for project payment milestones register and filtered views. */
export const projectPaymentMilestonesKey = (projectId: string | undefined) =>
  ['payment-milestones', projectId] as const

/** Key for a single milestone detail + scoped evidence/events payload. */
export const projectPaymentMilestoneDetailKey = (
  projectId: string | undefined,
  milestoneId: string | undefined,
) => ['payment-milestone-detail', projectId, milestoneId] as const

/** Shared prefix for the cross-project Finance Approver workspace queue. */
export const financeApproverQueueKey = () => ['finance-approver-queue'] as const
