import Alert from '@mui/material/Alert'
import AlertTitle from '@mui/material/AlertTitle'
import Box from '@mui/material/Box'

export type MapUnavailableReason = 'missing_key' | 'load_failed' | 'auth_failed'

const MESSAGES: Record<MapUnavailableReason, { title: string; body: string }> = {
  missing_key: {
    title: 'The map is switched off',
    body: 'No Google Maps key is set for the browser. Add VITE_GOOGLE_MAPS_API_KEY to frontend/.env and restart the dev server (see docs/api-setup.md).',
  },
  load_failed: {
    title: 'The map could not be loaded',
    body: 'Google Maps did not load. Check the network connection and that the Maps JavaScript API is enabled for the key.',
  },
  auth_failed: {
    title: 'Google rejected the map key',
    body: 'The browser key was refused. Check that the Maps JavaScript API is enabled for it and that this address is allowed by the key’s website restrictions.',
  },
}

/** Shown in place of the map. Everything else on the page (routes, checkpoints, risk) keeps working. */
export function MapUnavailable({ reason }: { reason: MapUnavailableReason }) {
  const { title, body } = MESSAGES[reason]
  return (
    <Box
      sx={{ height: '100%', display: 'grid', placeItems: 'center', p: 2, bgcolor: 'action.hover' }}
    >
      <Alert severity="info" role="note" sx={{ maxWidth: 520 }}>
        <AlertTitle>{title}</AlertTitle>
        {body} Routes, checkpoints and risk are still shown on this page.
      </Alert>
    </Box>
  )
}
