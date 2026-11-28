import React, { useState } from 'react';
import { UploadCloud, FileText, AlertTriangle, Loader2, ShieldCheck, CheckCircle2 } from 'lucide-react';
import { useDocumentIngestion } from '../hooks/useDocumentIngestion';
import { Badge } from '../../../components/common/Badge';

export function IngestionDropzone() {
  const [dragOver, setDragOver] = useState(false);
  const { upload, isUploading, uploadError, job, isPolling, reset } = useDocumentIngestion();

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      upload(e.target.files[0]);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      upload(e.dataTransfer.files[0]);
    }
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4 shadow-sm">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <UploadCloud className="w-4 h-4 text-amber-400" />
          <h3 className="text-xs font-semibold text-slate-200">
            Unggah Dokumen Kebijakan Resmi
          </h3>
        </div>
        <span className="text-[10px] text-slate-500 font-mono">PDF, Gambar/Scan, MD, TXT (Maks 10MB)</span>
      </div>

      {/* Drag & Drop Box */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        className={`border-2 border-dashed rounded-xl p-5 text-center transition cursor-pointer relative ${
          dragOver
            ? 'border-amber-500 bg-amber-500/5'
            : 'border-slate-800 hover:border-slate-700 bg-slate-950/40'
        }`}
      >
        <input
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,.txt,.md,.markdown"
          onChange={handleFileChange}
          disabled={isUploading}
          className="absolute inset-0 opacity-0 cursor-pointer disabled:cursor-not-allowed"
        />

        <div className="flex flex-col items-center gap-2">
          <div className="w-9 h-9 rounded-lg bg-slate-800/80 border border-slate-700/80 flex items-center justify-center text-slate-400">
            {isUploading ? (
              <Loader2 className="w-4 h-4 animate-spin text-amber-400" />
            ) : (
              <FileText className="w-4 h-4 text-amber-400" />
            )}
          </div>
          <div>
            <p className="text-xs font-medium text-slate-200">
              Tarik & Letakkan file di sini atau <span className="text-amber-400 underline font-semibold">Pilih Berkas</span>
            </p>
            <p className="text-[10px] text-slate-500 mt-1">
              Dokumen akan otomatis diverifikasi, dipindai keamanan, dan diindeks ke basis pengetahuan.
            </p>
          </div>
        </div>
      </div>

      {/* Upload Error Display */}
      {uploadError && (
        <div className="p-2.5 rounded bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs flex items-center gap-2">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>{uploadError.message}</span>
        </div>
      )}

      {/* Active Job Status Card */}
      {job && (
        <div className="p-3.5 rounded-lg bg-slate-950/80 border border-slate-800 space-y-2.5 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 min-w-0">
              <FileText className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <span className="font-medium text-slate-200 text-[11px] truncate">{job.filename}</span>
            </div>
            <Badge
              variant={
                job.status === 'COMPLETED'
                  ? 'emerald'
                  : job.status === 'FAILED'
                  ? 'rose'
                  : 'amber'
              }
              dot
            >
              {job.status === 'COMPLETED'
                ? 'Terverifikasi'
                : job.status === 'FAILED'
                ? 'Gagal'
                : 'Memproses...'}
            </Badge>
          </div>

          {job.status === 'COMPLETED' ? (
            <div className="space-y-1.5 pt-1 border-t border-slate-800/60 text-[11px]">
              <div className="flex items-center gap-1.5 text-emerald-400">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Dokumen sukses diindeks ke basis pengetahuan.</span>
              </div>
              <div className="flex items-center gap-1.5 text-slate-400 text-[10px]">
                <ShieldCheck className="w-3.5 h-3.5 text-indigo-400" />
                <span>Pemeriksaan keamanan & isolasi instruksi aman (Passed).</span>
              </div>
            </div>
          ) : isPolling ? (
            <div className="flex items-center gap-2 text-slate-400 text-[11px] pt-1">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" />
              <span>Memproses teks, mengekstrak tabel, dan mengindeks...</span>
            </div>
          ) : null}

          {job.status === 'COMPLETED' && (
            <div className="flex justify-end pt-1">
              <button
                type="button"
                onClick={reset}
                className="text-[10px] text-slate-500 hover:text-slate-300 underline transition"
              >
                Unggah Dokumen Lain
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
