import {
  HAZARDS,
  RISK_KEYS,
  type Checkpoint,
  type CheckpointRisk,
  type CheckpointWeather,
  type HazardAssessment,
  type Place,
  type Recommendation,
  type RiskLevel,
  type RiskScale,
  type RiskScales,
  type RoutePlan,
  type RouteRiskSummary,
  type RouteVerdict,
  type TripAnalysis,
  type TripRequest,
  type WeatherSource,
} from '../types/trip'
import { ApiError, apiRequest } from './apiClient'
import {
  ShapeError,
  asRecord,
  mapArray,
  readArray,
  readBoolean,
  readNullableNumber,
  readNullableOneOf,
  readNullableString,
  readNumber,
  readOneOf,
  readString,
  type JsonRecord,
} from './parse'

const ANALYSIS_PATH = '/api/routes/recommend/'

// --- Reading the response --------------------------------------------------------------------------

function readStringList(record: JsonRecord, key: string, path: string): string[] {
  return mapArray(readArray(record, key, path), `${path}.${key}`, (item, itemPath) => {
    if (typeof item !== 'string') throw new ShapeError(itemPath, 'a string')
    return item
  })
}

function readRiskLevel(value: unknown, path: string): RiskLevel {
  const record = asRecord(value, path)
  const score = readNumber(record, 'score', path)
  if (!Number.isInteger(score) || score < 1 || score > RISK_KEYS.length) {
    throw new ShapeError(`${path}.score`, `an integer from 1 to ${RISK_KEYS.length}`)
  }
  return {
    key: readOneOf(record, 'key', RISK_KEYS, path),
    label: readString(record, 'label', path),
    score,
  }
}

function readNullableRiskLevel(record: JsonRecord, key: string, path: string): RiskLevel | null {
  const value = record[key]
  return value === null || value === undefined ? null : readRiskLevel(value, `${path}.${key}`)
}

function readHazard(value: unknown, path: string): HazardAssessment {
  const record = asRecord(value, path)
  const rule = record['load_rule']
  let loadRule: HazardAssessment['loadRule'] = null
  if (rule !== null && rule !== undefined) {
    const ruleRecord = asRecord(rule, `${path}.load_rule`)
    loadRule = {
      id: readString(ruleRecord, 'id', `${path}.load_rule`),
      description: readString(ruleRecord, 'description', `${path}.load_rule`),
    }
  }
  return {
    hazard: readOneOf(record, 'hazard', HAZARDS, path),
    value: readNumber(record, 'value', path),
    unit: readString(record, 'unit', path),
    level: readRiskLevel(record['level'], `${path}.level`),
    weatherLevel: readRiskLevel(record['weather_level'], `${path}.weather_level`),
    loadRule,
  }
}

export function readCheckpointRisk(value: unknown, path: string): CheckpointRisk {
  const record = asRecord(value, path)
  return {
    assessed: readBoolean(record, 'assessed', path),
    level: readNullableRiskLevel(record, 'level', path),
    hazards: mapArray(readArray(record, 'hazards', path), `${path}.hazards`, readHazard),
    governingHazards: mapArray(
      readArray(record, 'governing_hazards', path),
      `${path}.governing_hazards`,
      (item, itemPath) => {
        const hazard = HAZARDS.find((candidate) => candidate === item)
        if (hazard === undefined) throw new ShapeError(itemPath, `one of ${HAZARDS.join(', ')}`)
        return hazard
      },
    ),
    explanation: readString(record, 'explanation', path),
    representedFromMiles: readNullableNumber(record, 'represented_from_miles', path),
    representedToMiles: readNullableNumber(record, 'represented_to_miles', path),
  }
}

export function readCheckpointWeather(value: unknown, path: string): CheckpointWeather {
  const record = asRecord(value, path)
  return {
    status: readOneOf(record, 'status', ['available', 'unavailable'], path),
    forecastTime: readNullableString(record, 'forecast_time', path),
    windMph: readNullableNumber(record, 'wind_mph', path),
    rainInchesPerHour: readNullableNumber(record, 'rain_inches_per_hour', path),
    snowInchesPerHour: readNullableNumber(record, 'snow_inches_per_hour', path),
    unavailableReason: readNullableOneOf(
      record,
      'unavailable_reason',
      ['beyond_forecast_horizon', 'before_forecast_window', 'missing_data'],
      path,
    ),
  }
}

