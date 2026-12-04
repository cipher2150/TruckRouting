import { Alert, Box, Card, CardActionArea, Chip, Stack, Tooltip, Typography } from '@mui/material'
import StarIcon from '@mui/icons-material/Star'
import { LEVELS, LEVEL_COLORS, fmtDuration, fmtMiles, fmtTime } from './lib.js'

const NO_TRAVEL = 4

function RiskBar({ miles }) {
  const total = miles.reduce((a, b) => a + b, 0) || 1
  return (
    <Box sx={{ display: 'flex', height: 8, borderRadius: 4, overflow: 'hidden', bgcolor: 'grey.200' }}>
      {miles.map((mi, level) =>
        mi > 0 ? (
          <Tooltip key={level} title={`${LEVELS[level]}: ${fmtMiles(mi)}`}>
            <Box sx={{ width: `${(mi / total) * 100}%`, bgcolor: LEVEL_COLORS[level] }} />
          </Tooltip>
        ) : null,
      )}
    </Box>
  )
}

function RouteCard({ route, recommended, reason, selected, onSelect }) {
  const { stats } = route
  const risky = stats.miles.map((mi, level) => [level, mi]).filter(([level, mi]) => level > 0 && mi > 0)
  return (
    <Card
      variant="outlined"
      sx={{ borderColor: selected ? 'primary.main' : 'divider', borderWidth: selected ? 2 : 1 }}
    >
      <CardActionArea onClick={() => onSelect(route.id)} sx={{ p: 1.75 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.5 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
            {route.name}
          </Typography>
          {recommended && <Chip icon={<StarIcon />} label="Recommended" color="success" size="small" />}
          {stats.miles[NO_TRAVEL] > 0 && <Chip label="No Travel" size="small" sx={{ bgcolor: LEVEL_COLORS[NO_TRAVEL], color: '#fff' }} />}
        </Stack>
        <Typography variant="body2">
          <b>{fmtDuration(route.duration_s)}</b> · {fmtMiles(route.length_mi)} · arrives {fmtTime(route.arrival)}
        </Typography>
        {route.traffic_delay_s > 60 && (
          <Typography variant="caption" color="text.secondary">
            includes {fmtDuration(route.traffic_delay_s)} traffic delay
          </Typography>
        )}
        <Box sx={{ my: 1 }}>
          <RiskBar miles={stats.miles} />
        </Box>
        <Typography variant="caption" color="text.secondary" component="div">
          {risky.length === 0
            ? 'Low risk the whole way'
            : risky.map(([level, mi]) => `${LEVELS[level]} ${fmtMiles(mi)}`).join(' · ')}
          {' · '}avg risk {stats.avg_risk}
        </Typography>
        {recommended && (
          <Typography variant="caption" color="success.dark" component="div" sx={{ mt: 0.5 }}>
            {reason}
          </Typography>
        )}
      </CardActionArea>
    </Card>
  )
}

export default function RouteCards({ plan, selected, onSelect }) {
  const best = plan.routes[0]
  return (
    <Stack spacing={1.5}>
      {best.stats.miles[NO_TRAVEL] > 0 && (
        <Alert severity="error">Every route crosses No Travel conditions. Consider a later departure.</Alert>
      )}
      {plan.routes.length < 3 && (
        <Alert severity="info">Only {plan.routes.length} distinct route(s) exist between these points.</Alert>
      )}
      {plan.routes.map((r) => (
        <RouteCard
          key={r.id}
          route={r}
          recommended={r.id === plan.recommended}
          reason={plan.reason}
          selected={r.id === selected}
          onSelect={onSelect}
        />
      ))}
    </Stack>
  )
}
