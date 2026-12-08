import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from './App'
import { fetchHealth } from './services/healthService'

vi.mock('./services/healthService', () => ({ fetchHealth: vi.fn() }))

describe('App', () => {
  it('renders the dashboard: header, trip form and the backend status card', async () => {
    vi.mocked(fetchHealth).mockResolvedValue({ status: 'ok', service: 'truck-routing-api' })

    render(<App />)

    expect(
      screen.getByRole('heading', { level: 1, name: 'Weather-Aware Truck Routing' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Plan a trip' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Generate routes' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Backend status' })).toBeInTheDocument()
    expect(await screen.findByText('Online')).toBeInTheDocument()
  })
})
