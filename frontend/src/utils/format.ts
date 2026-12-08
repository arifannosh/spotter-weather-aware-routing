/** Display formatting. Pure functions, so they are easy to test and reuse. */

const NO_VALUE = '—' // em dash, for a value that does not exist (never a made-up 0)

export function formatMiles(miles: number): string {
  return `${miles.toFixed(1)} mi`
}

export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours === 0) return `${minutes} min`
  return `${hours} h ${String(minutes).padStart(2, '0')} min`
}

export function formatWeight(pounds: number): string {
  return `${pounds.toLocaleString('en-US')} lb`
}

/** Up to three decimals with no trailing zeros, matching the precision the backend works at. */
function trimmed(value: number): string {
  return value.toFixed(3).replace(/\.?0+$/, '')
}

export function formatWind(mph: number | null): string {
  return mph === null ? NO_VALUE : `${trimmed(mph)} mph`
}

export function formatPrecipitation(inchesPerHour: number | null): string {
  return inchesPerHour === null ? NO_VALUE : `${trimmed(inchesPerHour)} in/h`
}

export function formatAverageRisk(score: number | null): string {
  return score === null ? NO_VALUE : `${score.toFixed(2)} / 5`
}

/**
 * A moment shown in the viewer's own time zone, with the zone named so it is never ambiguous.
 * `timeZone` exists for tests; leave it out in the app.
 */
export function formatDateTime(iso: string, timeZone?: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return NO_VALUE
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
    timeZone,
  }).format(date)
}

export const NOT_AVAILABLE = NO_VALUE
