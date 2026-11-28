import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { KeyRound, X } from 'lucide-react';
import { AUTH_REQUIRED_EVENT, getApiKey, setApiKey } from '../../api/auth';
import { TENANT_PATTERN, getTenantId, setTenantId } from '../../api/tenant';
import { Button } from '../common/Button';

/** Tombol kunci di header + dialog API key dan tenant. Terbuka otomatis saat server menolak dengan 401. */
export function ApiKeyDialog() {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState('');
  const [needed, setNeeded] = useState(false);
  const [tenant, setTenant] = useState('');

  useEffect(() => {
    const onAuthRequired = () => {
      setNeeded(true);
      setValue('');
      setTenant(getTenantId());
      setOpen(true);
    };
    window.addEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
  }, []);

  const tenantValue = tenant.trim();
  const tenantInvalid = tenantValue !== '' && !TENANT_PATTERN.test(tenantValue);
  const tenantChanged = tenantValue !== getTenantId();
  const canSave = !tenantInvalid && (value.trim() !== '' || tenantChanged);

  const save = () => {
    if (!canSave) return;
    if (value.trim()) setApiKey(value.trim());
    setTenantId(tenantValue);
    window.location.reload(); // muat ulang agar seluruh kueri memakai kunci dan tenant baru
  };

  const hasKey = getApiKey() !== '';

  return (
    <>
      <button
        type="button"
        onClick={() => { setNeeded(false); setValue(''); setTenant(getTenantId()); setOpen(true); }}
        className={`p-1.5 rounded-lg transition hover:bg-slate-800 ${hasKey ? 'text-emerald-400' : 'text-slate-400 hover:text-slate-200'}`}
        title={hasKey ? 'API key tersimpan (klik untuk mengganti)' : 'Atur API key'}
      >
        <KeyRound className="w-4 h-4" />
      </button>

      {open && createPortal(
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-sm rounded-xl border border-slate-700 bg-slate-900 p-5 shadow-xl">
            <div className="flex items-start justify-between gap-3 mb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">API Key &amp; Tenant</h2>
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
              onKeyDown={(e) => { if (e.key === 'Enter') save(); }}
              placeholder={hasKey ? '•••••••• (isi untuk mengganti)' : 'Tempel API key'}
              aria-label="API key"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 outline-none focus:border-amber-500"
            />
            <label htmlFor="tenant-id" className="mt-3 block text-[11px] text-slate-400">
              Tenant (opsional)
            </label>
            <input
              id="tenant-id"
              type="text"
              value={tenant}
              onChange={(e) => setTenant(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') save(); }}
              placeholder="mis. perusahaan-a"
              aria-invalid={tenantInvalid}
              className={`mt-1 w-full rounded-lg border bg-slate-950 px-3 py-2 text-xs text-slate-100 outline-none focus:border-amber-500 ${
                tenantInvalid ? 'border-rose-500' : 'border-slate-700'
              }`}
            />
            <p className={`mt-1 text-[10px] ${tenantInvalid ? 'text-rose-400' : 'text-slate-500'}`}>
              {tenantInvalid
                ? 'Hanya huruf, angka, titik, garis bawah, dan strip (maksimal 64 karakter).'
                : 'Dipakai oleh kunci admin untuk memilih tenant. Kunci terikat tenant selalu dipaksa server ke tenant-nya.'}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              {hasKey && (
                <Button variant="ghost" onClick={() => { setApiKey(''); window.location.reload(); }}>
                  Hapus kunci
                </Button>
              )}
              <Button variant="primary" disabled={!canSave} onClick={save}>
                Simpan
              </Button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </>
  );
}
