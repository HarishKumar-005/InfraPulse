const { isIP } = require('node:net')

// The local Capacitor document and API must share a site. The API rejects cross-site refresh.
function androidOrigin(value) {
  let endpoint
  try { endpoint = new URL(value || 'https://api.infrapulse.invalid/api/v1') }
  catch { throw new Error('Invalid FIELD_API_URL') }
  const host = endpoint.hostname
  if (endpoint.protocol !== 'https:' || endpoint.username || endpoint.password ||
      endpoint.search || endpoint.hash || endpoint.pathname !== '/api/v1' ||
      isIP(host) || !host.includes('.') || host.endsWith('.localhost') ||
      host.length > 247 || host.split('.').some(part => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(part))) {
    throw new Error('Use an HTTPS API domain with path /api/v1 and no credentials, query or fragment.')
  }
  return { endpoint, hostname: 'field.' + host }
}

function pilotSettings(env) {
  const { endpoint, hostname } = androidOrigin(env.FIELD_API_URL)
  if (/[.](example|invalid|test|tld|local)$|(^|[.])example[.](org|com|net)$/.test(endpoint.hostname))
    throw new Error('Set FIELD_API_URL to the deployed HTTPS API.')
  if (!/^[1-9][0-9]{0,15}$/.test(env.INTEGRITY_PROJECT_NUMBER || ''))
    throw new Error('Supply the numeric INTEGRITY_PROJECT_NUMBER.')
  const version = env.FIELD_VERSION_CODE || ''
  if (!/^[1-9][0-9]{0,9}$/.test(version) || Number(version) > 2100000000)
    throw new Error('Supply an unused FIELD_VERSION_CODE between 1 and 2100000000.')
  const project = env.FIELD_PROJECT_ID || ''
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(project) || /^0{8}-0{4}-0{4}-0{4}-0{12}$/.test(project))
    throw new Error('Supply FIELD_PROJECT_ID as the canonical InfraPulse project UUID.')
  const policy = { enabled: true, projects: [project], version: 'pilot-' + version,
    package: 'com.infrapulse.field', google: true, attestation: 'OBSERVE', geofence: 'OBSERVE', android_required: false }
  if (env.FIELD_CERT_SHA256) {
    const fingerprint = env.FIELD_CERT_SHA256.trim()
    if (!/^(?:[0-9a-f]{64}|(?:[0-9a-f]{2}:){31}[0-9a-f]{2})$/i.test(fingerprint))
      throw new Error('Supply the SHA-256 fingerprint from the Play app signing certificate.')
    policy.certificates = [Buffer.from(fingerprint.replaceAll(':', ''), 'hex').toString('base64url')]
  }
  return { endpoint, hostname, policy, version, number: env.INTEGRITY_PROJECT_NUMBER }
}

module.exports = { androidOrigin, pilotSettings }
