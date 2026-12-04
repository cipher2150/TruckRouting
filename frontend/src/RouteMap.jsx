import { useEffect, useMemo, useRef, useState } from 'react'
import Map, { Layer, Marker, NavigationControl, Popup, ScaleControl, Source } from 'react-map-gl/maplibre'
import { setWorkerUrl } from 'maplibre-gl'
import maplibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { Box, Chip, FormControlLabel, Paper, Slider, Stack, Switch, Typography } from '@mui/material'
import StarIcon from '@mui/icons-material/Star'
import FlagIcon from '@mui/icons-material/Flag'
import TripOriginIcon from '@mui/icons-material/TripOrigin'
import { CAUSES, LEVELS, LEVEL_COLORS, fmtDuration, fmtTime } from './lib.js'

// maplibre-gl 6 loads its worker from a sibling file that bundlers don't emit; point it at Vite's copy.
setWorkerUrl(maplibreWorker)

const MAP_STYLE = import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron'
const HEAT_HOURS = 48
const levelColor = (expr) => ['to-color', ['at', expr, ['literal', LEVEL_COLORS]]]

// Each cell carries its level for every hour as h0..h48, so moving the slider only swaps the
// property the paint expression reads: no refetch and no new data sent to the map.
function heatGeoJSON({ cells, lat_step, lon_step }) {
  const dy = lat_step / 2
  const dx = lon_step / 2
  return {
    type: 'FeatureCollection',
    features: cells.map((c, id) => ({
      type: 'Feature',
      id,
      properties: Object.fromEntries(c.level.map((level, h) => [`h${h}`, level])),
      geometry: {
        type: 'Polygon',
        coordinates: [[[c.lon - dx, c.lat - dy], [c.lon + dx, c.lat - dy], [c.lon + dx, c.lat + dy], [c.lon - dx, c.lat + dy], [c.lon - dx, c.lat - dy]]],
      },
    })),
  }
}

function routeGeoJSON(routes) {
  return {
    type: 'FeatureCollection',
    features: routes.map((r) => ({ type: 'Feature', properties: { route: r.id }, geometry: { type: 'LineString', coordinates: r.path } })),
  }
}

function checkpointGeoJSON(routes) {
  return {
    type: 'FeatureCollection',
    features: routes.flatMap((r) =>
      r.checkpoints.map((c, idx) => ({
        type: 'Feature',
        properties: { route: r.id, idx, level: c.level },
        geometry: { type: 'Point', coordinates: [c.lon, c.lat] },
      })),
    ),
  }
}

function bounds(routes) {
  const pts = routes.flatMap((r) => r.path)
  const lons = pts.map((p) => p[0])
  const lats = pts.map((p) => p[1])
  return [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]]
}

function Legend() {
  return (
    <Stack direction="row" spacing={1.5} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
      {LEVELS.map((name, level) => (
        <Stack key={name} direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
          <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: LEVEL_COLORS[level] }} />
          <Typography variant="caption">{name}</Typography>
        </Stack>
      ))}
    </Stack>
  )
}

function CheckpointPopup({ route, cp, onClose }) {
  return (
    <Popup longitude={cp.lon} latitude={cp.lat} anchor="bottom" offset={10} onClose={onClose} closeOnClick={false} maxWidth="260px">
      <Typography variant="subtitle2">
        {route.name} · mile {cp.mile}
      </Typography>
      <Typography variant="body2">ETA {fmtTime(cp.eta)}</Typography>
      <Chip
        size="small"
        label={LEVELS[cp.level]}
        sx={{ my: 0.75, bgcolor: LEVEL_COLORS[cp.level], color: '#fff', fontWeight: 600 }}
      />
      <Typography variant="body2">
        Wind {cp.wind} mph · Rain {cp.rain} in/hr · Snow {cp.snow} in/hr
      </Typography>
      {cp.cause && (
        <Typography variant="caption" color="text.secondary">
          Driven by: {CAUSES[cp.cause]}
        </Typography>
      )}
    </Popup>
  )
}

