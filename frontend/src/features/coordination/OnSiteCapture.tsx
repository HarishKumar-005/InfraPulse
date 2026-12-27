import { useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '../../components/ui/Primitives'
import { ApiError } from '../../services/apiClient'
import { selectProvider } from '../../services/androidCapture'
import { captureApi, nativeOnly, type Assessment, type Draft, type FieldCaptureProvider, type Policy, type Scope } from '../../services/fieldCapture'
import { classifyCaptureError } from './captureErrorClassification'
import { CaptureSummary } from './CaptureSummary'

type Props = Scope & { policy: Policy; saved: () => void; disabled: boolean }

export function OnSiteCapture({ policy, saved, disabled, project_id, work_package_id, requirement_id, user_id }: Props) {
  const scope = useMemo(() => ({ project_id, work_package_id, requirement_id, user_id }),
    [project_id, work_package_id, requirement_id, user_id])
  const api = useMemo(() => captureApi(scope), [scope])
  const [provider] = useState<FieldCaptureProvider | null>(() => {
    try { return selectProvider() } catch { return null }
  })
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [expired, setExpired] = useState(false)
  const [needsReceiptCheck, setNeedsReceiptCheck] = useState(false)
  const [assessment, setAssessment] = useState<Assessment | null>(null)
  const session = useRef('')
  const generation = useRef(0)
  const submitting = useRef(false)
  const video = useRef<HTMLVideoElement>(null)
  const [opened, setOpened] = useState(false)
  const [shooting, setShooting] = useState(false)
  const native = provider?.channel === 'NATIVE_ANDROID'

  useEffect(() => {
    let live = true
    provider?.restore?.(scope).then(recovered => {
      if (!live || !recovered || session.current) return
      session.current = recovered.envelope.session_id
      setUrl(URL.createObjectURL(recovered.file))
      setDraft(recovered)
      setOpened(true)
      setExpired(false)
      setNeedsReceiptCheck(false)
      setStatus('Recovered unverified draft. Check the receipt or retry.')
    }).catch(() => { if (live) setError('Could not recover the pending photo. Please recapture.') })
    return () => {
      live = false
      generation.current = -1
      provider?.cancel()
    }
  }, [provider, scope])

  useEffect(() => {
    if (!draft) return
    const preview = url
    const remaining = Date.parse(draft.expires_at) - Date.now()
    const timer = window.setTimeout(() => {
      setExpired(true)
      setError('Session expired. Check the receipt or discard and recapture.')
      void provider?.discard?.(draft.envelope.capture_id).catch(() => undefined)
      URL.revokeObjectURL(preview)
    }, Math.max(0, remaining))
    return () => { clearTimeout(timer); URL.revokeObjectURL(preview) }
  }, [draft, provider, url])

  if (!provider || (nativeOnly(policy) && !native)) {
    return <p role="status" className="my-3 text-sm">Use the InfraPulse Android app for this requirement.</p>
  }

  async function start() {
    if (!provider || busy || !video.current) return
    const run = ++generation.current
    const active = () => generation.current === run
    setError('')
    setAssessment(null)
    setBusy(true)
    setShooting(true)
    setStatus('Starting session')
    try {
      const ticket = await api.start(provider.channel)
      if (!active()) { await api.receipt(ticket.session_id, true); return }
      session.current = ticket.session_id
      setStatus('Opening camera')
      const photo = await provider.capture(scope, ticket, video.current, label => {
        if (active()) setStatus(label)
      })
      if (!active()) { await provider.discard?.(photo.envelope.capture_id); return }
      setUrl(URL.createObjectURL(photo.file))
      setDraft(photo)
      setExpired(false)
      setNeedsReceiptCheck(false)
      setStatus('Local draft · Pending verification')
    } catch (err) {
      if (!active()) return
      if (session.current) void api.receipt(session.current, true).catch(() => undefined)
      session.current = ''
      setStatus('')
      if (err instanceof ApiError) {
        setError(classifyCaptureError(err).message)
      } else if (err && typeof err === 'object' && 'message' in err && typeof err.message === 'string') {
        setError(err.message)
      } else {
        setError('Allow camera and location access, then retry.')
      }
    } finally {
      if (active()) { setBusy(false); setShooting(false) }
    }
  }

  function clear() {
    if (draft) void provider?.discard?.(draft.envelope.capture_id).catch(() => undefined)
    session.current = ''
    setDraft(null)
    setExpired(false)
    setNeedsReceiptCheck(false)
    setUrl('')
    setOpened(false)
  }
  function cancel() {
    generation.current++
    provider?.cancel()
    if (session.current) void api.receipt(session.current, true).catch(() => undefined)
    clear()
    setError('')
    setBusy(false)
    setShooting(false)
    setStatus('')
  }

  async function submit(checkOnly = false) {
    if (busy || submitting.current || !draft || !provider) return
    submitting.current = true
    setBusy(true)
    setError('')
    setStatus('Checking receipt')
    try {
      const receipt = await api.receipt(draft.envelope.session_id)
      let result = receipt.assessment
      if (!receipt.evidence_id) {
        if (['EXPIRED', 'CANCELLED', 'REJECTED'].includes(receipt.status)) {
          setExpired(true)
          setStatus('Rejected')
          setError('Session ' + receipt.status.toLowerCase() + '. Discard this draft and recapture.')
          return
        }
        const deadlineMs = Date.parse(draft.expires_at)
        if (Number.isFinite(deadlineMs) && Date.now() >= deadlineMs) {
          setExpired(true)
          setStatus('Session expired')
          setError('Session expired. Discard this draft and recapture.')
          return
        }
        // Server confirmed the session is still open; restore retry eligibility after transient/unknown failures.
        setExpired(false)
        setNeedsReceiptCheck(false)
        if (checkOnly) {
          setStatus('Storage not confirmed. Retry with this draft.')
          return
        }
        setStatus('Preparing device verification')
        const token = draft.google ? await provider.token?.(draft.envelope.capture_id) : null
        if (nativeOnly(policy) && !token) {
          setError('Device integrity unavailable. Check Play services and reconnect before retrying.')
          setStatus('Pending verification')
          return
        }
        setStatus('Uploading')
        const response = await api.submit(draft, token ?? null, value => setStatus(
          value === 1 ? 'Verifying' : value == null ? 'Uploading' : 'Uploading · ' + Math.floor(value * 100) + '%',
        ))
        result = response.evidence.capture ?? null
      }
      clear()
      setAssessment(result)
      setStatus(result?.review_required ? 'Stored · Review required' : result ? 'Stored · Verified' : 'Stored · Not evaluated')
      saved()
    } catch (err) {
      const classified = classifyCaptureError(err)
      setStatus(classified.statusLabel)
      setError(classified.message)
      if (classified.terminal) setExpired(true)
      else if (classified.requiresReceiptCheck) setNeedsReceiptCheck(true)
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  const fix = draft?.envelope.fix
  return <div className="my-3 min-w-0 space-y-2 text-sm text-graphite-900">
    {!opened && <Button type="button" variant="primary" disabled={disabled} onClick={() => setOpened(true)}>Capture on site</Button>}
    {opened && <>
      <p>Camera and location are used for this photo only. Project reviewers can see the photo, position and accuracy.</p>
      <p className="text-xs text-graphite-700">{native ? 'Android camera · Pending photos encrypted until expiry.' :
        'Browser PWA · No device attestation. Keep this tab open until saved.'} Aim for ±{policy.preferred_m} m.</p>
      <video ref={video} playsInline muted hidden={!shooting || native} className="max-h-72 w-full bg-graphite-900 object-contain" />
      {url && draft && !expired && <img alt="Review on-site photograph" className="max-h-72 w-full bg-graphite-900 object-contain" src={url} />}
      {fix && <p>Reported accuracy ±{(fix.accuracy_mm / 1000).toFixed(1)} m · {fix.precision.toLowerCase()}</p>}
      {fix && (fix.accuracy_mm > policy.maximum_m * 1000 || fix.precision === 'APPROXIMATE' || fix.mock) &&
        <p role="alert" className="text-fault-rust-700">Location insufficient. Allow precise location, disable mock locations and recapture outdoors.</p>}
      {draft && (policy.attestation === 'WARN' || policy.geofence === 'WARN') &&
        <p>Uncertain readings or missing device verification require inspector review. Recapture for a better reading.</p>}
      <div className="flex flex-wrap gap-2">
        {!draft && !busy && <Button type="button" variant="primary" disabled={disabled} onClick={() => void start()}>Start capture session</Button>}
        {shooting && status === 'Ready to capture' && <Button type="button" variant="primary" onClick={() => provider.shutter?.()}>Take photo</Button>}
        {draft && <>
          <Button type="button" variant="primary" disabled={busy || disabled || expired || needsReceiptCheck} onClick={() => void submit()}>Submit evidence</Button>
          <Button type="button" disabled={busy} variant="secondary" onClick={() => void submit(true)}>Check receipt</Button>
        </>}
        <Button type="button" disabled={busy && !shooting} variant="quiet" onClick={cancel}>{draft ? 'Discard draft' : 'Cancel'}</Button>
      </div>
    </>}
    {status && <p role="status" className="font-semibold text-survey-blue-700">{status}</p>}
    {error && <p role="alert" className="text-hazard-crimson-700">{error}</p>}
    {assessment && <CaptureSummary result={assessment} />}
  </div>
}
