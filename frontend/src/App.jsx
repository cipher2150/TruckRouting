import { useState } from 'react'
import { Alert, Box, Divider, Paper, Stack, Typography } from '@mui/material'
import LocalShippingIcon from '@mui/icons-material/LocalShipping'
import TripForm from './TripForm.jsx'
import RouteCards from './RouteCards.jsx'
import RouteMap from './RouteMap.jsx'
import { getJSON } from './lib.js'

export default function App() {
  const [plan, setPlan] = useState(null)
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const findRoutes = async (params) => {
    setLoading(true)
    setError('')
    try {
      const result = await getJSON('/api/plan', params)
      setPlan(result)
      setSelected(result.recommended)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, height: '100dvh' }}>
      <Paper
        square
        elevation={4}
        sx={{ width: { md: 420 }, height: { xs: '50dvh', md: '100%' }, flexShrink: 0, overflowY: 'auto', zIndex: 1, p: 2.5 }}
      >
        <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', mb: 0.5 }}>
          <LocalShippingIcon color="primary" />
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Weather-Aware Truck Routing
          </Typography>
        </Stack>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
          Compares 3 truck routes by forecast weather at your arrival time at each checkpoint, then picks the safest.
        </Typography>
        <TripForm loading={loading} onSubmit={findRoutes} />
        {error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {error}
          </Alert>
        )}
        {plan && (
          <>
            <Divider sx={{ my: 2.5 }} />
            <RouteCards plan={plan} selected={selected} onSelect={setSelected} />
          </>
        )}
      </Paper>
      <Box sx={{ flex: 1, minHeight: 0 }}>
        <RouteMap plan={plan} selected={selected} onSelect={setSelected} />
      </Box>
    </Box>
  )
}
