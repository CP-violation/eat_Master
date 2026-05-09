import json
import os
import sys

import streamlit as st

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.services.memory_manager import get_user_memories, rebuild_user_memories
from app.ui import render_metric_card, render_page_shell
from db.session import SessionLocal


render_page_shell(
    "记忆中心",
    "系统会从历史记录和反馈里总结长期偏好：爱吃什么、厌倦什么、什么时候该少作死。",
    eyebrow="long-term memory",
)

user_id = st.number_input("用户 ID", min_value=1, value=1, key="memory_user_id")

if st.button("重建记忆"):
    db = SessionLocal()
    try:
        created = rebuild_user_memories(db, user_id=int(user_id))
        st.success(f"已重建 {created} 条长期记忆。")
    finally:
        db.close()

db = SessionLocal()
try:
    memories = get_user_memories(db, user_id=int(user_id))
finally:
    db.close()

if not memories:
    st.info("当前还没有长期记忆。你可以先去吃几顿、点几次推荐，再回来点“重建记忆”。")
else:
    render_metric_card("长期记忆", f"{len(memories)} 条", "由历史和反馈重建")
    for memory in memories:
        st.markdown(
            f"""
            <div class="eat-card">
                <div class="eat-food-title"><span>{memory.memory_type}</span><span class="eat-score-pill">{float(memory.confidence_score):.2f}</span></div>
                <div class="eat-note">{memory.summary_text}</div>
                <div class="eat-note">更新时间：{memory.updated_at}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if memory.memory_json:
            with st.expander("查看结构化记忆"):
                try:
                    st.json(json.loads(memory.memory_json))
                except Exception:
                    st.write(memory.memory_json)
