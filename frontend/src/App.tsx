import CssBaseline from '@mui/material/CssBaseline'
import { ThemeProvider } from '@mui/material/styles'
import { GoogleMapsProvider } from './components/maps/GoogleMapsProvider'
import { DashboardPage } from './pages/DashboardPage'
import { theme } from './theme/theme'
import { env } from './utils/env'

export default function App() {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <GoogleMapsProvider apiKey={env.googleMapsApiKey}>
        <DashboardPage />
      </GoogleMapsProvider>
    </ThemeProvider>
  )
}
