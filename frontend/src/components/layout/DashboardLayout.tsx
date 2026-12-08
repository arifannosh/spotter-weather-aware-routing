import Box from '@mui/material/Box'
import type { ReactNode } from 'react'

interface DashboardLayoutProps {
  header: ReactNode
  footer: ReactNode
  /** The trip form column. Sits beside the results on a wide screen and above them on a narrow one. */
  sidebar: ReactNode
  children: ReactNode
}

/** Page frame: header, then a sidebar plus main column, then footer. Stacks to one column below 900 px. */
export function DashboardLayout({ header, footer, sidebar, children }: DashboardLayoutProps) {
  return (
    <Box sx={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      {header}
      <Box
        sx={{
          flex: 1,
          display: 'grid',
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '340px minmax(0, 1fr)' },
          alignItems: 'start',
        }}
      >
        <Box
          component="aside"
          aria-label="Trip planning"
          sx={{
            p: { xs: 2, md: 3 },
            bgcolor: 'background.paper',
            borderRight: { md: 1 },
            borderBottom: { xs: 1, md: 0 },
            borderColor: 'divider',
            position: { md: 'sticky' },
            top: { md: 0 },
            maxHeight: { md: '100vh' },
            overflowY: { md: 'auto' },
          }}
        >
          {sidebar}
        </Box>
        <Box component="main" sx={{ p: { xs: 2, md: 3 }, minWidth: 0 }}>
          {children}
        </Box>
      </Box>
      {footer}
    </Box>
  )
}
