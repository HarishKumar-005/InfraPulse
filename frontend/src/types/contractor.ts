export type ContractorStatus = 'ACTIVE' | 'INACTIVE'

export interface ProjectContractorRead {
  association_id: string
  project_id: string
  contractor_id: string
  contractor_name: string
  contractor_status: ContractorStatus
  is_active: boolean
  contact_name: string | null
  contact_email: string | null
  contact_phone: string | null
  added_by_user_id: string | null
  added_by_display_name: string | null
  created_at: string
  updated_at: string
  deactivated_at: string | null
  deactivated_by_user_id: string | null
}

export interface ProjectContractorListResponse {
  items: ProjectContractorRead[]
  total: number
  limit: number
  offset: number
}

export interface AvailableContractorSummary {
  id: string
  name: string
  status: ContractorStatus
}

export interface CreateAndAttachContractorRequest {
  name: string
  contact_name?: string | null
  contact_email?: string | null
  contact_phone?: string | null
}
