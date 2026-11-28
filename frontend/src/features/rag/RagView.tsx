import { useState } from 'react';
import {
  RotateCcw,
  Check,
  Copy,
  FolderOpen,
  Download,
  Printer,
  ShieldCheck,
  ChevronDown,
} from 'lucide-react';
import { useRagChat } from './hooks/useRagChat';
import { ChatFeed } from './components/ChatFeed';
import { DocumentCatalogModal } from './components/DocumentCatalogModal';
import { QualityMetricsDrawer } from './components/QualityMetricsDrawer';
import { Button } from '../../components/common/Button';

/** Bagian acak dari ID sesi; awalan `rag-sess-` sama untuk semua sesi sehingga tidak informatif. */
const shortSession = (id: string) => id.replace(/^rag-sess-/, '').slice(0, 7);

export function RagView() {
  const {
    sessionId,
    messages,
    sendMessage,
    stopGenerating,
    isLoading,
    updateMessageFeedback,
    resetSession,
  } = useRagChat();

  const [copiedSession, setCopiedSession] = useState(false);
  const [isCatalogOpen, setIsCatalogOpen] = useState(false);
  const [isTelemetryOpen, setIsTelemetryOpen] = useState(false);
  const [exportDropdownOpen, setExportDropdownOpen] = useState(false);

  const handleCopySession = () => {
    navigator.clipboard.writeText(sessionId);
    setCopiedSession(true);
    setTimeout(() => setCopiedSession(false), 2000);
  };

  const handleExportMarkdown = () => {
    setExportDropdownOpen(false);
    if (!messages || messages.length === 0) return;
    const dateStr = new Date().toISOString().split('T')[0];
    let md = `# Laporan Tanya Jawab Dokumen\n`;
    md += `Tanggal: ${dateStr}\n`;
    md += `ID Sesi: ${sessionId}\n`;
    md += `Platform: Local RAG ID\n\n`;
    md += `---\n\n`;

    messages.forEach((m, idx) => {
      const sender = m.sender === 'user' ? 'Pertanyaan Karyawan' : 'Jawaban Asisten Resmi';
      md += `### ${idx + 1}. ${sender} (${m.timestamp || ''})\n\n`;
      md += `${m.text}\n\n`;
      if (m.sources && m.sources.length > 0) {
        md += `**Rujukan Dokumen:**\n`;
        m.sources.forEach((s) => {
          const docName = (s.metadata?.source as string) || 'Dokumen Kebijakan';
          md += `- ${docName} (Kesesuaian: ${Math.round((s.relevance_score || 0) * 100)}%)\n`;
        });
        md += `\n`;
      }
      md += `---\n\n`;
    });

    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `Tanya_Jawab_${shortSession(sessionId)}_${dateStr}.md`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handlePrint = () => {
    setExportDropdownOpen(false);
    window.print();
  };

  return (
    <div className="space-y-3.5">
      {/* Sleek Workspace Action Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 bg-slate-900/90 border border-slate-800 rounded-xl px-4 py-2.5 shadow-sm">
        {/* Left: Session ID & Telemetry Pill */}
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse shrink-0" />
          <button
            type="button"
            onClick={handleCopySession}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-200 hover:text-amber-300 font-mono transition"
            title="Klik untuk salin ID Sesi"
          >
            <span>Sesi: {sessionId ? shortSession(sessionId) : 'Baru'}</span>
            {copiedSession ? (
              <Check className="w-3 h-3 text-emerald-400" />
            ) : (
              <Copy className="w-3 h-3 text-slate-500" />
            )}
          </button>

          <span className="text-slate-700 hidden sm:inline">|</span>

          {/* Quick Telemetry Trigger Pill */}
          <button
            type="button"
            onClick={() => setIsTelemetryOpen(true)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/20 text-[11px] font-medium transition cursor-pointer"
            title="Buka metrik kualitas RAG"
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>Metrik kualitas</span>
          </button>
        </div>

        {/* Right Action Group: Document Catalog, Export & Reset Session */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Document Catalog Button */}
          <Button
            variant="secondary"
            onClick={() => setIsCatalogOpen(true)}
            leftIcon={<FolderOpen className="w-3.5 h-3.5 text-amber-400" />}
          >
            Katalog Dokumen
          </Button>

          {/* Export Report Dropdown */}
          <div className="relative">
            <Button
              variant="secondary"
              onClick={() => setExportDropdownOpen(!exportDropdownOpen)}
              leftIcon={<Download className="w-3.5 h-3.5 text-slate-400" />}
            >
              <span>Ekspor</span>
              <ChevronDown className="w-3 h-3 text-slate-500 ml-0.5" />
            </Button>

            {exportDropdownOpen && (
              <div className="absolute right-0 mt-2 w-48 rounded-xl bg-slate-900 border border-slate-800 shadow-2xl p-1 z-30 space-y-0.5 text-xs">
                <button
                  type="button"
                  onClick={handleExportMarkdown}
                  className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-800 text-slate-300 hover:text-slate-100 flex items-center gap-2 transition"
                >
                  <Download className="w-3.5 h-3.5 text-amber-400" />
                  <span>Unduh File (.md)</span>
                </button>
                <button
                  type="button"
                  onClick={handlePrint}
                  className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-800 text-slate-300 hover:text-slate-100 flex items-center gap-2 transition"
                >
                  <Printer className="w-3.5 h-3.5 text-indigo-400" />
                  <span>Cetak / Simpan PDF</span>
                </button>
              </div>
            )}
          </div>

          {/* New Session Button */}
          <Button
            variant="secondary"
            onClick={resetSession}
            leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
          >
            Sesi Baru
          </Button>
        </div>
      </div>

      {/* Full Canvas Chat Feed */}
      <main className="w-full">
        <ChatFeed
          messages={messages}
          onSendMessage={sendMessage}
          onStopGenerating={stopGenerating}
          onUpdateFeedback={updateMessageFeedback}
          isLoading={isLoading}
          sessionId={sessionId}
        />
      </main>

      {/* Document Catalog & Upload Modal */}
      <DocumentCatalogModal
        isOpen={isCatalogOpen}
        onClose={() => setIsCatalogOpen(false)}
      />

      {/* Quality Telemetry Audit Drawer */}
      <QualityMetricsDrawer
        isOpen={isTelemetryOpen}
        onClose={() => setIsTelemetryOpen(false)}
      />
    </div>
  );
}
