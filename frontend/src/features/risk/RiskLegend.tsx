import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { RISK_KEYS } from '../../types/trip'
import {
  RISK_LABELS,
  RISK_STYLES,
  UNASSESSED_LABEL,
  UNASSESSED_STYLE,
  type RiskStyle,
} from './riskLevels'

function Swatch({ style, mark }: { style: RiskStyle; mark: string }) {
  return (
    <Box
      aria-hidden
      sx={{
        width: 22,
        height: 22,
        borderRadius: '50%',
        display: 'grid',
        placeItems: 'center',
        fontSize: 12,
        fontWeight: 700,
        bgcolor: style.background,
        color: style.color,
        flexShrink: 0,
      }}
    >
      {mark}
    </Box>
  )
}

/** What the marker colours and numbers mean. Colour is paired with the score and the name, never alone. */
export function RiskLegend() {
  return (
    <Stack
      component="ul"
      aria-label="Risk legend"
      direction="row"
      useFlexGap
      spacing={2}
      sx={{ listStyle: 'none', p: 0, m: 0, flexWrap: 'wrap', alignItems: 'center' }}
    >
      {RISK_KEYS.map((key, index) => (
        <Stack
          key={key}
          component="li"
          direction="row"
          spacing={0.75}
          sx={{ alignItems: 'center' }}
        >
          <Swatch style={RISK_STYLES[key]} mark={String(index + 1)} />
          <Typography variant="body2">{RISK_LABELS[key]}</Typography>
        </Stack>
      ))}
      <Stack component="li" direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
        <Swatch style={UNASSESSED_STYLE} mark="?" />
        <Typography variant="body2">{UNASSESSED_LABEL}</Typography>
      </Stack>
    </Stack>
  )
}
