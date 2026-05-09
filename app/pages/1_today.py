import os
import sys

import streamlit as st

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from app.ui import PERSONA_OPTIONS, render_card, render_food_card, render_metric_card, render_page_shell
from db.session import SessionLocal


NEGATIVE_REASON_OPTIONS = {
    "只是想换一个": [],
    "太贵了": ["高价"],
    "太油/太重口": ["油腻", "重口"],
    "又是面/粉": ["面类", "粉面类"],
    "不想吃冷的": ["冷食"],
    "不想吃辣": ["辣", "麻辣类"],
    "太清淡没灵魂": ["清淡", "轻食类"],
}

RANDOM_MEAL_OPTIONS = [
    ("breakfast", "随机早餐 🌅"),
    ("lunch", "随机午餐 ☀️"),
    ("dinner", "随机晚餐 🌙"),
    ("night", "随机夜宵 🦉"),
]

PERSONA_STATUS = {
    "毒舌室友": ("🔴 毒舌室友在线", "正在阴阳怪气地帮你选……"),
    "暖心朋友": ("🟡 暖心朋友在线", "正在认真想你今天适合吃什么……"),
    "营养师": ("🟢 营养师在线", "正在用专业眼光帮你审查候选菜品……"),
}


def _selected_feedback_tags(reason: str, food_category: str) -> list[str]:
    tags = list(NEGATIVE_REASON_OPTIONS.get(reason, []))
    if reason == "以后少推这类":
        tags.append(food_category)
    return tags


def _recommend(*args, **kwargs):
    from backend.services.recommendation_service import recommend

    return recommend(*args, **kwargs)


def _mark_recommendation_accepted(*args, **kwargs):
    from backend.services.feedback_service import mark_recommendation_accepted

    return mark_recommendation_accepted(*args, **kwargs)


def _mark_recommendation_rejected(*args, **kwargs):
    from backend.services.feedback_service import mark_recommendation_rejected

    return mark_recommendation_rejected(*args, **kwargs)


def _add_disliked_tags(*args, **kwargs):
    from backend.services.feedback_service import add_disliked_tags

    return add_disliked_tags(*args, **kwargs)


def _add_disliked_category(*args, **kwargs):
    from backend.services.feedback_service import add_disliked_category

    return add_disliked_category(*args, **kwargs)


render_page_shell(
    "今天吃什么",
    "把纠结交给饭脑：它会看预算、心情、近期历史，还会给你一点不太正经的干饭任务。",
    eyebrow="decision cockpit",
)

if "latest_result" not in st.session_state:
    st.session_state.latest_result = None
if "latest_user_text" not in st.session_state:
    st.session_state.latest_user_text = ""
if "latest_persona" not in st.session_state:
    st.session_state.latest_persona = "毒舌室友"
if "exclude_food_ids" not in st.session_state:
    st.session_state.exclude_food_ids = []
if "latest_meal_time_override" not in st.session_state:
    st.session_state.latest_meal_time_override = None

input_col, helper_col = st.columns([1.35, 0.9], gap="large")
with input_col:
    with st.form("decision_form"):
        user_id = st.number_input("用户 ID", min_value=1, value=1)
        persona = st.selectbox("人格模式", PERSONA_OPTIONS)
        label, status = PERSONA_STATUS.get(persona, ("🤖 系统", "推荐中……"))
        st.caption(f"{label} · {status}")
        user_text = st.text_area(
            "说说你现在想吃什么",
            height=130,
            placeholder="比如：今晚别太贵，不想吃冷的，昨天刚吃面，想吃点有满足感的",
        )
        normal_clicked = st.form_submit_button("开始决策 🍜", use_container_width=True, type="primary")

    fate_clicked = st.button("今天听天由命 🎲", use_container_width=True)
    st.caption("也可以直接锁定餐别，让命运只在对应饭点里发疯：")
    random_cols = st.columns(4)
    random_meal_clicked = None
    for index, (meal_time, label) in enumerate(RANDOM_MEAL_OPTIONS):
        with random_cols[index]:
            if st.button(label, use_container_width=True, key=f"random_{meal_time}"):
                random_meal_clicked = meal_time

