const test = require('node:test')
const assert = require('node:assert/strict')
const { androidOrigin, pilotSettings } = require('./android-config.cjs')

const input = {
  FIELD_API_URL: 'https://api.staging.infrapulse.dev/api/v1',
  INTEGRITY_PROJECT_NUMBER: '123456789012',
  FIELD_VERSION_CODE: '5',
  FIELD_PROJECT_ID: '00000000-0000-4000-8000-000000000001',
}

test('uses a separate HTTPS origin below the API domain', () => {
  assert.equal(androidOrigin().hostname, 'field.api.infrapulse.invalid')
  assert.equal(pilotSettings(input).hostname, 'field.api.staging.infrapulse.dev')
})

test('rejects insecure, numeric, local and placeholder API addresses', () => {
  for (const FIELD_API_URL of [undefined, 'https://api.staging.yourdomain.tld/api/v1', 'https://api.infrapulse.invalid/api/v1', 'http://api.domain.dev/api/v1',
    'https://localhost/api/v1', 'https://127.0.0.1/api/v1', 'https://api.example.com/api/v1',
    'https://api.domain.dev/', 'https://api.domain.dev/api/v1?key=x', 'https://[::1]/api/v1']) {
    assert.throws(() => pilotSettings({ ...input, FIELD_API_URL }))
  }
})

test('requires explicit project scope, numeric Cloud number, valid version and pin format', () => {
  for (const bad of [{ FIELD_PROJECT_ID: '' }, { FIELD_PROJECT_ID: 'all' }, { INTEGRITY_PROJECT_NUMBER: 'demo' },
    { INTEGRITY_PROJECT_NUMBER: '0' }, { FIELD_VERSION_CODE: '2100000001' }, { FIELD_VERSION_CODE: '-1' },
    { FIELD_CERT_SHA256: 'AA:BB' }]) {
    assert.throws(() => pilotSettings({ ...input, ...bad }))
  }
})

test('enables observation for one project and converts the Play fingerprint to base64url', () => {
  const { policy } = pilotSettings({ ...input, FIELD_CERT_SHA256: Array(32).fill('FF').join(':') })
  assert.deepEqual(policy.projects, [input.FIELD_PROJECT_ID])
  assert.equal(policy.attestation, 'OBSERVE')
  assert.equal(policy.geofence, 'OBSERVE')
  assert.equal(policy.google, true)
  assert.equal(policy.android_required, false)
  assert.deepEqual(policy.certificates, ['_'.repeat(42) + '8'])
})
