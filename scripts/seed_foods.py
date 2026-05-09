import json
import os
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from db.models import FoodItem
from db.session import SessionLocal


DEFAULT_DATA_PATH = Path(PROJECT_ROOT) / "data" / "seed_foods.json"


def load_food_payloads(data_path: Optional[str] = None) -> list[dict]:
    target = Path(data_path) if data_path else DEFAULT_DATA_PATH
    if not target.exists():
        raise FileNotFoundError(f"seed data not found: {target}")

    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("seed_foods.json must be a JSON array")
    return payload


def seed_foods(data_path: Optional[str] = None) -> int:
    items = load_food_payloads(data_path)

    db = SessionLocal()
    inserted = 0
    updated = 0
    try:
        for item in items:
            food_code = str(item["food_code"]).strip()
            existing = db.query(FoodItem).filter(FoodItem.food_code == food_code).first()

            if existing is None:
                existing = FoodItem(food_code=food_code)
                db.add(existing)
                inserted += 1
            else:
                updated += 1

            existing.name = str(item["name"]).strip()
            existing.category = str(item["category"]).strip()
            existing.meal_type = str(item["meal_type"]).strip()
            existing.price = float(item["price"])
            existing.spicy_level = int(item.get("spicy_level", 0))
            existing.healthy_level = int(item.get("healthy_level", 0))
            existing.is_hot_food = int(item.get("is_hot_food", 1))
            existing.is_available = int(item.get("is_available", 1))
            existing.style_tags_json = json.dumps(item.get("style_tags", []), ensure_ascii=False)
            existing.description = str(item.get("description", "")).strip() or None

        db.commit()
        return inserted + updated
    finally:
        db.close()


if __name__ == "__main__":
    total = seed_foods()
    print(f"seeded/updated {total} food items")
