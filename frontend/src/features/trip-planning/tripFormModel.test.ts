import { describe, expect, it } from 'vitest'
import {
  defaultFormValues,
  departureInstant,
  isCheckpointInterval,
  validateTripForm,
  type TripFormValues,
} from './tripFormModel'

/** 10:20 on 8 December 2026, in whatever time zone the test runs in. */
const NOW = new Date(2026, 11, 8, 10, 20)

function valid(overrides: Partial<TripFormValues> = {}): TripFormValues {
  return {
    origin: 'Chicago, IL',
    destination: 'Denver, CO',
    departureDate: '2026-12-08',
    departureTime: '12:30',
    loadWeightLb: '35000',
    checkpointIntervalMiles: 25,
    ...overrides,
  }
}

describe('defaultFormValues', () => {
  it('leaves the addresses and load weight blank, because only the user knows them', () => {
    const values = defaultFormValues(NOW)

    expect(values.origin).toBe('')
    expect(values.destination).toBe('')
    expect(values.loadWeightLb).toBe('')
  })

  it('departs at the next whole hour, in local time', () => {
    const values = defaultFormValues(NOW)

    expect(values.departureDate).toBe('2026-12-08')
    expect(values.departureTime).toBe('11:00')
  })

  it('rolls over midnight into the next day', () => {
    const values = defaultFormValues(new Date(2026, 11, 31, 23, 40))

    expect(values.departureDate).toBe('2027-01-01')
    expect(values.departureTime).toBe('00:00')
  })

  it('starts on a 25 mile interval and passes its own validation once the blanks are filled', () => {
    const values = defaultFormValues(NOW)
    expect(values.checkpointIntervalMiles).toBe(25)

    const result = validateTripForm(
      { ...values, origin: 'A', destination: 'B', loadWeightLb: '1000' },
      NOW,
    )
    expect(result.errors).toEqual({})
  })
})

describe('validateTripForm', () => {
  it('builds a request with the departure as an exact instant', () => {
    const { errors, request } = validateTripForm(valid(), NOW)

    expect(errors).toEqual({})
    expect(request).toEqual({
      origin: 'Chicago, IL',
      destination: 'Denver, CO',
      departureTime: new Date(2026, 11, 8, 12, 30).toISOString(),
      loadWeightLb: 35000,
      checkpointIntervalMiles: 25,
    })
  })

  it('trims the addresses', () => {
    const { request } = validateTripForm(
      valid({ origin: '  Chicago, IL ', destination: ' Denver ' }),
      NOW,
    )

    expect(request).toMatchObject({ origin: 'Chicago, IL', destination: 'Denver' })
  })

  it('passes the chosen interval through', () => {
    for (const interval of [10, 25, 50] as const) {
      const { request } = validateTripForm(valid({ checkpointIntervalMiles: interval }), NOW)
      expect(request?.checkpointIntervalMiles).toBe(interval)
    }
  })

  it('asks for a missing origin and destination, and returns no request', () => {
    const { errors, request } = validateTripForm(valid({ origin: '  ', destination: '' }), NOW)

    expect(errors.origin).toMatch(/origin/i)
    expect(errors.destination).toMatch(/destination/i)
    expect(request).toBeNull()
  })

  it('rejects an address longer than the backend accepts', () => {
    const { errors } = validateTripForm(valid({ origin: 'x'.repeat(201) }), NOW)

    expect(errors.origin).toMatch(/200/)
  })

  describe('departure', () => {
    it('rejects a time that has passed', () => {
      const { errors } = validateTripForm(valid({ departureTime: '09:00' }), NOW)

      expect(errors.departureTime).toMatch(/past/i)
    })

    it('allows a few minutes in the past, to cover the time taken to fill in the form', () => {
      expect(validateTripForm(valid({ departureTime: '10:16' }), NOW).errors).toEqual({})
      expect(validateTripForm(valid({ departureTime: '10:14' }), NOW).errors.departureTime).toMatch(
        /past/i,
      )
    })

    it('allows up to 16 days ahead and no further, matching the forecast range', () => {
      expect(
        validateTripForm(valid({ departureDate: '2026-12-24', departureTime: '10:20' }), NOW)
          .errors,
      ).toEqual({})
      expect(
        validateTripForm(valid({ departureDate: '2026-12-24', departureTime: '10:21' }), NOW).errors
          .departureTime,
      ).toMatch(/16 days/)
    })

    it.each([
      ['an empty date', { departureDate: '' }],
      ['an empty time', { departureTime: '' }],
      ['a date that does not exist', { departureDate: '2026-02-31' }],
      ['a time that does not exist', { departureTime: '25:00' }],
      ['text instead of a date', { departureDate: 'tomorrow' }],
    ])('rejects %s', (_name, overrides) => {
      const { errors } = validateTripForm(valid(overrides), NOW)

      expect(errors.departureTime).toMatch(/date and time/i)
    })
  })

  describe('load weight', () => {
    it.each([
      ['35000', 35000],
      ['35,000', 35000],
      [' 35000 ', 35000],
      ['0', 0],
      ['200000', 200000],
      ['42500.5', 42500.5],
    ])('accepts %s', (text, expected) => {
      const { errors, request } = validateTripForm(valid({ loadWeightLb: text }), NOW)

      expect(errors.loadWeightLb).toBeUndefined()
      expect(request?.loadWeightLb).toBe(expected)
    })

    it.each(['', '   ', 'heavy', '-5', '1e5', '35 000', '12abc', '.'])('rejects %j', (text) => {
      const { errors, request } = validateTripForm(valid({ loadWeightLb: text }), NOW)

      expect(errors.loadWeightLb).toMatch(/load weight/i)
      expect(request).toBeNull()
    })

    it('rejects a weight above the limit and says what the limit is', () => {
      const { errors } = validateTripForm(valid({ loadWeightLb: '200001' }), NOW)

      expect(errors.loadWeightLb).toContain('200,000')
    })

    it('never fills in a default weight', () => {
      expect(validateTripForm(valid({ loadWeightLb: '' }), NOW).request).toBeNull()
    })
  })

  it('reports every problem at once', () => {
    const { errors } = validateTripForm(
      valid({ origin: '', destination: '', departureTime: '', loadWeightLb: '' }),
      NOW,
    )

    expect(Object.keys(errors).sort()).toEqual([
      'departureTime',
      'destination',
      'loadWeightLb',
      'origin',
    ])
  })
})

describe('departureInstant', () => {
  it('returns the local moment for a real date and time', () => {
    expect(departureInstant('2026-12-08', '12:30')?.getTime()).toBe(
      new Date(2026, 11, 8, 12, 30).getTime(),
    )
  })

  it('returns null instead of rolling an impossible date forward', () => {
    expect(departureInstant('2026-04-31', '12:00')).toBeNull()
    expect(departureInstant('2026-13-01', '12:00')).toBeNull()
  })
})

describe('isCheckpointInterval', () => {
  it('accepts only the three offered intervals', () => {
    expect([10, 25, 50].every(isCheckpointInterval)).toBe(true)
    expect([0, 5, 15, 100].some(isCheckpointInterval)).toBe(false)
  })
})
