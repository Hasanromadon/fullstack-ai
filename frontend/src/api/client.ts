import { notifyAuthRequired, withApiKey } from './auth';

export class ApiError extends Error {
  status: number;
  data?: unknown;

  constructor(message: string, status: number, data?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

export async function apiClient<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }

  // Attach client-side correlation ID trace if not already present
  if (!headers.has('X-Correlation-ID')) {
    headers.set('X-Correlation-ID', `fe-${Math.random().toString(36).substring(2, 10)}`);
  }

  withApiKey(headers);
  const response = await fetch(endpoint, {
    ...options,
    headers,
  });

  if (response.status === 401) notifyAuthRequired();

  if (!response.ok) {
    let errorMessage = `HTTP Error ${response.status}: ${response.statusText}`;
    let errorData: unknown = null;

    try {
      errorData = await response.json();
      if (typeof errorData === 'object' && errorData !== null) {
        const d = errorData as Record<string, unknown>;
        if (typeof d.detail === 'string') {
          errorMessage = d.detail;
        } else if (typeof d.message === 'string') {
          errorMessage = d.message;
        } else if (Array.isArray(d.detail)) {
          // FastAPI validation errors
          errorMessage = d.detail.map((item: { msg?: string }) => item.msg || '').join(', ');
        }
      }
    } catch {
      // Body not JSON
    }

    if (response.status === 429) {
      errorMessage = `[Rate Limit] Terlalu banyak permintaan. Silakan tunggu beberapa detik. (${errorMessage})`;
    }

    throw new ApiError(errorMessage, response.status, errorData);
  }

  return response.json() as Promise<T>;
}
