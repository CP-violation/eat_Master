from datetime import datetime
from typing import Union

from sqlalchemy import BigInteger, DateTime, DECIMAL, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


class UserProfile(Base):
    __tablename__ = "user_profile"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    nickname: Mapped[str] = mapped_column(String(100), nullable=False)

    budget_min: Mapped[float] = mapped_column(DECIMAL(8, 2), default=0)
    budget_max: Mapped[float] = mapped_column(DECIMAL(8, 2), default=50)

    default_persona: Mapped[str] = mapped_column(String(50), default="毒舌室友")

    preferred_tags_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)
    disliked_tags_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)
    taboo_tags_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)


class FoodItem(Base):
    __tablename__ = "food_item"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    food_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)

    category: Mapped[str] = mapped_column(String(50), nullable=False)
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False)

    price: Mapped[float] = mapped_column(DECIMAL(8, 2), nullable=False)

    spicy_level: Mapped[int] = mapped_column(Integer, default=0)
    healthy_level: Mapped[int] = mapped_column(Integer, default=0)
    is_hot_food: Mapped[int] = mapped_column(Integer, default=1)
    is_available: Mapped[int] = mapped_column(Integer, default=1)

    style_tags_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)
    description: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)


class FoodEmbedding(Base):
    __tablename__ = "food_embedding"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    food_id: Mapped[int] = mapped_column(ForeignKey("food_item.id"), nullable=False, unique=True)
    model_name: Mapped[str] = mapped_column(String(150), nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    vector_json: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)


class RecommendationLog(Base):
    __tablename__ = "recommendation_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(ForeignKey("user_profile.id"), nullable=False)
    request_text: Mapped[str] = mapped_column(Text, nullable=False)

    parsed_intent_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)
    top1_food_id: Mapped[Union[int, None]] = mapped_column(ForeignKey("food_item.id"), nullable=True)

    candidates_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)

    persona: Mapped[str] = mapped_column(String(50), nullable=False)
    accepted: Mapped[Union[int, None]] = mapped_column(Integer, nullable=True)
    feedback_rating: Mapped[Union[int, None]] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)

class MealHistory(Base):
    __tablename__ = "meal_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(ForeignKey("user_profile.id"), nullable=False)
    food_id: Mapped[int] = mapped_column(ForeignKey("food_item.id"), nullable=False)

    meal_datetime: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False)
    price: Mapped[float] = mapped_column(DECIMAL(8, 2), nullable=False)

    rating: Mapped[Union[int, None]] = mapped_column(Integer, nullable=True)
    accepted: Mapped[int] = mapped_column(Integer, default=1)

    mood_tag: Mapped[Union[str, None]] = mapped_column(String(50), nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), default="manual")
    extra_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)

class LongTermMemory(Base):
    __tablename__ = "long_term_memory"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(ForeignKey("user_profile.id"), nullable=False)
    memory_type: Mapped[str] = mapped_column(String(50), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    memory_json: Mapped[Union[str, None]] = mapped_column(Text, nullable=True)

    confidence_score: Mapped[float] = mapped_column(DECIMAL(5, 4), default=0.5)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)
