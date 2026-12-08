import { NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { Brand, Icon } from '../ui/Icon'
import { Button } from '../ui/Primitives'

const BASE_NAV_DESTINATIONS = [
  { to: '/', label: 'Work-Zone Map', icon: 'map' as const },
  { to: '/projects', label: 'Projects', icon: 'projects' as const },
  { to: '/profile', label: 'Operator Profile', icon: 'profile' as const },
]

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const navDestinations = user?.is_platform_admin
    ? [
        ...BASE_NAV_DESTINATIONS,
        { to: '/platform-admin', label: 'Platform Admin', icon: 'shield' as const },
      ]
    : BASE_NAV_DESTINATIONS
  const workspace =
    pathname === '/'
      ? 'Geospatial workspace'
      : pathname.startsWith('/platform-admin')
        ? 'Platform administration'
        : pathname === '/profile'
          ? 'Account settings'
          : 'Project workspace'
  return (
    <div className="app-shell">
      <a href="#main-workspace" className="skip-link">Skip to map workspace</a>
      <aside className="app-navigation">
        <NavLink to="/" aria-label="InfraPulse home" className="brand-link"><Brand /></NavLink>
        <p className="nav-overline">WORKSPACE</p>
        <nav aria-label="Primary" className="primary-nav">
          {navDestinations.map((dest) => (
            <NavLink key={dest.to} to={dest.to} end={dest.to === '/'} aria-label={dest.label}
              className={({ isActive }) => `nav-destination ${isActive ? 'is-active' : ''}`}>
              <Icon name={dest.icon} /><span>{dest.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="nav-footer"><span className="nav-overline">FROM PLAN TO PROOF</span><p>Coordinate work.<br />Keep decisions accountable.</p><span className="nav-timezone">Chennai · IST</span></div>
      </aside>
      <div className="app-content">
        <header className="app-header">
          <div className="header-context"><span className="context-marker" aria-hidden="true" /><span>{workspace}</span></div>
          <div className="header-actions"><span className="timezone-label">Asia/Kolkata · IST</span>
            {user && <><NavLink to="/profile" className="operator-link"><span className="operator-avatar" aria-hidden="true">{user.display_name.slice(0, 1).toUpperCase()}</span><span>{user.display_name}</span></NavLink>
              <Button onClick={() => void logout('Signed out of InfraPulse.')} className="button-quiet">Sign out</Button></>}
          </div>
        </header>
        <main id="main-workspace" tabIndex={-1} className="app-workspace">{children}</main>
      </div>
    </div>
  )
}
