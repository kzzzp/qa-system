# Architecture Notes

## Goal

这个项目的目标不是做“万物皆可问”的通用聊天机器人，而是做一个面向 FastAPI 官方文档的垂直 RAG Demo，重点展示：

- 检索增强生成
- 引用与可追溯性
- 拒答策略
- 前后端联调
- Docker 化交付

## End-to-End Flow

```mermaid
flowchart TD
    A["POST /api/index/fastapi-docs"] --> B["Fetch seed pages"]
    B --> C["Crawl tutorial / advanced / deployment"]
    C --> D["Extract blocks and heading paths"]
    D --> E["Build chunks with overlap"]
    E --> F["Call embedding API"]
    F --> G["Recreate Qdrant collection"]
    G --> H["Upsert vectors + metadata"]

    I["POST /api/chat"] --> J["Embed question"]
    J --> K["Retrieve top-k chunks"]
    K --> L["Assemble context prompt"]
    L --> M["Call chat completion"]
    M --> N["Return answer + citations + latency"]
```

## Main Design Choices

### 1. Title-aware chunks

每个 chunk 都保留：

- `title`
- `url`
- `section`
- `heading_path`
- `content`

这样既方便做检索，也方便把引用直接展示给用户。

### 2. Code-aware parsing

技术文档里很多关键答案都在代码片段里，但代码本身没有解释时很难检索。因此解析阶段会优先把代码块绑定到最近的说明文本，而不是把纯代码单独切成孤立 chunk。

### 3. OpenAI-compatible API

不把实现绑死在某一个服务商上，只要求：

- `/embeddings`
- `/chat/completions`

这让项目在面试时更容易讲成一个“接口兼容层 + RAG pipeline”的工程方案。

### 4. No-answer policy

如果检索证据不足，系统不会硬答，而是返回固定短语：

`当前资料不足以确定答案`

这个行为在演示中非常重要，因为它体现了你对幻觉风险的控制。

## Public Interfaces

- `GET /api/health`: 健康检查
- `POST /api/index/fastapi-docs`: 抓取并重建索引
- `POST /api/chat`: 问答接口

前端只依赖稳定的 `ChatResponse` 与 `Citation` 结构，不关心底层向量库的字段。

