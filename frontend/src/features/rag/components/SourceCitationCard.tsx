import { useState } from 'react';
import { BookOpen, ChevronDown, ChevronRight, FileText, Maximize2, X, Copy, Check } from 'lucide-react';
import type { SourceDocument } from '../../../types';
import { Badge } from '../../../components/common/Badge';

interface SourceCitationCardProps {
  sources: SourceDocument[];
}

export function SourceCitationCard({ sources }: SourceCitationCardProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [selectedSource, setSelectedSource] = useState<SourceDocument | null>(null);
  const [copied, setCopied] = useState(false);

  if (!sources || sources.length === 0) return null;

  const documentCount = new Set(
    sources.map((source) => source.metadata?.source).filter((source) => typeof source === 'string' && source.length > 0)
  ).size;

  const handleCopyExcerpt = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <>
      <div className="border border-slate-800 bg-slate-950/60 rounded-lg overflow-hidden text-xs">
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          className="w-full px-3 py-2 flex items-center justify-between text-slate-400 hover:text-slate-200 hover:bg-slate-900/60 transition"
        >
          <span className="flex items-center gap-1.5 font-medium">
            <BookOpen className="w-3.5 h-3.5 text-amber-400" />
            <span className="text-slate-300 font-semibold">
              {documentCount || sources.length} Dokumen · {sources.length} Kutipan
            </span>
          </span>
          {isOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        </button>

        {isOpen && (
          <div className="p-3 border-t border-slate-800/80 space-y-2 bg-slate-950/90">
            {sources.map((src, idx) => {
              const sourceName =
                (src.metadata?.source as string) ||
                (src.metadata?.file_type as string) ||
                `Dokumen Resmi #${idx + 1}`;

              const pageNum = src.metadata?.page;
              const totalPages = src.metadata?.total_pages;

              return (
                <div
                  key={idx}
                  className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-2 hover:border-slate-700 transition"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <FileText className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                      <span className="font-medium text-slate-200 text-[11px] truncate">
                        {sourceName}
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {pageNum !== undefined && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono text-[10px] text-slate-300">
                          Hal. {String(pageNum)}{totalPages ? `/${String(totalPages)}` : ''}
                        </span>
                      )}
                      {((src as any).bbox || (src.metadata?.bbox as any)) && (
                        <span
                          className="px-1.5 py-0.5 rounded bg-blue-950/80 border border-blue-800/60 font-mono text-[10px] text-blue-300"
                          title="Koordinat Visual Bounding Box Dokumen Fisik"
                        >
                          BBox: [{((src as any).bbox || (src.metadata?.bbox as any)).map((v: number) => Math.round(v)).join(', ')}]
                        </span>
                      )}
                      {src.relevance_score !== undefined && (
                        <Badge variant="emerald" className="text-[10px] font-sans">
                          Kecocokan {Math.round(src.relevance_score * 100)}%
                        </Badge>
                      )}
                    </div>
                  </div>

                  <p className="text-[11px] text-slate-400 leading-relaxed font-sans line-clamp-3 bg-slate-950/60 p-2 rounded border border-slate-800/60">
                    {src.content}
                  </p>

                  <div className="flex justify-end pt-1">
                    <button
                      type="button"
                      onClick={() => setSelectedSource(src)}
                      className="inline-flex items-center gap-1 text-[10px] text-amber-400 hover:text-amber-300 font-medium transition"
                    >
                      <Maximize2 className="w-2.5 h-2.5" />
                      <span>Buka Kutipan Lengkap</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Full Document Excerpt Modal */}
      {selectedSource && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl max-w-2xl w-full p-5 shadow-2xl space-y-4 max-h-[85vh] flex flex-col">
            <div className="flex items-center justify-between pb-3 border-b border-slate-800">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-amber-400" />
                <h3 className="font-semibold text-slate-200 text-sm truncate max-w-md">
                  {(selectedSource.metadata?.source as string) || 'Kutipan Dokumen Resmi'}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSource(null)}
                className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto bg-slate-950/80 border border-slate-800 p-4 rounded-lg text-xs leading-relaxed text-slate-300 font-sans whitespace-pre-wrap selection:bg-amber-500/30">
              {selectedSource.content}
            </div>

            <div className="flex items-center justify-between pt-2">
              <div className="text-[11px] text-slate-500 font-mono flex items-center gap-2">
                {Boolean(selectedSource.metadata?.page) && (
                  <span>Halaman: {String(selectedSource.metadata?.page)}</span>
                )}
                {Boolean((selectedSource as any).bbox || selectedSource.metadata?.bbox) && (
                  <span className="text-blue-400 bg-blue-950/60 px-2 py-0.5 rounded border border-blue-800/40">
                    BBox: [{((selectedSource as any).bbox || selectedSource.metadata?.bbox).join(', ')}]
                  </span>
                )}
                {Boolean(selectedSource.metadata?.file_type) && (
                  <span>• Tipe: {String(selectedSource.metadata?.file_type)}</span>
                )}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleCopyExcerpt(selectedSource.content)}
                  className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium transition border border-slate-700"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copied ? 'Tersalin' : 'Salin Kutipan'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedSource(null)}
                  className="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold transition"
                >
                  Tutup
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
