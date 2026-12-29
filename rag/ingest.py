"""Chunk the ERP documents, embed them, and write them into pgvector.

Usage:
    DATABASE_URL=postgres://... python -m rag.ingest          # from the repo root
    DATABASE_URL=postgres://... python rag/ingest.py          # or from anywhere

Which files are documents: the module README, every Markdown file under docs/,
the views (their help texts are what an ERP user reads on screen), and the data
files that define the approval rules. Source files are left out on purpose -
code chunks crowd out prose when somebody asks a question about the process. Point it at more
folders with RAG_SOURCES=a/b.md,c/d (comma separated, relative to the repo).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag import store  # noqa: E402
from rag.chunker import chunk_markdown, chunk_text  # noqa: E402
from rag.embedder import get_embedder  # noqa: E402

# Small batches keep the peak memory low on a laptop and let a long ingest show
# progress instead of sitting silent for a minute.
BATCH = int(os.environ.get("RAG_BATCH", "16"))
MIN_CHARS = 120

DEFAULT_SOURCES = [
    "README.md",
    "views/masar_purchase_requisition_views.xml",
    "views/masar_approval_rule_views.xml",
    "data/masar_approval_rule_data.xml",
    "data/mail_templates.xml",
    "security/masar_security.xml",
    "report/masar_requisition_report.xml",
]


def sources() -> list[Path]:
    configured = os.environ.get("RAG_SOURCES")
    if configured:
        return [ROOT / name.strip() for name in configured.split(",") if name.strip()]
    paths = [ROOT / name for name in DEFAULT_SOURCES]
    docs = ROOT / "docs"
    if docs.is_dir():
        paths += sorted(docs.rglob("*.md"))
    return [p for p in paths if p.is_file()]


def chunks_for(path: Path) -> list:
    relative = str(path.relative_to(ROOT))
    text = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix == ".md":
        return chunk_markdown(relative, text)
    return chunk_text(relative, text, heading=relative)


def main() -> None:
    embedder = get_embedder()
    conn = store.connect()
    store.ensure_schema(conn, embedder.dim)

    files = sources()
    total = 0
    for path in files:
        chunks = [c for c in chunks_for(path) if len(c.content.strip()) >= MIN_CHARS]
        if not chunks:
            continue
        # The document name and heading go into the embedded text: the same
        # sentence means different things under "Segregation of duties" and
        # under "Mail templates", and the vector should see that.
        texts = [f"{c.document} - {c.heading}\n{c.content}" for c in chunks]
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), BATCH):
            vectors += embedder.embed(texts[start:start + BATCH])
        store.replace_document(conn, str(path.relative_to(ROOT)), chunks, vectors)
        total += len(chunks)
        print(f"{str(path.relative_to(ROOT)):55s} {len(chunks):4d} chunks")

    keep = [str(p.relative_to(ROOT)) for p in files]
    with conn.cursor() as cur:
        cur.execute("DELETE FROM rag_documents WHERE NOT (document = ANY(%s))", (keep,))

    print(f"\nembedded with {embedder.name} ({embedder.dim} dims)")
    print(f"{total} chunks from {len(files)} files ->", store.stats(conn))


if __name__ == "__main__":
    main()
