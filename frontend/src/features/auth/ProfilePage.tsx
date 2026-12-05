import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { useAuth } from '../../hooks/useAuth'
import { formatAppDateTime } from '../../utils/dateTime'

export function ProfilePage() {
  const { user, updateUser, logout } = useAuth()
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
    },
    onError: (err: unknown) => {
      setProfileStatus(null)
      setProfileError(err instanceof ApiError ? err.message : 'Unable to update profile.')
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
      setPasswordError(err instanceof ApiError ? err.message : 'Unable to change password.')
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
      className="flex flex-1 flex-col gap-6 overflow-y-auto p-4 lg:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-300 pb-4">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Account Settings
          </p>
          <h1 id="profile-heading" className="text-[26px] leading-[34px] font-semibold text-graphite-900">
            Operator Profile
          </h1>
        </div>
        <button
          type="button"
          onClick={() => void logout('Signed out of InfraPulse.')}
          className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
        >
          Sign out
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Account summary & display name update */}
        <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4">
          <h2 className="text-[20px] leading-[28px] font-semibold text-graphite-900">
            Identity &amp; Display Name
          </h2>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-[4px] border border-line-200 bg-survey-50 p-3 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Email</dt>
              <dd className="mt-0.5 break-all text-graphite-900 tabular-nums-mono">{user.email}</dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Account Status</dt>
              <dd className="mt-0.5">
                <span className="inline-block rounded-[2px] border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[11px] font-semibold text-survey-blue-700">
                  {user.is_active ? 'ACTIVE' : 'INACTIVE'}
                </span>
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
            <div
              role="status"
              className="mt-4 rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {profileStatus}
            </div>
          )}

          {profileError && (
            <div
              role="alert"
              className="mt-4 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {profileError}
            </div>
          )}

          <form onSubmit={handleProfileSubmit} noValidate className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="profile-display-name"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Display name <span aria-hidden="true">*</span>
              </label>
              <input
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
              />
            </div>

            <button
              type="submit"
              disabled={profileMutation.isPending}
              className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 py-2 text-[14px] font-semibold text-drafting-0 hover:opacity-95 disabled:opacity-60"
            >
              {profileMutation.isPending ? 'Saving profile...' : 'Save profile'}
            </button>
          </form>
        </div>

        {/* Password change */}
        <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              Change Password
            </h2>
            <button
              type="button"
              aria-pressed={showPasswords}
              onClick={() => setShowPasswords((prev) => !prev)}
              className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-line-300 bg-survey-50 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-paper-100"
            >
              {showPasswords ? 'Hide passwords' : 'Show passwords'}
            </button>
          </div>
          <p className="mt-1 text-[13px] text-graphite-700">
            Changing your password revokes your current access token and requires signing in again.
          </p>

          {passwordError && (
            <div
              role="alert"
              className="mt-4 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {passwordError}
            </div>
          )}

          <form onSubmit={handlePasswordSubmit} noValidate className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="current-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Current password <span aria-hidden="true">*</span>
              </label>
              <input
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
              />
            </div>

            <div>
              <label
                htmlFor="new-password"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                New password <span aria-hidden="true">*</span>
              </label>
              <input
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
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
              <input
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
              />
            </div>

            <button
              type="submit"
              disabled={passwordMutation.isPending}
              className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 py-2 text-[14px] font-semibold text-drafting-0 hover:opacity-95 disabled:opacity-60"
            >
              {passwordMutation.isPending ? 'Updating password...' : 'Update password'}
            </button>
          </form>
        </div>
      </div>
    </section>
  )
}
