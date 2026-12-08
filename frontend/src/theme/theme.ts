import { createTheme } from '@mui/material/styles'

// System font stack: avoids an extra font dependency and a network request.
const FONT_FAMILY = [
  '-apple-system',
  'BlinkMacSystemFont',
  '"Segoe UI"',
  'Roboto',
  '"Helvetica Neue"',
  'Arial',
  'sans-serif',
].join(',')

export const theme = createTheme({
  palette: {
    primary: { main: '#1565c0' },
    secondary: { main: '#ef6c00' },
    background: { default: '#f5f7fa' },
  },
  shape: { borderRadius: 8 },
  typography: { fontFamily: FONT_FAMILY },
  components: {
    // The default idle colour of a toggle button reaches only 4.49:1 on the page background, just under the
    // 4.5:1 minimum for normal text. The standard secondary text colour passes.
    MuiToggleButton: {
      styleOverrides: { root: ({ theme }) => ({ color: theme.palette.text.secondary }) },
    },
  },
})
