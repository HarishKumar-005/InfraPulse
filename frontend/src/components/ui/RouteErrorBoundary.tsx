import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button } from './Primitives'

interface RouteErrorBoundaryProps {
  children: ReactNode
  resetKey?: string
}

interface RouteErrorBoundaryState {
  hasError: boolean
  error: Error | null
}

function isDynamicImportError(error: Error | null): boolean {
  if (!error) return false
  const msg = error.message.toLowerCase()
  return (
    msg.includes('failed to fetch dynamically imported module') ||
    msg.includes('importing a module script failed') ||
    msg.includes('loading chunk') ||
    msg.includes('loading css chunk')
  )
}

export class RouteErrorBoundary extends Component<
  RouteErrorBoundaryProps,
  RouteErrorBoundaryState
> {
  state: RouteErrorBoundaryState = { hasError: false, error: null }

  static getDerivedStateFromError(error: Error): RouteErrorBoundaryState {
    return { hasError: true, error }
  }

  componentDidUpdate(prevProps: RouteErrorBoundaryProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, error: null })
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('RouteErrorBoundary caught error:', error, info)
  }

  render() {
    if (!this.state.hasError) {
      return this.props.children
    }

    const isChunkError = isDynamicImportError(this.state.error)

    return (
      <section aria-labelledby="route-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {isChunkError ? 'Updated Workspace Available' : 'Unexpected View Error'}
          </p>
          <h1 id="route-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {isChunkError
              ? 'This page could not load its latest module'
              : 'Unable to display this workspace view'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-800">
            {isChunkError
              ? 'The application was recently restarted or updated and a cached file could not be read. Reload the page to fetch the latest version.'
              : this.state.error?.message || 'An unexpected error prevented this view from rendering.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2.5">
            <Button
              type="button"
              variant="primary"
              className="min-h-11"
              onClick={() => window.location.reload()}
            >
              Reload page
            </Button>
            <Link
              to="/"
              onClick={() => this.setState({ hasError: false, error: null })}
              className="ui-button ui-button--secondary min-h-11"
            >
              Return to My Workspace
            </Link>
          </div>
        </Alert>
      </section>
    )
  }
}
