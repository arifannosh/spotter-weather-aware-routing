import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { RISK_KEYS, type RouteRiskSummary } from '../../types/trip'
import { formatMiles } from '../../utils/format'
import {
  RISK_LABELS,
  RISK_STYLES,
  UNASSESSED_LABEL,
  UNASSESSED_STYLE,
  milesAtLevel,
} from './riskLevels'

interface Segment {
  id: string
  label: string
  miles: number
  background: string
  striped: boolean
}

function segmentsOf(summary: RouteRiskSummary): Segment[] {
  const levels = RISK_KEYS.map((key) => ({
    id: key,
    label: RISK_LABELS[key],
    miles: milesAtLevel(summary, key),
    background: RISK_STYLES[key].background,
    striped: false,
  }))
  return [
    ...levels,
    {
      id: 'unknown',
      label: UNASSESSED_LABEL,
      miles: summary.unknownMiles,
      background: UNASSESSED_STYLE.background,
      striped: true,
    },
  ]
}

interface RiskMilesBarProps {
  summary: RouteRiskSummary
}

/** The route as one bar, split by how many miles sit at each risk level (and how many have no forecast). */
export function RiskMilesBar({ summary }: RiskMilesBarProps) {
  const segments = segmentsOf(summary)
  const total = segments.reduce((sum, s) => sum + s.miles, 0)
  const description = segments.map((s) => `${s.label} ${formatMiles(s.miles)}`).join(', ')

  return (
    <Box role="img" aria-label={`Miles by risk level: ${description}`}>
      <Box
        sx={{
          display: 'flex',
          height: 12,
          borderRadius: 1,
          overflow: 'hidden',
          bgcolor: 'action.hover',
        }}
      >
        {total > 0 &&
          segments
            .filter((s) => s.miles > 0)
            .map((s) => (
              <Box
                key={s.id}
                data-testid={`risk-bar-${s.id}`}
                sx={{
                  width: `${(s.miles / total) * 100}%`,
                  background: s.striped
                    ? `repeating-linear-gradient(45deg, ${s.background}, ${s.background} 4px, #bdbdbd 4px, #bdbdbd 8px)`
                    : s.background,
                }}
              />
            ))}
      </Box>
    </Box>
  )
}

/** The same numbers as text: every level is listed, including the ones with zero miles. */
export function RiskMilesList({ summary }: RiskMilesBarProps) {
  const segments = segmentsOf(summary).filter((s) => s.id !== 'unknown' || s.miles > 0)
  return (
    <Stack component="dl" spacing={0.25} sx={{ m: 0 }}>
      {segments.map((s) => (
        <Stack
          key={s.id}
          direction="row"
          sx={{ justifyContent: 'space-between', alignItems: 'center' }}
        >
          <Typography
            component="dt"
            variant="body2"
            sx={{ display: 'flex', alignItems: 'center', gap: 1 }}
          >
            <Box
              component="span"
              aria-hidden
              sx={{
                width: 10,
                height: 10,
                borderRadius: '50%',
                background: s.background,
                flexShrink: 0,
              }}
            />
            {s.label}
          </Typography>
          <Typography
            component="dd"
            variant="body2"
            sx={{ m: 0, fontVariantNumeric: 'tabular-nums' }}
          >
            {formatMiles(s.miles)}
          </Typography>
        </Stack>
      ))}
    </Stack>
  )
}
