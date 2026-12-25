/** Shared prefix for every filtered page of the append-only project ledger. */
export const projectAuditKey = (projectId: string | undefined) =>
  ['project-audit-events', projectId] as const
