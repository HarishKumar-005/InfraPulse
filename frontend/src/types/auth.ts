export type PlatformRoleCode = 'PLATFORM_ADMINISTRATOR'

export interface UserPublic {
  id: string
  email: string
  display_name: string
  is_active: boolean
  is_platform_admin?: boolean
  platform_roles?: PlatformRoleCode[]
  created_at: string
  updated_at: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface LoginResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: UserPublic
}

export interface UpdateProfileRequest {
  display_name: string
}

export interface ChangePasswordRequest {
  current_password: string
  new_password: string
  confirm_new_password: string
}

export interface StatusMessageResponse {
  message: string
}

export interface ApiErrorDetail {
  code: string
  message: string
  field?: string
  work_package_id?: string
  title?: string
  status?: string
}

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details: ApiErrorDetail[]
    request_id: string
  }
}
