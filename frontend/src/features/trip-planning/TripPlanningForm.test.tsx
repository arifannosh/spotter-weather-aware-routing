import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { TripRequest } from '../../types/trip'
import { TripPlanningForm } from './TripPlanningForm'

/** 10:20 on 8 December 2026 (local). The form's default departure is then 11:00 the same day. */
const NOW = () => new Date(2026, 11, 8, 10, 20)

function setup(props: { loading?: boolean; hasResults?: boolean } = {}) {
  const onGenerate = vi.fn<(request: TripRequest) => void>()
  render(
    <TripPlanningForm
      loading={false}
      hasResults={false}
      onGenerate={onGenerate}
      now={NOW}
      {...props}
    />,
  )
  return onGenerate
}

async function fillIn(origin = 'Chicago, IL', destination = 'Denver, CO', load = '35000') {
  await userEvent.type(screen.getByRole('combobox', { name: /Origin/ }), origin)
  await userEvent.type(screen.getByRole('combobox', { name: /Destination/ }), destination)
  // `type` refuses an empty string, and an empty load weight is a case worth testing.
  if (load !== '') await userEvent.type(screen.getByLabelText(/Load weight/), load)
}

const generate = () => screen.getByRole('button', { name: /Generate routes|Generating/ })
const interval = (miles: number) => screen.getByRole('button', { name: `${miles} mi` })

