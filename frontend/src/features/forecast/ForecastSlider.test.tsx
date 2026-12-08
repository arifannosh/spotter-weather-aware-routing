import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { NOTE } from '../../test/timelineFixtures'
import { formatDateTime } from '../../utils/format'
import { makeTimeline } from '../../test/timelineFixtures'
import { addHours } from './forecastView'
import { ForecastSlider } from './ForecastSlider'
import type { ForecastTimelineState } from './useForecastTimeline'

const PLANNED = '2026-12-08T15:00:00Z'
const READY: ForecastTimelineState = { status: 'ready', timeline: makeTimeline([0]) }

interface Setup {
  offsetHours?: number
  timeline?: ForecastTimelineState
  unavailableCount?: number
  totalCount?: number
}

function setup({
  offsetHours = 0,
  timeline = READY,
  unavailableCount = 0,
  totalCount = 12,
}: Setup = {}) {
  const onChange = vi.fn<(hours: number) => void>()
  const onReset = vi.fn()
  const onRetry = vi.fn()
  render(
    <ForecastSlider
      offsetHours={offsetHours}
      onChange={onChange}
      onReset={onReset}
      plannedDeparture={PLANNED}
      timeline={timeline}
      onRetry={onRetry}
      unavailableCount={unavailableCount}
      totalCount={totalCount}
    />,
  )
  return { onChange, onReset, onRetry }
}

const slider = () => screen.getByRole('slider', { name: 'Hours after the planned departure' })
const timeAt = (hours: number) => formatDateTime(addHours(PLANNED, hours))

describe('ForecastSlider', () => {
  it('is a 0 to 48 hour slider in whole hours', () => {
    setup({ offsetHours: 5 })

    expect(slider()).toHaveAttribute('min', '0')
    expect(slider()).toHaveAttribute('max', '48')
    expect(slider()).toHaveAttribute('step', '1')
    expect(slider()).toHaveValue('5')
  })

  it('marks every six hours', () => {
    setup()

    for (const label of ['0', '6 h', '12 h', '18 h', '24 h', '30 h', '36 h', '42 h', '48 h']) {
      expect(screen.getByText(label)).toBeInTheDocument()
    }
  })

  it('says the planned departure in words at 0 hours', () => {
    setup()

    expect(screen.getByText(/Planned departure:/)).toBeInTheDocument()
    expect(screen.getByText(timeAt(0))).toBeInTheDocument()
    expect(slider()).toHaveAttribute('aria-valuetext', `Planned departure, ${timeAt(0)}`)
  })

  it('says how much later the truck leaves, and when, at any other hour', () => {
    setup({ offsetHours: 6 })

    expect(screen.getByText(/Leaving 6 h later:/)).toBeInTheDocument()
    expect(screen.getByText(timeAt(6))).toBeInTheDocument()
    expect(slider()).toHaveAttribute(
      'aria-valuetext',
      `6 hours after the planned departure, ${timeAt(6)}`,
    )
  })

  it('uses the singular for one hour', () => {
    setup({ offsetHours: 1 })

    expect(slider()).toHaveAttribute(
      'aria-valuetext',
      `1 hour after the planned departure, ${timeAt(1)}`,
    )
  })

  it('reports the hour the user picks', () => {
    const { onChange } = setup()

    fireEvent.change(slider(), { target: { value: '18' } })

    expect(onChange).toHaveBeenCalledExactlyOnceWith(18)
  })

  it('can be moved one hour at a time from the keyboard', async () => {
    const { onChange } = setup({ offsetHours: 10 })

    slider().focus()
    await userEvent.keyboard('{ArrowRight}')

    expect(onChange).toHaveBeenCalledExactlyOnceWith(11)
  })

  it('goes back to the planned departure with the button, which is off at 0', async () => {
    const { onReset } = setup({ offsetHours: 20 })

    await userEvent.click(screen.getByRole('button', { name: 'Back to planned departure' }))

    expect(onReset).toHaveBeenCalledTimes(1)
  })

  it('has nothing to go back to at 0 hours', () => {
    setup()

    expect(screen.getByRole('button', { name: 'Back to planned departure' })).toBeDisabled()
  })

  it('states what the shift does not model', () => {
    setup({ offsetHours: 3 })

    expect(screen.getByText(NOTE)).toBeInTheDocument()
  })

  describe('while the forecast loads', () => {
    it('disables the slider and says so', () => {
      setup({ timeline: { status: 'loading' } })

      expect(slider()).toBeDisabled()
      expect(screen.getByRole('status')).toHaveTextContent('Loading the 48-hour forecast…')
      expect(screen.queryByText(NOTE)).not.toBeInTheDocument()
    })
  })

  describe('when the forecast cannot be loaded', () => {
    const failed: ForecastTimelineState = {
      status: 'error',
      code: 'upstream_timeout',
      message: 'The weather service took too long to answer.',
    }

    it('says what happened and that the slider stays put', () => {
      setup({ timeline: failed })

      const alert = screen.getByRole('alert')
      expect(alert).toHaveTextContent('The 48-hour forecast could not be loaded')
      expect(alert).toHaveTextContent('The weather service took too long to answer.')
      expect(alert).toHaveTextContent('stays on the planned departure')
      expect(slider()).toBeDisabled()
    })

    it('offers to try again', async () => {
      const { onRetry } = setup({ timeline: failed })

      await userEvent.click(screen.getByRole('button', { name: 'Try again' }))

      expect(onRetry).toHaveBeenCalledTimes(1)
    })

    it('does not offer to try again when the same request would be refused again', () => {
      setup({
        timeline: {
          status: 'error',
          code: 'validation_error',
          message: 'At most 300 checkpoints are allowed. Choose a longer checkpoint interval.',
        },
      })

      expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
      expect(screen.getByRole('alert')).toHaveTextContent('longer checkpoint interval')
    })
  })

  describe('when part of the forecast is missing at the chosen time', () => {
    it('says nothing when every checkpoint has a forecast', () => {
      setup({ offsetHours: 12, unavailableCount: 0 })

      expect(screen.queryByText(/No weather forecast is available/)).not.toBeInTheDocument()
    })

    it('counts the checkpoints without one and says they are not Low', () => {
      setup({ offsetHours: 47, unavailableCount: 4, totalCount: 12 })

      const note = screen.getByRole('note')
      expect(note).toHaveTextContent('4 of 12 checkpoints')
      expect(note).toHaveTextContent('never as Low risk')
    })

    it('says plainly when there is no forecast at all', () => {
      setup({ offsetHours: 48, unavailableCount: 12, totalCount: 12 })

      expect(screen.getByRole('note')).toHaveTextContent(
        'No weather forecast is available for any checkpoint at this time',
      )
    })
  })
})
