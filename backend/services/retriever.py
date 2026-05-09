import json
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.services.embedding_service import cosine_similarity, encode_text, loads_vector
from db.models import FoodItem
from db.models import FoodEmbedding
from backend.schemas import ParsedIntent, CandidateFood


def _food_to_candidate(food: FoodItem, retrieval_score: Optional[float] = None) -> CandidateFood:
    return CandidateFood(
        food_id=food.id,
        food_name=food.name,
        category=food.category,
        meal_type=food.meal_type,
        price=float(food.price),
        is_hot_food=food.is_hot_food,
        spicy_level=int(food.spicy_level or 0),
        healthy_level=int(food.healthy_level or 0),
        style_tags_json=food.style_tags_json,
        description=food.description,
        retrieval_score=retrieval_score,
    )


def _query_text_from_intent(intent: ParsedIntent) -> str:
    parts = [
        f"餐别 {intent.meal_time or 'unknown'}",
        f"偏好 {' '.join(intent.prefer_tags) if intent.prefer_tags else 'none'}",
        f"避开 {' '.join(intent.avoid_tags) if intent.avoid_tags else 'none'}",
        f"情绪 {intent.emotion or 'none'}",
        f"备注 {intent.comment or ''}",
    ]
    if intent.budget_max is not None:
        parts.append(f"预算上限 {intent.budget_max:.0f}")
    return " ; ".join(parts)


def _embedding_rank_candidates(
    db: Session,
    foods: List[FoodItem],
    intent: ParsedIntent,
    limit: int,
) -> List[CandidateFood]:
    if not foods:
        return []

    embeddings = db.scalars(
        select(FoodEmbedding).where(FoodEmbedding.food_id.in_([food.id for food in foods]))
    ).all()
    embedding_map = {item.food_id: item for item in embeddings}
    query_vector = encode_text(_query_text_from_intent(intent))

    scored = []
    for food in foods:
        row = embedding_map.get(food.id)
        if row is None:
            scored.append((0.0, food))
            continue

        food_vector = loads_vector(row.vector_json)
        similarity = cosine_similarity(query_vector, food_vector)

        # 轻量引导项，让 embedding 召回不要无视预算和餐别
        if intent.meal_time and food.meal_type == intent.meal_time:
            similarity += 0.08
        if intent.budget_max is not None and float(food.price) <= float(intent.budget_max):
            similarity += 0.05

        tags = []
        if food.style_tags_json:
            try:
                payload = json.loads(food.style_tags_json)
                if isinstance(payload, list):
                    tags = [str(x) for x in payload]
            except Exception:
                tags = []
        similarity += 0.03 * sum(1 for tag in intent.prefer_tags if tag in tags)
        similarity -= 0.05 * sum(1 for tag in intent.avoid_tags if tag in tags or tag == food.category)
        scored.append((similarity, food))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [_food_to_candidate(food, retrieval_score=round(score, 4)) for score, food in scored[:limit]]


def retrieve_candidates(
    db: Session,
    intent: ParsedIntent,
    limit: int = 20,
    exclude_food_ids: Optional[List[int]] = None,
) -> List[CandidateFood]:
    stmt = select(FoodItem).where(FoodItem.is_available == 1)

    # 1. 餐别过滤
    if intent.meal_time:
        stmt = stmt.where(FoodItem.meal_type == intent.meal_time)

    # 2. 预算过滤
    if intent.budget_max is not None:
        stmt = stmt.where(FoodItem.price <= intent.budget_max)

    # 3. 热食过滤
    if "热食" in intent.prefer_tags:
        stmt = stmt.where(FoodItem.is_hot_food == 1)

    # 4. 明确排除的类别
    category_excludes = []
    for tag in intent.avoid_tags:
        if tag in ["早餐类", "面类", "米饭类", "炒饭类", "轻食类", "麻辣类", "粉面类", "面点类", "夜宵类"]:
            category_excludes.append(tag)

    if category_excludes:
        stmt = stmt.where(FoodItem.category.notin_(category_excludes))

    # 5. 换一个时排除指定 food_id
    if exclude_food_ids:
        stmt = stmt.where(FoodItem.id.notin_(exclude_food_ids))

    candidate_pool = max(limit, settings.retrieval_candidate_pool)
    if settings.retrieval_mode.lower() in {"embedding", "hybrid"}:
        candidate_pool = max(candidate_pool, limit * 3)

    stmt = stmt.limit(candidate_pool)

    foods = db.scalars(stmt).all()

    if settings.retrieval_mode.lower() in {"embedding", "hybrid"}:
        embedded = _embedding_rank_candidates(db, foods, intent, limit)
        if embedded:
            return embedded

    foods = sorted(
        foods,
        key=lambda food: (
            str(food.category or ""),
            abs(float(food.price) - float(intent.budget_max or food.price)),
            int(food.id),
        ),
    )

    return [_food_to_candidate(food) for food in foods[:limit]]
