import { Circle } from '@vis.gl/react-google-maps'
import { memo } from 'react'
import type { HeatPoint } from '../../features/heatmap/heatLayers'
import { RISK_STYLES, UNASSESSED_STYLE } from '../../features/risk/riskLevels'

/** Translucent so roads and the other circles stay readable underneath. */
const FILL_OPACITY = 0.38
/** A missing forecast is drawn very faintly: it marks a gap, and must not look like a measurement. */
const NO_FORECAST_FILL_OPACITY = 0.14

interface HeatCircleProps {
  latitude: number
  longitude: number
  radiusMeters: number
  color: string
  fillOpacity: number
  strokeOpacity: number
}

/**
 * One circle. It takes only plain values, so React skips it entirely when its own colour has not changed:
 * moving the forecast slider redraws only the circles whose level changed.
 */
const HeatCircle = memo(function HeatCircle({
  latitude,
  longitude,
  radiusMeters,
  color,
  fillOpacity,
  strokeOpacity,
}: HeatCircleProps) {
  return (
    <Circle
      center={{ lat: latitude, lng: longitude }}
      radius={radiusMeters}
      fillColor={color}
      fillOpacity={fillOpacity}
      strokeColor={color}
      strokeOpacity={strokeOpacity}
      strokeWeight={1}
      // Circles are context, not controls: clicks must reach the route lines and markers beneath.
      clickable={false}
      zIndex={0}
    />
  )
})

/**
 * The heatmap, drawn as custom circles at the real checkpoints. Google's own `visualization.HeatmapLayer` is
 * deprecated, and it would also smooth values between points, which would invent weather nobody measured.
 */
export const HeatLayer = memo(function HeatLayer({ points }: { points: readonly HeatPoint[] }) {
  return points.map((point) => {
    const { level } = point
    const known = level !== null
    const color = known ? RISK_STYLES[level.key].background : UNASSESSED_STYLE.background
    return (
      <HeatCircle
        key={point.id}
        latitude={point.latitude}
        longitude={point.longitude}
        radiusMeters={point.radiusMeters}
        color={color}
        fillOpacity={known ? FILL_OPACITY : NO_FORECAST_FILL_OPACITY}
        strokeOpacity={known ? 0.6 : 0.35}
      />
    )
  })
})
