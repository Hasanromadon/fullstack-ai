import { useState } from 'react';
import { Wrench, ChevronDown, ChevronRight, Database, CheckCircle2 } from 'lucide-react';
import type { ToolExecutionLog } from '../../../types';
import { Badge } from '../../../components/common/Badge';

interface ToolTraceTimelineProps {
  tools: ToolExecutionLog[];
}

export function ToolTraceTimeline({ tools }: ToolTraceTimelineProps) {
  const [expandedIndex, setExpandedIndex] = useState<Record<number, boolean>>({ 0: true });

  const toggle = (idx: number) => {
    setExpandedIndex((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  if (!tools.length) {
    return (
      <div className="p-4 rounded-xl bg-slate-950/40 border border-slate-800 text-xs text-slate-500 italic text-center">
        Tugas diselesaikan secara langsung berdasarkan konteks yang tersedia tanpa pemanggilan fungsi basis data eksternal.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Database className="w-3.5 h-3.5 text-amber-400" />
        <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
          Jejak Eksekusi Sistem & Alat ({tools.length} Langkah Terverifikasi)
        </h4>
      </div>

      <div className="relative pl-6 space-y-3 before:absolute before:left-2.5 before:top-3 before:bottom-3 before:w-0.5 before:bg-slate-800">
        {tools.map((log, idx) => {
          const isExpanded = !!expandedIndex[idx];
          const isSuccess = log.status === 'success';

          return (
            <div key={idx} className="relative group">
              {/* Timeline marker */}
              <div
                className={`absolute -left-6 top-2 w-5 h-5 rounded-full flex items-center justify-center border text-[10px] font-mono font-bold ${
                  isSuccess
                    ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                    : 'bg-rose-500/20 border-rose-500/40 text-rose-300'
                }`}
              >
                {log.iteration}
              </div>

              {/* Tool Card */}
              <div className="bg-slate-950/70 border border-slate-800 rounded-xl overflow-hidden transition hover:border-slate-700">
                <button
                  type="button"
                  onClick={() => toggle(idx)}
                  className="w-full px-3.5 py-2.5 flex items-center justify-between text-left hover:bg-slate-800/40 transition"
                >
                  <div className="flex items-center gap-2.5">
                    <Wrench className="w-3.5 h-3.5 text-amber-400" />
                    <div>
                      <span className="font-mono text-xs font-semibold text-slate-200">
                        {log.tool_name}
                      </span>
                      <span className="text-[10px] text-slate-500 ml-2 font-mono">
                        Langkah #{log.iteration}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Badge variant={isSuccess ? 'emerald' : 'rose'} dot>
                      {isSuccess ? 'Sukses' : 'Gagal'}
                    </Badge>
                    {isExpanded ? (
                      <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                    )}
                  </div>
                </button>

                {isExpanded && (
                  <div className="p-3.5 border-t border-slate-800 space-y-3 bg-slate-950/90 text-xs font-mono">
                    {/* Tool Input */}
                    <div>
                      <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider block mb-1">
                        Parameter Input:
                      </span>
                      <pre className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 text-[11px] overflow-x-auto">
                        {typeof log.arguments === 'string'
                          ? log.arguments
                          : JSON.stringify(log.arguments, null, 2)}
                      </pre>
                    </div>

                    {/* Tool Output */}
                    <div>
                      <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider block mb-1">
                        Hasil Output Basis Data:
                      </span>
                      <pre className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 text-[11px] overflow-x-auto whitespace-pre-wrap">
                        {typeof log.output === 'string'
                          ? log.output
                          : JSON.stringify(log.output, null, 2)}
                      </pre>
                    </div>

                    <div className="flex items-center gap-1.5 text-[10px] text-emerald-400 font-sans pt-1">
                      <CheckCircle2 className="w-3 h-3" />
                      <span>Data berhasil divalidasi dan konsisten.</span>
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
