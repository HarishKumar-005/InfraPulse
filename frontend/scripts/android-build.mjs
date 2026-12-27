import { build } from 'vite'
import { readFile, writeFile } from 'node:fs/promises'

import config from './android-config.cjs'

const { endpoint } = config.androidOrigin(process.env.FIELD_API_URL)
if (endpoint.hostname.endsWith('.invalid')) console.warn('Offline shell build. Configure FIELD_API_URL for sign-in.')
await build({
  mode: 'android',
  envDir: false,
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(endpoint.href) },
  build: { outDir: 'dist-android' },
})
const policy = [
  "default-src 'self'", "script-src 'self'", "object-src 'none'", "frame-src 'none'",
  "base-uri 'none'", "form-action 'none'", "worker-src 'none'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com", "img-src 'self' data: blob: https:",
  "media-src 'self' blob:", "connect-src 'self' " + endpoint.origin,
].join('; ')
const index = 'dist-android/index.html'
await writeFile(index, (await readFile(index, 'utf8')).replace('<head>',
  '<head><meta http-equiv="Content-Security-Policy" content="' + policy + '">'))
