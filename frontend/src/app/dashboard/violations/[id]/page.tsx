'use client';

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useParams, useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import type { ViolationRecord } from '@/types';
import { VIOLATION_LABELS } from '@/types';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { Badge } from '@/components/ui/badge';
import { formatDate, formatConfidence } from '@/lib/utils';

export default function ViolationDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();

  const { data: v, isLoading } = useQuery<ViolationRecord>({
    queryKey: ['violation', id],
    queryFn: () => api.get(`/violations/${id}`),
  });

  const reviewMutation = useMutation({
    mutationFn: (status: string) => api.patch(`/violations/${id}/status`, { operator_status: status }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['violation', id] });
      qc.invalidateQueries({ queryKey: ['violations'] });
    },
  });

  if (isLoading) return (
    <div className="p-6 flex items-center justify-center h-64">
      <div className="animate-spin w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full" />
    </div>
  );

  if (!v) return (
    <div className="p-6 text-slate-400">Violation not found.</div>
  );

  return (
    <div className="p-6 space-y-6 max-w-4xl">
      {/* Header */}
      <div className="flex items-center gap-4">
        <button onClick={() => router.back()} className="text-slate-400 hover:text-white transition-colors text-sm">
          ← Back
        </button>
        <div className="flex-1">
          <h1 className="text-2xl font-bold">{VIOLATION_LABELS[v.violation_type] ?? v.violation_type}</h1>
          <p className="text-slate-400 text-sm">{formatDate(v.captured_at)}</p>
        </div>
        <SeverityBadge score={v.severity_score} />
        <Badge variant={v.operator_status === 'CONFIRMED' ? 'success' : v.operator_status === 'DISMISSED' ? 'neutral' : 'warning'}>
          {v.operator_status ?? 'PENDING'}
        </Badge>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Evidence image (left, 3 cols) */}
        <div className="lg:col-span-3 space-y-4">
          <div className="bg-slate-800 border border-slate-700 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-700 text-xs font-semibold text-slate-400 uppercase tracking-wider">
              Annotated Evidence
            </div>
            {v.annotated_image_path ? (
              <div className="relative bg-slate-900 flex items-center justify-center min-h-[300px]">
                {/* Image would load from MinIO presigned URL in production */}
                <div className="text-center text-slate-500 p-8">
                  <p className="text-5xl mb-3">📷</p>
                  <p className="text-sm font-mono break-all">{v.annotated_image_path}</p>
                  <p className="text-xs mt-2 text-slate-600">Image served via MinIO presigned URL</p>
                </div>
              </div>
            ) : (
              <div className="min-h-[300px] flex items-center justify-center text-slate-600 text-sm">No image available</div>
            )}
          </div>

          {/* XAI overlay */}
          {v.xai_overlay_url && (
            <div className="bg-slate-800 border border-slate-700 rounded-xl overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-700 text-xs font-semibold text-slate-400 uppercase tracking-wider">
                AI Saliency Overlay
              </div>
              <div className="min-h-[200px] flex items-center justify-center text-slate-500 p-6">
                <div className="text-center">
                  <p className="text-4xl mb-2">🔬</p>
                  <p className="text-xs font-mono">{v.xai_overlay_url}</p>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Details panel (right, 2 cols) */}
        <div className="lg:col-span-2 space-y-4">
          {/* XAI Justification */}
          {v.xai_justification && (
            <div className="bg-blue-900/20 border border-blue-800/60 rounded-xl p-4">
              <p className="text-xs font-semibold text-blue-400 mb-2 flex items-center gap-1.5">
                <span>🤖</span> AI Justification
              </p>
              <p className="text-sm text-slate-300 leading-relaxed">{v.xai_justification}</p>
            </div>
          )}

          {/* Detection stats */}
          <div className="bg-slate-800/50 border border-slate-700 rounded-xl divide-y divide-slate-700">
            <div className="px-4 py-3 flex justify-between items-center">
              <span className="text-xs text-slate-400">Confidence</span>
              <div className="text-right">
                <span className="text-sm font-semibold text-white">{formatConfidence(v.confidence_score)}</span>
                {v.confidence_lower != null && (
                  <p className="text-xs text-slate-500">
                    {formatConfidence(v.confidence_lower)}–{formatConfidence(v.confidence_upper ?? 1)} <span className="text-slate-600">(90% CI)</span>
                  </p>
                )}
              </div>
            </div>
            <div className="px-4 py-3 flex justify-between items-center">
              <span className="text-xs text-slate-400">Violation type</span>
              <span className="text-sm font-medium text-white">{v.violation_type}</span>
            </div>
            <div className="px-4 py-3 flex justify-between items-center">
              <span className="text-xs text-slate-400">Frame ID</span>
              <span className="text-xs font-mono text-slate-400">{v.frame_id.slice(0, 8)}…</span>
            </div>
            <div className="px-4 py-3 flex justify-between items-center">
              <span className="text-xs text-slate-400">Camera ID</span>
              <span className="text-xs font-mono text-slate-400">{v.camera_id ? v.camera_id.slice(0, 8) + '…' : '—'}</span>
            </div>
            <div className="px-4 py-3 flex justify-between items-center">
              <span className="text-xs text-slate-400">Threshold used</span>
              <span className="text-sm text-slate-300">{v.threshold_at_detection ?? '—'}</span>
            </div>
            {v.is_gdpr_blurred && (
              <div className="px-4 py-3 flex justify-between items-center">
                <span className="text-xs text-slate-400">GDPR</span>
                <Badge variant="neutral">Faces blurred</Badge>
              </div>
            )}
          </div>

          {/* License plate */}
          <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-4">
            <p className="text-xs text-slate-400 mb-2">License Plate</p>
            <p className="text-2xl font-mono font-bold text-white tracking-widest">
              {v.license_plate_text ?? '—'}
            </p>
            {v.plate_status && (
              <Badge
                variant={v.plate_status === 'VERIFIED' ? 'success' : v.plate_status === 'UNVERIFIED' ? 'warning' : 'neutral'}
                className="mt-2"
              >
                {v.plate_status}
              </Badge>
            )}
          </div>

          {/* Evidence integrity */}
          {v.annotated_image_hash && (
            <div className="bg-slate-800/30 border border-slate-700 rounded-xl p-4">
              <p className="text-xs text-slate-400 mb-1">Evidence Hash (SHA-256)</p>
              <p className="text-xs font-mono text-slate-500 break-all">{v.annotated_image_hash}</p>
            </div>
          )}

          {/* Review actions */}
          {v.operator_status === 'PENDING' && (
            <div className="flex gap-3">
              <button
                onClick={() => reviewMutation.mutate('CONFIRMED')}
                disabled={reviewMutation.isPending}
                className="flex-1 py-2.5 rounded-xl bg-green-700 hover:bg-green-600 disabled:opacity-40 text-white text-sm font-semibold transition-colors"
              >
                ✓ Confirm Violation
              </button>
              <button
                onClick={() => reviewMutation.mutate('DISMISSED')}
                disabled={reviewMutation.isPending}
                className="flex-1 py-2.5 rounded-xl bg-slate-700 hover:bg-slate-600 disabled:opacity-40 text-white text-sm font-semibold transition-colors"
              >
                ✕ Dismiss
              </button>
            </div>
          )}

          {v.reviewed_at && (
            <p className="text-xs text-slate-500 text-center">
              Reviewed {formatDate(v.reviewed_at)}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
