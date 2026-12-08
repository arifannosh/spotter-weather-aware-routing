import Chip from '@mui/material/Chip'
import type { RiskLevel } from '../../types/trip'
import { riskLabel, riskStyle } from './riskLevels'

interface RiskChipProps {
  /** `null` means the checkpoint has no forecast; it is shown grey and never as Low. */
  level: RiskLevel | null
  size?: 'small' | 'medium'
}

/** A risk level as text on its colour. The colour is never the only signal: the label is always shown. */
export function RiskChip({ level, size = 'small' }: RiskChipProps) {
  const { background, color } = riskStyle(level)
  return (
    <Chip
      size={size}
      label={riskLabel(level)}
      sx={{ bgcolor: background, color, fontWeight: 600, '& .MuiChip-label': { px: 1.25 } }}
    />
  )
}
