/**
 * Test fixtures: a `POST /api/routes/recommend/` response in the backend's wire format.
 *
 * IMPORTANT: every value here is SYNTHETIC test data written to match the documented response shape
 * (README "API"). None of it was captured from Google or Open-Meteo, and none of it is used by the app.
 * `makeAnalysis` runs the real parser over the wire data, so fixtures cannot drift from the types.
 */

import { parseTripAnalysis } from '../services/tripAnalysisService'
import type { RiskKey, TripAnalysis } from '../types/trip'

export type Scenario = 'recommended' | 'no_safe_route' | 'weather_unavailable'

const LEVELS: Record<RiskKey, { label: string; score: number }> = {
  low: { label: 'Low', score: 1 },
  moderate: { label: 'Moderate', score: 2 },
  high: { label: 'High', score: 3 },
  severe: { label: 'Severe', score: 4 },
  no_travel: { label: 'No Travel', score: 5 },
}

export function wireLevel(key: RiskKey) {
  return { key, ...LEVELS[key] }
}

export type CheckpointSpec = RiskKey | 'unavailable'

export function wireCheckpoint(routeNumber: number, index: number, spec: CheckpointSpec) {
  const distance = (index + 1) * 25
  const last = index === 3
  const assessed = spec !== 'unavailable'
  const level = assessed ? spec : 'low'
  const windMph = { low: 8.4, moderate: 30, high: 40, severe: 47, no_travel: 62 }[level]
  return {
    checkpoint_id: `route-${routeNumber}-cp-${index + 1}`,
    route_id: `route-${routeNumber}`,
    latitude: 41.8 - index * 0.5 - routeNumber * 0.01,
    longitude: -87.6 - index * 1.2 - routeNumber * 0.3,
    distance_from_origin_miles: distance,
    distance_to_next_miles: last ? null : 25,
    arrival_time: `2026-12-08T${String(15 + index).padStart(2, '0')}:10:00Z`,
    weather: assessed
      ? {
          status: 'available',
          forecast_time: `2026-12-08T${String(15 + index).padStart(2, '0')}:00:00Z`,
          wind_mph: windMph,
          rain_inches_per_hour: 0.02,
          snow_inches_per_hour: 0,
          unavailable_reason: null,
        }
      : {
          status: 'unavailable',
          forecast_time: null,
          wind_mph: null,
          rain_inches_per_hour: null,
          snow_inches_per_hour: null,
          unavailable_reason: 'beyond_forecast_horizon',
        },
    risk: assessed
      ? {
          assessed: true,
          level: wireLevel(level),
          governing_hazards: ['wind'],
          hazards: [
            {
              hazard: 'wind',
              value: windMph,
              unit: 'mph',
              level: wireLevel(level),
              weather_level: wireLevel(level),
              load_rule: null,
            },
            {
              hazard: 'rain',
              value: 0.02,
              unit: 'in/h',
              level: wireLevel('low'),
              weather_level: wireLevel('low'),
              load_rule: null,
            },
            {
              hazard: 'snow',
              value: 0,
              unit: 'in/h',
              level: wireLevel('low'),
              weather_level: wireLevel('low'),
              load_rule: null,
            },
          ],
          explanation: `${LEVELS[level].label} risk: wind ${windMph} mph.`,
          represented_from_miles: index === 0 ? 0 : distance - 12.5,
          represented_to_miles: last ? distance : distance + 12.5,
        }
      : {
          assessed: false,
          level: null,
          governing_hazards: [],
          hazards: [],
          explanation:
            'Risk not assessed: no weather forecast is available for this checkpoint (its arrival time is beyond the forecast range).',
          represented_from_miles: distance - 12.5,
          represented_to_miles: last ? distance : distance + 12.5,
        },
  }
}

export interface SummarySpec {
  low?: number
  moderate?: number
  high?: number
  severe?: number
  noTravel?: number
  unknown?: number
  average?: number | null
  highest?: RiskKey | null
}

