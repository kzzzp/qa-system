from __future__ import annotations

import json
import logging
import math
import re
from hashlib import blake2b
from itertools import islice

import httpx

from app.core.config import Settings
from app.models.schemas import ChatMessage

logger = logging.getLogger(__name__)

NO_ANSWER_TEXT = "当前资料不足以确定答案"
LOCAL_HASH_BACKEND = "local_hash"

RERANK_PROMPT = """
You are a relevance scorer for document retrieval. For each document snippet below, rate how relevant it is to the user's question.

Rules:
1. Score each snippet on a scale of 1-10, where 10 means "directly answers the question" and 1 means "completely unrelated".
2. Consider: does the snippet contain the specific technical information needed to answer the question?
3. Output ONLY a JSON array of numbers, one per snippet, in the same order.
4. Example output: [8, 3, 1, 9]

Question: {question}

Snippets:
{snippets}
""".strip()

QUERY_REWRITE_PROMPT = """
Rewrite the user's question into a short English retrieval query for the official FastAPI documentation.

Rules:
1. Output only the rewritten English query.
2. Keep FastAPI class names, function names, and technical keywords when relevant.
3. Do not answer the question.
4. Prefer concise search terms over full explanations.
""".strip()

SYSTEM_PROMPT = f"""
You are a question-answering assistant for the official FastAPI documentation.

Rules:
1. Answer in Simplified Chinese.
2. Keep technical terms, API names, class names, and function names in English.
3. Use only the provided FastAPI documentation evidence.
4. Do not use outside knowledge or guess.
5. If the evidence is insufficient, answer with exactly: {NO_ANSWER_TEXT}
6. Keep the answer concise, practical, and faithful to the evidence.
""".strip()


class OpenAICompatibleClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            timeout=settings.chat_timeout_seconds,
            follow_redirects=True,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self.settings.embedding_backend == LOCAL_HASH_BACKEND:
            return [self._local_hash_embedding(text) for text in texts]

        self._ensure_api_key()
        vectors: list[list[float]] = []
        for batch in _batched(texts, self.settings.embed_batch_size):
            payload = {
                "model": self.settings.embedding_model,
                "input": batch,
            }
            data = await self._post_json("/embeddings", payload)
            items = sorted(data["data"], key=lambda item: item["index"])
            vectors.extend(item["embedding"] for item in items)
        return vectors

    async def prepare_retrieval_query(self, question: str) -> str:
        if not self.settings.query_rewrite_enabled:
            return question
        if not _contains_cjk(question):
            return question

        try:
            rewritten = await self._rewrite_query_to_english(question)
            return rewritten or question
        except Exception:
            logger.exception("Failed to rewrite retrieval query, falling back to the original question")
            return question

    async def rerank_chunks(
        self,
        question: str,
        chunks: list[dict[str, str]],
    ) -> list[float]:
        """Score each chunk's relevance to the question via LLM. Returns scores 1-10."""
        if not chunks:
            return []

        self._ensure_api_key()
        snippets = "\n\n".join(
            f"[{i}] {chunk['content'][:600]}" for i, chunk in enumerate(chunks)
        )
        prompt = RERANK_PROMPT.format(question=question, snippets=snippets)

        payload = {
            "model": self.settings.chat_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }
        data = await self._post_json("/chat/completions", payload)
        raw = data["choices"][0]["message"]["content"].strip()

        try:
            json_match = re.search(r"\[[\d,\s]+]", raw)
            if json_match:
                scores: list[float] = [float(x) / 10.0 for x in json.loads(json_match.group())]
                if len(scores) == len(chunks):
                    return scores
        except Exception:
            logger.exception("Failed to parse LLM rerank scores, using fallback")

        return [0.5] * len(chunks)

    async def chat_answer(
        self,
        question: str,
        history: list[ChatMessage],
        contexts: list[dict[str, str]],
    ) -> str:
        self._ensure_api_key()

        source_text = "\n\n".join(
            [
                "\n".join(
                    [
                        f"[{index}] Title: {item['title']}",
                        f"[{index}] Section: {item['section']}",
                        f"[{index}] URL: {item['url']}",
                        f"[{index}] Content:",
                        item["content"],
                    ]
                )
                for index, item in enumerate(contexts, start=1)
            ]
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in history[-self.settings.history_message_limit :]:
            messages.append({"role": item.role, "content": item.content})

        messages.append(
            {
                "role": "user",
                "content": "\n\n".join(
                    [
                        f"Question:\n{question}",
                        "Evidence from the official FastAPI docs:",
                        source_text,
                        f"If the evidence is insufficient, answer with exactly: {NO_ANSWER_TEXT}",
                    ]
                ),
            }
        )

        payload = {
            "model": self.settings.chat_model,
            "messages": messages,
            "temperature": 0.1,
        }
        data = await self._post_json("/chat/completions", payload)
        return data["choices"][0]["message"]["content"].strip()

    async def chat_answer_stream(
        self,
        question: str,
        history: list[ChatMessage],
        contexts: list[dict[str, str]],
    ):
        """Stream the LLM answer token by token via SSE.

        Yields one token string at a time.  Uses httpx streaming so the
        connection is not buffered — tokens reach the client as they are
        generated.
        """
        self._ensure_api_key()

        source_text = "\n\n".join(
            [
                "\n".join(
                    [
                        f"[{index}] Title: {item['title']}",
                        f"[{index}] Section: {item['section']}",
                        f"[{index}] URL: {item['url']}",
                        f"[{index}] Content:",
                        item["content"],
                    ]
                )
                for index, item in enumerate(contexts, start=1)
            ]
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in history[-self.settings.history_message_limit :]:
            messages.append({"role": item.role, "content": item.content})

        messages.append(
            {
                "role": "user",
                "content": "\n\n".join(
                    [
                        f"Question:\n{question}",
                        "Evidence from the official FastAPI docs:",
                        source_text,
                        f"If the evidence is insufficient, answer with exactly: {NO_ANSWER_TEXT}",
                    ]
                ),
            }
        )

        payload = {
            "model": self.settings.chat_model,
            "messages": messages,
            "temperature": 0.1,
            "stream": True,
        }

        url = self._build_url("/chat/completions")
        async with self._client.stream(
            "POST", url, json=payload, headers=self._headers()
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                    delta = chunk["choices"][0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue

    async def _rewrite_query_to_english(self, question: str) -> str:
        self._ensure_api_key()
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {"role": "system", "content": QUERY_REWRITE_PROMPT},
                {"role": "user", "content": question},
            ],
            "temperature": 0.0,
        }
        data = await self._post_json("/chat/completions", payload)
        return data["choices"][0]["message"]["content"].strip()

    async def _post_json(self, path: str, payload: dict) -> dict:
        url = self._build_url(path)
        response = await self._client.post(url, json=payload, headers=self._headers())
        response.raise_for_status()
        return response.json()

    def _build_url(self, path: str) -> str:
        return f"{self.settings.llm_base_url.rstrip('/')}/{path.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }

    def _ensure_api_key(self) -> None:
        if not self.settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is not configured. Please update backend/.env.")

    def _local_hash_embedding(self, text: str) -> list[float]:
        """Deterministic pseudo-embedding via feature hashing.

        Builds a sparse sketch vector from Latin tokens, CJK character bigrams,
        token character n-grams, and adjacent-token bigrams.  Each feature is
        hashed to a single dimension with a signed increment, approximating a
        random-projection bag-of-features representation.

        This is NOT a semantic embedding — it captures surface lexical overlap.
        For production retrieval, switch to embedding_backend="openai".
        """
        dimension = self.settings.local_embedding_dimensions
        vector = [0.0] * dimension
        normalized = text.lower()

        latin_tokens = re.findall(r"[a-z0-9_./-]{2,}", normalized)
        cjk_chars = re.findall(r"[一-鿿]", normalized)

        if not latin_tokens and not cjk_chars:
            return vector

        features: list[tuple[str, float]] = []

        # ── Latin tokens with position decay ──
        for pos, token in enumerate(latin_tokens):
            weight = 1.0 / (1.0 + pos * 0.06)
            features.append((token, weight))

            if len(token) >= 4:
                for gram in _char_ngrams(token, 3, 5):
                    features.append((f"gr:{gram}", weight * 0.30))

            if pos > 0:
                pair = f"{latin_tokens[pos - 1]}_{token}"
                features.append((f"bp:{pair}", weight * 0.45))

        # ── CJK character bigrams ──
        for a, b in zip(cjk_chars, cjk_chars[1:]):
            features.append((f"cj:{a}{b}", 0.70))

        # ── Hash-and-accumulate ──
        for feature, weight in features:
            idx, sign = _hash_token(feature, dimension)
            vector[idx] += sign * weight

        # ── L2 normalise ──
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            return vector
        return [v / norm for v in vector]


def _batched(items: list[str], batch_size: int) -> list[list[str]]:
    iterator = iter(items)
    batches: list[list[str]] = []
    while batch := list(islice(iterator, batch_size)):
        batches.append(batch)
    return batches


def _contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _tokenize_for_local_embedding(text: str) -> list[str]:
    normalized = text.lower()
    return re.findall(r"[a-z0-9_./-]+", normalized)


def _hash_token(token: str, dimension: int) -> tuple[int, float]:
    digest = blake2b(token.encode("utf-8"), digest_size=16).digest()
    index = int.from_bytes(digest[:8], "big") % dimension
    sign = 1.0 if digest[8] % 2 == 0 else -1.0
    return index, sign


def _char_ngrams(token: str, min_size: int, max_size: int) -> list[str]:
    grams: list[str] = []
    for size in range(min_size, max_size + 1):
        if len(token) < size:
            continue
        for start in range(0, len(token) - size + 1):
            grams.append(token[start : start + size])
    return grams
