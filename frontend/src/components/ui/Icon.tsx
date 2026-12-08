const paths = {
  map: 'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2V5zm6-2v16m6-14v16',
  projects: 'M3 7h7l2 2h9v11H3V7zm0 0V4h7l2 3',
  profile: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM4 21v-2a8 8 0 0 1 16 0v2',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  layers: 'M12 3 2 8l10 5 10-5-10-5zm-10 10 10 5 10-5M2 18l10 5 10-5',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
} as const

export function Icon({ name }: { name: keyof typeof paths }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>
}

export function Brand() {
  return <span className="brand"><span className="brand-mark" aria-hidden="true"><Icon name="layers" /></span><span>InfraPulse<span className="brand-caption">INFRASTRUCTURE OPERATIONS</span></span></span>
}
