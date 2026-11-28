import { useQuery } from '@tanstack/react-query';
import { BarChart3, Info, X } from 'lucide-react';
import { ragApi } from '../../../api/endpoints';
import { formatMs, formatPercent } from '../../../utils/formatters';

interface QualityMetricsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
}

type Metrics = Partial<Record<string, number>>;

const INDICATORS = [
  {
    key: 'avg_context_precision',
    label: 'Context Precision',
    desc: 'Seberapa murni cuplikan yang dikirim ke LLM terhadap pertanyaan. Estimasi heuristik berbasis kata.',
  },
  {
    key: 'avg_groundedness',
    label: 'Groundedness',
    desc: 'Estimasi kecocokan jawaban dengan sumber. Penolakan dihitung 100%. Bukan audit kebenaran.',
  },
  {
    key: 'avg_answer_relevance',
    label: 'Answer Relevance',
    desc: 'Estimasi keterkaitan jawaban dengan pertanyaan.',
  },
  {
    key: 'avg_citation_coverage',
    label: 'Citation Coverage',
    desc: 'Proporsi kutipan yang memiliki metadata sumber. Tidak memvalidasi isi klaim.',
  },
] as const;

export function QualityMetricsDrawer({ isOpen, onClose }: QualityMetricsDrawerProps) {
  const { data: metricsRes } = useQuery({
    queryKey: ['ragMetrics'],
    queryFn: ragApi.getMetrics,
    refetchInterval: 30000,
    enabled: isOpen,
  });

  if (!isOpen) return null;

  const metrics = (metricsRes?.data || {}) as Metrics;
  const total = metrics.total_queries ?? 0;
  const hasData = total > 0;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-xl w-full p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between pb-3 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-slate-800 border border-slate-700 flex items-center justify-center text-amber-400">
              <BarChart3 className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-100 text-sm">Metrik kualitas</h3>
              <p className="text-[10px] text-slate-400">Indikasi otomatis, bukan jaminan kebenaran jawaban</p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Tutup"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 flex items-start gap-2.5 leading-relaxed">
          <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <p className="text-[11px] text-slate-400">
            Angka dihitung dari <strong className="text-slate-300">seluruh kueri sejak data telemetri server dimulai</strong>{' '}
            (semua pengguna dan tenant, termasuk pengujian), bukan hanya sesi Anda. Skornya heuristik; selalu periksa sumber
            setiap jawaban.
          </p>
        </div>

        {!hasData ? (
          <div className="py-8 text-center text-xs text-slate-500">
            Belum ada data. Ajukan pertanyaan terlebih dahulu.
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
              {[
                { label: 'Kueri', value: total.toLocaleString('id-ID') },
                { label: 'Kena cache', value: formatPercent(metrics.cache_hit_rate) },
                { label: 'Ditolak', value: formatPercent(metrics.refusal_rate) },
                { label: 'Latensi rata-rata', value: formatMs(metrics.avg_latency_ms) },
              ].map((s) => (
                <div key={s.label} className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800">
                  <div className="text-sm font-bold text-slate-100 font-mono">{s.value}</div>
                  <div className="text-[10px] text-slate-500">{s.label}</div>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {INDICATORS.map((m) => {
                const value = metrics[m.key];
                return (
                  <div key={m.key} className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                    <span className="text-xs font-semibold text-slate-200">{m.label}</span>
                    <div className="text-xl font-bold text-amber-300 font-mono">
                      {value === undefined ? <span className="text-slate-500 text-sm font-sans">Belum diukur</span> : formatPercent(value)}
                    </div>
                    <p className="text-[10px] text-slate-400 leading-normal">{m.desc}</p>
                  </div>
                );
              })}
            </div>
          </>
        )}

        <div className="pt-2 border-t border-slate-800 flex justify-end">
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
