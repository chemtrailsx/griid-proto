'use client';

import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { ThresholdConfig } from '@/types';
import { VIOLATION_LABELS } from '@/types';

export default function ConfigPage() {
  const qc = useQueryClient();
  const { data: thresholds = [] } = useQuery<ThresholdConfig[]>({
    queryKey: ['thresholds'],
    queryFn: () => api.get('/config/thresholds'),
  });

  const [editValues, setEditValues] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Record<string, boolean>>({});

  const updateMutation = useMutation({
    mutationFn: ({ type, value }: { type: string; value: number }) =>
      api.put(`/config/thresholds/${type}`, { threshold: value }),
    onSuccess: (_, { type }) => {
      qc.invalidateQueries({ queryKey: ['thresholds'] });
      setSaved(s => ({ ...s, [type]: true }));
      setTimeout(() => setSaved(s => ({ ...s, [type]: false })), 2000);
    },
  });

  const VIOLATION_TYPES = [
    'HELMET_NON_COMPLIANCE', 'SEATBELT_NON_COMPLIANCE', 'TRIPLE_RIDING',
    'RED_LIGHT_VIOLATION', 'STOP_LINE_VIOLATION', 'WRONG_SIDE_DRIVING', 'ILLEGAL_PARKING',
  ];

  const DEFAULT_THRESHOLDS: Record<string, number> = {
    HELMET_NON_COMPLIANCE: 0.70, SEATBELT_NON_COMPLIANCE: 0.70, TRIPLE_RIDING: 0.60,
    RED_LIGHT_VIOLATION: 0.75, STOP_LINE_VIOLATION: 0.65, WRONG_SIDE_DRIVING: 0.70, ILLEGAL_PARKING: 0.65,
  };

  return (
    <div className="p-6 space-y-6 max-w-2xl">
      <div>
        <h1 className="text-2xl font-bold">Configuration</h1>
        <p className="text-slate-400 text-sm">Adjust confidence thresholds per violation type</p>
      </div>

      <div className="bg-slate-800/50 border border-slate-700 rounded-xl divide-y divide-slate-700">
        {VIOLATION_TYPES.map(vtype => {
          const existing = thresholds.find(t => t.violation_type === vtype);
          const currentVal = existing?.threshold ?? DEFAULT_THRESHOLDS[vtype] ?? 0.70;
          const editVal = editValues[vtype] ?? String(currentVal);
          const numVal = parseFloat(editVal);

          return (
            <div key={vtype} className="px-5 py-4 flex items-center gap-4">
              <div className="flex-1">
                <p className="text-sm font-medium text-white">
                  {VIOLATION_LABELS[vtype as keyof typeof VIOLATION_LABELS] ?? vtype}
                </p>
                <p className="text-xs text-slate-500 font-mono">{vtype}</p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min="0.50" max="0.99" step="0.01"
                  value={editVal}
                  onChange={e => setEditValues(v => ({ ...v, [vtype]: e.target.value }))}
                  className="w-20 bg-slate-900 border border-slate-600 text-sm text-white rounded-lg px-2 py-1.5 text-center focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <button
                  onClick={() => updateMutation.mutate({ type: vtype, value: numVal })}
                  disabled={isNaN(numVal) || numVal < 0.5 || numVal > 0.99 || updateMutation.isPending}
                  className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-40 disabled:cursor-not-allowed text-white transition-colors"
                >
                  {saved[vtype] ? '✓ Saved' : 'Save'}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      <div className="bg-slate-800/30 border border-slate-700 rounded-xl p-4 text-xs text-slate-400">
        <p className="font-semibold text-slate-300 mb-1">ℹ About thresholds</p>
        <p>Thresholds control the minimum confidence score required to create a violation record. Range: 0.50–0.99. Changes apply to new detections within 5 seconds without restarting the pipeline.</p>
      </div>
    </div>
  );
}
