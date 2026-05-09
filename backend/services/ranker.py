import json
from pathlib import Path
from typing import Any, List, Optional

from backend.config import settings
from backend.schemas import CandidateFood, ParsedIntent, ScoredCandidateFood
from backend.services.cross_encoder_service import score_candidate_with_intent
from training.dataset import (
    build_candidate_text,
    build_context_text,
    build_numeric_features,
)

try:
    import torch
    from training.gru_ranker import load_checkpoint
except Exception:
    torch = None
    load_checkpoint = None


_MODEL_CACHE = None


def _parse_style_tags(style_tags_json: Optional[str]) -> List[str]:
    if not style_tags_json:
        return []

    try:
        value = json.loads(style_tags_json)
        if isinstance(value, list):
            return [str(x) for x in value]
    except Exception:
        pass

    return [x.strip() for x in style_tags_json.split(",") if x.strip()]


def _safe_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return []


def _load_neural_ranker():
    global _MODEL_CACHE

    if _MODEL_CACHE is not None:
        return _MODEL_CACHE

    if settings.ranker_mode.lower() != "neural":
        return None

    if torch is None or load_checkpoint is None:
        return None

    if not Path(settings.ranker_model_path).exists():
        return None

    if not Path(settings.ranker_vocab_path).exists():
        return None

    try:
        _MODEL_CACHE = load_checkpoint(settings.ranker_model_path, settings.ranker_vocab_path)
    except Exception:
        _MODEL_CACHE = None

    return _MODEL_CACHE


def _budget_score(price: float, budget_max: Optional[float]) -> float:
    if budget_max is None:
        return 0.5

    diff = abs(budget_max - price)

    if diff <= 3:
        return 1.0
    if diff <= 8:
        return 0.7
    if diff <= 15:
        return 0.4
    return 0.1


def _repeat_penalty(category: str, recent_categories: List[str]) -> float:
    repeat_count = recent_categories.count(category)

    if repeat_count >= 2:
        return -1.5
    if repeat_count == 1:
        return -0.8
    return 0.0


def _preference_score(food: CandidateFood, intent: ParsedIntent) -> float:
    score = 0.0
    tags = _parse_style_tags(food.style_tags_json)

    if "热食" in intent.prefer_tags and food.is_hot_food == 1:
        score += 1.2

    if "清淡" in intent.prefer_tags and "清淡" in tags:
        score += 1.0

    if "高满足感" in intent.prefer_tags and "高满足感" in tags:
        score += 1.0

    return score


def _avoid_penalty(food: CandidateFood, intent: ParsedIntent) -> float:
    score = 0.0
    tags = _parse_style_tags(food.style_tags_json)

    # 已在 SQL 层过滤的类别这里可以再兜底一次
    if food.category in intent.avoid_tags:
        score -= 2.0

    # 风格类避免项
    if "辣" in intent.avoid_tags and "辣" in tags:
        score -= 1.5

    if "冷食" in intent.avoid_tags and food.is_hot_food == 0:
        score -= 1.5

    if "清淡" in intent.avoid_tags and "清淡" in tags:
        score -= 1.0

    if "高满足感" in intent.avoid_tags and "高满足感" in tags:
        score -= 1.0

    if "高价" in intent.avoid_tags:
        if float(food.price) >= 25:
            score -= 1.3
        elif float(food.price) >= 20:
            score -= 0.6

    if "油腻" in intent.avoid_tags and ("高满足感" in tags or food.category in {"炒饭类", "麻辣类", "夜宵类"}):
        score -= 0.8

    if "重口" in intent.avoid_tags and ("辣" in tags or "放纵" in tags or int(food.spicy_level or 0) >= 3):
        score -= 1.0

    return score


def _emotion_score(food: CandidateFood, intent: ParsedIntent) -> float:
    tags = _parse_style_tags(food.style_tags_json)

    if intent.emotion == "reward":
        if "高满足感" in tags:
            return 0.8
        return 0.2

    if intent.emotion == "overtime":
        if "热食" in tags or food.is_hot_food == 1:
            return 0.6
        return 0.1

    if intent.emotion == "lazy":
        if "方便" in tags:
            return 0.8
        return 0.2

    return 0.0


