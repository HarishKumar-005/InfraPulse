import { useQuery } from '@tanstack/react-query'
import { Suspense, lazy, useEffect, useId, useRef } from 'react'
import { Link } from 'react-router-dom'
import { Icon, type IconName } from '../../components/ui/Icon'

const LazyWorkZoneMap = lazy(() =>
  import('../../components/maps/WorkZoneMap').then((m) => ({ default: m.WorkZoneMap })),
)
import { Alert, Badge, Button, Dialog, Select } from '../../components/ui/Primitives'
import { workZoneApi } from '../../services/workZoneApi'
import type { WorkPackageStatus } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'
import type { ZoneMode } from '../../types/workZone'
import {
  formatZoneModeLabel,
  workPackageStatusVisual,
} from '../coordination/statusHelpers'
import {
  ALL_SAME_ROLE_VALUE,
  type AttentionOwnershipKind,
  type AttentionOwnershipMeta,
  type ResolvedWorkspaceState,
  formatRefreshedTime,
  roleLabelPlain,
  workspaceDescriptorForRole,
} from './workspaceContext'

export type SemanticTone = 'critical' | 'warning' | 'info' | 'success' | 'neutral'

export interface AttentionSummaryItem {
  id: string
  label: string
  count: number
  tone: SemanticTone
  icon: IconName
  helper?: string
  to?: string
  onClick?: () => void
  active?: boolean
}

const TONE_CLASSES: Record<SemanticTone, string> = {
  critical:
    'border-line-300 border-l-4 border-l-hazard-crimson-700 bg-drafting-0 text-graphite-900',
  warning:
    'border-line-300 border-l-4 border-l-fault-rust-700 bg-drafting-0 text-graphite-900',
  info: 'border-line-300 border-l-4 border-l-survey-blue-700 bg-drafting-0 text-graphite-900',
  success:
    'border-line-300 border-l-4 border-l-survey-blue-700 bg-drafting-0 text-graphite-900',
  neutral: 'border-line-300 bg-drafting-0 text-graphite-800',
}

const TONE_ICON_CLASSES: Record<SemanticTone, string> = {
  critical: 'text-hazard-crimson-700',
  warning: 'text-fault-rust-700',
  info: 'text-survey-blue-700',
  success: 'text-survey-blue-700',
  neutral: 'text-graphite-600',
}

const OWNERSHIP_CLASSES: Record<AttentionOwnershipKind, string> = {
  action: 'border-survey-blue-700/50 bg-survey-blue-100 text-survey-blue-700',
  blocked: 'border-fault-rust-700/60 bg-fault-rust-100 text-fault-rust-700',
  waiting: 'border-line-300 bg-survey-50 text-graphite-700',
  completed: 'border-line-300 bg-paper-100 text-graphite-700',
}

