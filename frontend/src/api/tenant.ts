// Tenant aktif untuk kunci admin. Kunci terikat tenant dipaksa server ke tenant-nya, jadi nilai ini diabaikan di sana.
// Disimpan di localStorage (per-perangkat); gagal baca/tulis tidak boleh merusak aplikasi.
const STORAGE_KEY = 'tenant_id';

export function getTenantId(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

export function setTenantId(tenant: string): void {
  try {
    if (tenant) localStorage.setItem(STORAGE_KEY, tenant);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* penyimpanan tidak tersedia */
  }
}

/** Sama dengan pola server: huruf, angka, titik, garis bawah, strip; maksimal 64 karakter. */
export const TENANT_PATTERN = /^[A-Za-z0-9._-]{1,64}$/;
