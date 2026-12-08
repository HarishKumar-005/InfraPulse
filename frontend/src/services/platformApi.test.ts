import { afterEach, describe, expect, it, vi } from 'vitest'
import { configureApiAuth } from './apiClient'
import { invitationsApi, platformApi } from './platformApi'

describe('platformApi & invitationsApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(() => null, () => {})
  })

  it('calls platform admin project, admin roster, and system audit endpoints', async () => {
    configureApiAuth(() => 'plat-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    )

    await platformApi.listProjects({ status: 'ACTIVE', search: 'Corridor' })
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/platform-admin\/projects\?status=ACTIVE&search=Corridor$/,
    )

    await platformApi.createProject({
      name: 'New Corridor',
      initial_admin_email: 'lead@example.com',
      send_invitation: true,
    })
    expect(String(fetchMock.mock.calls[1][0])).toMatch(/\/platform-admin\/projects$/)
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')

    await platformApi.grantPlatformAdmin({ user_id: 'user-2' })
    expect(String(fetchMock.mock.calls[2][0])).toMatch(/\/platform-admin\/platform-admins$/)
    expect(fetchMock.mock.calls[2][1]?.method).toBe('POST')

    await platformApi.revokePlatformAdmin('user-2')
    expect(String(fetchMock.mock.calls[3][0])).toMatch(/\/platform-admin\/platform-admins\/user-2$/)
    expect(fetchMock.mock.calls[3][1]?.method).toBe('DELETE')

    await platformApi.listAuditEvents({ scope: 'PLATFORM_ONLY' })
    expect(String(fetchMock.mock.calls[4][0])).toMatch(
      /\/platform-admin\/audit-events\?scope=PLATFORM_ONLY$/,
    )
  })

  it('submits invitation tokens strictly in POST JSON bodies and never query parameters', async () => {
    configureApiAuth(() => 'existing-user-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(JSON.stringify({ valid: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    )

    await invitationsApi.preview('secret-token-value-123456')
    const [previewUrl, previewOpts] = fetchMock.mock.calls[0]
    expect(String(previewUrl)).toMatch(/\/invitations\/preview$/)
    expect(String(previewUrl)).not.toContain('secret-token-value-123456')
    expect(previewOpts?.method).toBe('POST')
    expect(previewOpts?.body).toBe(JSON.stringify({ token: 'secret-token-value-123456' }))
    expect(new Headers(previewOpts?.headers).get('Authorization')).toBeNull()

    await invitationsApi.registerAndAccept({
      token: 'secret-token-value-123456',
      display_name: 'Onboarded PA',
      password: 'StrongPassword!1234',
    })
    const [regUrl, regOpts] = fetchMock.mock.calls[1]
    expect(String(regUrl)).toMatch(/\/invitations\/register-and-accept$/)
    expect(regOpts?.method).toBe('POST')
    expect(new Headers(regOpts?.headers).get('Authorization')).toBeNull()

    await invitationsApi.accept('secret-token-value-123456')
    const [acceptUrl, acceptOpts] = fetchMock.mock.calls[2]
    expect(String(acceptUrl)).toMatch(/\/invitations\/accept$/)
    expect(acceptOpts?.method).toBe('POST')
    expect(new Headers(acceptOpts?.headers).get('Authorization')).toBe('Bearer existing-user-jwt')
  })
})
