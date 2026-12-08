import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RiskLegend } from './RiskLegend'

describe('RiskLegend', () => {
  it('lists every level with its score, plus "No forecast"', () => {
    render(<RiskLegend />)

    const items = within(screen.getByRole('list', { name: 'Risk legend' })).getAllByRole('listitem')
    expect(items.map((item) => item.textContent)).toEqual([
      '1Low',
      '2Moderate',
      '3High',
      '4Severe',
      '5No Travel',
      '?No forecast',
    ])
  })
})
