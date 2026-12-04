import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ApiError } from '../../services/apiClient'
import { useAuth } from '../../hooks/useAuth'

interface LocationState {
  from?: { pathname?: string }
}

export function LoginPage() {
  const { isAuthenticated, login, sessionNotice, clearSessionNotice } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = location.state as LocationState | null
  const redirectTo = state?.from?.pathname && state.from.pathname !== '/login'
    ? state.from.pathname
    : '/'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [emailError, setEmailError] = useState<string | null>(null)
  const [passwordError, setPasswordError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  const loginMutation = useMutation({
    mutationFn: login,
    onSuccess: () => {
      navigate(redirectTo, { replace: true })
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) {
        setFormError('Invalid email or password.')
        return
      }
      if (err instanceof ApiError) {
        setFormError(err.message)
        return
      }
      setFormError('Unable to sign in right now. Please try again.')
    },
  })

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  function validateEmail(value: string): string | null {
    const trimmed = value.trim()
    if (!trimmed) {
      return 'Email address is required.'
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      return 'Enter a valid email address.'
    }
    return null
  }

  function validatePassword(value: string): string | null {
    if (!value) {
      return 'Password is required.'
    }
    return null
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    clearSessionNotice()
    setFormError(null)

    const nextEmailError = validateEmail(email)
    const nextPasswordError = validatePassword(password)
    setEmailError(nextEmailError)
    setPasswordError(nextPasswordError)

    if (nextEmailError) {
      emailRef.current?.focus()
      return
    }
    if (nextPasswordError) {
      passwordRef.current?.focus()
      return
    }

    loginMutation.mutate({ email: email.trim(), password })
  }

  return (
    <div className="flex min-h-dvh w-full flex-col justify-between bg-paper-100 px-4 py-8 text-graphite-900">
      <header className="mx-auto flex w-full max-w-[440px] items-center justify-between border-b border-line-300 pb-3">
        <span className="inline-flex h-7 items-center rounded-[2px] border border-line-300 bg-drafting-0 px-2 text-[12px] font-semibold tracking-wide text-graphite-900">
          INFRAPULSE
        </span>
        <span className="tabular-nums-mono text-[11px] text-graphite-700">
          WORK-ZONE &amp; QA CONSOLE
        </span>
      </header>

      <main id="main-workspace" className="mx-auto my-auto w-full max-w-[440px] py-6">
        <section
          aria-labelledby="login-heading"
          className="rounded-[6px] border border-line-300 bg-drafting-0 p-6"
        >
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Authorised Operator Access
          </p>
          <h1 id="login-heading" className="mt-1 text-[26px] leading-[34px] font-semibold text-graphite-900">
            Sign in to InfraPulse
          </h1>
          <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
            Accounts are provisioned by your project administrator. Use your assigned credentials
            to access work zones and inspection records.
          </p>

          {sessionNotice && (
            <div
              role="status"
              className="mt-4 rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {sessionNotice}
            </div>
          )}

          {formError && (
            <div
              role="alert"
              className="mt-4 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] font-medium text-hazard-crimson-700"
            >
              {formError}
            </div>
          )}

          <form
            onSubmit={handleSubmit}
            noValidate
            aria-labelledby="login-heading"
            className="mt-5 space-y-4"
          >
            <div>
              <label
                htmlFor="login-email"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Email address <span aria-hidden="true">*</span>
              </label>
              <input
                ref={emailRef}
                id="login-email"
                name="email"
                type="email"
                autoComplete="username"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                enterKeyHint="next"
                required
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value)
                  if (emailError) setEmailError(null)
                }}
                onBlur={() => {
                  if (email) setEmailError(validateEmail(email))
                }}
                aria-invalid={Boolean(emailError)}
                aria-describedby={emailError ? 'login-email-error' : undefined}
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
              />
              {emailError && (
                <p id="login-email-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                  {emailError}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Password <span aria-hidden="true">*</span>
              </label>
              <div className="mt-1 flex items-stretch gap-2">
                <input
                  ref={passwordRef}
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  enterKeyHint="done"
                  required
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    if (passwordError) setPasswordError(null)
                  }}
                  onBlur={() => {
                    if (password) setPasswordError(validatePassword(password))
                  }}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={passwordError ? 'login-password-error' : undefined}
                  className="block min-h-11 flex-1 rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
                />
                <button
                  type="button"
                  aria-pressed={showPassword}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-[4px] border border-line-300 bg-survey-50 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-paper-100"
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
              {passwordError && (
                <p id="login-password-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                  {passwordError}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={loginMutation.isPending}
              className="mt-2 inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 py-2 text-[14px] font-semibold text-drafting-0 hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loginMutation.isPending ? 'Signing in...' : 'Sign in'}
            </button>
          </form>
        </section>
      </main>

      <footer className="mx-auto w-full max-w-[440px] border-t border-line-300 pt-3 text-[12px] text-graphite-500">
        Team Tech Igniters · Geospatial Coordination &amp; Evidence QA
      </footer>
    </div>
  )
}
