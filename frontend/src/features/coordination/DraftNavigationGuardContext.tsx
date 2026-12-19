import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, Dialog } from '../../components/ui/Primitives'
import {
  DraftNavigationGuardContext,
  type DraftNavigationGuardContextValue,
  type RegisteredDraftEntry,
} from './draftNavigationGuardCore'

export function DraftNavigationGuardProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const location = useLocation()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const dialogTitleId = useId()
  const [entries, setEntries] = useState<Record<string, RegisteredDraftEntry>>({})
  const [pendingAction, setPendingAction] = useState<(() => void) | null>(null)

  const currentPathnameRef = useRef(location.pathname)
  useEffect(() => {
    currentPathnameRef.current = location.pathname
  }, [location.pathname])

  const entriesRef = useRef(entries)
  useEffect(() => {
    entriesRef.current = entries
  }, [entries])

  const totalDraftCount = useMemo(
    () => Object.values(entries).reduce((sum, item) => sum + item.count, 0),
    [entries],
  )
  const hasUnsavedDrafts = totalDraftCount > 0

  const setDraftEntry = useCallback((key: string, entry: RegisteredDraftEntry | null) => {
    setEntries((prev) => {
      if (!entry || entry.count <= 0) {
        if (!(key in prev)) {
          return prev
        }
        const next = { ...prev }
        delete next[key]
        return next
      }
      const existing = prev[key]
      if (existing && existing.count === entry.count && existing.onDiscard === entry.onDiscard) {
        return prev
      }
      return { ...prev, [key]: entry }
    })
  }, [])

  const confirmNavigation = useCallback((proceed: () => void) => {
    const activeCount = Object.values(entriesRef.current).reduce((sum, item) => sum + item.count, 0)
    if (activeCount <= 0) {
      proceed()
      return
    }
    setPendingAction(() => proceed)
  }, [])

  useEffect(() => {
    if (!hasUnsavedDrafts) {
      return
    }
    const handleDocumentClick = (event: MouseEvent) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return
      }
      const target = event.target as Element | null
      const anchor = target?.closest?.('a[href]') as HTMLAnchorElement | null
      if (!anchor) {
        return
      }
      if (anchor.hasAttribute('download') || (anchor.target && anchor.target !== '_self')) {
        return
      }
      const rawHref = anchor.getAttribute('href')
      if (!rawHref || rawHref.startsWith('#') || rawHref.startsWith('mailto:') || rawHref.startsWith('tel:')) {
        return
      }
      let resolved: URL
      try {
        resolved = new URL(rawHref, window.location.origin)
      } catch {
        return
      }
      if (resolved.origin !== window.location.origin) {
        return
      }
      if (resolved.pathname === currentPathnameRef.current && resolved.search === window.location.search) {
        return
      }
      event.preventDefault()
      event.stopPropagation()
      const destination = `${resolved.pathname}${resolved.search}${resolved.hash}`
      setPendingAction(() => () => {
        void navigate(destination)
      })
    }

    document.addEventListener('click', handleDocumentClick, true)
    return () => {
      document.removeEventListener('click', handleDocumentClick, true)
    }
  }, [hasUnsavedDrafts, navigate])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) {
      return
    }
    if (pendingAction) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close('')
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [pendingAction])

  function handleStay() {
    setPendingAction(null)
  }

  function handleDiscardAndLeave() {
    const proceed = pendingAction
    setPendingAction(null)
    const activeEntries = Object.values(entriesRef.current)
    setEntries({})
    for (const entry of activeEntries) {
      entry.onDiscard()
    }
    if (proceed) {
      proceed()
    }
  }

  const contextValue = useMemo<DraftNavigationGuardContextValue>(
    () => ({
      hasUnsavedDrafts,
      totalDraftCount,
      setDraftEntry,
      confirmNavigation,
    }),
    [hasUnsavedDrafts, totalDraftCount, setDraftEntry, confirmNavigation],
  )

  return (
    <DraftNavigationGuardContext.Provider value={contextValue}>
      {children}

      <Dialog
        ref={dialogRef}
        {...({ closedby: 'any' } as Record<string, string>)}
        aria-labelledby={dialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          handleStay()
        }}
        className="m-auto w-[calc(100vw-2rem)] max-w-md p-0 text-graphite-900"
      >
        <div className="flex flex-col gap-3 p-5">
          <p className="text-[12px] font-semibold uppercase tracking-wide text-fault-rust-700">
            Unuploaded Evidence Warning
          </p>
          <h2 id={dialogTitleId} className="text-[18px] font-semibold text-graphite-900">
            Unsaved photo drafts will be discarded
          </h2>
          <p className="text-[13.5px] leading-relaxed text-graphite-700">
            You have photos selected that haven&apos;t been uploaded yet. Leaving this page will
            discard these drafts.
          </p>
          <p className="text-[12px] text-graphite-600">
            {totalDraftCount} unuploaded draft{totalDraftCount === 1 ? '' : 's'} selected.
            Already-uploaded evidence stays safely stored on the server.
          </p>
          <div className="mt-2 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button
              type="button"
              variant="secondary"
              autoFocus
              onClick={handleStay}
              className="min-h-11"
            >
              Stay on Evidence
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={handleDiscardAndLeave}
              className="min-h-11"
            >
              Discard Drafts and Leave
            </Button>
          </div>
        </div>
      </Dialog>
    </DraftNavigationGuardContext.Provider>
  )
}
