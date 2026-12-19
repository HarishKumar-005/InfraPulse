import { createContext, useContext } from 'react'
import type { LoginRequest, UserPublic } from '../types/auth'

export interface AuthContextValue {
  user: UserPublic | null
  accessToken: string | null
  isAuthenticated: boolean
  isInitializing: boolean
  sessionNotice: string | null
  login: (credentials: LoginRequest) => Promise<void>
  establishSession: (accessToken: string, user: UserPublic) => void
  logout: (notice?: string) => Promise<void>
  clearSession: (notice?: string) => void
  updateUser: (updated: UserPublic) => void
  clearSessionNotice: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}
