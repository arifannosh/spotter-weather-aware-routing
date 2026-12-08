import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { applyForecastStep } from '../../features/forecast/forecastView'
import { heatPoints } from '../../features/heatmap/heatLayers'
import { makeAnalysis } from '../../test/fixtures'
import { makeTimeline } from '../../test/timelineFixtures'
import type { TripAnalysis } from '../../types/trip'
import { MapsServicesContext, NO_MAPS, type MapsServices } from './mapsContext'
import { TripMap } from './TripMap'

// The real library needs Google's script. These stand-ins keep the props the app passes, so the tests
// check what TripMap hands to the map (which lines, which markers, what happens on a click).
const maps = vi.hoisted(() => ({
  status: 'LOADED',
  polylineRenders: 0,
  endpointRenders: 0,
  /** What `useMap` returns: nothing by default, or a stand-in map whose camera calls can be counted. */
  map: null as null | {
    getBounds: () => { contains: (position: unknown) => boolean }
    panTo: (position: unknown) => void
    fitBounds: (bounds: unknown, padding: number) => void
  },
}))

vi.mock('@vis.gl/react-google-maps', () => ({
  APILoadingStatus: { LOADED: 'LOADED', FAILED: 'FAILED', AUTH_FAILURE: 'AUTH_FAILURE' },
  useApiLoadingStatus: () => maps.status,
  useMap: () => maps.map,
  Map: ({ children, mapId }: { children?: ReactNode; mapId?: string }) => (
    <div data-testid="map" data-map-id={mapId}>
      {children}
    </div>
  ),
  Polyline: (props: {
    strokeColor?: string
    strokeWeight?: number
    zIndex?: number
    path?: unknown[]
    onClick?: () => void
  }) => {
    maps.polylineRenders += 1
    return (
      <button
        data-testid="polyline"
        data-color={props.strokeColor}
        data-weight={props.strokeWeight}
        data-points={props.path?.length}
        onClick={props.onClick}
      />
    )
  },
  AdvancedMarker: ({
    title,
    onClick,
    children,
  }: {
    title?: string
    onClick?: () => void
    children?: ReactNode
  }) => {
    if (title?.startsWith('Start') || title?.startsWith('Destination')) maps.endpointRenders += 1
    return (
      <button aria-label={title} onClick={onClick}>
        {children}
      </button>
    )
  },
  Circle: (props: {
    center?: { lat: number; lng: number }
    radius?: number
    fillColor?: string
    fillOpacity?: number
    clickable?: boolean
  }) => (
    <span
      data-testid="heat-circle"
      data-lat={props.center?.lat}
      data-lng={props.center?.lng}
      data-radius={props.radius}
      data-color={props.fillColor}
      data-opacity={props.fillOpacity}
      data-clickable={String(props.clickable)}
    />
  ),
}))

const CONFIGURED: MapsServices = { configured: true, places: null }

type MapProps = Parameters<typeof TripMap>[0]

function mapProps(overrides: Partial<MapProps> = {}): MapProps {
  const analysis = 'analysis' in overrides ? (overrides.analysis ?? null) : makeAnalysis()
  return {
    analysis,
    view: analysis,
    heat: null,
    selectedRouteId: 'route-2',
    selectedCheckpointId: null,
    mapId: 'TEST_MAP',
    onSelectRoute: vi.fn(),
    onSelectCheckpoint: vi.fn(),
    ...overrides,
  }
}

function inContext(props: MapProps, services = CONFIGURED) {
  return (
    <MapsServicesContext.Provider value={services}>
      <TripMap {...props} />
    </MapsServicesContext.Provider>
  )
}

function renderMap(overrides: Partial<MapProps> = {}, services = CONFIGURED) {
  const props = mapProps(overrides)
  render(inContext(props, services))
  return props
}

beforeEach(() => {
  maps.status = 'LOADED'
  maps.polylineRenders = 0
  maps.endpointRenders = 0
  maps.map = null
})

