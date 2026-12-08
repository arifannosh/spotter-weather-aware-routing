import {
  HAZARDS,
  RISK_KEYS,
  type Hazard,
  type RiskKey,
  type RiskLevel,
  type TripAnalysis,
} from '../../types/trip'

/** The weather layers the heatmap can show, one per hazard the risk rules use. */
export const HEAT_LAYERS = HAZARDS
export type HeatLayer = Hazard

/** What the layer selector holds: one of the layers, or nothing drawn. */
export type HeatSelection = HeatLayer | 'off'

export const HEAT_LAYER_LABELS: Record<HeatLayer, string> = {
  wind: 'Wind',
  rain: 'Rain',
  snow: 'Snow',
}

const METERS_PER_MILE = 1609.344

/** The smallest circle drawn, so a checkpoint on a short stretch is still visible at a low zoom. */
const MIN_RADIUS_METERS = 2_000

/**
 * One circle on the map: one real checkpoint, with the real forecast value for the chosen layer at the time
 * the truck would be there. Nothing is estimated between checkpoints.
 */
export interface HeatPoint {
  /** The checkpoint id, unique across routes. */
  id: string
  latitude: number
  longitude: number
  /** Half the stretch the checkpoint stands for, so neighbouring circles just touch. */
  radiusMeters: number
  /** Null when there is no forecast. It is drawn grey and never as Low. */
  level: RiskLevel | null
  value: number | null
  unit: string | null
  /** True when a load rule made this checkpoint's level higher than the weather alone would. */
  raisedByLoad: boolean
}

/**
 * The heatmap points for one layer: every checkpoint of every route in the analysis, read for the layer.
 * The analysis can be the planned trip or a later departure, so this is the only thing the map needs to
 * redraw when the slider moves.
 */
export function heatPoints(analysis: TripAnalysis, layer: HeatLayer): HeatPoint[] {
  return analysis.routes.flatMap((route) =>
    route.checkpoints.map((checkpoint): HeatPoint => {
      const { risk } = checkpoint
      const hazard = risk.assessed ? risk.hazards.find((h) => h.hazard === layer) : undefined
      const stretchMiles =
        risk.representedFromMiles !== null && risk.representedToMiles !== null
          ? risk.representedToMiles - risk.representedFromMiles
          : analysis.checkpointIntervalMiles
      return {
        id: checkpoint.checkpointId,
        latitude: checkpoint.latitude,
        longitude: checkpoint.longitude,
        radiusMeters: Math.max(MIN_RADIUS_METERS, (stretchMiles / 2) * METERS_PER_MILE),
        level: hazard?.level ?? null,
        value: hazard?.value ?? null,
        unit: hazard?.unit ?? null,
        raisedByLoad: hazard !== undefined && hazard.level.score > hazard.weatherLevel.score,
      }
    }),
  )
}

export interface HeatSummary {
  total: number
  /** Checkpoints at each level. */
  counts: Record<RiskKey, number>
  /** Checkpoints with no forecast for the layer. */
  unavailable: number
  /** Checkpoints whose level is higher than the weather alone gives, because of the load. */
  raisedByLoad: number
}

/** The counts the legend shows, which also give the map a text equivalent for people who cannot see colour. */
export function summarizeHeat(points: readonly HeatPoint[]): HeatSummary {
  const counts = Object.fromEntries(RISK_KEYS.map((key) => [key, 0])) as Record<RiskKey, number>
  let unavailable = 0
  let raisedByLoad = 0
  for (const point of points) {
    if (point.level === null) unavailable += 1
    else counts[point.level.key] += 1
    if (point.raisedByLoad) raisedByLoad += 1
  }
  return { total: points.length, counts, unavailable, raisedByLoad }
}
