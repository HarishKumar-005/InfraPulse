import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthContext, type AuthContextValue } from '../../hooks/useAuth'
import { configureApiAuth } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import type { LoginRequest, UserPublic } from '../../types/auth'

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const [accessToken, setAccessToken] = useState<string | null>(null)
  const [user, setUser] = useState<UserPublic | null>(null)
  const [sessionNotice, setSessionNotice] = useState<string | null>(null)

  const tokenRef = useRef<string | null>(null)

  useEffect(() => {
    tokenRef.current = accessToken
  }, [accessToken])

  const clearSession = useCallback(
    (notice?: string) => {
      tokenRef.current = null
      setAccessToken(null)
      setUser(null)
      queryClient.clear()
      setSessionNotice(notice ?? null)
    },
    [queryClient],
  )

  useEffect(() => {
    configureApiAuth(
      () => tokenRef.current,
      () => clearSession('Your session expired or was revoked. Please sign in again.'),
    )
  }, [clearSession])

  const establishSession = useCallback(
    (nextToken: string, nextUser: UserPublic) => {
      tokenRef.current = nextToken
      setAccessToken(nextToken)
      setUser(nextUser)
      queryClient.clear()
      setSessionNotice(null)
    },
    [queryClient],
  )

  const login = useCallback(async (credentials: LoginRequest) => {
    const response = await authApi.login(credentials)
    tokenRef.current = response.access_token
    setAccessToken(response.access_token)
    setUser(response.user)
    setSessionNotice(null)
  }, [])

  const logout = useCallback(
    async (notice?: string) => {
      try {
        if (tokenRef.current) {
          await authApi.logout()
        }
      } catch {
        // Always clear local session state on explicit logout even if the token already expired.
      } finally {
        clearSession(notice)
      }
    },
    [clearSession],
  )

  const updateUser = useCallback((updated: UserPublic) => {
    setUser(updated)
  }, [])

  const clearSessionNotice = useCallback(() => {
    setSessionNotice(null)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      accessToken,
      isAuthenticated: Boolean(accessToken && user),
      sessionNotice,
      login,
      establishSession,
      logout,
      clearSession,
      updateUser,
      clearSessionNotice,
    }),
    [
      accessToken,
      clearSession,
      clearSessionNotice,
      establishSession,
      login,
      logout,
      sessionNotice,
      updateUser,
      user,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
