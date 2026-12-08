import { riskStyle } from '../../features/risk/riskLevels'
import type { RiskLevel } from '../../types/trip'

interface CheckpointPinProps {
  /** `null` is a checkpoint with no forecast: grey with a question mark, never a risk colour. */
  level: RiskLevel | null
  selected: boolean
}

/** A round marker in the risk colour with the risk score inside, so colour is never the only signal. */
export function CheckpointPin({ level, selected }: CheckpointPinProps) {
  const { background, color } = riskStyle(level)
  const size = selected ? 36 : 28
  return (
    <div
      data-testid="checkpoint-pin"
      style={{
        width: size,
        height: size,
        borderRadius: '50%',
        background,
        color,
        display: 'grid',
        placeItems: 'center',
        font: `700 ${selected ? 16 : 14}px/1 system-ui, sans-serif`,
        border: '2px solid #ffffff',
        boxShadow: selected
          ? '0 0 0 3px #212121, 0 2px 6px rgba(0,0,0,0.5)'
          : '0 1px 4px rgba(0,0,0,0.5)',
        cursor: 'pointer',
      }}
    >
      {level === null ? '?' : level.score}
    </div>
  )
}

/** The start (A) and destination (B) markers: dark squares, shaped unlike the round checkpoint markers. */
export function EndpointPin({ letter }: { letter: 'A' | 'B' }) {
  return (
    <div
      data-testid="endpoint-pin"
      style={{
        width: 30,
        height: 30,
        borderRadius: 6,
        background: '#212121',
        color: '#ffffff',
        display: 'grid',
        placeItems: 'center',
        font: '700 15px/1 system-ui, sans-serif',
        border: '2px solid #ffffff',
        boxShadow: '0 1px 4px rgba(0,0,0,0.5)',
      }}
    >
      {letter}
    </div>
  )
}
