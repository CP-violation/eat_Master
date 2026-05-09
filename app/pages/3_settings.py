import json
import os
import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.config import settings
from app.ui import PERSONA_OPTIONS, render_metric_card, render_page_shell
from db.models import UserProfile
from db.session import SessionLocal


def _parse_tag_text(raw_text: str) -> list[str]:
    parts = raw_text.replace("，", ",").replace("、", ",").split(",")
    seen = set()
    result = []
    for part in parts:
        text = str(part).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


render_page_shell(
    "偏好设置",
    "维护预算、口味和系统运行模式。你的画像越清楚，饭脑越少给你推离谱东西。",
    eyebrow="preference lab",
)

user_id = st.number_input("用户 ID", min_value=1, value=1, key="settings_user_id")

model_exists = Path(settings.ranker_model_path).exists()
vocab_exists = Path(settings.ranker_vocab_path).exists()

cross_encoder_mode = getattr(settings, "cross_encoder_mode", "off")
cross_encoder_model_name = getattr(
    settings,
    "cross_encoder_model_name",
    "cross-encoder/ms-marco-MiniLM-L-6-v2",
)

db = SessionLocal()
try:
    user = db.get(UserProfile, int(user_id))

    st.markdown('<div class="eat-section-title">用户偏好设置</div>', unsafe_allow_html=True)
    if user is None:
        st.warning("当前用户不存在。请先初始化数据库或确认用户 ID。")
    else:
        preferred_tags = []
        disliked_tags = []
        taboo_tags = []
        try:
            preferred_tags = json.loads(user.preferred_tags_json) if user.preferred_tags_json else []
        except Exception:
            preferred_tags = []
        try:
            disliked_tags = json.loads(user.disliked_tags_json) if user.disliked_tags_json else []
        except Exception:
            disliked_tags = []
        try:
            taboo_tags = json.loads(user.taboo_tags_json) if user.taboo_tags_json else []
        except Exception:
            taboo_tags = []

        with st.form("user_profile_form"):
            nickname = st.text_input("昵称", value=user.nickname)
            budget_cols = st.columns(2)
            with budget_cols[0]:
                budget_min = st.number_input("默认预算下限", min_value=0.0, value=float(user.budget_min), step=1.0)
            with budget_cols[1]:
                budget_max = st.number_input("默认预算上限", min_value=0.0, value=float(user.budget_max), step=1.0)

            default_persona = st.selectbox(
                "默认人格",
                PERSONA_OPTIONS,
                index=PERSONA_OPTIONS.index(user.default_persona) if user.default_persona in PERSONA_OPTIONS else 0,
            )

            preferred_tags_text = st.text_area(
                "喜欢的标签",
                value=", ".join(str(x) for x in preferred_tags),
                help="用逗号分隔，例如：热食, 高满足感, 清淡",
            )
            disliked_tags_text = st.text_area(
                "少推荐的标签/类别",
                value=", ".join(str(x) for x in disliked_tags),
                help="这些内容会并入推荐时的长期 avoid_tags。",
            )
            taboo_tags_text = st.text_area(
                "忌口标签",
                value=", ".join(str(x) for x in taboo_tags),
                help="当前主要作为画像存储，后续可继续接入更强的约束逻辑。",
            )

            submitted = st.form_submit_button("保存偏好设置", use_container_width=True)

            if submitted:
                if budget_min > budget_max:
                    st.error("预算下限不能大于预算上限。")
                else:
                    user.nickname = nickname.strip() or user.nickname
                    user.budget_min = float(budget_min)
                    user.budget_max = float(budget_max)
                    user.default_persona = default_persona
                    user.preferred_tags_json = json.dumps(_parse_tag_text(preferred_tags_text), ensure_ascii=False)
                    user.disliked_tags_json = json.dumps(_parse_tag_text(disliked_tags_text), ensure_ascii=False)
                    user.taboo_tags_json = json.dumps(_parse_tag_text(taboo_tags_text), ensure_ascii=False)
                    db.commit()
                    db.refresh(user)
                    st.success("用户偏好已保存。后续推荐、长期记忆和成就系统都会逐步用到这些信息。")

    st.divider()
    st.markdown('<div class="eat-section-title">运行模式展示</div>', unsafe_allow_html=True)
    mode_cols = st.columns(3)
    with mode_cols[0]:
        render_metric_card("排序模式", settings.ranker_mode, settings.ranker_model_path)
    with mode_cols[1]:
        render_metric_card("召回模式", settings.retrieval_mode, f"候选池 {settings.retrieval_candidate_pool}")
    with mode_cols[2]:
        render_metric_card("Cross-Encoder", cross_encoder_mode, cross_encoder_model_name)

    with st.expander("查看模型路径与服务配置"):
        st.write(f"LLM 模型：`{settings.llm_model_name}`")
        st.write(f"Embedding 模型：`{settings.embedding_model_name}`")
        st.write(f"Cross-Encoder 模型：`{cross_encoder_model_name}`")
        st.write(f"排序模型路径：`{settings.ranker_model_path}`")
        st.write(f"词表路径：`{settings.ranker_vocab_path}`")

    st.markdown('<div class="eat-section-title">模型状态</div>', unsafe_allow_html=True)
    if settings.ranker_mode.lower() != "neural":
        st.info("当前仍以规则排序为主；如果把 `.env` 中的 `RANKER_MODE` 切到 `neural`，系统会优先加载训练好的 GRU 模型。")
    elif model_exists and vocab_exists:
        st.success("已检测到神经网络排序模型文件，线上推荐会优先使用神经排序。")
    else:
        st.warning("当前已切到 neural 模式，但模型文件还不完整，系统会自动回退到规则排序。")

    st.markdown('<div class="eat-section-title">当前推荐链路说明</div>', unsafe_allow_html=True)
    st.write("1. 用户画像提供默认预算、默认人格和长期喜欢/不喜欢标签。")
    st.write("2. 当前输入会和用户画像一起进入意图解析、长期记忆和排序阶段。")
    st.write("3. 排序阶段会综合规则分、长期记忆分、可选神经分和 Cross-Encoder 加分。")
    st.write("4. 点击“就吃这个”“换一个”“以后少推这类”后，数据库会继续积累训练与成就数据。")
finally:
    db.close()
