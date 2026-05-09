import json
import urllib.error
from collections import Counter
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.services.llm_client import call_ollama_json
from db.models import FoodItem, LongTermMemory, MealHistory, RecommendationLog, UserProfile


class LLMMemoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    memory_type: str = Field(description="只能是 taste_profile / behavior_pattern / decision_feedback 之一")
    summary_text: str = Field(description="面向用户展示的一句话长期记忆摘要，20 到 80 个中文字符")
    memory_json: dict[str, Any] = Field(default_factory=dict, description="结构化偏好、约束或行为模式")
    confidence_score: float = Field(default=0.5, description="0 到 1 之间的置信度")


class LLMMemoryOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    memories: list[LLMMemoryItem] = Field(description="必须包含三类长期记忆")


def _safe_json_loads(value: Optional[str]) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except Exception:
        return None


def _safe_json_load_list(value: Optional[str]) -> list[str]:
    payload = _safe_json_loads(value)
    if isinstance(payload, list):
        return [str(x).strip() for x in payload if str(x).strip()]
    return []


def _percentile(values: list[float], ratio: float) -> Optional[float]:
    if not values:
        return None

    ordered = sorted(float(x) for x in values)
    index = int(round((len(ordered) - 1) * ratio))
    index = max(0, min(index, len(ordered) - 1))
    return float(ordered[index])


def _parse_intent_payload(raw_json: Optional[str]) -> dict[str, Any]:
    payload = _safe_json_loads(raw_json)
    if isinstance(payload, dict):
        return payload
    return {}


def _parse_style_tags(raw_json: Optional[str]) -> list[str]:
    payload = _safe_json_loads(raw_json)
    if isinstance(payload, list):
        return [str(x).strip() for x in payload if str(x).strip()]
    return []


def _extract_recent_categories(rows: list[MealHistory]) -> list[str]:
    categories = []
    for row in rows:
        payload = _safe_json_loads(row.extra_json)
        if isinstance(payload, dict) and payload.get("category"):
            categories.append(str(payload["category"]))
    return categories


def _build_taste_memory(user: UserProfile, histories: list[MealHistory]) -> dict[str, Any]:
    category_counter = Counter(_extract_recent_categories(histories))
    preferred_tags = _safe_json_load_list(user.preferred_tags_json)
    disliked_tags = _safe_json_load_list(user.disliked_tags_json)

    top_categories = [name for name, _ in category_counter.most_common(3)]
    summary_parts = []
    if top_categories:
        summary_parts.append(f"最近常吃 {', '.join(top_categories)}")
    if preferred_tags:
        summary_parts.append(f"偏好 {', '.join(preferred_tags)}")
    if disliked_tags:
        summary_parts.append(f"少推 {', '.join(disliked_tags)}")

    summary = "；".join(summary_parts) if summary_parts else "历史数据还不够，暂时看不出口味偏向。"
    return {
        "summary_text": summary,
        "memory_json": {
            "top_categories": top_categories,
            "preferred_tags": preferred_tags,
            "disliked_tags": disliked_tags,
        },
        "confidence_score": min(0.95, 0.35 + len(histories) * 0.03),
    }


def _build_behavior_memory(histories: list[MealHistory]) -> dict[str, Any]:
    meal_type_counter = Counter([str(item.meal_type) for item in histories if item.meal_type])
    accepted_count = sum(1 for item in histories if int(item.accepted or 0) == 1)
    summary_parts = []

    if meal_type_counter:
        frequent_meal_types = [name for name, _ in meal_type_counter.most_common(2)]
        summary_parts.append(f"主要记录集中在 {', '.join(frequent_meal_types)}")
    summary_parts.append(f"累计确认吃下 {accepted_count} 顿")

    return {
        "summary_text": "；".join(summary_parts),
        "memory_json": {
            "meal_type_distribution": dict(meal_type_counter),
            "accepted_count": accepted_count,
        },
        "confidence_score": min(0.9, 0.3 + len(histories) * 0.025),
    }


def _build_decision_memory(logs: list[RecommendationLog]) -> dict[str, Any]:
    accepted = sum(1 for item in logs if item.accepted == 1)
    rejected = sum(1 for item in logs if item.accepted == 0)
    personas = Counter([str(item.persona) for item in logs if item.persona])
    top_personas = [name for name, _ in personas.most_common(2)]

    summary = (
        f"历史推荐中接受 {accepted} 次、拒绝 {rejected} 次"
        f"{'；最常使用人格是 ' + ', '.join(top_personas) if top_personas else ''}"
    )
    return {
        "summary_text": summary,
        "memory_json": {
            "accepted_count": accepted,
            "rejected_count": rejected,
            "top_personas": top_personas,
        },
        "confidence_score": min(0.9, 0.25 + len(logs) * 0.03),
    }


def _compact_dict(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if value not in (None, [], {}, "")}


