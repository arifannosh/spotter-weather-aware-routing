import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider } from '@mui/material/styles'
import { ApiError } from '../services/apiClient'
import { fetchHealth } from '../services/healthService'
import { deferred } from '../test/deferred'
import { makeAnalysis, makeSingleRouteAnalysis, type Scenario } from '../test/fixtures'
import { makeTimeline } from '../test/timelineFixtures'
import { theme } from '../theme/theme'
import type { LoadForecastTimeline } from '../features/forecast/useForecastTimeline'
import type { AnalyzeTrip } from '../features/trip-planning/useTripAnalysis'
import type { ForecastTimeline } from '../types/forecast'
import type { TripAnalysis, TripRequest } from '../types/trip'
import { DashboardPage } from './DashboardPage'

vi.mock('../services/healthService', () => ({ fetchHealth: vi.fn() }))

// `delay: null` skips the pause userEvent puts between key presses. These tests type whole addresses and
// click through many states, so the pauses alone were enough to push a loaded machine past the timeout.
let user: ReturnType<typeof userEvent.setup>

beforeEach(() => {
  user = userEvent.setup({ delay: null })
  vi.mocked(fetchHealth).mockReset()
  vi.mocked(fetchHealth).mockResolvedValue({ status: 'ok', service: 'truck-routing-api' })
})

const loadsTimeline = () => vi.fn<LoadForecastTimeline>(() => Promise.resolve(makeTimeline()))

function setup(analyze: AnalyzeTrip, loadForecast: LoadForecastTimeline = loadsTimeline()) {
  render(
    <ThemeProvider theme={theme}>
      <DashboardPage analyze={analyze} loadForecast={loadForecast} />
    </ThemeProvider>,
  )
}

const resolving = (scenario: Scenario = 'recommended') =>
  vi.fn<AnalyzeTrip>(() => Promise.resolve(makeAnalysis(scenario)))

async function fillIn() {
  await user.type(screen.getByRole('combobox', { name: /Origin/ }), 'Chicago, IL')
  await user.type(screen.getByRole('combobox', { name: /Destination/ }), 'Denver, CO')
  await user.type(screen.getByLabelText(/Load weight/), '35000')
}

async function generateRoutes() {
  await fillIn()
  await user.click(screen.getByRole('button', { name: 'Generate routes' }))
}

const status = () => screen.getByRole('status', { name: 'Trip status' })

describe('DashboardPage before any trip', () => {
  it('shows the header, the form and a prompt to start', () => {
    setup(resolving())

    expect(
      screen.getByRole('heading', { level: 1, name: 'Weather-Aware Truck Routing' }),
    ).toBeInTheDocument()
    expect(status()).toHaveTextContent('No trip planned')
    expect(screen.getByRole('form', { name: 'Trip details' })).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: 'Plan a trip to see the weather risk' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Route map' })).not.toBeInTheDocument()
  })

  it('credits Open-Meteo from the start and keeps the backend status card', async () => {
    setup(resolving())

    expect(screen.getByRole('link', { name: 'Open-Meteo' })).toHaveAttribute(
      'href',
      'https://open-meteo.com/',
    )
    expect(screen.getByText(/CC BY 4.0/)).toBeInTheDocument()
    expect(await screen.findByText('Online')).toBeInTheDocument()
  })

  it('does not call the service until the user asks', () => {
    const analyze = resolving()
    setup(analyze)

    expect(analyze).not.toHaveBeenCalled()
  })

  it('sends nothing and shows what is missing when the form is empty', async () => {
    const analyze = resolving()
    setup(analyze)

    await user.click(screen.getByRole('button', { name: 'Generate routes' }))

    expect(analyze).not.toHaveBeenCalled()
    expect(screen.getByText('Enter an origin.')).toBeInTheDocument()
  })
})

