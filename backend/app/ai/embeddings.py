"""Embedding providers.

``local``: a deterministic lexical-semantic hashing embedder (word unigrams,
bigrams and character trigrams with sub-linear TF weighting, signed feature
hashing, L2-normalised). It runs fully on-premise with zero dependencies and
is a sound default for policy retrieval in regulated environments.

``openai_compatible``: any ``/embeddings`` endpoint (OpenAI, Azure OpenAI,
vLLM, Ollama, Text-Embeddings-Inference ...).
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

import httpx
import numpy as np

_TOKEN = re.compile(r"[a-z0-9؀-ۿ]+(?:[.'][a-z0-9]+)*", re.I)
_STOP = set("""a an the of to in for on and or by with is are be as at from that this it its into than then
shall must may should will can any all each per not no such which who whom whose their there these those""".split())


def _tokens(text: str) -> list[str]:
    return [t for t in (m.group(0).lower() for m in _TOKEN.finditer(text or "")) if t not in _STOP]


def _stem(token: str) -> str:
    for suf in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ers", "er", "es", "ed", "s"):
        if len(token) > len(suf) + 3 and token.endswith(suf):
            return token[: -len(suf)]
    return token


class LocalHashEmbedder:
    def __init__(self, dim: int = 768):
        self.dim = dim
        self.model_name = f"local-hash-v1-{dim}"

    def _features(self, text: str) -> Counter:
        toks = [_stem(t) for t in _tokens(text)]
        feats: Counter = Counter()
        for t in toks:
            feats["w:" + t] += 1.0
            if len(t) > 4:
                padded = f"#{t}#"
                for i in range(len(padded) - 2):
                    feats["c:" + padded[i:i + 3]] += 0.25
        for a, b in zip(toks, toks[1:]):
            feats[f"b:{a}_{b}"] += 1.5
        return feats

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = np.zeros(self.dim, dtype=np.float32)
            for feat, tf in self._features(text).items():
                h = int.from_bytes(hashlib.blake2b(feat.encode(), digest_size=8).digest(), "little")
                weight = (1 + math.log(tf)) if tf >= 1 else tf
                vec[h % self.dim] += (1.0 if (h >> 63) & 1 else -1.0) * weight
            norm = float(np.linalg.norm(vec))
            out.append((vec / norm).tolist() if norm else vec.tolist())
        return out


class OpenAICompatibleEmbedder:
    def __init__(self, base_url: str, model: str, api_key: str = "", dimensions: int | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.dimensions = dimensions
        self.model_name = f"oa:{model}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            body = {"model": self.model, "input": texts[i:i + 64]}
            resp = httpx.post(f"{self.base_url}/embeddings", json=body, headers=headers, timeout=60)
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            out.extend(d["embedding"] for d in data)
        return out


def get_embedder(db=None):
    if db is not None:
        from app.services.settings_service import get_integration

        integ = get_integration(db, "embeddings")
        cfg = integ["config"]
        if integ["enabled"] and cfg.get("provider") == "openai_compatible" and cfg.get("base_url"):
            return OpenAICompatibleEmbedder(cfg["base_url"], cfg.get("model", ""), integ["secrets"].get("api_key", ""),
                                            cfg.get("dimensions"))
        return LocalHashEmbedder(int(cfg.get("dimensions") or 768))
    return LocalHashEmbedder()
