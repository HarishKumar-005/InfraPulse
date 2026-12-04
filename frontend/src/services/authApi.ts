import type {
  ChangePasswordRequest,
  LoginRequest,
  LoginResponse,
  StatusMessageResponse,
  UpdateProfileRequest,
  UserPublic,
} from '../types/auth'
import { apiRequest } from './apiClient'

export const authApi = {
  login(body: LoginRequest): Promise<LoginResponse> {
    return apiRequest<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(body),
      skipAuth: true,
    })
  },

  getMe(): Promise<UserPublic> {
    return apiRequest<UserPublic>('/auth/me', {
      method: 'GET',
    })
  },

  updateProfile(body: UpdateProfileRequest): Promise<UserPublic> {
    return apiRequest<UserPublic>('/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
  },

  logout(): Promise<StatusMessageResponse> {
    return apiRequest<StatusMessageResponse>('/auth/logout', {
      method: 'POST',
      ignoreUnauthorized: true,
    })
  },

  changePassword(body: ChangePasswordRequest): Promise<StatusMessageResponse> {
    return apiRequest<StatusMessageResponse>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },
}
