export interface StreamChunk {
  token?: string;
  thinking?: string;
  done: boolean;
  ttft_ms?: number;
  total_ms?: number;
}

export type SentimentType = 'positive' | 'neutral' | 'negative';
export type PriorityLevel = 'low' | 'medium' | 'high' | 'critical';

export interface TicketAnalysis {
  summary: string;
  category: string;
  sentiment: SentimentType;
  priority: PriorityLevel;
  action_items: string[];
}

export interface ExtractRequest {
  text: string;
  model?: string;
}

export interface GenerateRequest {
  prompt: string;
  model?: string;
  system_prompt?: string;
  temperature?: number;
}

export interface GenerateResponseData {
  model: string;
  reply: string;
  total_duration_ms?: number;
  prompt_eval_count?: number;
  eval_count?: number;
}
