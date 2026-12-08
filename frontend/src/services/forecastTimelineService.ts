import { MAX_FORECAST_OFFSET_HOURS } from '../types/forecast'
import type {
  ForecastCheckpoint,
  ForecastRoute,
  ForecastStep,
  ForecastTimeline,
} from '../types/forecast'
import type { TripAnalysis } from '../types/trip'
import { ApiError, apiRequest } from './apiClient'
import { ShapeError, asRecord, mapArray, readArray, readNumber, readString } from './parse'
import {
  readCheckpointRisk,
  readCheckpointWeather,
  readRecommendation,
  readRiskSummary,
  readSource,
  readVerdict,
} from './tripAnalysisService'

const TIMELINE_PATH = '/api/routes/forecast-timeline/'

// --- Request -----------------------------------------------------------------------------------------

/**
 * The request for the whole 0 to 48 hour timeline. It carries the routes and checkpoints the trip
 * analysis already worked out, so the server only has to re-read the weather: no route is searched
 * again and no Google call is made.
 */
export function toTimelineRequestBody(analysis: TripAnalysis): Record<string, unknown> {
  return {
    load_weight_lb: analysis.loadWeightLb,
    max_offset_hours: MAX_FORECAST_OFFSET_HOURS,
    routes: analysis.routes.map((route) => ({
      route_id: route.routeId,
      name: route.name,
      duration_seconds: route.durationSeconds,
      arrival_time: route.arrivalTime,
      checkpoints: route.checkpoints.map((checkpoint) => ({
        checkpoint_id: checkpoint.checkpointId,
        latitude: checkpoint.latitude,
        longitude: checkpoint.longitude,
        distance_from_origin_miles: checkpoint.distanceFromOriginMiles,
        arrival_time: checkpoint.arrivalTime,
      })),
    })),
  }
}

// --- Reading the response ----------------------------------------------------------------------------

function readForecastCheckpoint(value: unknown, path: string): ForecastCheckpoint {
  const record = asRecord(value, path)
  return {
    checkpointId: readString(record, 'checkpoint_id', path),
    arrivalTime: readString(record, 'arrival_time', path),
    weather: readCheckpointWeather(record['weather'], `${path}.weather`),
    risk: readCheckpointRisk(record['risk'], `${path}.risk`),
  }
}

function readForecastRoute(value: unknown, path: string): ForecastRoute {
  const record = asRecord(value, path)
  return {
    routeId: readString(record, 'route_id', path),
    arrivalTime: readString(record, 'arrival_time', path),
    riskSummary: readRiskSummary(record['risk_summary'], `${path}.risk_summary`),
    verdict: readVerdict(record['verdict'], `${path}.verdict`),
    checkpoints: mapArray(
      readArray(record, 'checkpoints', path),
      `${path}.checkpoints`,
      readForecastCheckpoint,
    ),
  }
}

function readForecastStep(value: unknown, path: string): ForecastStep {
  const record = asRecord(value, path)
  const offsetHours = readNumber(record, 'offset_hours', path)
  if (
    !Number.isInteger(offsetHours) ||
    offsetHours < 0 ||
    offsetHours > MAX_FORECAST_OFFSET_HOURS
  ) {
    throw new ShapeError(
      `${path}.offset_hours`,
      `a whole number of hours from 0 to ${MAX_FORECAST_OFFSET_HOURS}`,
    )
  }
  return {
    offsetHours,
    routes: mapArray(readArray(record, 'routes', path), `${path}.routes`, readForecastRoute),
    recommendation: readRecommendation(record['recommendation'], `${path}.recommendation`),
  }
}

/**
 * Validates and converts the body of `POST /api/routes/forecast-timeline/`. Throws `ShapeError` for a
 * missing or mistyped field, for an offset outside 0 to 48 or one that appears twice. Steps come back
 * sorted by offset.
 */
