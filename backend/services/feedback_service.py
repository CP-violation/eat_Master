import json
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import RecommendationLog, MealHistory, UserProfile


MAX_MOOD_TAG_LENGTH = 20


def _normalize_mood_tag(mood_tag: Optional[str]) -> Optional[str]:
    if mood_tag is None:
        return None

    if isinstance(mood_tag, list):
        text = " ".join(str(item).strip() for item in mood_tag if str(item).strip())
    else:
        text = str(mood_tag).strip()

    parts = text.split(maxsplit=1)
    if len(parts) == 2 and not parts[0].isalnum():
        text = parts[1].strip()

    if not text:
        return None

    return text[:MAX_MOOD_TAG_LENGTH]


def mark_recommendation_accepted(
    db: Session,
    log_id: int,
    user_id: int,
    food_id: int,
    meal_type: str,
    price: float,
    category: str,
    food_name: str,
    mood_tag: Optional[str] = None,
):
    log = db.get(RecommendationLog, log_id)
    if log:
        log.accepted = 1
        log.feedback_rating = 5

    history = MealHistory(
        user_id=user_id,
        food_id=food_id,
        meal_datetime=datetime.now(),
        meal_type=meal_type,
        price=price,
        rating=5,
        accepted=1,
        mood_tag=_normalize_mood_tag(mood_tag),
        source_type="recommendation",
        extra_json=json.dumps(
            {
                "category": category,
                "food_name": food_name,
            },
            ensure_ascii=False,
        ),
        created_at=datetime.now(),
    )
    db.add(history)
    db.commit()


def mark_recommendation_rejected(
    db: Session,
    log_id: int,
    feedback_rating: int = 1,
    feedback_reason: Optional[str] = None,
    feedback_tags: Optional[list[str]] = None,
):
    log = db.get(RecommendationLog, log_id)
    if log:
        log.accepted = 0
        log.feedback_rating = feedback_rating
        if feedback_reason or feedback_tags:
            try:
                evidence_payload = json.loads(log.evidence_json or "{}")
                if not isinstance(evidence_payload, dict):
                    evidence_payload = {"raw_evidence": evidence_payload}
            except Exception:
                evidence_payload = {}

            evidence_payload["negative_feedback"] = {
                "reason": feedback_reason,
                "tags": feedback_tags or [],
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
            log.evidence_json = json.dumps(evidence_payload, ensure_ascii=False)
        db.commit()


def add_disliked_category(
    db: Session,
    user_id: int,
    category: str,
):
    user = db.get(UserProfile, user_id)
    if not user:
        return

    current = []
    if user.disliked_tags_json:
        try:
            current = json.loads(user.disliked_tags_json)
        except Exception:
            current = []

    if category not in current:
        current.append(category)

    user.disliked_tags_json = json.dumps(current, ensure_ascii=False)
    db.commit()


def add_disliked_tags(
    db: Session,
    user_id: int,
    tags: list[str],
):
    user = db.get(UserProfile, user_id)
    if not user:
        return

    current = []
    if user.disliked_tags_json:
        try:
            current = json.loads(user.disliked_tags_json)
        except Exception:
            current = []

    for tag in tags:
        text = str(tag).strip()
        if text and text not in current:
            current.append(text)

    user.disliked_tags_json = json.dumps(current, ensure_ascii=False)
    db.commit()
