import { useState } from 'react'
import { useOptionalDraftNavigationGuard } from '../../features/coordination/draftNavigationGuardCore'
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
  const [menuOpen, setMenuOpen] = useState(false)
  const guard = useOptionalDraftNavigationGuard()
  const [, scope, projectId, section] = pathname.split('/')
  const projectPage = scope === 'projects' && Boolean(projectId)
  const leave = (action: () => void) => {
    if (document.querySelector('[data-boundary-dirty="true"]') &&
        !window.confirm('Discard unsaved boundary changes and leave this project?')) return
    if (guard) guard.confirmNavigation(action)
    else action()
  }

  const accessibleProjectsQuery = useQuery({
    queryKey: ['projects', 'my-workspace'],
    queryFn: () => projectApi.listAll(),
    enabled: Boolean(user?.is_platform_admin || projectPage),
    staleTime: 60_000,
  })

  const projects = accessibleProjectsQuery.data?.items ?? []
  const current = projectPage ? projects.find(p => p.id === projectId) : undefined
  function switchProject(id: string) {
    const next = projects.find(p => p.id === id)
    if (!next || id === projectId) return
    const target = section === 'work-packages' ? 'coordination' : section
    const sameRole = next.my_role_code === current?.my_role_code
    const permitted = sameRole && (['contractors','activities','checklists','work-zones','spatial-analysis','coordination'].includes(target)
      || (target === 'members' && next.my_role_code === 'PROJECT_ADMINISTRATOR')
      || target === 'audit')
    leave(() => navigate('/projects/' + id + (permitted ? '/' + target : '')))
  }

  const hasProjectMemberships =
    accessibleProjectsQuery.isSuccess && accessibleProjectsQuery.data.items.length > 0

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
        <button type="button" className="mobile-menu" aria-expanded={menuOpen}
          aria-controls="primary-destinations" onClick={() => setMenuOpen(!menuOpen)}>
          {menuOpen ? 'Close menu' : 'Menu'}
        </button>
        <nav id="primary-destinations" aria-label="Primary" className="primary-nav" data-open={menuOpen}>
          {navDestinations.map((dest) => (
            <NavLink
              key={dest.to}
              onClick={() => setMenuOpen(false)}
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
      </aside>

      <div className="app-content">
        <header className="app-header">
          {current && section !== 'spatial-analysis' ? (
            <div className="project-context">
              <select className="ui-field ui-select" value={projectId} aria-label="Switch project"
                onChange={e => switchProject(e.target.value)}>
                {projects.map(p => <option key={p.id} value={p.id}>
                  {p.name}{p.status === 'ARCHIVED' ? ' (Archived)' : ''}
                </option>)}
              </select>
            </div>
          ) : <div className="header-context">
            <span className="context-marker" aria-hidden="true" />
            <span>{workspace}</span>
          </div>}
          <div className="header-actions">
            <span className="timezone-label">{APP_TIMEZONE_LABEL}</span>
            {user && (
              <>
                <NavLink to="/profile" className="operator-link">
                  <span className="operator-avatar" aria-hidden="true">
                    {user.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span>{user.display_name}</span>
                </NavLink>
                <Button
                  onClick={() => leave(() => {
                    navigate('/login', { replace: true, state: null })
                    void logout('Signed out of InfraPulse.')
                  })}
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