export function parseForecastTimeline(body: unknown): ForecastTimeline {
  const root = 'response'
  const record = asRecord(body, root)
  const weather = asRecord(record['weather'], `${root}.weather`)

  const steps = mapArray(readArray(record, 'steps', root), `${root}.steps`, readForecastStep)
  if (steps.length === 0) throw new ShapeError(`${root}.steps`, 'at least one step')
  steps.sort((a, b) => a.offsetHours - b.offsetHours)
  steps.forEach((step, index) => {
    if (index > 0 && steps[index - 1]?.offsetHours === step.offsetHours) {
      throw new ShapeError(`${root}.steps`, `each offset only once (${step.offsetHours} repeats)`)
    }
  })

  return {
    loadWeightLb: readNumber(record, 'load_weight_lb', root),
    source: readSource(weather['source'], `${root}.weather.source`),
    travelTimesNote: readString(record, 'travel_times_note', root),
    steps,
  }
}

/**
 * Checks that the timeline has a step for every whole hour from 0, and that every step covers exactly
 * the routes and checkpoints of the analysis it was asked for. Without this, a step could silently be
 * applied to the wrong checkpoint, or the slider could land on an hour with no data. Throws `ShapeError`.
 */
export function checkTimelineMatches(timeline: ForecastTimeline, analysis: TripAnalysis): void {
  // Steps are sorted and unique, so a full range means offset N sits at index N.
  const lastOffset = timeline.steps.at(-1)?.offsetHours
  if (timeline.steps[0]?.offsetHours !== 0 || lastOffset !== timeline.steps.length - 1) {
    throw new ShapeError('response.steps', 'one step for every whole hour from 0')
  }
  for (const step of timeline.steps) {
    const stepPath = `response.steps[offset ${step.offsetHours}]`
    if (step.routes.length !== analysis.routes.length) {
      throw new ShapeError(`${stepPath}.routes`, `${analysis.routes.length} routes`)
    }
    analysis.routes.forEach((route, routeIndex) => {
      const shifted = step.routes[routeIndex]
      const routePath = `${stepPath}.routes[${routeIndex}]`
      if (shifted?.routeId !== route.routeId) {
        throw new ShapeError(`${routePath}.route_id`, `the route "${route.routeId}"`)
      }
      if (shifted.checkpoints.length !== route.checkpoints.length) {
        throw new ShapeError(`${routePath}.checkpoints`, `${route.checkpoints.length} checkpoints`)
      }
      route.checkpoints.forEach((checkpoint, checkpointIndex) => {
        if (shifted.checkpoints[checkpointIndex]?.checkpointId !== checkpoint.checkpointId) {
          throw new ShapeError(
            `${routePath}.checkpoints[${checkpointIndex}].checkpoint_id`,
            `the checkpoint "${checkpoint.checkpointId}"`,
          )
        }
      })
    })
    const { recommendedRouteId } = step.recommendation
    if (
      recommendedRouteId !== null &&
      !analysis.routes.some((r) => r.routeId === recommendedRouteId)
    ) {
      throw new ShapeError(`${stepPath}.recommendation.recommended_route_id`, 'the id of a route')
    }
  }
}

/**
 * Asks the server to re-assess the trip for every departure shift from 0 to 48 hours. One request
 * answers the whole slider, so moving it never waits on the network.
 */
export async function requestForecastTimeline(
  analysis: TripAnalysis,
  signal?: AbortSignal,
): Promise<ForecastTimeline> {
  const body = await apiRequest(TIMELINE_PATH, {
    method: 'POST',
    body: toTimelineRequestBody(analysis),
    signal,
  })
  try {
    const timeline = parseForecastTimeline(body)
    checkTimelineMatches(timeline, analysis)
    return timeline
  } catch (cause) {
    if (cause instanceof ShapeError) {
      throw new ApiError('The server returned forecast data in an unexpected format.', {
        code: 'invalid_response',
        cause,
      })
    }
    throw cause
  }
}
