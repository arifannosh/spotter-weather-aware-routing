import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { WeatherAttribution } from '../../features/weather/WeatherAttribution'
import type { WeatherSource } from '../../types/trip'

/** Credits and the reminder that a recommendation supports, and does not replace, a dispatcher's judgement. */
export function AppFooter({ weatherSource }: { weatherSource?: WeatherSource }) {
  return (
    <Box
      component="footer"
      sx={{
        borderTop: 1,
        borderColor: 'divider',
        py: 2,
        px: { xs: 2, md: 3 },
        bgcolor: 'background.paper',
      }}
    >
      <Stack spacing={0.5}>
        <WeatherAttribution source={weatherSource} />
        <Typography variant="caption" color="text.secondary">
          Routes come from the routing provider the server is set up with (Google, or
          OpenRouteService when selected); the map is Google Maps. Risk levels come from the
          forecast at the time the truck is expected to arrive and support a dispatcher’s decision;
          they do not replace it.
        </Typography>
      </Stack>
    </Box>
  )
}
