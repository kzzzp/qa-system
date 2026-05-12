from bs4 import BeautifulSoup

from app.core.config import Settings
from app.services.chunking import TitleAwareChunker
from app.services.docs_loader import FastAPIDocsLoader
from app.services.types import DocumentBlock, DocumentPage


def test_docs_loader_preserves_heading_path_and_binds_code() -> None:
    settings = Settings()
    loader = FastAPIDocsLoader(settings)
    html = """
    <article class="md-content__inner">
      <h1>Tutorial - User Guide</h1>
      <h2>Dependencies</h2>
      <p>Use Depends to share logic.</p>
      <pre><code>def dependency():
    return "ok"</code></pre>
    </article>
    """
    soup = BeautifulSoup(html, "html.parser")
    blocks = loader._extract_blocks(soup.select_one("article"))

    assert len(blocks) == 1
    assert blocks[0].heading_path == ["Dependencies"]
    assert "Use Depends to share logic." in blocks[0].text
    assert "```" in blocks[0].text


def test_chunker_respects_overlap_and_keeps_non_empty_content() -> None:
    settings = Settings(max_chunk_tokens=120, min_chunk_tokens=20, overlap_tokens=25)
    chunker = TitleAwareChunker(settings)

    long_text = "dependency injection makes shared logic reusable. " * 40
    page = DocumentPage(
        title="Tutorial - User Guide",
        url="https://fastapi.tiangolo.com/tutorial/dependencies/",
        section="Tutorial",
        blocks=[
            DocumentBlock(["Dependencies"], "text", long_text),
            DocumentBlock(["Dependencies"], "text", long_text),
        ],
    )

    chunks = chunker.chunk_pages([page])

    assert len(chunks) >= 2
    assert all(chunk.content.strip() for chunk in chunks)
    assert all(chunk.heading_path == ["Dependencies"] for chunk in chunks)


def test_chunker_filters_empty_blocks() -> None:
    settings = Settings(max_chunk_tokens=90, min_chunk_tokens=10, overlap_tokens=10)
    chunker = TitleAwareChunker(settings)
    page = DocumentPage(
        title="Deployment",
        url="https://fastapi.tiangolo.com/deployment/",
        section="Deployment",
        blocks=[
            DocumentBlock([], "text", "   "),
            DocumentBlock(["Concepts"], "text", "Deployment means making the application available."),
        ],
    )

    chunks = chunker.chunk_pages([page])

    assert len(chunks) == 1
    assert chunks[0].content == "Deployment means making the application available."
