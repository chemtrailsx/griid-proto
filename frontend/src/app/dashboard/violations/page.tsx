'use client';

import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { ViolationRecord, ViolationRecordList } from '@/types';
import { VIOLATION_LABELS, SEVERITY_COLOR, SEVERITY_LABEL } from '@/types';

export default function ViolationsPage() {
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ViolationRecord | null>(null);
  const [typeFilter, setTypeFilter] = useState('');
  const [plateFilter, setPlateFilter] = useState('');

  const params = new URLSearchParams({ page: String(page), page_size: '20' });
  if (typeFilter) params.set('violation_type', typeFilter);
  if (plateFilter) params.set('plate_substring', plateFilter);

  const { data, isLoading } = useQuery<ViolationRecordList>({
    queryKey: ['violations', page, typeFilter, plateFilter],
    queryFn: () => api.get(`/violations?${params}`),
    refetchInterval: 10000,
  });

  const reviewMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api.patch(`/violations/${id}/status`, { operator_status: status }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['violations'] });
      setSelected(null);
    },
  });

  const VIOLATION_TYPES = [
    'HELMET_NON_COMPLIANCE', 'SEATBELT_NON_COMPLIANCE', 'TRIPLE_RIDING',
    'RED_LIGHT_VIOLATION', 'STOP_LINE_VIOLATION', 'WRONG_SIDE_DRIVING', 'ILLEGAL_PARKING',
  ];

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Violations</h1>
          <p className="text-slate-400 text-sm">{data?.total ?? 0} total records</p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex gap-3 flex-wrap">
        <select
          value={typeFilter}
          onChange={e => { setTypeFilter(e.target.value); setPage(1); }}
          className="bg-slate-800 border border-slate-600 text-sm text-slate-300 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          <option value="">All types</option>
          {VIOLATION_TYPES.map(t => <option key={t} value={t}>{VIOLATION_LABELS[t as keyof typeof VIOLATION_LABELS]}</option>)}
        </select>
        <input
          placeholder="Filter by plate…"
          value={plateFilter}
          onChange={e => { setPlateFilter(e.target.value); setPage(1); }}
          className="bg-slate-800 border border-slate-600 text-sm text-slate-300 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-500 w-44"
        />
      </div>

      {/* Table */}
      <div className="bg-slate-800/50 border border-slate-700 rounded-xl overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-700 bg-slate-800/80">
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Sev</th>
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Type</th>
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Plate</th>
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Conf.</th>
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Time</th>
              <th className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-700/50">
            {isLoading && (
              <tr><td colSpan={6} className="text-center py-10 text-slate-400">Loading…</td></tr>
            )}
            {!isLoading && data?.items.length === 0 && (
              <tr><td colSpan={6} className="text-center py-10 text-slate-500">No violations found</td></tr>
            )}
            {data?.items.map(v => (
              <tr
                key={v.id}
                className="hover:bg-slate-700/30 cursor-pointer transition-colors"
                onClick={() => setSelected(v)}
              >
                <td className="px-4 py-3">
                  <span className={`inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold text-white ${SEVERITY_COLOR[v.severity_score ?? 1]}`}>
                    {v.severity_score ?? '?'}
                  </span>
                </td>
                <td className="px-4 py-3 font-medium text-white">{VIOLATION_LABELS[v.violation_type] ?? v.violation_type}</td>
                <td className="px-4 py-3 font-mono text-xs text-slate-300">{v.license_plate_text ?? '—'}</td>
                <td className="px-4 py-3 text-slate-300">{(v.confidence_score * 100).toFixed(0)}%</td>
                <td className="px-4 py-3 text-slate-400 text-xs">{new Date(v.captured_at).toLocaleString()}</td>
                <td className="px-4 py-3">
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                    v.operator_status === 'CONFIRMED' ? 'bg-green-900/40 text-green-400' :
                    v.operator_status === 'DISMISSED' ? 'bg-slate-700 text-slate-400' :
                    'bg-amber-900/40 text-amber-400'
                  }`}>{v.operator_status ?? 'PENDING'}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {/* Pagination */}
        {data && data.total > 20 && (
          <div className="px-4 py-3 border-t border-slate-700 flex items-center justify-between text-xs text-slate-400">
            <span>Page {page} of {Math.ceil(data.total / 20)}</span>
            <div className="flex gap-2">
              <button disabled={page === 1} onClick={() => setPage(p => p - 1)}
                className="px-3 py-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                ← Prev
              </button>
              <button disabled={page * 20 >= data.total} onClick={() => setPage(p => p + 1)}
                className="px-3 py-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                Next →
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Detail drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex" onClick={() => setSelected(null)}>
          <div className="flex-1 bg-black/50 backdrop-blur-sm" />
          <div
            className="w-[480px] bg-slate-900 border-l border-slate-700 overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">{VIOLATION_LABELS[selected.violation_type] ?? selected.violation_type}</h2>
              <button onClick={() => setSelected(null)} className="text-slate-400 hover:text-white">✕</button>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-slate-800 rounded-lg p-3">
                <p className="text-xs text-slate-400">Confidence</p>
                <p className="font-semibold text-white">{(selected.confidence_score * 100).toFixed(1)}%</p>
                {selected.confidence_lower != null && (
                  <p className="text-xs text-slate-500">{(selected.confidence_lower * 100).toFixed(0)}%–{((selected.confidence_upper ?? 1) * 100).toFixed(0)}% CI</p>
                )}
              </div>
              <div className="bg-slate-800 rounded-lg p-3">
                <p className="text-xs text-slate-400">Severity</p>
                <p className="font-semibold text-white">{selected.severity_score ?? '—'} / 5 &nbsp;
                  <span className="text-xs font-normal text-slate-400">({SEVERITY_LABEL[selected.severity_score ?? 1]})</span>
                </p>
              </div>
              <div className="bg-slate-800 rounded-lg p-3 col-span-2">
                <p className="text-xs text-slate-400">License Plate</p>
                <p className="font-mono font-semibold text-white">{selected.license_plate_text ?? '—'}</p>
                <p className="text-xs text-slate-500">{selected.plate_status ?? '—'}</p>
              </div>
            </div>

            {selected.xai_justification && (
              <div className="bg-blue-900/20 border border-blue-800 rounded-lg p-4">
                <p className="text-xs font-semibold text-blue-400 mb-1">AI Justification</p>
                <p className="text-sm text-slate-300">{selected.xai_justification}</p>
              </div>
            )}

            {selected.annotated_image_path && (
              <div>
                <p className="text-xs text-slate-400 mb-2">Annotated Evidence</p>
                <div className="bg-slate-800 rounded-lg h-48 flex items-center justify-center text-slate-500 text-sm border border-slate-700">
                  📷 {selected.annotated_image_path.split('/').pop()}
                </div>
              </div>
            )}

            <div className="flex gap-3 pt-2">
              <button
                onClick={() => reviewMutation.mutate({ id: selected.id, status: 'CONFIRMED' })}
                disabled={selected.operator_status !== 'PENDING' || reviewMutation.isPending}
                className="flex-1 py-2 rounded-lg bg-green-700 hover:bg-green-600 disabled:opacity-40 disabled:cursor-not-allowed text-white text-sm font-semibold transition-colors"
              >
                ✓ Confirm
              </button>
              <button
                onClick={() => reviewMutation.mutate({ id: selected.id, status: 'DISMISSED' })}
                disabled={selected.operator_status !== 'PENDING' || reviewMutation.isPending}
                className="flex-1 py-2 rounded-lg bg-slate-700 hover:bg-slate-600 disabled:opacity-40 disabled:cursor-not-allowed text-white text-sm font-semibold transition-colors"
              >
                ✕ Dismiss
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