def _recent_penalty(
    food: CandidateFood,
    recent_categories: List[str],
    recent_food_names: Optional[List[str]] = None,
    recent_rejected_food_ids: Optional[List[int]] = None,
) -> float:
    score = _repeat_penalty(food.category, recent_categories)
    recent_food_names = recent_food_names or []
    recent_rejected_food_ids = recent_rejected_food_ids or []

    if food.food_name in recent_food_names[:2]:
        score -= 2.4
    elif food.food_name in recent_food_names[:5]:
        score -= 1.4
    elif food.food_name in recent_food_names:
        score -= 0.7

    if int(food.food_id) in {int(item) for item in recent_rejected_food_ids[:3]}:
        score -= 1.8
    elif int(food.food_id) in {int(item) for item in recent_rejected_food_ids}:
        score -= 0.9

    return round(score, 4)


def _diversity_bonus(
    food: CandidateFood,
    intent: ParsedIntent,
    recent_categories: List[str],
    recent_food_names: Optional[List[str]] = None,
) -> float:
    recent_food_names = recent_food_names or []
    score = 0.0

    if food.category not in recent_categories:
        score += 0.55
    if food.food_name not in recent_food_names:
        score += 0.35
    if intent.meal_time == "lunch" and food.category not in {"面类", "粉面类"}:
        score += 0.3
    if intent.meal_time == "lunch" and recent_categories.count("面类") >= 1 and food.category == "面类":
        score -= 0.7

    return round(score, 4)


def _fun_factor_score(food: CandidateFood, intent: ParsedIntent, recent_categories: List[str]) -> float:
    tags = _parse_style_tags(food.style_tags_json)
    score = 0.0

    if food.category not in recent_categories:
        score += 0.35
    if intent.emotion == "reward" and ("奖励感" in tags or "高满足感" in tags):
        score += 0.55
    if intent.emotion == "lazy" and "方便" in tags:
        score += 0.45
    if intent.emotion == "overtime" and ("治愈" in tags or food.is_hot_food == 1):
        score += 0.4
    if intent.emotion == "healthy" and ("健康" in tags or int(food.healthy_level or 0) >= 4):
        score += 0.45
    if intent.meal_time == "night" and int(food.spicy_level or 0) >= 4:
        score -= 0.35

    return round(score, 4)


def _long_term_scores(
    food: CandidateFood,
    intent: ParsedIntent,
    recent_categories: List[str],
    memory_profile: Optional[dict[str, Any]],
) -> tuple[float, float]:
    if not memory_profile:
        return 0.0, 0.0

    hard_constraints = memory_profile.get("hard_constraints") or {}
    soft_preferences = memory_profile.get("soft_preferences") or {}
    confidence = float(memory_profile.get("confidence_score") or 0.0)
    confidence_scale = max(0.25, min(1.0, confidence))
    tags = _parse_style_tags(food.style_tags_json)

    preference_score = 0.0
    penalty_score = 0.0

    top_categories = _safe_list(soft_preferences.get("top_categories"))
    preferred_tags = _safe_list(soft_preferences.get("preferred_tags"))
    avoid_categories = _safe_list(hard_constraints.get("avoid_categories"))
    fatigue_categories = _safe_list(hard_constraints.get("category_fatigue"))
    emotion_tag_preferences = soft_preferences.get("emotion_tag_preferences") or {}

    if food.category in top_categories:
        preference_score += 0.45

    preference_score += min(0.9, 0.25 * sum(1 for tag in preferred_tags if tag in tags))

    emotion_tags = _safe_list(emotion_tag_preferences.get(intent.emotion))
    if emotion_tags:
        preference_score += min(0.8, 0.3 * sum(1 for tag in emotion_tags if tag in tags))

    if (
        intent.emotion == "overtime"
        and bool(soft_preferences.get("prefers_hot_when_overtime"))
        and food.is_hot_food == 1
    ):
        preference_score += 0.4

    if food.category in avoid_categories:
        penalty_score -= 1.6

    price_soft_cap = hard_constraints.get("price_soft_cap")
    if price_soft_cap is not None:
        try:
            learned_cap = float(price_soft_cap)
            if float(food.price) > learned_cap + 8:
                penalty_score -= 1.1
            elif float(food.price) > learned_cap + 3:
                penalty_score -= 0.6
        except Exception:
            pass

    if (
        bool(hard_constraints.get("night_spicy_avoidance"))
        and intent.meal_time == "night"
        and int(food.spicy_level or 0) >= 3
    ):
        penalty_score -= 0.9

    if food.category in fatigue_categories and recent_categories.count(food.category) >= 1:
        penalty_score -= 0.7

    return round(preference_score * confidence_scale, 4), round(penalty_score * confidence_scale, 4)


