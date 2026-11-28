import type { LatencyMetrics } from './common';

export interface SourceDocument {
  content: string;
  metadata: Record<string, unknown>;
  relevance_score?: number;
}

export interface RAGQualityMetrics {
  context_precision: number;
  groundedness_score: number;
  answer_relevance: number;
  citation_coverage: number;
  zero_llm_shield: boolean;
}

export interface RAGQueryRequest {
  question: string;
  top_k?: number;
  candidate_k?: number;
  session_id?: string;
  tenant_id?: string;
}

export interface RAGQueryResponse {
  question: string;
  answer: string;
  sources: SourceDocument[];
  cache_hit: boolean;
  session_id?: string;
  quality_metrics?: RAGQualityMetrics;
}

export type IngestJobStatus = 'QUEUED' | 'PROCESSING' | 'COMPLETED' | 'FAILED';

export interface IngestJobResponse {
  job_id: string;
  filename: string;
  status: IngestJobStatus;
  submitted_at: string;
  completed_at?: string;
  total_chunks: number;
  rejected_chunks: number;
  security_warnings: string[];
  error_message?: string;
}

export interface IndexedDocument {
  source: string;
  tenant_id: string | null;
  chunks: number;
  pages: number;
  file_type: string | null;
}

export interface DocumentListData {
  total: number;
  documents: IndexedDocument[];
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  sources?: SourceDocument[];
  cacheHit?: boolean;
  latency?: LatencyMetrics;
  qualityMetrics?: RAGQualityMetrics;
  feedbackSubmitted?: 'positive' | 'negative';
  status?: string;
  isStreaming?: boolean;
  timestamp: string;
}

export interface FeedbackRecord {
  id: string;
  query: string;
  answer: string;
  rating: 'positive' | 'negative';
  comment?: string;
  session_id?: string;
  created_at: string;
}

export interface FeedbackStats {
  total: number;
  positive: number;
  negative: number;
  satisfaction_rate: number;
}

export type RAGStreamEvent =
  | { stage: 'status'; message: string }
  | { stage: 'sources'; sources: SourceDocument[]; cache_hit: boolean }
  | { stage: 'token'; token: string; ttft_ms?: number }
  | { stage: 'replace'; answer: string; sources: SourceDocument[] }
  | { stage: 'done'; session_id?: string; total_ms: number };