function readCheckpoint(value: unknown, path: string): Checkpoint {
  const record = asRecord(value, path)
  return {
    checkpointId: readString(record, 'checkpoint_id', path),
    routeId: readString(record, 'route_id', path),
    latitude: readNumber(record, 'latitude', path),
    longitude: readNumber(record, 'longitude', path),
    distanceFromOriginMiles: readNumber(record, 'distance_from_origin_miles', path),
    distanceToNextMiles: readNullableNumber(record, 'distance_to_next_miles', path),
    arrivalTime: readString(record, 'arrival_time', path),
    weather: readCheckpointWeather(record['weather'], `${path}.weather`),
    risk: readCheckpointRisk(record['risk'], `${path}.risk`),
  }
}

export function readRiskSummary(value: unknown, path: string): RouteRiskSummary {
  const record = asRecord(value, path)
  return {
    totalDistanceMiles: readNumber(record, 'total_distance_miles', path),
    durationSeconds: readNumber(record, 'duration_seconds', path),
    lowMiles: readNumber(record, 'low_miles', path),
    moderateMiles: readNumber(record, 'moderate_miles', path),
    highMiles: readNumber(record, 'high_miles', path),
    severeMiles: readNumber(record, 'severe_miles', path),
    noTravelMiles: readNumber(record, 'no_travel_miles', path),
    unknownMiles: readNumber(record, 'unknown_miles', path),
    assessedMiles: readNumber(record, 'assessed_miles', path),
    averageRisk: readNullableNumber(record, 'average_risk', path),
    highestLevel: readNullableRiskLevel(record, 'highest_level', path),
    weatherComplete: readBoolean(record, 'weather_complete', path),
    containsNoTravel: readBoolean(record, 'contains_no_travel', path),
  }
}

export function readVerdict(value: unknown, path: string): RouteVerdict {
  const record = asRecord(value, path)
  return {
    status: readOneOf(
      record,
      'status',
      ['recommended', 'alternative', 'unsafe', 'not_assessed'],
      path,
    ),
    rank: readNullableNumber(record, 'rank', path),
    reason: readString(record, 'reason', path),
  }
}

function readRoute(value: unknown, path: string): RoutePlan {
  const record = asRecord(value, path)
  return {
    routeId: readString(record, 'route_id', path),
    name: readString(record, 'name', path),
    summary: readNullableString(record, 'summary', path),
    distanceMiles: readNumber(record, 'distance_miles', path),
    durationSeconds: readNumber(record, 'duration_seconds', path),
    arrivalTime: readString(record, 'arrival_time', path),
    encodedPolyline: readString(record, 'encoded_polyline', path),
    checkpoints: mapArray(
      readArray(record, 'checkpoints', path),
      `${path}.checkpoints`,
      readCheckpoint,
    ),
    riskSummary: readRiskSummary(record['risk_summary'], `${path}.risk_summary`),
    verdict: readVerdict(record['verdict'], `${path}.verdict`),
  }
}

function readPlace(value: unknown, path: string): Place {
  const record = asRecord(value, path)
  return {
    query: readString(record, 'query', path),
    formattedAddress: readString(record, 'formatted_address', path),
    latitude: readNumber(record, 'latitude', path),
    longitude: readNumber(record, 'longitude', path),
    partialMatch: readBoolean(record, 'partial_match', path),
  }
}

export function readSource(value: unknown, path: string): WeatherSource {
  const record = asRecord(value, path)
  return {
    name: readString(record, 'name', path),
    url: readString(record, 'url', path),
    license: readString(record, 'license', path),
  }
}

