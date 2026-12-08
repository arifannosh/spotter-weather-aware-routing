import type { RiskKey, RiskLevel, RouteRiskSummary } from '../../types/trip'

export interface RiskStyle {
  background: string
  /** Text colour chosen to keep at least 4.5:1 contrast on `background` (checked in tests). */
  color: string
}

/** Colours from the brief: Low green, Moderate yellow, High orange, Severe red, No Travel dark red. */
export const RISK_STYLES: Record<RiskKey, RiskStyle> = {
  low: { background: '#2e7d32', color: '#ffffff' },
  moderate: { background: '#fbc02d', color: '#212121' },
  high: { background: '#fb8c00', color: '#212121' },
  severe: { background: '#d32f2f', color: '#ffffff' },
  no_travel: { background: '#7f0000', color: '#ffffff' },
}

/** Grey, deliberately unlike every risk colour: "no forecast" must never look like Low. */
export const UNASSESSED_STYLE: RiskStyle = { background: '#616161', color: '#ffffff' }

export const UNASSESSED_LABEL = 'No forecast'

export function riskStyle(level: RiskLevel | null): RiskStyle {
  return level === null ? UNASSESSED_STYLE : RISK_STYLES[level.key]
}

export function riskLabel(level: RiskLevel | null): string {
  return level === null ? UNASSESSED_LABEL : level.label
}

export const RISK_LABELS: Record<RiskKey, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No Travel',
}

/** Miles at one level of a route, in the order they should be listed (lowest risk first). */
export function milesAtLevel(summary: RouteRiskSummary, key: RiskKey): number {
  switch (key) {
    case 'low':
      return summary.lowMiles
    case 'moderate':
      return summary.moderateMiles
    case 'high':
      return summary.highMiles
    case 'severe':
      return summary.severeMiles
    case 'no_travel':
      return summary.noTravelMiles
  }
}
