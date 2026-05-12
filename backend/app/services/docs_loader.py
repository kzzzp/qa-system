from __future__ import annotations

import logging
import re
from collections import deque
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag

from app.core.config import Settings
from app.services.types import DocumentBlock, DocumentPage

logger = logging.getLogger(__name__)

SECTION_LABELS = {
    "/tutorial/": "Tutorial",
    "/advanced/": "Advanced User Guide",
    "/deployment/": "Deployment",
}

SKIP_TEXT_PREFIXES = (
    "Back to top",
    "Previous",
    "Next",
)


class FastAPIDocsLoader:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            timeout=settings.fetch_timeout_seconds,
            follow_redirects=True,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch_documents(self) -> list[DocumentPage]:
        queue = deque(
            urljoin(self.settings.docs_base_url, prefix)
            for prefix in self.settings.allowed_doc_prefixes
        )
        visited: set[str] = set()
        pages: list[DocumentPage] = []

        while queue:
            url = self._normalize_url(queue.popleft())
            if url in visited or not self._is_allowed_doc_url(url):
                continue

            visited.add(url)
            html = await self._fetch_html(url)
            soup = BeautifulSoup(html, "lxml")
            container = self._find_content_container(soup)
            if container is None:
                logger.warning("Skipping %s because content container was not found", url)
                continue

            title = self._extract_page_title(soup, container)
            blocks = self._extract_blocks(container)
            if not blocks:
                logger.info("Skipping %s because no document blocks were extracted", url)
                continue

            page = DocumentPage(
                title=title,
                url=url,
                section=self._section_label_for(url),
                blocks=blocks,
            )
            pages.append(page)

            for link in self._extract_links(soup):
                normalized = self._normalize_url(link)
                if normalized not in visited and self._is_allowed_doc_url(normalized):
                    queue.append(normalized)

        logger.info("Fetched %s FastAPI documentation pages", len(pages))
        return pages

    async def _fetch_html(self, url: str) -> str:
        response = await self._client.get(url)
        response.raise_for_status()
        return response.text

    def _find_content_container(self, soup: BeautifulSoup) -> Tag | None:
        selectors = [
            "article.md-content__inner",
            ".md-content__inner",
            "main article",
            "main",
        ]
        for selector in selectors:
            candidate = soup.select_one(selector)
            if candidate is not None:
                return candidate
        return None

    def _extract_page_title(self, soup: BeautifulSoup, container: Tag) -> str:
        heading = container.find(["h1", "h2"])
        if heading and heading.get_text(strip=True):
            return self._clean_text(heading.get_text(" ", strip=True))
        if soup.title and soup.title.string:
            return self._clean_text(soup.title.string)
        return "FastAPI Documentation"

    def _extract_blocks(self, container: Tag) -> list[DocumentBlock]:
        blocks: list[DocumentBlock] = []
        self._walk_nodes(container.children, [], blocks)
        return [block for block in blocks if block.text.strip()]

    def _walk_nodes(
        self,
        nodes: Iterable[NavigableString | Tag],
        current_heading: list[str],
        blocks: list[DocumentBlock],
    ) -> list[str]:
        heading_path = current_heading[:]

        for node in nodes:
            if isinstance(node, NavigableString):
                continue
            if not isinstance(node, Tag):
                continue

            name = node.name.lower()
            if name in {"script", "style", "nav", "aside"}:
                continue

            if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                level = int(name[1])
                text = self._clean_text(node.get_text(" ", strip=True))
                if text:
                    depth = max(level - 2, 0)
                    heading_path = heading_path[:depth]
                    heading_path.append(text)
                continue

            if name == "pre":
                code_text = node.get_text("\n", strip=True)
                self._append_block(blocks, heading_path, "code", self._format_code_block(code_text))
                continue

            if name in {"p", "blockquote"}:
                self._append_block(blocks, heading_path, "text", self._clean_text(node.get_text(" ", strip=True)))
                continue

            if name in {"ul", "ol"}:
                items = [
                    self._clean_text(item.get_text(" ", strip=True))
                    for item in node.find_all("li", recursive=False)
                    if item.get_text(strip=True)
                ]
                if items:
                    bullet_text = "\n".join(f"- {item}" for item in items)
                    self._append_block(blocks, heading_path, "list", bullet_text)
                continue

            if name == "table":
                rows: list[str] = []
                for row in node.find_all("tr"):
                    cells = [
                        self._clean_text(cell.get_text(" ", strip=True))
                        for cell in row.find_all(["th", "td"])
                    ]
                    if cells:
                        rows.append(" | ".join(cells))
                if rows:
                    self._append_block(blocks, heading_path, "table", "\n".join(rows))
                continue

            heading_path = self._walk_nodes(node.children, heading_path, blocks)

        return heading_path

    def _append_block(
        self,
        blocks: list[DocumentBlock],
        heading_path: list[str],
        kind: str,
        text: str,
    ) -> None:
        normalized_text = text.strip()
        if not normalized_text:
            return
        if normalized_text.startswith(SKIP_TEXT_PREFIXES):
            return

        if (
            kind == "code"
            and blocks
            and blocks[-1].heading_path == heading_path
            and blocks[-1].kind != "code"
        ):
            blocks[-1].text = f"{blocks[-1].text}\n\n{normalized_text}"
            blocks[-1].kind = "text_with_code"
            return

        if (
            blocks
            and kind != "code"
            and blocks[-1].heading_path == heading_path
            and blocks[-1].kind != "code"
        ):
            blocks[-1].text = f"{blocks[-1].text}\n\n{normalized_text}"
            return

        blocks.append(
            DocumentBlock(
                heading_path=list(heading_path),
                kind=kind,
                text=normalized_text,
            )
        )

    def _extract_links(self, container: Tag) -> list[str]:
        links: list[str] = []
        for anchor in container.select("a[href]"):
            href = anchor.get("href")
            if not href:
                continue
            absolute = urljoin(self.settings.docs_base_url, href)
            if self._is_allowed_doc_url(absolute):
                links.append(absolute)
        return links

    def _format_code_block(self, code_text: str) -> str:
        if not code_text:
            return ""
        return f"```\n{code_text}\n```"

    def _section_label_for(self, url: str) -> str:
        path = urlparse(url).path
        for prefix, label in SECTION_LABELS.items():
            if path.startswith(prefix):
                return label
        return "FastAPI"

    def _normalize_url(self, url: str) -> str:
        parsed = urlparse(url)
        path = parsed.path or "/"
        if path != "/" and not path.endswith("/") and "." not in path.rsplit("/", 1)[-1]:
            path = f"{path}/"
        return urlunparse((parsed.scheme or "https", parsed.netloc, path, "", "", ""))

    def _is_allowed_doc_url(self, url: str) -> bool:
        parsed = urlparse(url)
        base = urlparse(self.settings.docs_base_url)
        if parsed.netloc and parsed.netloc != base.netloc:
            return False
        return any(parsed.path.startswith(prefix) for prefix in self.settings.allowed_doc_prefixes)

    def _clean_text(self, text: str) -> str:
        compact = re.sub(r"\s+", " ", text).strip()
        return compact
