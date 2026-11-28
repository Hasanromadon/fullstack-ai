export interface ToolExecutionLog {
  iteration: number;
  tool_name: string;
  arguments: Record<string, unknown>;
  output: string;
  status: 'success' | 'error';
}

export interface AgentRequest {
  question: string;
  model?: string;
  session_id?: string;
}

export interface AgentResponseData {
  query: string;
  session_id: string;
  iterations: number;
  tools_used: ToolExecutionLog[];
  final_reply: string;
}
