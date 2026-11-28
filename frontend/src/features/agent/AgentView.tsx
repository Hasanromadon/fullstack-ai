import { useState } from 'react';
import { Bot, Sparkles, Clock, CheckCircle2, RotateCcw, ShieldCheck } from 'lucide-react';
import { useAgentWorkflow } from './hooks/useAgentWorkflow';
import { ToolTraceTimeline } from './components/ToolTraceTimeline';
import { Card } from '../../components/common/Card';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { formatMs } from '../../utils/formatters';

export function AgentView() {
  const [question, setQuestion] = useState(
    'Tolong periksa status pesanan ORD-001, apa barangnya dan ke mana alamat pengirimannya?'
  );
  const [sessionId, setSessionId] = useState<string>(() => `agent-${Math.random().toString(36).substring(2, 8)}`);

  const agent = useAgentWorkflow();

  const handleRun = () => {
    if (!question.trim()) return;
    agent.mutate({
      question,
      session_id: sessionId,
    });
  };

  const handleResetSession = () => {
    setSessionId(`agent-${Math.random().toString(36).substring(2, 8)}`);
    agent.reset();
  };

  const scenarios = [
    {
      title: 'Validasi Pesanan Logistik ORD-001',
      desc: 'Pemeriksaan rincian resi, kurir pengiriman, dan nama barang pesanan',
      prompt: 'Tolong periksa status pesanan ORD-001, apa barangnya dan ke mana alamat pengirimannya?',
    },
    {
      title: 'Audit Ketersediaan Stok Gudang SKU-001',
      desc: 'Pengecekan jumlah inventaris fisik aktual di sistem gudang pusat',
      prompt: 'Apakah stok untuk barang dengan kode SKU-001 masih tersedia di gudang utama?',
    },
    {
      title: 'Evaluasi Pembatalan Pesanan ORD-002',
      desc: 'Penalaran aturan kelayakan pembatalan pesanan berdasarkan status terkini',
      prompt: 'Pelanggan ingin membatalkan pesanan ORD-002. Cek dulu apakah statusnya sudah shipped atau masih pending?',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Input Card */}
      <Card
        header={
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-lg bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-200">
                  Asisten Operasional & Eksekusi Alur Kerja
                </h2>
                <p className="text-[10px] text-slate-400">
                  Penalaran Multi-Langkah & Integrasi Basis Data Operasional
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="text-slate-400 font-mono text-[11px]">Sesi: {sessionId}</span>
              <button
                type="button"
                onClick={handleResetSession}
                className="p-1 rounded text-slate-500 hover:text-slate-300 transition"
                title="Reset Sesi Percakapan"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Instruksi Tugas Operasional
            </label>
            <textarea
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              rows={3}
              disabled={agent.isPending}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs sm:text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50 transition disabled:opacity-60 leading-relaxed"
              placeholder="Instruksikan pengecekan data pesanan, audit inventaris, atau status pengiriman..."
            />
          </div>

          {/* Scenario Cards */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-medium text-slate-400 block">
              Skenario Operasional Siap Uji:
            </span>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              {scenarios.map((sc) => (
                <div
                  key={sc.title}
                  onClick={() => setQuestion(sc.prompt)}
                  className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 hover:border-amber-500/40 hover:bg-slate-900/60 transition cursor-pointer space-y-1 group"
                >
                  <span className="text-xs font-semibold text-slate-300 group-hover:text-amber-300 transition block">
                    {sc.title}
                  </span>
                  <p className="text-[11px] text-slate-500 leading-normal line-clamp-2">
                    {sc.desc}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-800/60">
            <Button
              onClick={handleRun}
              isLoading={agent.isPending}
              disabled={!question.trim()}
              leftIcon={<Sparkles className="w-3.5 h-3.5" />}
            >
              Eksekusi Alur Kerja
            </Button>
            <div className="flex items-center gap-1.5 text-xs text-slate-400">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span className="text-[11px]">Database Operasional Terverifikasi</span>
            </div>
          </div>

          {agent.isError && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs">
              {agent.error?.message || 'Gagal mengeksekusi alur kerja operasional'}
            </div>
          )}
        </div>
      </Card>

      {/* Output & Execution Trace */}
      {agent.data?.data && (
        <Card
          header={
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-slate-200">
                  Hasil Analisis & Tindakan Operasional
                </h3>
              </div>
              <div className="flex items-center gap-2 text-xs">
                <Badge variant="indigo">
                  {agent.data.data.iterations} Tahapan Penalaran
                </Badge>
                {agent.data.latency && (
                  <div className="flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700/60 font-mono text-[11px]">
                    <Clock className="w-3 h-3 text-indigo-400" />
                    <span>{formatMs(agent.data.latency.total_ms)}</span>
                  </div>
                )}
              </div>
            </div>
          }
        >
          <div className="space-y-6">
            {/* Final Synthesized Reply */}
            <div className="p-4 rounded-xl bg-slate-950/80 border border-amber-500/20 space-y-2">
              <span className="text-[11px] font-semibold text-amber-400 uppercase tracking-wider block">
                Ringkasan Solusi
              </span>
              <p className="text-xs sm:text-sm text-slate-100 font-normal leading-relaxed whitespace-pre-wrap">
                {agent.data.data.final_reply}
              </p>
            </div>

            {/* Execution Trace */}
            <ToolTraceTimeline tools={agent.data.data.tools_used} />
          </div>
        </Card>
      )}
    </div>
  );
}
