import os
import sys

import streamlit as st

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.services.achievement_service import get_user_achievements
from app.ui import render_metric_card, render_page_shell
from db.session import SessionLocal


RARITY_LABELS = {
    "common": "普通",
    "rare": "稀有",
    "epic": "史诗",
}

RARITY_ORDER = {"common": 1, "rare": 2, "epic": 3}


render_page_shell(
    "成就系统",
    "把你的干饭轨迹翻译成称号：有些是荣耀，有些是系统委婉地说你该换换口味。",
    eyebrow="food achievements",
)

user_id = st.number_input("用户 ID", min_value=1, value=1, key="achievement_user_id")

db = SessionLocal()
try:
    badges = get_user_achievements(db, user_id=int(user_id))
finally:
    db.close()

if not badges:
    st.info("当前还没有可计算的成就。先去“今天吃什么”页面吃几顿、拒几次，再回来看看。")
else:
    rarity_counts = {}
    for badge in badges:
        rarity_counts[badge.rarity] = rarity_counts.get(badge.rarity, 0) + 1
    metric_cols = st.columns(3)
    with metric_cols[0]:
        render_metric_card("已解锁", f"{len(badges)}", "称号总数")
    with metric_cols[1]:
        top_rarity = max((badge.rarity for badge in badges), key=lambda rarity: RARITY_ORDER.get(rarity, 0))
        render_metric_card("最高稀有度", RARITY_LABELS.get(top_rarity, top_rarity), "普通/稀有/史诗")
    with metric_cols[2]:
        render_metric_card("史诗称号", f"{rarity_counts.get('epic', 0)}", "很会吃，也很会过日子")

    for badge in badges:
        st.markdown(
            f"""
            <div class="eat-badge">
                <div class="eat-food-title"><span>{badge.title}</span><span class="eat-score-pill">{RARITY_LABELS.get(badge.rarity, badge.rarity)}</span></div>
                <div class="eat-note">{badge.description}</div>
                <div><span class="eat-chip">解锁条件：{badge.condition}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
