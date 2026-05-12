export type ChatRole = "user" | "assistant";

export interface Citation {
  title: string;
  url: string;
  section: string;
  snippet: string;
  score: number;
}

export interface ApiChatMessage {
  role: ChatRole;
  content: string;
}

export interface ChatResponse {
  answer: string;
  citations: Citation[];
  no_answer: boolean;
  latency_ms: number;
}

export interface HealthResponse {
  status: string;
  collection: string;
  has_api_key: boolean;
  indexed: boolean;
}

export interface IndexResult {
  documents: number;
  chunks: number;
  updated_at: string;
}

export interface MessageViewModel {
  role: ChatRole;
  content: string;
  citations?: Citation[];
  noAnswer?: boolean;
  latencyMs?: number;
  streaming?: boolean;
}

