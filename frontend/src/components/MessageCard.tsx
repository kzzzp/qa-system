import { useState } from "react";

import type { MessageViewModel } from "../types";

interface MessageCardProps {
  message: MessageViewModel;
}

type ContentPart =
  | {
      type: "text";
      value: string;
    }
  | {
      language: string;
      type: "code";
      value: string;
    };

function splitMessageContent(content: string): ContentPart[] {
  const parts: ContentPart[] = [];
  const fencePattern = /```([\w+-]*)?\n?([\s\S]*?)```/g;
  let cursor = 0;
  let match: RegExpExecArray | null;

  while ((match = fencePattern.exec(content)) !== null) {
    if (match.index > cursor) {
      parts.push({ type: "text", value: content.slice(cursor, match.index) });
    }

    parts.push({
      language: match[1]?.trim() || "text",
      type: "code",
      value: match[2].trim(),
    });
    cursor = match.index + match[0].length;
  }

  if (cursor < content.length) {
    parts.push({ type: "text", value: content.slice(cursor) });
  }

  return parts.length > 0 ? parts : [{ type: "text", value: content }];
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  }

  return (
    <div className="code-block">
      <div className="code-toolbar">
        <span>{language}</span>
        <button type="button" onClick={() => void handleCopy()}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function MessageCard({ message }: MessageCardProps) {
  const isUser = message.role === "user";
  const contentParts = splitMessageContent(message.content);
  const isEmpty = message.content.length === 0;
  const isStreaming = message.streaming === true;

  return (
    <article
      className={`message-card ${isUser ? "message-user" : "message-assistant"}${isStreaming ? " message-streaming" : ""}`}
    >
      <div className="message-meta">
        <span>{isUser ? "You" : isEmpty ? "Assistant typing..." : "Assistant"}</span>
        {message.latencyMs !== undefined ? <span>{message.latencyMs} ms</span> : null}
      </div>
      <div className={`message-content ${message.noAnswer ? "message-no-answer" : ""}`}>
        {isEmpty ? (
          <span className="streaming-cursor" />
        ) : (
          contentParts.map((part, index) =>
            part.type === "code" ? (
              <CodeBlock code={part.value} key={`${part.type}-${index}`} language={part.language} />
            ) : (
              <p key={`${part.type}-${index}`}>
                {part.value}
                {isStreaming && index === contentParts.length - 1 ? (
                  <span className="streaming-cursor" />
                ) : null}
              </p>
            ),
          )
        )}
      </div>
    </article>
  );
}