with helper_col:
    render_card(
        "输入小抄",
        "越像真实吐槽越好：预算、冷/热、想奖励自己、今天累不累、最近吃腻了什么，都能让推荐更准。",
        chips=["预算", "心情", "忌口", "最近吃腻"],
    )
    render_card(
        "两种模式",
        "开始决策会认真排序；听天由命会在高分候选里加入命运扰动。随机早/中/晚/夜宵会先锁定餐别，再让饭桌轮盘转起来。",
        chips=["认真饭脑", "命运轮盘", "按餐别随机"],
    )

if normal_clicked or fate_clicked or random_meal_clicked:
    db = SessionLocal()
    try:
        st.session_state.exclude_food_ids = []
        meal_time_override = random_meal_clicked
        random_prompt_map = {
            "breakfast": "随机早餐，来点适合早上吃的，不要让我刚起床就做人类难题",
            "lunch": "随机午餐，想要一顿下午还能继续活着的饭",
            "dinner": "随机晚餐，今天别让我再纠结吃什么",
            "night": "随机夜宵，别太离谱，但要能安抚深夜的胃",
        }
        effective_user_text = user_text.strip() or random_prompt_map.get(meal_time_override, user_text)
        result = _recommend(
            db=db,
            user_id=int(user_id),
            user_text=effective_user_text,
            persona=persona,
            exclude_food_ids=st.session_state.exclude_food_ids,
            decision_mode="fate" if (fate_clicked or random_meal_clicked) else "normal",
            meal_time_override=meal_time_override,
        )
        st.session_state.latest_result = result
        st.session_state.latest_user_text = effective_user_text
        st.session_state.latest_persona = persona
        st.session_state.latest_meal_time_override = meal_time_override
    finally:
        db.close()

result = st.session_state.latest_result

if result is None:
    st.info("还没有推荐结果。先描述一下你的饥饿现场，饭脑再开工。")
