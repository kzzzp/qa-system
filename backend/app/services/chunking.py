from __future__ import annotations

from math import ceil

from app.core.config import Settings
from app.services.types import DocChunk, DocumentBlock, DocumentPage


class TitleAwareChunker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def chunk_pages(self, pages: list[DocumentPage]) -> list[DocChunk]:
        chunks: list[DocChunk] = []
        for page in pages:
            chunks.extend(self._chunk_single_page(page))
        return chunks

    def _chunk_single_page(self, page: DocumentPage) -> list[DocChunk]:
        chunks: list[DocChunk] = []
        current_blocks: list[DocumentBlock] = []
        current_tokens = 0
        active_heading: list[str] = []

        for block in page.blocks:
            text = block.text.strip()
            if not text:
                continue

            block_tokens = self._estimate_tokens(text)
            heading_changed = bool(current_blocks) and block.heading_path != active_heading
            should_flush_for_heading = heading_changed and current_tokens >= self.settings.min_chunk_tokens
            should_flush_for_size = bool(current_blocks) and current_tokens + block_tokens > self.settings.max_chunk_tokens

            if should_flush_for_heading or should_flush_for_size:
                chunks.append(DocChunk.from_blocks(page, current_blocks))
                current_blocks = self._build_overlap(current_blocks) if should_flush_for_size else []
                current_tokens = sum(self._estimate_tokens(item.text) for item in current_blocks)
                active_heading = current_blocks[-1].heading_path if current_blocks else []

            current_blocks.append(block)
            current_tokens += block_tokens
            active_heading = block.heading_path

        if current_blocks:
            chunks.append(DocChunk.from_blocks(page, current_blocks))

        return [chunk for chunk in chunks if chunk.content.strip()]

    def _build_overlap(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        if len(blocks) <= 1:
            return []

        overlap: list[DocumentBlock] = []
        token_count = 0
        for block in reversed(blocks):
            overlap.append(block)
            token_count += self._estimate_tokens(block.text)
            if token_count >= self.settings.overlap_tokens:
                break

        overlap.reverse()
        return overlap

    def _estimate_tokens(self, text: str) -> int:
        return max(1, ceil(len(text) / 4))

