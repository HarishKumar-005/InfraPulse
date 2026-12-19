import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

export function ProtectedRoute() {
  const { isAuthenticated, isInitializing, sessionNotice } = useAuth()
  const location = useLocation()

  if (isInitializing) {
    return (
      <div
        role="status"
        aria-label="Restoring session"
        className="mx-auto flex min-h-[60vh] max-w-4xl flex-col items-center justify-center gap-2 p-6 text-[13.5px] text-graphite-700"
      >
        <span
          className="h-5 w-5 animate-spin rounded-full border-2 border-line-300 border-t-survey-blue-700"
          aria-hidden="true"
        />
        <span>Restoring authenticated session...</span>
      </div>
    )
  }

  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={sessionNotice === 'Signed out of InfraPulse.' ? null : { from: location }}
      />
    )
  }

  return <Outlet />
}
