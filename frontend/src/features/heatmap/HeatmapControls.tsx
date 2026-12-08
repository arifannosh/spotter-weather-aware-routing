import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import { HEAT_LAYERS, HEAT_LAYER_LABELS, type HeatSelection } from './heatLayers'

interface HeatmapControlsProps {
  selection: HeatSelection
  onChange: (selection: HeatSelection) => void
}

/** Picks which weather layer the map shows, or none. Exactly one choice is always active. */
export function HeatmapControls({ selection, onChange }: HeatmapControlsProps) {
  return (
    <ToggleButtonGroup
      exclusive
      size="small"
      color="primary"
      value={selection}
      aria-label="Heatmap layer"
      // Clicking the active button reports null; keep the current choice instead of leaving none selected.
      onChange={(_event, next: HeatSelection | null) => {
        if (next !== null) onChange(next)
      }}
    >
      <ToggleButton value="off">Off</ToggleButton>
      {HEAT_LAYERS.map((layer) => (
        <ToggleButton key={layer} value={layer}>
          {HEAT_LAYER_LABELS[layer]}
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  )
}
