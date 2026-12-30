"""Turn the ERP documents into overlapping chunks that keep their heading.

Markdown is split on headings first, so a chunk never mixes two sections, and
long sections are split on paragraph boundaries with a small overlap so a
sentence that straddles a cut is still found from either side.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_CHARS = 900
OVERLAP = 150


@dataclass(frozen=True)
class Chunk:
    document: str
    heading: str
    index: int
    content: str


def _paragraphs(text: str) -> list[str]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text)]
    return [b for b in blocks if b]


def _split_long(block: str) -> list[str]:
    if len(block) <= MAX_CHARS:
        return [block]
    out, start = [], 0
    while start < len(block):
        end = min(start + MAX_CHARS, len(block))
        if end < len(block):
            cut = block.rfind(". ", start, end)
            if cut > start + MAX_CHARS // 2:
                end = cut + 1
        out.append(block[start:end].strip())
        start = max(end - OVERLAP, start + 1)
    return [c for c in out if c]


def chunk_markdown(document: str, text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    heading = document
    buffer: list[str] = []

    def flush() -> None:
        body = "\n\n".join(buffer).strip()
        if body:
            for piece in _split_long(body):
                chunks.append(Chunk(document, heading, len(chunks), piece))
        buffer.clear()

    for line in text.splitlines():
        if re.match(r"^#{1,6}\s+", line):
            flush()
            heading = line.lstrip("#").strip()
            continue
        buffer.append(line)
    flush()
    return chunks


def chunk_text(document: str, text: str, heading: str = "") -> list[Chunk]:
    """For XML/Python sources: strip markup noise, then split on paragraphs."""
    plain = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    plain = re.sub(r"<[^>]+>", " ", plain)
    plain = re.sub(r"[ \t]+", " ", plain)
    body = "\n\n".join(_paragraphs(plain))
    return [Chunk(document, heading or document, i, piece) for i, piece in enumerate(_split_long(body))]
