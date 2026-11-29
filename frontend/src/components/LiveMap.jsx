import { useEffect, useRef } from 'react'
import L from 'leaflet'

export default function LiveMap({ originStop, destStop, liveVehicles }) {
  const mapRef = useRef(null)
  const instanceRef = useRef(null)
  const layerRef = useRef(null)

  useEffect(() => {
    if (!mapRef.current || instanceRef.current) return
    const map = L.map(mapRef.current, {
      center: [23.0225, 72.5714],
      zoom: 12,
      zoomControl: true,
    })
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap',
      maxZoom: 18,
    }).addTo(map)
    layerRef.current = L.layerGroup().addTo(map)
    instanceRef.current = map

    return () => {
      map.remove()
      instanceRef.current = null
    }
  }, [])

  useEffect(() => {
    const map = instanceRef.current
    const layer = layerRef.current
    if (!map || !layer) return

    layer.clearLayers()
    const points = []

    if (originStop?.lat && originStop?.lon) {
      points.push([originStop.lat, originStop.lon])
      L.circleMarker([originStop.lat, originStop.lon], {
        radius: 9,
        color: '#047857',
        fillColor: '#10b981',
        fillOpacity: 0.9,
        weight: 3,
      })
        .bindPopup(`<b>Origin:</b> ${originStop.stop_name}`)
        .addTo(layer)
    }

    if (destStop?.lat && destStop?.lon) {
      points.push([destStop.lat, destStop.lon])
      L.circleMarker([destStop.lat, destStop.lon], {
        radius: 9,
        color: '#b91c1c',
        fillColor: '#ef4444',
        fillOpacity: 0.9,
        weight: 3,
      })
        .bindPopup(`<b>Destination:</b> ${destStop.stop_name}`)
        .addTo(layer)
    }

    ;(liveVehicles || []).forEach((v) => {
      if (!v.lat || !v.lon) return
      points.push([v.lat, v.lon])
      const busIcon = L.divIcon({
        className: 'bus-pin',
        html: `<div style="background:#1d4ed8;color:#fff;font-size:11px;font-weight:700;padding:2px 6px;border-radius:999px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.35);white-space:nowrap;">🚌 ${v.route_short_name || v.route_id}</div>`,
        iconSize: [54, 24],
        iconAnchor: [27, 12],
      })
      L.marker([v.lat, v.lon], { icon: busIcon })
        .bindPopup(
          `<b>Route ${v.route_short_name || v.route_id}</b><br/>Vehicle: ${v.label}<br/>ETA: ${v.eta_min ?? '?'} min (${v.distance_km ?? '?'} km)<br/>Speed: ${v.speed_kmh} km/h`
        )
        .addTo(layer)
    })

    if (points.length >= 2) {
      map.fitBounds(points, { padding: [36, 36], maxZoom: 14 })
    } else if (points.length === 1) {
      map.setView(points[0], 13)
    }
  }, [originStop, destStop, liveVehicles])

  return (
    <div
      ref={mapRef}
      className="w-full h-60 rounded-2xl border border-slate-200 overflow-hidden shadow-sm z-0"
    />
  )
}
