import type { TripAnalysis } from '../../types/trip'
import type { TripAnalysisState } from './useTripAnalysis'

export type StatusTone = 'neutral' | 'progress' | 'good' | 'warning' | 'error'

export interface TripStatus {
  label: string
  tone: StatusTone
}

/**
 * The one-line trip status shown in the header, taken from where the analysis stands. `shown` is the trip
 * at the forecast hour on the slider; when given, the status describes that hour so the header never
 * disagrees with the rest of the screen.
 */
export function tripStatusOf(state: TripAnalysisState, shown?: TripAnalysis | null): TripStatus {
  switch (state.status) {
    case 'idle':
      return { label: 'No trip planned', tone: 'neutral' }
    case 'loading':
      return { label: 'Analysing routes…', tone: 'progress' }
    case 'error':
      return { label: 'Analysis failed', tone: 'error' }
    case 'success': {
      const analysis = shown ?? state.analysis
      const { recommendation } = analysis
      switch (recommendation.status) {
        case 'recommended': {
          const route = analysis.routes.find((r) => r.routeId === recommendation.recommendedRouteId)
          return { label: route ? `Recommended: ${route.name}` : 'Route recommended', tone: 'good' }
        }
        case 'no_safe_route':
          return { label: 'No safe route', tone: 'error' }
        case 'weather_unavailable':
          return { label: 'Weather unavailable', tone: 'warning' }
      }
    }
  }
}
