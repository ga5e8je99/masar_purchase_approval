"""Build an answer from the retrieved chunks.

Default mode is extractive: it quotes the passages that matched and says where
each one came from. No language model is called, so the service runs with no
API key and the answer can never contain a fact the documents do not have.
Set ANSWER_MODE=llm and OPENAI_API_KEY to have a model phrase the answer from
the same passages instead; the citations are built the same way either way.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

STOPWORDS = {
    "a", "an", "the", "of", "to", "in", "is", "are", "and", "or", "for", "on", "who",
    "what", "how", "does", "do", "can", "i", "it", "this", "that", "with", "at", "be",
}


def _terms(question: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", question.lower()) if w not in STOPWORDS}


def _sentences(text) -> list[str]:
    if isinstance(text, bytes):  # psycopg can hand text back as bytes
        text = text.decode("utf-8", "ignore")
    text = str(text)
    # Markdown emphasis and table pipes read as noise inside an answer.
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"(?<!\*)\*(?!\*)", "", text)  # single-asterisk emphasis
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    out = []
    for part in parts:
        part = part.strip().strip("|").strip()
        if len(part) < 30 or part.startswith("!") or "](docs/" in part or part.startswith("|"):
            continue
        out.append(part)
    return out


def extractive_answer(question: str, hits: list[dict], max_sentences: int = 4) -> str:
    """Quote the sentences that actually match, best retrieved passage first.

    Sentences are scored on how much of the question they cover, then the
    passage's own retrieval rank decides the order, so the answer leads with
    the best passage rather than with whichever sentence happens to be densest.
    Lines that are mostly code or table markup are skipped: they score well on
    keyword overlap and read badly as an answer.
    """
    terms = _terms(question)
    picked: list[str] = []
    seen: set[str] = set()
    for rank, hit in enumerate(hits[:5], start=1):
        scored: list[tuple[float, str]] = []
        for sentence in _sentences(hit["content"]):
            words = _terms(sentence)
            if len(words) < 6:
                continue
            printable = sum(c.isalpha() or c.isspace() or c in ".,;:'-()" for c in sentence) / max(len(sentence), 1)
            if printable < 0.85:
                continue
            overlap = len(words & terms)
            if overlap == 0:
                continue
            scored.append((overlap / (len(words) ** 0.5), sentence))
        scored.sort(key=lambda row: row[0], reverse=True)
        for _, sentence in scored[:2]:
            key = sentence[:60]
            if key in seen:
                continue
            seen.add(key)
            picked.append(f"{sentence} [{rank}]")
            if len(picked) >= max_sentences:
                return " ".join(picked)
    if not picked:
        return "No passage in the documents answers that directly. The closest passages are listed below."
    return " ".join(picked)


def llm_answer(question: str, hits: list[dict]) -> str:
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key:
        raise RuntimeError("ANSWER_MODE=llm needs OPENAI_API_KEY")
    context = "\n\n".join(f"[{i}] {h['document']} - {h['heading']}\n{h['content']}" for i, h in enumerate(hits[:4], 1))
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps({
            "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
            "messages": [
                {"role": "system", "content": "Answer only from the numbered passages. Cite them as [n]. If they do not answer it, say so."},
                {"role": "user", "content": f"Passages:\n{context}\n\nQuestion: {question}"},
            ],
            "temperature": 0,
        }).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    return payload["choices"][0]["message"]["content"].strip()


def compose(question: str, hits: list[dict]) -> tuple[str, str]:
    mode = os.environ.get("ANSWER_MODE", "extractive").lower()
    if mode == "llm":
        return llm_answer(question, hits), "llm"
    return extractive_answer(question, hits), "extractive"
