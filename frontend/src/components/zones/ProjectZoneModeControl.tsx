import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import type {
  ProjectZoneMode,
  ZoneModeSwitchResponse,
  ZoneModeSwitchValidationResponse,
} from '../../types/project'
import { Alert, Badge, Button, Dialog } from '../ui/Primitives'
import { useToast } from '../ui/ToastProvider'

export interface ProjectZoneModeControlProps {
  projectId: string
  projectName: string
  currentMode: ProjectZoneMode
  canManage: boolean
  isProjectActive: boolean
  onModeSwitched?: (result: ZoneModeSwitchResponse) => void
  compact?: boolean
}

export function ProjectZoneModeControl({
  projectId,
  projectName,
  currentMode,
  canManage,
  isProjectActive,
  onModeSwitched,
  compact = false,
}: ProjectZoneModeControlProps) {
  const queryClient = useQueryClient()
  const { pushToast } = useToast()
  const dialogTitleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)

  const [switchError, setSwitchError] = useState<string | null>(null)
  const [pendingValidation, setPendingValidation] =
    useState<ZoneModeSwitchValidationResponse | null>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (pendingValidation) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') dialog.close('')
      else dialog.removeAttribute('open')
    }
  }, [pendingValidation])

  const switchMutation = useMutation({
    mutationFn: (args: { targetMode: ProjectZoneMode; confirmActiveAllocations: boolean }) =>
      projectApi.switchZoneMode(projectId, {
        zone_mode: args.targetMode,
        confirm_active_allocations: args.confirmActiveAllocations,
      }),
    onSuccess: (result) => {
      setPendingValidation(null)
      setSwitchError(null)
      queryClient.setQueryData(['project', projectId], result.project)
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['static-zones', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['audit-events', projectId] })
      pushToast({
        tone: 'success',
        title: `Switched to ${result.current_mode} Zone Mode`,
        description:
          result.preserved_cross_mode_packages > 0
            ? `${result.preserved_cross_mode_packages} open allocation(s) preserved on their original zones.`
            : `${projectName} now resolves ${result.current_mode.toLowerCase()} zone boundaries.`,
      })
      onModeSwitched?.(result)
    },
    onError: (err: unknown) => {
      setPendingValidation(null)
      const msg = err instanceof ApiError ? err.message : 'Unable to switch project zone mode.'
      setSwitchError(msg)
      pushToast({ tone: 'error', title: 'Mode switch blocked', description: msg })
    },
  })

  const validateMutation = useMutation({
    mutationFn: (targetMode: ProjectZoneMode) =>
      projectApi.validateZoneModeSwitch(projectId, targetMode),
    onSuccess: (validation) => {
      setSwitchError(null)
      if (!validation.can_switch) {
        const reason =
          validation.blocking_reasons[0] ||
          `Cannot switch project to ${validation.target_mode} mode.`
        setSwitchError(reason)
        pushToast({ tone: 'error', title: 'Cannot switch zone mode', description: reason })
        return
      }
      if (validation.requires_confirmation) {
        setPendingValidation(validation)
        return
      }
      switchMutation.mutate({
        targetMode: validation.target_mode,
        confirmActiveAllocations: false,
      })
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof ApiError ? err.message : 'Unable to validate zone-mode transition.'
      setSwitchError(msg)
      pushToast({ tone: 'error', title: 'Validation failed', description: msg })
    },
  })

  const isBusy = validateMutation.isPending || switchMutation.isPending

  function handleRequestMode(targetMode: ProjectZoneMode) {
    if (isBusy || targetMode === currentMode || !canManage || !isProjectActive) {
      return
    }
    setSwitchError(null)
    validateMutation.mutate(targetMode)
  }

  return (
    <div className={compact ? 'flex flex-col gap-2' : 'space-y-2.5'}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge
          className={`border tabular-nums-mono text-[11px] font-semibold ${
            currentMode === 'STATIC'
              ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
              : 'border-graphite-500 bg-survey-50 text-graphite-800'
          }`}
        >
          ACTIVE MODE: {currentMode}
        </Badge>

        {canManage && isProjectActive && (
          <div
            role="group"
            aria-label="Project zone management mode"
            className="inline-flex overflow-hidden rounded-control border border-line-300 bg-drafting-0"
          >
            <button
              type="button"
              disabled={isBusy}
              aria-pressed={currentMode === 'DYNAMIC'}
              onClick={() => handleRequestMode('DYNAMIC')}
              className={`min-h-11 px-3 py-1.5 text-[12px] font-semibold transition-colors lg:min-h-9 ${
                currentMode === 'DYNAMIC'
                  ? 'bg-survey-blue-700 text-drafting-0'
                  : 'bg-drafting-0 text-graphite-800 hover:bg-survey-50'
              }`}
            >
              Dynamic Zones
            </button>
            <button
              type="button"
              disabled={isBusy}
              aria-pressed={currentMode === 'STATIC'}
              onClick={() => handleRequestMode('STATIC')}
              className={`min-h-11 border-l border-line-300 px-3 py-1.5 text-[12px] font-semibold transition-colors lg:min-h-9 ${
                currentMode === 'STATIC'
                  ? 'bg-survey-blue-700 text-drafting-0'
                  : 'bg-drafting-0 text-graphite-800 hover:bg-survey-50'
              }`}
            >
              Static Zones
            </button>
          </div>
        )}

        {isBusy && (
          <span role="status" className="text-[12px] text-graphite-600">
            Validating mode switch...
          </span>
        )}
      </div>

      {switchError && (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[12px] text-hazard-crimson-700"
        >
          {switchError}
        </Alert>
      )}

      <Dialog
        ref={dialogRef}
        aria-labelledby={dialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setPendingValidation(null)
        }}
        className="m-auto w-full max-w-lg"
      >
        {pendingValidation && (
          <div>
            <h2
              id={dialogTitleId}
              className="text-[18px] leading-[26px] font-semibold text-graphite-900"
            >
              Switch {projectName} to {pendingValidation.target_mode} Mode?
            </h2>
            <p className="mt-2 text-[13px] leading-[20px] text-graphite-700">
              {pendingValidation.warnings[0] ??
                `Active cross-mode assignments will remain intact on their original zones while new allocations use ${pendingValidation.target_mode} boundaries.`}
            </p>

            {pendingValidation.cross_mode_allocations.length > 0 && (
              <div className="mt-3 max-h-48 overflow-y-auto rounded-control border border-line-200 bg-survey-50 p-2.5 text-[12px]">
                <p className="font-semibold text-graphite-800">
                  Preserved Cross-Mode Assignments ({pendingValidation.cross_mode_allocations.length}):
                </p>
                <ul className="mt-1.5 space-y-1">
                  {pendingValidation.cross_mode_allocations.map((item) => (
                    <li
                      key={item.work_package_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-line-200 bg-drafting-0 px-2 py-1"
                    >
                      <span className="font-medium text-graphite-900">{item.title}</span>
                      <span className="tabular-nums-mono text-[11px] text-graphite-700">
                        {item.assigned_zone_mode} · {item.zone_name} · {item.status}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-4 flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                autoFocus
                onClick={() => setPendingValidation(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={switchMutation.isPending}
                onClick={() =>
                  switchMutation.mutate({
                    targetMode: pendingValidation.target_mode,
                    confirmActiveAllocations: true,
                  })
                }
                variant="primary"
              >
                {switchMutation.isPending
                  ? 'Switching mode...'
                  : `Confirm switch to ${pendingValidation.target_mode}`}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  )
}