function HeatmapControl({ heatmap, hour, setHour, show, setShow, hoverCell }) {
  const cell = hoverCell == null ? null : heatmap.cells[hoverCell]
  return (
    <Paper
      elevation={3}
      sx={{ position: 'absolute', bottom: 28, left: '50%', transform: 'translateX(-50%)', width: 'min(520px, calc(100% - 24px))', px: 2.5, py: 1.25 }}
    >
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <FormControlLabel
          control={<Switch size="small" checked={show} onChange={(e) => setShow(e.target.checked)} />}
          label={<Typography variant="body2" sx={{ fontWeight: 600 }}>Weather heatmap</Typography>}
        />
        <Typography variant="body2" color="text.secondary">
          {fmtTime(heatmap.start + hour * 3600)} · +{hour}h from departure
        </Typography>
      </Stack>
      <Slider
        size="small"
        min={0}
        max={HEAT_HOURS}
        value={hour}
        onChange={(_, v) => setHour(v)}
        disabled={!show}
        marks={[0, 12, 24, 36, 48].map((h) => ({ value: h, label: `${h}h` }))}
        aria-label="Forecast hour"
      />
      <Legend />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ minHeight: 20, mt: 0.5 }}>
        {cell
          ? `${LEVELS[cell.level[hour]]}: wind ${cell.wind[hour]} mph · rain ${cell.rain[hour]} in/hr · snow ${cell.snow[hour]} in/hr`
          : 'Hover the map to read the forecast for a cell.'}
      </Typography>
    </Paper>
  )
}

