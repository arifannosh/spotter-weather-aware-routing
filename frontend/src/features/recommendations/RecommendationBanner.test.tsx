import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import type { TripAnalysis } from '../../types/trip'
import { RecommendationBanner } from './RecommendationBanner'

/**
 * The word "safe" may appear only as "No safe route". Anywhere else it would claim a route is safe. There is
 * no word boundary before "no" because textContent joins the heading and the message without a space.
 */
const SAFE_WITHOUT_NO = /(?<!no )safe/i

describe('RecommendationBanner', () => {
  describe('with a recommended route', () => {
    it('names the route and explains the choice', () => {
      render(<RecommendationBanner analysis={makeAnalysis('recommended')} onShowRoute={vi.fn()} />)

      const banner = screen.getByRole('region', { name: 'Recommended route' })
      expect(banner).toHaveTextContent('Recommended: Route 2 (via I-72 W)')
      expect(banner).toHaveTextContent('fewer High-risk miles')
      expect(banner).toHaveTextContent('Route 1 is unavailable because of No Travel conditions')
    })

    it("shows the route's distance, time, arrival, average risk and highest risk", () => {
      render(<RecommendationBanner analysis={makeAnalysis('recommended')} onShowRoute={vi.fn()} />)

      const banner = screen.getByRole('region', { name: 'Recommended route' })
      expect(banner).toHaveTextContent('100.0 mi')
      expect(banner).toHaveTextContent('5 h 23 min')
      expect(banner).toHaveTextContent('1.25 / 5')
      expect(banner).toHaveTextContent('Moderate')
    })

    it('does not call the recommended route "safe"', () => {
      render(<RecommendationBanner analysis={makeAnalysis('recommended')} onShowRoute={vi.fn()} />)

      expect(screen.getByRole('region', { name: 'Recommended route' }).textContent).not.toMatch(
        SAFE_WITHOUT_NO,
      )
    })

    it('shows the route on the map when asked', async () => {
      const onShowRoute = vi.fn()
      render(
        <RecommendationBanner analysis={makeAnalysis('recommended')} onShowRoute={onShowRoute} />,
      )

      await userEvent.click(screen.getByRole('button', { name: 'Show Route 2 on the map' }))

      expect(onShowRoute).toHaveBeenCalledWith('route-2')
    })

    it('shows every caveat about missing data', () => {
      const analysis: TripAnalysis = {
        ...makeAnalysis('recommended'),
        recommendation: {
          ...makeAnalysis('recommended').recommendation,
          caveats: ['No forecast for 25.0 miles of Route 2; that part is not assessed.'],
        },
      }
      render(<RecommendationBanner analysis={analysis} onShowRoute={vi.fn()} />)

      expect(
        screen.getByText('No forecast for 25.0 miles of Route 2; that part is not assessed.'),
      ).toBeInTheDocument()
    })

    it('warns that a route with Severe miles is the best available, not a risk-free one', () => {
      const base = makeAnalysis('recommended')
      const routes = base.routes.map((route) =>
        route.routeId === 'route-2'
          ? { ...route, riskSummary: { ...route.riskSummary, severeMiles: 12.5 } }
          : route,
      )
      render(<RecommendationBanner analysis={{ ...base, routes }} onShowRoute={vi.fn()} />)

      expect(screen.getByText(/best available option, not a risk-free one/)).toHaveTextContent(
        '12.5 mi',
      )
    })

    it('does not show that warning when no part of the route is Severe', () => {
      render(<RecommendationBanner analysis={makeAnalysis('recommended')} onShowRoute={vi.fn()} />)

      expect(screen.queryByText(/risk-free/)).not.toBeInTheDocument()
    })
  })

  describe('when every route has a No Travel stretch', () => {
    it('says there is no safe route and recommends nothing', () => {
      render(
        <RecommendationBanner analysis={makeAnalysis('no_safe_route')} onShowRoute={vi.fn()} />,
      )

      const banner = screen.getByRole('region', { name: 'Recommendation' })
      expect(banner).toHaveTextContent('No safe route')
      expect(banner).toHaveTextContent('Do not dispatch on any of these routes')
      expect(banner).not.toHaveTextContent(/recommended:/i)
      expect(screen.queryByRole('button')).not.toBeInTheDocument()
    })

    it('never uses "safe" except in "No safe route"', () => {
      render(
        <RecommendationBanner analysis={makeAnalysis('no_safe_route')} onShowRoute={vi.fn()} />,
      )

      expect(screen.getByRole('region', { name: 'Recommendation' }).textContent).not.toMatch(
        SAFE_WITHOUT_NO,
      )
    })
  })

  describe('when no forecast is available', () => {
    it('says no route can be recommended, and does not call it a safe-route result', () => {
      render(
        <RecommendationBanner
          analysis={makeAnalysis('weather_unavailable')}
          onShowRoute={vi.fn()}
        />,
      )

      const banner = screen.getByRole('region', { name: 'Recommendation' })
      expect(banner).toHaveTextContent('No route can be recommended')
      expect(banner).toHaveTextContent('risk cannot be assessed')
      expect(banner.textContent).not.toMatch(/\bsafe/i)
    })
  })
})
