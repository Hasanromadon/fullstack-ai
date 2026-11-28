import { apiClient } from './client';
import { notifyAuthRequired, withApiKey } from './auth';
import { getTenantId } from './tenant';
import type {
  StandardResponse,
  HealthStatus,
  TicketAnalysis,
  ExtractRequest,
  AgentResponseData,
  AgentRequest,
  RAGQueryResponse,
  RAGQueryRequest,
  IngestJobResponse,
  DocumentListData,
  FeedbackRecord,
  FeedbackStats,
  StreamChunk,
  RAGStreamEvent,
} from '../types';

const BASE_PREFIX = '/api/v1';

/** Tenant aktif sebagai parameter opsional; kosong berarti tidak mengirim apa pun. */
function tenantParam(): string {
  const tenant = getTenantId();
  return tenant ? `?tenant_id=${encodeURIComponent(tenant)}` : '';
}

export const healthApi = {
  check: () => apiClient<StandardResponse<HealthStatus>>(`${BASE_PREFIX}/health`),
};

export const aiApi = {
  extract: (req: ExtractRequest) =>
    apiClient<StandardResponse<TicketAnalysis>>(`${BASE_PREFIX}/ai/extract`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  agent: (req: AgentRequest) =>
    apiClient<StandardResponse<AgentResponseData>>(`${BASE_PREFIX}/ai/agent`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  stream: async (
    prompt: string,
    systemPrompt?: string,
    onChunk?: (chunk: StreamChunk) => void,
    signal?: AbortSignal
  ): Promise<void> => {
    const response = await fetch(`${BASE_PREFIX}/ai/generate/stream`, {
      method: 'POST',
      headers: withApiKey(new Headers({
        'Content-Type': 'application/json',
        'X-Correlation-ID': `stream-${Math.random().toString(36).substring(2, 9)}`,
      })),
      body: JSON.stringify({
        prompt,
        system_prompt: systemPrompt,
        temperature: 0.7,
      }),
      signal,
    });

    if (response.status === 401) notifyAuthRequired();
    if (!response.ok) {
      throw new Error(`Streaming failed with status: ${response.status}`);
    }

    const reader = response.body?.getReader();
    if (!reader) throw new Error('Readable stream not supported');

    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n\n');
      buffer = lines.pop() || '';

      for (const block of lines) {
        const dataLine = block.split('\n').find((l) => l.startsWith('data: '));
        if (dataLine) {
          try {
            const parsed = JSON.parse(dataLine.slice(6)) as StreamChunk;
            if (onChunk) onChunk(parsed);
          } catch {
            // Ignore incomplete JSON chunks
          }
        }
      }
    }
  },
};

export const ragApi = {
  query: (req: RAGQueryRequest) =>
    apiClient<StandardResponse<RAGQueryResponse>>(`${BASE_PREFIX}/rag/query`, {
      method: 'POST',
      body: JSON.stringify({ tenant_id: getTenantId() || undefined, ...req }),
    }),

  stream: async (
    req: RAGQueryRequest,
    onEvent: (event: RAGStreamEvent) => void,
    signal?: AbortSignal
  ): Promise<void> => {
    const response = await fetch(`${BASE_PREFIX}/rag/query/stream`, {
      method: 'POST',
      headers: withApiKey(new Headers({
        'Content-Type': 'application/json',
        'X-Correlation-ID': `rag-stream-${Math.random().toString(36).substring(2, 9)}`,
      })),
      body: JSON.stringify({ tenant_id: getTenantId() || undefined, ...req }),
      signal,
    });

    if (response.status === 401) notifyAuthRequired();
    if (!response.ok) {
      throw new Error(`RAG stream error: status ${response.status}`);
    }

    const reader = response.body?.getReader();
    if (!reader) throw new Error('Readable stream not supported');

    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n\n');
      buffer = lines.pop() || '';

      for (const block of lines) {
        const dataLine = block.split('\n').find((l) => l.startsWith('data: '));
        if (dataLine) {
          try {
            const parsed = JSON.parse(dataLine.slice(6)) as RAGStreamEvent;
            onEvent(parsed);
          } catch {
            // Abaikan JSON fragment parse error
          }
        }
      }
    }
  },

  uploadFile: (file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    const tenant = getTenantId();
    if (tenant) formData.append('tenant_id', tenant);
    return apiClient<StandardResponse<IngestJobResponse>>(`${BASE_PREFIX}/rag/ingest/file`, {
      method: 'POST',
      body: formData,
    });
  },

  listDocuments: () =>
    apiClient<StandardResponse<DocumentListData>>(`${BASE_PREFIX}/rag/documents${tenantParam()}`),

  /** `tenant` adalah tenant pemilik dokumen (dari daftar), bukan tenant aktif: daftar admin mencakup semua tenant. */
  deleteDocument: (source: string, tenant?: string | null) => {
    const params = new URLSearchParams({ source });
    if (tenant) params.set('tenant_id', tenant);
    return apiClient<StandardResponse<{ source: string; chunks_deleted: number }>>(
      `${BASE_PREFIX}/rag/documents?${params.toString()}`,
      { method: 'DELETE' }
    );
  },

  getJobStatus: (jobId: string) =>
    apiClient<StandardResponse<IngestJobResponse>>(`${BASE_PREFIX}/rag/ingest/jobs/${jobId}`),

  getMetrics: () =>
    apiClient<StandardResponse<Record<string, unknown>>>(`${BASE_PREFIX}/rag/metrics`),
};

export const feedbackApi = {
  submit: (
    query: string,
    answer: string,
    rating: 'positive' | 'negative',
    comment?: string,
    sessionId?: string
  ) =>
    apiClient<StandardResponse<FeedbackRecord>>(`${BASE_PREFIX}/feedback`, {
      method: 'POST',
      body: JSON.stringify({
        query,
        answer,
        rating,
        comment,
        session_id: sessionId,
      }),
    }),

  getStats: () =>
    apiClient<StandardResponse<FeedbackStats>>(`${BASE_PREFIX}/feedback/stats`),
};
