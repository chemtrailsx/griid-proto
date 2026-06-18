'use client';

import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { AggregationResult, ViolationRecordList } from '@/types';
import { VIOLATION_LABELS, SEVERITY_COLOR } from '@/types';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts';

const COLORS = ['#3b82f6', '#ef4444', '#f59e0b', '#22c55e', '#8b5cf6', '#ec4899', '#06b6d4'];

function StatCard({ label, value, sub, color = 'blue' }: { label: string; value: string | number; sub?: string; color?: string }) {
  return (
    <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
      <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">{label}</p>
      <p className={`text-3xl font-bold mt-1 text-${color}-400`}>{value}</p>
      {sub && <p className="text-xs text-slate-500 mt-1">{sub}</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { data: recent } = useQuery<ViolationRecordList>({
    queryKey: ['violations', 'recent'],
    queryFn: () => api.get('/violations?page_size=5'),
    refetchInterval: 5000,
  });

  const { data: byType } = useQuery<AggregationResult[]>({
    queryKey: ['analytics', 'by-type'],
    queryFn: () => api.get('/analytics/aggregations?group_by=violation_type'),
    refetchInterval: 30000,
  });

  const { data: byHour } = useQuery<AggregationResult[]>({
    queryKey: ['analytics', 'by-hour'],
    queryFn: () => api.get('/analytics/aggregations?group_by=hour'),
    refetchInterval: 60000,
  });

  const total = recent?.total ?? 0;
  const pending = recent?.items.filter(v => v.operator_status === 'PENDING').length ?? 0;
  const critical = recent?.items.filter(v => (v.severity_score ?? 0) >= 5).length ?? 0;

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Overview</h1>
        <p className="text-slate-400 text-sm mt-0.5">Live traffic violation monitoring dashboard</p>
      </div>

      {/* Stats row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Total Violations" value={total} sub="All time" color="blue" />
        <StatCard label="Pending Review" value={pending} sub="Requires action" color="amber" />
        <StatCard label="Critical (Sev 5)" value={critical} sub="Last 5 records" color="red" />
        <StatCard label="Live Feed" value="Active" sub="Monitoring" color="green" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Bar chart — by type */}
        <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-300 mb-4">Violations by Type</h2>
          {byType && byType.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={byType} margin={{ left: -20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#94a3b8' }} tickFormatter={l => VIOLATION_LABELS[l as keyof typeof VIOLATION_LABELS] ?? l} />
                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
                <Tooltip
                  contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }}
                  labelFormatter={l => VIOLATION_LABELS[l as keyof typeof VIOLATION_LABELS] ?? l}
                />
                <Bar dataKey="count" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-[220px] flex items-center justify-center text-slate-500 text-sm">No data yet</div>
          )}
        </div>

        {/* Pie chart — by type distribution */}
        <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-300 mb-4">Distribution</h2>
          {byType && byType.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <PieChart>
                <Pie data={byType} dataKey="count" nameKey="label" cx="50%" cy="50%" outerRadius={80} label={({ label, percent }) => `${(percent * 100).toFixed(0)}%`}>
                  {byType.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip contentStyle={{ background: '#1e293b', border: '1px solid #334155', borderRadius: 8 }} labelFormatter={l => VIOLATION_LABELS[l as keyof typeof VIOLATION_LABELS] ?? l} />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-[220px] flex items-center justify-center text-slate-500 text-sm">No data yet</div>
          )}
        </div>
      </div>

      {/* Recent violations */}
      <div className="bg-slate-800/50 border border-slate-700 rounded-xl">
        <div className="px-5 py-4 border-b border-slate-700 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-300">Recent Violations</h2>
          <a href="/dashboard/violations" className="text-xs text-blue-400 hover:text-blue-300 transition-colors">View all →</a>
        </div>
        <div className="divide-y divide-slate-700">
          {recent?.items.length === 0 && (
            <p className="px-5 py-8 text-center text-slate-500 text-sm">No violations detected yet</p>
          )}
          {recent?.items.map(v => (
            <div key={v.id} className="px-5 py-3 flex items-center gap-4 hover:bg-slate-700/30 transition-colors">
              <div className={`w-2 h-2 rounded-full flex-shrink-0 ${SEVERITY_COLOR[v.severity_score ?? 1]}`} />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-white truncate">
                  {VIOLATION_LABELS[v.violation_type] ?? v.violation_type}
                </p>
                <p className="text-xs text-slate-400">{new Date(v.captured_at).toLocaleString()}</p>
              </div>
              {v.license_plate_text && (
                <span className="text-xs font-mono bg-slate-700 px-2 py-0.5 rounded text-slate-300">
                  {v.license_plate_text}
                </span>
              )}
              <span className="text-xs text-slate-400">{(v.confidence_score * 100).toFixed(0)}%</span>
              <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                v.operator_status === 'CONFIRMED' ? 'bg-green-900/40 text-green-400' :
                v.operator_status === 'DISMISSED' ? 'bg-slate-700 text-slate-400' :
                'bg-amber-900/40 text-amber-400'
              }`}>
                {v.operator_status ?? 'PENDING'}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
