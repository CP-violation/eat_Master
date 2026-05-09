import json
import random
from typing import List, Optional

from sqlalchemy import select, or_
from sqlalchemy.orm import Session

from db.models import MealHistory, RecommendationLog, UserProfile
from backend.schemas import RecommendationResult
from backend.services.intent_parser import parse_intent
from backend.services.memory_manager import build_long_term_ranking_profile
from backend.services.retriever import retrieve_candidates
from backend.services.ranker import rank_candidates
from backend.services.explainer import (
    FATE_STYLE_NAMES,
    build_evidence,
    generate_explanation,
    generate_fate_explanation,
)


def _pick_fate_candidate(ranked: List, top_k: int = 5) -> tuple:
    pool = ranked[: max(1, min(top_k, len(ranked)))]
    best_item = pool[0]
    best_fate_score = float("-inf")

    for index, item in enumerate(pool):
        # 越靠前越容易被命运选中，但仍允许前几名内发生“命运偏航”
        perturbation = random.uniform(-1.0, 1.0)
        rank_bias = max(0.0, 0.6 - index * 0.12)
        fate_score = float(item.score) + perturbation + rank_bias
        if fate_score > best_fate_score:
            best_fate_score = fate_score
            best_item = item

    return best_item, pool


MEAL_TIME_LABELS = {
    "breakfast": "早餐",
    "lunch": "午餐",
    "dinner": "晚餐",
    "night": "夜宵",
}

def _build_fate_explanation(
    top_food,
    intent,
    evidence,
    ranked_pool: List,
    recent_categories: List[str],
    reject_streak: int = 0,
) -> tuple[str, str]:
    explanation, source, style_id = generate_fate_explanation(
        food_name=top_food.food_name,
        food_category=top_food.category,
        intent=intent,
        recent_categories=recent_categories,
        reject_streak=reject_streak,
    )

    meal_label = MEAL_TIME_LABELS.get(intent.meal_time or "", intent.meal_time or "当前餐别")
    pool_names = "、".join(item.food_name for item in ranked_pool[:3])
    style_name = FATE_STYLE_NAMES.get(style_id, style_id)
    source_name = "LLM" if source == "llm" else "兜底台词库"
    decision_note = (
        f"随机模式已启动：先按{meal_label}筛选和排序，再在前列候选 {pool_names} 中加入命运扰动，"
        f"最后选中了 {top_food.food_name}。本次摆烂腔调：{style_name}（{source_name}）。"
    )
    return explanation, decision_note


def _build_mood_badge(intent) -> str:
    mapping = {
        "reward": "🏆 犒劳局选手",
        "overtime": "🧯 加班灭火队员",
        "lazy": "🛋️ 沙发黏住型玩家",
        "healthy": "🥗 今日自律体验卡",
        "comfort": "🧸 需要被饭抱抱",
    }
    return mapping.get(intent.emotion or "", "🍚 普通但很饿的人类")


def _build_food_quest(top_food, intent, recent_categories: List[str]) -> str:
    if top_food.category not in recent_categories:
        return f"支线任务：吃完给「{top_food.category}」打个心理分，看看新鲜感是不是虚假宣传。"
    if intent.emotion == "reward":
        return "支线任务：吃前三口先别刷手机，让奖励感真的到账。"
    if intent.emotion == "healthy":
        return "支线任务：如果还想加餐，优先加水或水果，别让自律体验卡秒退。"
    if intent.meal_time == "night":
        return "支线任务：吃完别立刻躺平，给胃一个体面退场的机会。"
    return "支线任务：吃完点个反馈，训练饭脑，让它下次少犯傻。"


def _build_smart_summary(top_food, alternatives: List, intent, recent_categories: List[str]) -> str:
    parts = []
    if intent.budget_max is not None:
        saved = float(intent.budget_max) - float(top_food.price)
        if saved >= 0:
            parts.append(f"预算内还剩 {saved:.0f} 元机动资金")
    if top_food.category not in recent_categories:
        parts.append("避开了近期类别重复")
    if top_food.fun_factor_score is not None and float(top_food.fun_factor_score) > 0:
        parts.append(f"情绪/新鲜感加成 +{float(top_food.fun_factor_score):.2f}")
    if alternatives:
        parts.append(f"备胎首位是 {alternatives[0].food_name}")
    return "；".join(parts) or "综合预算、偏好、近期历史和饭桌玄学后，它赢了。"


