import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Typography from '@mui/material/Typography'
import { riskLabel, riskStyle } from '../risk/riskLevels'
import type { Checkpoint } from '../../types/trip'
import { screenReaderOnly } from '../../utils/screenReader'

interface CheckpointListProps {
  checkpoints: Checkpoint[]
  selectedCheckpointId: string | null
  onSelect: (checkpointId: string) => void
}

/**
 * Every checkpoint of the chosen route as a button, coloured by risk and labelled with its distance and
 * risk in words. It does the same job as clicking a map marker, so the dashboard works by keyboard and
 * without the map.
 */
export function CheckpointList({
  checkpoints,
  selectedCheckpointId,
  onSelect,
}: CheckpointListProps) {
  return (
    <Box
      component="ul"
      sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, listStyle: 'none', p: 0, m: 0 }}
    >
      {checkpoints.map((checkpoint) => {
        const { background, color } = riskStyle(checkpoint.risk.level)
        const selected = checkpoint.checkpointId === selectedCheckpointId
        const label = riskLabel(checkpoint.risk.level)
        const miles = `${Math.round(checkpoint.distanceFromOriginMiles)} mi`
        return (
          <li key={checkpoint.checkpointId}>
            <ButtonBase
              onClick={() => onSelect(checkpoint.checkpointId)}
              aria-pressed={selected}
              sx={{
                flexDirection: 'column',
                px: 1.25,
                py: 0.5,
                minWidth: 76,
                borderRadius: 1,
                bgcolor: background,
                color,
                outline: selected ? '3px solid' : 'none',
                outlineColor: 'text.primary',
                outlineOffset: 2,
              }}
            >
              {/* Read first, never seen: the visible "25 mi" and "Low" then sit inside the button's name. */}
              <Box component="span" sx={screenReaderOnly}>
                Checkpoint at
              </Box>
              <Typography variant="caption" sx={{ fontWeight: 700, lineHeight: 1.3 }}>
                {miles}
              </Typography>
              <Typography variant="caption" sx={{ lineHeight: 1.2 }}>
                {label}
              </Typography>
            </ButtonBase>
          </li>
        )
      })}
    </Box>
  )
}
