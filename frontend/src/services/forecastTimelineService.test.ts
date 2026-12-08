import { describe, expect, it, vi } from 'vitest'
import { makeAnalysis } from '../test/fixtures'
import live from '../test/fixtures/forecast_timeline_live.json'
import { defaultOffsets, makeTimeline, wireTimeline } from '../test/timelineFixtures'
import { ApiError } from './apiClient'
import {
  checkTimelineMatches,
  parseForecastTimeline,
  requestForecastTimeline,
  toTimelineRequestBody,
} from './forecastTimelineService'
import { ShapeError } from './parse'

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

describe('toTimelineRequestBody', () => {
  const analysis = makeAnalysis()
  const body = toTimelineRequestBody(analysis) as {
    load_weight_lb: number
    max_offset_hours: number
    routes: {
      route_id: string
      name: string
      duration_seconds: number
      arrival_time: string
      checkpoints: Record<string, unknown>[]
    }[]
  }

  it('asks for the whole 0 to 48 hour range with the trip load', () => {
    expect(body.load_weight_lb).toBe(35000)
    expect(body.max_offset_hours).toBe(48)
  })

  it('sends each route with the timing the analysis already worked out', () => {
    expect(body.routes.map((r) => r.route_id)).toEqual(['route-1', 'route-2', 'route-3'])
    expect(body.routes[1]).toMatchObject({
      name: 'Route 2',
      duration_seconds: 19400,
      arrival_time: '2026-12-08T19:10:00Z',
    })
  })

  it('sends every checkpoint with its position and original arrival, and nothing else', () => {
    const first = body.routes[0]?.checkpoints[0]

    expect(first).toEqual({
      checkpoint_id: 'route-1-cp-1',
      latitude: analysis.routes[0]?.checkpoints[0]?.latitude,
      longitude: analysis.routes[0]?.checkpoints[0]?.longitude,
      distance_from_origin_miles: 25,
      arrival_time: '2026-12-08T15:10:00Z',
    })
  })

  it('does not send the route geometry or the weather again', () => {
    const text = JSON.stringify(body)

    expect(text).not.toContain('encoded_polyline')
    expect(text).not.toContain('wind_mph')
  })
})

describe('parseForecastTimeline', () => {
  it('reads a real Open-Meteo capture', () => {
    // Captured from the running backend on 2026-12-08 with hand-picked Midwest road points (not a Google route).
    const timeline = parseForecastTimeline(live.response)

    expect(timeline.steps.map((s) => s.offsetHours)).toEqual([0, 1, 24])
    expect(timeline.source).toEqual({
      name: 'Open-Meteo',
      url: 'https://open-meteo.com/',
      license: 'CC BY 4.0',
    })
    expect(timeline.travelTimesNote).toMatch(/traffic/i)
    const first = timeline.steps[0]?.routes[0]?.checkpoints[0]
    expect(first?.weather).toMatchObject({ status: 'available', windMph: 7.084 })
    expect(first?.risk.level?.key).toBe('low')
  })

  it('keeps the real capture lined up with the checkpoints that were asked for', () => {
    const timeline = parseForecastTimeline(live.response)

    for (const step of timeline.steps) {
      expect(step.routes.map((r) => r.routeId)).toEqual(live.request.routes.map((r) => r.route_id))
      step.routes.forEach((route, routeIndex) => {
        expect(route.checkpoints.map((c) => c.checkpointId)).toEqual(
          live.request.routes[routeIndex]?.checkpoints.map((c) => c.checkpoint_id),
        )
      })
    }
  })

  it('moves the arrival time by the offset in the real capture', () => {
    const timeline = parseForecastTimeline(live.response)
    const at = (offset: number) =>
      timeline.steps.find((s) => s.offsetHours === offset)?.routes[0]?.checkpoints[0]?.arrivalTime

    expect(Date.parse(at(1) ?? '') - Date.parse(at(0) ?? '')).toBe(3_600_000)
    expect(Date.parse(at(24) ?? '') - Date.parse(at(0) ?? '')).toBe(24 * 3_600_000)
  })

  it('reads every whole hour from 0 to 48', () => {
    const timeline = makeTimeline()

    expect(timeline.steps).toHaveLength(49)
    expect(timeline.steps[48]?.offsetHours).toBe(48)
    expect(timeline.loadWeightLb).toBe(35000)
  })

  it('sorts steps by offset', () => {
    const timeline = parseForecastTimeline(wireTimeline([24, 0, 6]))

    expect(timeline.steps.map((s) => s.offsetHours)).toEqual([0, 6, 24])
  })

  it('keeps an unavailable forecast unavailable', () => {
    const last = makeTimeline().steps[48]?.routes[0]?.checkpoints[0]

    expect(last?.weather).toMatchObject({
      status: 'unavailable',
      windMph: null,
      unavailableReason: 'beyond_forecast_horizon',
    })
    expect(last?.risk).toMatchObject({ assessed: false, level: null })
  })

  it.each([
    ['a body that is not an object', null],
    ['no steps', { ...wireTimeline(), steps: [] }],
    ['a repeated offset', wireTimeline([0, 3, 3])],
    ['an offset above 48', wireTimeline([0, 49])],
    ['a negative offset', wireTimeline([-1, 0])],
    ['a fractional offset', wireTimeline([0.5])],
    ['no travel-time note', { ...wireTimeline([0]), travel_times_note: undefined }],
    ['no weather source', { ...wireTimeline([0]), weather: {} }],
  ])('rejects %s', (_name, body) => {
    expect(() => parseForecastTimeline(body)).toThrow(ShapeError)
  })

  it('names the offending field in the error', () => {
    const wire = structuredClone(wireTimeline([0, 1]))
    const checkpoint = wire.steps[1]?.routes[2]?.checkpoints[3]
    if (checkpoint) (checkpoint.risk as { assessed: unknown }).assessed = 'yes'

    expect(() => parseForecastTimeline(wire)).toThrow(
      'response.steps[1].routes[2].checkpoints[3].risk.assessed',
    )
  })
})

