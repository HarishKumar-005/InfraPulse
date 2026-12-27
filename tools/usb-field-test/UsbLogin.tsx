// Included only in the isolated USB debug build.
import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { Button, Input } from '../../components/ui/Primitives'

const setup = import.meta.env.VITE_API_BASE_URL + '/usb-setup'

function placeZone(): Promise<{lat: number, lon: number}> {
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve({
        lat: Math.round(coords.latitude * 1000) / 1000,
        lon: Math.round(coords.longitude * 1000) / 1000,
      }),
      () => reject(new Error('Allow precise location and turn on Location, then retry outdoors.')),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 40000 },
    )
  })
}

export function LoginPage() {
  const { login, isAuthenticated } = useAuth()
  const [role, setRole] = useState('engineer')
  const [pass, setPass] = useState('')
  const [ready, setReady] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('Connecting to the test computer…')
  async function check() {
    try {
      const response = await fetch(setup, { cache: 'no-store', signal: AbortSignal.timeout(9000) })
      if (!response.ok) throw new Error()
      setReady((await response.json()).ready)
      setMessage('')
    } catch {
      setMessage('Connect the USB data cable, approve debugging on this computer and retry.')
    }
  }
  useEffect(() => { void check() }, [])
  if (isAuthenticated) return <Navigate to="/" replace />
  async function submit() {
    if (busy || ready === null) return
    setBusy(true)
    try {
      if (!ready) {
        setMessage('Locating the temporary test zone…')
        const point = await placeZone()
        setMessage('Creating your test assignments…')
        const response = await fetch(setup, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...point, passphrase: pass }),
          signal: AbortSignal.timeout(30000),
        })
        if (!response.ok && response.status !== 409) throw new Error('Could not create the test zone. Check USB and retry.')
        setReady(true)
      }
      setMessage('Signing in…')
      await login({email: role + '@usb.example.com', password: pass})
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Check USB and your temporary passphrase.')
    } finally { setBusy(false) }
  }
  return <main style={{minHeight:'100dvh',background:'#f1f5f8',padding:'28px 22px 48px',color:'#172f3d'}}>
    <div style={{maxWidth:440,margin:'0 auto'}}>
      <p className="text-xs font-bold tracking-widest">INFRAPULSE · USB TEST</p>
      <h1 className="my-4 text-3xl font-bold">{ready ? 'Open a test workspace' : 'Test field capture'}</h1>
      <p className="mb-5 text-sm">Keep USB connected. Photos and location go to this computer for this temporary session. Use test scenes only. Play verification is off.</p>
      {ready === false && <p className="mb-4 text-sm">Use location once to place a temporary zone near you. Choose a new throwaway passphrase for both test roles. Do not reuse a real password.</p>}
      {ready === null ? <Button onClick={() => void check()}>Retry connection</Button> :
        <form className="space-y-4" onSubmit={e => {e.preventDefault(); void submit()}}>
          {ready && <label className="block text-sm font-semibold">Test role
            <select className="mt-2 block w-full rounded border bg-white p-3" value={role} onChange={e=>setRole(e.target.value)}>
              <option value="engineer">Field Engineer</option><option value="inspector">Quality Inspector</option>
            </select>
          </label>}
          <label className="block text-sm font-semibold">Temporary passphrase · 10 to 64 characters
            <Input className="mt-2 w-full" type="password" autoComplete="off" minLength={10} maxLength={64} required value={pass} onChange={e=>setPass(e.target.value)} />
          </label>
          <Button className="w-full" type="submit" disabled={busy || pass.length < 10}>{ready ? 'Sign in' : 'Place test zone and start'}</Button>
        </form>}
      <p role="status" className="mt-4 text-sm font-semibold">{message}</p>
    </div>
  </main>
}
