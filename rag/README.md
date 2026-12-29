# Masar docs assistant (RAG over the ERP documents)

Ask a question about the requisition workflow, the approval matrix or the
permissions in plain English and get an answer with the passages it came from.
This is a companion service: it reads this repository's documents, it does not
change the Odoo module, and the module's tests are untouched.

```
documents (README, views, data, security)
        |  rag/chunker.py    heading-aware chunks, 900 chars, 150 overlap
        v
   embeddings (rag/embedder.py, fastembed bge-small-en-v1.5, 384 dims)
        v
   pgvector  (rag/store.py: rag_chunks.embedding, HNSW cosine index)
        v
   hybrid retrieval: vector rank + Postgres full-text rank, fused by
   reciprocal rank, Markdown weighted above stripped XML
        v
   POST /ask  ->  answer + the passages it used
```

## Run it

The service needs a PostgreSQL database with the `vector` extension. The
compose file in the repository root already starts one (`pgvector/pgvector:pg16`)
and the service next to it:

```bash
docker compose up -d db rag
# first time only, or after editing the documents:
curl -X POST localhost:8070/reindex
open http://localhost:8070
```

Without Docker:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r rag/requirements.txt
export DATABASE_URL=postgres://odoo:odoo@localhost:5432/postgres
python -m rag.ingest                                     # chunk + embed + store
python -m uvicorn rag.app:app --port 8070 --reload       # serve
```

## Endpoints

| | |
|---|---|
| `GET /` | the ask page; `?q=...` runs a question straight away |
| `GET /ask?q=...` | answer, mode, and the ranked passages with their scores |
| `POST /ask` | `{"question": "...", "k": 5}` |
| `POST /reindex` | re-chunk and re-embed everything (run it after editing a document) |
| `GET /health` | document and chunk counts, embedding model in use |

```json
{
  "question": "Who approves a requisition for 18,000?",
  "answer": "approval by the Requisition Manager above 10,000. [1] ...",
  "mode": "extractive",
  "sources": [{ "n": 1, "document": "README.md", "heading": "How the approval matrix works", "score": 0.024, "by_vector": true, "by_keyword": true, "excerpt": "..." }]
}
```

## Two answer modes

- **extractive** (default). No API key, no cost, no invented facts: the answer is
  built from the sentences in the retrieved passages that cover the question,
  each tagged with the passage number it came from. It reads like a set of
  quotes, because that is what it is.
- **llm**. Set `ANSWER_MODE=llm` and `OPENAI_API_KEY` to have a model phrase the
  answer from the same passages, still with the citations. Nothing else changes:
  retrieval, ranking and the source list are the same code path.

## Configuration

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | - | Postgres with pgvector, required |
| `EMBEDDINGS` | `local` | `local` (fastembed, 384 dims) or `openai` (`text-embedding-3-small`, 1536 dims) |
| `ANSWER_MODE` | `extractive` | `extractive` or `llm` |
| `LLM_MODEL` | `gpt-4o-mini` | only used with `ANSWER_MODE=llm` |
| `RAG_SOURCES` | see `rag/ingest.py` | comma separated files to index, relative to the repository root |
| `RAG_BATCH` | `16` | embeddings per batch; lower it on a small machine |

Switching embedding provider changes the vector width, so run `POST /reindex`
after changing it. The schema is created on the first ingest.

## What is indexed

The module README, every Markdown file under `docs/`, the views (the help texts
a user reads on screen), the mail templates, the security groups and the PDF
report. Source files are left out on purpose: code chunks score well on keyword
overlap and read badly as an answer. Point `RAG_SOURCES` at them if you want
code in the index.

## Limits, said plainly

- Extractive answers are quotes, not prose. The LLM mode is what turns them into
  a sentence, and it needs a key.
- The index is rebuilt by re-reading files; there is no incremental update.
- No auth on the service. It reads only documents that are already in the
  repository, but keep it off the public internet until it sits behind the ERP's
  own login.
