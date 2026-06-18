'use client';

import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { Camera } from '@/types';

export default function CamerasPage() {
  const { data: cameras = [], isLoading } = useQuery<Camera[]>({
    queryKey: ['cameras'],
    queryFn: () => api.get('/config/cameras'),
  });

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Cameras</h1>
        <p className="text-slate-400 text-sm">{cameras.length} camera{cameras.length !== 1 ? 's' : ''} registered</p>
      </div>

      {isLoading && <p className="text-slate-400">Loading cameras…</p>}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {cameras.map(cam => (
          <div key={cam.id} className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
            <div className="flex items-center justify-between mb-3">
              <p className="font-semibold text-white">{cam.name}</p>
              <span className={`text-xs px-2 py-0.5 rounded-full ${cam.active ? 'bg-green-900/40 text-green-400' : 'bg-slate-700 text-slate-400'}`}>
                {cam.active ? 'Active' : 'Offline'}
              </span>
            </div>
            {cam.stream_url && (
              <p className="text-xs text-slate-400 font-mono truncate mb-2">{cam.stream_url}</p>
            )}
            {cam.latitude != null && cam.longitude != null && (
              <p className="text-xs text-slate-500">📍 {cam.latitude.toFixed(4)}, {cam.longitude.toFixed(4)}</p>
            )}
          </div>
        ))}
        {!isLoading && cameras.length === 0 && (
          <div className="col-span-3 text-center py-12 text-slate-500">
            <p className="text-4xl mb-3">📷</p>
            <p>No cameras configured yet.</p>
            <p className="text-sm mt-1">Add cameras via the API or admin interface.</p>
          </div>
        )}
      </div>
    </div>
  );
}
