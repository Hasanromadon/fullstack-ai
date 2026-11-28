import { Zap, Clock } from 'lucide-react';
import { formatMs } from '../../../utils/formatters';

interface MetricPillsProps {
  ttft: number | null;
  totalMs: number | null;
  tokensCount: number;
}

export function MetricPills({ ttft, totalMs, tokensCount }: MetricPillsProps) {
  const speed =
    totalMs && totalMs > 0 ? ((tokensCount / totalMs) * 1000).toFixed(1) : null;

  return (
    <div className="flex items-center gap-2.5 text-xs">
      {ttft !== null && (
        <div className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-800/80 border border-slate-700/60">
          <Zap className="w-3.5 h-3.5 text-amber-400" />
          <span className="text-slate-400">TTFT:</span>
          <span className="font-mono font-semibold text-amber-300">{formatMs(ttft)}</span>
          <span
            className={`text-[9px] px-1 py-0.2 rounded font-medium ${
              ttft < 300
                ? 'bg-emerald-500/20 text-emerald-300'
                : ttft < 800
                ? 'bg-amber-500/20 text-amber-300'
                : 'bg-rose-500/20 text-rose-300'
            }`}
          >
            {ttft < 300 ? 'Ultra Fast' : ttft < 800 ? 'Normal' : 'High Latency'}
          </span>
        </div>
      )}

      {totalMs !== null && (
        <div className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-800/80 border border-slate-700/60">
          <Clock className="w-3.5 h-3.5 text-indigo-400" />
          <span className="text-slate-400">Total:</span>
          <span className="font-mono font-semibold text-indigo-300">{formatMs(totalMs)}</span>
          {speed && <span className="text-slate-400 text-[10px]">({speed} w/s)</span>}
        </div>
      )}
    </div>
  );
}
