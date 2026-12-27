import { spawnSync } from 'node:child_process'
import { readFileSync, statSync } from 'node:fs'
import config from './android-config.cjs'

function run(command, args, cwd) {
  const result = spawnSync(command, args, { cwd, stdio: 'inherit', windowsHide: true })
  if (result.status !== 0) throw new Error('Build failed. Do not sign an earlier bundle.')
}

try {
  const { endpoint, hostname, policy, version, number } = config.pilotSettings(process.env)
  const args = process.argv.slice(2)
  if (args.length && (args.length !== 1 || args[0] !== '--check')) {
    throw new Error('Use npm run android:pilot or add -- --check for configuration only.')
  }
  console.log('Add this exact origin to the API CORS_ORIGINS list (keep the existing web origin):')
  console.log('https://' + hostname)
  console.log('Backend FIELD_CAPTURE for this project only:')
  console.log(JSON.stringify(policy))
  if (args.length === 0) {
    run(process.execPath, [process.env.npm_execpath, 'run', 'android:sync'], '.')
    const assets = 'android/app/src/main/assets/'
    const cap = JSON.parse(readFileSync(assets + 'capacitor.config.json', 'utf8'))
    const index = readFileSync(assets + 'public/index.html', 'utf8')
    if (cap.appId !== policy.package || cap.server?.hostname !== hostname || cap.server?.url ||
        cap.server?.androidScheme !== 'https' || cap.server?.cleartext !== false ||
        !index.includes("connect-src 'self' " + endpoint.origin + '"')) {
      throw new Error('Android origin, CSP or package differs from the pilot settings.')
    }
    const tasks = [':app:testDebugUnitTest', ':app:lintVitalRelease', ':app:bundleRelease', '--max-workers', '2',
      '-PINTEGRITY_PROJECT_NUMBER=' + number, '-PFIELD_VERSION_CODE=' + version]
    if (process.platform === 'win32') run('cmd.exe', ['/d', '/c', 'gradlew.bat', ...tasks], 'android')
    else run('./gradlew', tasks, 'android')
    const bundle = 'android/app/build/outputs/bundle/release/app-release.aab'
    if (!statSync(bundle).size) throw new Error('Missing Android App Bundle.')
    console.log('Unsigned bundle ready for upload-key signing: ' + bundle)
  }
} catch (err) {
  console.error(err.message)
  process.exitCode = 1
}