def _parse_tags(food) -> List[str]:
    if not getattr(food, "style_tags_json", None):
        return []
    try:
        payload = json.loads(food.style_tags_json)
        if isinstance(payload, list):
            return [str(item).strip() for item in payload if str(item).strip()]
    except Exception:
        pass
    return []


def _diversify_top_items(ranked: List, top_n: int = 4) -> List:
    if len(ranked) <= 2:
        return ranked

    selected = [ranked[0]]
    remaining = list(ranked[1:])

    while remaining and len(selected) < min(top_n, len(ranked)):
        used_categories = {item.category for item in selected}
        used_tags = {tag for item in selected for tag in _parse_tags(item)}
        best_index = 0
        best_score = float("-inf")

        for index, item in enumerate(remaining):
            candidate_score = float(item.score)
            if item.category in used_categories:
                candidate_score -= 1.2
            else:
                candidate_score += 0.6

            tags = set(_parse_tags(item))
            overlap = len(tags & used_tags)
            candidate_score -= min(0.8, overlap * 0.18)
            if tags and not overlap:
                candidate_score += 0.25

            if candidate_score > best_score:
                best_score = candidate_score
                best_index = index

        selected.append(remaining.pop(best_index))

    return selected + remaining


def get_recent_categories(db: Session, user_id: int, limit: int = 5) -> List[str]:
    stmt = (
        select(MealHistory.extra_json)
        .where(MealHistory.user_id == user_id)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(limit)
    )

    rows = db.scalars(stmt).all()
    categories = []

    for item in rows:
        if not item:
            continue
        try:
            data = json.loads(item)
            category = data.get("category")
            if category:
                categories.append(category)
        except Exception:
            continue

    return categories


def get_recent_food_names(db: Session, user_id: int, limit: int = 8) -> List[str]:
    stmt = (
        select(MealHistory.extra_json)
        .where(MealHistory.user_id == user_id)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(limit)
    )
    rows = db.scalars(stmt).all()
    food_names = []
    for item in rows:
        if not item:
            continue
        try:
            data = json.loads(item)
        except Exception:
            continue
        food_name = data.get("food_name")
        if food_name:
            food_names.append(str(food_name))
    return food_names


def get_recent_rejected_food_ids(db: Session, user_id: int, limit: int = 8) -> List[int]:
    stmt = (
        select(RecommendationLog.top1_food_id)
        .where(RecommendationLog.user_id == user_id)
        .where(RecommendationLog.top1_food_id.is_not(None))
        .where(or_(RecommendationLog.accepted == 0, RecommendationLog.accepted.is_(None)))
        .order_by(RecommendationLog.created_at.desc())
        .limit(limit)
    )
    return [int(food_id) for food_id in db.scalars(stmt).all() if food_id is not None]


def get_recent_seen_food_ids(db: Session, user_id: int, limit: int = 5) -> List[int]:
    stmt = (
        select(RecommendationLog.top1_food_id)
        .where(RecommendationLog.user_id == user_id)
        .where(RecommendationLog.top1_food_id.is_not(None))
        .order_by(RecommendationLog.created_at.desc())
        .limit(limit)
    )
    return [int(food_id) for food_id in db.scalars(stmt).all() if food_id is not None]


def get_recent_reject_streak(db: Session, user_id: int, limit: int = 5) -> int:
    stmt = (
        select(RecommendationLog.accepted)
        .where(RecommendationLog.user_id == user_id)
        .order_by(RecommendationLog.created_at.desc())
        .limit(limit)
    )
    streak = 0
    for accepted in db.scalars(stmt).all():
        if accepted == 0:
            streak += 1
            continue
        break
    return streak


def get_user_disliked_tags(db: Session, user_id: int) -> List[str]:
    user = db.get(UserProfile, user_id)
    if not user:
        return []

    if not user.disliked_tags_json:
        return []

    try:
        data = json.loads(user.disliked_tags_json)
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception:
        pass

    return []


def merge_avoid_tags(intent_avoid_tags: List[str], disliked_tags: List[str]) -> List[str]:
    merged = list(intent_avoid_tags)

    for tag in disliked_tags:
        if tag not in merged:
            merged.append(tag)

    return merged


