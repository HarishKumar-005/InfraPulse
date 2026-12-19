import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthContext, type AuthContextValue } from '../../hooks/useAuth'
import { configureApiAuth } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import type { LoginRequest, LoginResponse, UserPublic } from '../../types/auth'

let sharedRefreshFlight: Promise<LoginResponse | null> | null = null

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const [accessToken, setAccessToken] = useState<string | null>(null)
  const [user, setUser] = useState<UserPublic | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [sessionNotice, setSessionNotice] = useState<string | null>(null)

  const tokenRef = useRef<string | null>(null)
  const loggingOutRef = useRef(false)
  const sessionEpochRef = useRef(0)

  const clearSession = useCallback(
    (notice?: string) => {
      sessionEpochRef.current += 1
      tokenRef.current = null
      setAccessToken(null)
      setUser(null)
      setIsInitializing(false)
      setSessionNotice(notice ?? null)
      void queryClient.cancelQueries()
      queryClient.removeQueries()
      loggingOutRef.current = false
    },
    [queryClient],
  )

  const refreshSession = useCallback(async (): Promise<string | null> => {
    if (loggingOutRef.current) {
      return null
    }
    const epochAtStart = sessionEpochRef.current
    if (!sharedRefreshFlight) {
      sharedRefreshFlight = authApi
        .refresh()
        .catch(() => null)
        .finally(() => {
          sharedRefreshFlight = null
        })
    }
    const refreshed = await sharedRefreshFlight
    if (!refreshed || loggingOutRef.current || sessionEpochRef.current !== epochAtStart) {
      return null
    }
    tokenRef.current = refreshed.access_token
    setAccessToken(refreshed.access_token)
    setUser(refreshed.user)
    setSessionNotice(null)
    return refreshed.access_token
  }, [])

  useEffect(() => {
    configureApiAuth(
      () => tokenRef.current,
      () => {
        if (loggingOutRef.current) return
        clearSession('Your session expired or was revoked. Please sign in again.')
      },
      refreshSession,
    )
  }, [clearSession, refreshSession])

  useEffect(() => {
    let active = true
    const epochAtStart = sessionEpochRef.current
    void (async () => {
      if (!sharedRefreshFlight) {
        sharedRefreshFlight = authApi
          .refresh()
          .catch(() => null)
          .finally(() => {
            sharedRefreshFlight = null
          })
      }
      const restored = await sharedRefreshFlight
      if (!active) {
        return
      }
      if (loggingOutRef.current || sessionEpochRef.current !== epochAtStart) {
        setIsInitializing(false)
        return
      }
      if (restored) {
        tokenRef.current = restored.access_token
        setAccessToken(restored.access_token)
        setUser(restored.user)
        setSessionNotice(null)
      }
      setIsInitializing(false)
    })()

    return () => {
      active = false
    }
  }, [])

  const establishSession = useCallback(
    (nextToken: string, nextUser: UserPublic) => {
      sessionEpochRef.current += 1
      loggingOutRef.current = false
      tokenRef.current = nextToken
      setAccessToken(nextToken)
      setUser(nextUser)
      setIsInitializing(false)
      queryClient.clear()
      setSessionNotice(null)
    },
    [queryClient],
  )

  const login = useCallback(async (credentials: LoginRequest) => {
    sessionEpochRef.current += 1
    loggingOutRef.current = false
    const response = await authApi.login(credentials)
    tokenRef.current = response.access_token
    setAccessToken(response.access_token)
    setUser(response.user)
    setIsInitializing(false)
    setSessionNotice(null)
  }, [])

  const logout = useCallback(
    async (notice?: string) => {
      sessionEpochRef.current += 1
      loggingOutRef.current = true
      setAccessToken(null)
      setUser(null)
      setIsInitializing(false)
      setSessionNotice(notice ?? null)
      try {
        await queryClient.cancelQueries()
        await authApi.logout()
      } catch {
        // Always clear local session state on explicit logout even if the token already expired.
      } finally {
        clearSession(notice)
      }
    },
    [clearSession, queryClient],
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
      isInitializing,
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
      isInitializing,
      login,
      logout,
      sessionNotice,
      updateUser,
      user,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
