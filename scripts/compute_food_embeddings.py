import json
import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.services.embedding_service import (
    dumps_vector,
    encode_text,
    get_embedding_backend_name,
)
from db.models import FoodEmbedding, FoodItem
from db.session import SessionLocal


def build_food_source_text(food: FoodItem) -> str:
    tags = []
    if food.style_tags_json:
        try:
            payload = json.loads(food.style_tags_json)
            if isinstance(payload, list):
                tags = [str(x) for x in payload]
        except Exception:
            tags = []

    return " ; ".join(
        [
            f"菜名 {food.name}",
            f"类别 {food.category}",
            f"餐别 {food.meal_type}",
            f"标签 {' '.join(tags) if tags else 'none'}",
            f"描述 {food.description or ''}",
        ]
    )


def compute_food_embeddings() -> int:
    db = SessionLocal()
    try:
        foods = db.query(FoodItem).all()
        backend_name = get_embedding_backend_name()
        updated = 0

        for food in foods:
            source_text = build_food_source_text(food)
            vector = encode_text(source_text)
            row = db.query(FoodEmbedding).filter(FoodEmbedding.food_id == food.id).first()

            if row is None:
                row = FoodEmbedding(food_id=food.id)
                db.add(row)

            row.model_name = backend_name
            row.source_text = source_text
            row.vector_json = dumps_vector(vector)
            updated += 1

        db.commit()
        return updated
    finally:
        db.close()


if __name__ == "__main__":
    total = compute_food_embeddings()
    print(f"computed embeddings for {total} foods using {get_embedding_backend_name()}")
