import Link from '@mui/material/Link'
import Typography from '@mui/material/Typography'
import type { WeatherSource } from '../../types/trip'
import { OPEN_METEO_SOURCE } from './weatherSource'

interface WeatherAttributionProps {
  source?: WeatherSource
}

export function WeatherAttribution({ source = OPEN_METEO_SOURCE }: WeatherAttributionProps) {
  return (
    <Typography variant="caption" color="text.secondary">
      Weather data by{' '}
      <Link href={source.url} target="_blank" rel="noopener noreferrer">
        {source.name}
      </Link>{' '}
      ({source.license}).
    </Typography>
  )
}
