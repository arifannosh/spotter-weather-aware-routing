import Box from '@mui/material/Box'
import {
  AdvancedMarker,
  APILoadingStatus,
  Map,
  Polyline,
  useApiLoadingStatus,
  useMap,
} from '@vis.gl/react-google-maps'
import { memo, useEffect, useMemo } from 'react'
import type { HeatPoint } from '../../features/heatmap/heatLayers'
import { riskLabel } from '../../features/risk/riskLevels'
import { routeColor } from '../../features/routing/routeColors'
import type { RoutePlan, TripAnalysis } from '../../types/trip'
import { boundsOf, decodePolyline, type Bounds, type LatLng } from '../../utils/polyline'
import { HeatLayer } from './HeatLayer'
import { MapUnavailable } from './MapUnavailable'
import { useMapsServices } from './mapsContext'
import { CheckpointPin, EndpointPin } from './MapPins'

/** Roughly the middle of the contiguous United States, shown until the first routes arrive. */
const DEFAULT_CENTER = { lat: 39.5, lng: -98.35 }
const DEFAULT_ZOOM = 4
const FIT_PADDING_PX = 48

interface RouteLine {
  routeId: string
  path: LatLng[]
}

interface RouteLinesProps {
  lines: RouteLine[]
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

/**
 * One line per route. The selected route is thicker, solid and on top; the others are thinner and fainter.
 * It receives only the shapes, never the weather, so it does not render again when the forecast hour moves.
 */
const RouteLines = memo(function RouteLines({
  lines,
  selectedRouteId,
  onSelectRoute,
}: RouteLinesProps) {
  return lines.map(({ routeId, path }, index) => {
    if (path.length === 0) return null
    const selected = routeId === selectedRouteId
    return (
      <Polyline
        key={routeId}
        path={path}
        strokeColor={routeColor(index)}
        strokeOpacity={selected ? 0.95 : 0.55}
        strokeWeight={selected ? 7 : 4}
        zIndex={selected ? 2 : 1}
        clickable
        onClick={() => onSelectRoute(routeId)}
      />
    )
  })
})

/** The start and end pins. They depend only on the planned trip, so they too ignore the forecast hour. */
const EndpointMarkers = memo(function EndpointMarkers({
  origin,
  destination,
}: Pick<TripAnalysis, 'origin' | 'destination'>) {
  return (
    <>
      <AdvancedMarker
        position={{ lat: origin.latitude, lng: origin.longitude }}
        title={`Start: ${origin.formattedAddress}`}
        zIndex={20}
        anchorLeft="-50%"
        anchorTop="-50%"
      >
        <EndpointPin letter="A" />
      </AdvancedMarker>
      <AdvancedMarker
        position={{ lat: destination.latitude, lng: destination.longitude }}
        title={`Destination: ${destination.formattedAddress}`}
        zIndex={20}
        anchorLeft="-50%"
        anchorTop="-50%"
      >
        <EndpointPin letter="B" />
      </AdvancedMarker>
    </>
  )
})

interface CheckpointMarkersProps {
  route: RoutePlan
  selectedCheckpointId: string | null
  onSelectCheckpoint: (checkpointId: string) => void
}

/** Risk markers for the selected route only. Showing every route's markers at once would bury the map. */
const CheckpointMarkers = memo(function CheckpointMarkers({
  route,
  selectedCheckpointId,
  onSelectCheckpoint,
}: CheckpointMarkersProps) {
  return route.checkpoints.map((checkpoint) => {
    const selected = checkpoint.checkpointId === selectedCheckpointId
    return (
      <AdvancedMarker
        key={checkpoint.checkpointId}
        position={{ lat: checkpoint.latitude, lng: checkpoint.longitude }}
        title={`Checkpoint at ${Math.round(checkpoint.distanceFromOriginMiles)} mi, ${riskLabel(checkpoint.risk.level)}`}
        zIndex={selected ? 10 : 5}
        anchorLeft="-50%"
        anchorTop="-50%"
        onClick={() => onSelectCheckpoint(checkpoint.checkpointId)}
      >
        <CheckpointPin level={checkpoint.risk.level} selected={selected} />
      </AdvancedMarker>
    )
  })
})

function FitBounds({ bounds }: { bounds: Bounds | null }) {
  const map = useMap()
  useEffect(() => {
    if (map && bounds) map.fitBounds(bounds, FIT_PADDING_PX)
  }, [map, bounds])
  return null
}

/**
 * Brings a checkpoint chosen from the list into view, but leaves the map alone if it is already visible.
 * It takes the position as plain numbers: a checkpoint object is replaced whenever the forecast hour moves,
 * and that must not pan the map back after the user has moved it.
 */
function RevealCheckpoint({ position }: { position: LatLng | null }) {
  const map = useMap()
  const latitude = position?.lat
  const longitude = position?.lng
  useEffect(() => {
    if (!map || latitude === undefined || longitude === undefined) return
    const target = { lat: latitude, lng: longitude }
    if (!map.getBounds()?.contains(target)) map.panTo(target)
  }, [map, latitude, longitude])
  return null
}

interface TripMapProps {
  /** The trip as planned. It supplies what no forecast hour changes: the route shapes and the two ends. */
  analysis: TripAnalysis | null
  /** The same trip at the hour on the forecast slider. It supplies the risk markers. */
  view: TripAnalysis | null
  /** Heatmap circles to draw under the routes, or null for none. */
  heat: readonly HeatPoint[] | null
  selectedRouteId: string | null
  selectedCheckpointId: string | null
  /** Google Maps map ID; advanced markers need one. */
  mapId: string
  onSelectRoute: (routeId: string) => void
  onSelectCheckpoint: (checkpointId: string) => void
}

function LoadedMap({
  analysis,
  view,
  heat,
  selectedRouteId,
  selectedCheckpointId,
  mapId,
  onSelectRoute,
  onSelectCheckpoint,
}: TripMapProps) {
  const status = useApiLoadingStatus()

  // Decoded once per analysis. The forecast slider never touches these, so the lines are never redrawn by it.
  const lines = useMemo<RouteLine[]>(
    () =>
      analysis?.routes.map((route) => ({
        routeId: route.routeId,
        path: decodePolyline(route.encodedPolyline),
      })) ?? [],
    [analysis],
  )
  const bounds = useMemo(() => {
    if (!analysis) return null
    const endpoints = [analysis.origin, analysis.destination].map((p) => ({
      lat: p.latitude,
      lng: p.longitude,
    }))
    return boundsOf([...lines.flatMap((line) => line.path), ...endpoints])
  }, [analysis, lines])

  if (status === APILoadingStatus.FAILED) return <MapUnavailable reason="load_failed" />
  if (status === APILoadingStatus.AUTH_FAILURE) return <MapUnavailable reason="auth_failed" />

  const selectedRoute = view?.routes.find((route) => route.routeId === selectedRouteId) ?? null
  const selectedCheckpoint =
    selectedRoute?.checkpoints.find(
      (checkpoint) => checkpoint.checkpointId === selectedCheckpointId,
    ) ?? null

  return (
    <Map
      mapId={mapId}
      defaultCenter={DEFAULT_CENTER}
      defaultZoom={DEFAULT_ZOOM}
      gestureHandling="cooperative"
      mapTypeControl={false}
      streetViewControl={false}
      style={{ width: '100%', height: '100%' }}
    >
      <FitBounds bounds={bounds} />
      <RevealCheckpoint
        position={
          selectedCheckpoint
            ? { lat: selectedCheckpoint.latitude, lng: selectedCheckpoint.longitude }
            : null
        }
      />
      {heat && <HeatLayer points={heat} />}
      {analysis && (
        <>
          <RouteLines
            lines={lines}
            selectedRouteId={selectedRouteId}
            onSelectRoute={onSelectRoute}
          />
          <EndpointMarkers origin={analysis.origin} destination={analysis.destination} />
          {selectedRoute && (
            <CheckpointMarkers
              route={selectedRoute}
              selectedCheckpointId={selectedCheckpointId}
              onSelectCheckpoint={onSelectCheckpoint}
            />
          )}
        </>
      )}
    </Map>
  )
}

/**
 * The interactive map: every route in its own colour, the chosen one highlighted, risk markers on it, and
 * optionally a weather heatmap under it all.
 */
export function TripMap(props: TripMapProps) {
  const { configured } = useMapsServices()
  return (
    <Box
      role="region"
      aria-label="Route map"
      sx={{
        height: { xs: 360, md: 520 },
        borderRadius: 1,
        overflow: 'hidden',
        border: 1,
        borderColor: 'divider',
      }}
    >
      {configured ? <LoadedMap {...props} /> : <MapUnavailable reason="missing_key" />}
    </Box>
  )
}
