import os
import sys
from collections import Counter

import streamlit as st
from sqlalchemy import select

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from app.ui import render_metric_card, render_page_shell
from backend.services.achievement_service import get_user_achievements
from db.models import FoodItem, MealHistory
from db.session import SessionLocal


render_page_shell(
    "历史记录",
    "这里是你的干饭档案馆：看吃过什么、花了多少、系统又给你颁了哪些离谱称号。",
    eyebrow="food diary",
)

user_id = st.number_input("用户 ID", min_value=1, value=1, key="history_user_id")

db = SessionLocal()
try:
    badges = get_user_achievements(db, user_id=int(user_id))
    stmt = (
        select(MealHistory, FoodItem)
        .join(FoodItem, MealHistory.food_id == FoodItem.id)
        .where(MealHistory.user_id == user_id)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(10)
    )
    rows = db.execute(stmt).all()
finally:
    db.close()

if badges:
    st.markdown('<div class="eat-section-title">当前称号</div>', unsafe_allow_html=True)
    st.write(" | ".join(badge.title for badge in badges))
    st.caption("更详细的说明可以去“成就系统”页面看。")

if not rows:
    st.info("还没有历史记录。先去“今天吃什么”页面点一次“就吃这个”。")
else:
    total_spent = sum(float(meal.price) for meal, _ in rows)
    category_counter = Counter(food.category for _, food in rows)
    favorite_category = category_counter.most_common(1)[0][0] if category_counter else "暂无"
    hot_ratio = sum(int(food.is_hot_food or 0) for _, food in rows) / max(1, len(rows))

    metric_cols = st.columns(4)
    with metric_cols[0]:
        render_metric_card("记录餐数", f"{len(rows)}", "最近 10 条")
    with metric_cols[1]:
        render_metric_card("累计消费", f"¥ {total_spent:.0f}", "理财大师会沉默")
    with metric_cols[2]:
        render_metric_card("最常类别", favorite_category, "你的碳水政治倾向")
    with metric_cols[3]:
        render_metric_card("热食率", f"{hot_ratio:.0%}", "胃部舒适指数")

    st.markdown('<div class="eat-section-title">时间线</div>', unsafe_allow_html=True)
    for meal, food in rows:
        rating_text = meal.rating if meal.rating is not None else "暂无"
        st.markdown(
            f"""
            <div class="eat-timeline-item">
                <div class="eat-food-title"><span>{food.name}</span><span class="eat-score-pill">¥ {float(meal.price):.0f}</span></div>
                <div>
                    <span class="eat-chip">{food.category}</span>
                    <span class="eat-chip gray">{meal.meal_type}</span>
                    <span class="eat-chip gray">评分 {rating_text}</span>
                    <span class="eat-chip gray">{meal.source_type}</span>
                </div>
                <div class="eat-note">{meal.meal_datetime}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
