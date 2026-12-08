import { describe, expect, it, vi } from 'vitest'
import { wireAnalysis } from '../test/fixtures'
import type { TripRequest } from '../types/trip'
import { ApiError } from './apiClient'
import { ShapeError } from './parse'
import { parseTripAnalysis, requestTripAnalysis, toRequestBody } from './tripAnalysisService'

const REQUEST: TripRequest = {
  origin: 'Chicago, IL',
  destination: 'Denver, CO',
  departureTime: '2026-12-08T15:00:00.000Z',
  loadWeightLb: 35000,
  checkpointIntervalMiles: 25,
}

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

type Path = ReadonlyArray<string | number>

/**
 * A deep copy of the wire fixture with one value changed (or removed, when `value` is undefined), so each
 * test breaks the response in exactly one place.
 */
function wireWith(path: Path, value: unknown): unknown {
  const copy: unknown = structuredClone(wireAnalysis())
  let node = copy as Record<string | number, unknown>
  for (const key of path.slice(0, -1)) node = node[key] as Record<string | number, unknown>
  const last = path[path.length - 1]
  if (last === undefined) throw new Error('wireWith needs a path')
  if (value === undefined) delete node[last]
  else node[last] = value
  return copy
}

describe('parseTripAnalysis', () => {
  it('converts the wire format into the typed trip model', () => {
    const analysis = parseTripAnalysis(wireAnalysis())

    expect(analysis.routes.map((r) => r.routeId)).toEqual(['route-1', 'route-2', 'route-3'])
    expect(analysis.origin).toEqual({
      query: 'Chicago, IL',
      formattedAddress: 'Chicago, IL, USA',
      latitude: 41.8781,
      longitude: -87.6298,
      partialMatch: false,
    })
    const [first] = analysis.routes[1]?.checkpoints ?? []
    expect(first).toMatchObject({
      checkpointId: 'route-2-cp-1',
      distanceFromOriginMiles: 25,
      distanceToNextMiles: 25,
      weather: { status: 'available', windMph: 8.4 },
      risk: { assessed: true, level: { key: 'low', label: 'Low', score: 1 } },
    })
    expect(analysis.routes[1]?.riskSummary).toMatchObject({
      lowMiles: 75,
      moderateMiles: 25,
      averageRisk: 1.25,
    })
    expect(analysis.recommendation).toMatchObject({
      status: 'recommended',
      recommendedRouteId: 'route-2',
    })
  })

  it('reads the weather bands behind each hazard for the heatmap legend', () => {
    const { riskScales } = parseTripAnalysis(wireAnalysis())

    expect(riskScales.wind.unit).toBe('mph')
    expect(riskScales.wind.ranges.high).toBe('35 to 44 mph')
    expect(riskScales.rain.ranges.no_travel).toBe('over 1.00 in/h')
    expect(riskScales.snow.ranges.low).toBe('under 0.5 in/h')
  })

  it('keeps the last checkpoint distance-to-next as null', () => {
    const route = parseTripAnalysis(wireAnalysis()).routes[0]

    expect(route?.checkpoints.at(-1)?.distanceToNextMiles).toBeNull()
  })

  it('keeps an unavailable forecast unavailable, with null values and a reason', () => {
    const route = parseTripAnalysis(wireAnalysis('weather_unavailable')).routes[0]
    const checkpoint = route?.checkpoints[0]

    expect(checkpoint?.weather).toEqual({
      status: 'unavailable',
      forecastTime: null,
      windMph: null,
      rainInchesPerHour: null,
      snowInchesPerHour: null,
      unavailableReason: 'beyond_forecast_horizon',
    })
    expect(checkpoint?.risk).toMatchObject({ assessed: false, level: null, hazards: [] })
    expect(route?.riskSummary).toMatchObject({
      unknownMiles: 100,
      averageRisk: null,
      highestLevel: null,
    })
  })

  it('accepts a recommendation with no route when nothing can be recommended', () => {
    const analysis = parseTripAnalysis(wireAnalysis('no_safe_route'))

    expect(analysis.recommendation).toMatchObject({
      status: 'no_safe_route',
      recommendedRouteId: null,
    })
  })

  it('reads a load rule that raised a hazard', () => {
    const rule = {
      id: 'wind_35_44_over_40000_lb',
      description: 'wind of 35 to 44 mph is Severe for a load over 40,000 lb',
    }
    const wire = wireWith(['routes', 1, 'checkpoints', 0, 'risk', 'hazards', 0, 'load_rule'], rule)

    const parsed = parseTripAnalysis(wire).routes[1]?.checkpoints[0]?.risk.hazards[0]

    expect(parsed?.loadRule?.id).toBe('wind_35_44_over_40000_lb')
    expect(parsed?.loadRule?.description).toContain('Severe')
  })

  it.each([
    ['a body that is not an object', null],
    ['an array', []],
    ['no routes', { ...wireAnalysis(), routes: [] }],
    ['a missing recommendation', { ...wireAnalysis(), recommendation: undefined }],
  ])('rejects %s', (_name, body) => {
    expect(() => parseTripAnalysis(body)).toThrow(ShapeError)
  })

  it.each<[string, Path, unknown]>([
    ['a non-numeric distance', ['routes', 0, 'distance_miles'], 'far'],
    ['a missing checkpoint weather block', ['routes', 0, 'checkpoints', 0, 'weather'], undefined],
    ['an unknown risk key', ['routes', 0, 'checkpoints', 0, 'risk', 'level', 'key'], 'extreme'],
    ['a risk score outside 1 to 5', ['routes', 0, 'checkpoints', 0, 'risk', 'level', 'score'], 9],
    ['an unknown verdict status', ['routes', 0, 'verdict', 'status'], 'maybe'],
    ['an unknown hazard', ['routes', 0, 'checkpoints', 0, 'risk', 'governing_hazards'], ['hail']],
    ['a non-finite number', ['routes', 0, 'risk_summary', 'low_miles'], Number.NaN],
    [
      'a recommended route that does not exist',
      ['recommendation', 'recommended_route_id'],
      'route-9',
    ],
    ['a non-string notice', ['notices'], [4]],
    ['missing risk scales', ['risk_scales'], undefined],
    ['a missing hazard scale', ['risk_scales', 'snow'], undefined],
    ['a scale band that is not text', ['risk_scales', 'wind', 'ranges', 'severe'], 45],
    ['a scale with no bands', ['risk_scales', 'rain', 'ranges'], undefined],
  ])('rejects %s', (_name, path, value) => {
    expect(() => parseTripAnalysis(wireWith(path, value))).toThrow(ShapeError)
  })

  it('names the offending field in the error', () => {
    const wire = wireWith(['routes', 2, 'risk_summary', 'severe_miles'], 'lots')

    expect(() => parseTripAnalysis(wire)).toThrow('response.routes[2].risk_summary.severe_miles')
  })
})

