# -*- coding: utf-8 -*-
"""Pluggable embedding providers for Neo4j Relate Cypher 25 native `vector(..., FLOAT32)` storage.

Supports three backends with zero mandatory ML dependencies:
  1. GraphTfIdfEmbedder (default, pure Python, collision-free): fits an exact stemmed TF-IDF
     vocabulary over the active `.rl` pack's mechanisms & anchored memories, persists vocab/IDF
     metadata inside `(:MechanismPack)` and dense L2-normalized `FLOAT32` vectors on `:Mechanism.emb`
     for native Cypher 25 `vector.similarity.cosine()` hybrid graph+vector retrieval.
  2. SentenceTransformerEmbedder (optional): local dense neural embeddings (e.g., BAAI/bge-small-en-v1.5,
     all-MiniLM-L6-v2, or cached local models).
  3. OpenAIEmbedder (optional): any OpenAI-compatible `/embeddings` endpoint including local Ollama.
"""
from __future__ import annotations

import json
import math
import os
import re
import urllib.request
from typing import Any, Protocol


_VEC_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "their", "they", "them",
    "have", "has", "had", "was", "were", "are", "not", "but", "all", "any", "can", "will",
    "how", "what", "when", "where", "why", "who", "our", "your", "you", "its", "out", "new",
    "more", "most", "only", "just", "over", "than", "then", "also", "been", "being", "does",
    "did", "about", "after", "before", "under", "while", "each", "some", "very", "please",
    "inside", "within", "without", "because", "through", "between", "should", "would", "could",
    "team", "company", "user", "users", "work", "make", "made", "take", "took", "give", "gave",
    "every", "other", "same", "still", "even", "much", "many", "such", "here", "there", "which",
    "called", "said", "told", "asked", "wrote", "became", "started", "instead", "rather",
}


def light_stem(word: str) -> str:
    w = word.lower()
    if len(w) <= 4:
        return w
    for suf, rep in (
        ("ication", "ic"), ("ization", "iz"), ("ation", ""), ("ition", ""),
        ("ment", ""), ("ness", ""), ("ingly", ""), ("edly", ""),
        ("able", ""), ("ible", ""), ("ing", ""), ("ies", "y"),
        ("ied", "y"), ("ers", ""), ("ed", ""), ("es", ""), ("ly", ""), ("al", ""), ("s", ""),
    ):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            st = w[: -len(suf)] + rep
            if len(st) >= 3:
                return st
    return w


def tokenize_stems(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9_]{3,}|[\u3400-\u4dbf\u4e00-\u9fff]{2,}", (text or "").lower())
    out: list[str] = []
    for tok in raw:
        if not tok.isascii():
            out.extend(tok[i:i + 2] for i in range(len(tok) - 1))
            continue
        if tok in _VEC_STOPWORDS:
            continue
        st = light_stem(tok)
        if len(st) >= 3 and st not in _VEC_STOPWORDS:
            out.append(st)
    return out


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 1e-12:
        return [0.0] * len(vec)
    return [round(float(x / norm), 6) for x in vec]


class TextEmbedder(Protocol):
    name: str
    dim: int
    min_cosine_threshold: float

    def embed(self, text: str) -> list[float]: ...


