import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Outlet, Route, Routes } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { AuthProvider } from '../features/auth/AuthContext'
import { LoginPage } from '../features/auth/LoginPage'
import { ProfilePage } from '../features/auth/ProfilePage'
import { ProjectContractorsPage } from '../features/contractors/ProjectContractorsPage'
import { AuditTrailPage } from '../features/audit/AuditTrailPage'
import { CoordinationPage } from '../features/coordination/CoordinationPage'
import { MembershipsPage } from '../features/memberships/MembershipsPage'
import { ProjectDetailPage } from '../features/projects/ProjectDetailPage'
import { ProjectsListPage } from '../features/projects/ProjectsListPage'
import { WorkZonesPage } from '../features/work-zones/WorkZonesPage'
import { ProtectedRoute } from '../routes/ProtectedRoute'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
})

function MapWorkspacePlaceholder() {
  return (
    <section
      aria-label="Geospatial map canvas"
      className="flex flex-1 flex-col justify-between p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2">
          <h1 className="text-[20px] font-semibold text-graphite-900">
            Work-Zone Coordination Canvas
          </h1>
          <p className="mt-1 text-[13px] text-graphite-700">
            Leaflet + Geoman Free spatial surface scheduled for Phase 1 / Week 1 / Day 7.
          </p>
        </div>

        <div className="rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700 tabular-nums-mono">
          SRID 4326 · MultiPolygon
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-5 border-t-2 border-dashed border-graphite-500" />
            DRAFT
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-5 border-t-2 border-survey-blue-700" />
            ACTIVE
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-5 border-t-2 border-dotted border-hazard-crimson-700" />
            CONFLICT
          </span>
        </div>
        <span className="tabular-nums-mono text-[11px] text-graphite-500">
          Base map attribution: OpenStreetMap contributors
        </span>
      </div>
    </section>
  )
}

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
      <Route element={<ProtectedRoute />}>
        <Route element={<ProtectedShellLayout />}>
          <Route path="/" element={<MapWorkspacePlaceholder />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/projects" element={<ProjectsListPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
          <Route path="/projects/:projectId/contractors" element={<ProjectContractorsPage />} />
          <Route path="/projects/:projectId/members" element={<MembershipsPage />} />
          <Route path="/projects/:projectId/work-zones" element={<WorkZonesPage />} />
          <Route path="/projects/:projectId/coordination" element={<CoordinationPage />} />
          <Route path="/projects/:projectId/audit" element={<AuditTrailPage />} />
          <Route path="*" element={<MapWorkspacePlaceholder />} />
        </Route>
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