export default function RouteMap({ plan, selected, onSelect }) {
  const mapRef = useRef(null)
  const [labelLayer, setLabelLayer] = useState()
  const [hour, setHour] = useState(0)
  const [showHeat, setShowHeat] = useState(true)
  const [hoverCell, setHoverCell] = useState(null)
  const [cursor, setCursor] = useState('')
  const [popup, setPopup] = useState(null) // {route, idx}

  const data = useMemo(
    () => plan && { heat: heatGeoJSON(plan.heatmap), routes: routeGeoJSON(plan.routes), checkpoints: checkpointGeoJSON(plan.routes) },
    [plan],
  )

  // New plan: reset the view state during render (React's pattern for state derived from a prop change).
  const [shownPlan, setShownPlan] = useState(plan)
  if (plan !== shownPlan) {
    setShownPlan(plan)
    setHour(0)
    setPopup(null)
    setHoverCell(null)
  }

  useEffect(() => {
    // Extra bottom padding keeps the route clear of the heatmap card.
    if (plan) mapRef.current?.fitBounds(bounds(plan.routes), { padding: { top: 60, right: 60, left: 60, bottom: 220 }, duration: 800 })
  }, [plan])

  const key = `h${hour}`
  const isSelected = ['==', ['get', 'route'], selected ?? -1]
  const popupRoute = popup && plan.routes.find((r) => r.id === popup.route)

  const onClick = (e) => {
    const f = e.features?.[0]
    if (f?.layer.id === 'checkpoints') {
      setPopup({ route: f.properties.route, idx: f.properties.idx })
      onSelect(f.properties.route)
    } else if (f?.layer.id.startsWith('route')) {
      onSelect(f.properties.route)
    } else {
      setPopup(null)
    }
  }

  const onMouseMove = (e) => {
    const features = e.features ?? []
    setCursor(features.some((f) => f.layer.id !== 'heat') ? 'pointer' : '')
    setHoverCell(features.find((f) => f.layer.id === 'heat')?.id ?? null)
  }

  return (
    <Box sx={{ position: 'relative', width: '100%', height: '100%' }}>
      <Map
        ref={mapRef}
        initialViewState={{ longitude: -96, latitude: 38.5, zoom: 3.6 }}
        mapStyle={MAP_STYLE}
        style={{ width: '100%', height: '100%' }}
        cursor={cursor}
        interactiveLayerIds={data ? ['checkpoints', 'route-selected', 'route-other', ...(showHeat ? ['heat'] : [])] : []}
        onClick={onClick}
        onMouseMove={onMouseMove}
        onMouseLeave={() => setHoverCell(null)}
        // Draw heatmap and routes under the basemap's labels so city names stay readable.
        onLoad={(e) => setLabelLayer(e.target.getStyle().layers.find((l) => l.type === 'symbol')?.id)}
      >
        <NavigationControl position="top-right" />
        <ScaleControl unit="imperial" />
        {data && (
          <>
            <Source id="heat" type="geojson" data={data.heat}>
              <Layer
                id="heat"
                type="fill"
                beforeId={labelLayer}
                layout={{ visibility: showHeat ? 'visible' : 'none' }}
                paint={{
                  'fill-antialias': false, // antialiased edges overlap into visible seams between cells
                  'fill-color': levelColor(['get', key]),
                  'fill-opacity': ['case', ['==', ['get', key], 0], 0.12, 0.45],
                }}
              />
            </Source>
            <Source id="routes" type="geojson" data={data.routes}>
              <Layer
                id="route-other"
                type="line"
                beforeId={labelLayer}
                filter={['!', isSelected]}
                layout={{ 'line-cap': 'round', 'line-join': 'round' }}
                paint={{ 'line-color': '#78909c', 'line-width': 4, 'line-opacity': 0.8 }}
              />
              <Layer
                id="route-casing"
                type="line"
                beforeId={labelLayer}
                filter={isSelected}
                layout={{ 'line-cap': 'round', 'line-join': 'round' }}
                paint={{ 'line-color': '#ffffff', 'line-width': 9 }}
              />
              <Layer
                id="route-selected"
                type="line"
                beforeId={labelLayer}
                filter={isSelected}
                layout={{ 'line-cap': 'round', 'line-join': 'round' }}
                paint={{ 'line-color': '#1565c0', 'line-width': 5 }}
              />
            </Source>
            <Source id="checkpoints" type="geojson" data={data.checkpoints}>
              <Layer
                id="checkpoints"
                type="circle"
                layout={{ 'circle-sort-key': ['case', isSelected, 1, 0] }}
                paint={{
                  'circle-color': levelColor(['get', 'level']),
                  'circle-radius': ['case', isSelected, 6, 3.5],
                  'circle-opacity': ['case', isSelected, 1, 0.6],
                  'circle-stroke-color': '#ffffff',
                  'circle-stroke-width': ['case', isSelected, 1.5, 0.5],
                }}
              />
            </Source>
            {plan.routes.map((r) => {
              const [lon, lat] = r.path[Math.floor(r.path.length / 2)]
              return (
                <Marker key={r.id} longitude={lon} latitude={lat} anchor="bottom" onClick={() => onSelect(r.id)}>
                  <Chip
                    size="small"
                    clickable
                    color={r.id === selected ? 'primary' : 'default'}
                    icon={r.id === plan.recommended ? <StarIcon /> : undefined}
                    label={`${r.name} · ${fmtDuration(r.duration_s)} · max ${LEVELS[r.stats.max_level]}`}
                    sx={{ boxShadow: 2, bgcolor: r.id === selected ? undefined : 'background.paper' }}
                  />
                </Marker>
              )
            })}
            <Marker longitude={plan.routes[0].path[0][0]} latitude={plan.routes[0].path[0][1]}>
              <TripOriginIcon sx={{ color: '#2e7d32', bgcolor: '#fff', borderRadius: '50%' }} titleAccess="Origin" />
            </Marker>
            <Marker longitude={plan.routes[0].path.at(-1)[0]} latitude={plan.routes[0].path.at(-1)[1]} anchor="bottom-left">
              <FlagIcon sx={{ color: '#c62828', fontSize: 32 }} titleAccess="Destination" />
            </Marker>
            {popupRoute && (
              <CheckpointPopup route={popupRoute} cp={popupRoute.checkpoints[popup.idx]} onClose={() => setPopup(null)} />
            )}
          </>
        )}
      </Map>
      {plan && (
        <HeatmapControl heatmap={plan.heatmap} hour={hour} setHour={setHour} show={showHeat} setShow={setShowHeat} hoverCell={hoverCell} />
      )}
    </Box>
  )
}
