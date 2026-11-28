import type {
  StandardResponse,
  HealthStatus,
  TicketAnalysis,
  AgentResponseData,
  RAGQueryResponse,
  IngestJobResponse,
  FeedbackRecord,
  FeedbackStats,
  StreamChunk
} from '../types';

const BASE_URL = '/api/v1';

export async function fetchHealth(): Promise<StandardResponse<HealthStatus>> {
  const res = await fetch(`${BASE_URL}/health`);
  return res.json();
}

export async function extractTicket(text: string, model?: string): Promise<StandardResponse<TicketAnalysis>> {
  const res = await fetch(`${BASE_URL}/ai/extract`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, model })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP Error ${res.status}`);
  }
  return res.json();
}

export async function executeAgent(
  question: string,
  sessionId?: string,
  model?: string
): Promise<StandardResponse<AgentResponseData>> {
  const res = await fetch(`${BASE_URL}/ai/agent`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, session_id: sessionId, model })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP Error ${res.status}`);
  }
  return res.json();
}

export async function queryRAG(
  question: string,
  sessionId?: string,
  topK: number = 3
): Promise<StandardResponse<RAGQueryResponse>> {
  const res = await fetch(`${BASE_URL}/rag/query`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      session_id: sessionId,
      top_k: topK,
      candidate_k: 10
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP Error ${res.status}`);
  }
  return res.json();
}

export async function uploadDocumentFile(file: File): Promise<StandardResponse<IngestJobResponse>> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(`${BASE_URL}/rag/ingest/file`, {
    method: 'POST',
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Upload failed (${res.status})`);
  }
  return res.json();
}

export async function fetchJobStatus(jobId: string): Promise<StandardResponse<IngestJobResponse>> {
  const res = await fetch(`${BASE_URL}/rag/ingest/jobs/${jobId}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Failed to fetch job status`);
  }
  return res.json();
}

export async function fetchRAGMetrics(): Promise<StandardResponse<Record<string, unknown>>> {
  const res = await fetch(`${BASE_URL}/rag/metrics`);
  return res.json();
}

export async function submitFeedback(
  query: string,
  answer: string,
  rating: 'positive' | 'negative',
  comment?: string,
  sessionId?: string
): Promise<StandardResponse<FeedbackRecord>> {
  const res = await fetch(`${BASE_URL}/feedback`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query,
      answer,
      rating,
      comment,
      session_id: sessionId
    })
  });
  return res.json();
}

export async function fetchFeedbackStats(): Promise<StandardResponse<FeedbackStats>> {
  const res = await fetch(`${BASE_URL}/feedback/stats`);
  return res.json();
}

export async function streamCompletion(
  prompt: string,
  systemPrompt?: string,
  onChunk?: (chunk: StreamChunk) => void,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(`${BASE_URL}/ai/generate/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      prompt,
      system_prompt: systemPrompt,
      temperature: 0.7
    }),
    signal
  });

  if (!response.ok) {
    throw new Error(`Streaming failed: HTTP ${response.status}`);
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
          // ignore partial or ping lines
        }
      }
    }
  }
}