describe('checkTimelineMatches', () => {
  const analysis = makeAnalysis()

  it('accepts a timeline built for the same routes and checkpoints', () => {
    expect(() => checkTimelineMatches(makeTimeline(), analysis)).not.toThrow()
  })

  it.each([
    ['a gap in the hours', [0, 1, 3]],
    ['a timeline that does not start at 0', [1, 2, 3]],
  ])('rejects %s', (_name, offsets) => {
    expect(() =>
      checkTimelineMatches(parseForecastTimeline(wireTimeline(offsets)), analysis),
    ).toThrow(/every whole hour/)
  })

  it('rejects a timeline with a different number of routes', () => {
    const wire = wireTimeline()
    wire.steps[1]?.routes.pop()

    expect(() => checkTimelineMatches(parseForecastTimeline(wire), analysis)).toThrow(/3 routes/)
  })

  it('rejects routes that come back in a different order', () => {
    const wire = wireTimeline()
    wire.steps[0]?.routes.reverse()

    expect(() => checkTimelineMatches(parseForecastTimeline(wire), analysis)).toThrow(
      /the route "route-1"/,
    )
  })

  it('rejects a route with a different number of checkpoints', () => {
    const wire = wireTimeline()
    wire.steps[0]?.routes[0]?.checkpoints.pop()

    expect(() => checkTimelineMatches(parseForecastTimeline(wire), analysis)).toThrow(
      /4 checkpoints/,
    )
  })

  it('rejects a checkpoint that is not the one that was sent', () => {
    const wire = wireTimeline()
    const checkpoint = wire.steps[0]?.routes[1]?.checkpoints[2]
    if (checkpoint) checkpoint.checkpoint_id = 'route-9-cp-9'

    expect(() => checkTimelineMatches(parseForecastTimeline(wire), analysis)).toThrow(
      /the checkpoint "route-2-cp-3"/,
    )
  })

  it('rejects a recommendation for a route that does not exist', () => {
    const wire = wireTimeline()
    const step = wire.steps[0]
    if (step) step.recommendation.recommended_route_id = 'route-9'

    expect(() => checkTimelineMatches(parseForecastTimeline(wire), analysis)).toThrow(/route/)
  })
})

describe('requestForecastTimeline', () => {
  const analysis = makeAnalysis()

  it('posts the trip to the timeline endpoint and returns the parsed steps', async () => {
    const fetchMock = stubFetch(wireTimeline())

    const timeline = await requestForecastTimeline(analysis)

    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('http://api.test/api/routes/forecast-timeline/')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(typeof init?.body === 'string' ? init.body : '')).toMatchObject({
      load_weight_lb: 35000,
      max_offset_hours: 48,
    })
    expect(timeline.steps).toHaveLength(defaultOffsets().length)
  })

  it('turns a malformed answer into an invalid_response error', async () => {
    stubFetch({ steps: 'nope' })

    const error = await requestForecastTimeline(analysis).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'invalid_response' })
    expect((error as ApiError).cause).toBeInstanceOf(ShapeError)
  })

  it('refuses a timeline that does not match the trip on screen', async () => {
    const wire = wireTimeline()
    wire.steps[0]?.routes.pop()
    stubFetch(wire)

    const error = await requestForecastTimeline(analysis).catch((e: unknown) => e)

    expect(error).toMatchObject({ code: 'invalid_response' })
  })

  it('passes the backend error code and message through', async () => {
    stubFetch(
      {
        error: {
          code: 'validation_error',
          message: 'At most 300 checkpoints are allowed. Choose a longer checkpoint interval.',
        },
      },
      400,
    )

    const error = await requestForecastTimeline(analysis).catch((e: unknown) => e)

    expect(error).toMatchObject({ code: 'validation_error', status: 400 })
    expect((error as ApiError).message).toContain('longer checkpoint interval')
  })

  it('forwards the abort signal', async () => {
    const fetchMock = stubFetch(wireTimeline())
    const controller = new AbortController()

    await requestForecastTimeline(analysis, controller.signal)

    expect(fetchMock.mock.calls[0]?.[1]?.signal).toBe(controller.signal)
  })
})