def _history_snapshot(histories: list[MealHistory], limit: int = 30) -> list[dict[str, Any]]:
    rows = []
    for item in histories[:limit]:
        extra = _safe_json_loads(item.extra_json)
        extra = extra if isinstance(extra, dict) else {}
        rows.append(_compact_dict({
            "meal_type": item.meal_type,
            "price": float(item.price) if item.price is not None else None,
            "rating": item.rating,
            "accepted": item.accepted,
            "mood_tag": item.mood_tag,
            "category": extra.get("category"),
            "food_name": extra.get("food_name"),
        }))
    return rows


def _log_snapshot(logs: list[RecommendationLog], limit: int = 30) -> list[dict[str, Any]]:
    rows = []
    for item in logs[:limit]:
        intent_payload = _parse_intent_payload(item.parsed_intent_json)
        evidence_payload = _safe_json_loads(item.evidence_json)
        evidence_payload = evidence_payload if isinstance(evidence_payload, dict) else {}
        rows.append(_compact_dict({
            "request_text": item.request_text,
            "intent": _compact_dict({
                "meal_time": intent_payload.get("meal_time"),
                "budget_max": intent_payload.get("budget_max"),
                "prefer_tags": intent_payload.get("prefer_tags"),
                "avoid_tags": intent_payload.get("avoid_tags"),
                "emotion": intent_payload.get("emotion"),
            }),
            "persona": item.persona,
            "accepted": item.accepted,
            "feedback_rating": item.feedback_rating,
            "negative_feedback": evidence_payload.get("negative_feedback"),
        }))
    return rows


def _build_memory_prompt(
    user: UserProfile,
    histories: list[MealHistory],
    logs: list[RecommendationLog],
    fallback_payloads: dict[str, dict[str, Any]],
) -> str:
    schema_str = json.dumps(LLMMemoryOutput.model_json_schema(), ensure_ascii=False, indent=2)
    input_payload = {
        "user_profile": {
            "nickname": user.nickname,
            "budget_min": float(user.budget_min or 0),
            "budget_max": float(user.budget_max or 0),
            "preferred_tags": _safe_json_load_list(user.preferred_tags_json),
            "disliked_tags": _safe_json_load_list(user.disliked_tags_json),
            "taboo_tags": _safe_json_load_list(user.taboo_tags_json),
            "default_persona": user.default_persona,
        },
        "recent_meal_histories": _history_snapshot(histories),
        "recent_recommendation_logs": _log_snapshot(logs),
        "rule_based_baseline": fallback_payloads,
    }

    return f"""
你是一个吃饭推荐系统的长期记忆总结器。
请只基于输入数据，总结用户的长期口味、行为模式和推荐反馈。
输出必须严格符合 JSON Schema，不要输出 markdown，不要输出代码块，不要编造输入中没有的事实。

JSON Schema:
{schema_str}

要求：
1. memories 必须包含且只包含 taste_profile、behavior_pattern、decision_feedback 三类。
2. summary_text 要自然、具体、短，适合展示在页面上。
3. memory_json 要保留可用于排序的结构化信息，例如 preferred_tags、avoid_categories、price_soft_cap、emotion_tag_preferences、top_personas。
4. 如果数据不足，要明确写“数据还不够”，confidence_score 应偏低。
5. confidence_score 必须在 0 到 1 之间。

输入数据：
{json.dumps(input_payload, ensure_ascii=False, indent=2)}
""".strip()


def _normalize_llm_memory_payloads(
    llm_output: LLMMemoryOutput,
    fallback_payloads: dict[str, dict[str, Any]],
) -> list[tuple[str, dict[str, Any]]]:
    allowed_types = ["taste_profile", "behavior_pattern", "decision_feedback"]
    by_type = {item.memory_type: item for item in llm_output.memories}
    normalized = []

    for memory_type in allowed_types:
        fallback = fallback_payloads[memory_type]
        item = by_type.get(memory_type)
        if item is None:
            normalized.append((memory_type, fallback))
            continue

        summary_text = item.summary_text.strip() or fallback["summary_text"]
        memory_json = item.memory_json if isinstance(item.memory_json, dict) else fallback["memory_json"]
        confidence_score = max(0.0, min(1.0, float(item.confidence_score)))
        normalized.append((memory_type, {
            "summary_text": summary_text[:300],
            "memory_json": memory_json,
            "confidence_score": confidence_score,
        }))

    return normalized


def _build_llm_memory_payloads(
    user: UserProfile,
    histories: list[MealHistory],
    logs: list[RecommendationLog],
    fallback_payloads: dict[str, dict[str, Any]],
) -> list[tuple[str, dict[str, Any]]]:
    prompt = _build_memory_prompt(user, histories, logs, fallback_payloads)
    output = call_ollama_json(prompt, LLMMemoryOutput, temperature=0.2)
    return _normalize_llm_memory_payloads(output, fallback_payloads)


