import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { RouteComparison } from './RouteComparison'
import { ROUTE_COLORS, routeColor } from './routeColors'

describe('RouteComparison', () => {
  it('shows one card per route, in the order returned', () => {
    const { routes } = makeAnalysis()
    render(<RouteComparison routes={routes} selectedRouteId="route-2" onSelectRoute={vi.fn()} />)

    const cards = screen.getAllByRole('article')
    expect(cards.map((card) => card.getAttribute('aria-label'))).toEqual([
      'Route 1',
      'Route 2',
      'Route 3',
    ])
    expect(screen.getAllByRole('button')).toHaveLength(3) // one tab stop per card
  })

  it('marks only the selected route', () => {
    const { routes } = makeAnalysis()
    render(<RouteComparison routes={routes} selectedRouteId="route-2" onSelectRoute={vi.fn()} />)

    const pressed = screen.getAllByRole('button').map((b) => b.getAttribute('aria-pressed'))
    expect(pressed).toEqual(['false', 'true', 'false'])
  })

  it('reports which route was chosen', async () => {
    const onSelectRoute = vi.fn()
    render(
      <RouteComparison
        routes={makeAnalysis().routes}
        selectedRouteId={null}
        onSelectRoute={onSelectRoute}
      />,
    )

    await userEvent.click(screen.getAllByRole('button')[2] as HTMLElement)

    expect(onSelectRoute).toHaveBeenCalledWith('route-3')
  })
})

describe('routeColor', () => {
  it('gives the first routes different colours', () => {
    expect(new Set(ROUTE_COLORS).size).toBe(ROUTE_COLORS.length)
    expect(routeColor(0)).not.toBe(routeColor(1))
  })

  it('starts over after the last colour', () => {
    expect(routeColor(ROUTE_COLORS.length)).toBe(routeColor(0))
  })
})
