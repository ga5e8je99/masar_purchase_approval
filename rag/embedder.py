"""Embedding providers for the document index.

Local is the default: fastembed runs a small ONNX model on the CPU, so the
service needs no API key and no per-question cost. Set EMBEDDINGS=openai and
OPENAI_API_KEY to use a hosted model instead.
"""
from __future__ import annotations

import json
import os
import urllib.request

LOCAL_MODEL = "BAAI/bge-small-en-v1.5"
LOCAL_DIM = 384
OPENAI_MODEL = "text-embedding-3-small"
OPENAI_DIM = 1536


class LocalEmbedder:
    name = f"fastembed/{LOCAL_MODEL}"
    dim = LOCAL_DIM

    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=LOCAL_MODEL)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in vec] for vec in self._model.embed(texts)]


class OpenAIEmbedder:
    name = f"openai/{OPENAI_MODEL}"
    dim = OPENAI_DIM

    def __init__(self) -> None:
        self._key = os.environ.get("OPENAI_API_KEY", "")
        if not self._key:
            raise RuntimeError("EMBEDDINGS=openai needs OPENAI_API_KEY")

    def embed(self, texts: list[str]) -> list[list[float]]:
        request = urllib.request.Request(
            "https://api.openai.com/v1/embeddings",
            data=json.dumps({"model": OPENAI_MODEL, "input": texts}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.load(response)
        return [item["embedding"] for item in payload["data"]]


def get_embedder():
    if os.environ.get("EMBEDDINGS", "local").lower() == "openai":
        return OpenAIEmbedder()
    return LocalEmbedder()
