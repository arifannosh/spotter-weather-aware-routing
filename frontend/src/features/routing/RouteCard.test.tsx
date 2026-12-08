import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import type { RoutePlan } from '../../types/trip'
import { RouteCard } from './RouteCard'

function route(id: string): RoutePlan {
  const found = makeAnalysis().routes.find((r) => r.routeId === id)
  if (!found) throw new Error(`fixture has no ${id}`)
  return found
}

describe('RouteCard', () => {
  it('shows the name, distance, time, average risk and arrival', () => {
    render(
      <RouteCard route={route('route-2')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    const card = screen.getByRole('article', { name: 'Route 2' })
    expect(card).toHaveTextContent('Route 2')
    expect(card).toHaveTextContent('via I-72 W')
    expect(card).toHaveTextContent('100.0 mi')
    expect(card).toHaveTextContent('5 h 23 min')
    expect(card).toHaveTextContent('1.25 / 5')
    expect(card).toHaveTextContent(/Arrives/)
  })

  it('lists the miles at every risk level, including zeros', () => {
    render(
      <RouteCard route={route('route-1')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    const miles = new Map(
      screen
        .getAllByRole('term')
        .map((term) => [term.textContent, term.parentElement?.textContent]), // each row: its own label and miles
    )
    expect(miles.get('Low')).toContain('50.0 mi')
    expect(miles.get('Moderate')).toContain('25.0 mi')
    expect(miles.get('High')).toContain('0.0 mi')
    expect(miles.get('Severe')).toContain('0.0 mi')
    expect(miles.get('No Travel')).toContain('25.0 mi')
  })

  it('describes the miles by risk in words for screen readers', () => {
    render(
      <RouteCard route={route('route-1')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    expect(screen.getByRole('img', { name: /No Travel 25.0 mi/ })).toBeInTheDocument()
  })

  it.each([
    ['route-2', 'Recommended'],
    ['route-3', 'Alternative (rank 2)'],
    ['route-1', 'Unavailable: No Travel'],
  ])('shows the status of %s as "%s"', (id, status) => {
    render(<RouteCard route={route(id)} color="#1565c0" selected={false} onSelect={vi.fn()} />)

    expect(within(screen.getByRole('article')).getByText(status)).toBeInTheDocument()
  })

  it('explains why, in the verdict text', () => {
    render(
      <RouteCard route={route('route-1')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    expect(screen.getByText('Unavailable: 25.0 miles are rated No Travel.')).toBeInTheDocument()
  })

  it('shows a route without any forecast as not assessed, with no average risk invented', () => {
    const unknown = makeAnalysis('weather_unavailable').routes[0]
    if (!unknown) throw new Error('fixture has no route')
    render(<RouteCard route={unknown} color="#1565c0" selected={false} onSelect={vi.fn()} />)

    const card = screen.getByRole('article')
    expect(card).toHaveTextContent('Not assessed: no forecast')
    expect(card).toHaveTextContent('—')
    expect(card).not.toHaveTextContent('/ 5 ' + 'Low')
    expect(within(card).getAllByText('No forecast').length).toBeGreaterThan(0)
  })

  it('reports the share of a partly forecast route that is not assessed', () => {
    const base = route('route-2')
    const partial: RoutePlan = {
      ...base,
      riskSummary: {
        ...base.riskSummary,
        unknownMiles: 25,
        assessedMiles: 75,
        weatherComplete: false,
      },
    }
    render(<RouteCard route={partial} color="#1565c0" selected={false} onSelect={vi.fn()} />)

    expect(screen.getByText(/No forecast for 25.0 mi of this route/)).toBeInTheDocument()
  })

  it('has one button, the title, whose name is its visible text and whose description gives the purpose', () => {
    render(
      <RouteCard route={route('route-2')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    const button = screen.getByRole('button')
    // The name is exactly what a sighted user reads on the button (WCAG "label in name").
    expect(button).toHaveAccessibleName('Route 2 via I-72 W')
    expect(button).not.toHaveAttribute('aria-label')
    expect(button).toHaveAccessibleDescription(/^Show on map/)
    // The numbers and lists are outside the button, where assistive technology reads them properly.
    expect(button).not.toHaveTextContent('100.0 mi')
    expect(within(button).queryAllByRole('term')).toHaveLength(0)
  })

  it('describes the button with the route status and the reason for it', () => {
    render(
      <RouteCard route={route('route-3')} color="#1565c0" selected={false} onSelect={vi.fn()} />,
    )

    expect(screen.getByRole('button')).toHaveAccessibleDescription(
      /Alternative \(rank 2\).*Same Severe-risk miles as Route 2/,
    )
  })

  it('marks the selected card and calls back with the route id when chosen', async () => {
    const onSelect = vi.fn()
    const { rerender } = render(
      <RouteCard route={route('route-3')} color="#1565c0" selected={false} onSelect={onSelect} />,
    )
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'false')

    await userEvent.click(screen.getByRole('button'))
    expect(onSelect).toHaveBeenCalledWith('route-3')

    rerender(<RouteCard route={route('route-3')} color="#1565c0" selected onSelect={onSelect} />)
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true')
  })
})