def score_candidate(food: CandidateFood, intent: ParsedIntent, recent_categories: List[str]) -> float:
    score = 1.0

    score += _budget_score(food.price, intent.budget_max)
    score += _preference_score(food, intent)
    score += _emotion_score(food, intent)
    score += _avoid_penalty(food, intent)

    return round(score, 4)


def neural_score_candidate(
    food: CandidateFood,
    intent: ParsedIntent,
    recent_categories: List[str],
) -> Optional[float]:
    loaded = _load_neural_ranker()
    if loaded is None:
        return None

    model, vocab, max_len = loaded

    try:
        context_text = build_context_text(intent, recent_categories, intent.comment or "")
        candidate_text = build_candidate_text(food)
        numeric_features = build_numeric_features(food, intent, recent_categories)

        with torch.no_grad():
            logits = model(
                torch.tensor([vocab.encode(context_text, max_len)], dtype=torch.long),
                torch.tensor([vocab.encode(candidate_text, max_len)], dtype=torch.long),
                torch.tensor([numeric_features], dtype=torch.float32),
            )
            prob = float(torch.sigmoid(logits).item())

        # 让神经网络分数保持在与规则分数相近的量级，便于前端兼容展示
        return round(prob * 5.0, 4)
    except Exception:
        return None


def rank_candidates(
    candidates: List[CandidateFood],
    intent: ParsedIntent,
    recent_categories: List[str],
    memory_profile: Optional[dict[str, Any]] = None,
    recent_food_names: Optional[List[str]] = None,
    recent_rejected_food_ids: Optional[List[int]] = None,
) -> List[ScoredCandidateFood]:
    scored = []

    for food in candidates:
        cross_score = None
        if settings.cross_encoder_mode.lower() in {"on", "cross", "hybrid"}:
            cross_score = score_candidate_with_intent(food, intent, recent_categories)
        neural_score = neural_score_candidate(food, intent, recent_categories)
        rule_score = score_candidate(food, intent, recent_categories)
        long_term_preference_score, long_term_penalty_score = _long_term_scores(
            food,
            intent,
            recent_categories,
            memory_profile,
        )
        recent_penalty_score = _recent_penalty(
            food,
            recent_categories,
            recent_food_names=recent_food_names,
            recent_rejected_food_ids=recent_rejected_food_ids,
        )
        diversity_bonus_score = _diversity_bonus(
            food,
            intent,
            recent_categories,
            recent_food_names=recent_food_names,
        )
        fun_factor_score = _fun_factor_score(food, intent, recent_categories)
        s = neural_score if neural_score is not None else rule_score
        s += (
            long_term_preference_score
            + long_term_penalty_score
            + recent_penalty_score
            + diversity_bonus_score
            + fun_factor_score
        )
        cross_bonus = None
        if cross_score is not None:
            cross_bonus = round(cross_score * float(settings.cross_encoder_weight), 4)
            s += cross_bonus
        scored.append(
            ScoredCandidateFood(
                **food.model_dump(),
                score=round(s, 4),
                rule_score=rule_score,
                neural_score=neural_score,
                long_term_preference_score=long_term_preference_score,
                long_term_penalty_score=long_term_penalty_score,
                recent_penalty_score=recent_penalty_score,
                diversity_bonus_score=diversity_bonus_score,
                fun_factor_score=fun_factor_score,
                cross_encoder_score=cross_score,
                cross_encoder_bonus=cross_bonus,
            )
        )

    scored.sort(key=lambda x: x.score, reverse=True)
    return scored
