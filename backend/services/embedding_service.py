import hashlib
import json
import math
from typing import Optional

from backend.config import settings

try:
    from sentence_transformers import SentenceTransformer
except Exception:
    SentenceTransformer = None


_MODEL_CACHE = None
_FALLBACK_DIM = 64


def _normalize_text(text: str) -> str:
    return " ".join(str(text).replace("\n", " ").split())


def _char_ngrams(text: str, n: int = 2) -> list[str]:
    normalized = _normalize_text(text)
    if len(normalized) <= n:
        return [normalized] if normalized else []
    return [normalized[i : i + n] for i in range(len(normalized) - n + 1)]


def _hashed_embedding(text: str, dim: int = _FALLBACK_DIM) -> list[float]:
    vector = [0.0] * dim
    for gram in _char_ngrams(text, n=2):
        digest = hashlib.md5(gram.encode("utf-8")).hexdigest()
        index = int(digest[:8], 16) % dim
        sign = 1.0 if int(digest[8:10], 16) % 2 == 0 else -1.0
        vector[index] += sign

    norm = math.sqrt(sum(item * item for item in vector))
    if norm == 0:
        return vector
    return [round(item / norm, 6) for item in vector]


def _load_sentence_transformer() -> Optional["SentenceTransformer"]:
    global _MODEL_CACHE

    if _MODEL_CACHE is not None:
        return _MODEL_CACHE
    if SentenceTransformer is None:
        return None

    try:
        _MODEL_CACHE = SentenceTransformer(settings.embedding_model_name)
    except Exception:
        _MODEL_CACHE = None
    return _MODEL_CACHE


def get_embedding_backend_name() -> str:
    model = _load_sentence_transformer()
    if model is not None:
        return settings.embedding_model_name
    return "hashed-char-ngram-fallback"


def encode_text(text: str) -> list[float]:
    normalized = _normalize_text(text)
    model = _load_sentence_transformer()
    if model is not None:
        vector = model.encode([normalized], normalize_embeddings=True)[0]
        return [round(float(x), 6) for x in vector.tolist()]
    return _hashed_embedding(normalized)


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) != len(vec_b):
        return 0.0
    return float(sum(a * b for a, b in zip(vec_a, vec_b)))


def dumps_vector(vector: list[float]) -> str:
    return json.dumps(vector, ensure_ascii=False)


def loads_vector(value: str) -> list[float]:
    try:
        data = json.loads(value)
        if isinstance(data, list):
            return [float(x) for x in data]
    except Exception:
        pass
    return []
