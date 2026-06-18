'use client';

import { useState, useCallback } from 'react';
import { useDropzone } from 'react-dropzone';
import { getToken } from '@/lib/auth';

interface UploadResult { batch_id: string; file_count: number; status: string }

export default function UploadPage() {
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState('');
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);

  const onDrop = useCallback(async (files: File[]) => {
    if (files.length === 0) return;
    setError(''); setResult(null); setUploading(true); setProgress(10);

    const formData = new FormData();
    formData.append('file', files[0]);

    try {
      const token = getToken();
      const res = await fetch('/api/v1/frames/batch', {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: formData,
      });
      setProgress(80);
      if (!res.ok) throw new Error(await res.text());
      const data: UploadResult = await res.json();
      setProgress(100);
      setResult(data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setUploading(false);
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'image/jpeg': ['.jpg', '.jpeg'],
      'image/png': ['.png'],
      'image/tiff': ['.tiff', '.tif'],
      'application/zip': ['.zip'],
      'application/x-tar': ['.tar'],
    },
    maxSize: 2 * 1024 * 1024 * 1024, // 2 GB
    multiple: false,
  });

  return (
    <div className="p-6 space-y-6 max-w-2xl">
      <div>
        <h1 className="text-2xl font-bold">Batch Upload</h1>
        <p className="text-slate-400 text-sm">Process image archives or individual frames for retrospective analysis</p>
      </div>

      <div
        {...getRootProps()}
        className={`border-2 border-dashed rounded-2xl p-12 text-center cursor-pointer transition-colors
          ${isDragActive ? 'border-blue-500 bg-blue-900/10' : 'border-slate-600 hover:border-slate-500 hover:bg-slate-800/30'}`}
      >
        <input {...getInputProps()} />
        <div className="text-5xl mb-4">📁</div>
        {isDragActive ? (
          <p className="text-blue-400 font-medium">Drop the file here…</p>
        ) : (
          <>
            <p className="text-white font-medium mb-1">Drag & drop a file here, or click to select</p>
            <p className="text-slate-400 text-sm">Supports JPEG, PNG, TIFF, ZIP, TAR archives up to 2 GB</p>
          </>
        )}
      </div>

      {uploading && (
        <div className="space-y-2">
          <div className="flex justify-between text-xs text-slate-400">
            <span>Uploading…</span><span>{progress}%</span>
          </div>
          <div className="h-2 bg-slate-700 rounded-full overflow-hidden">
            <div className="h-full bg-blue-500 rounded-full transition-all duration-300" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}

      {error && (
        <div className="bg-red-900/20 border border-red-800 rounded-lg px-4 py-3 text-sm text-red-400">{error}</div>
      )}

      {result && (
        <div className="bg-green-900/20 border border-green-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-green-400 font-semibold">
            <span className="text-xl">✓</span> Batch queued successfully
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div className="bg-slate-800 rounded-lg p-3">
              <p className="text-xs text-slate-400">Batch ID</p>
              <p className="font-mono text-xs text-white truncate">{result.batch_id}</p>
            </div>
            <div className="bg-slate-800 rounded-lg p-3">
              <p className="text-xs text-slate-400">Images Queued</p>
              <p className="font-semibold text-white">{result.file_count}</p>
            </div>
          </div>
          <p className="text-xs text-slate-400">Results will appear in the Violations page as frames are processed.</p>
        </div>
      )}
    </div>
  );
}
