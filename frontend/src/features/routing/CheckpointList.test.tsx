import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { CheckpointList } from './CheckpointList'

const checkpoints = makeAnalysis().routes[0]?.checkpoints ?? []

describe('CheckpointList', () => {
  it('has a button per checkpoint that names its distance and risk in words', () => {
    render(
      <CheckpointList checkpoints={checkpoints} selectedCheckpointId={null} onSelect={vi.fn()} />,
    )

    const names = screen.getAllByRole('button').map((b) => b.textContent)
    expect(names).toEqual([
      'Checkpoint at25 miLow',
      'Checkpoint at50 miModerate',
      'Checkpoint at75 miNo Travel',
      'Checkpoint at100 miLow',
    ])
    // The visible words ("25 mi", "Low") are inside the accessible name, as WCAG 2.5.3 requires.
    expect(screen.getAllByRole('button')[0]).toHaveAccessibleName('Checkpoint at 25 mi Low')
  })

  it('shows a checkpoint with no forecast as "No forecast", not Low', () => {
    const unknown = makeAnalysis('weather_unavailable').routes[0]?.checkpoints ?? []
    render(<CheckpointList checkpoints={unknown} selectedCheckpointId={null} onSelect={vi.fn()} />)

    const buttons = screen.getAllByRole('button')
    expect(buttons).toHaveLength(4)
    for (const button of buttons) expect(button).toHaveAccessibleName(/ No forecast$/)
  })

  it('marks the selected checkpoint', () => {
    render(
      <CheckpointList
        checkpoints={checkpoints}
        selectedCheckpointId="route-1-cp-2"
        onSelect={vi.fn()}
      />,
    )

    expect(screen.getAllByRole('button').map((b) => b.getAttribute('aria-pressed'))).toEqual([
      'false',
      'true',
      'false',
      'false',
    ])
  })

  it('reports the chosen checkpoint', async () => {
    const onSelect = vi.fn()
    render(
      <CheckpointList checkpoints={checkpoints} selectedCheckpointId={null} onSelect={onSelect} />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Checkpoint at 75 mi No Travel' }))

    expect(onSelect).toHaveBeenCalledWith('route-1-cp-3')
  })
})