def build_long_term_ranking_profile(db: Session, user_id: int) -> dict[str, Any]:
    user = db.get(UserProfile, user_id)
    if user is None:
        return {
            "hard_constraints": {},
            "soft_preferences": {},
            "confidence_score": 0.0,
        }

    preferred_tags = _safe_json_load_list(user.preferred_tags_json)
    disliked_tags = _safe_json_load_list(user.disliked_tags_json)

    history_rows = db.execute(
        select(MealHistory, FoodItem)
        .join(FoodItem, MealHistory.food_id == FoodItem.id)
        .where(MealHistory.user_id == user_id)
        .where(MealHistory.accepted == 1)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(100)
    ).all()

    log_rows = db.execute(
        select(RecommendationLog, FoodItem)
        .join(FoodItem, RecommendationLog.top1_food_id == FoodItem.id)
        .where(RecommendationLog.user_id == user_id)
        .where(RecommendationLog.accepted == 1)
        .order_by(RecommendationLog.created_at.desc())
        .limit(100)
    ).all()

    accepted_prices = [float(meal.price) for meal, _ in history_rows]
    category_counter = Counter([str(food.category) for _, food in history_rows if food.category])
    tag_counter = Counter()
    night_total = 0
    night_spicy = 0
    overtime_total = 0
    overtime_hot = 0
    emotion_tag_counters: dict[str, Counter[str]] = {}

    for meal, food in history_rows:
        tags = _parse_style_tags(food.style_tags_json)
        tag_counter.update(tags)
        if str(meal.meal_type) == "night":
            night_total += 1
            if int(food.spicy_level or 0) >= 3:
                night_spicy += 1

    for log, food in log_rows:
        intent_payload = _parse_intent_payload(log.parsed_intent_json)
        emotion = str(intent_payload.get("emotion") or "").strip()
        if not emotion:
            continue

        tags = _parse_style_tags(food.style_tags_json)
        emotion_counter = emotion_tag_counters.setdefault(emotion, Counter())
        emotion_counter.update(tags)

        if emotion == "overtime":
            overtime_total += 1
            if int(food.is_hot_food or 0) == 1:
                overtime_hot += 1

    top_categories = [name for name, _ in category_counter.most_common(3)]
    learned_preferred_tags = [name for name, _ in tag_counter.most_common(5)]
    category_fatigue = [name for name, count in category_counter.most_common(2) if count >= 3]
    emotion_tag_preferences = {
        emotion: [name for name, _ in counter.most_common(3)]
        for emotion, counter in emotion_tag_counters.items()
        if counter
    }

    price_soft_cap = _percentile(accepted_prices, 0.75)
    night_spicy_ratio = (night_spicy / night_total) if night_total else 0.0
    prefers_hot_when_overtime = overtime_total >= 2 and (overtime_hot / max(1, overtime_total)) >= 0.6

    hard_constraints = {
        "avoid_categories": disliked_tags,
        "price_soft_cap": round(price_soft_cap, 2) if price_soft_cap is not None else None,
        "night_spicy_avoidance": night_total >= 2 and night_spicy_ratio <= 0.35,
        "category_fatigue": category_fatigue,
    }
    soft_preferences = {
        "preferred_tags": list(dict.fromkeys(preferred_tags + learned_preferred_tags)),
        "top_categories": top_categories,
        "emotion_tag_preferences": emotion_tag_preferences,
        "prefers_hot_when_overtime": prefers_hot_when_overtime,
    }

    signal_count = (
        len(history_rows)
        + len(log_rows)
        + len(preferred_tags)
        + len(disliked_tags)
    )

    return {
        "hard_constraints": hard_constraints,
        "soft_preferences": soft_preferences,
        "confidence_score": min(0.95, 0.2 + signal_count * 0.02),
    }


def rebuild_user_memories(db: Session, user_id: int) -> int:
    user = db.get(UserProfile, user_id)
    if user is None:
        return 0

    histories = db.scalars(
        select(MealHistory)
        .where(MealHistory.user_id == user_id)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(100)
    ).all()
    logs = db.scalars(
        select(RecommendationLog)
        .where(RecommendationLog.user_id == user_id)
        .order_by(RecommendationLog.created_at.desc())
        .limit(100)
    ).all()

    fallback_payloads = {
        "taste_profile": _build_taste_memory(user, histories),
        "behavior_pattern": _build_behavior_memory(histories),
        "decision_feedback": _build_decision_memory(logs),
    }

    try:
        memory_payloads = _build_llm_memory_payloads(user, histories, logs, fallback_payloads)
    except (ValidationError, KeyError, ValueError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        memory_payloads = list(fallback_payloads.items())

    db.execute(delete(LongTermMemory).where(LongTermMemory.user_id == user_id))

    created = 0
    for memory_type, payload in memory_payloads:
        db.add(
            LongTermMemory(
                user_id=user_id,
                memory_type=memory_type,
                summary_text=payload["summary_text"],
                memory_json=json.dumps(payload["memory_json"], ensure_ascii=False),
                confidence_score=float(payload["confidence_score"]),
            )
        )
        created += 1

    db.commit()
    return created


def get_user_memories(db: Session, user_id: int) -> list[LongTermMemory]:
    return db.scalars(
        select(LongTermMemory)
        .where(LongTermMemory.user_id == user_id)
        .order_by(LongTermMemory.updated_at.desc(), LongTermMemory.id.desc())
    ).all()
