import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import type { Checkpoint, RiskLevel, RoutePlan } from '../../types/trip'
import { CheckpointDetailsPanel } from './CheckpointDetailsPanel'

function pick(
  scenario: 'recommended' | 'weather_unavailable',
  routeIndex: number,
  checkpointIndex: number,
) {
  const route = makeAnalysis(scenario).routes[routeIndex] as RoutePlan
  return { route, checkpoint: route.checkpoints[checkpointIndex] as Checkpoint }
}

const LOW: RiskLevel = { key: 'low', label: 'Low', score: 1 }
const SEVERE: RiskLevel = { key: 'severe', label: 'Severe', score: 4 }

describe('CheckpointDetailsPanel', () => {
  it('asks the user to generate routes when there is nothing to show', () => {
    render(<CheckpointDetailsPanel route={null} checkpoint={null} />)

    expect(screen.getByText(/Generate routes, then choose a checkpoint/)).toBeInTheDocument()
  })

  it('asks the user to choose a checkpoint when a route is selected but no checkpoint', () => {
    const { route } = pick('recommended', 1, 0)
    render(<CheckpointDetailsPanel route={route} checkpoint={null} />)

    expect(screen.getByText(/Choose a checkpoint on the map or in the list/)).toBeInTheDocument()
  })

  it('shows the distance, the distance to the next checkpoint and the arrival time', () => {
    const { route, checkpoint } = pick('recommended', 1, 1)
    render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

    const panel = screen.getByRole('region', { name: /Checkpoint at 50.0 mi/ })
    expect(panel).toHaveTextContent('Distance from origin50.0 mi')
    expect(panel).toHaveTextContent('Distance to next checkpoint25.0 mi')
    expect(panel).toHaveTextContent(/Estimated arrival\w{3} \d+, \d+:\d{2} (AM|PM)/)
  })

  it('shows wind, rain and snow at arrival', () => {
    const { route, checkpoint } = pick('recommended', 1, 0)
    render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

    const forecast = screen.getByRole('heading', { name: 'Forecast at arrival' })
      .parentElement as HTMLElement
    expect(forecast).toHaveTextContent('Wind8.4 mph')
    expect(forecast).toHaveTextContent('Rain0.02 in/h')
    expect(forecast).toHaveTextContent('Snow0 in/h')
  })

  it('shows the risk of each hazard, the overall risk and the explanation', () => {
    const { route, checkpoint } = pick('recommended', 1, 2)
    render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

    const hazards = within(screen.getByRole('list', { name: 'Risk by hazard' }))
    expect(hazards.getAllByRole('listitem')).toHaveLength(3)
    expect(hazards.getByText('Wind')).toBeInTheDocument()
    expect(hazards.getByText('Rain')).toBeInTheDocument()
    expect(hazards.getByText('Snow')).toBeInTheDocument()
    expect(hazards.getByText('sets the overall level')).toBeInTheDocument()
    expect(screen.getByText('Moderate risk: wind 30 mph.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Overall risk' }).parentElement).toHaveTextContent(
      'Moderate',
    )
  })

  it('says when the destination has no next checkpoint', () => {
    const { route, checkpoint } = pick('recommended', 1, 3)
    render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

    expect(
      screen.getByRole('heading', { name: 'Checkpoint at 100.0 mi (destination)' }),
    ).toBeInTheDocument()
    expect(screen.getByText('None (destination)')).toBeInTheDocument()
  })

  it('explains a risk that a load rule raised', () => {
    const { route, checkpoint } = pick('recommended', 1, 0)
    const [wind, ...others] = checkpoint.risk.hazards
    if (!wind) throw new Error('fixture has no hazards')
    const raised: Checkpoint = {
      ...checkpoint,
      risk: {
        ...checkpoint.risk,
        level: SEVERE,
        hazards: [
          {
            ...wind,
            level: SEVERE,
            weatherLevel: LOW,
            loadRule: {
              id: 'wind_35_44_over_40000_lb',
              description: 'wind of 35 to 44 mph is Severe for a load over 40,000 lb',
            },
          },
          ...others,
        ],
      },
    }
    render(<CheckpointDetailsPanel route={route} checkpoint={raised} />)

    expect(
      screen.getByText(/Raised from Low to Severe by the load rule: wind of 35 to 44 mph/),
    ).toBeInTheDocument()
  })

  describe('when there is no forecast', () => {
    it('says so, with the reason, and does not show readings or per-hazard risk', () => {
      const { route, checkpoint } = pick('weather_unavailable', 0, 0)
      render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

      expect(screen.getByText('No forecast for this checkpoint.')).toBeInTheDocument()
      expect(screen.getByText(/after the end of the available forecast/)).toBeInTheDocument()
      expect(screen.getByText(/not treated as low risk/)).toBeInTheDocument()
      expect(screen.queryByRole('list', { name: 'Risk by hazard' })).not.toBeInTheDocument()
      expect(screen.queryByText('Wind')).not.toBeInTheDocument()
    })

    it('shows the overall risk as "No forecast", never Low', () => {
      const { route, checkpoint } = pick('weather_unavailable', 0, 0)
      render(<CheckpointDetailsPanel route={route} checkpoint={checkpoint} />)

      const overall = screen.getByRole('heading', { name: 'Overall risk' })
        .parentElement as HTMLElement
      expect(overall).toHaveTextContent('No forecast')
      expect(overall).not.toHaveTextContent('Low')
    })
  })
})