export function AttentionOwnershipBadge({ ownership }: { ownership: AttentionOwnershipMeta }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-badge border px-2 py-0.5 text-xs font-semibold ${OWNERSHIP_CLASSES[ownership.kind]}`}
    >
      <Icon name={ownership.icon} size={12} />
      <span>{ownership.label}</span>
    </span>
  )
}

export function DueIndicatorBadge({
  overdue,
  today,
  overdueLabel = 'Past planned end',
}: {
  overdue: boolean
  today?: boolean
  overdueLabel?: string
}) {
  if (overdue) {
    return (
      <span className="inline-flex items-center gap-1 rounded-badge border border-hazard-crimson-700/60 bg-hazard-crimson-100 px-2 py-0.5 text-xs font-semibold text-hazard-crimson-700">
        <Icon name="clock" size={12} />
        <span>{overdueLabel}</span>
      </span>
    )
  }
  if (today) {
    return (
      <span className="inline-flex items-center gap-1 rounded-badge border border-survey-blue-700/50 bg-survey-blue-100 px-2 py-0.5 text-xs font-semibold text-survey-blue-700">
        <Icon name="clock" size={12} />
        <span>Scheduled today</span>
      </span>
    )
  }
  return null
}

export function DataFreshnessBar({
  lastUpdatedAt,
  onRefresh,
  isRefreshing = false,
  label = 'Refresh dashboard data',
}: {
  lastUpdatedAt?: number
  onRefresh?: () => void
  isRefreshing?: boolean
  label?: string
}) {
  const formatted = lastUpdatedAt ? formatRefreshedTime(lastUpdatedAt) : null
  if (!formatted && !onRefresh) {
    return null
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-[12px] text-graphite-600">
      {formatted && (
        <span className="tabular-nums-mono">Updated {formatted}</span>
      )}
      {onRefresh && (
        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing}
          aria-label={label}
          className="inline-flex min-h-8 items-center gap-1 rounded-control border border-line-200 bg-drafting-0 px-2.5 text-[12px] font-semibold text-graphite-700 transition-colors hover:bg-survey-50 hover:text-graphite-900 disabled:opacity-60"
        >
          <Icon name="refresh" size={13} />
          <span>{isRefreshing ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      )}
    </div>
  )
}

export function WorkPackageStatusBadge({ status }: { status: WorkPackageStatus }) {
  const visual = workPackageStatusVisual(status)
  return (
    <Badge
      className={`inline-flex items-center gap-1.5 rounded-badge border px-2.5 py-0.5 text-[12px] font-semibold ${visual.classes}`}
    >
      {visual.icon && <Icon name={visual.icon} size={13} />}
      <span>{visual.label}</span>
    </Badge>
  )
}

export function AttentionSummaryStrip({
  heading,
  items,
}: {
  heading: string
  items: readonly AttentionSummaryItem[]
}) {
  if (items.length === 0) {
    return null
  }
  const gridColsClass =
    items.length === 1
      ? 'grid-cols-1'
      : items.length === 2
        ? 'grid-cols-2'
        : items.length === 3
          ? 'grid-cols-1 min-[350px]:grid-cols-2 lg:grid-cols-3'
          : 'grid-cols-2 lg:grid-cols-4'

  return (
    <section aria-label={heading} className="attention-strip space-y-1.5 sm:space-y-2">
      <h2 className="text-[12.5px] font-semibold text-graphite-700 sm:text-[13px]">{heading}</h2>
      <div className={`grid gap-2 sm:gap-3 ${gridColsClass}`}>
        {items.map((item) => {
          const baseClasses = `flex items-start justify-between gap-2 rounded-record border px-3 py-2 sm:px-4 sm:py-3 text-left transition-colors ${TONE_CLASSES[item.tone]} ${
            item.active ? 'ring-2 ring-survey-blue-700/30 bg-survey-blue-100/30' : ''
          }`
          const body = (
            <>
              <div className="min-w-0">
                <p className="text-[12px] font-semibold text-graphite-700 sm:text-[12.5px]">{item.label}</p>
                <p className="mt-0.5 tabular-nums-mono text-[19px] leading-[24px] font-semibold text-graphite-900 sm:mt-1 sm:text-[22px] sm:leading-[28px]">
                  {item.count}
                </p>
                {item.helper && (
                  <p className="mt-0.5 hidden text-[12px] text-graphite-600 sm:block">{item.helper}</p>
                )}
              </div>
              <span className={`mt-0.5 shrink-0 ${TONE_ICON_CLASSES[item.tone]}`}>
                <Icon name={item.icon} size={18} />
              </span>
            </>
          )

          if (item.to) {
            return (
              <Link
                key={item.id}
                to={item.to}
                className={`${baseClasses} min-h-11 cursor-pointer hover:bg-survey-50 hover:border-survey-blue-700`}
              >
                {body}
              </Link>
            )
          }

          if (item.onClick) {
            return (
              <button
                key={item.id}
                type="button"
                onClick={item.onClick}
                aria-pressed={Boolean(item.active)}
                className={`${baseClasses} min-h-11 cursor-pointer hover:bg-survey-50`}
              >
                {body}
              </button>
            )
          }

          return (
            <div key={item.id} className={baseClasses}>
              {body}
            </div>
          )
        })}
      </div>
    </section>
  )
}

export function WorkspaceHeader({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
  primaryAction,
  lastUpdatedAt,
  onRefresh,
  isRefreshing,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
  primaryAction?: React.ReactNode
  lastUpdatedAt?: number
  onRefresh?: () => void
  isRefreshing?: boolean
}) {
  const selectId = useId()
  const descriptor = workspaceDescriptorForRole(workspaceState.activeRole)
  const currentProject = workspaceState.activeProject
  const selectedValue =
    workspaceState.scopeMode === 'ALL_SAME_ROLE'
      ? ALL_SAME_ROLE_VALUE
      : currentProject.id
  const modeLabel = formatZoneModeLabel(currentProject.zone_mode)
  const hasMultipleProjects = workspaceState.projects.length > 1

  return (
    <header className="shift-header flex flex-col gap-3 border-b border-line-200 pb-3.5 sm:gap-4 sm:pb-5">
      {isPlatformAdmin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-3.5 py-2 text-[12.5px] text-graphite-800">
          <div className="flex items-center gap-2">
            <Icon name="shield" size={15} className="text-survey-blue-700" />
            <span>
              Viewing project workspace · Installation-level tools remain separate in Platform
              Admin.
            </span>
          </div>
          <Link
            to="/platform-admin"
            className="font-semibold text-survey-blue-700 hover:underline"
          >
            Open Platform Administration →
          </Link>
        </div>
      )}

      {workspaceState.requestedProjectUnavailable && (
        <Alert
          role="status"
          className="rounded-control border border-fault-rust-700 bg-fault-rust-100 px-3.5 py-2.5 text-[13px] text-fault-rust-700"
        >
          The requested project context is unavailable or not among your active memberships.
          Showing your accessible workspace instead.
        </Alert>
      )}

      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-[12px] font-semibold text-graphite-600">
            <span className="text-graphite-700">My Workspace</span>
            <span aria-hidden="true">/</span>
            <span>{descriptor.roleLabel}</span>
            {workspaceState.scopeMode === 'SINGLE_PROJECT' ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="text-graphite-800">{currentProject.name}</span>
                {currentProject.status === 'ARCHIVED' && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span className="text-graphite-600">Archived (Read-only)</span>
                  </>
                )}
                {modeLabel && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>{modeLabel}</span>
                  </>
                )}
              </>
            ) : (
              <>
                <span aria-hidden="true">·</span>
                <span className="text-graphite-800">
                  Across {workspaceState.activeProjectsInScope.length} active projects
                </span>
              </>
            )}
          </div>
          <h1 className="mt-1 text-graphite-900">{descriptor.title}</h1>
          <p className="mt-1 text-[14px] text-graphite-700">{descriptor.subtitle}</p>
          {workspaceState.hasDistinctRoles && (
            <p className="mt-1.5 text-[12px] text-graphite-600">
              Your role varies by project. Switching Project context updates permissions and available actions.
            </p>
          )}
          <div className="mt-2">
            <DataFreshnessBar
              lastUpdatedAt={lastUpdatedAt}
              onRefresh={onRefresh}
              isRefreshing={isRefreshing}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {hasMultipleProjects && (
            <div className="flex w-full min-w-0 flex-col gap-1 sm:w-auto sm:flex-row sm:items-center sm:gap-2">
              <label
                htmlFor={selectId}
                className="text-[12px] font-semibold text-graphite-700"
              >
                Project context
              </label>
              <Select
                id={selectId}
                value={selectedValue}
                onChange={(e) => onSelectProjectContext(e.target.value)}
                className="min-h-11 w-full max-w-full text-[13px] sm:w-auto sm:min-w-[220px]"
              >
                {workspaceState.supportsAllProjectsQueue && (
                  <option value={ALL_SAME_ROLE_VALUE}>
                    All {descriptor.roleLabel} projects ({workspaceState.activeProjectsInScope.length})
                  </option>
                )}
                {workspaceState.projects.map((p: ProjectSummary) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                    {workspaceState.hasDistinctRoles ? ` — ${roleLabelPlain(p.my_role_code)}` : ''}
                    {p.status === 'ARCHIVED' ? ' (Archived)' : ''}
                  </option>
                ))}
              </Select>
            </div>
          )}

          {primaryAction}
        </div>
      </div>
    </header>
  )
}

export interface ZonePreviewTarget {
  projectId: string
  projectName: string
  workZoneId: string
  workZoneName: string
  zoneMode?: ZoneMode
}

export function WorkZonePreviewDialog({
  target,
  onClose,
}: {
  target: ZonePreviewTarget | null
  onClose: () => void
}) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) {
      return
    }
    if (target) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close('')
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [target])

  const zoneQuery = useQuery({
    queryKey: ['work-zone-preview', target?.projectId ?? '', target?.workZoneId ?? '', target?.zoneMode ?? ''],
    queryFn: () =>
      workZoneApi.get(
        target?.projectId ?? '',
        target?.workZoneId ?? '',
        target?.zoneMode,
      ),
    enabled: Boolean(target?.projectId && target?.workZoneId),
  })

  return (
    <Dialog
      ref={dialogRef}
      size="xl"
      closeOnBackdropClick
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      className="m-auto w-full"
    >
      {target && (
        <div className="flex flex-col gap-4">
          <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
            <div>
              <h2 id={titleId} className="text-[18px] font-semibold text-graphite-900">
                {target.workZoneName}
              </h2>
              <p className="mt-0.5 text-[13px] text-graphite-700">
                Assigned work zone boundary · {target.projectName}
              </p>
            </div>
            <Button type="button" variant="secondary" className="min-h-11 shrink-0" onClick={onClose}>
              Close
            </Button>
          </div>

          {zoneQuery.isPending && (
            <div className="flex h-[320px] items-center justify-center rounded-control border border-line-200 bg-survey-50 text-[13px] text-graphite-700">
              Loading assigned zone map...
            </div>
          )}

          {zoneQuery.isError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 px-3.5 py-3 text-[13px] text-hazard-crimson-700"
            >
              <p className="font-semibold">Unable to load work zone boundary.</p>
              <Button
                type="button"
                variant="danger-outline"
                size="compact"
                className="mt-2"
                onClick={() => void zoneQuery.refetch()}
              >
                Retry
              </Button>
            </Alert>
          )}

          {zoneQuery.data && (
            <div className="h-[260px] overflow-hidden rounded-control border border-line-300 sm:h-[360px]">
              <Suspense
                fallback={
                  <div className="flex h-full items-center justify-center bg-survey-50 text-[13px] text-graphite-700">
                    Loading zone map...
                  </div>
                }
              >
                <LazyWorkZoneMap
                  zones={[zoneQuery.data]}
                  selectedZoneId={zoneQuery.data.id}
                  onSelectZone={() => {}}
                  mode="view"
                  pendingNewGeometry={null}
                  editingZone={null}
                  focusZoneId={zoneQuery.data.id}
                  focusZoneRequestKey={1}
                  fitRequestKey={1}
                  onDraftGeometryCaptured={() => {}}
                  onEditedGeometryChange={() => {}}
                  controlsPlacement="overlay"
                />
              </Suspense>
            </div>
          )}
        </div>
      )}
    </Dialog>
  )
}

export function QueueFilters<T extends string>({ label, items, filter, onSelect }: {
  label: string
  items: readonly { id: T; label: string }[]
  filter: T
  onSelect: (id: T) => void
}) {
  return (
    <div role="group" aria-label={label} className="queue-filters">
      <Select className="w-full" aria-label={label + ' · current selection'} value={filter}
        onChange={event => {
          const next = items.find(item => item.id === event.target.value)
          if (next) onSelect(next.id)
        }}>
        {items.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
      </Select>
      {items.map(item => (
        <button key={item.id} type="button" aria-pressed={filter === item.id}
          onClick={() => onSelect(item.id)}
          className="min-h-11 rounded-control border px-3.5 text-sm font-semibold transition-colors">
          {item.label}
        </button>
      ))}
    </div>
  )
}
