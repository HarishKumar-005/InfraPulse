import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Outlet, Route, Routes } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { ToastProvider } from '../components/ui/ToastProvider'
import { AuthProvider } from '../features/auth/AuthContext'
import { LoginPage } from '../features/auth/LoginPage'
import { ProfilePage } from '../features/auth/ProfilePage'
import { ProjectContractorsPage } from '../features/contractors/ProjectContractorsPage'
import { AuditTrailPage } from '../features/audit/AuditTrailPage'
import { ActivityCompatibilityPage } from '../features/activities/ActivityCompatibilityPage'
import { ChecklistsPage } from '../features/checklists/ChecklistsPage'
import { CoordinationPage } from '../features/coordination/CoordinationPage'
import { AcceptInvitationPage } from '../features/invitations/AcceptInvitationPage'
import { MembershipsPage } from '../features/memberships/MembershipsPage'
import { PlatformAdminPage } from '../features/platform-admin/PlatformAdminPage'
import { ProjectDetailPage } from '../features/projects/ProjectDetailPage'
import { ProjectsListPage } from '../features/projects/ProjectsListPage'
import { MapOverviewPage } from '../features/work-zones/MapOverviewPage'
import { WorkZonesPage } from '../features/work-zones/WorkZonesPage'
import { SpatialAnalysisPage } from '../features/spatial-analysis/SpatialAnalysisPage'
import { ProtectedRoute } from '../routes/ProtectedRoute'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
})

function ProtectedShellLayout() {
  return (
    <AppShell>
      <Outlet />
    </AppShell>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/invitations/accept" element={<AcceptInvitationPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<ProtectedShellLayout />}>
          <Route path="/" element={<MapOverviewPage />} />
          <Route path="/platform-admin" element={<PlatformAdminPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/projects" element={<ProjectsListPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
          <Route path="/projects/:projectId/contractors" element={<ProjectContractorsPage />} />
          <Route path="/projects/:projectId/members" element={<MembershipsPage />} />
          <Route path="/projects/:projectId/work-zones" element={<WorkZonesPage />} />
          <Route path="/projects/:projectId/spatial-analysis" element={<SpatialAnalysisPage />} />
          <Route path="/projects/:projectId/coordination" element={<CoordinationPage />} />
          <Route path="/projects/:projectId/activities" element={<ActivityCompatibilityPage />} />
          <Route path="/projects/:projectId/checklists" element={<ChecklistsPage />} />
          <Route path="/projects/:projectId/audit" element={<AuditTrailPage />} />
          <Route path="*" element={<MapOverviewPage />} />
        </Route>
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  )
}
