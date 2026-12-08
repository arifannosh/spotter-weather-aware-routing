import { describe, expect, it } from 'vitest'
import {
  NOT_AVAILABLE,
  formatAverageRisk,
  formatDateTime,
  formatDuration,
  formatMiles,
  formatPrecipitation,
  formatWeight,
  formatWind,
} from './format'

describe('format', () => {
  it('formats miles to one decimal', () => {
    expect(formatMiles(312.04)).toBe('312.0 mi')
    expect(formatMiles(0.5)).toBe('0.5 mi')
  })

  it('formats durations in hours and minutes', () => {
    expect(formatDuration(19_440)).toBe('5 h 24 min')
    expect(formatDuration(3_600)).toBe('1 h 00 min')
    expect(formatDuration(2_700)).toBe('45 min')
  })

  it('formats weight with thousands separators', () => {
    expect(formatWeight(35_000)).toBe('35,000 lb')
  })

  it('formats weather values without trailing zeros', () => {
    expect(formatWind(21.748)).toBe('21.748 mph')
    expect(formatWind(10)).toBe('10 mph')
    expect(formatWind(0)).toBe('0 mph')
    expect(formatPrecipitation(0.126)).toBe('0.126 in/h')
    expect(formatPrecipitation(0)).toBe('0 in/h')
  })

  it('shows a dash, never a zero, for a missing value', () => {
    expect(formatWind(null)).toBe(NOT_AVAILABLE)
    expect(formatPrecipitation(null)).toBe(NOT_AVAILABLE)
    expect(formatAverageRisk(null)).toBe(NOT_AVAILABLE)
  })

  it('formats the average risk on its 1 to 5 scale', () => {
    expect(formatAverageRisk(1.25)).toBe('1.25 / 5')
  })

  it('names the time zone so a time is never ambiguous', () => {
    expect(formatDateTime('2026-12-08T15:10:00Z', 'UTC')).toBe('Dec 8, 3:10 PM UTC')
    expect(formatDateTime('2026-12-08T15:10:00Z', 'America/Chicago')).toBe('Dec 8, 9:10 AM CST')
  })

  it('does not throw on an invalid date', () => {
    expect(formatDateTime('not a date')).toBe(NOT_AVAILABLE)
  })
})