export function wireSummary(durationSeconds: number, spec: SummarySpec) {
  const { low = 0, moderate = 0, high = 0, severe = 0, noTravel = 0, unknown = 0 } = spec
  return {
    route_id: 'ignored-by-the-ui',
    total_distance_miles: 100,
    duration_seconds: durationSeconds,
    low_miles: low,
    moderate_miles: moderate,
    high_miles: high,
    severe_miles: severe,
    no_travel_miles: noTravel,
    unknown_miles: unknown,
    assessed_miles: 100 - unknown,
    average_risk: spec.average ?? null,
    highest_level: spec.highest ? wireLevel(spec.highest) : null,
    weather_complete: unknown === 0,
    contains_no_travel: noTravel > 0,
  }
}

function wireRoute(
  number: number,
  specs: CheckpointSpec[],
  summary: SummarySpec,
  verdict: { status: string; rank: number | null; reason: string },
  durationSeconds: number,
) {
  return {
    route_id: `route-${number}`,
    name: `Route ${number}`,
    summary: `via I-${70 + number} W`,
    labels: [],
    distance_miles: 100,
    duration_seconds: durationSeconds,
    arrival_time: '2026-12-08T19:10:00Z',
    eta_method: 'steps',
    encoded_polyline: '_p~iF~ps|U_ulLnnqC_mqNvxq`@',
    legs: [],
    checkpoints: specs.map((spec, index) => wireCheckpoint(number, index, spec)),
    risk_summary: wireSummary(durationSeconds, summary),
    verdict,
  }
}

export const RISK_SCALES = {
  wind: {
    unit: 'mph',
    ranges: {
      low: 'under 25 mph',
      moderate: '25 to 34 mph',
      high: '35 to 44 mph',
      severe: '45 to 54 mph',
      no_travel: '55 mph or more',
    },
  },
  rain: {
    unit: 'in/h',
    ranges: {
      low: 'under 0.10 in/h',
      moderate: '0.10 to under 0.25 in/h',
      high: '0.25 to under 0.50 in/h',
      severe: '0.50 to 1.00 in/h',
      no_travel: 'over 1.00 in/h',
    },
  },
  snow: {
    unit: 'in/h',
    ranges: {
      low: 'under 0.5 in/h',
      moderate: '0.5 to under 1.0 in/h',
      high: '1.0 to under 2.0 in/h',
      severe: '2.0 to 3.0 in/h',
      no_travel: 'over 3.0 in/h',
    },
  },
}

const PLACE = (query: string, address: string, latitude: number, longitude: number) => ({
  query,
  formatted_address: address,
  latitude,
  longitude,
  partial_match: false,
})

