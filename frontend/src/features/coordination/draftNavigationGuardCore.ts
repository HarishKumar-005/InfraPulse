import { createContext, useContext } from 'react'

export interface RegisteredDraftEntry {
  count: number
  onDiscard: () => void
}

export interface DraftNavigationGuardContextValue {
  hasUnsavedDrafts: boolean
  totalDraftCount: number
  setDraftEntry: (key: string, entry: RegisteredDraftEntry | null) => void
  confirmNavigation: (proceed: () => void) => void
}

export const DraftNavigationGuardContext =
  createContext<DraftNavigationGuardContextValue | null>(null)

export function useOptionalDraftNavigationGuard(): DraftNavigationGuardContextValue | null {
  return useContext(DraftNavigationGuardContext)
}
