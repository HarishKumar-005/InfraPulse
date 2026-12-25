export function AcceptanceMeter({ percent, total }: { percent: number; total: number }) {
  return (
    <div role="progressbar" aria-label="Project work acceptance progress"
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}
      aria-valuetext={total === 0 ? 'No active work packages' : undefined}
      className="mt-2 h-2 w-full overflow-hidden rounded-full bg-paper-100">
      <div className="h-full bg-survey-blue-700" style={{ width: percent + '%' }} />
    </div>
  )
}
