import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { RISK_KEYS, type RiskScale } from '../../types/trip'
import { formatWeight } from '../../utils/format'
import { RISK_LABELS, RISK_STYLES, UNASSESSED_LABEL, UNASSESSED_STYLE } from '../risk/riskLevels'
import { HEAT_LAYER_LABELS, type HeatLayer, type HeatSummary } from './heatLayers'

interface HeatmapLegendProps {
  layer: HeatLayer
  /** The weather bands for this layer, as the backend words them. */
  scale: RiskScale
  summary: HeatSummary
  loadWeightLb: number
}

function Swatch({ color, faded = false }: { color: string; faded?: boolean }) {
  return (
    <Box
      aria-hidden
      sx={{
        width: 18,
        height: 18,
        borderRadius: '50%',
        flexShrink: 0,
        bgcolor: color,
        opacity: faded ? 0.5 : 1,
        border: 1,
        borderColor: 'divider',
      }}
    />
  )
}

const plural = (count: number) => `${count} ${count === 1 ? 'checkpoint' : 'checkpoints'}`

/**
 * What the circle colours mean for the chosen layer: each level with the real weather range behind it and
 * how many checkpoints are at that level right now. The counts also stand in for the colours for anyone who
 * cannot tell them apart. When nothing has a forecast, it says so instead of showing an empty scale.
 */
export function HeatmapLegend({ layer, scale, summary, loadWeightLb }: HeatmapLegendProps) {
  const name = HEAT_LAYER_LABELS[layer]

  return (
    <Stack spacing={1} component="section" aria-label={`${name} heatmap legend`}>
      <Typography variant="subtitle2" component="h3">
        {name} ({scale.unit})
      </Typography>

      {summary.unavailable === summary.total && summary.total > 0 ? (
        <Alert severity="warning" variant="outlined" role="note">
          No {name.toLowerCase()} forecast is available for any checkpoint at this time, so the
          heatmap cannot be drawn. The grey circles mark where it is missing.
        </Alert>
      ) : null}

      <Stack
        component="ul"
        useFlexGap
        spacing={0.75}
        sx={{ listStyle: 'none', p: 0, m: 0, flexDirection: 'row', flexWrap: 'wrap', columnGap: 2 }}
      >
        {RISK_KEYS.map((key) => (
          <Stack
            key={key}
            component="li"
            direction="row"
            spacing={0.75}
            sx={{ alignItems: 'center' }}
          >
            <Swatch color={RISK_STYLES[key].background} />
            <Typography variant="body2">
              <strong>{RISK_LABELS[key]}</strong>: {scale.ranges[key]} (
              {plural(summary.counts[key])})
            </Typography>
          </Stack>
        ))}
        <Stack component="li" direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
          <Swatch color={UNASSESSED_STYLE.background} faded />
          <Typography variant="body2">
            <strong>{UNASSESSED_LABEL}</strong>: not available ({plural(summary.unavailable)})
          </Typography>
        </Stack>
      </Stack>

      <Typography variant="caption" color="text.secondary">
        Each circle is one checkpoint: the real forecast for that point at the time the truck would
        reach it, drawn over the stretch of road it stands for. Nothing is estimated between
        checkpoints.
      </Typography>
      {summary.raisedByLoad > 0 && (
        <Typography variant="caption" color="text.secondary">
          {plural(summary.raisedByLoad)} rated higher than the weather alone gives, because of the{' '}
          {formatWeight(loadWeightLb)} load.
        </Typography>
      )}
    </Stack>
  )
}
