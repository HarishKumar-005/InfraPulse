import { useMutation } from '@tanstack/react-query'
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
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-6">
        <div className="min-w-0">
          <Breadcrumbs items={[{ label: 'Work-Zone Map', to: '/' }, { label: 'Operator Profile' }]} />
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
        <Button
          type="button"
          onClick={() => void logout('Signed out of InfraPulse.')}
          variant="secondary"
        >
          <Icon name="logOut" size={14} />
          <span>Sign out</span>
        </Button>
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
              {user.is_active ? 'ACTIVE' : 'INACTIVE'}
            </Badge>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Email</dt>
              <dd className="mt-0.5 break-all text-graphite-900 tabular-nums-mono">{user.email}</dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Platform Scope</dt>
              <dd className="mt-0.5">
                <Badge className="border border-line-300 bg-drafting-0 text-graphite-900 tabular-nums-mono">
                  {user.is_platform_admin ? 'PLATFORM_ADMINISTRATOR' : 'PROJECT_OPERATOR'}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Account ID</dt>
              <dd className="mt-0.5 break-all text-[12px] text-graphite-700 tabular-nums-mono">
                {user.id}
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Created (IST)</dt>
              <dd className="mt-0.5 text-[12px] text-graphite-700 tabular-nums-mono">
                {formatAppDateTime(user.created_at)}
              </dd>
            </div>
          </dl>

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
              role="alert"
              className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {profileError}
            </Alert>
          )}

          <form onSubmit={handleProfileSubmit} noValidate className="mt-5 space-y-4">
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
                className="mt-1 block w-full"
              />
            </div>

            <Button type="submit" disabled={profileMutation.isPending} variant="primary">
              {profileMutation.isPending ? 'Saving profile...' : 'Save profile'}
            </Button>
          </form>
        </Card>

        <Card className="border border-line-300 bg-drafting-0 p-6">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-4">
            <div>
              <h2 className="text-graphite-900">Change Password</h2>
              <p className="mt-0.5 text-[13px] text-graphite-700">
                Changing your password revokes your current access token and requires signing in
                again.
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
              role="alert"
              className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {passwordError}
            </Alert>
          )}

          <form onSubmit={handlePasswordSubmit} noValidate className="mt-5 space-y-4">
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
                aria-describedby="new-password-help"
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
                className="mt-1 block w-full"
              />
            </div>

            <Button type="submit" disabled={passwordMutation.isPending} variant="primary">
              {passwordMutation.isPending ? 'Updating password...' : 'Update password'}
            </Button>
          </form>
        </Card>
      </div>
    </section>
  )
}
