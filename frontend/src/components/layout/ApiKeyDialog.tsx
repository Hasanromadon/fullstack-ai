import { useEffect, useState } from 'react';
import { KeyRound, X } from 'lucide-react';
import { AUTH_REQUIRED_EVENT, getApiKey, setApiKey } from '../../api/auth';
import { Button } from '../common/Button';

/** Tombol kunci di header + dialog input API key. Terbuka otomatis saat server menolak dengan 401. */
export function ApiKeyDialog() {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState('');
  const [needed, setNeeded] = useState(false);

  useEffect(() => {
    const onAuthRequired = () => {
      setNeeded(true);
      setValue('');
      setOpen(true);
    };
    window.addEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
  }, []);

  const save = () => {
    setApiKey(value.trim());
    window.location.reload(); // muat ulang agar seluruh kueri memakai kunci baru
  };

  const hasKey = getApiKey() !== '';

  return (
    <>
      <button
        type="button"
        onClick={() => { setNeeded(false); setValue(''); setOpen(true); }}
        className={`p-1.5 rounded-lg transition hover:bg-slate-800 ${hasKey ? 'text-emerald-400' : 'text-slate-400 hover:text-slate-200'}`}
        title={hasKey ? 'API key tersimpan (klik untuk mengganti)' : 'Atur API key'}
      >
        <KeyRound className="w-4 h-4" />
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-sm rounded-xl border border-slate-700 bg-slate-900 p-5 shadow-xl">
            <div className="flex items-start justify-between gap-3 mb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">API Key</h2>
                <p className="text-[11px] text-slate-400 mt-1">
                  {needed
                    ? 'Server meminta API key. Masukkan kunci yang diberikan administrator.'
                    : 'Kunci disimpan di peramban ini dan dikirim sebagai header X-API-Key.'}
                </p>
              </div>
              <button type="button" onClick={() => setOpen(false)} className="text-slate-400 hover:text-slate-200" title="Tutup">
                <X className="w-4 h-4" />
              </button>
            </div>
            <input
              type="password"
              autoFocus
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && value.trim()) save(); }}
              placeholder={hasKey ? '•••••••• (isi untuk mengganti)' : 'Tempel API key'}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 outline-none focus:border-amber-500"
            />
            <div className="mt-4 flex justify-end gap-2">
              {hasKey && (
                <Button variant="ghost" onClick={() => { setApiKey(''); window.location.reload(); }}>
                  Hapus kunci
                </Button>
              )}
              <Button variant="primary" disabled={!value.trim()} onClick={save}>
                Simpan
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
