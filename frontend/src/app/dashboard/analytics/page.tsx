'use client';

import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { AggregationResult, ForecastPoint, HeatmapPoint } from '@/types';
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';

export default function AnalyticsPage() {
  const { data: byHour } = useQuery<AggregationResult[]>({
    queryKey: ['analytics', 'hour'],
    queryFn: () => api.get('/analytics/aggregations?group_by=hour'),
  });

  const { data: byDay } = useQuery<AggregationResult[]>({
    queryKey: ['analytics', 'day'],
    queryFn: () => api.get('/analytics/aggregations?group_by=day_of_week'),
  });

  const { data: forecast } = useQuery<ForecastPoint[]>({
    queryKey: ['analytics', 'forecast'],
    queryFn: () => api.get('/analytics/forecast'),
  });

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Analytics</h1>
        <p className="text-slate-400 text-sm">Violation trends, hotspot forecasting, and statistical summaries</p>
      </div>

      <div className="flex gap-3 flex-wrap">
        <a
          href="/api/v1/analytics/report?format=csv"
          className="px-4 py-2 text-sm bg-slate-700 hover:bg-slate-600 rounded-lg text-white transition-colors"
          download
        >
          ⬇ Export CSV
        </a>
        <a
          href="/api/v1/analytics/report?format=pdf"
          className="px-4 py-2 text-sm bg-slate-700 hover:bg-slate-600 rounded-lg text-white transition-colors"
          download
        >
          ⬇ Export PDF
        </a>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Hourly distribution */}
        <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-300 mb-4">Violations by Hour of Day</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={byHour ?? []} margin={{ left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#94a3b8' }} tickFormatter={h => `${h}:00`} />
              <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
              <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} />
              <Bar dataKey="count" fill="#3b82f6" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Day of week */}
        <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-300 mb-4">Violations by Day of Week</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={byDay ?? []} margin={{ left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="label" tick={{ fontSize: 9, fill: '#94a3b8' }} />
              <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
              <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} />
              <Bar dataKey="count" fill="#8b5cf6" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Forecast */}
      <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-slate-300">24-Hour Forecast</h2>
          <span className="text-xs text-slate-500 bg-slate-700 px-2 py-0.5 rounded">Prophet model</span>
        </div>
        {forecast && forecast.length > 0 ? (
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={forecast} margin={{ left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis
                dataKey="forecast_hour"
                tick={{ fontSize: 9, fill: '#94a3b8' }}
                tickFormatter={t => new Date(t).getHours() + ':00'}
              />
              <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
              <Tooltip
                contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
                labelFormatter={t => new Date(t).toLocaleTimeString()}
              />
              <Line type="monotone" dataKey="predicted_count" stroke="#f59e0b" strokeWidth={2} dot={false} name="Predicted" />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="h-[200px] flex items-center justify-center text-slate-500 text-sm">
            Forecast will appear after the daily retrain job runs
          </div>
        )}
        {forecast && forecast.some(f => f.is_hotspot) && (
          <div className="mt-3 bg-red-900/20 border border-red-800 rounded-lg px-4 py-3 text-sm text-red-400">
            ⚠ Predicted hotspot detected — enforcement resources recommended
          </div>
        )}
      </div>
    </div>
  );
}
