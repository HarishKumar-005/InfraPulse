import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import type { RoleCode } from '../../types/domain'

interface NavDestination {
  to: string
  label: string
  shortCode: string
  roles: readonly RoleCode[]
}

const NAV_DESTINATIONS: readonly NavDestination[] = [
  {
    to: '/',
    label: 'Work-Zone Map',
    shortCode: 'MAP',
    roles: [
      'PROJECT_ADMINISTRATOR',
      'CONTRACTOR_SUPERVISOR',
      'FIELD_ENGINEER',
      'QUALITY_INSPECTOR',
    ],
  },
  {
    to: '/projects',
    label: 'Projects & Contractors',
    shortCode: 'PRJ',
    roles: ['PROJECT_ADMINISTRATOR'],
  },
  {
    to: '/packages',
    label: 'Work Packages',
    shortCode: 'PKG',
    roles: [
      'PROJECT_ADMINISTRATOR',
      'CONTRACTOR_SUPERVISOR',
      'FIELD_ENGINEER',
      'QUALITY_INSPECTOR',
    ],
  },
  {
    to: '/inspections',
    label: 'QA Inspections',
    shortCode: 'QA',
    roles: ['QUALITY_INSPECTOR'],
  },
]

interface AppShellProps {
  activeRole?: RoleCode
  children: React.ReactNode
}

export function AppShell({
  activeRole = 'PROJECT_ADMINISTRATOR',
  children,
}: AppShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(true)
  const visibleDestinations = NAV_DESTINATIONS.filter((item) =>
    item.roles.includes(activeRole),
  )

  return (
    <div className="flex min-h-dvh w-full flex-col bg-paper-100 text-graphite-900">
      <a
        href="#main-workspace"
        className="visually-hidden fixed top-2 left-2 z-50 rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[12px] font-semibold text-survey-blue-700"
      >
        Skip to map workspace
      </a>

      {/* Top utility bar (56px desktop height per DESIGN.md) */}
      <header className="flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-line-300 bg-paper-100 px-4 py-2">
        <div className="flex items-center gap-3 min-w-0">
          <span className="inline-flex h-7 items-center rounded-[2px] border border-line-300 bg-drafting-0 px-2 text-[12px] font-semibold tracking-wide text-graphite-900">
            INFRAPULSE
          </span>
          <span className="truncate text-[13px] font-medium text-graphite-700">
            North Quay Utility Renewal — Package NQ-04
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="rounded-[2px] border border-line-300 bg-survey-50 px-2 py-1 text-[11px] text-graphite-700 tabular-nums-mono">
            UTC WINDOW: 2026-12-07T03:30:00Z – 07:30:00Z
          </div>
          <span className="rounded-[2px] border border-survey-blue-700 bg-survey-blue-100 px-2 py-1 text-[11px] font-semibold text-survey-blue-700 tabular-nums-mono">
            {activeRole}
          </span>
          <button
            type="button"
            onClick={() => setDrawerOpen((prev) => !prev)}
            aria-expanded={drawerOpen}
            aria-controls="inspector-drawer"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8 lg:min-w-0"
          >
            {drawerOpen ? 'Hide Inspector' : 'Open Inspector'}
          </button>
        </div>
      </header>

      <div className="flex flex-1 flex-col lg:flex-row min-h-0">
        {/* Slim role-aware navigation rail (68px desktop, compact bar below 1024px) */}
        <nav
          aria-label="Primary"
          className="flex shrink-0 flex-row gap-1 border-b border-line-300 bg-paper-100 p-2 lg:w-[68px] lg:flex-col lg:items-center lg:border-r lg:border-b-0"
        >
          {visibleDestinations.map((dest) => (
            <NavLink
              key={dest.to}
              to={dest.to}
              aria-label={dest.label}
              title={dest.label}
              className={({ isActive }) =>
                [
                  'flex min-h-11 min-w-11 items-center justify-center rounded-[4px] border px-2 text-[11px] font-semibold transition-colors',
                  isActive
                    ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                    : 'border-transparent bg-transparent text-graphite-700 hover:border-line-300 hover:bg-drafting-0',
                ].join(' ')
              }
            >
              <span className="tabular-nums-mono">{dest.shortCode}</span>
            </NavLink>
          ))}
        </nav>

        {/* Full-bleed primary map workspace */}
        <main
          id="main-workspace"
          tabIndex={-1}
          className="relative flex flex-1 flex-col min-w-0 min-h-[360px] bg-survey-50"
        >
          {children}
        </main>

        {/* Right inspector drawer on desktop; bottom sheet below 1024px */}
        {drawerOpen && (
          <aside
            id="inspector-drawer"
            aria-label="Zone and package inspector"
            className="w-full shrink-0 border-t border-line-300 bg-drafting-0 p-4 lg:w-[420px] lg:border-t-0 lg:border-l"
          >
            <div className="flex items-center justify-between border-b border-line-200 pb-3">
              <div>
                <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                  Selected Feature
                </p>
                <h2 className="text-[16px] font-semibold text-graphite-900">
                  NQ-04 / Chainage 0+120–0+185
                </h2>
              </div>
              <span className="rounded-[2px] border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[11px] font-semibold text-survey-blue-700">
                ACTIVE
              </span>
            </div>

            <dl className="mt-4 grid grid-cols-2 gap-3 text-[13px]">
              <div>
                <dt className="text-[12px] font-semibold text-graphite-700">Zone ID</dt>
                <dd className="mt-0.5 text-graphite-900 tabular-nums-mono">ZONE-NQ04-012</dd>
              </div>
              <div>
                <dt className="text-[12px] font-semibold text-graphite-700">Spatial Ref</dt>
                <dd className="mt-0.5 text-graphite-900 tabular-nums-mono">EPSG:4326</dd>
              </div>
              <div className="col-span-2">
                <dt className="text-[12px] font-semibold text-graphite-700">
                  Foundation Readiness
                </dt>
                <dd className="mt-1 rounded-[4px] border border-line-200 bg-survey-50 p-3 text-[13px] text-graphite-700">
                  Phase 1 / Week 1 / Day 1 shell ready. Leaflet map and Geoman polygon
                  persistence connect in Day 7.
                </dd>
              </div>
            </dl>
          </aside>
        )}
      </div>
    </div>
  )
}
