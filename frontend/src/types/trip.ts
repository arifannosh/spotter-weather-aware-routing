/**
 * Domain types for a planned trip, mirroring the backend's `POST /api/routes/recommend/` response
 * (see README "API"). Field names are camelCase here; `services/tripAnalysisService.ts` validates the
 * wire format and converts it, so no component ever sees an unchecked or snake_case value.
 */

export const CHECKPOINT_INTERVALS = [10, 25, 50] as const
export type CheckpointInterval = (typeof CHECKPOINT_INTERVALS)[number]

/** Upper bound the backend accepts for load weight (it only exists to catch typos). */
export const MAX_LOAD_WEIGHT_LB = 200_000

/** What the user asks for. `departureTime` is an ISO 8601 instant with an offset. */
export interface TripRequest {
  origin: string
  destination: string
  departureTime: string
  loadWeightLb: number
  checkpointIntervalMiles: CheckpointInterval
}

// --- Risk ----------------------------------------------------------------------------------------

export const RISK_KEYS = ['low', 'moderate', 'high', 'severe', 'no_travel'] as const
export type RiskKey = (typeof RISK_KEYS)[number]

export interface RiskLevel {
  key: RiskKey
  label: string
  /** Ordinal score: Low 1, Moderate 2, High 3, Severe 4, No Travel 5. */
  score: number
}

export const HAZARDS = ['wind', 'rain', 'snow'] as const
export type Hazard = (typeof HAZARDS)[number]

export interface HazardAssessment {
  hazard: Hazard
  value: number
  unit: string
  /** Level after any load rule. */
  level: RiskLevel
  /** Level from the weather thresholds alone. */
  weatherLevel: RiskLevel
  loadRule: { id: string; description: string } | null
}

/** The weather bands behind one hazard's levels, as the backend words them, for example "35 to 44 mph". */
export interface RiskScale {
  unit: string
  ranges: Record<RiskKey, string>
}

export type RiskScales = Record<Hazard, RiskScale>

export interface CheckpointRisk {
  /** False when no forecast exists for the checkpoint. It is then never shown as Low. */
  assessed: boolean
  level: RiskLevel | null
  hazards: HazardAssessment[]
  governingHazards: Hazard[]
  explanation: string
  representedFromMiles: number | null
  representedToMiles: number | null
}

export interface RouteRiskSummary {
  totalDistanceMiles: number
  durationSeconds: number
  lowMiles: number
  moderateMiles: number
  highMiles: number
  severeMiles: number
  noTravelMiles: number
  /** Stretches with no forecast. Never counted as any risk level. */
  unknownMiles: number
  assessedMiles: number
  /** Distance-weighted mean score on the 1 to 5 scale; null when nothing was assessed. */
  averageRisk: number | null
  highestLevel: RiskLevel | null
  weatherComplete: boolean
  containsNoTravel: boolean
}

// --- Weather -------------------------------------------------------------------------------------

export type UnavailableReason =
  'beyond_forecast_horizon' | 'before_forecast_window' | 'missing_data'

export interface CheckpointWeather {
  status: 'available' | 'unavailable'
  /** The hourly forecast timestamp that was used (UTC ISO). */
  forecastTime: string | null
  windMph: number | null
  rainInchesPerHour: number | null
  snowInchesPerHour: number | null
  unavailableReason: UnavailableReason | null
}

export interface WeatherSource {
  name: string
  url: string
  license: string
}

// --- Routes --------------------------------------------------------------------------------------

export interface Checkpoint {
  checkpointId: string
  routeId: string
  latitude: number
  longitude: number
  distanceFromOriginMiles: number
  /** Null for the last checkpoint (the destination). */
  distanceToNextMiles: number | null
  arrivalTime: string
  weather: CheckpointWeather
  risk: CheckpointRisk
}

export type RouteStatus = 'recommended' | 'alternative' | 'unsafe' | 'not_assessed'

export interface RouteVerdict {
  status: RouteStatus
  /** 1 is the recommended route; null for routes that are not eligible. */
  rank: number | null
  reason: string
}

export interface RoutePlan {
  routeId: string
  name: string
  /** Provider's short description, for example "via I-80 W". */
  summary: string | null
  distanceMiles: number
  durationSeconds: number
  arrivalTime: string
  encodedPolyline: string
  checkpoints: Checkpoint[]
  riskSummary: RouteRiskSummary
  verdict: RouteVerdict
}

export interface Place {
  query: string
  formattedAddress: string
  latitude: number
  longitude: number
  /** True when the geocoder only matched part of what was typed. */
  partialMatch: boolean
}

// --- Recommendation ------------------------------------------------------------------------------

export type RecommendationStatus = 'recommended' | 'no_safe_route' | 'weather_unavailable'

export interface Recommendation {
  status: RecommendationStatus
  /** Null whenever nothing can be recommended. */
  recommendedRouteId: string | null
  message: string
  decidingFactor: string | null
  caveats: string[]
}

export interface TripAnalysis {
  origin: Place
  destination: Place
  departureTime: string
  checkpointIntervalMiles: number
  loadWeightLb: number
  notices: string[]
  routes: RoutePlan[]
  weather: { source: WeatherSource; availableCount: number; unavailableCount: number }
  recommendation: Recommendation
  riskScales: RiskScales
}
