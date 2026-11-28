import { useState } from 'react';
import { FileJson, Sparkles, AlertCircle, ShieldCheck } from 'lucide-react';
import { useTicketExtraction } from './hooks/useTicketExtraction';
import { ExtractionResultCard } from './components/ExtractionResultCard';
import { Card } from '../../components/common/Card';
import { Button } from '../../components/common/Button';

export function ExtractorView() {
  const [text, setText] = useState(
    'Pelanggan melaporkan tagihan ganda sebesar $250 pada invoice #INV-99021. Mereka sangat frustrasi karena kartu kredit mereka telah didebet dua kali sejak kemarin. Butuh perbaikan segera sebelum mereka mengancam eskalasi hukum.'
  );

  const extraction = useTicketExtraction();

  const handleExtract = () => {
    if (!text.trim()) return;
    extraction.mutate({ text });
  };

  const presets = [
    {
      title: 'Sengketa Penagihan Faktur (Billing)',
      text: 'Pelanggan melaporkan tagihan ganda sebesar $250 pada invoice #INV-99021. Mereka sangat frustrasi karena kartu kredit mereka telah didebet dua kali sejak kemarin. Butuh perbaikan segera sebelum mereka mengancam eskalasi hukum.',
    },
    {
      title: 'Laporan Insiden Gangguan Server',
      text: 'Semua query ke cluster PostgreSQL staging mendadak timeout dengan connection pool exhausted. Tim backend tidak bisa melakukan testing release sprint hari ini. Mohon DBA segera periksa beban trafik.',
    },
    {
      title: 'Pengajuan Demo & Lisensi Korporat',
      text: 'Halo tim sales, kami tertarik mengupgrade akun kami dari tier Pro ke Enterprise untuk 50 seat engineer. Bisakah kami mendapatkan demo produk dan penawaran diskon tahunan minggu depan?',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Input Form Card */}
      <Card
        header={
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                <FileJson className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-200">
                  Ekstraksi Dokumen ke Format Terstruktur
                </h2>
                <p className="text-[10px] text-slate-400">
                  Konversi Teks Laporan & Tiket Bebas ke Entitas Terstandarisasi
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-slate-950/60 border border-slate-800 text-[11px] text-slate-400">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span>Validasi Skema Otomatis</span>
            </div>
          </div>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Teks Dokumen Mentah (Email / Laporan Dukungan / Surat Permohonan)
            </label>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={4}
              disabled={extraction.isPending}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs sm:text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50 transition disabled:opacity-60 leading-relaxed"
              placeholder="Tempelkan paragraf teks bebas yang ingin diekstraksi ke format terstruktur..."
            />
          </div>

          {/* Preset Buttons */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-medium text-slate-400 block">
              Contoh Dokumen Mentah:
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {presets.map((preset) => (
                <button
                  key={preset.title}
                  type="button"
                  onClick={() => setText(preset.text)}
                  disabled={extraction.isPending}
                  className="text-xs px-3 py-1.5 rounded-lg bg-slate-950/70 hover:bg-slate-900 text-slate-300 hover:text-amber-300 border border-slate-800 hover:border-amber-500/40 transition disabled:opacity-50"
                >
                  {preset.title}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-800/60">
            <Button
              onClick={handleExtract}
              isLoading={extraction.isPending}
              disabled={!text.trim() || text.length < 10}
              leftIcon={<Sparkles className="w-3.5 h-3.5" />}
            >
              Ekstrak Entitas & Data
            </Button>
            <span className="text-xs text-slate-500 font-mono">{text.length} karakter</span>
          </div>

          {extraction.isError && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{extraction.error?.message || 'Gagal mengekstraksi data'}</span>
            </div>
          )}
        </div>
      </Card>

      {/* Result Display */}
      {extraction.data?.data && (
        <ExtractionResultCard
          data={extraction.data.data}
          latency={extraction.data.latency}
          fallbackUsed={extraction.data.fallback_used}
        />
      )}
    </div>
  );
}
