import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from sqlalchemy import select

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.schemas import CandidateFood, ParsedIntent
from db.models import FoodItem, MealHistory, RecommendationLog
from training.dataset import (
    RankerSample,
    build_candidate_text,
    build_context_text,
    build_numeric_features,
)


def _load_recent_categories(db, user_id: int, created_at, limit: int = 5) -> list[str]:
    stmt = (
        select(MealHistory.extra_json)
        .where(MealHistory.user_id == user_id)
        .where(MealHistory.meal_datetime < created_at)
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
        except Exception:
            continue
        category = data.get("category")
        if category:
            categories.append(str(category))
    return categories


def _food_to_candidate(food: FoodItem) -> CandidateFood:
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
    )


def _candidate_from_payload(item: dict) -> Optional[CandidateFood]:
    try:
        return CandidateFood.model_validate(item)
    except Exception:
        return None


def _parse_candidates_snapshot(raw_json: Optional[str]) -> list[CandidateFood]:
    if not raw_json:
        return []

    try:
        payload = json.loads(raw_json)
    except Exception:
        return []

    if not isinstance(payload, list):
        return []

    candidates = []
    seen_food_ids = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        candidate = _candidate_from_payload(item)
        if candidate is None or candidate.food_id in seen_food_ids:
            continue
        seen_food_ids.add(candidate.food_id)
        candidates.append(candidate)
    return candidates


def _build_sample(
    *,
    intent: ParsedIntent,
    recent_categories: list[str],
    user_text: str,
    candidate: CandidateFood,
    label: float,
    group_id: str,
    source: str,
) -> RankerSample:
    return RankerSample(
        context_text=build_context_text(intent, recent_categories, user_text),
        candidate_text=build_candidate_text(candidate),
        numeric_features=build_numeric_features(candidate, intent, recent_categories),
        label=float(label),
        group_id=group_id,
        source=source,
    )


def _parse_intent(log: RecommendationLog) -> Optional[ParsedIntent]:
    try:
        intent_payload = json.loads(log.parsed_intent_json or "{}")
        return ParsedIntent.model_validate(intent_payload)
    except Exception:
        return None


def _session_key(log: RecommendationLog) -> tuple[int, str]:
    return int(log.user_id), str(log.request_text).strip()


def _build_direct_samples(rows, db) -> list[RankerSample]:
    samples = []
    for log, food in rows:
        if log.accepted not in [0, 1]:
            continue

        intent = _parse_intent(log)
        if intent is None:
            continue

        candidate = _food_to_candidate(food)
        recent_categories = _load_recent_categories(db, log.user_id, log.created_at)
        group_id = f"log-{log.id}"
        samples.append(
            _build_sample(
                intent=intent,
                recent_categories=recent_categories,
                user_text=log.request_text,
                candidate=candidate,
                label=float(log.accepted),
                group_id=group_id,
                source="direct_feedback",
            )
        )
    return samples


def _build_snapshot_samples(rows, db, top_k: int = 5) -> list[RankerSample]:
    samples = []
    for log, food in rows:
        if log.accepted != 1:
            continue

        intent = _parse_intent(log)
        if intent is None:
            continue

        snapshot_candidates = _parse_candidates_snapshot(log.candidates_json)[:top_k]
        if len(snapshot_candidates) <= 1:
            continue

        recent_categories = _load_recent_categories(db, log.user_id, log.created_at)
        group_id = f"snapshot-{log.id}"
        accepted_food_id = int(food.id)
        seen_ids = set()

        positive_candidate = _food_to_candidate(food)
        samples.append(
            _build_sample(
                intent=intent,
                recent_categories=recent_categories,
                user_text=log.request_text,
                candidate=positive_candidate,
                label=1.0,
                group_id=group_id,
                source="accepted_snapshot_positive",
            )
        )
        seen_ids.add(accepted_food_id)

        for candidate in snapshot_candidates:
            if candidate.food_id in seen_ids:
                continue
            seen_ids.add(candidate.food_id)
            samples.append(
                _build_sample(
                    intent=intent,
                    recent_categories=recent_categories,
                    user_text=log.request_text,
                    candidate=candidate,
                    label=0.0,
                    group_id=group_id,
                    source="accepted_snapshot_negative",
                )
            )
    return samples


