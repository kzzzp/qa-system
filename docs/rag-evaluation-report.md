# RAG 评测与优化报告

## 评测目标

本报告用于验证 FastAPI 文档问答助手是否能稳定做到：

- 检索到与问题相关的官方文档片段
- 基于引用生成中文答案
- 在证据不足时明确拒答
- 在不同检索配置下比较准确率、引用命中率和延迟

## 评测集设计

评测集来自 `docs/eval-questions.md`，共 30 个问题，分为三类：

| 类型 | 数量 | 目的 |
| --- | ---: | --- |
| 概念型 | 10 | 验证系统能否解释 FastAPI 核心概念 |
| 用法型 | 10 | 验证系统能否给出可操作的文档答案 |
| 排错型 | 10 | 验证系统能否处理真实开发问题和拒答场景 |

建议后续把每个问题扩展为结构化样本：

```json
{
  "question": "FastAPI 里的 Depends 是干什么的？",
  "expected_keywords": ["Depends", "dependency injection", "path operation"],
  "expected_sources": ["https://fastapi.tiangolo.com/tutorial/dependencies/"],
  "should_answer": true
}
```

## 评测指标

| 指标 | 含义 |
| --- | --- |
| Answer Correctness | 答案是否覆盖问题关键点 |
| Citation Hit Rate | 引用是否命中预期文档页或章节 |
| Groundedness | 答案是否能被返回的引用支撑 |
| Refusal Accuracy | 无答案问题是否正确拒答 |
| Latency | `/api/chat` 返回耗时 |

## 当前基线

当前默认配置：

| 项目 | 配置 |
| --- | --- |
| 知识库 | FastAPI `tutorial`、`advanced`、`deployment` |
| Embedding | `local_hash` |
| 向量库 | Qdrant |
| 检索 | Vector top-k 扩大召回 + keyword search + 规则 rerank |
| 生成模型 | DeepSeek OpenAI-compatible Chat API |
| top_k | 5 |
| min_search_score | 0.14 |

## 实验记录模板

实际跑完评测后，把结果填在这里：

| 实验 | 配置 | Answer Correctness | Citation Hit Rate | Refusal Accuracy | Avg Latency |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | vector top_k=5 | 待填写 | 待填写 | 待填写 | 待填写 |
| larger top_k | vector top_k=10 | 待填写 | 待填写 | 待填写 | 待填写 |
| hybrid | vector + keyword | 待填写 | 待填写 | 待填写 | 待填写 |
| rerank | vector + keyword + rule rerank | 待填写 | 待填写 | 待填写 | 待填写 |

## 结论模板

建议从以下角度总结：

- 哪类问题最容易答对
- 哪类问题最容易检索偏移
- `top_k` 增大是否提高引用命中率
- keyword search 是否改善英文技术词匹配
- 规则 rerank 是否提升标题相关问题的排序
- 当前拒答阈值是否过松或过严

## 后续优化方向

- 把评测集改成 JSONL，编写自动评测脚本
- 增加 `Recall@K`、`MRR` 等检索指标
- 对比不同 chunk size 和 overlap
- 对比 `local_hash` 与真实 embedding 模型
- 引入 cross-encoder 或 LLM reranker 做二阶段重排