export function readRecommendation(value: unknown, path: string): Recommendation {
  const record = asRecord(value, path)
  return {
    status: readOneOf(
      record,
      'status',
      ['recommended', 'no_safe_route', 'weather_unavailable'],
      path,
    ),
    recommendedRouteId: readNullableString(record, 'recommended_route_id', path),
    message: readString(record, 'message', path),
    decidingFactor: readNullableString(record, 'deciding_factor', path),
    caveats: readStringList(record, 'caveats', path),
  }
}

function readRiskScale(value: unknown, path: string): RiskScale {
  const record = asRecord(value, path)
  const ranges = asRecord(record['ranges'], `${path}.ranges`)
  return {
    unit: readString(record, 'unit', path),
    ranges: {
      low: readString(ranges, 'low', `${path}.ranges`),
      moderate: readString(ranges, 'moderate', `${path}.ranges`),
      high: readString(ranges, 'high', `${path}.ranges`),
      severe: readString(ranges, 'severe', `${path}.ranges`),
      no_travel: readString(ranges, 'no_travel', `${path}.ranges`),
    },
  }
}

function readRiskScales(value: unknown, path: string): RiskScales {
  const record = asRecord(value, path)
  return {
    wind: readRiskScale(record['wind'], `${path}.wind`),
    rain: readRiskScale(record['rain'], `${path}.rain`),
    snow: readRiskScale(record['snow'], `${path}.snow`),
  }
}

/**
 * Validates and converts the body of `POST /api/routes/recommend/`. Throws `ShapeError` when any
 * field the UI relies on is missing or has the wrong type, or when the recommendation names a route
 * that is not in the response.
 */
export function parseTripAnalysis(body: unknown): TripAnalysis {
  const root = 'response'
  const record = asRecord(body, root)
  const weather = asRecord(record['weather'], `${root}.weather`)

  const analysis: TripAnalysis = {
    origin: readPlace(record['origin'], `${root}.origin`),
    destination: readPlace(record['destination'], `${root}.destination`),
    departureTime: readString(record, 'departure_time', root),
    checkpointIntervalMiles: readNumber(record, 'checkpoint_interval_miles', root),
    loadWeightLb: readNumber(record, 'load_weight_lb', root),
    notices: readStringList(record, 'notices', root),
    routes: mapArray(readArray(record, 'routes', root), `${root}.routes`, readRoute),
    weather: {
      source: readSource(weather['source'], `${root}.weather.source`),
      availableCount: readNumber(weather, 'available_count', `${root}.weather`),
      unavailableCount: readNumber(weather, 'unavailable_count', `${root}.weather`),
    },
    recommendation: readRecommendation(record['recommendation'], `${root}.recommendation`),
    riskScales: readRiskScales(record['risk_scales'], `${root}.risk_scales`),
  }

  if (analysis.routes.length === 0) throw new ShapeError(`${root}.routes`, 'at least one route')
  const { recommendedRouteId } = analysis.recommendation
  if (
    recommendedRouteId !== null &&
    !analysis.routes.some((r) => r.routeId === recommendedRouteId)
  ) {
    throw new ShapeError(
      `${root}.recommendation.recommended_route_id`,
      'the id of a returned route',
    )
  }
  return analysis
}

// --- Request -----------------------------------------------------------------------------------------

export function toRequestBody(request: TripRequest): Record<string, unknown> {
  return {
    origin: request.origin,
    destination: request.destination,
    departure_time: request.departureTime,
    checkpoint_interval_miles: request.checkpointIntervalMiles,
    load_weight_lb: request.loadWeightLb,
  }
}

/** Plans the trip, scores the weather risk and gets the recommendation, all on the server. */
export async function requestTripAnalysis(
  request: TripRequest,
  signal?: AbortSignal,
): Promise<TripAnalysis> {
  const body = await apiRequest(ANALYSIS_PATH, {
    method: 'POST',
    body: toRequestBody(request),
    signal,
  })
  try {
    return parseTripAnalysis(body)
  } catch (cause) {
    if (cause instanceof ShapeError) {
      throw new ApiError('The server returned trip data in an unexpected format.', {
        code: 'invalid_response',
        cause,
      })
    }
    throw cause
  }
}
