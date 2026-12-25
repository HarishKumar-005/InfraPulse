import { useEffect, useId, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button, Select } from '../../components/ui/Primitives'
import { workPackageApi } from '../../services/workPackageApi'
import type { EvidenceSubmissionCycleRead } from '../../types/workPackage'
import { formatAppDateTime } from './statusHelpers'

function PreviousPhoto({ projectId, evidenceId, label }: {
  projectId: string
  evidenceId: string
  label: string
}) {
  const image = useRef<HTMLImageElement>(null)
  const query = useQuery({
    queryKey: ['evidence-content-blob', projectId, evidenceId],
    queryFn: () => workPackageApi.downloadEvidenceContent(projectId, evidenceId),
    gcTime: 0,
    retry: false,
  })
  useEffect(() => {
    if (!query.data || !image.current || query.isError) return
    const url = URL.createObjectURL(query.data)
    image.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [query.data, query.isError])
  if (query.isPending) return <p role="status">Loading previous original…</p>
  if (query.isError) return <div role="alert">Previous original unavailable.
    <Button variant="secondary" onClick={() => void query.refetch()}>Retry previous photo</Button>
  </div>
  return <img ref={image} alt={label} className="photo-canvas h-64 w-full rounded-control object-contain" />
}

export function CycleComparison({ previous, projectId, current, currentUrl, currentLabel }: {
  previous: EvidenceSubmissionCycleRead
  projectId: string
  current: EvidenceSubmissionCycleRead
  currentUrl: string
  currentLabel: string
}) {
  const [open, setOpen] = useState(false)
  const [chosen, setChosen] = useState('')
  const [view, setView] = useState<'previous' | 'current'>('previous')
  const id = useId()
  const photo = previous.evidence_items.find(item => item.id === chosen)
  const reason = previous.human_decision
  return (
    <section className="my-3 rounded-record border border-line-300 bg-drafting-0 p-3">
      <Button variant="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Close comparison' : 'Compare with previous cycle'}
      </Button>
      {open && <div className="mt-3 space-y-3">
        <p className="font-medium">Previous submission #{previous.submission_number} · {formatAppDateTime(previous.submitted_at)}</p>
        {reason && <p className="border-l-4 border-fault-rust-700 pl-3">
          {[...(reason.rework_reasons ?? []), reason.comments].filter(Boolean).join(' · ')}
        </p>}
        <label htmlFor={id} className="block font-semibold">Choose a previous photograph</label>
        <Select id={id} value={chosen} onChange={event => { setChosen(event.target.value); setView('previous') }}>
          <option value="">Select a photograph to compare</option>
          {previous.evidence_items.map((item,i) => <option key={item.id} value={item.id}>
            {i + 1} · {item.requirement_label} · {item.original_filename}
          </option>)}
        </Select>
        {photo && <>
          <div className="flex gap-2 md:hidden">
            <Button variant="secondary" aria-pressed={view === 'previous'} onClick={() => setView('previous')}>Previous</Button>
            <Button variant="secondary" aria-pressed={view === 'current'} onClick={() => setView('current')}>Current</Button>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <figure className={view === 'previous' ? '' : 'hidden md:block'}>
              <figcaption>Previous · #{previous.submission_number} · {photo.requirement_label}</figcaption>
              <PreviousPhoto key={photo.id} projectId={projectId} evidenceId={photo.id} label={'Previous · ' + photo.requirement_label} />
            </figure>
            <figure className={view === 'current' ? '' : 'hidden md:block'}>
              <figcaption>Current · #{current.submission_number} · {currentLabel}</figcaption>
              <img src={currentUrl} alt={'Current · ' + currentLabel} className="photo-canvas h-64 w-full rounded-control object-contain" />
            </figure>
          </div>
          <p className="text-sm">Read-only comparison. Findings and decisions below apply to the current submission only.</p>
        </>}
      </div>}
    </section>
  )
}
