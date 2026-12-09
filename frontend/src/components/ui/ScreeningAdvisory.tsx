import { Icon } from './Icon'

/** Screening is deferred in the current product; never imply a successful run. */
export function ScreeningAdvisory() {
  return (
    <aside className="ai-advisory" aria-label="AI screening availability">
      <h3 className="flex items-center gap-2">
        <Icon name="activity" size={14} />
        <span>AI ADVISORY — NON-BINDING</span>
      </h3>
      <p>
        <strong>Screening unavailable.</strong> Automated pothole screening is not available in
        this version. No AI result has been produced here.
      </p>
      <p>
        Review the original evidence. Only a Quality Inspector can record acceptance or require
        rework.
      </p>
    </aside>
  )
}
