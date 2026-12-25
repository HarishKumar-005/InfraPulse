import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Brand, Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Input } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { invitationsApi } from '../../services/platformApi'
import { formatAppDateTime } from '../../utils/dateTime'

type AcceptMode = 'register' | 'signin'

function extractTokenFromHash(hashValue: string): string {
  if (!hashValue) return ''
  const raw = hashValue.startsWith('#') ? hashValue.slice(1) : hashValue
  const params = new URLSearchParams(raw)
  const token = params.get('token')
  return token ? token.trim() : ''
}

export function AcceptInvitationPage() {
  const navigate = useNavigate()
  const { user, isAuthenticated, login, logout, establishSession } = useAuth()

  const [rawToken, setRawToken] = useState<string>(() =>
    typeof window !== 'undefined' ? extractTokenFromHash(window.location.hash) : '',
  )
  const [manualTokenInput, setManualTokenInput] = useState('')
  const [mode, setMode] = useState<AcceptMode>('register')

  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  const [signInEmailOverride, setSignInEmailOverride] = useState<string | null>(null)
  const [signInPassword, setSignInPassword] = useState('')

  const [formError, setFormError] = useState<string | null>(null)
  const [acceptedProject, setAcceptedProject] = useState<{
    projectId: string
    projectName: string
  } | null>(null)

  useEffect(() => {
    if (typeof window !== 'undefined' && window.location.hash.includes('token=')) {
      window.history.replaceState(
        null,
        '',
        `${window.location.pathname}${window.location.search}`,
      )
    }
  }, [rawToken])

  const previewQuery = useQuery({
    queryKey: ['invitation-preview', rawToken],
    queryFn: () => invitationsApi.preview(rawToken),
    enabled: Boolean(rawToken) && !acceptedProject,
  })

  const effectiveSignInEmail = signInEmailOverride ?? previewQuery.data?.invited_email ?? ''

  const acceptExistingMutation = useMutation({
    mutationFn: () => invitationsApi.accept(rawToken),
    onSuccess: (res) => {
      setFormError(null)
      setAcceptedProject({ projectId: res.project_id, projectName: res.project_name })
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.message
          : 'This invitation could not be verified or completed with the supplied details.',
      )
    },
  })

  const registerAndAcceptMutation = useMutation({
    mutationFn: () =>
      invitationsApi.registerAndAccept({
        token: rawToken,
        display_name: displayName.trim(),
        password,
      }),
    onSuccess: (res) => {
      setFormError(null)
      if (res.access_token && res.user) {
        establishSession(res.access_token, res.user)
      }
      setAcceptedProject({ projectId: res.project_id, projectName: res.project_name })
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.message
          : 'This invitation could not be verified or completed with the supplied details.',
      )
    },
  })

  const signInAndAcceptMutation = useMutation({
    mutationFn: async () => {
      await login({ email: effectiveSignInEmail.trim(), password: signInPassword })
      return invitationsApi.accept(rawToken)
    },
    onSuccess: (res) => {
      setFormError(null)
      setAcceptedProject({ projectId: res.project_id, projectName: res.project_name })
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.message
          : 'This invitation could not be verified or completed with the supplied details.',
      )
    },
  })

  function handleRegisterSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!displayName.trim()) {
      setFormError('Display name is required.')
      return
    }
    if (password.length < 12) {
      setFormError('Password must be between 12 and 128 characters.')
      return
    }
    if (password !== confirmPassword) {
      setFormError('Password confirmation does not match.')
      return
    }
    registerAndAcceptMutation.mutate()
  }

  function handleSignInSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!effectiveSignInEmail.trim() || !signInPassword) {
      setFormError('Email and password are required to sign in and accept.')
      return
    }
    signInAndAcceptMutation.mutate()
  }

  const emailMismatch = Boolean(
    isAuthenticated &&
      user &&
      previewQuery.data &&
      user.email.toLowerCase() !== previewQuery.data.invited_email.toLowerCase(),
  )

  return (
    <div className="login-page">
      <main className="login-stage w-full max-w-xl">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="rounded-record bg-navigation px-3.5 py-2 text-drafting-0">
            <Brand />
          </div>
          <Link
            to={isAuthenticated ? '/projects' : '/login'}
            className="ui-button ui-button--secondary"
          >
            <span>{isAuthenticated ? 'Go to Projects' : 'Operator Sign In'}</span>
            <Icon name="arrow" size={14} />
          </Link>
        </div>

        <Card className="space-y-5 border border-line-300 bg-drafting-0 p-6">
          <div className="border-b border-line-200 pb-4">
            <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
              Single-Use Onboarding Invitation
            </p>
            <h1 className="mt-1 text-[24px] leading-[32px] font-semibold text-graphite-900">
              Project Administrator Onboarding
            </h1>
          </div>

          {acceptedProject ? (
            <div className="space-y-4">
              <Alert
                role="status"
                className="border border-survey-blue-700 bg-survey-blue-100 p-3.5 text-survey-blue-700"
              >
                Invitation accepted. You are now an active{' '}
                <strong>Project Administrator</strong> on <strong>{acceptedProject.projectName}</strong>.
              </Alert>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => navigate(`/projects/${acceptedProject.projectId}`)}
                >
                  Open Project Workspace
                </Button>
                <Button type="button" variant="secondary" onClick={() => navigate('/projects')}>
                  View All Projects
                </Button>
              </div>
            </div>
          ) : !rawToken ? (
            <div className="space-y-4">
              <Alert className="border border-line-300 bg-survey-50 p-3.5 text-graphite-700">
                Open your single-use invitation link or paste it below.
              </Alert>
              <form
                className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]"
                onSubmit={(e) => {
                  e.preventDefault()
                  const trimmed = extractTokenFromHash(manualTokenInput) || manualTokenInput.trim()
                  if (trimmed) setRawToken(trimmed)
                }}
              >
                <label htmlFor="invitation-code" className="font-semibold sm:col-span-2">Invitation token</label>
                <Input id="invitation-code" required
                  aria-label="Invitation token"
                  value={manualTokenInput}
                  onChange={(e) => setManualTokenInput(e.target.value)}
                  placeholder="Paste invitation token or link"
                  className="flex-1 font-mono text-[12px]"
                />
                <Button type="submit" variant="primary">
                  Verify Invitation
                </Button>
              </form>
            </div>
          ) : previewQuery.isLoading ? (
            <div role="status" aria-label="Verifying single-use invitation">
              <p className="mb-3 text-[13px] text-graphite-700">
                Verifying single-use invitation...
              </p>
              <CardListSkeleton cards={1} />
            </div>
          ) : previewQuery.isError || !previewQuery.data ? (
            <div className="space-y-3">
              <Alert
                role="alert"
                className="border border-hazard-crimson-700 bg-hazard-crimson-100 p-3.5 text-hazard-crimson-700"
              >
                {previewQuery.error instanceof ApiError
                  ? previewQuery.error.message
                  : 'This invitation could not be verified or completed with the supplied details.'}
              </Alert>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setRawToken('')
                    setManualTokenInput('')
                  }}
                >
                  Try another token
                </Button>
                <Link to="/login" className="ui-button ui-button--secondary">
                  Go to Sign in
                </Link>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="space-y-1 rounded-control border border-line-200 bg-survey-50 p-3.5 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-graphite-900">
                    Project: {previewQuery.data.project_name}
                  </span>
                  <Badge className="whitespace-nowrap border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
                    Project Administrator
                  </Badge>
                </div>
                <div className="text-graphite-700">
                  Locked Email: <strong className="font-mono">{previewQuery.data.invited_email}</strong>
                </div>
                <div className="text-[12px] text-graphite-500 tabular-nums-mono">
                  Expires: {formatAppDateTime(previewQuery.data.expires_at)}
                </div>
              </div>

              {formError && (
                <Alert
                  id="inv-form-error"
                  role="alert"
                  className="border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-hazard-crimson-700"
                >
                  {formError}
                </Alert>
              )}

              {isAuthenticated && user ? (
                <div className="space-y-3">
                  <p className="text-[13px] text-graphite-700">
                    Currently signed in as <strong>{user.email}</strong>.
                  </p>
                  {emailMismatch ? (
                    <Alert className="border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-hazard-crimson-700">
                      This invitation is locked to <code>{previewQuery.data.invited_email}</code>.
                      Sign out first to continue with the invited email.
                    </Alert>
                  ) : null}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      variant="primary"
                      disabled={emailMismatch || acceptExistingMutation.isPending}
                      onClick={() => acceptExistingMutation.mutate()}
                    >
                      {acceptExistingMutation.isPending
                        ? 'Accepting...'
                        : 'Accept Invitation'}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => void logout()}
                    >
                      Sign out to switch account
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div
                    role="tablist"
                    aria-label="Invitation acceptance method"
                    className="flex flex-wrap gap-2 border-b border-line-200 pb-3"
                  >
                    <Button
                      type="button"
                      role="tab"
                      id="inv-tab-register"
                      aria-selected={mode === 'register'}
                      aria-controls="inv-panel-register"
                      variant={mode === 'register' ? 'primary' : 'secondary'}
                      onClick={() => {
                        setMode('register')
                        setFormError(null)
                      }}
                    >
                      Create Invited Account
                    </Button>
                    <Button
                      type="button"
                      role="tab"
                      id="inv-tab-signin"
                      aria-selected={mode === 'signin'}
                      aria-controls="inv-panel-signin"
                      variant={mode === 'signin' ? 'primary' : 'secondary'}
                      onClick={() => {
                        setMode('signin')
                        setFormError(null)
                      }}
                    >
                      Sign In &amp; Accept Existing Account
                    </Button>
                  </div>

                  {mode === 'register' ? (
                    <form
                      id="inv-panel-register"
                      role="tabpanel"
                      aria-labelledby="inv-tab-register"
                      onSubmit={handleRegisterSubmit}
                      noValidate
                      className="space-y-3"
                    >
                      <div>
                        <label
                          htmlFor="inv-locked-email"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Invited Email (Fixed)
                        </label>
                        <Input
                          id="inv-locked-email"
                          type="email"
                          readOnly
                          disabled
                          value={previewQuery.data.invited_email}
                          className="mt-1 w-full"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="inv-display-name"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Full Name / Display Name *
                        </label>
                        <Input
                          id="inv-display-name"
                          required
                          maxLength={150}
                          value={displayName}
                          onChange={(e) => setDisplayName(e.target.value)}
                          aria-invalid={Boolean(formError)}
                          aria-describedby={formError ? 'inv-form-error' : undefined}
                          placeholder="e.g., Meera Krishnan"
                          className="mt-1 w-full"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="inv-password"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Password (minimum 12 characters) *
                        </label>
                        <Input
                          id="inv-password"
                          type="password"
                          required
                          minLength={12}
                          maxLength={128}
                          autoComplete="new-password"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          className="mt-1 w-full"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="inv-password-confirm"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Confirm Password *
                        </label>
                        <Input
                          id="inv-password-confirm"
                          type="password"
                          required
                          minLength={12}
                          maxLength={128}
                          autoComplete="new-password"
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          className="mt-1 w-full"
                        />
                      </div>

                      <Button
                        type="submit"
                        variant="primary"
                        disabled={registerAndAcceptMutation.isPending}
                        className="w-full"
                      >
                        {registerAndAcceptMutation.isPending
                          ? 'Creating Account...'
                          : 'Create Account & Accept Project Admin Role'}
                      </Button>
                    </form>
                  ) : (
                    <form
                      id="inv-panel-signin"
                      role="tabpanel"
                      aria-labelledby="inv-tab-signin"
                      onSubmit={handleSignInSubmit}
                      noValidate
                      className="space-y-3"
                    >
                      <div>
                        <label
                          htmlFor="inv-signin-email"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Email *
                        </label>
                        <Input
                          id="inv-signin-email"
                          type="email"
                          required
                          autoComplete="username"
                          value={effectiveSignInEmail}
                          onChange={(e) => setSignInEmailOverride(e.target.value)}
                          className="mt-1 w-full"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor="inv-signin-password"
                          className="block text-[12px] font-semibold text-graphite-700"
                        >
                          Password *
                        </label>
                        <Input
                          id="inv-signin-password"
                          type="password"
                          required
                          autoComplete="current-password"
                          value={signInPassword}
                          onChange={(e) => setSignInPassword(e.target.value)}
                          className="mt-1 w-full"
                        />
                      </div>
                      <Button
                        type="submit"
                        variant="primary"
                        disabled={signInAndAcceptMutation.isPending}
                        className="w-full"
                      >
                        {signInAndAcceptMutation.isPending
                          ? 'Signing In & Accepting...'
                          : 'Sign In & Accept Invitation'}
                      </Button>
                    </form>
                  )}
                </div>
              )}
            </div>
          )}
        </Card>
      </main>
    </div>
  )
}
