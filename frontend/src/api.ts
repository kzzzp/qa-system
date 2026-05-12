import type { ApiChatMessage, ChatResponse, Citation, HealthResponse, IndexResult } from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? detail;
    } catch {
      // Use the default status text fallback.
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health");
}

export function rebuildIndex(): Promise<IndexResult> {
  return request<IndexResult>("/api/index/fastapi-docs", {
    method: "POST",
  });
}

export function askQuestion(question: string, history: ApiChatMessage[]): Promise<ChatResponse> {
  return request<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify({ question, history }),
  });
}

export interface StreamCallbacks {
  onCitations(citations: Citation[]): void;
  onToken(token: string): void;
  onNoAnswer(message: string): void;
  onDone(latencyMs: number): void;
  onError(message: string): void;
}

export async function askQuestionStream(
  question: string,
  history: ApiChatMessage[],
  callbacks: StreamCallbacks,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history }),
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? detail;
    } catch {
      // Use default status text.
    }
    throw new Error(detail);
  }

  const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader();
  if (!reader) {
    throw new Error("Streaming not supported");
  }

  let buffer = "";
  let currentEvent = "";
  let currentData = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";

      for (const line of lines) {
        if (line.startsWith("event: ")) {
          currentEvent = line.slice(7).trim();
        } else if (line.startsWith("data: ")) {
          currentData = line.slice(6);
        } else if (line.trim() === "" && currentData) {
          _dispatchSSE(currentEvent, currentData, callbacks);
          currentEvent = "";
          currentData = "";
        }
      }
    }
  } catch (err) {
    callbacks.onError(err instanceof Error ? err.message : "Stream connection lost");
  }
}

function _dispatchSSE(event: string, rawData: string, cb: StreamCallbacks) {
  let parsed: Record<string, unknown> = {};
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return;
  }

  switch (event) {
    case "citations":
      cb.onCitations((parsed.citations as Citation[]) ?? []);
      break;
    case "no_answer":
      cb.onNoAnswer((parsed.message as string) ?? "");
      break;
    case "done":
      cb.onDone((parsed.latency_ms as number) ?? 0);
      break;
    case "error":
      cb.onError((parsed.message as string) ?? "Unknown error");
      break;
    default:
      // Default event type (no event name) = token
      if (typeof parsed.token === "string") {
        cb.onToken(parsed.token);
      }
  }
}