def recommend(
    db: Session,
    user_id: int,
    user_text: str,
    persona: str = "毒舌室友",
    exclude_food_ids: Optional[List[int]] = None,
    decision_mode: str = "normal",
    meal_time_override: Optional[str] = None,
) -> Optional[RecommendationResult]:
    # 1) 解析输入
    intent = parse_intent(user_text)
    if meal_time_override in MEAL_TIME_LABELS:
        intent.meal_time = meal_time_override
        label = MEAL_TIME_LABELS[meal_time_override]
        intent.comment = f"{intent.comment or user_text or '随机推荐'}；用户指定随机{label}"

    # 2) 读取短期记忆
    recent_categories = get_recent_categories(db, user_id=user_id, limit=5)
    recent_food_names = get_recent_food_names(db, user_id=user_id, limit=8)

    # 3) 读取用户长期“不喜欢”标签，并并入 avoid_tags
    disliked_tags = get_user_disliked_tags(db, user_id=user_id)
    intent.avoid_tags = merge_avoid_tags(intent.avoid_tags, disliked_tags)

    # 4) 候选召回
    effective_exclude_food_ids = list(exclude_food_ids or [])
    for food_id in get_recent_seen_food_ids(db, user_id=user_id, limit=3):
        if food_id not in effective_exclude_food_ids:
            effective_exclude_food_ids.append(food_id)

    candidates = retrieve_candidates(
        db,
        intent,
        limit=20,
        exclude_food_ids=effective_exclude_food_ids,
    )
    if not candidates and effective_exclude_food_ids != list(exclude_food_ids or []):
        candidates = retrieve_candidates(
            db,
            intent,
            limit=20,
            exclude_food_ids=exclude_food_ids,
        )
    if not candidates:
        return None

    # 5) 候选排序
    memory_profile = build_long_term_ranking_profile(db, user_id=user_id)
    recent_rejected_food_ids = get_recent_rejected_food_ids(db, user_id=user_id, limit=8)
    recent_reject_streak = get_recent_reject_streak(db, user_id=user_id, limit=5)
    ranked = rank_candidates(
        candidates,
        intent,
        recent_categories,
        memory_profile=memory_profile,
        recent_food_names=recent_food_names,
        recent_rejected_food_ids=recent_rejected_food_ids,
    )
    if not ranked:
        return None

    reranked = _diversify_top_items(ranked, top_n=4)

    # 6) 取 top1 和备选
    ranked_for_display = reranked
    decision_note = None
    normalized_mode = (decision_mode or "normal").strip().lower()
    if normalized_mode == "fate":
        top1, fate_pool = _pick_fate_candidate(reranked)
        alternatives = [item for item in reranked if item.food_id != top1.food_id][:3]
    else:
        top1 = reranked[0]
        alternatives = reranked[1:4]

    # 7) 生成证据和解释
    evidence = build_evidence(
        top1,
        intent,
        recent_categories,
        recent_food_names=recent_food_names,
        memory_profile=memory_profile,
    )
    if normalized_mode == "fate":
        explanation, decision_note = _build_fate_explanation(
            top1,
            intent,
            evidence,
            fate_pool,
            recent_categories=recent_categories,
            reject_streak=recent_reject_streak,
        )
    else:
        explanation = generate_explanation(
            top1,
            evidence,
            persona=persona,
            recent_categories=recent_categories,
            reject_streak=recent_reject_streak,
        )

    mood_badge = _build_mood_badge(intent)
    food_quest = _build_food_quest(top1, intent, recent_categories)
    smart_summary = _build_smart_summary(top1, alternatives, intent, recent_categories)

    # 8) 写推荐日志
    log = RecommendationLog(
        user_id=user_id,
        request_text=user_text,
        parsed_intent_json=json.dumps(intent.model_dump(), ensure_ascii=False),
        top1_food_id=top1.food_id,
        candidates_json=json.dumps([x.model_dump() for x in reranked[:10]], ensure_ascii=False),
        evidence_json=json.dumps(evidence.model_dump(), ensure_ascii=False),
        persona=persona,
        accepted=None,
        feedback_rating=None,
    )

    db.add(log)
    db.commit()
    db.refresh(log)

    return RecommendationResult(
        log_id=log.id,
        top1=top1,
        alternatives=alternatives,
        evidence=evidence,
        explanation=explanation,
        smart_summary=smart_summary,
        mood_badge=mood_badge,
        food_quest=food_quest,
        decision_mode=normalized_mode,
        decision_note=decision_note,
        parsed_intent=intent,
        recent_categories=recent_categories,
        ranked_candidates=ranked_for_display[:10],
    )