describe('TripMap', () => {
  it('passes the map ID to the map', () => {
    renderMap()

    expect(screen.getByTestId('map')).toHaveAttribute('data-map-id', 'TEST_MAP')
  })

  it('draws every route as its own line, in different colours', () => {
    renderMap()

    const lines = screen.getAllByTestId('polyline')
    expect(lines).toHaveLength(3)
    expect(new Set(lines.map((l) => l.getAttribute('data-color'))).size).toBe(3)
    expect(lines.every((l) => l.getAttribute('data-points') === '3')).toBe(true) // fixture polyline has 3 points
  })

  it('draws the selected route thicker than the others', () => {
    renderMap({ selectedRouteId: 'route-3' })

    const weights = screen
      .getAllByTestId('polyline')
      .map((l) => Number(l.getAttribute('data-weight')))
    expect(weights).toEqual([4, 4, 7])
  })

  it('selects a route when its line is clicked', async () => {
    const { onSelectRoute } = renderMap()

    await userEvent.click(screen.getAllByTestId('polyline')[0] as HTMLElement)

    expect(onSelectRoute).toHaveBeenCalledWith('route-1')
  })

  it('marks the start and the destination', () => {
    renderMap()

    expect(screen.getByRole('button', { name: 'Start: Chicago, IL, USA' })).toHaveTextContent('A')
    expect(screen.getByRole('button', { name: 'Destination: Denver, CO, USA' })).toHaveTextContent(
      'B',
    )
  })

  it('puts a risk marker on each checkpoint of the selected route only', () => {
    renderMap({ selectedRouteId: 'route-1' })

    const markers = screen.getAllByRole('button', { name: /^Checkpoint at/ })
    expect(markers.map((m) => m.getAttribute('aria-label'))).toEqual([
      'Checkpoint at 25 mi, Low',
      'Checkpoint at 50 mi, Moderate',
      'Checkpoint at 75 mi, No Travel',
      'Checkpoint at 100 mi, Low',
    ])
  })

  it('shows the risk score inside each marker, and a question mark when there is no forecast', () => {
    renderMap({ selectedRouteId: 'route-1' })
    expect(screen.getAllByTestId('checkpoint-pin').map((pin) => pin.textContent)).toEqual([
      '1',
      '2',
      '5',
      '1',
    ])
  })

  it('shows a checkpoint without a forecast as grey with a question mark', () => {
    renderMap({ analysis: makeAnalysis('weather_unavailable'), selectedRouteId: 'route-1' })

    const pins = screen.getAllByTestId('checkpoint-pin')
    expect(pins.map((pin) => pin.textContent)).toEqual(['?', '?', '?', '?'])
    expect(
      screen.getByRole('button', { name: 'Checkpoint at 25 mi, No forecast' }),
    ).toBeInTheDocument()
  })

  it('makes the selected checkpoint larger', () => {
    renderMap({ selectedRouteId: 'route-1', selectedCheckpointId: 'route-1-cp-2' })

    const sizes = screen.getAllByTestId('checkpoint-pin').map((pin) => pin.style.width)
    expect(sizes).toEqual(['28px', '36px', '28px', '28px'])
  })

  it('reports the checkpoint that was clicked', async () => {
    const { onSelectCheckpoint } = renderMap({ selectedRouteId: 'route-1' })

    await userEvent.click(screen.getByRole('button', { name: 'Checkpoint at 75 mi, No Travel' }))

    expect(onSelectCheckpoint).toHaveBeenCalledWith('route-1-cp-3')
  })

  it('draws an empty map before any routes exist', () => {
    renderMap({ analysis: null, selectedRouteId: null })

    expect(screen.getByTestId('map')).toBeInTheDocument()
    expect(screen.queryByTestId('polyline')).not.toBeInTheDocument()
    expect(screen.queryByTestId('endpoint-pin')).not.toBeInTheDocument()
  })

  describe('heatmap', () => {
    it('draws no circles when the heatmap is off', () => {
      renderMap({ heat: null })

      expect(screen.queryByTestId('heat-circle')).not.toBeInTheDocument()
    })

    it('draws one circle per checkpoint at its real position and size', () => {
      const analysis = makeAnalysis()
      const heat = heatPoints(analysis, 'wind')

      renderMap({ analysis, view: analysis, heat })

      const circles = screen.getAllByTestId('heat-circle')
      expect(circles).toHaveLength(12)
      const first = analysis.routes[0]?.checkpoints[0]
      expect(circles[0]).toHaveAttribute('data-lat', String(first?.latitude))
      expect(circles[0]).toHaveAttribute('data-lng', String(first?.longitude))
      expect(circles[0]).toHaveAttribute('data-radius', String(heat[0]?.radiusMeters))
    })

    it('colours each circle by the risk level it stands for, with the colours from the brief', () => {
      const analysis = makeAnalysis()

      renderMap({ analysis, view: analysis, heat: heatPoints(analysis, 'wind') })

      const colors = screen.getAllByTestId('heat-circle').map((c) => c.getAttribute('data-color'))
      // Route 1 wind: Low, Moderate, No Travel, Low.
      expect(colors.slice(0, 4)).toEqual(['#2e7d32', '#fbc02d', '#7f0000', '#2e7d32'])
    })

    it('draws a missing forecast grey and very faint, never green', () => {
      const none = makeAnalysis('weather_unavailable')

      renderMap({ analysis: none, view: none, heat: heatPoints(none, 'wind') })

      for (const circle of screen.getAllByTestId('heat-circle')) {
        expect(circle).toHaveAttribute('data-color', '#616161')
        expect(Number(circle.getAttribute('data-opacity'))).toBeLessThan(0.2)
      }
    })

    it('does not let circles swallow clicks meant for routes and markers', () => {
      const analysis = makeAnalysis()

      renderMap({ analysis, view: analysis, heat: heatPoints(analysis, 'rain') })

      for (const circle of screen.getAllByTestId('heat-circle')) {
        expect(circle).toHaveAttribute('data-clickable', 'false')
      }
    })
  })

  describe('when the forecast hour moves', () => {
    const planned: TripAnalysis = makeAnalysis()
    const later = (hours: number): TripAnalysis => {
      const step = makeTimeline().steps[hours]
      if (!step) throw new Error('no step')
      return applyForecastStep(planned, step)
    }

    it('shows the risk markers of the chosen hour', () => {
      renderMap({ analysis: planned, view: later(6), selectedRouteId: 'route-2' })

      // Route 2 at +6 h: Low, High, High, Low.
      expect(screen.getAllByTestId('checkpoint-pin').map((pin) => pin.textContent)).toEqual([
        '1',
        '3',
        '3',
        '1',
      ])
    })

    it('does not redraw the route lines or the end pins', () => {
      const props = mapProps({ analysis: planned, view: planned })
      const { rerender } = render(inContext(props))
      const lineRenders = maps.polylineRenders
      const endpointRenders = maps.endpointRenders
      expect(lineRenders).toBeGreaterThan(0)

      rerender(inContext({ ...props, view: later(6) }))
      rerender(inContext({ ...props, view: later(7) }))
      rerender(inContext({ ...props, view: later(30) }))

      expect(maps.polylineRenders).toBe(lineRenders)
      expect(maps.endpointRenders).toBe(endpointRenders)
    })

    it('does redraw the risk markers, and the heat circles that changed colour', () => {
      const props = mapProps({
        analysis: planned,
        view: planned,
        heat: heatPoints(planned, 'wind'),
        selectedRouteId: 'route-1',
      })
      const { rerender } = render(inContext(props))
      const colors = () =>
        screen.getAllByTestId('heat-circle').map((c) => c.getAttribute('data-color'))
      const before = colors()
      const pinsBefore = screen.getAllByTestId('checkpoint-pin').map((p) => p.textContent)

      const view = later(6)
      rerender(inContext({ ...props, view, heat: heatPoints(view, 'wind') }))

      expect(colors()).not.toEqual(before)
      expect(screen.getAllByTestId('checkpoint-pin').map((p) => p.textContent)).not.toEqual(
        pinsBefore,
      )
    })

    it('keeps the same route and checkpoint selected', () => {
      renderMap({
        analysis: planned,
        view: later(12),
        selectedRouteId: 'route-1',
        selectedCheckpointId: 'route-1-cp-2',
      })

      const sizes = screen.getAllByTestId('checkpoint-pin').map((pin) => pin.style.width)
      expect(sizes).toEqual(['28px', '36px', '28px', '28px'])
    })
  })

  describe('camera', () => {
    const planned = makeAnalysis()
    const later = (hours: number): TripAnalysis => {
      const step = makeTimeline().steps[hours]
      if (!step) throw new Error('no step')
      return applyForecastStep(planned, step)
    }

    function stubMap(visible: boolean) {
      const panTo = vi.fn()
      const fitBounds = vi.fn()
      maps.map = { getBounds: () => ({ contains: () => visible }), panTo, fitBounds }
      return { panTo, fitBounds }
    }

    it('pans to a chosen checkpoint that is off screen', () => {
      const { panTo } = stubMap(false)

      renderMap({
        analysis: planned,
        selectedRouteId: 'route-1',
        selectedCheckpointId: 'route-1-cp-3',
      })

      const checkpoint = planned.routes[0]?.checkpoints[2]
      expect(panTo).toHaveBeenCalledExactlyOnceWith({
        lat: checkpoint?.latitude,
        lng: checkpoint?.longitude,
      })
    })

    it('leaves the map alone when the chosen checkpoint is already visible', () => {
      const { panTo } = stubMap(true)

      renderMap({
        analysis: planned,
        selectedRouteId: 'route-1',
        selectedCheckpointId: 'route-1-cp-3',
      })

      expect(panTo).not.toHaveBeenCalled()
    })

    it('does not pan back to the checkpoint when only the forecast hour moves', () => {
      const { panTo } = stubMap(false)
      const props = mapProps({
        analysis: planned,
        selectedRouteId: 'route-1',
        selectedCheckpointId: 'route-1-cp-3',
      })
      const { rerender } = render(inContext(props))
      expect(panTo).toHaveBeenCalledTimes(1)

      rerender(inContext({ ...props, view: later(6) }))
      rerender(inContext({ ...props, view: later(12) }))

      expect(panTo).toHaveBeenCalledTimes(1)
    })

    it('fits the routes into view once, and not again when the forecast hour moves', () => {
      const { fitBounds } = stubMap(true)
      const props = mapProps({ analysis: planned })
      const { rerender } = render(inContext(props))
      expect(fitBounds).toHaveBeenCalledTimes(1)

      rerender(inContext({ ...props, view: later(6) }))
      rerender(inContext({ ...props, view: later(30), heat: heatPoints(later(30), 'wind') }))

      expect(fitBounds).toHaveBeenCalledTimes(1)
    })
  })

  describe('when the map cannot be drawn', () => {
    it('explains the missing key and does not try to load the map', () => {
      renderMap({}, NO_MAPS)

      expect(screen.queryByTestId('map')).not.toBeInTheDocument()
      const region = screen.getByRole('region', { name: 'Route map' })
      expect(within(region).getByText('The map is switched off')).toBeInTheDocument()
      expect(region).toHaveTextContent('VITE_GOOGLE_MAPS_API_KEY')
      expect(region).toHaveTextContent('Routes, checkpoints and risk are still shown')
    })

    it('explains a script that failed to load', () => {
      maps.status = 'FAILED'
      renderMap()

      expect(screen.queryByTestId('map')).not.toBeInTheDocument()
      expect(screen.getByText('The map could not be loaded')).toBeInTheDocument()
    })

    it('explains a key that Google rejected', () => {
      maps.status = 'AUTH_FAILURE'
      renderMap()

      expect(screen.getByText('Google rejected the map key')).toBeInTheDocument()
    })
  })
})
