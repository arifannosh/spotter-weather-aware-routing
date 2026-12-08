import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { fetchHealth } from '../../services/healthService'
import { HealthStatusCard } from './HealthStatusCard'

vi.mock('../../services/healthService', () => ({ fetchHealth: vi.fn() }))

const fetchHealthMock = vi.mocked(fetchHealth)

describe('HealthStatusCard', () => {
  beforeEach(() => {
    fetchHealthMock.mockReset()
  })

  it('shows a loading message, then the online status and service name', async () => {
    fetchHealthMock.mockResolvedValue({ status: 'ok', service: 'truck-routing-api' })

    render(<HealthStatusCard />)

    expect(screen.getByText('Checking backend…')).toBeInTheDocument()
    expect(await screen.findByText('Online')).toBeInTheDocument()
    expect(screen.getByText('truck-routing-api')).toBeInTheDocument()
  })

  it('shows the raw status when the backend reports something other than ok', async () => {
    fetchHealthMock.mockResolvedValue({ status: 'degraded', service: 'truck-routing-api' })

    render(<HealthStatusCard />)

    expect(await screen.findByText('degraded')).toBeInTheDocument()
    expect(screen.queryByText('Online')).not.toBeInTheDocument()
  })

  it('shows the error and recovers when Retry is pressed', async () => {
    fetchHealthMock
      .mockRejectedValueOnce(new ApiError('Unable to reach the server.', { code: 'network_error' }))
      .mockResolvedValueOnce({ status: 'ok', service: 'truck-routing-api' })

    render(<HealthStatusCard />)

    expect(await screen.findByText('Unable to reach the server.')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Online')).toBeInTheDocument()
    expect(fetchHealthMock).toHaveBeenCalledTimes(2)
  })

  it('shows a generic message for an unexpected (non-ApiError) failure', async () => {
    fetchHealthMock.mockRejectedValue(new Error('boom: internal detail'))

    render(<HealthStatusCard />)

    expect(await screen.findByText('An unexpected error occurred.')).toBeInTheDocument()
    expect(screen.queryByText(/internal detail/)).not.toBeInTheDocument()
  })
})
