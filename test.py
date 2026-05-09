from backend.schemas import ParsedIntent, ScoredCandidateFood
from backend.services.explainer import build_evidence, generate_explanation

intent = ParsedIntent(
    meal_time="dinner",
    budget_max=25,
    prefer_tags=["热食", "高满足感"],
    avoid_tags=["面类"],
    emotion="reward",
    comment="今晚想奖励自己，别太贵"
)

top_food = ScoredCandidateFood(
    food_id=101,
    food_name="黄焖鸡米饭",
    category="米饭类",
    meal_type="dinner",
    price=18.0,
    is_hot_food=1,
    style_tags_json='["中式","热食","高满足感"]',
    description="黄焖鸡米饭，大学食堂常见盖饭，热食，适合午餐和晚餐，价格实惠，满足感强。",
    score=4.2
)

evidence = build_evidence(top_food, intent, recent_categories=["面类", "炒饭类"])
print("evidence =", evidence.model_dump())

text1 = generate_explanation(top_food, evidence, persona="毒舌室友")
print("毒舌室友：", text1)

text2 = generate_explanation(top_food, evidence, persona="暖心朋友")
print("暖心朋友：", text2)

text3 = generate_explanation(top_food, evidence, persona="营养师")
print("营养师：", text3)