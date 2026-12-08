/**
 * Test fixtures for `POST /api/routes/forecast-timeline/`, matching the routes and checkpoints of
 * `wireAnalysis('recommended')`.
 *
 * IMPORTANT: like `fixtures.ts`, every value here is SYNTHETIC. It exists to test how the screen reacts
 * to a timeline (the slider moves, the data changes, a step is unavailable). The weather rules themselves
 * are tested in the backend. The real Open-Meteo capture is in `fixtures/forecast_timeline_live.json`.
 * `makeTimeline` runs the real parser, so these fixtures cannot drift from the types.
 */

import { MAX_FORECAST_OFFSET_HOURS, type ForecastTimeline } from '../types/forecast'
import { parseForecastTimeline } from '../services/forecastTimelineService'
import type { RiskKey } from '../types/trip'
import { wireCheckpoint, wireLevel, type CheckpointSpec } from './fixtures'

export type TimelineSpecs = CheckpointSpec[][]

export interface OffsetPlan {
  /** One list of checkpoint levels per route, in route order. */
  specs: TimelineSpecs
  /** Index (0 based) of the recommended route, or null when nothing is recommended. */
  recommended: number | null
}

const BASE: OffsetPlan = {
  specs: [
    ['low', 'moderate', 'no_travel', 'low'],
    ['low', 'low', 'moderate', 'low'],
    ['low', 'high', 'low', 'low'],
  ],
  recommended: 1,
}

/**
 * What each departure shift looks like in the synthetic timeline:
 * 0 to 5 h: as planned; 6 to 23 h: Route 1 clears and becomes the best; 24 to 47 h: every route is
 * closed (No Travel); 48 h: no forecast is available at all.
 */
export function planAt(offset: number): OffsetPlan {
  if (offset < 6) return BASE
  if (offset < 24) {
    return {
      specs: [
        ['low', 'low', 'low', 'low'],
        ['low', 'high', 'high', 'low'],
        ['low', 'high', 'low', 'low'],
      ],
      recommended: 0,
    }
  }
  if (offset < MAX_FORECAST_OFFSET_HOURS) {
    return {
      specs: [0, 1, 2].map(() => ['low', 'no_travel', 'low', 'low'] as CheckpointSpec[]),
      recommended: null,
    }
  }
  return {
    specs: [0, 1, 2].map(() => ['unavailable', 'unavailable', 'unavailable', 'unavailable']),
    recommended: null,
  }
}

const HOUR_MS = 3_600_000

function shifted(iso: string | null, hours: number): string | null {
  if (iso === null) return null
  return new Date(Date.parse(iso) + hours * HOUR_MS).toISOString().replace('.000Z', 'Z')
}

function summaryFor(specs: CheckpointSpec[], durationSeconds: number) {
  const miles: Record<RiskKey, number> = { low: 0, moderate: 0, high: 0, severe: 0, no_travel: 0 }
  let unknown = 0
  let scoreSum = 0
  let assessed = 0
  let highest: RiskKey | null = null
  for (const spec of specs) {
    if (spec === 'unavailable') {
      unknown += 25
      continue
    }
    miles[spec] += 25
    assessed += 25
    scoreSum += wireLevel(spec).score * 25
    if (highest === null || wireLevel(spec).score > wireLevel(highest).score) highest = spec
  }
  return {
    route_id: 'ignored-by-the-ui',
    total_distance_miles: 100,
    duration_seconds: durationSeconds,
    low_miles: miles.low,
    moderate_miles: miles.moderate,
    high_miles: miles.high,
    severe_miles: miles.severe,
    no_travel_miles: miles.no_travel,
    unknown_miles: unknown,
    assessed_miles: assessed,
    average_risk: assessed === 0 ? null : scoreSum / assessed,
    highest_level: highest === null ? null : wireLevel(highest),
    weather_complete: unknown === 0,
    contains_no_travel: miles.no_travel > 0,
  }
}

function verdictFor(specs: CheckpointSpec[], isRecommended: boolean, offset: number) {
  if (specs.every((spec) => spec === 'unavailable')) {
    return {
      status: 'not_assessed',
      rank: null,
      reason: 'Not assessed: no weather forecast is available along this route.',
    }
  }
  if (specs.includes('no_travel')) {
    return {
      status: 'unsafe',
      rank: null,
      reason: 'Unavailable: 25.0 miles are rated No Travel.',
    }
  }
  return isRecommended
    ? { status: 'recommended', rank: 1, reason: `Recommended when leaving ${offset} h later.` }
    : { status: 'alternative', rank: 2, reason: `Alternative when leaving ${offset} h later.` }
}

function recommendationFor(plan: OffsetPlan, offset: number) {
  if (plan.recommended !== null) {
    const number = plan.recommended + 1
    return {
      status: 'recommended',
      recommended_route_id: `route-${number}`,
      message: `Route ${number} is recommended when leaving ${offset} h later.`,
      deciding_factor: 'it carries the least risk',
      caveats: [],
    }
  }
  const unavailable = plan.specs.every((specs) => specs.every((spec) => spec === 'unavailable'))
  return unavailable
    ? {
        status: 'weather_unavailable',
        recommended_route_id: null,
        message: `No route can be recommended when leaving ${offset} h later: no forecast is available.`,
        deciding_factor: null,
        caveats: [],
      }
    : {
        status: 'no_safe_route',
        recommended_route_id: null,
        message: `No safe route when leaving ${offset} h later: every route has a No Travel stretch.`,
        deciding_factor: null,
        caveats: [],
      }
}

const DURATIONS = [18000, 19400, 21900]

function wireStep(offset: number) {
  const plan = planAt(offset)
  return {
    offset_hours: offset,
    routes: plan.specs.map((specs, routeIndex) => ({
      route_id: `route-${routeIndex + 1}`,
      arrival_time: shifted('2026-12-08T19:10:00Z', offset),
      risk_summary: summaryFor(specs, DURATIONS[routeIndex] ?? 18000),
      verdict: verdictFor(specs, plan.recommended === routeIndex, offset),
      checkpoints: specs.map((spec, index) => {
        const base = wireCheckpoint(routeIndex + 1, index, spec)
        return {
          checkpoint_id: base.checkpoint_id,
          arrival_time: shifted(base.arrival_time, offset),
          weather: {
            ...base.weather,
            forecast_time: shifted(base.weather.forecast_time, offset),
          },
          risk: base.risk,
        }
      }),
    })),
    recommendation: recommendationFor(plan, offset),
  }
}

export const NOTE =
  'Routes and travel times are those of the original departure; only the weather moves. Traffic at another hour could change how long each route takes, and that is not modelled.'

/** A timeline in the backend's wire format. By default it has every whole hour from 0 to 48. */
export function wireTimeline(offsets: number[] = defaultOffsets()) {
  return {
    load_weight_lb: 35000,
    weather: {
      source: { name: 'Open-Meteo', url: 'https://open-meteo.com/', license: 'CC BY 4.0' },
    },
    travel_times_note: NOTE,
    steps: offsets.map(wireStep),
  }
}

export function defaultOffsets(): number[] {
  return Array.from({ length: MAX_FORECAST_OFFSET_HOURS + 1 }, (_, hour) => hour)
}

export function makeTimeline(offsets?: number[]): ForecastTimeline {
  return parseForecastTimeline(wireTimeline(offsets))
}