describe('DashboardPage generating routes', () => {
  it('sends the typed trip to the service', async () => {
    const analyze = resolving()
    setup(analyze)

    await generateRoutes()

    const request = analyze.mock.calls[0]?.[0] as TripRequest
    expect(request).toMatchObject({
      origin: 'Chicago, IL',
      destination: 'Denver, CO',
      loadWeightLb: 35000,
      checkpointIntervalMiles: 25,
    })
    expect(new Date(request.departureTime).getTime()).toBeGreaterThan(Date.now())
  })

  it('shows a loading state, then the results', async () => {
    const pending = deferred<TripAnalysis>()
    setup(vi.fn<AnalyzeTrip>(() => pending.promise))

    await generateRoutes()
    expect(screen.getByRole('button', { name: 'Generating…' })).toBeDisabled()
    expect(status()).toHaveTextContent('Analysing routes…')

    pending.resolve(makeAnalysis())
    expect(await screen.findByRole('region', { name: 'Recommended route' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Generate routes' })).toBeEnabled()
    expect(status()).toHaveTextContent('Recommended: Route 2')
  })

  it('shows every part of the dashboard for the results', async () => {
    setup(resolving())

    await generateRoutes()

    const banner = await screen.findByRole('region', { name: 'Recommended route' })
    expect(banner).toHaveTextContent('Recommended: Route 2 (via I-72 W)')
    expect(screen.getByRole('group', { name: 'Trip summary' })).toHaveTextContent(
      'Chicago, IL, USA to Denver, CO, USA',
    )
    expect(screen.getByRole('region', { name: 'Route map' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Risk legend' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Compare routes' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Route \d/ })).toHaveLength(3)
    expect(screen.getByRole('heading', { name: 'Checkpoints on Route 2' })).toBeInTheDocument()
    expect(screen.getByText(/Choose a checkpoint on the map or in the list/)).toBeInTheDocument()
  })

  it('starts on the recommended route', async () => {
    setup(resolving())

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    expect(screen.getByRole('button', { name: /^Route 2 via I-72 W/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByRole('button', { name: /^Route 1/ })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
  })

  it('names the Open-Meteo source from the response in the footer', async () => {
    setup(resolving())

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    expect(
      within(screen.getByRole('contentinfo')).getByRole('link', { name: 'Open-Meteo' }),
    ).toBeInTheDocument()
  })
})

describe('DashboardPage selecting', () => {
  it('shows another route when its card is chosen, with that route’s checkpoints', async () => {
    setup(resolving())
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await user.click(screen.getByRole('button', { name: /^Route 3/ }))

    expect(screen.getByRole('button', { name: /^Route 3/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: /^Route 2 via/ })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    expect(screen.getByRole('heading', { name: 'Checkpoints on Route 3' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Checkpoint at 50 mi High' })).toBeInTheDocument()
  })

  it('shows the details of a checkpoint when it is chosen in the list', async () => {
    setup(resolving())
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await user.click(screen.getByRole('button', { name: 'Checkpoint at 75 mi Moderate' }))

    const panel = screen.getByRole('region', { name: /Checkpoint at 75.0 mi/ })
    expect(panel).toHaveTextContent('Route 2')
    expect(panel).toHaveTextContent('Forecast at arrival')
    expect(panel).toHaveTextContent('Moderate risk: wind 30 mph.')
    expect(screen.getByRole('button', { name: 'Checkpoint at 75 mi Moderate' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('clears the chosen checkpoint when another route is chosen', async () => {
    setup(resolving())
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })
    await user.click(screen.getByRole('button', { name: 'Checkpoint at 75 mi Moderate' }))

    await user.click(screen.getByRole('button', { name: /^Route 1/ }))

    expect(screen.queryByRole('region', { name: /Checkpoint at 75.0 mi/ })).not.toBeInTheDocument()
    expect(screen.getByText(/Choose a checkpoint on the map or in the list/)).toBeInTheDocument()
  })

  it('goes to the recommended route from the banner', async () => {
    setup(resolving())
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })
    await user.click(screen.getByRole('button', { name: /^Route 3/ }))

    await user.click(screen.getByRole('button', { name: 'Show Route 2 on the map' }))

    expect(screen.getByRole('heading', { name: 'Checkpoints on Route 2' })).toBeInTheDocument()
  })
})

describe('DashboardPage changing the interval', () => {
  it('regenerates the analysis with the new interval', async () => {
    const analyze = resolving()
    setup(analyze)
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await user.click(screen.getByRole('button', { name: '50 mi' }))

    expect(analyze).toHaveBeenCalledTimes(2)
    expect(analyze.mock.calls[1]?.[0]).toMatchObject({
      checkpointIntervalMiles: 50,
      origin: 'Chicago, IL',
    })
  })

  it('keeps the old results visible, dimmed, while the new ones load', async () => {
    const second = deferred<TripAnalysis>()
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockResolvedValueOnce(makeAnalysis())
      .mockReturnValueOnce(second.promise)
    setup(analyze)
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await user.click(screen.getByRole('button', { name: '10 mi' }))

    expect(screen.getByRole('region', { name: 'Recommended route' })).toBeInTheDocument()
    expect(screen.getByText('Updating routes and weather…')).toBeInTheDocument()
    expect(status()).toHaveTextContent('Analysing routes…')

    second.resolve(makeAnalysis())
    await vi.waitFor(() =>
      expect(screen.queryByText('Updating routes and weather…')).not.toBeInTheDocument(),
    )
  })

  it('starts the new results on the recommended route again', async () => {
    setup(resolving())
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })
    await user.click(screen.getByRole('button', { name: /^Route 3/ }))

    await user.click(screen.getByRole('button', { name: '10 mi' }))

    expect(
      await screen.findByRole('heading', { name: 'Checkpoints on Route 2' }),
    ).toBeInTheDocument()
  })
})

describe('DashboardPage when there is no good answer', () => {
  it('says "No safe route" and recommends nothing when every route has No Travel', async () => {
    setup(resolving('no_safe_route'))

    await generateRoutes()

    const banner = await screen.findByRole('region', { name: 'Recommendation' })
    expect(banner).toHaveTextContent('No safe route')
    expect(screen.queryByRole('region', { name: 'Recommended route' })).not.toBeInTheDocument()
    expect(status()).toHaveTextContent('No safe route')
    expect(screen.getAllByText('Unavailable: No Travel')).toHaveLength(3)
  })

  it('says no route can be recommended when no forecast exists, and still shows the routes', async () => {
    setup(resolving('weather_unavailable'))

    await generateRoutes()

    expect(await screen.findByText('No route can be recommended')).toBeInTheDocument()
    expect(status()).toHaveTextContent('Weather unavailable')
    expect(screen.getAllByText('Not assessed: no forecast')).toHaveLength(3)
  })

  it('shows the checkpoints of the first route as "No forecast", never Low', async () => {
    setup(resolving('weather_unavailable'))

    await generateRoutes()
    await screen.findByText('No route can be recommended')

    const buttons = screen.getAllByRole('button', { name: /^Checkpoint at/ })
    expect(buttons).toHaveLength(4)
    for (const button of buttons) expect(button).toHaveAccessibleName(/ No forecast$/)
  })
})

describe('DashboardPage errors', () => {
  it('shows the backend’s message, and retrying repeats the same request', async () => {
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockRejectedValueOnce(
        new ApiError('No location could be found for the destination.', {
          code: 'location_not_found',
          status: 422,
        }),
      )
      .mockResolvedValueOnce(makeAnalysis())
    setup(analyze)

    await generateRoutes()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The trip could not be analysed')
    expect(alert).toHaveTextContent('No location could be found for the destination.')
    expect(status()).toHaveTextContent('Analysis failed')
    expect(
      screen.queryByRole('heading', { name: 'Plan a trip to see the weather risk' }),
    ).not.toBeInTheDocument()

    await user.click(within(alert).getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('region', { name: 'Recommended route' })).toBeInTheDocument()
    expect(analyze).toHaveBeenCalledTimes(2)
    expect(analyze.mock.calls[1]?.[0]).toEqual(analyze.mock.calls[0]?.[0])
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says when the results shown are from an earlier request', async () => {
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockResolvedValueOnce(makeAnalysis())
      .mockRejectedValueOnce(
        new ApiError('The weather service did not answer in time.', {
          code: 'upstream_timeout',
          status: 504,
        }),
      )
    setup(analyze)
    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await user.click(screen.getByRole('button', { name: '10 mi' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The weather service did not answer in time.')
    expect(alert).toHaveTextContent('The results below are from your previous request.')
    expect(screen.getByRole('region', { name: 'Recommended route' })).toBeInTheDocument()
  })

  it('shows a generic message, not internal details, for an unexpected failure', async () => {
    setup(vi.fn<AnalyzeTrip>().mockRejectedValue(new TypeError('x is not a function (internal)')))

    await generateRoutes()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Something went wrong while analysing the trip.')
    expect(alert).not.toHaveTextContent('internal')
  })
})

describe('DashboardPage warnings about the trip', () => {
  it('warns when an address was only partly matched', async () => {
    const analysis = makeAnalysis()
    const partial: TripAnalysis = {
      ...analysis,
      destination: { ...analysis.destination, query: 'Denvr', partialMatch: true },
      notices: ['Only two routes were returned.'],
    }
    setup(vi.fn<AnalyzeTrip>(() => Promise.resolve(partial)))

    await generateRoutes()

    expect(
      await screen.findByText(/Destination "Denvr" was only partly matched/),
    ).toBeInTheDocument()
    expect(screen.getByText('Only two routes were returned.')).toBeInTheDocument()
  })

  it('does not name a provider in the partial-match warning', async () => {
    const analysis = makeAnalysis()
    const partial: TripAnalysis = {
      ...analysis,
      origin: { ...analysis.origin, query: 'Chicgo', partialMatch: true },
    }
    setup(vi.fn<AnalyzeTrip>(() => Promise.resolve(partial)))

    await generateRoutes()

    const warning = await screen.findByText(/Origin "Chicgo" was only partly matched/)
    expect(warning).toHaveTextContent(
      `The closest match found was "${analysis.origin.formattedAddress}"`,
    )
    expect(warning).not.toHaveTextContent('Google')
  })
})

const PROVIDER_NOTICE =
  'Routes and travel times come from OpenRouteService, a free test provider. It has no live traffic, so arrival times use typical road speeds, and it offers alternative routes only for trips under about 100 km.'
const FEWER_ROUTES_NOTICE =
  'The routing provider returned 1 distinct route option(s) for this trip (up to 3 are requested). No additional routes were generated.'

describe('DashboardPage with a single route (a provider that offers no alternatives)', () => {
  const singleRoute = () =>
    vi.fn<AnalyzeTrip>(() =>
      Promise.resolve(makeSingleRouteAnalysis([FEWER_ROUTES_NOTICE, PROVIDER_NOTICE])),
    )

  it('shows the one route, recommended, with the provider limits as warnings', async () => {
    setup(singleRoute())

    await generateRoutes()

    const banner = await screen.findByRole('region', { name: 'Recommended route' })
    expect(banner).toHaveTextContent('Route 1 is recommended: it is the only route available.')
    expect(screen.getByText(PROVIDER_NOTICE)).toBeInTheDocument()
    expect(screen.getByText(FEWER_ROUTES_NOTICE)).toBeInTheDocument()
    const summary = screen.getByRole('group', { name: 'Trip summary' })
    expect(within(summary).getAllByRole('note')).toHaveLength(2)
    expect(status()).toHaveTextContent('Recommended')
  })

  it('shows exactly one route card and no phantom alternatives', async () => {
    setup(singleRoute())

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    const comparison = screen.getByRole('heading', { name: 'Compare routes' }).closest('section')!
    expect(within(comparison).getAllByRole('button', { pressed: true })).toHaveLength(1)
    expect(within(comparison).queryByText('Route 2')).not.toBeInTheDocument()
    expect(within(comparison).queryByText('Route 3')).not.toBeInTheDocument()
  })

  it('still offers the checkpoints and the forecast slider for that route', async () => {
    setup(singleRoute())

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    await vi.waitFor(() => expect(slider()).toBeEnabled())
    expect(screen.getAllByRole('button', { name: /^Checkpoint at / })).toHaveLength(4)
  })
})

const slider = () => screen.getByRole('slider', { name: 'Hours after the planned departure' })
const moveSliderTo = (hours: number) =>
  fireEvent.change(slider(), { target: { value: String(hours) } })

async function showResults(loadForecast: LoadForecastTimeline = loadsTimeline()) {
  setup(resolving(), loadForecast)
  await generateRoutes()
  await screen.findByRole('region', { name: 'Recommended route' })
  // Wait for the 48-hour forecast too, so the slider can be used.
  await vi.waitFor(() => expect(slider()).toBeEnabled())
}

describe('DashboardPage forecast slider', () => {
  it('appears with the results, at the planned departure, with the forecast loading first', async () => {
    const pending = deferred<ForecastTimeline>()
    setup(
      resolving(),
      vi.fn<LoadForecastTimeline>(() => pending.promise),
    )

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    expect(slider()).toBeDisabled()
    expect(screen.getByText('Loading the 48-hour forecast…')).toBeInTheDocument()
    expect(slider()).toHaveValue('0')

    pending.resolve(makeTimeline())
    await vi.waitFor(() => expect(slider()).toBeEnabled())
    expect(screen.queryByText('Loading the 48-hour forecast…')).not.toBeInTheDocument()
  })

  it('asks for the timeline of the routes that are on screen, once', async () => {
    const loadForecast = loadsTimeline()
    await showResults(loadForecast)

    expect(loadForecast).toHaveBeenCalledTimes(1)
    const analysis = loadForecast.mock.calls[0]?.[0]
    expect(analysis?.routes.map((r) => r.routeId)).toEqual(['route-1', 'route-2', 'route-3'])
  })

  it('does not ask again just because the slider moved', async () => {
    const loadForecast = loadsTimeline()
    await showResults(loadForecast)

    moveSliderTo(6)
    moveSliderTo(30)

    expect(loadForecast).toHaveBeenCalledTimes(1)
  })

  it('updates the recommendation, the status, the cards and the checkpoints for the chosen hour', async () => {
    await showResults()
    expect(status()).toHaveTextContent('Recommended: Route 2')

    moveSliderTo(6)

    expect(
      await screen.findByText('Route 1 is recommended when leaving 6 h later.'),
    ).toBeInTheDocument()
    expect(status()).toHaveTextContent('Recommended: Route 1')
    expect(screen.getByRole('region', { name: 'Recommended route' })).toHaveTextContent(
      'Recommended: Route 1',
    )
    // Route 1 has no No Travel stretch any more at +6 h, so it is no longer unavailable.
    expect(screen.queryAllByText('Unavailable: No Travel')).toHaveLength(0)
    expect(screen.getByRole('group', { name: 'Trip summary' })).toHaveTextContent('Departing')
  })

  it('moves the departure time shown in the summary', async () => {
    await showResults()
    const planned = screen.getByRole('group', { name: 'Trip summary' }).textContent

    moveSliderTo(6)

    await vi.waitFor(() =>
      expect(screen.getByRole('group', { name: 'Trip summary' }).textContent).not.toBe(planned),
    )
  })

  it('shows the checkpoint weather and risk of the chosen hour for the chosen route', async () => {
    await showResults()
    expect(screen.getByRole('button', { name: 'Checkpoint at 50 mi Low' })).toBeInTheDocument()

    moveSliderTo(6) // Route 2 at +6 h: Low, High, High, Low

    expect(
      await screen.findByRole('button', { name: 'Checkpoint at 50 mi High' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Checkpoint at 75 mi High' })).toBeInTheDocument()
  })

  it('keeps the chosen route and checkpoint while the hour changes', async () => {
    await showResults()
    await user.click(screen.getByRole('button', { name: /^Route 3/ }))
    await user.click(screen.getByRole('button', { name: 'Checkpoint at 50 mi High' }))

    moveSliderTo(30) // every route closed at 50 mi

    expect(
      await screen.findByRole('heading', { name: 'Checkpoints on Route 3' }),
    ).toBeInTheDocument()
    const chosen = screen.getByRole('button', { name: 'Checkpoint at 50 mi No Travel' })
    expect(chosen).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('region', { name: /Checkpoint at 50.0 mi/ })).toHaveTextContent(
      'No Travel',
    )
  })

  it('says "No safe route" when every route is closed at that hour', async () => {
    await showResults()

    moveSliderTo(30)

    expect(await screen.findByRole('region', { name: 'Recommendation' })).toHaveTextContent(
      'No safe route',
    )
    expect(screen.queryByRole('region', { name: 'Recommended route' })).not.toBeInTheDocument()
    expect(status()).toHaveTextContent('No safe route')
  })

  describe('at an hour with no forecast', () => {
    it('shows the explicit unavailable state everywhere, and nothing as Low', async () => {
      await showResults()

      moveSliderTo(48)

      expect(await screen.findByText('No route can be recommended')).toBeInTheDocument()
      expect(status()).toHaveTextContent('Weather unavailable')
      expect(screen.getAllByText('Not assessed: no forecast')).toHaveLength(3)
      expect(
        screen.getByText(
          /No weather forecast is available for any checkpoint at this time, so no risk can be shown/,
        ),
      ).toBeInTheDocument()
      expect(
        screen.getAllByRole('button', { name: /Checkpoint at .* mi No forecast/ }).length,
      ).toBeGreaterThan(0)
      expect(
        screen.queryByRole('button', { name: /Checkpoint at .* mi, Low/ }),
      ).not.toBeInTheDocument()
    })

    it('says in the heatmap legend that it cannot be drawn', async () => {
      await showResults()

      moveSliderTo(48)

      const legend = await screen.findByRole('region', { name: 'Wind heatmap legend' })
      expect(legend).toHaveTextContent('heatmap cannot be drawn')
      expect(legend).toHaveTextContent('No forecast: not available (12 checkpoints)')
    })
  })

  it('goes back to exactly the planned results', async () => {
    await showResults()
    moveSliderTo(30)
    await screen.findByRole('region', { name: 'Recommendation' })

    await user.click(screen.getByRole('button', { name: 'Back to planned departure' }))

    expect(await screen.findByRole('region', { name: 'Recommended route' })).toHaveTextContent(
      'Route 2',
    )
    expect(slider()).toHaveValue('0')
    expect(status()).toHaveTextContent('Recommended: Route 2')
  })

  it('goes back to the planned departure when new results arrive, and loads their forecast', async () => {
    const loadForecast = loadsTimeline()
    await showResults(loadForecast)
    moveSliderTo(20)
    await screen.findByText('Route 1 is recommended when leaving 20 h later.')

    await user.click(screen.getByRole('button', { name: '10 mi' }))

    await vi.waitFor(() => expect(loadForecast).toHaveBeenCalledTimes(2))
    await vi.waitFor(() => expect(slider()).toBeEnabled())
    expect(slider()).toHaveValue('0')
    expect(screen.getByRole('region', { name: 'Recommended route' })).toHaveTextContent('Route 2')
  })

  describe('when the forecast cannot be loaded', () => {
    it('keeps the planned results, explains the problem and lets the user try again', async () => {
      const loadForecast = vi
        .fn<LoadForecastTimeline>()
        .mockRejectedValueOnce(
          new ApiError('The weather service took too long to answer.', {
            code: 'upstream_timeout',
            status: 504,
          }),
        )
        .mockResolvedValueOnce(makeTimeline())
      setup(resolving(), loadForecast)
      await generateRoutes()
      await screen.findByRole('region', { name: 'Recommended route' })

      const alert = await screen.findByRole('alert')
      expect(alert).toHaveTextContent('The 48-hour forecast could not be loaded')
      expect(alert).toHaveTextContent('The weather service took too long to answer.')
      expect(slider()).toBeDisabled()
      expect(screen.getByRole('region', { name: 'Recommended route' })).toHaveTextContent('Route 2')

      await user.click(within(alert).getByRole('button', { name: 'Try again' }))

      await vi.waitFor(() => expect(slider()).toBeEnabled())
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
      moveSliderTo(6)
      expect(
        await screen.findByText('Route 1 is recommended when leaving 6 h later.'),
      ).toBeInTheDocument()
    })
  })
})

describe('DashboardPage heatmap', () => {
  const legend = (layer: string) =>
    screen.queryByRole('region', { name: `${layer} heatmap legend` })
  const layerButton = (name: string) =>
    within(screen.getByRole('group', { name: 'Heatmap layer' })).getByRole('button', { name })

  it('starts on the wind layer with its legend', async () => {
    await showResults()

    expect(layerButton('Wind')).toHaveAttribute('aria-pressed', 'true')
    const wind = legend('Wind')
    expect(wind).toHaveTextContent('Low: under 25 mph (8 checkpoints)')
    expect(wind).toHaveTextContent('No Travel: 55 mph or more (1 checkpoint)')
  })

  it('switches between wind, rain and snow, each with its own legend', async () => {
    await showResults()

    await user.click(layerButton('Rain'))
    expect(legend('Wind')).not.toBeInTheDocument()
    expect(legend('Rain')).toHaveTextContent('No Travel: over 1.00 in/h')

    await user.click(layerButton('Snow'))
    expect(legend('Snow')).toHaveTextContent('No Travel: over 3.0 in/h')
  })

  it('turns off completely, without losing the risk legend', async () => {
    await showResults()

    await user.click(layerButton('Off'))

    expect(legend('Wind')).not.toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Risk legend' })).toBeInTheDocument()
  })

  it('follows the forecast hour: the counts change with the slider', async () => {
    await showResults()
    expect(legend('Wind')).toHaveTextContent('No Travel: 55 mph or more (1 checkpoint)')

    moveSliderTo(30) // every route has a No Travel checkpoint

    await vi.waitFor(() =>
      expect(legend('Wind')).toHaveTextContent('No Travel: 55 mph or more (3 checkpoints)'),
    )
  })

  it('keeps the chosen layer when the hour changes', async () => {
    await showResults()
    await user.click(layerButton('Snow'))

    moveSliderTo(6)

    await vi.waitFor(() => expect(layerButton('Snow')).toHaveAttribute('aria-pressed', 'true'))
    expect(legend('Snow')).toBeInTheDocument()
  })

  it('works at the planned departure before the forecast has loaded', async () => {
    const pending = deferred<ForecastTimeline>()
    setup(
      resolving(),
      vi.fn<LoadForecastTimeline>(() => pending.promise),
    )

    await generateRoutes()
    await screen.findByRole('region', { name: 'Recommended route' })

    expect(legend('Wind')).toHaveTextContent('Low: under 25 mph (8 checkpoints)')
  })
})

describe('DashboardPage header status', () => {
  it('has no slider before there are results', () => {
    setup(resolving())

    expect(screen.queryByRole('slider')).not.toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Heatmap layer' })).not.toBeInTheDocument()
  })
})
