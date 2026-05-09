import os
import sys

import streamlit as st

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

try:
    from app.ui import render_card, render_metric_card, render_page_shell
except ModuleNotFoundError:
    from ui import render_card, render_metric_card, render_page_shell

st.set_page_config(page_title="eat_master", layout="wide")
render_page_shell(
    "🍜 eat_master",
    "一个带点记忆、带点毒舌、还能帮你做决定的吃饭助手。现在它更好看，也更会整活。",
    eyebrow="smart meal recommender",
)

cols = st.columns(3)
with cols[0]:
    render_metric_card("推荐链路", "5 步", "意图 → 召回 → 排序 → 解释 → 反馈")
with cols[1]:
    render_metric_card("饭脑性格", "3 种", "毒舌、暖心、营养师")
with cols[2]:
    render_metric_card("训练数据", "内置", "可直接导出样本起步训练")

render_card(
    "从这里开始",
    "请从左侧导航进入“今天吃什么”页面，描述你的饥饿现场。越真实、越像吐槽，推荐越有灵魂。",
    chips=["今天吃什么", "历史记录", "偏好设置", "成就系统"],
)
