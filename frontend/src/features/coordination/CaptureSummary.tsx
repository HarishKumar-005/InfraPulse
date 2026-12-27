import type { Assessment } from '../../services/fieldCapture'
import type { EvidenceItemRead } from '../../types/workPackage'

function readable(code: string) {
  return code.toLowerCase().replaceAll('_', ' ')
}

export function CaptureSummary({ item, result = item?.capture }: {
  item?: EvidenceItemRead
  result?: Assessment | null
}) {
  if (!result) {
    const method = item?.location?.capture_method
    return <p className="my-2 text-xs text-graphite-700">
      {method === 'EXISTING_PHOTO' ? 'Imported' : method === 'IN_APP_CAMERA' ? 'Browser PWA' : 'Origin unknown'}
      {' · Integrity not evaluated'}
    </p>
  }
  const mock = result.mock == null ? 'unavailable' : result.mock ? 'detected' : 'not reported'
  return <section aria-label="Capture integrity" className="my-3 min-w-0 space-y-1 border-l-2 border-survey-blue-700 bg-survey-50 p-3 text-sm text-graphite-900">
    <strong>{result.channel === 'NATIVE_ANDROID' ? 'Android native' : 'Browser PWA'} · {readable(result.assurance)}</strong>
    <p>{result.location_result === 'WITHIN_ZONE_CONFIDENT' ? 'Location verified against assigned zone' : readable(result.location_result)}
      {result.accuracy_mm != null && ' · ±' + (result.accuracy_mm / 1000).toFixed(1) + ' m'}</p>
    <p>Fix age {result.age_ms == null ? 'unknown' : (result.age_ms / 1000).toFixed(1) + ' s'} · Mock signal {mock}</p>
    <p>Device integrity {readable(result.device)} · Orientation {result.orientation_available ? 'recorded' : 'unavailable'}</p>
    {result.review_required && <p className="font-semibold text-fault-rust-700">Review required · {result.reasons.map(readable).join(', ')}</p>}
    <p className="text-xs text-graphite-700">The inspector decides acceptance or rework.</p>
  </section>
}
