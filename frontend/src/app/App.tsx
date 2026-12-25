import { Suspense, lazy } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { RouteErrorBoundary } from '../components/ui/RouteErrorBoundary'
import { CardListSkeleton } from '../components/ui/Skeleton'
import { ToastProvider } from '../components/ui/ToastProvider'
import { AuthProvider } from '../features/auth/AuthContext'
import { DraftNavigationGuardProvider } from '../features/coordination/DraftNavigationGuardContext'
import { LoginPage } from '../features/auth/LoginPage'
import { ProfilePage } from '../features/auth/ProfilePage'
import { NotFoundPage } from '../features/errors/NotFoundPage'
import { AcceptInvitationPage } from '../features/invitations/AcceptInvitationPage'
import { ProtectedRoute } from '../routes/ProtectedRoute'

const MyWorkspacePage = lazy(() =>
  import('../features/dashboard/MyWorkspacePage').then(m => ({ default: m.MyWorkspacePage })),
)
const ProjectContractorsPage = lazy(() =>
  import('../features/contractors/ProjectContractorsPage').then((m) => ({
    default: m.ProjectContractorsPage,
  })),
)
const AuditTrailPage = lazy(() =>
  import('../features/audit/AuditTrailPage').then((m) => ({ default: m.AuditTrailPage })),
)
const ActivityCompatibilityPage = lazy(() =>
  import('../features/activities/ActivityCompatibilityPage').then((m) => ({
    default: m.ActivityCompatibilityPage,
  })),
)
const ChecklistsPage = lazy(() =>
  import('../features/checklists/ChecklistsPage').then((m) => ({ default: m.ChecklistsPage })),
)
const CoordinationPage = lazy(() =>
  import('../features/coordination/CoordinationPage').then((m) => ({
    default: m.CoordinationPage,
  })),
)
const WorkPackageWorkspacePage = lazy(() =>
  import('../features/coordination/WorkPackageWorkspacePage').then((m) => ({
    default: m.WorkPackageWorkspacePage,
  })),
)
const MembershipsPage = lazy(() =>
  import('../features/memberships/MembershipsPage').then((m) => ({ default: m.MembershipsPage })),
)
const PlatformAdminPage = lazy(() =>
  import('../features/platform-admin/PlatformAdminPage').then((m) => ({
    default: m.PlatformAdminPage,
  })),
)
const ProjectDetailPage = lazy(() =>
  import('../features/projects/ProjectDetailPage').then((m) => ({
    default: m.ProjectDetailPage,
  })),
)
const ProjectsListPage = lazy(() =>
  import('../features/projects/ProjectsListPage').then((m) => ({ default: m.ProjectsListPage })),
)
const MapOverviewPage = lazy(() =>
  import('../features/work-zones/MapOverviewPage').then((m) => ({ default: m.MapOverviewPage })),
)
const WorkZonesPage = lazy(() =>
  import('../features/work-zones/WorkZonesPage').then((m) => ({ default: m.WorkZonesPage })),
)
const SpatialAnalysisPage = lazy(() =>
  import('../features/spatial-analysis/SpatialAnalysisPage').then((m) => ({
    default: m.SpatialAnalysisPage,
  })),
)
const PaymentsListPage = lazy(() =>
  import('../features/payments/PaymentsListPage').then((m) => ({
    default: m.PaymentsListPage,
  })),
)
const PaymentMilestoneDetailPage = lazy(() =>
  import('../features/payments/PaymentMilestoneDetailPage').then((m) => ({
    default: m.PaymentMilestoneDetailPage,
  })),
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
})

function ProtectedShellLayout() {
  const { pathname } = useLocation()
  return (
    <DraftNavigationGuardProvider>
      <AppShell>
        <RouteErrorBoundary resetKey={pathname}>
          <Suspense
            fallback={
              <div role="status" aria-label="Loading workspace view" className="atlas-page">
                <CardListSkeleton cards={3} />
              </div>
            }
          >
            <Outlet key={pathname.startsWith('/projects/') ? pathname.split('/')[2] : undefined} />
          </Suspense>
        </RouteErrorBoundary>
      </AppShell>
    </DraftNavigationGuardProvider>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/invitations/accept" element={<AcceptInvitationPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<ProtectedShellLayout />}>
          <Route path="/" element={<MyWorkspacePage />} />
          <Route path="/work-zone-map" element={<MapOverviewPage />} />
          <Route path="/platform-admin" element={<PlatformAdminPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/projects" element={<ProjectsListPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
          <Route path="/projects/:projectId/contractors" element={<ProjectContractorsPage />} />
          <Route path="/projects/:projectId/members" element={<MembershipsPage />} />
          <Route path="/projects/:projectId/work-zones" element={<WorkZonesPage />} />
          <Route path="/projects/:projectId/spatial-analysis" element={<SpatialAnalysisPage />} />
          <Route path="/projects/:projectId/coordination" element={<CoordinationPage />} />
          <Route
            path="/projects/:projectId/work-packages/:workPackageId"
            element={<WorkPackageWorkspacePage />}
          />
          <Route path="/projects/:projectId/activities" element={<ActivityCompatibilityPage />} />
          <Route path="/projects/:projectId/checklists" element={<ChecklistsPage />} />
          <Route path="/projects/:projectId/payments" element={<PaymentsListPage />} />
          <Route
            path="/projects/:projectId/payments/:milestoneId"
            element={<PaymentMilestoneDetailPage />}
          />
          <Route path="/projects/:projectId/audit" element={<AuditTrailPage />} />
          <Route path="*" element={<NotFoundPage />} />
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