describe('TripPlanningForm', () => {
  it('has every input from the brief', () => {
    setup()

    expect(screen.getByRole('combobox', { name: /Origin/ })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: /Destination/ })).toBeInTheDocument()
    expect(screen.getByLabelText(/Departure date/)).toHaveValue('2026-12-08')
    expect(screen.getByLabelText(/Departure time/)).toHaveValue('11:00')
    expect(screen.getByLabelText(/Load weight/)).toHaveValue('')
    expect(interval(10)).toBeInTheDocument()
    expect(interval(25)).toBeInTheDocument()
    expect(interval(50)).toBeInTheDocument()
    expect(generate()).toBeEnabled()
  })

  it('starts on a 25 mile interval', () => {
    setup()

    expect(interval(10)).toHaveAttribute('aria-pressed', 'false')
    expect(interval(25)).toHaveAttribute('aria-pressed', 'true')
    expect(interval(50)).toHaveAttribute('aria-pressed', 'false')
  })

  it('sends the request when the form is complete', async () => {
    const onGenerate = setup()
    await fillIn()

    await userEvent.click(generate())

    expect(onGenerate).toHaveBeenCalledExactlyOnceWith({
      origin: 'Chicago, IL',
      destination: 'Denver, CO',
      departureTime: new Date(2026, 11, 8, 11, 0).toISOString(),
      loadWeightLb: 35000,
      checkpointIntervalMiles: 25,
    })
  })

  it('sends the departure that the user typed, as a local time', async () => {
    const onGenerate = setup()
    await fillIn()
    fireEvent.change(screen.getByLabelText(/Departure date/), { target: { value: '2026-12-10' } })
    fireEvent.change(screen.getByLabelText(/Departure time/), { target: { value: '06:45' } })

    await userEvent.click(generate())

    expect(onGenerate.mock.calls[0]?.[0].departureTime).toBe(
      new Date(2026, 11, 10, 6, 45).toISOString(),
    )
  })

  it('submits with the Enter key', async () => {
    const onGenerate = setup()
    await fillIn()

    await userEvent.type(screen.getByLabelText(/Load weight/), '{Enter}')

    expect(onGenerate).toHaveBeenCalledTimes(1)
  })

  describe('validation', () => {
    it('shows what is missing and sends nothing', async () => {
      const onGenerate = setup()

      await userEvent.click(generate())

      expect(onGenerate).not.toHaveBeenCalled()
      expect(screen.getByText('Enter an origin.')).toBeInTheDocument()
      expect(screen.getByText('Enter a destination.')).toBeInTheDocument()
      expect(screen.getByText(/Enter the load weight in pounds/)).toBeInTheDocument()
      expect(screen.getByLabelText(/Load weight/)).toBeInvalid()
    })

    it('does not make up a load weight', async () => {
      const onGenerate = setup()
      await fillIn('A', 'B', '')

      await userEvent.click(generate())

      expect(onGenerate).not.toHaveBeenCalled()
    })

    it('rejects a past departure', async () => {
      const onGenerate = setup()
      await fillIn()
      fireEvent.change(screen.getByLabelText(/Departure date/), { target: { value: '2026-12-07' } })

      await userEvent.click(generate())

      expect(onGenerate).not.toHaveBeenCalled()
      expect(screen.getByText('The departure time cannot be in the past.')).toBeInTheDocument()
    })

    it('rejects a weight above the limit', async () => {
      const onGenerate = setup()
      await fillIn('A', 'B', '250000')

      await userEvent.click(generate())

      expect(onGenerate).not.toHaveBeenCalled()
      expect(screen.getByText(/200,000 lb/)).toBeInTheDocument()
    })

    it('clears a message as soon as the user starts fixing that field', async () => {
      setup()
      await userEvent.click(generate())
      expect(screen.getByText('Enter an origin.')).toBeInTheDocument()

      await userEvent.type(screen.getByRole('combobox', { name: /Origin/ }), 'C')

      expect(screen.queryByText('Enter an origin.')).not.toBeInTheDocument()
      expect(screen.getByText('Enter a destination.')).toBeInTheDocument()
    })
  })

  describe('checkpoint interval', () => {
    it('changes the interval used in the next request', async () => {
      const onGenerate = setup()
      await fillIn()

      await userEvent.click(interval(50))
      expect(interval(50)).toHaveAttribute('aria-pressed', 'true')
      expect(onGenerate).not.toHaveBeenCalled() // nothing to regenerate yet

      await userEvent.click(generate())
      expect(onGenerate.mock.calls[0]?.[0].checkpointIntervalMiles).toBe(50)
    })

    it('regenerates the analysis straight away once results are on screen', async () => {
      const onGenerate = setup({ hasResults: true })
      await fillIn()

      await userEvent.click(interval(10))

      expect(onGenerate).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({ checkpointIntervalMiles: 10 }),
      )
    })

    it('regenerates again for each further change', async () => {
      const onGenerate = setup({ hasResults: true })
      await fillIn()

      await userEvent.click(interval(10))
      await userEvent.click(interval(50))

      expect(onGenerate.mock.calls.map(([request]) => request.checkpointIntervalMiles)).toEqual([
        10, 50,
      ])
    })

    it('does not regenerate when the chosen interval is clicked again', async () => {
      const onGenerate = setup({ hasResults: true })
      await fillIn()

      await userEvent.click(interval(25))

      expect(onGenerate).not.toHaveBeenCalled()
      expect(interval(25)).toHaveAttribute('aria-pressed', 'true')
    })

    it('shows the problem instead of regenerating when the form is no longer valid', async () => {
      const onGenerate = setup({ hasResults: true })

      await userEvent.click(interval(10))

      expect(onGenerate).not.toHaveBeenCalled()
      expect(screen.getByText('Enter an origin.')).toBeInTheDocument()
    })

    it('says that changing it updates the results, but only when there are results', () => {
      const { unmount } = render(
        <TripPlanningForm loading={false} hasResults onGenerate={vi.fn()} now={NOW} />,
      )
      expect(screen.getByText(/Changing this updates the results/)).toBeInTheDocument()
      unmount()

      setup()
      expect(screen.queryByText(/Changing this updates the results/)).not.toBeInTheDocument()
    })
  })

  describe('while loading', () => {
    it('disables Generate and says it is working', () => {
      setup({ loading: true })

      expect(generate()).toBeDisabled()
      expect(generate()).toHaveTextContent('Generating…')
    })

    it('still lets the interval be changed, which restarts the analysis', async () => {
      const onGenerate = setup({ loading: true, hasResults: true })
      await fillIn()

      await userEvent.click(interval(50))

      expect(onGenerate).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({ checkpointIntervalMiles: 50 }),
      )
    })

    it('does not send a second request when the form is submitted with Enter', async () => {
      const onGenerate = setup({ loading: true })
      await fillIn()

      await userEvent.type(screen.getByLabelText(/Load weight/), '{Enter}')

      expect(onGenerate).not.toHaveBeenCalled()
    })
  })
})
