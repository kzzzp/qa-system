import type { Citation } from "../types";

interface CitationPanelProps {
  citations: Citation[];
  lastIndexedAt: string | null;
}

function getScoreLevel(score: number) {
  if (score >= 0.9) {
    return "high";
  }
  if (score >= 0.5) {
    return "medium";
  }
  return "low";
}

function getScoreWidth(score: number) {
  return `${Math.max(8, Math.min(score / 1.2, 1) * 100)}%`;
}

export function CitationPanel({ citations, lastIndexedAt }: CitationPanelProps) {
  return (
    <aside className="citation-panel">
      <section className="evidence-intro">
        <p className="eyebrow">Evidence</p>
        <h2>引用来源</h2>
        <p>当前回答参考的官方文档片段会显示在这里。</p>
      </section>

      <section className="evidence-meta">
        <div>
          <span>文档范围</span>
          <strong>Tutorial / Advanced / Deployment</strong>
        </div>
        <div>
          <span>索引状态</span>
          <strong>{lastIndexedAt ? new Date(lastIndexedAt).toLocaleString() : "等待首次重建"}</strong>
        </div>
      </section>

      <section className="citations-list" aria-label="当前回答引用">
        {citations.length === 0 ? (
          <div className="empty-state">
            暂无引用。提问后，这里会显示相关文档链接和原文片段。
          </div>
        ) : (
          citations.map((citation) => {
            const scoreLevel = getScoreLevel(citation.score);
            return (
              <a
                className="citation-card"
                href={citation.url}
                key={`${citation.url}-${citation.section}`}
                rel="noreferrer"
                target="_blank"
              >
                <div className="citation-topline">
                  <strong>{citation.section}</strong>
                  <span className={`score-badge score-${scoreLevel}`}>{citation.score.toFixed(3)}</span>
                </div>
                <div className="score-meter" aria-hidden="true">
                  <span className={`score-${scoreLevel}`} style={{ width: getScoreWidth(citation.score) }} />
                </div>
                <div className="citation-title">{citation.title}</div>
                <p>{citation.snippet}</p>
              </a>
            );
          })
        )}
      </section>
    </aside>
  );
}
