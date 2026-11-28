import { useState } from 'react';
import { CheckCircle2, Clock, ShieldCheck, Tag } from 'lucide-react';
import type { TicketAnalysis, LatencyMetrics } from '../../../types';
import { Badge, type BadgeVariant } from '../../../components/common/Badge';
import { Card } from '../../../components/common/Card';
import { formatMs } from '../../../utils/formatters';

interface ExtractionResultCardProps {
  data: TicketAnalysis;
  latency?: LatencyMetrics;
  fallbackUsed?: boolean;
}

export function ExtractionResultCard({ data, latency, fallbackUsed }: ExtractionResultCardProps) {
  const [completedItems, setCompletedItems] = useState<Record<number, boolean>>({});

  const toggleItem = (idx: number) => {
    setCompletedItems((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  const sentimentVariant: Record<string, BadgeVariant> = {
    positive: 'emerald',
    neutral: 'slate',
    negative: 'rose',
  };

  const priorityVariant: Record<string, BadgeVariant> = {
    low: 'sky',
    medium: 'amber',
    high: 'rose',
    critical: 'rose',
  };

  return (
    <Card
      header={
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
            <h3 className="text-sm font-semibold text-slate-200">
              Hasil Ekstraksi & Struktur Data Terverifikasi
            </h3>
          </div>
          <div className="flex items-center gap-2 text-xs">
            {fallbackUsed && (
              <Badge variant="amber">Fallback Model Used</Badge>
            )}
            {latency && (
              <div className="flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700/60 font-mono">
                <Clock className="w-3 h-3 text-indigo-400" />
                <span>{formatMs(latency.total_ms)}</span>
              </div>
            )}
          </div>
        </div>
      }
    >
      <div className="space-y-5">
        {/* Metadata Badges */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Tag className="w-3.5 h-3.5 text-slate-500" />
            <span>Kategori:</span>
            <Badge variant="indigo">{data.category}</Badge>
          </div>

          <div className="flex items-center gap-1.5 text-xs text-slate-400 ml-2">
            <span>Sentimen:</span>
            <Badge variant={sentimentVariant[data.sentiment] || 'slate'} dot>
              {data.sentiment.toUpperCase()}
            </Badge>
          </div>

          <div className="flex items-center gap-1.5 text-xs text-slate-400 ml-2">
            <span>Prioritas:</span>
            <Badge variant={priorityVariant[data.priority] || 'slate'} dot>
              {data.priority.toUpperCase()}
            </Badge>
          </div>
        </div>

        {/* Summary */}
        <div className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-1">
          <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
            Executive Summary
          </span>
          <p className="text-sm text-slate-200 font-medium leading-relaxed">
            {data.summary}
          </p>
        </div>

        {/* Action Items */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Recommended Action Items ({data.action_items.length})
            </span>
            <span className="text-[11px] text-slate-500">
              {Object.values(completedItems).filter(Boolean).length} / {data.action_items.length} selesai
            </span>
          </div>

          <div className="space-y-1.5">
            {data.action_items.map((item, idx) => {
              const isChecked = !!completedItems[idx];
              return (
                <div
                  key={idx}
                  onClick={() => toggleItem(idx)}
                  className={`flex items-start gap-2.5 p-2.5 rounded-lg border transition cursor-pointer ${
                    isChecked
                      ? 'bg-emerald-500/5 border-emerald-500/20 text-slate-400'
                      : 'bg-slate-950/40 border-slate-800 hover:border-slate-700 text-slate-200'
                  }`}
                >
                  <CheckCircle2
                    className={`w-4 h-4 mt-0.5 shrink-0 transition ${
                      isChecked ? 'text-emerald-400 fill-emerald-500/20' : 'text-slate-600'
                    }`}
                  />
                  <span className={`text-xs leading-relaxed ${isChecked ? 'line-through text-slate-500' : ''}`}>
                    {item}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </Card>
  );
}
