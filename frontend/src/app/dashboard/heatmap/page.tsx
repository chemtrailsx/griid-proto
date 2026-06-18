'use client';

import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { api } from '@/lib/api';
import type { HeatmapPoint } from '@/types';

export default function HeatmapPage() {
  const mapRef = useRef<HTMLDivElement>(null);
  const mapInstance = useRef<unknown>(null);

  const { data: points = [] } = useQuery<HeatmapPoint[]>({
    queryKey: ['heatmap'],
    queryFn: () => api.get('/analytics/heatmap'),
    refetchInterval: 30000,
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !mapRef.current) return;

    async function initMap() {
      const L = (await import('leaflet')).default;
      await import('leaflet/dist/leaflet.css' as never);

      if (mapInstance.current) return;

      const map = L.map(mapRef.current!, {
        center: [20.5937, 78.9629], // India centre
        zoom: 5,
        zoomControl: true,
      });

      L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
        attribution: '©OpenStreetMap ©CARTO',
        maxZoom: 19,
      }).addTo(map);

      mapInstance.current = map;
    }

    initMap();
  }, []);

  useEffect(() => {
    if (!mapInstance.current || points.length === 0) return;

    async function addHeat() {
      const L = (await import('leaflet')).default;
      // @ts-expect-error leaflet.heat extends L
      await import('leaflet.heat');
      const map = mapInstance.current as L.Map;

      const heatData = points.map(p => [p.lat, p.lng, Math.min(p.count / 100, 1.0)] as [number, number, number]);
      // @ts-expect-error leaflet.heat
      L.heatLayer(heatData, { radius: 35, blur: 25, maxZoom: 17 }).addTo(map);

      // Markers
      points.forEach(p => {
        L.circleMarker([p.lat, p.lng], {
          radius: 6, color: '#3b82f6', fillColor: '#3b82f6', fillOpacity: 0.8, weight: 2,
        })
          .bindPopup(`<b>${p.count}</b> violations`)
          .addTo(map);
      });
    }

    addHeat();
  }, [points]);

  return (
    <div className="p-6 space-y-4 h-full">
      <div>
        <h1 className="text-2xl font-bold">Violation Heatmap</h1>
        <p className="text-slate-400 text-sm">Geospatial density of violations by camera location</p>
      </div>

      <div className="bg-slate-800/50 border border-slate-700 rounded-xl overflow-hidden" style={{ height: 'calc(100vh - 200px)' }}>
        {points.length === 0 && (
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-slate-900/80 rounded-xl">
            <div className="text-center text-slate-400">
              <p className="text-4xl mb-3">🗺️</p>
              <p>No GPS-tagged cameras configured yet</p>
              <p className="text-sm mt-1">Add latitude/longitude to cameras to see the heatmap</p>
            </div>
          </div>
        )}
        <div ref={mapRef} className="w-full h-full" />
      </div>
    </div>
  );
}
