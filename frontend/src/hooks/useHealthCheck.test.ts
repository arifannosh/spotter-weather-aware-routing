import { renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchHealth } from '../services/healthService'
import { useHealthCheck } from './useHealthCheck'

vi.mock('../services/healthService', () => ({ fetchHealth: vi.fn() }))

const fetchHealthMock = vi.mocked(fetchHealth)

describe('useHealthCheck', () => {
  beforeEach(() => {
    fetchHealthMock.mockReset()
  })

  it('starts in the loading state', () => {
    fetchHealthMock.mockReturnValue(new Promise(() => undefined))

    const { result } = renderHook(() => useHealthCheck())

    expect(result.current.state).toEqual({ status: 'loading' })
  })

  it('aborts the in-flight request when the component unmounts', () => {
    fetchHealthMock.mockReturnValue(new Promise(() => undefined))

    const { unmount } = renderHook(() => useHealthCheck())
    const signal = fetchHealthMock.mock.calls[0]?.[0]

    expect(signal?.aborted).toBe(false)
    unmount()
    expect(signal?.aborted).toBe(true)
  })
})
