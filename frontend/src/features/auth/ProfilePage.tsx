import { projectApi } from '../../services/projectApi'
import { roleLabelOrSystem } from '../coordination/statusHelpers'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Input } from '../../components/ui/Primitives'
import { useToast } from '../../components/ui/ToastProvider'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { formatAppDateTime } from '../../utils/dateTime'

export function ProfilePage() {
  const { user, updateUser, logout } = useAuth()
  const memberships = useQuery({
    queryKey: ['projects', 'my-workspace'],
    queryFn: () => projectApi.listAll(),
    staleTime: 60_000,
    enabled: Boolean(user),
  })
  const { pushToast } = useToast()
  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [profileError, setProfileError] = useState<string | null>(null)
  const [profileStatus, setProfileStatus] = useState<string | null>(null)

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPasswords, setShowPasswords] = useState(false)
  const [passwordError, setPasswordError] = useState<string | null>(null)

  const displayNameRef = useRef<HTMLInputElement>(null)
  const currentPwRef = useRef<HTMLInputElement>(null)
  const newPwRef = useRef<HTMLInputElement>(null)
  const confirmPwRef = useRef<HTMLInputElement>(null)

  const profileMutation = useMutation({
    mutationFn: (name: string) => authApi.updateProfile({ display_name: name }),
    onSuccess: (updated) => {
      updateUser(updated)
      setDisplayName(updated.display_name)
      setProfileError(null)
      setProfileStatus('Profile display name updated.')
      pushToast({
        tone: 'success',
        title: 'Profile updated',
        description: `Display name saved as ${updated.display_name}.`,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to update profile.'
      setProfileStatus(null)
      setProfileError(msg)
      pushToast({ tone: 'error', title: 'Profile update failed', description: msg })
    },
  })

  const passwordMutation = useMutation({
    mutationFn: () =>
      authApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_new_password: confirmPassword,
      }),
    onSuccess: async () => {
      await logout('Password updated. Sign in again with your new password.')
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to change password.'
      setPasswordError(msg)
      pushToast({ tone: 'error', title: 'Password change failed', description: msg })
    },
  })

  function handleProfileSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setProfileStatus(null)
    const trimmed = displayName.trim()
    if (!trimmed) {
      setProfileError('Display name is required.')
      displayNameRef.current?.focus()
      return
    }
    setProfileError(null)
    profileMutation.mutate(trimmed)
  }

  function handlePasswordSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!currentPassword) {
      setPasswordError('Current password is required.')
      currentPwRef.current?.focus()
      return
    }
    if (newPassword.length < 12 || newPassword.length > 128) {
      setPasswordError('New password must be between 12 and 128 characters.')
      newPwRef.current?.focus()
      return
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('New password and confirmation do not match.')
      confirmPwRef.current?.focus()
      return
    }
    setPasswordError(null)
    passwordMutation.mutate()
  }

  if (!user) {
    return null
  }

  return (
    <section
      aria-labelledby="profile-heading"
      className="atlas-page flex flex-1 flex-col"
    >
      <header className="border-b border-line-200 pb-6">
        <div className="min-w-0">
          <Breadcrumbs items={[{ label: 'My Workspace', to: '/' }, { label: 'Operator Profile' }]} />
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Account Settings
          </p>
          <h1 id="profile-heading" className="mt-1 text-graphite-900">
            Operator Profile
          </h1>
          <p className="mt-1 text-[14px] text-graphite-700">
            Manage your operator display name and active credential security.
          </p>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="border border-line-300 bg-drafting-0 p-6">
          <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-4">
            <div>
              <h2 className="text-graphite-900">Identity &amp; Display Name</h2>
              <p className="mt-0.5 text-[13px] text-graphite-700">
                Recorded on audit events and human inspection entries.
              </p>
            </div>
            <Badge className="border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
              {user.is_active ? 'Active' : 'Inactive'}
            </Badge>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Email</dt>
              <dd className="mt-0.5 break-all text-graphite-900 tabular-nums-mono">{user.email}</dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Account Scope</dt>
              <dd className="mt-0.5">
                <Badge className="border border-line-300 bg-drafting-0 text-graphite-900">
                  {user.is_platform_admin ? 'Platform Administrator' : 'Project Operator'}
                </Badge>
              </dd>
            </div>
          </dl>

          <details className="mt-3 rounded-control border border-line-200 bg-paper-100 px-3.5 py-2 text-[12px]">
            <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
              Technical account details
            </summary>
            <dl className="mt-2 grid grid-cols-1 gap-2 border-t border-line-200 pt-2 sm:grid-cols-2">
              <div>
                <dt className="font-semibold text-graphite-700">Account ID</dt>
                <dd className="mt-0.5 break-all text-graphite-700 tabular-nums-mono">
                  {user.id}
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-graphite-700">Created (IST)</dt>
                <dd className="mt-0.5 text-graphite-700 tabular-nums-mono">
                  {formatAppDateTime(user.created_at)}
                </dd>
              </div>
            </dl>
          </details>

          {profileStatus && (
            <Alert
              role="status"
              className="mt-4 border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {profileStatus}
            </Alert>
          )}

          {profileError && (
            <Alert
              id="profile-display-name-error"
              role="alert"
              className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {profileError}
            </Alert>
          )}

          <form aria-label="Operator identity" onSubmit={handleProfileSubmit} noValidate className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="profile-display-name"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Display name <span aria-hidden="true">*</span>
              </label>
              <Input
                ref={displayNameRef}
                id="profile-display-name"
                name="display_name"
                type="text"
                maxLength={150}
                required
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value)
                  if (profileError) setProfileError(null)
                }}
                aria-invalid={Boolean(profileError)}
                aria-describedby={profileError ? 'profile-display-name-error' : undefined}
                className="mt-1 block w-full"
              />
            </div>

            <Button type="submit" disabled={profileMutation.isPending} variant="primary">
              {profileMutation.isPending ? 'Saving profile...' : 'Save profile'}
            </Button>
          </form>
          <section aria-labelledby="profile-access" className="mt-5 border-t border-line-200 pt-4">
            <h2 id="profile-access">Project access</h2>
            <p className="my-2 text-sm text-graphite-700">Times display in India Standard Time (Asia/Kolkata).</p>
            {memberships.isPending ? <p role="status">Loading memberships…</p>
              : memberships.isError ? <div role="alert">Could not load project access.{' '}
                <Button variant="secondary" onClick={() => void memberships.refetch()}>Retry</Button></div>
              : memberships.data.items.length === 0 ? <p>No project memberships.</p>
              : <ul className="divide-y divide-line-200">
                  {memberships.data.items.map(project => (
                    <li key={project.id} className="flex flex-wrap justify-between gap-2 py-2 text-sm">
                      <strong>{project.name}{project.status === 'ARCHIVED' && ' (Archived)'}</strong>
                      <span>{roleLabelOrSystem(project.my_role_code)}</span>
                    </li>
                  ))}
                </ul>}
          </section>
        </Card>

        <Card className="border border-line-300 bg-drafting-0 p-6">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-4">
            <div>
              <h2 className="text-graphite-900">Change Password</h2>
              <p className="mt-0.5 text-[13px] text-graphite-700">
                After updating your password, you will be signed out of this session and asked to
                sign in again.
              </p>
            </div>
            <Button
              type="button"
              aria-pressed={showPasswords}
              onClick={() => setShowPasswords((prev) => !prev)}
              variant="secondary"
            >
              <Icon name={showPasswords ? 'eyeOff' : 'eye'} size={15} />
              <span>{showPasswords ? 'Hide passwords' : 'Show passwords'}</span>
            </Button>
          </div>

          {passwordError && (
            <Alert
              id="profile-password-error"
              role="alert"
              className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {passwordError}
            </Alert>
          )}

          <form aria-label="Update password" onSubmit={handlePasswordSubmit} noValidate className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="current-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Current password <span aria-hidden="true">*</span>
              </label>
              <Input
                ref={currentPwRef}
                id="current-password"
                name="current_password"
                type={showPasswords ? 'text' : 'password'}
                autoComplete="current-password"
                required
                value={currentPassword}
                onChange={(e) => {
                  setCurrentPassword(e.target.value)
                  if (passwordError) setPasswordError(null)
                }}
                aria-invalid={Boolean(passwordError)}
                aria-describedby={passwordError ? 'profile-password-error' : undefined}
                className="mt-1 block w-full"
              />
            </div>

            <div>
              <label
                htmlFor="new-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                New password <span aria-hidden="true">*</span>
              </label>
              <Input
                ref={newPwRef}
                id="new-password"
                name="new_password"
                type={showPasswords ? 'text' : 'password'}
                autoComplete="new-password"
                minLength={12}
                maxLength={128}
                aria-invalid={Boolean(passwordError)}
                aria-describedby={
                  passwordError ? 'new-password-help profile-password-error' : 'new-password-help'
                }
                required
                value={newPassword}
                onChange={(e) => {
                  setNewPassword(e.target.value)
                  if (passwordError) setPasswordError(null)
                }}
                className="mt-1 block w-full"
              />
              <p id="new-password-help" className="mt-1 text-[12px] text-graphite-500">
                12 to 128 characters.
              </p>
            </div>

            <div>
              <label
                htmlFor="confirm-new-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Confirm new password <span aria-hidden="true">*</span>
              </label>
              <Input
                ref={confirmPwRef}
                id="confirm-new-password"
                name="confirm_new_password"
                type={showPasswords ? 'text' : 'password'}
                autoComplete="new-password"
                minLength={12}
                maxLength={128}
                required
                value={confirmPassword}
                onChange={(e) => {
                  setConfirmPassword(e.target.value)
                  if (passwordError) setPasswordError(null)
                }}
                aria-invalid={Boolean(passwordError)}
                aria-describedby={passwordError ? 'profile-password-error' : undefined}
                className="mt-1 block w-full"
              />
            </div>

            <p className="text-sm font-medium text-graphite-700">Updating your password signs you out. Sign in again with your new password.</p>
            <Button type="submit" disabled={passwordMutation.isPending} variant="primary">
              {passwordMutation.isPending ? 'Updating password...' : 'Update password'}
            </Button>
          </form>
        </Card>
      </div>
    </section>
  )
}