export function wireAnalysis(scenario: Scenario = 'recommended') {
  const common = {
    origin: PLACE('Chicago, IL', 'Chicago, IL, USA', 41.8781, -87.6298),
    destination: PLACE('Denver, CO', 'Denver, CO, USA', 39.7392, -104.9903),
    departure_time: '2026-12-08T15:00:00Z',
    checkpoint_interval_miles: 25,
    requested_route_count: 3,
    returned_route_count: 3,
    notices: [],
    load_weight_lb: 35000,
    risk_scales: RISK_SCALES,
  }
  const source = { name: 'Open-Meteo', url: 'https://open-meteo.com/', license: 'CC BY 4.0' }

  if (scenario === 'no_safe_route') {
    const closed = (n: number, seconds: number) =>
      wireRoute(
        n,
        ['low', 'no_travel', 'low', 'low'],
        { low: 75, noTravel: 25, average: 1.5, highest: 'no_travel' },
        { status: 'unsafe', rank: null, reason: 'Unavailable: 25.0 miles are rated No Travel.' },
        seconds,
      )
    return {
      ...common,
      routes: [closed(1, 18000), closed(2, 19400), closed(3, 21900)],
      weather: { source, available_count: 12, unavailable_count: 0 },
      recommendation: {
        status: 'no_safe_route',
        recommended_route_id: null,
        message:
          'No safe route: every route has at least one stretch rated No Travel, so none can be recommended. Do not dispatch on any of these routes at this departure time.',
        deciding_factor: null,
        caveats: [],
      },
    }
  }

  if (scenario === 'weather_unavailable') {
    const unknown = (n: number, seconds: number) =>
      wireRoute(
        n,
        ['unavailable', 'unavailable', 'unavailable', 'unavailable'],
        { unknown: 100 },
        {
          status: 'not_assessed',
          rank: null,
          reason: 'Not assessed: no weather forecast is available along this route.',
        },
        seconds,
      )
    return {
      ...common,
      routes: [unknown(1, 18000), unknown(2, 19400), unknown(3, 21900)],
      weather: { source, available_count: 0, unavailable_count: 12 },
      recommendation: {
        status: 'weather_unavailable',
        recommended_route_id: null,
        message:
          'No route can be recommended. No weather forecast is available along Route 1, Route 2 and Route 3, so their risk cannot be assessed.',
        deciding_factor: null,
        caveats: [],
      },
    }
  }

  return {
    ...common,
    routes: [
      wireRoute(
        1,
        ['low', 'moderate', 'no_travel', 'low'],
        { low: 50, moderate: 25, noTravel: 25, average: 2.0, highest: 'no_travel' },
        { status: 'unsafe', rank: null, reason: 'Unavailable: 25.0 miles are rated No Travel.' },
        18000,
      ),
      wireRoute(
        2,
        ['low', 'low', 'moderate', 'low'],
        { low: 75, moderate: 25, average: 1.25, highest: 'moderate' },
        {
          status: 'recommended',
          rank: 1,
          reason:
            'Recommended: it has the fewest Severe-risk miles (0.0 miles against 0.0 miles on Route 3).',
        },
        19400,
      ),
      wireRoute(
        3,
        ['low', 'high', 'low', 'low'],
        { low: 75, high: 25, average: 1.5, highest: 'high' },
        {
          status: 'alternative',
          rank: 2,
          reason:
            'Same Severe-risk miles as Route 2 but more High-risk miles (25.0 miles against 0.0 miles).',
        },
        21900,
      ),
    ],
    weather: { source, available_count: 12, unavailable_count: 0 },
    recommendation: {
      status: 'recommended',
      recommended_route_id: 'route-2',
      message:
        'Route 2 is recommended: it has the same Severe-risk miles as Route 3 but fewer High-risk miles (0.0 miles against 25.0 miles). Route 1 is unavailable because of No Travel conditions.',
      deciding_factor:
        'it has the same Severe-risk miles as Route 3 but fewer High-risk miles (0.0 miles against 25.0 miles)',
      caveats: [],
    },
  }
}

export function makeAnalysis(scenario: Scenario = 'recommended'): TripAnalysis {
  return parseTripAnalysis(wireAnalysis(scenario))
}

/**
 * What the backend returns when the routing provider offers only one route, for example OpenRouteService
 * on a trip longer than 100 km. The wording is the backend's own for a lone route. ``notices`` are the
 * messages the backend adds (the provider's limits).
 */
export function makeSingleRouteAnalysis(notices: string[]): TripAnalysis {
  const reason = 'it is the only route available'
  const route = wireRoute(
    1,
    ['low', 'moderate', 'low', 'low'],
    { low: 75, moderate: 25, average: 1.25, highest: 'moderate' },
    { status: 'recommended', rank: 1, reason: `Recommended: ${reason}.` },
    19400,
  )
  return parseTripAnalysis({
    ...wireAnalysis('recommended'),
    returned_route_count: 1,
    notices,
    routes: [route],
    weather: {
      source: { name: 'Open-Meteo', url: 'https://open-meteo.com/', license: 'CC BY 4.0' },
      available_count: 4,
      unavailable_count: 0,
    },
    recommendation: {
      status: 'recommended',
      recommended_route_id: 'route-1',
      message: `Route 1 is recommended: ${reason}.`,
      deciding_factor: reason,
      caveats: [],
    },
  })
}
