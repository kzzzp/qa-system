import { startTransition, useEffect, useState } from "react";

import { askQuestionStream, fetchHealth, rebuildIndex } from "./api";
import { CitationPanel } from "./components/CitationPanel";
import { MessageCard } from "./components/MessageCard";
import type { ApiChatMessage, Citation, HealthResponse, MessageViewModel } from "./types";

const SAMPLE_QUESTIONS = [
  "FastAPI 里的 Depends 是干什么的？",
  "如何在 FastAPI 中启用 CORS？",
  "为什么部署时要考虑 worker process 数量？",
];

function quickReply(question: string): string | null {
  const normalized = question.trim().toLowerCase().replace(/[\s!！?？。,.，、~～]+/g, "");
  const greetings = new Set(["你好", "您好", "你好呀", "您好呀", "hello", "hi", "hey", "嗨", "哈喽", "在吗", "在不在"]);
  const thanks = new Set(["谢谢", "谢了", "感谢", "thanks", "thankyou"]);

  if (greetings.has(normalized)) {
    return "你好！请直接问一个 FastAPI 官方文档相关的问题，比如 Depends、CORS、response_model 或部署。";
  }
  if (thanks.has(normalized)) {
    return "不客气！如果还想查 FastAPI 官方文档里的概念、用法或部署问题，可以继续问我。";
  }
  return null;
}

function toApiHistory(messages: MessageViewModel[]): ApiChatMessage[] {
  return messages.map(({ role, content }) => ({ role, content }));
}

