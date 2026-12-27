import type { CapacitorConfig } from '@capacitor/cli'

import { androidOrigin } from './scripts/android-config.cjs'

const { hostname } = androidOrigin(process.env.FIELD_API_URL)
const config: CapacitorConfig = {
  appId: 'com.infrapulse.field',
  appName: 'InfraPulse',
  webDir: 'dist-android',
  loggingBehavior: 'none',
  server: { androidScheme: 'https', hostname, cleartext: false },
  android: { allowMixedContent: false, webContentsDebuggingEnabled: false },
}

export default config
