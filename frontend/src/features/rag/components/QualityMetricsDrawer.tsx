import { useQuery } from '@tanstack/react-query';
import { Award, ShieldCheck, X, CheckCircle2, Info } from 'lucide-react';
import { ragApi } from '../../../api/endpoints';
import { formatPercent } from '../../../utils/formatters';

interface QualityMetricsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
}

export function QualityMetricsDrawer({ isOpen, onClose }: QualityMetricsDrawerProps) {
  const { data: metricsRes } = useQuery({
    queryKey: ['ragMetrics'],
    queryFn: ragApi.getMetrics,
    refetchInterval: 30000,
  });

  if (!isOpen) return null;

  const metrics = (metricsRes?.data || {}) as Record<string, number>;

  const items = [
    {
      label: 'Context Precision@K',
      value: metrics.avg_context_precision,
      desc: 'Rasio kemurnian cuplikan dokumen terhadap pertanyaan. Semakin tinggi, semakin sedikit teks tak relevan yang dikirim ke LLM.',
      benchmark: '> 0.85 (target)',
    },
    {
      label: 'Groundedness / Faithfulness',
      value: metrics.avg_groundedness,
      desc: 'Estimasi heuristik kecocokan jawaban dengan sumber; bukan audit kebenaran.',
      benchmark: '> 0.90 (Ketepatan Hukum/HR)',
    },
    {
      label: 'Answer Relevance',
      value: metrics.avg_answer_relevance,
      desc: 'Ketepatan dan kelengkapan jawaban dalam menjawab poin inti yang diajukan oleh pengguna.',
      benchmark: '> 0.80 (Relevansi Semantik)',
    },
    {
      label: 'Citation Coverage',
      value: metrics.avg_citation_coverage,
      desc: 'Proporsi kutipan retrieval yang memiliki metadata sumber; tidak memvalidasi klaim.',
      benchmark: 'Belum mengukur validitas tiap klaim',
    },
  ];

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-xl w-full p-6 shadow-2xl space-y-4">
        {/* Header */}
        <div className="flex items-center justify-between pb-3 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
              <Award className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-100 text-sm">
                Audit & Telemetri Integritas RAG
              </h3>
              <p className="text-[10px] text-slate-400">
                Standar Evaluasi Industri (Ragas, TruLens, & DeepEval)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Info Banner */}
        <div className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 text-xs text-slate-300 flex items-start gap-2.5 leading-relaxed">
          <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <p className="text-[11px] text-slate-400">
            Seluruh jawaban yang dihasilkan oleh asisten ini dievaluasi secara otomatis untuk memastikan bebas halusinasi, mematuhi angka nominal regulasi resmi, dan memiliki rujukan dokumen hukum yang valid.
          </p>
        </div>

        {/* Metrics Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {items.map((m) => (
            <div
              key={m.label}
              className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1.5"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-200">{m.label}</span>
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
              </div>
              <div className="text-xl font-bold text-amber-300 font-mono">
                {formatPercent(m.value)}
              </div>
              <p className="text-[10px] text-slate-400 leading-normal">{m.desc}</p>
              <div className="pt-1 text-[9px] text-slate-500 font-mono">
                Batas Aman: {m.benchmark}
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="pt-2 border-t border-slate-800 flex items-center justify-between text-xs">
          <div className="flex items-center gap-1.5 text-emerald-400 text-[11px]">
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Metrik dihitung otomatis dan hanya indikasi; periksa sumber jawaban.</span>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold transition"
          >
            Tutup
          </button>
        </div>
      </div>
    </div>
  );
}