class GraphTfIdfEmbedder:
    """Zero-dependency, collision-free stemmed TF-IDF embedder for Relate Cypher 25 `vector()`."""

    def __init__(self, max_dim: int = 512, min_cosine_threshold: float = 0.16) -> None:
        self.max_dim = int(max_dim)
        self.name = f"graph-tfidf-{self.max_dim}"
        self.min_cosine_threshold = float(min_cosine_threshold)
        self.vocab: dict[str, int] = {}
        self.idf: list[float] = []
        self.dim: int = 0

    def fit(self, documents: list[str]) -> "GraphTfIdfEmbedder":
        n_docs = max(len(documents), 1)
        df: dict[str, int] = {}
        tf_total: dict[str, int] = {}
        for doc in documents:
            toks = tokenize_stems(doc)
            for t in set(toks):
                df[t] = df.get(t, 0) + 1
            for t in toks:
                tf_total[t] = tf_total.get(t, 0) + 1

        # Prefer distinctive stems (high IDF, excluding ultra-common pack boilerplate)
        scored = [
            (math.log((n_docs + 1.0) / (df[t] + 0.5)) + 0.5, tf_total[t], t)
            for t in df
            if df[t] <= max(int(n_docs * 0.75), 2)
        ]
        scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        chosen = scored[: self.max_dim]
        self.vocab = {t: idx for idx, (_, _, t) in enumerate(chosen)}
        self.idf = [round(sc, 6) for sc, _, _ in chosen]
        self.dim = len(self.vocab)
        return self

    def to_state(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "max_dim": self.max_dim,
            "min_cosine_threshold": self.min_cosine_threshold,
            "terms": [t for t, _ in sorted(self.vocab.items(), key=lambda kv: kv[1])],
            "idf": self.idf,
        }

    @classmethod
    def from_state(cls, state: dict[str, Any]) -> "GraphTfIdfEmbedder":
        obj = cls(
            max_dim=int(state.get("max_dim", 512)),
            min_cosine_threshold=float(state.get("min_cosine_threshold", 0.16)),
        )
        terms = list(state.get("terms") or [])
        obj.vocab = {t: i for i, t in enumerate(terms)}
        obj.idf = [float(x) for x in (state.get("idf") or [])]
        obj.dim = len(obj.vocab)
        return obj

    def embed(self, text: str) -> list[float]:
        if self.dim <= 0:
            raise ValueError("GraphTfIdfEmbedder must be fitted before calling embed().")
        vec = [0.0] * self.dim
        counts: dict[int, int] = {}
        for tok in tokenize_stems(text):
            idx = self.vocab.get(tok)
            if idx is not None:
                counts[idx] = counts.get(idx, 0) + 1
        for idx, c in counts.items():
            vec[idx] = (1.0 + math.log(c)) * self.idf[idx]
        return _l2_normalize(vec)


class SentenceTransformerEmbedder:
    """Optional local neural embedder using `sentence-transformers` (runs 100% offline if cached)."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        hf_home: str | None = None,
        local_files_only: bool = True,
        min_cosine_threshold: float = 0.56,
    ) -> None:
        if hf_home:
            os.environ["HF_HOME"] = hf_home
        from sentence_transformers import SentenceTransformer  # type: ignore

        self._model = SentenceTransformer(model_name, local_files_only=local_files_only)
        self.name = f"st:{model_name}"
        dim_fn = getattr(self._model, "get_embedding_dimension", None) or self._model.get_sentence_embedding_dimension
        self.dim = int(dim_fn())
        self.min_cosine_threshold = float(min_cosine_threshold)

    def embed(self, text: str) -> list[float]:
        arr = self._model.encode([text or ""], normalize_embeddings=True)[0]
        return [round(float(x), 6) for x in arr.tolist()]


class OpenAIEmbedder:
    """Optional OpenAI-compatible `/embeddings` client (supports OpenAI or local Ollama)."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434/v1",
        model: str = "nomic-embed-text",
        api_key: str = "",
        dim: int = 768,
        min_cosine_threshold: float = 0.52,
        timeout_sec: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.dim = int(dim)
        self.name = f"oai-emb:{model}"
        self.min_cosine_threshold = float(min_cosine_threshold)
        self.timeout_sec = timeout_sec
        self._is_local = ("127.0.0.1" in self.base_url) or ("localhost" in self.base_url)
        self._opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if self._is_local
            else urllib.request.build_opener()
        )

    def embed(self, text: str) -> list[float]:
        headers = {"Content-Type": "application/json"}
        if self.api_key and not self._is_local:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/embeddings",
            data=json.dumps({"model": self.model, "input": text or ""}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with self._opener.open(req, timeout=self.timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vec = [float(x) for x in data["data"][0]["embedding"]]
        self.dim = len(vec)
        return _l2_normalize(vec)
