import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workZoneApi } from '../../services/workZoneApi'
import type { GeoJsonZoneGeometry, StaticZoneRead } from '../../types/workZone'
import { Alert, Button, Input, Textarea } from '../ui/Primitives'
import { useToast } from '../ui/ToastProvider'

function parseStaticGeoJson(rawText: string): GeoJsonZoneGeometry {
  const parsed: unknown = JSON.parse(rawText)
  if (
    typeof parsed !== 'object' ||
    parsed === null ||
    !('type' in parsed) ||
    !('coordinates' in parsed)
  ) {
    throw new Error('GeoJSON must include "type" and "coordinates".')
  }
  const candidate = parsed as { type: unknown; coordinates: unknown }
  if (candidate.type !== 'Polygon' && candidate.type !== 'MultiPolygon') {
    throw new Error('GeoJSON "type" must be "Polygon" or "MultiPolygon".')
  }
  if (!Array.isArray(candidate.coordinates) || candidate.coordinates.length === 0) {
    throw new Error('GeoJSON "coordinates" must be a non-empty array.')
  }
  return candidate as GeoJsonZoneGeometry
}

export interface StaticZoneFormPanelProps {
  projectId: string
  drawnGeoJsonText?: string | null
  isDrawingOnMap?: boolean
  onToggleMapDraw?: () => void
  onRegistered: (created: StaticZoneRead) => void
  onCancel: () => void
}

