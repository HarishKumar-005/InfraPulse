import { Link } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Card } from '../../components/ui/Primitives'

export function NotFoundPage() {
  return (
    <div className="atlas-page">
      <div className="mx-auto max-w-xl py-8">
        <Card className="p-8">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-control border border-line-200 bg-survey-50 text-graphite-700">
              <Icon name="alertTriangle" size={20} />
            </span>
            <div className="min-w-0">
              <p className="text-[12px] font-semibold tracking-wider text-graphite-600">
                Page not found (404)
              </p>
              <h1 className="mt-1 text-[24px] leading-[32px] font-semibold tracking-[-0.02em] text-graphite-900">
                We couldn’t find that InfraPulse page
              </h1>
              <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
                The address you entered doesn’t match an active workspace, project view, or
                administrative screen.
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Link to="/" className="ui-button ui-button--primary">
                  <Icon name="dashboard" size={16} />
                  <span>Go to My Workspace</span>
                </Link>
                <Link to="/projects" className="ui-button ui-button--secondary">
                  <Icon name="projects" size={16} />
                  <span>Browse Projects</span>
                </Link>
              </div>
            </div>
          </div>
        </Card>
      </div>
    </div>
  )
}
