'use client';

import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

export function LiveIndicator() {
  const [connected, setConnected] = useState(false);
  const [recentCount, setRecentCount] = useState(0);
  const wsRef = useRef<WebSocket | null>(null);
  const qc = useQueryClient();

  useEffect(() => {
    function connect() {
      const wsUrl = (process.env.NEXT_PUBLIC_WS_URL ?? 'ws://localhost:8000') + '/ws/violations';
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        setTimeout(connect, 3000); // auto-reconnect
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === 'violation') {
            setRecentCount(c => c + 1);
            // Invalidate violations cache so the table refreshes
            qc.invalidateQueries({ queryKey: ['violations'] });
            setTimeout(() => setRecentCount(c => Math.max(0, c - 1)), 5000);
          }
        } catch {}
      };
    }

    connect();
    return () => wsRef.current?.close();
  }, [qc]);

  return (
    <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs">
      <span className={`w-1.5 h-1.5 rounded-full ${connected ? 'bg-green-400 animate-pulse' : 'bg-slate-500'}`} />
      <span className="text-slate-400">{connected ? 'Live' : 'Reconnecting…'}</span>
      {recentCount > 0 && (
        <span className="bg-red-500 text-white rounded-full w-4 h-4 flex items-center justify-center text-xs font-bold">
          {recentCount}
        </span>
      )}
    </div>
  );
}
