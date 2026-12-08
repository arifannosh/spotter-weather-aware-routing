import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { HeatmapControls } from './HeatmapControls'
import type { HeatSelection } from './heatLayers'

function setup(selection: HeatSelection = 'wind') {
  const onChange = vi.fn<(selection: HeatSelection) => void>()
  render(<HeatmapControls selection={selection} onChange={onChange} />)
  return onChange
}

const button = (name: string) => screen.getByRole('button', { name })

describe('HeatmapControls', () => {
  it('offers wind, rain and snow, and a way to turn the heatmap off', () => {
    setup()

    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Off',
      'Wind',
      'Rain',
      'Snow',
    ])
    expect(screen.getByRole('group', { name: 'Heatmap layer' })).toBeInTheDocument()
  })

  it('shows which layer is on', () => {
    setup('rain')

    expect(button('Rain')).toHaveAttribute('aria-pressed', 'true')
    expect(button('Wind')).toHaveAttribute('aria-pressed', 'false')
  })

  it('switches layer', async () => {
    const onChange = setup('wind')

    await userEvent.click(button('Snow'))

    expect(onChange).toHaveBeenCalledExactlyOnceWith('snow')
  })

  it('turns the heatmap off', async () => {
    const onChange = setup('wind')

    await userEvent.click(button('Off'))

    expect(onChange).toHaveBeenCalledExactlyOnceWith('off')
  })

  it('keeps the layer when the active button is clicked again', async () => {
    const onChange = setup('wind')

    await userEvent.click(button('Wind'))

    expect(onChange).not.toHaveBeenCalled()
  })
})
