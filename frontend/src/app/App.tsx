import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'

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

export function AppRoutes() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<MapWorkspacePlaceholder />} />
        <Route path="*" element={<MapWorkspacePlaceholder />} />
      </Routes>
    </AppShell>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  )
}