def _build_pairwise_session_samples(rows, db) -> list[RankerSample]:
    samples = []
    session_rows: dict[tuple[int, str], list[tuple[RecommendationLog, FoodItem]]] = {}
    for log, food in rows:
        if log.accepted not in [0, 1]:
            continue
        session_rows.setdefault(_session_key(log), []).append((log, food))

    for session_key, items in session_rows.items():
        ordered = sorted(items, key=lambda item: item[0].created_at)
        accepted_items = [pair for pair in ordered if pair[0].accepted == 1]
        if not accepted_items:
            continue

        final_log, final_food = accepted_items[-1]
        intent = _parse_intent(final_log)
        if intent is None:
            continue

        recent_categories = _load_recent_categories(db, final_log.user_id, final_log.created_at)
        group_id = f"session-{final_log.user_id}-{final_log.id}"

        accepted_candidate = _food_to_candidate(final_food)
        samples.append(
            _build_sample(
                intent=intent,
                recent_categories=recent_categories,
                user_text=final_log.request_text,
                candidate=accepted_candidate,
                label=1.0,
                group_id=group_id,
                source="session_accept_positive",
            )
        )

        seen_negative_food_ids = set()
        for log, food in ordered:
            if log.created_at >= final_log.created_at:
                continue
            if log.accepted != 0:
                continue
            negative_candidate = _food_to_candidate(food)
            if negative_candidate.food_id in seen_negative_food_ids:
                continue
            seen_negative_food_ids.add(negative_candidate.food_id)
            samples.append(
                _build_sample(
                    intent=intent,
                    recent_categories=recent_categories,
                    user_text=final_log.request_text,
                    candidate=negative_candidate,
                    label=0.0,
                    group_id=group_id,
                    source="session_rejected_negative",
                )
            )
    return samples


def _dedupe_samples(samples: list[RankerSample]) -> list[RankerSample]:
    deduped = []
    seen = set()
    for sample in samples:
        key = (
            sample.group_id,
            sample.label,
            sample.context_text,
            sample.candidate_text,
            tuple(round(x, 6) for x in sample.numeric_features),
            sample.source,
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(sample)
    return deduped


def load_builtin_training_samples(
    data_path: str = "data/training/sample_ranker_scenarios.json",
) -> list[RankerSample]:
    path = Path(data_path)
    if not path.exists():
        return []

    try:
        scenarios = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return []

    samples = []
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            continue
        try:
            intent = ParsedIntent.model_validate(scenario.get("intent") or {})
        except Exception:
            continue

        user_text = str(scenario.get("user_text") or intent.comment or "")
        recent_categories = [str(item) for item in scenario.get("recent_categories") or []]
        group_id = f"builtin-{scenario.get('scenario_id') or len(samples)}"
        for item in scenario.get("candidates") or []:
            if not isinstance(item, dict):
                continue
            label = float(item.get("label", 0.0))
            candidate_payload = {key: value for key, value in item.items() if key != "label"}
            try:
                candidate = CandidateFood.model_validate(candidate_payload)
            except Exception:
                continue
            samples.append(
                _build_sample(
                    intent=intent,
                    recent_categories=recent_categories,
                    user_text=user_text,
                    candidate=candidate,
                    label=label,
                    group_id=group_id,
                    source="builtin_training_dataset",
                )
            )
    return samples


def build_ranker_samples() -> list[RankerSample]:
    builtin_samples = load_builtin_training_samples()
    try:
        from db.session import SessionLocal
    except Exception:
        return _dedupe_samples(builtin_samples)

    db = SessionLocal()
    try:
        stmt = (
            select(RecommendationLog, FoodItem)
            .join(FoodItem, RecommendationLog.top1_food_id == FoodItem.id)
            .where(RecommendationLog.top1_food_id.is_not(None))
            .where(RecommendationLog.accepted.is_not(None))
            .order_by(RecommendationLog.created_at.asc())
        )
        rows = db.execute(stmt).all()
        samples = []
        samples.extend(_build_direct_samples(rows, db))
        samples.extend(_build_snapshot_samples(rows, db))
        samples.extend(_build_pairwise_session_samples(rows, db))
        samples.extend(builtin_samples)
        return _dedupe_samples(samples)
    except Exception:
        return _dedupe_samples(builtin_samples)
    finally:
        db.close()


def export_samples(output_path: str = "training/artifacts/ranker_samples.json") -> int:
    samples = build_ranker_samples()
    payload = [asdict(sample) for sample in samples]
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(samples)


if __name__ == "__main__":
    total = export_samples()
    print(f"exported {total} ranker samples")
