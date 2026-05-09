from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict


class ParsedIntent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    meal_time: Optional[str] = None
    budget_min: Optional[float] = None
    budget_max: Optional[float] = None
    prefer_tags: List[str] = Field(default_factory=list)
    avoid_tags: List[str] = Field(default_factory=list)
    emotion: Optional[str] = None
    comment: Optional[str] = None


class CandidateFood(BaseModel):
    food_id: int
    food_name: str
    category: str
    meal_type: str
    price: float
    is_hot_food: int
    spicy_level: int = 0
    healthy_level: int = 0
    style_tags_json: Optional[str] = None
    description: Optional[str] = None
    retrieval_score: Optional[float] = None


class ScoredCandidateFood(CandidateFood):
    score: float
    rule_score: Optional[float] = None
    neural_score: Optional[float] = None
    long_term_preference_score: Optional[float] = None
    long_term_penalty_score: Optional[float] = None
    recent_penalty_score: Optional[float] = None
    diversity_bonus_score: Optional[float] = None
    fun_factor_score: Optional[float] = None
    cross_encoder_score: Optional[float] = None
    cross_encoder_bonus: Optional[float] = None


class RecommendationEvidence(BaseModel):
    reasons: List[str] = Field(default_factory=list)
    intent: Optional[ParsedIntent] = None
    recent_categories: List[str] = Field(default_factory=list)
    recent_food_names: List[str] = Field(default_factory=list)


class AchievementBadge(BaseModel):
    title: str
    description: str
    condition: str
    rarity: str = "common"


class LLMExplanationOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    explanation: str = Field(
        description="基于真实依据生成的一段最终推荐解释，不要使用 markdown，不要分点。"
    )


class RecommendationResult(BaseModel):
    log_id: int
    top1: ScoredCandidateFood
    alternatives: List[ScoredCandidateFood] = Field(default_factory=list)
    evidence: RecommendationEvidence
    explanation: str
    smart_summary: Optional[str] = None
    mood_badge: Optional[str] = None
    food_quest: Optional[str] = None
    decision_mode: str = "normal"
    decision_note: Optional[str] = None
    parsed_intent: Optional[ParsedIntent] = None
    recent_categories: List[str] = Field(default_factory=list)
    ranked_candidates: List[ScoredCandidateFood] = Field(default_factory=list)
