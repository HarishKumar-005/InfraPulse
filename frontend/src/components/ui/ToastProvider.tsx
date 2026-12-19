import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Icon } from './Icon'

export type ToastTone = 'success' | 'error' | 'info' | 'warning'

export interface ToastOptions {
  title: string
  description?: string
  tone?: ToastTone
  durationMs?: number
}

interface ToastItem extends Required<Pick<ToastOptions, 'title' | 'tone'>> {
  id: string
  description?: string
}

interface ToastContextValue {
  pushToast: (options: ToastOptions) => void
  dismissToast: (id: string) => void
}

const ToastContext = createContext<ToastContextValue>({
  pushToast: () => {},
  dismissToast: () => {},
})

/**
 * DESIGN.md semantic rule:
 * Ordinary successful actions use survey-blue (not approval green);
 * warnings use fault-rust; errors use hazard-crimson.
 */
const TONE_STYLES: Record<
  ToastTone,
  { border: string; iconTone: string; icon: 'checkCircle' | 'alertTriangle' | 'clock' | 'layers' }
> = {
  success: {
    border: 'border-l-[3px] border-l-survey-blue-700',
    iconTone: 'bg-survey-blue-100 text-survey-blue-700',
    icon: 'checkCircle',
  },
  info: {
    border: 'border-l-[3px] border-l-survey-blue-700',
    iconTone: 'bg-survey-blue-100 text-survey-blue-700',
    icon: 'layers',
  },
  warning: {
    border: 'border-l-[3px] border-l-fault-rust-700',
    iconTone: 'bg-fault-rust-100 text-fault-rust-700',
    icon: 'clock',
  },
  error: {
    border: 'border-l-[3px] border-l-hazard-crimson-700',
    iconTone: 'bg-hazard-crimson-100 text-hazard-crimson-700',
    icon: 'alertTriangle',
  },
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const timersRef = useRef<Map<string, number>>(new Map())

  const dismissToast = useCallback((id: string) => {
    const timer = timersRef.current.get(id)
    if (timer !== undefined) {
      window.clearTimeout(timer)
      timersRef.current.delete(id)
    }
    setToasts((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const pushToast = useCallback(
    ({ title, description, tone = 'info', durationMs = 4500 }: ToastOptions) => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
      setToasts((prev) => [...prev.slice(-2), { id, title, description, tone }])
      if (typeof window !== 'undefined' && durationMs > 0) {
        const timer = window.setTimeout(() => {
          dismissToast(id)
        }, durationMs)
        timersRef.current.set(id, timer)
      }
    },
    [dismissToast],
  )

  useEffect(() => {
    const timers = timersRef.current
    return () => {
      for (const timer of timers.values()) {
        window.clearTimeout(timer)
      }
      timers.clear()
    }
  }, [])

  const value = useMemo<ToastContextValue>(
    () => ({ pushToast, dismissToast }),
    [dismissToast, pushToast],
  )

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        role="region"
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed top-16 right-3 z-50 flex w-[calc(100vw-1.5rem)] max-w-sm flex-col gap-2 pt-[env(safe-area-inset-top,0px)] sm:top-4 sm:right-4 sm:w-full sm:pt-0"
      >
        {toasts.map((toast) => {
          const style = TONE_STYLES[toast.tone]
          return (
            <div
              key={toast.id}
              className={`ui-toast pointer-events-auto flex items-start gap-3 p-3.5 ${style.border}`}
            >
              <span
                className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control ${style.iconTone}`}
              >
                <Icon name={style.icon} size={16} />
              </span>
              <div className="min-w-0 flex-1 [overflow-wrap:break-word]">
                <p className="text-[13px] font-semibold text-graphite-900">{toast.title}</p>
                {toast.description && (
                  <p className="mt-0.5 text-[12px] leading-[18px] text-graphite-700">
                    {toast.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => dismissToast(toast.id)}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-graphite-500 transition-colors hover:bg-survey-50 hover:text-graphite-900"
              >
                <Icon name="x" size={14} />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast(): ToastContextValue {
  return useContext(ToastContext)
}
