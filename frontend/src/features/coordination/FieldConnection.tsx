import { useSyncExternalStore } from 'react'

function subscribe(update: () => void) {
  window.addEventListener('online', update)
  window.addEventListener('offline', update)
  return () => {
    window.removeEventListener('online', update)
    window.removeEventListener('offline', update)
  }
}

export function FieldConnection() {
  const online = useSyncExternalStore(subscribe, () => navigator.onLine)
  return online === false ? (
    <p role="status" className="rounded-control border-l-4 border-warning-700 bg-warning-100 p-3 text-warning-700">
      Your device appears offline. Changes are not queued. Keep unsent photos open and check the server after reconnecting.
    </p>
  ) : null
}
