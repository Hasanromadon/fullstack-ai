// API key untuk header X-API-Key. Disimpan di localStorage (per-perangkat); gagal baca/tulis tidak boleh merusak aplikasi.
const STORAGE_KEY = 'enterprise_api_key';
export const AUTH_REQUIRED_EVENT = 'auth-required';

export function getApiKey(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

export function setApiKey(key: string): void {
  try {
    if (key) localStorage.setItem(STORAGE_KEY, key);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* penyimpanan tidak tersedia */
  }
}

/** Tambahkan X-API-Key ke Headers bila kunci tersimpan. */
export function withApiKey(headers: Headers): Headers {
  const key = getApiKey();
  if (key && !headers.has('X-API-Key')) headers.set('X-API-Key', key);
  return headers;
}

/** Minta antarmuka menampilkan dialog kunci (dipanggil saat server menjawab 401). */
export function notifyAuthRequired(): void {
  window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
}
