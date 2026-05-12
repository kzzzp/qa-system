# FastAPI 文档智能问答助手

这是一个面向官方 FastAPI 文档的 RAG 项目，适合作为作品集 Demo。它支持中文提问、返回英文原文引用，并在证据不足时明确拒答。

## 项目内容

- 知识范围：官方 FastAPI 文档中的 `tutorial`、`advanced`、`deployment`
- 技术栈：FastAPI 后端 + React 前端
- 核心链路：文档抓取、标题感知切块、Qdrant 检索、关键词补召回、规则 rerank、基于证据生成回答
- 引用展示：返回可点击的 `title`、`url`、`section`、`snippet`、`score`

## DeepSeek 配置说明

这个项目支持两种 Embedding 后端：

| 后端 | 说明 | 适用场景 |
|------|------|----------|
| `local_hash` | 零依赖哈希 Embedding，提取 token、字符 n-gram、CJK 二元组、相邻词对等特征 | 快速测试，无需 API key |
| `openai` | 调用 OpenAI 兼容 `/v1/embeddings` 接口 | 生产级语义检索 |

- 最终回答生成使用 DeepSeek 的 OpenAI 兼容 Chat API
- 如果使用 `openai` 后端，推荐 `text-embedding-3-small`（1536 维，性价比高）
- `QUERY_REWRITE_ENABLED=true` 时，中文问题会先改写成英文检索词再去检索

默认后端配置如下：

```env
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=your_api_key
CHAT_MODEL=deepseek-v4-flash
EMBEDDING_BACKEND=local_hash
EMBEDDING_MODEL=local-hash-768
LOCAL_EMBEDDING_DIMENSIONS=768
QUERY_REWRITE_ENABLED=true
QDRANT_URL=http://qdrant:6333
QDRANT_COLLECTION=fastapi_docs
QDRANT_TOP_K=5
MIN_SEARCH_SCORE=0.14
DOCS_BASE_URL=https://fastapi.tiangolo.com
```

## 快速开始

1. 将 [backend/.env.example](/D:/test/AI%20agent/backend/.env.example) 复制为 `backend/.env`
2. 在 `backend/.env` 中填入你的 `LLM_API_KEY`
3. 启动 Docker Desktop
4. 在项目根目录运行：

```bash
docker compose up --build
```

启动后访问：

- 前端页面：[http://localhost:4173](http://localhost:4173)
- 后端文档：[http://localhost:8000/docs](http://localhost:8000/docs)

注意：Docker 模式下前端端口是 `4173`，后端端口是 `8000`。如果你用 `npm run dev` 单独启动前端，页面才是 `5173`。

## 接口说明

- `GET /api/health`
- `POST /api/index/fastapi-docs`
- `POST /api/chat`

其中：

- `POST /api/index/fastapi-docs`：抓取支持范围内的 FastAPI 文档，并重建 Qdrant 索引
- `POST /api/chat`：执行问答流程

`POST /api/chat` 的实际流程是：

1. 如果用户是中文提问，先改写成英文检索词
2. 用本地 `local_hash` embedding 生成检索向量
3. 从 Qdrant 里取回 top-k 相关 chunk
4. 结合关键词检索和规则 rerank 调整候选片段排序
5. 调用 DeepSeek 生成最终答案
6. 返回答案和结构化引用

## 作品集材料

- [架构说明](docs/architecture.md)
- [评测问题集](docs/eval-questions.md)
- [RAG 评测与优化报告](docs/rag-evaluation-report.md)

## 本地开发

### 后端

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### 前端

```bash
cd frontend
npm install
npm run dev
```

## 测试

```bash
cd backend
pytest
```

## 说明

- 这是一个“限定范围的 FastAPI 文档助手”，不是通用聊天机器人
- 当前文档范围故意收窄，是为了提高引用质量并降低幻觉
- 如果要运行 `docker compose up --build`，本机仍然需要先启动 Docker Desktop
