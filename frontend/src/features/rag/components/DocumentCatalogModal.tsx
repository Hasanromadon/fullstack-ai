import { useState } from 'react';
import { FileText, UploadCloud, X, ShieldCheck, Search, FileCode2, Trash2, Loader2, RefreshCw } from 'lucide-react';
import { IngestionDropzone } from './IngestionDropzone';
import { useDocuments } from '../hooks/useDocuments';
import { getTenantId } from '../../../api/tenant';

interface DocumentCatalogModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function DocumentCatalogModal({ isOpen, onClose }: DocumentCatalogModalProps) {
  const [activeSubTab, setActiveSubTab] = useState<'catalog' | 'upload'>('catalog');
  const [search, setSearch] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);
  const { documents, isLoading, error, refetch, remove, removing, removeError } = useDocuments(isOpen);
  const tenant = getTenantId();

  if (!isOpen) return null;

  const needle = search.trim().toLowerCase();
  const filteredDocs = documents.filter((d) => d.source.toLowerCase().includes(needle));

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
                Pengelolaan Dokumen
              </h3>
              <p className="text-[10px] text-slate-400">
                Dokumen yang terindeks di server dan unggah berkas baru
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
            <span>Dokumen Terindeks ({documents.length})</span>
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
                placeholder="Cari nama dokumen..."
                className="w-full bg-slate-950/80 border border-slate-800 rounded-lg pl-8 pr-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50"
              />
            </div>

            <div className="flex items-center justify-between text-[10px] text-slate-500">
              <span>{tenant ? `Tenant: ${tenant}` : 'Tenant: semua (atau sesuai kunci)'}</span>
              <button
                type="button"
                onClick={() => void refetch()}
                className="inline-flex items-center gap-1 text-slate-400 hover:text-slate-200"
              >
                <RefreshCw className="w-3 h-3" /> Muat ulang
              </button>
            </div>

            {isLoading && (
              <div className="py-8 flex items-center justify-center gap-2 text-xs text-slate-500">
                <Loader2 className="w-3.5 h-3.5 animate-spin" /> Memuat daftar dokumen...
              </div>
            )}

            {error && (
              <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-[11px] text-rose-300">
                Gagal memuat daftar dokumen: {error.message}
              </div>
            )}

            {removeError && (
              <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-[11px] text-rose-300">
                Gagal menghapus dokumen: {removeError.message}
              </div>
            )}

            <div className="space-y-2">
              {filteredDocs.map((doc) => {
                const rowKey = `${doc.tenant_id ?? ''}::${doc.source}`;
                const isRemoving = removing?.source === doc.source && removing?.tenant_id === doc.tenant_id;
                return (
                  <div
                    key={rowKey}
                    className="p-3 rounded-xl bg-slate-950/60 border border-slate-800 hover:border-slate-700 transition"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-mono text-slate-200 text-xs font-semibold truncate" title={doc.source}>
                          {doc.source}
                        </p>
                        <p className="text-[10px] text-slate-500 font-mono mt-0.5">
                          {(doc.file_type ?? 'berkas').toUpperCase()}
                          {doc.pages > 0 ? ` • ${doc.pages} halaman` : ''} • {doc.chunks} potongan
                          {doc.tenant_id ? ` • tenant ${doc.tenant_id}` : ''}
                        </p>
                      </div>

                      {confirming === rowKey ? (
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            disabled={isRemoving}
                            onClick={() => { remove({ source: doc.source, tenant_id: doc.tenant_id }); setConfirming(null); }}
                            className="px-2.5 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[11px] font-semibold"
                          >
                            Hapus
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirming(null)}
                            className="px-2.5 py-1 rounded-lg text-slate-400 hover:text-slate-200 text-[11px]"
                          >
                            Batal
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={isRemoving}
                          onClick={() => setConfirming(rowKey)}
                          className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800 transition shrink-0"
                          title={`Hapus ${doc.source}`}
                          aria-label={`Hapus ${doc.source}`}
                        >
                          {isRemoving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}

              {!isLoading && !error && filteredDocs.length === 0 && (
                <div className="py-8 text-center text-xs text-slate-500">
                  {documents.length === 0
                    ? 'Belum ada dokumen terindeks. Unggah berkas pada tab "Unggah Berkas Baru".'
                    : `Tidak ada dokumen yang cocok dengan "${search}".`}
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
