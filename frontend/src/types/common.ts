export interface StandardResponse<T> {
  success: boolean;
  message: string;
  data: T;
  latency?: LatencyMetrics;
  fallback_used?: boolean;
}

export interface LatencyMetrics {
  total_ms: number;
  llm_ms?: number;
  cache_lookup_ms?: number;
  retrieval_ms?: number;
  rerank_ms?: number;
  cache_hit?: boolean;
}

export interface HealthStatus {
  status: 'healthy' | 'degraded';
  environment: string;
  version: string;
  ollama_connected: boolean;
  qdrant_connected: boolean;
  redis_connected: boolean;
  worker_connected?: boolean;
}
