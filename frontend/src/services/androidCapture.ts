import { Capacitor, registerPlugin } from '@capacitor/core'
import { BrowserCapture, sha256, type Draft, type Envelope, type FieldCaptureProvider, type Scope, type Ticket } from './fieldCapture'

interface Pending {
  envelope: Envelope
  expires_at: string
  google: boolean
  handle: string
}
interface FieldPlugin {
  capabilities(): Promise<{ camera: boolean; rotation: boolean; google: boolean }>
  capture(input: { scope: Scope; ticket: Ticket }): Promise<Pending>
  restore(scope: Scope): Promise<Pending | { empty: true }>
  discard(input: { id: string }): Promise<void>
  cancel(): Promise<void>
  attest(input: { id: string }): Promise<{ token?: string; status: string }>
}
const plugin = registerPlugin<FieldPlugin>('FieldCapture')

export function selectProvider(): FieldCaptureProvider {
  if (!Capacitor.isNativePlatform()) return new BrowserCapture()
  if (Capacitor.getPlatform() !== 'android' || !Capacitor.isPluginAvailable('FieldCapture')) {
    throw new Error('Native capture unavailable. Install the supported Android build.')
  }
  return new AndroidCapture()
}

async function readPending(value: Pending): Promise<Draft> {
  if (!/^[a-f0-9-]{36}$/.test(value.handle)) throw new Error('Camera file unavailable. Recapture.')
  const response = await fetch('/_field/' + value.handle, { cache: 'no-store' })
  if (!response.ok) throw new Error('Camera file expired. Recapture.')
  const file = new File([await response.blob()], 'capture.jpg', { type: 'image/jpeg' })
  if (await sha256(file) !== value.envelope.image_sha256) throw new Error('Photo changed. Recapture.')
  return { envelope: value.envelope, file, expires_at: value.expires_at, google: value.google }
}

class AndroidCapture implements FieldCaptureProvider {
  readonly channel = 'NATIVE_ANDROID'
  async capture(scope: Scope, ticket: Ticket, _video: HTMLVideoElement, report: (s: string) => void) {
    const caps = await plugin.capabilities()
    if (!caps.camera) throw new Error('Rear camera unavailable.')
    report('Waiting for Android location and camera')
    return readPending(await plugin.capture({ scope, ticket }))
  }
  async restore(scope: Scope) {
    const result = await plugin.restore(scope)
    return 'empty' in result ? null : readPending(result)
  }
  async token(id: string) {
    const result = await plugin.attest({ id })
    return result.token || null
  }
  async discard(id: string) { await plugin.discard({ id }) }
  cancel() { void plugin.cancel().catch(() => undefined) }
}
