import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { RISK_KEYS } from '../../types/trip'
import {
  RISK_LABELS,
  RISK_STYLES,
  UNASSESSED_LABEL,
  UNASSESSED_STYLE,
  milesAtLevel,
  riskLabel,
  riskStyle,
} from './riskLevels'

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16) / 255)
  const [r = 0, g = 0, b = 0] = channels.map((c) =>
    c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  )
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(foreground: string, background: string): number {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a)
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05)
}

describe('risk colours', () => {
  it('uses the colours from the brief', () => {
    expect(RISK_STYLES.low.background).toBe('#2e7d32') // green
    expect(RISK_STYLES.moderate.background).toBe('#fbc02d') // yellow
    expect(RISK_STYLES.high.background).toBe('#fb8c00') // orange
    expect(RISK_STYLES.severe.background).toBe('#d32f2f') // red
    expect(RISK_STYLES.no_travel.background).toBe('#7f0000') // dark red
  })

  it.each([...RISK_KEYS])(
    'keeps readable text on the %s colour (contrast at least 4.5:1)',
    (key) => {
      const { background, color } = RISK_STYLES[key]

      expect(contrast(color, background)).toBeGreaterThanOrEqual(4.5)
    },
  )

  it('keeps readable text on the no-forecast colour', () => {
    expect(contrast(UNASSESSED_STYLE.color, UNASSESSED_STYLE.background)).toBeGreaterThanOrEqual(
      4.5,
    )
  })

  it('gives every level a different colour, and the no-forecast grey is none of them', () => {
    const colours = [
      ...RISK_KEYS.map((key) => RISK_STYLES[key].background),
      UNASSESSED_STYLE.background,
    ]

    expect(new Set(colours).size).toBe(colours.length)
  })
})

describe('riskStyle and riskLabel', () => {
  it('treats a missing level as "No forecast", never as Low', () => {
    expect(riskLabel(null)).toBe(UNASSESSED_LABEL)
    expect(riskStyle(null)).toBe(UNASSESSED_STYLE)
    expect(riskStyle(null)).not.toBe(RISK_STYLES.low)
  })

  it('labels each level in words', () => {
    const analysis = makeAnalysis()
    const level = analysis.routes[0]?.checkpoints[2]?.risk.level ?? null

    expect(riskLabel(level)).toBe('No Travel')
    expect(RISK_LABELS.no_travel).toBe('No Travel')
  })
})

describe('milesAtLevel', () => {
  it('reads the miles for each level of a route summary', () => {
    const summary = makeAnalysis().routes[0]?.riskSummary
    if (!summary) throw new Error('fixture has no route')

    expect(RISK_KEYS.map((key) => milesAtLevel(summary, key))).toEqual([50, 25, 0, 0, 25])
  })
})