export default function App() {
  const [messages, setMessages] = useState<MessageViewModel[]>([
    {
      role: "assistant",
      content:
        "你好，我是 FastAPI 官方文档问答助手。你可以直接问 Tutorial、Advanced User Guide、Deployment 里的问题；如果资料不够，我会明确说不知道。",
    },
  ]);
  const [question, setQuestion] = useState("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [latestCitations, setLatestCitations] = useState<Citation[]>([]);
  const [lastIndexedAt, setLastIndexedAt] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [streamingContent, setStreamingContent] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusLine, setStatusLine] = useState("正在检查后端连接...");

  useEffect(() => {
    let cancelled = false;
    void fetchHealth()
      .then((result) => {
        if (cancelled) {
          return;
        }
        startTransition(() => {
          setHealth(result);
          setStatusLine(result.indexed ? "已连接，文档索引可用" : "已连接，建议先重建索引");
        });
      })
      .catch((err: Error) => {
        if (cancelled) {
          return;
        }
        setError(err.message);
        setStatusLine("后端连接失败");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  async function handleRebuildIndex() {
    setIndexing(true);
    setError(null);
    setStatusLine("正在抓取 FastAPI 官方文档并重建索引...");

    try {
      const result = await rebuildIndex();
      setLastIndexedAt(result.updated_at);
      setStatusLine(`已索引 ${result.documents} 个页面，切成 ${result.chunks} 个片段`);
      const latestHealth = await fetchHealth();
      setHealth(latestHealth);
    } catch (err) {
      setError(err instanceof Error ? err.message : "索引重建失败");
      setStatusLine("索引重建失败");
    } finally {
      setIndexing(false);
    }
  }

  async function handleAsk(nextQuestion?: string) {
    const value = (nextQuestion ?? question).trim();
    if (!value || asking) {
      return;
    }

    setError(null);
    const nextMessages = [...messages, { role: "user" as const, content: value }];
    setMessages(nextMessages);
    setQuestion("");

    const localAnswer = quickReply(value);
    if (localAnswer) {
      setMessages([
        ...nextMessages,
        {
          role: "assistant",
          content: localAnswer,
          citations: [],
          latencyMs: 0,
          noAnswer: false,
        },
      ]);
      setLatestCitations([]);
      setStatusLine("已就绪");
      return;
    }

    setAsking(true);
    setStreamingContent(false);
    setStatusLine("正在检索相关文档并生成回答...");

    const assistantPlaceholder: MessageViewModel = { role: "assistant", content: "", streaming: true };
    setMessages([...nextMessages, assistantPlaceholder]);

    let failed = false;

    try {
      await askQuestionStream(value, toApiHistory(messages), {
        onCitations(citations) {
          setLatestCitations(citations);
          setMessages((current) => {
            const updated = [...current];
            updated[updated.length - 1] = { ...updated[updated.length - 1], citations };
            return updated;
          });
        },
        onToken(token) {
          setStreamingContent(true);
          setMessages((current) => {
            const updated = [...current];
            const last = updated[updated.length - 1];
            updated[updated.length - 1] = { ...last, content: last.content + token };
            return updated;
          });
        },
        onNoAnswer(message) {
          setStreamingContent(true);
          setMessages((current) => {
            const updated = [...current];
            updated[updated.length - 1] = {
              ...updated[updated.length - 1],
              content: message,
              noAnswer: true,
              streaming: false,
            };
            return updated;
          });
          setStatusLine("证据不足，已拒答");
        },
        onDone(latencyMs) {
          setMessages((current) => {
            const updated = [...current];
            updated[updated.length - 1] = {
              ...updated[updated.length - 1],
              streaming: false,
              latencyMs,
            };
            return updated;
          });
          setStatusLine("回答已基于引用生成");
        },
        onError(message) {
          failed = true;
          setError(message);
          setStatusLine("提问失败");
          setMessages(nextMessages);
        },
      });
    } catch (err) {
      failed = true;
      setError(err instanceof Error ? err.message : "提问失败");
      setMessages(nextMessages);
      setStatusLine("提问失败");
    } finally {
      setAsking(false);
      if (!failed) {
        setStreamingContent(false);
      }
    }
  }

  return (
    <div className="app-shell">
      <div className="app-backdrop" />
      <header className="app-header">
        <div className="brand-mark">F</div>
        <div className="brand-copy">
          <strong>FastAPI 文档问答助手</strong>
          <span>基于官方文档回答 FastAPI 问题</span>
        </div>
        <div className="header-spacer" />
        <div className="header-status">
          <span className={`status-dot ${health?.indexed ? "ready" : "idle"}`} />
          <span>{statusLine}</span>
        </div>
        <button className="secondary-button" disabled={indexing} onClick={handleRebuildIndex}>
          {indexing ? "重建中..." : "重建索引"}
        </button>
      </header>

      <main className="layout">
        <section className="chat-panel" aria-label="FastAPI 文档问答">
          <div className="chat-panel-header">
            <p className="eyebrow">Ask FastAPI Docs</p>
            <h1>直接问文档问题</h1>
            <p>
              只回答 FastAPI 官方文档里 Tutorial、Advanced User Guide、Deployment 的内容。
              每次回答都会尽量附上可点击的英文原文引用。
            </p>
          </div>

          <div className="sample-row" aria-label="示例问题">
            {SAMPLE_QUESTIONS.map((item) => (
              <button className="sample-chip" key={item} onClick={() => void handleAsk(item)}>
                {item}
              </button>
            ))}
          </div>

          <div className="chat-stream">
            {messages.map((message, index) => (
              <MessageCard key={`${message.role}-${index}`} message={message} />
            ))}
            {asking && !streamingContent ? (
              <div className="loading-card">
                <span className="loading-pulse" />
                <p>正在检索文档片段...</p>
              </div>
            ) : null}
          </div>

          <form
            className="composer"
            onSubmit={(event) => {
              event.preventDefault();
              void handleAsk();
            }}
          >
            <textarea
              aria-label="输入你的问题"
              id="question"
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="例如：FastAPI 的 response_model 有什么作用？"
              rows={3}
              value={question}
            />
            <div className="composer-footer">
              <span>中文回答，引用保留英文原文。</span>
              <button className="primary-button" disabled={asking || question.trim().length === 0} type="submit">
                {asking ? "回答中..." : "发送问题"}
              </button>
            </div>
          </form>

          {error ? <div className="error-banner">{error}</div> : null}
        </section>

        <CitationPanel citations={latestCitations} lastIndexedAt={lastIndexedAt} />
      </main>
    </div>
  );
}
