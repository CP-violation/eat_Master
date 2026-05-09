import math
from typing import Optional

from backend.config import settings
from training.dataset import build_candidate_text, build_context_text, tokenize_text

try:
    from sentence_transformers.cross_encoder import CrossEncoder
except Exception:
    CrossEncoder = None


_MODEL_CACHE = None


def _normalize_text(text: str) -> str:
    return " ".join(str(text).replace("\n", " ").split())


def _load_cross_encoder() -> Optional["CrossEncoder"]:
    global _MODEL_CACHE

    if _MODEL_CACHE is not None:
        return _MODEL_CACHE
    if CrossEncoder is None:
        return None

    try:
        _MODEL_CACHE = CrossEncoder(settings.cross_encoder_model_name)
    except Exception:
        _MODEL_CACHE = None
    return _MODEL_CACHE


def get_cross_encoder_backend_name() -> str:
    model = _load_cross_encoder()
    if model is not None:
        return settings.cross_encoder_model_name
    return "lexical-cross-encoder-fallback"


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


def _fallback_pair_score(query_text: str, candidate_text: str) -> float:
    query_tokens = set(tokenize_text(query_text))
    candidate_tokens = set(tokenize_text(candidate_text))
    if not query_tokens or not candidate_tokens:
        return 0.0

    overlap = len(query_tokens & candidate_tokens) / max(1, len(query_tokens))
    coverage = len(query_tokens & candidate_tokens) / max(1, len(candidate_tokens))
    return min(1.0, overlap * 0.75 + coverage * 0.25)


def score_pair(query_text: str, candidate_text: str) -> float:
    normalized_query = _normalize_text(query_text)
    normalized_candidate = _normalize_text(candidate_text)
    model = _load_cross_encoder()

    if model is not None:
        try:
            raw_score = float(model.predict([(normalized_query, normalized_candidate)])[0])
            return round(_sigmoid(raw_score), 6)
        except Exception:
            pass

    return round(_fallback_pair_score(normalized_query, normalized_candidate), 6)


def score_candidate_with_intent(food, intent, recent_categories: list[str]) -> float:
    query_text = build_context_text(intent, recent_categories, intent.comment or "")
    candidate_text = build_candidate_text(food)
    return score_pair(query_text, candidate_text)
