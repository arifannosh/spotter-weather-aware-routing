/**
 * Domain types for the 0 to 48 hour forecast timeline, mirroring the backend's
 * `POST /api/routes/forecast-timeline/` response. Like `trip.ts`, these are camelCase and are only ever
 * built by `services/forecastTimelineService.ts` after the wire format has been checked.
 */
import type {
  CheckpointRisk,
  CheckpointWeather,
  Recommendation,
  RouteRiskSummary,
  RouteVerdict,
  WeatherSource,
} from './trip'

/** The furthest the slider can move the departure, in hours. Matches the backend's limit. */
export const MAX_FORECAST_OFFSET_HOURS = 48

/** One checkpoint as it would be if the truck left `offsetHours` later. Position never changes. */
export interface ForecastCheckpoint {
  checkpointId: string
  arrivalTime: string
  weather: CheckpointWeather
  risk: CheckpointRisk
}

export interface ForecastRoute {
  routeId: string
  arrivalTime: string
  riskSummary: RouteRiskSummary
  verdict: RouteVerdict
  checkpoints: ForecastCheckpoint[]
}

/** The whole trip re-assessed for one departure shift: every route, the verdicts and the recommendation. */
export interface ForecastStep {
  offsetHours: number
  routes: ForecastRoute[]
  recommendation: Recommendation
}

export interface ForecastTimeline {
  loadWeightLb: number
  source: WeatherSource
  /** What the shift does not model, in the backend's words (shown next to the slider). */
  travelTimesNote: string
  /** Sorted by `offsetHours`, each offset once. Offsets are whole hours from 0 up to the limit. */
  steps: ForecastStep[]
}
