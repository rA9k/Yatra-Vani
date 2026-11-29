import { useEffect, useRef } from 'react'
import L from 'leaflet'

const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

// Pins are drawn with CSS variables so they follow the light/dark theme.
const stopIcon = (kind) =>
  L.divIcon({
    className: 'stop-pin',
    html: `<span style="display:block;width:14px;height:14px;border-radius:${kind === 'via' ? '3px' : '999px'};border:2px solid var(--foreground);background:${
      kind === 'origin' ? 'var(--foreground)' : 'var(--background)'
    };box-shadow:0 0 0 3px var(--background)"></span>`,
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  })

const busIcon = (label) =>
  L.divIcon({
    className: 'bus-pin',
    html: `<span style="display:inline-flex;align-items:center;gap:4px;padding:2px 7px;border-radius:999px;background:var(--live);color:#fff;font:600 11px/16px var(--font-mono);white-space:nowrap;box-shadow:0 1px 4px rgb(0 0 0 / .25)">${esc(
      label
    )}</span>`,
    iconSize: [60, 20],
    iconAnchor: [30, 10],
  })

export default function LiveMap({ originStop, destStop, viaStop, liveVehicles }) {
  const el = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)

  useEffect(() => {
    if (!el.current || map.current) return
    const m = L.map(el.current, {
      center: [23.0225, 72.5714],
      zoom: 12,
      zoomControl: false,
      scrollWheelZoom: false, // page scroll must not hijack the map; enabled after a click
    })
    m.on('click', () => m.scrollWheelZoom.enable())
    m.on('mouseout', () => m.scrollWheelZoom.disable())
    L.control.zoom({ position: 'bottomright' }).addTo(m)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap',
      maxZoom: 18,
    }).addTo(m)
    layer.current = L.layerGroup().addTo(m)
    map.current = m
    return () => {
      m.remove()
      map.current = null
    }
  }, [])

  useEffect(() => {
    const m = map.current
    const g = layer.current
    if (!m || !g) return
    g.clearLayers()
    const pts = []
    const addStop = (s, kind) => {
      if (!s?.lat || !s?.lon) return
      pts.push([s.lat, s.lon])
      L.marker([s.lat, s.lon], { icon: stopIcon(kind) }).bindTooltip(esc(s.stop_name)).addTo(g)
    }
    addStop(originStop, 'origin')
    addStop(viaStop, 'via')
    addStop(destStop, 'dest')
    const line = [originStop, viaStop, destStop].filter((s) => s?.lat && s?.lon).map((s) => [s.lat, s.lon])
    if (line.length >= 2) {
      L.polyline(line, { className: 'route-line', weight: 1.5, dashArray: '4 6' }).addTo(g)
    }
    ;(liveVehicles || []).forEach((v) => {
      if (!v.lat || !v.lon) return
      pts.push([v.lat, v.lon])
      L.marker([v.lat, v.lon], { icon: busIcon(v.route_short_name || v.route_id) })
        .bindTooltip(`${esc(v.route_short_name || v.route_id)} · ${v.eta_min ?? '?'} min`)
        .addTo(g)
    })
    if (pts.length >= 2) m.fitBounds(pts, { padding: [32, 32], maxZoom: 14 })
    else if (pts.length === 1) m.setView(pts[0], 13)
  }, [originStop, destStop, viaStop, liveVehicles])

  return <div ref={el} className="map-mono isolate h-64 w-full overflow-hidden rounded-xl border sm:h-72" />
}