else:
    title_prefix = "今日天命" if result.decision_mode == "fate" else "今日天选"
    if result.decision_mode == "fate":
        st.info(result.decision_note or "摆烂模式已启动，命运在前排候选里替你拍板了。")

    render_food_card(result.top1, title_prefix=title_prefix)

    metric_cols = st.columns(3)
    with metric_cols[0]:
        render_metric_card("饭桌身份", result.mood_badge or "🍚 饥饿人类", "根据本轮情绪推断")
    with metric_cols[1]:
        render_metric_card("智能摘要", "已完成", result.smart_summary or "综合排序胜出")
    with metric_cols[2]:
        render_metric_card("支线任务", "+10 干饭 XP", result.food_quest or "吃完记得反馈")

    st.markdown('<div class="eat-section-title">推荐说明</div>', unsafe_allow_html=True)
    st.write(result.explanation)

    st.markdown('<div class="eat-section-title">推荐依据</div>', unsafe_allow_html=True)
    with st.container():
        st.caption("饭脑拆解报告：不是玄学独裁，是带一点抽象比喻的证据链。")
        for index, reason in enumerate(result.evidence.reasons, start=1):
            st.markdown(f"**{index}.** {reason}")

    if result.alternatives:
        st.markdown('<div class="eat-section-title">备选项</div>', unsafe_allow_html=True)
        alt_cols = st.columns(min(3, len(result.alternatives)))
        for index, alt in enumerate(result.alternatives[:3]):
            with alt_cols[index]:
                render_food_card(alt, title_prefix="备胎席")

    with st.expander("查看推荐链路调试信息"):
        if result.parsed_intent is not None:
            st.markdown("**解析结果**")
            st.json(result.parsed_intent.model_dump())
        st.markdown("**最近吃过的类别**")
        st.json(result.recent_categories)
        st.markdown("**决策模式**")
        st.write(result.decision_mode)
        if result.decision_note:
            st.write(result.decision_note)
        if result.ranked_candidates:
            debug_rows = []
            for item in result.ranked_candidates:
                debug_rows.append(
                    {
                        "food_name": item.food_name,
                        "category": item.category,
                        "meal_type": item.meal_type,
                        "price": round(float(item.price), 2),
                        "retrieval_score": item.retrieval_score,
                        "rule_score": item.rule_score,
                        "neural_score": item.neural_score,
                        "long_term_preference_score": item.long_term_preference_score,
                        "long_term_penalty_score": item.long_term_penalty_score,
                        "recent_penalty_score": item.recent_penalty_score,
                        "diversity_bonus_score": item.diversity_bonus_score,
                        "fun_factor_score": item.fun_factor_score,
                        "cross_encoder_score": item.cross_encoder_score,
                        "cross_encoder_bonus": item.cross_encoder_bonus,
                        "final_score": item.score,
                    }
                )
            st.dataframe(debug_rows, use_container_width=True)

    st.divider()
    st.markdown('<div class="eat-section-title">这次不满意的原因</div>', unsafe_allow_html=True)
    feedback_reason = st.radio(
        "如果要换掉它，顺手告诉饭脑为什么：",
        list(NEGATIVE_REASON_OPTIONS.keys()),
        horizontal=True,
        key=f"feedback_reason_{result.log_id}",
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("就吃这个 ✅", use_container_width=True, type="primary"):
            db = SessionLocal()
            try:
                _mark_recommendation_accepted(
                    db=db,
                    log_id=result.log_id,
                    user_id=int(user_id),
                    food_id=result.top1.food_id,
                    meal_type=result.top1.meal_type,
                    price=result.top1.price,
                    category=result.top1.category,
                    food_name=result.top1.food_name,
                    mood_tag=result.mood_badge,
                )
                st.success("已记录到历史，下次会更懂你。干饭 XP +10。")
            finally:
                db.close()

    with col2:
        if st.button("换一个 🔁", use_container_width=True):
            db = SessionLocal()
            try:
                feedback_tags = _selected_feedback_tags(feedback_reason, result.top1.category)
                _mark_recommendation_rejected(
                    db=db,
                    log_id=result.log_id,
                    feedback_rating=2,
                    feedback_reason=feedback_reason,
                    feedback_tags=feedback_tags,
                )
                if feedback_tags:
                    _add_disliked_tags(db=db, user_id=int(user_id), tags=feedback_tags)
                st.session_state.exclude_food_ids.append(result.top1.food_id)
                new_result = _recommend(
                    db=db,
                    user_id=int(user_id),
                    user_text=st.session_state.latest_user_text,
                    persona=st.session_state.latest_persona,
                    exclude_food_ids=st.session_state.exclude_food_ids,
                    decision_mode=result.decision_mode,
                    meal_time_override=st.session_state.latest_meal_time_override,
                )
                st.session_state.latest_result = new_result
                st.rerun()
            finally:
                db.close()

    with col3:
        if st.button("以后少推这类 🙅", use_container_width=True):
            db = SessionLocal()
            try:
                feedback_tags = _selected_feedback_tags("以后少推这类", result.top1.category)
                if feedback_reason != "只是想换一个":
                    feedback_tags.extend(_selected_feedback_tags(feedback_reason, result.top1.category))

                _mark_recommendation_rejected(
                    db=db,
                    log_id=result.log_id,
                    feedback_rating=1,
                    feedback_reason=f"以后少推这类；{feedback_reason}",
                    feedback_tags=feedback_tags,
                )
                _add_disliked_category(db=db, user_id=int(user_id), category=result.top1.category)
                _add_disliked_tags(db=db, user_id=int(user_id), tags=feedback_tags)
                st.warning(f"已将「{result.top1.category}」加入少推荐类别。饭脑挨骂成功。")
            finally:
                db.close()
