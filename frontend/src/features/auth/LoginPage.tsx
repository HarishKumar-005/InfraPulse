import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Brand, Icon } from '../../components/ui/Icon'
import { Alert, Button, Input } from '../../components/ui/Primitives'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'

interface LocationState {
  from?: { pathname?: string; search?: string; hash?: string; state?: unknown }
}

function resolvePostLoginPath(state: LocationState | null): string {
  const pathname = state?.from?.pathname
  if (!pathname || !pathname.startsWith('/') || pathname.startsWith('//') || pathname === '/login') {
    return '/'
  }
  return `${pathname}${state?.from?.search ?? ''}${state?.from?.hash ?? ''}`
}

export function LoginPage() {
  const { isAuthenticated, login, sessionNotice, clearSessionNotice } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = location.state as LocationState | null
  const redirectTo = resolvePostLoginPath(state)
  const redirectState = state?.from?.state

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
      navigate(redirectTo, { replace: true, state: redirectState })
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
    return <Navigate to={redirectTo} state={redirectState} replace />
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
    <div className="login-layout">
      <aside className="login-introduction">
        <Brand />
        <div className="login-message">
          <p className="login-kicker">FROM PLAN TO PROOF</p>
          <p className="login-lead-title">
            Every work zone.
            <br />
            One shared picture.
          </p>
          <p>
            Coordinate infrastructure work with the location, sequence and evidence in view.
          </p>
          <ol className="login-sequence">
            <li>
              <span>01</span>
              <div>
                <strong>Plan with context</strong>
                <p>Work zones, reservations and dependencies.</p>
              </div>
            </li>
            <li>
              <span>02</span>
              <div>
                <strong>Document the work</strong>
                <p>Required photographs linked to each package.</p>
              </div>
            </li>
            <li>
              <span>03</span>
              <div>
                <strong>Make accountable decisions</strong>
                <p>Human inspection and an append-only history.</p>
              </div>
            </li>
          </ol>
        </div>
        <p className="login-credit">InfraPulse / Infrastructure operations</p>
      </aside>

      <main id="main-workspace" className="login-main">
        <section aria-labelledby="login-heading" className="login-form">
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Authorised Operator Access
          </p>
          <h1 id="login-heading" className="text-graphite-900">
            Sign in to InfraPulse
          </h1>
          <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
            Accounts are provisioned by your administrator. Use your assigned credentials to access
            work zones and inspection records.
          </p>
          <p className="mt-1.5 text-[12.5px] leading-[18px] text-graphite-600">
            Have an onboarding invitation?{' '}
            <Link
              to="/invitations/accept"
              className="font-semibold text-survey-blue-700 hover:underline"
            >
              Accept an invitation
            </Link>
            . Fields marked with <span aria-hidden="true">*</span><span className="sr-only">an asterisk</span> are required.
          </p>

          {sessionNotice && (
            <Alert
              role="status"
              className="mt-4 border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {sessionNotice}
            </Alert>
          )}

          {formError && (
            <Alert
              role="alert"
              className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] font-medium text-hazard-crimson-700"
            >
              {formError}
            </Alert>
          )}

          <form
            onSubmit={handleSubmit}
            noValidate
            aria-labelledby="login-heading"
            className="mt-6 space-y-4"
          >
            <div>
              <label
                htmlFor="login-email"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Email address <span aria-hidden="true">*</span>
              </label>
              <Input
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
                className="mt-1 block w-full"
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
                <Input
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
                  className="block flex-1"
                />
                <Button
                  type="button"
                  aria-pressed={showPassword}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((prev) => !prev)}
                  variant="secondary"
                  className="min-w-[74px]"
                >
                  <Icon name={showPassword ? 'eyeOff' : 'eye'} size={15} />
                  <span>{showPassword ? 'Hide' : 'Show'}</span>
                </Button>
              </div>
              {passwordError && (
                <p id="login-password-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                  {passwordError}
                </p>
              )}
            </div>

            <Button
              type="submit"
              disabled={loginMutation.isPending}
              variant="primary"
              className="mt-2 w-full"
            >
              {loginMutation.isPending ? 'Signing in...' : 'Sign in'}
            </Button>
          </form>

          <details className="mt-6 rounded-control border border-line-200 bg-survey-50 px-3.5 py-2.5 text-[13px] text-graphite-700">
            <summary className="cursor-pointer font-semibold text-graphite-900 hover:text-survey-blue-700">
              Understanding InfraPulse roles
            </summary>
            <div className="mt-2.5 space-y-2.5 border-t border-line-200 pt-2.5">
              <p className="text-[12.5px] leading-[19px] text-graphite-700">
                Your assigned role determines the project information and actions available after
                sign-in. Access is provisioned by authorised administrators.
              </p>
              <dl className="space-y-2 text-[12.5px] leading-[18px]">
                <div>
                  <dt className="font-semibold text-graphite-900">Platform Administrator</dt>
                  <dd className="text-graphite-700">
                    Manages installation-level project provisioning and initial project
                    administration setup.
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-900">Project Administrator</dt>
                  <dd className="text-graphite-700">
                    Configures project settings, contractors, project members, activity
                    compatibility, evidence requirements, zones, and project coordination.
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-900">Contractor Supervisor</dt>
                  <dd className="text-graphite-700">
                    Coordinates contractor work, submits work requests, manages scheduling within
                    assigned scope, and monitors contractor packages.
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-900">Field Engineer</dt>
                  <dd className="text-graphite-700">
                    Executes assigned work, captures and submits photographic evidence, and
                    responds to Quality Inspector corrections.
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-900">Quality Inspector</dt>
                  <dd className="text-graphite-700">
                    Reviews submitted evidence and records the final human accept or rework
                    inspection decisions.
                  </dd>
                </div>
              </dl>
            </div>
          </details>

          <p className="mt-4 text-[12.5px] leading-[19px] text-graphite-600">
            Need help accessing your account? Contact your Project Administrator or Platform
            Administrator to verify your account status, password, or project assignment.
          </p>
        </section>

        <footer className="login-footer">
          Team Tech Igniters · Geospatial Coordination &amp; Evidence QA
        </footer>
      </main>
    </div>
  )
}
