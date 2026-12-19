"""FAISS vector index over policy clauses.

Two embedding back-ends:
* ``local``  - TF-IDF vectors (scikit-learn). Needs no API key, so tests, CI and
  the retrieval eval run anywhere.
* ``gemini`` / ``openai`` - neural embeddings through LangChain. Vectors are cached
  in ``INDEX_DIR`` so the policies are embedded once, not on every start.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import faiss
import numpy as np

from .config import Settings, get_settings
from .ingest import Chunk, load_policy_chunks


class Embedder(Protocol):
    name: str

    def fit(self, texts: list[str]) -> None: ...
    def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


def _normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype="float32")
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return m / norms


class TfidfEmbedder:
    name = "local-tfidf"

    def __init__(self) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self._vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")

    def fit(self, texts: list[str]) -> None:
        self._vec.fit(texts)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return _normalize(self._vec.transform(texts).toarray())

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class LangChainEmbedder:
    def __init__(self, provider: str, model: str) -> None:
        self.name = f"{provider}:{model}"
        if provider == "gemini":
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            self._emb = GoogleGenerativeAIEmbeddings(model=model)
        elif provider == "openai":
            from langchain_openai import OpenAIEmbeddings

            self._emb = OpenAIEmbeddings(model=model)
        else:
            raise ValueError(f"Unknown EMBEDDINGS {provider!r}")

    def fit(self, texts: list[str]) -> None:  # neural embeddings need no fitting
        pass

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return _normalize(np.array(self._emb.embed_documents(texts)))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalize(np.array([self._emb.embed_query(text)]))[0]


def make_embedder(s: Settings) -> Embedder:
    if s.embeddings == "local":
        return TfidfEmbedder()
    model = s.embedding_model if s.embeddings == "gemini" else "text-embedding-3-small"
    return LangChainEmbedder(s.embeddings, model)


@dataclass
class Hit:
    chunk: Chunk
    score: float

    def to_dict(self) -> dict:
        return {**self.chunk.to_dict(), "score": round(self.score, 4)}


class PolicyIndex:
    """Inner-product FAISS index on L2-normalised vectors (= cosine similarity)."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder, cache_dir: Path | None = None) -> None:
        self.chunks = chunks
        self.embedder = embedder
        texts = [c.embed_text for c in chunks]
        embedder.fit(texts)
        vectors = self._load_or_embed(texts, cache_dir)
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)
        self.by_clause = {c.clause_id: c for c in chunks}

    def _load_or_embed(self, texts: list[str], cache_dir: Path | None) -> np.ndarray:
        if cache_dir is None or isinstance(self.embedder, TfidfEmbedder):
            return self.embedder.embed_documents(texts)
        digest = hashlib.sha256(json.dumps([self.embedder.name, texts]).encode()).hexdigest()[:16]
        path = cache_dir / f"{digest}.npy"
        if path.exists():
            return np.load(path)
        vectors = self.embedder.embed_documents(texts)
        cache_dir.mkdir(parents=True, exist_ok=True)
        np.save(path, vectors)
        return vectors

    def search(self, query: str, k: int = 4) -> list[Hit]:
        q = self.embedder.embed_query(query).reshape(1, -1)
        scores, ids = self.index.search(q, min(k, len(self.chunks)))
        return [Hit(self.chunks[i], float(s)) for s, i in zip(scores[0], ids[0]) if i != -1]


_INDEX: PolicyIndex | None = None


def get_index(settings: Settings | None = None) -> PolicyIndex:
    global _INDEX
    if _INDEX is None:
        s = settings or get_settings()
        _INDEX = PolicyIndex(load_policy_chunks(s.policies_dir), make_embedder(s), s.index_dir)
    return _INDEX


def reset_index() -> None:
    global _INDEX
    _INDEX = None
