import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Award, ShieldCheck, ChevronDown, ChevronUp } from 'lucide-react';
import { ragApi } from '../../../api/endpoints';
import { formatPercent } from '../../../utils/formatters';

export function QualityMetricsBar() {
  const [isExpanded, setIsExpanded] = useState(false);
  const { data: metricsRes } = useQuery({
    queryKey: ['ragMetrics'],
    queryFn: ragApi.getMetrics,
    refetchInterval: 30000,
  });

  const metrics = (metricsRes?.data || {}) as Record<string, number>;

  const items = [
    {
      label: 'Context Precision@K',
      value: metrics.avg_context_precision,
      desc: 'Signal-to-noise ratio cuplikan dokumen',
    },
    {
      label: 'Groundedness / Faithfulness',
      value: metrics.avg_groundedness,
      desc: 'Estimasi heuristik kecocokan jawaban dengan sumber',
    },
    {
      label: 'Answer Relevance',
      value: metrics.avg_answer_relevance,
      desc: 'Ketepatan substansi terhadap pertanyaan',
    },
    {
      label: 'Citation Coverage',
      value: metrics.avg_citation_coverage,
      desc: 'Proporsi kutipan retrieval yang memiliki metadata sumber',
    },
  ];

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-sm transition-all duration-200">
      {/* Compact Collapsible Header */}
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full px-4 py-2.5 flex items-center justify-between text-left hover:bg-slate-800/40 transition"
      >
        <div className="flex items-center gap-2">
          <Award className="w-4 h-4 text-amber-400" />
          <span className="text-xs font-semibold text-slate-200">
            Audit & Telemetri Integritas RAG
          </span>
          <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] bg-emerald-500/10 text-emerald-400 font-medium border border-emerald-500/20">
            <ShieldCheck className="w-3 h-3" />
            Metrik aktual
          </span>
        </div>

        <div className="flex items-center gap-2 text-slate-400 hover:text-slate-200 text-xs">
          <span className="text-[11px] font-medium hidden sm:inline">
            {isExpanded ? 'Tutup Telemetri' : 'Lihat Metrik Ragas/TruLens'}
          </span>
          {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </div>
      </button>

      {/* Expanded Metrics Detail Grid */}
      {isExpanded && (
        <div className="p-4 pt-1 border-t border-slate-800/80 bg-slate-950/60">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
            {items.map((m) => (
              <div
                key={m.label}
                className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800/80 space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-medium text-slate-400 truncate">
                    {m.label}
                  </span>
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                </div>
                <div className="text-base font-bold text-amber-300 font-mono">
                  {m.value === undefined ? '—' : formatPercent(m.value)}
                </div>
                <p className="text-[9px] text-slate-500 leading-tight">{m.desc}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
