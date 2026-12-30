"""The vector store: pgvector table, upsert, and hybrid search.

Retrieval runs two rankings over the same table and fuses them by reciprocal
rank: cosine distance on the embedding, and Postgres full-text search on the
chunk. Fusion means a question that uses the document's exact words still
lands on the right passage when the embedding alone is unsure, and the other
way round.
"""
from __future__ import annotations

import os

import psycopg

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_documents (
  document    TEXT PRIMARY KEY,
  chunk_count INTEGER NOT NULL DEFAULT 0,
  ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rag_chunks (
  id          BIGSERIAL PRIMARY KEY,
  document    TEXT NOT NULL REFERENCES rag_documents (document) ON DELETE CASCADE,
  heading     TEXT NOT NULL DEFAULT '',
  chunk_index INTEGER NOT NULL,
  content     TEXT NOT NULL,
  embedding   vector(%(dim)s) NOT NULL,
  tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
  UNIQUE (document, chunk_index)
);

CREATE INDEX IF NOT EXISTS rag_chunks_embedding_idx
  ON rag_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS rag_chunks_tsv_idx ON rag_chunks USING gin (tsv);
"""

SEARCH = """
WITH q AS (SELECT websearch_to_tsquery('english', %(query)s) AS tsq),
vec AS (
  SELECT id, row_number() OVER (ORDER BY embedding <=> %(vec)s::vector) AS rank
  FROM rag_chunks
  ORDER BY embedding <=> %(vec)s::vector
  LIMIT %(k)s
),
kw AS (
  SELECT id, row_number() OVER (ORDER BY ts_rank_cd(tsv, q.tsq) DESC) AS rank
  FROM rag_chunks, q
  WHERE tsv @@ q.tsq
  LIMIT %(k)s
)
SELECT c.id, c.document, c.heading, c.chunk_index, c.content,
       -- Prose explains the process; stripped XML fragments match keywords well
       -- and answer badly, so documentation ranks above markup at equal match.
       (COALESCE(1.0 / (60 + v.rank), 0) + COALESCE(1.0 / (60 + k.rank), 0))
         * (CASE WHEN c.document LIKE '%%.md' THEN 1.15 ELSE 1.0 END) AS score,
       v.rank IS NOT NULL AS by_vector,
       k.rank IS NOT NULL AS by_keyword
FROM rag_chunks c
LEFT JOIN vec v ON v.id = c.id
LEFT JOIN kw k ON k.id = c.id
WHERE v.id IS NOT NULL OR k.id IS NOT NULL
ORDER BY score DESC
LIMIT %(k)s
"""


def connect() -> psycopg.Connection:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(dsn, autocommit=True)


def ensure_schema(conn: psycopg.Connection, dim: int) -> None:
    with conn.cursor() as cur:
        cur.execute(SCHEMA % {"dim": dim})


def as_vector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


def replace_document(conn: psycopg.Connection, document: str, chunks: list, vectors: list[list[float]]) -> None:
    """Re-ingest one document. Old chunks go first, so an edited file never leaves stale text."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO rag_documents (document, chunk_count, ingested_at) VALUES (%s, %s, now()) "
            "ON CONFLICT (document) DO UPDATE SET chunk_count = EXCLUDED.chunk_count, ingested_at = now()",
            (document, len(chunks)),
        )
        cur.execute("DELETE FROM rag_chunks WHERE document = %s", (document,))
        cur.executemany(
            "INSERT INTO rag_chunks (document, heading, chunk_index, content, embedding) "
            "VALUES (%s, %s, %s, %s, %s::vector)",
            [
                (chunk.document, chunk.heading, chunk.index, chunk.content, as_vector(vector))
                for chunk, vector in zip(chunks, vectors)
            ],
        )


def search(conn: psycopg.Connection, query: str, vector: list[float], k: int = 5) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(SEARCH, {"query": query, "vec": as_vector(vector), "k": k})
        columns = [c.name for c in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
        for row in rows:
            for key in ("content", "document", "heading"):
                if isinstance(row.get(key), bytes):
                    row[key] = row[key].decode("utf-8", "ignore")
        return rows


def stats(conn: psycopg.Connection) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM rag_documents")
        documents = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM rag_chunks")
        chunks = cur.fetchone()[0]
    return {"documents": documents, "chunks": chunks}
