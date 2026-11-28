import { useState } from 'react';
import { FileText, UploadCloud, X, ShieldCheck, Search, CheckCircle2, FileCode2 } from 'lucide-react';
import { IngestionDropzone } from './IngestionDropzone';

interface DocumentCatalogModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface CatalogDoc {
  name: string;
  category: string;
  format: 'PDF' | 'Markdown' | 'TXT';
  pages: number;
  effectiveDate: string;
  indexedDate: string;
  summary: string;
}

const OFFICIAL_DOCS: CatalogDoc[] = [
  {
    name: 'DAFTAR-UMK-TAHUN-2026.pdf',
    category: 'Regulasi Pengupahan & UMK',
    format: 'PDF',
    pages: 2,
    effectiveDate: '2026-11-21',
    indexedDate: '2026-11-23',
    summary: 'Daftar resmi Upah Minimum Kabupaten/Kota (UMK) Tahun 2026 untuk 82 entitas wilayah di 10 provinsi.',
  },
  {
    name: 'Buku Pedoman Karyawan 2026.pdf',
    category: 'SDM & Kebijakan Internal',
    format: 'PDF',
    pages: 45,
    effectiveDate: '2026-01-15',
    indexedDate: '2026-11-23',
    summary: 'Pedoman hak cuti tahunan, tata tertib kerja, jam operasional kantor, dan fasilitas kesejahteraan.',
  },
  {
    name: 'PMK_168_Tahun_2023_Tentang_PPh_Pasal_21_TER.pdf',
    category: 'Regulasi Perpajakan Nasional',
    format: 'PDF',
    pages: 52,
    effectiveDate: '2024-01-01',
    indexedDate: '2026-11-23',
    summary: 'Aturan pemotongan PPh 21 dengan skema Tarif Efektif Rata-rata (TER) harian dan bulanan.',
  },
  {
    name: 'SDSN_2023_7.1_0.pdf',
    category: 'Perundang-Undangan Resmi',
    format: 'PDF',
    pages: 180,
    effectiveDate: '2023-12-20',
    indexedDate: '2026-11-23',
    summary: 'Susunan Dalam Satu Naskah Undang-Undang Perpajakan edisi terkodifikasi resmi.',
  },
  {
    name: 'aturan_cuti_spesial.md',
    category: 'Kebijakan Spesial HR',
    format: 'Markdown',
    pages: 1,
    effectiveDate: '2026-02-10',
    indexedDate: '2026-11-23',
    summary: 'Ketentuan cuti berbayar untuk acara pernikahan, duka cita, dan persalinan.',
  },
];

export function DocumentCatalogModal({ isOpen, onClose }: DocumentCatalogModalProps) {
  const [activeSubTab, setActiveSubTab] = useState<'catalog' | 'upload'>('catalog');
  const [search, setSearch] = useState('');

  if (!isOpen) return null;

  const filteredDocs = OFFICIAL_DOCS.filter(
    (d) =>
      d.name.toLowerCase().includes(search.toLowerCase()) ||
      d.category.toLowerCase().includes(search.toLowerCase()) ||
      d.summary.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-2xl w-full p-6 shadow-2xl space-y-4 max-h-[90vh] flex flex-col">
        {/* Modal Header */}
        <div className="flex items-center justify-between pb-3 border-b border-slate-800 shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <FileText className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-100 text-sm">
                Pengelolaan & Katalog Dokumen Resmi
              </h3>
              <p className="text-[10px] text-slate-400">
                Arsip Terindeks Resmi & Fasilitas Unggah Dokumen Internal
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

        {/* Sub-Tabs: Katalog vs Unggah */}
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2 shrink-0">
          <button
            type="button"
            onClick={() => setActiveSubTab('catalog')}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeSubTab === 'catalog'
                ? 'bg-amber-500 text-slate-950 font-semibold shadow-sm shadow-amber-500/10'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
            }`}
          >
            <FileCode2 className="w-3.5 h-3.5" />
            <span>Dokumen Terindeks ({OFFICIAL_DOCS.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('upload')}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeSubTab === 'upload'
                ? 'bg-amber-500 text-slate-950 font-semibold shadow-sm shadow-amber-500/10'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
            }`}
          >
            <UploadCloud className="w-3.5 h-3.5" />
            <span>Unggah Berkas Baru</span>
          </button>
        </div>

        {/* Tab 1: Katalog Dokumen */}
        {activeSubTab === 'catalog' && (
          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
            {/* Search Box */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Cari nama dokumen, kategori regulasi, atau kata kunci..."
                className="w-full bg-slate-950/80 border border-slate-800 rounded-lg pl-8 pr-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50"
              />
            </div>

            {/* Document List Cards */}
            <div className="space-y-2">
              {filteredDocs.map((doc) => (
                <div
                  key={doc.name}
                  className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 hover:border-slate-700 transition space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono text-slate-200 text-xs font-semibold truncate">
                        {doc.name}
                      </span>
                      <span className="px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 font-mono text-[9px] shrink-0">
                        {doc.format} • {doc.pages} Hal
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-[10px] font-medium">
                        <CheckCircle2 className="w-3 h-3" />
                        Terverifikasi
                      </span>
                    </div>
                  </div>

                  <p className="text-[11px] text-slate-400 leading-relaxed font-sans">
                    {doc.summary}
                  </p>

                  <div className="flex items-center justify-between pt-1 border-t border-slate-800/40 text-[10px] text-slate-500 font-mono">
                    <span>Kategori: {doc.category}</span>
                    <div className="flex items-center gap-2">
                      <span>Terbit: {doc.effectiveDate}</span>
                      <span className="text-emerald-400 font-medium">• Diindeks: {doc.indexedDate}</span>
                    </div>
                  </div>
                </div>
              ))}

              {filteredDocs.length === 0 && (
                <div className="py-8 text-center text-xs text-slate-500">
                  Tidak ditemukan dokumen yang cocok dengan kata kunci &quot;{search}&quot;.
                </div>
              )}
            </div>
          </div>
        )}

        {/* Tab 2: Unggah Berkas Baru */}
        {activeSubTab === 'upload' && (
          <div className="flex-1 overflow-y-auto space-y-3">
            <IngestionDropzone />
          </div>
        )}

        {/* Footer Notice */}
        <div className="pt-2 border-t border-slate-800 flex items-center justify-between text-[11px] text-slate-500 shrink-0">
          <div className="flex items-center gap-1.5 text-slate-400">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            <span>Basis pengetahuan tersimpan 100% lokal on-premise.</span>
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
