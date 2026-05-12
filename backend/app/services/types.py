from __future__ import annotations

from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5


@dataclass(slots=True)
class DocumentBlock:
    heading_path: list[str]
    kind: str
    text: str


@dataclass(slots=True)
class DocumentPage:
    title: str
    url: str
    section: str
    blocks: list[DocumentBlock]


@dataclass(slots=True)
class DocChunk:
    id: str
    title: str
    url: str
    section: str
    heading_path: list[str]
    content: str

    @classmethod
    def from_blocks(cls, page: DocumentPage, blocks: list[DocumentBlock]) -> "DocChunk":
        content = "\n\n".join(block.text.strip() for block in blocks if block.text.strip()).strip()
        heading_path = _choose_heading_path(blocks)
        stable_key = f"{page.url}|{'/'.join(heading_path)}|{content}"
        digest = str(uuid5(NAMESPACE_URL, stable_key))
        return cls(
            id=digest,
            title=page.title,
            url=page.url,
            section=page.section,
            heading_path=heading_path,
            content=content,
        )

    @property
    def section_label(self) -> str:
        return " > ".join(self.heading_path) if self.heading_path else self.title

    @property
    def snippet(self) -> str:
        flat = self.content.replace("```", "").replace("\n", " ").strip()
        return (flat[:277] + "...") if len(flat) > 280 else flat

    @property
    def embedding_text(self) -> str:
        return "\n".join(
            [
                f"Title: {self.title}",
                f"Scope: {self.section}",
                f"Section: {self.section_label}",
                "",
                self.content,
            ]
        ).strip()

    def to_payload(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "section": self.section,
            "heading_path": self.heading_path,
            "content": self.content,
            "snippet": self.snippet,
        }


@dataclass(slots=True)
class RetrievedChunk(DocChunk):
    score: float


def _choose_heading_path(blocks: list[DocumentBlock]) -> list[str]:
    headings = [block.heading_path for block in blocks if block.heading_path]
    if not headings:
        return []

    common = headings[0][:]
    for heading in headings[1:]:
        max_prefix = min(len(common), len(heading))
        prefix_length = 0
        while prefix_length < max_prefix and common[prefix_length] == heading[prefix_length]:
            prefix_length += 1
        common = common[:prefix_length]
        if not common:
            break

    return common or headings[0]