export function StaticZoneFormPanel({
  projectId,
  drawnGeoJsonText = null,
  isDrawingOnMap = false,
  onToggleMapDraw,
  onRegistered,
  onCancel,
}: StaticZoneFormPanelProps) {
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const [zoneCode, setZoneCode] = useState('')
  const [name, setName] = useState('')
  const [pincode, setPincode] = useState('')
  const [localityName, setLocalityName] = useState('')
  const [boundarySource, setBoundarySource] = useState('ADMIN_REGISTERED')
  const [manualGeoJsonText, setManualGeoJsonText] = useState('')
  const [useManualGeoOverride, setUseManualGeoOverride] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [invalidField, setInvalidField] = useState<string | null>(null)
  function fieldError(id: string, message: string) {
    setInvalidField(id)
    setFormError(message)
    document.getElementById('static-zone-' + id)?.focus()
  }
  const codeRef = useRef<HTMLInputElement>(null)
  const geoJsonText = useManualGeoOverride ? manualGeoJsonText : (drawnGeoJsonText ?? manualGeoJsonText)

  const registerMutation = useMutation({
    mutationFn: (geometry: GeoJsonZoneGeometry) =>
      workZoneApi.registerStaticZone(projectId, {
        zone_code: zoneCode.trim(),
        name: name.trim(),
        pincode: pincode.trim() ? pincode.trim() : null,
        locality_name: localityName.trim() ? localityName.trim() : null,
        boundary_source: boundarySource.trim() || 'ADMIN_REGISTERED',
        is_demo_placeholder: false,
        is_active: true,
        geometry,
      }),
    onSuccess: (created) => {
      setInvalidField(null)
      setFormError(null)
      setZoneCode('')
      setName('')
      setPincode('')
      setLocalityName('')
      setManualGeoJsonText('')
      setUseManualGeoOverride(false)
      void queryClient.invalidateQueries({ queryKey: ['static-zones', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: 'Static zone registered',
        description: `${created.zone_code} · ${created.name} (boundary locked)`,
      })
      onRegistered(created)
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to register static zone.'
      setFormError(msg)
      pushToast({ tone: 'error', title: 'Static zone registration failed', description: msg })
    },
  })

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setInvalidField(null)
      setFormError(null)
    if (!zoneCode.trim()) {
      fieldError('code', 'Static zone code is required.')
      codeRef.current?.focus()
      return
    }
    if (!name.trim()) {
      fieldError('name', 'Static zone name is required.')
      return
    }
    if (!geoJsonText.trim()) {
      fieldError('geojson', 'Valid GeoJSON Polygon or MultiPolygon coordinates are required.')
      return
    }
    let parsedGeo: GeoJsonZoneGeometry
    try {
      parsedGeo = parseStaticGeoJson(geoJsonText.trim())
    } catch (err) {
      fieldError('geojson', err instanceof Error ? err.message : 'Invalid GeoJSON geometry.')
      return
    }
    registerMutation.mutate(parsedGeo)
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      aria-labelledby="register-static-zone-heading"
      className="space-y-3 rounded-control border border-survey-blue-700 bg-survey-50 p-3.5"
    >
      <div className="flex items-center justify-between gap-2">
        <h2
          id="register-static-zone-heading"
          className="text-[15px] font-semibold text-graphite-900"
        >
          Register Predefined Static Zone
        </h2>
        <Button type="button" onClick={onCancel} variant="secondary">
          Cancel
        </Button>
      </div>

      <p className="text-[12px] text-graphite-700">
        Boundaries are validated against WGS84 coordinates and checked for overlaps against existing
        static sectors. Once registered, static boundaries remain locked.
      </p>

      {onToggleMapDraw && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12px]">
          <span className="text-graphite-700">
            {isDrawingOnMap
              ? 'Click vertices on the map and double-click to capture boundary.'
              : drawnGeoJsonText && !useManualGeoOverride
                ? 'Map boundary captured and ready to review before registering.'
                : 'Draw on the map or paste GeoJSON coordinates below.'}
          </span>
          <Button type="button" size="compact" variant="secondary" onClick={onToggleMapDraw}>
            {isDrawingOnMap ? 'Cancel map draw' : 'Draw boundary on map'}
          </Button>
        </div>
      )}

      {formError && (
        <Alert
          role="alert" id="static-zone-error"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-2.5 py-2 text-[12px] text-hazard-crimson-700"
        >
          {formError}
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <label
            htmlFor="static-zone-code"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Zone code <span aria-hidden="true">*</span>
          </label>
          <Input
            ref={codeRef}
            id="static-zone-code"
          aria-invalid={invalidField === 'code'}
          aria-describedby={invalidField === 'code' ? 'static-zone-error' : undefined}
            type="text"
            maxLength={64}
            placeholder="WARD-04-N"
            value={zoneCode}
            onChange={(e) => setZoneCode(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>
        <div>
          <label
            htmlFor="static-zone-pincode"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Pincode (optional)
          </label>
          <Input
            id="static-zone-pincode"
            type="text"
            maxLength={16}
            placeholder="600001"
            value={pincode}
            onChange={(e) => setPincode(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>
      </div>

      <div>
        <label
          htmlFor="static-zone-name"
          className="block text-[12px] font-semibold text-graphite-700"
        >
          Static zone name <span aria-hidden="true">*</span>
        </label>
        <Input
          id="static-zone-name"
          aria-invalid={invalidField === 'name'}
          aria-describedby={invalidField === 'name' ? 'static-zone-error' : undefined}
          type="text"
          maxLength={200}
          placeholder="Fixed Sector Boundary A"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="mt-1 block w-full"
        />
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <label
            htmlFor="static-zone-locality"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Locality (optional)
          </label>
          <Input
            id="static-zone-locality"
            type="text"
            maxLength={200}
            value={localityName}
            onChange={(e) => setLocalityName(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>
        <div>
          <label
            htmlFor="static-zone-source"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Boundary source
          </label>
          <Input
            id="static-zone-source"
            type="text"
            maxLength={120}
            value={boundarySource}
            onChange={(e) => setBoundarySource(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>
      </div>

      <div>
        <label
          htmlFor="static-zone-geojson"
          className="block text-[12px] font-semibold text-graphite-700"
        >
          Predefined GeoJSON Polygon / MultiPolygon <span aria-hidden="true">*</span>
        </label>
        <Textarea
          id="static-zone-geojson"
          aria-invalid={invalidField === 'geojson'}
          aria-describedby={invalidField === 'geojson' ? 'static-zone-error' : undefined}
          rows={4}
          placeholder='{"type":"Polygon","coordinates":[[[80.24,13.06],[80.245,13.06],[80.245,13.063],[80.24,13.063],[80.24,13.06]]]}'
          value={geoJsonText}
          onChange={(e) => {
            setManualGeoJsonText(e.target.value)
            setUseManualGeoOverride(true)
          }}
          className="mt-1 block w-full font-mono text-[12px]"
        />
      </div>

      <Button
        type="submit"
        disabled={registerMutation.isPending}
        variant="primary"
        className="w-full"
      >
        {registerMutation.isPending ? 'Registering static zone...' : 'Register static zone'}
      </Button>
    </form>
  )
}