describe('toRequestBody', () => {
  it('uses the backend field names', () => {
    expect(toRequestBody(REQUEST)).toEqual({
      origin: 'Chicago, IL',
      destination: 'Denver, CO',
      departure_time: '2026-12-08T15:00:00.000Z',
      checkpoint_interval_miles: 25,
      load_weight_lb: 35000,
    })
  })
})

describe('requestTripAnalysis', () => {
  it('posts the trip and returns the parsed analysis', async () => {
    const fetchMock = stubFetch(wireAnalysis())

    const analysis = await requestTripAnalysis(REQUEST)

    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('http://api.test/api/routes/recommend/')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(typeof init?.body === 'string' ? init.body : '')).toMatchObject({
      load_weight_lb: 35000,
      checkpoint_interval_miles: 25,
    })
    expect(analysis.recommendation.recommendedRouteId).toBe('route-2')
  })

  it('turns a malformed answer into an invalid_response error, not a crash later', async () => {
    stubFetch({ routes: 'nope' })

    const error = await requestTripAnalysis(REQUEST).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'invalid_response' })
    expect((error as ApiError).cause).toBeInstanceOf(ShapeError)
  })

  it('passes the backend error code and message through', async () => {
    stubFetch(
      {
        error: {
          code: 'location_not_found',
          message: 'No location could be found for the destination.',
        },
      },
      422,
    )

    const error = await requestTripAnalysis(REQUEST).catch((e: unknown) => e)

    expect(error).toMatchObject({ code: 'location_not_found', status: 422 })
    expect((error as ApiError).message).toContain('destination')
  })

  it('forwards the abort signal', async () => {
    const fetchMock = stubFetch(wireAnalysis())
    const controller = new AbortController()

    await requestTripAnalysis(REQUEST, controller.signal)

    expect(fetchMock.mock.calls[0]?.[1]?.signal).toBe(controller.signal)
  })
})
