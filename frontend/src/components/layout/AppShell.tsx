import { useQuery } from '@tanstack/react-query'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { APP_TIMEZONE_LABEL } from '../../config/timezoneConfig'
import { useAuth } from '../../hooks/useAuth'
import { projectApi } from '../../services/projectApi'
import { Brand, Icon } from '../ui/Icon'
import { Button } from '../ui/Primitives'

const BASE_NAV_DESTINATIONS = [
  { to: '/', label: 'My Workspace', icon: 'dashboard' as const },
  { to: '/work-zone-map', label: 'Work-Zone Map', icon: 'map' as const },
  { to: '/projects', label: 'Projects', icon: 'projects' as const },
  { to: '/profile', label: 'Operator Profile', icon: 'profile' as const },
]

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()

  const platformAdminProjectsQuery = useQuery({
    queryKey: ['projects', 'my-workspace'],
    queryFn: () => projectApi.listAll(),
    enabled: Boolean(user?.is_platform_admin),
    staleTime: 60_000,
  })

  const hasProjectMemberships =
    platformAdminProjectsQuery.isSuccess && platformAdminProjectsQuery.data.items.length > 0

  const hideProjectNavForPlatformOnlyAdmin =
    Boolean(user?.is_platform_admin) && !hasProjectMemberships

  const baseNavItems = hideProjectNavForPlatformOnlyAdmin
    ? BASE_NAV_DESTINATIONS.filter((item) => item.to === '/profile')
    : BASE_NAV_DESTINATIONS

  const navDestinations = user?.is_platform_admin
    ? hideProjectNavForPlatformOnlyAdmin
      ? [
          { to: '/platform-admin', label: 'Platform Admin', icon: 'shield' as const },
          ...baseNavItems,
        ]
      : [
          ...baseNavItems,
          { to: '/platform-admin', label: 'Platform Admin', icon: 'shield' as const },
        ]
    : baseNavItems

  const workspace =
    pathname === '/'
      ? 'My Workspace'
      : pathname.startsWith('/work-zone-map')
        ? 'Geospatial workspace'
        : pathname.startsWith('/platform-admin')
          ? 'Platform administration'
          : pathname === '/profile'
            ? 'Account settings'
            : pathname.includes('/work-packages/')
              ? 'Work-package workspace'
              : pathname.includes('/coordination')
                ? 'Coordination workspace'
                : pathname.includes('/spatial-analysis')
                  ? 'Spatial analysis workspace'
                  : pathname.includes('/work-zones')
                    ? 'Geospatial work zones'
                    : pathname.includes('/contractors')
                      ? 'Project contractors'
                      : pathname.includes('/members')
                        ? 'Project team members'
                        : pathname.includes('/activities')
                          ? 'Activity compatibility rules'
                          : pathname.includes('/checklists')
                            ? 'Evidence checklists'
                            : pathname.includes('/audit')
                              ? 'Audit history'
                              : pathname.startsWith('/projects/')
                                ? 'Project overview'
                                : pathname === '/projects'
                                  ? 'Projects directory'
                                  : 'Project workspace'

  return (
    <div className="app-shell">
      <a href="#main-workspace" className="skip-link">
        Skip to workspace content
      </a>

      <aside className="app-navigation">
        <NavLink to="/" className="brand-link">
          <Brand />
          <span className="visually-hidden"> home</span>
        </NavLink>
        <p className="nav-overline">WORKSPACE</p>
        <nav aria-label="Primary" className="primary-nav">
          {navDestinations.map((dest) => (
            <NavLink
              key={dest.to}
              to={dest.to}
              end={dest.to === '/'}
              aria-label={dest.label}
              className={({ isActive }) =>
                `nav-destination ${isActive ? 'is-active' : ''}`
              }
            >
              <Icon name={dest.icon} size={18} />
              <span>{dest.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="nav-footer">
          <span className="nav-overline">FROM PLAN TO PROOF</span>
          <p>
            Coordinate work.
            <br />
            Keep decisions accountable.
          </p>
          <span className="nav-timezone">Chennai · {APP_TIMEZONE_LABEL}</span>
        </div>
      </aside>

      <div className="app-content">
        <header className="app-header">
          <div className="header-context">
            <span className="context-marker" aria-hidden="true" />
            <span>{workspace}</span>
          </div>
          <div className="header-actions">
            <span className="timezone-label">Asia/Kolkata · {APP_TIMEZONE_LABEL}</span>
            {user && (
              <>
                <NavLink to="/profile" className="operator-link">
                  <span className="operator-avatar" aria-hidden="true">
                    {user.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span>{user.display_name}</span>
                </NavLink>
                <Button
                  onClick={() => {
                    navigate('/login', { replace: true, state: null })
                    void logout('Signed out of InfraPulse.')
                  }}
                  variant="quiet"
                >
                  <Icon name="logOut" size={14} />
                  <span>Sign out</span>
                </Button>
              </>
            )}
          </div>
        </header>
        <main id="main-workspace" tabIndex={-1} className="app-workspace">
          {children}
        </main>
      </div>
    </div>
  )
}
