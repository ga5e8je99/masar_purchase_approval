"""FastAPI service: ask a question about the Masar ERP documents.

    GET  /            the ask page
    GET  /ask?q=...   answer + the passages it came from (same as POST)
    POST /ask         {"question": "..."}
    GET  /health      index size and the embedding model in use
    POST /reindex     re-chunk and re-embed the documents

Run it from the repo root:
    DATABASE_URL=postgres://odoo:odoo@localhost:5432/postgres uvicorn rag.app:app --port 8070
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag import store  # noqa: E402
from rag.answer import compose  # noqa: E402
from rag.embedder import get_embedder  # noqa: E402

app = FastAPI(title="Masar ERP docs assistant", version="1.0.0")

_embedder = None


def embedder():
    global _embedder
    if _embedder is None:
        _embedder = get_embedder()
    return _embedder


class AskRequest(BaseModel):
    question: str
    k: int = 5


def ask(question: str, k: int = 5) -> dict:
    question = (question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is empty")
    conn = store.connect()
    try:
        vector = embedder().embed([question])[0]
        hits = store.search(conn, question, vector, k=max(1, min(k, 10)))
    finally:
        conn.close()
    if not hits:
        return {"question": question, "answer": "The index is empty. Run POST /reindex first.", "mode": "none", "sources": []}
    answer, mode = compose(question, hits)
    return {
        "question": question,
        "answer": answer,
        "mode": mode,
        "model": embedder().name,
        "sources": [
            {
                "n": i,
                "document": hit["document"],
                "heading": hit["heading"],
                "score": round(float(hit["score"]), 5),
                "by_vector": hit["by_vector"],
                "by_keyword": hit["by_keyword"],
                "excerpt": hit["content"][:400],
            }
            for i, hit in enumerate(hits, start=1)
        ],
    }


@app.get("/health")
def health() -> dict:
    conn = store.connect()
    try:
        return {"status": "ok", **store.stats(conn), "model": embedder().name}
    finally:
        conn.close()


@app.get("/ask")
def ask_get(q: str, k: int = 5) -> dict:
    return ask(q, k)


@app.post("/ask")
def ask_post(body: AskRequest) -> dict:
    return ask(body.question, body.k)


@app.post("/reindex")
def reindex() -> dict:
    from rag import ingest

    ingest.main()
    conn = store.connect()
    try:
        return {"status": "reindexed", **store.stats(conn)}
    finally:
        conn.close()


@app.get("/")
def index_page() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")
