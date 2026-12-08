import {
  CHECKPOINT_INTERVALS,
  MAX_LOAD_WEIGHT_LB,
  type CheckpointInterval,
  type TripRequest,
} from '../../types/trip'

/** The values behind the trip form. Strings stay strings until validation, so the user's typing is never rewritten. */
export interface TripFormValues {
  origin: string
  destination: string
  /** `yyyy-mm-dd`, the user's local calendar date. */
  departureDate: string
  /** `hh:mm`, the user's local time. */
  departureTime: string
  loadWeightLb: string
  checkpointIntervalMiles: CheckpointInterval
}

export type TripFormField = 'origin' | 'destination' | 'departureTime' | 'loadWeightLb'
export type TripFormErrors = Partial<Record<TripFormField, string>>

export const DEFAULT_CHECKPOINT_INTERVAL: CheckpointInterval = 25

// These mirror the backend's rules, so a problem is caught in the form instead of after a round trip.
export const MAX_ADDRESS_LENGTH = 200
export const PAST_DEPARTURE_GRACE_MS = 5 * 60 * 1000
export const MAX_DEPARTURE_DAYS_AHEAD = 16

const pad = (n: number) => String(n).padStart(2, '0')

function localDate(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function localTime(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** Blank addresses and load weight (the user must give them), departing at the next whole hour. */
export function defaultFormValues(now: Date = new Date()): TripFormValues {
  const nextHour = new Date(now)
  nextHour.setMinutes(0, 0, 0)
  nextHour.setHours(nextHour.getHours() + 1)
  return {
    origin: '',
    destination: '',
    departureDate: localDate(nextHour),
    departureTime: localTime(nextHour),
    loadWeightLb: '',
    checkpointIntervalMiles: DEFAULT_CHECKPOINT_INTERVAL,
  }
}

export function isCheckpointInterval(value: number): value is CheckpointInterval {
  return CHECKPOINT_INTERVALS.some((interval) => interval === value)
}

/** The departure as an exact instant, or null if the date or time is missing or not a real moment. */
export function departureInstant(date: string, time: string): Date | null {
  const dateMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date)
  const timeMatch = /^(\d{2}):(\d{2})$/.exec(time)
  if (!dateMatch || !timeMatch) return null
  const [year, month, day, hour, minute] = [...dateMatch.slice(1), ...timeMatch.slice(1)].map(
    Number,
  )
  if (
    year === undefined ||
    month === undefined ||
    day === undefined ||
    hour === undefined ||
    minute === undefined
  ) {
    return null
  }
  const moment = new Date(year, month - 1, day, hour, minute)
  // Reject dates that roll over (such as 31 February), which `Date` would silently accept.
  const real =
    moment.getFullYear() === year &&
    moment.getMonth() === month - 1 &&
    moment.getDate() === day &&
    moment.getHours() === hour &&
    moment.getMinutes() === minute
  return real ? moment : null
}

function parseLoadWeight(text: string): number | null {
  const cleaned = text.trim().replace(/,/g, '')
  if (cleaned === '' || !/^\d+(\.\d+)?$/.test(cleaned)) return null
  const value = Number(cleaned)
  return Number.isFinite(value) ? value : null
}

export interface TripFormResult {
  errors: TripFormErrors
  /** Present only when there are no errors. */
  request: TripRequest | null
}

export function validateTripForm(values: TripFormValues, now: Date = new Date()): TripFormResult {
  const errors: TripFormErrors = {}

  for (const [field, label] of [
    ['origin', 'an origin'],
    ['destination', 'a destination'],
  ] as const) {
    const text = values[field].trim()
    if (text === '') errors[field] = `Enter ${label}.`
    else if (text.length > MAX_ADDRESS_LENGTH)
      errors[field] = `Keep this under ${MAX_ADDRESS_LENGTH} characters.`
  }

  const departure = departureInstant(values.departureDate, values.departureTime)
  if (departure === null) {
    errors.departureTime = 'Enter a departure date and time.'
  } else if (departure.getTime() < now.getTime() - PAST_DEPARTURE_GRACE_MS) {
    errors.departureTime = 'The departure time cannot be in the past.'
  } else if (departure.getTime() > now.getTime() + MAX_DEPARTURE_DAYS_AHEAD * 24 * 60 * 60 * 1000) {
    errors.departureTime = `Choose a departure within the next ${MAX_DEPARTURE_DAYS_AHEAD} days. Weather forecasts do not reach further.`
  }

  const load = parseLoadWeight(values.loadWeightLb)
  if (load === null) {
    errors.loadWeightLb =
      'Enter the load weight in pounds (a number, 0 or more). It changes the wind rules, so it is required.'
  } else if (load > MAX_LOAD_WEIGHT_LB) {
    errors.loadWeightLb = `Load weight cannot be more than ${MAX_LOAD_WEIGHT_LB.toLocaleString('en-US')} lb.`
  }

  if (Object.keys(errors).length > 0 || departure === null || load === null)
    return { errors, request: null }

  return {
    errors,
    request: {
      origin: values.origin.trim(),
      destination: values.destination.trim(),
      departureTime: departure.toISOString(),
      loadWeightLb: load,
      checkpointIntervalMiles: values.checkpointIntervalMiles,
    },
  }
}
