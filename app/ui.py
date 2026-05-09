import html
import json
from typing import Iterable, Optional

import streamlit as st


PERSONA_OPTIONS = ["毒舌室友", "暖心朋友", "营养师"]


def inject_global_styles() -> None:
    st.markdown(
        """
        <style>
        :root { --eat-card: rgba(255,255,255,.9); --eat-ink:#2f2018; --eat-muted:#816f63; --eat-orange:#ff7a45; --eat-red:#f43f5e; --eat-shadow:0 18px 45px rgba(120,55,20,.12); }
        .stApp { background: radial-gradient(circle at 8% 4%, rgba(255,122,69,.16), transparent 28%), radial-gradient(circle at 92% 12%, rgba(244,63,94,.13), transparent 24%), linear-gradient(135deg,#fff9f1 0%,#fff4e8 45%,#fffaf5 100%); color:var(--eat-ink); }
        section[data-testid="stSidebar"] { background: linear-gradient(180deg,#fff3e4 0%,#fff 100%); border-right:1px solid rgba(255,122,69,.16); }
        .block-container { padding-top:2rem; padding-bottom:3rem; max-width:1180px; }
        .eat-hero,.eat-card,.eat-food-card,.eat-metric,.eat-timeline-item,.eat-badge { background:var(--eat-card); border:1px solid rgba(255,122,69,.16); border-radius:24px; box-shadow:var(--eat-shadow); }
        .eat-hero { padding:1.35rem 1.5rem; margin-bottom:1.2rem; position:relative; overflow:hidden; }
        .eat-hero::after { content:""; position:absolute; width:240px; height:240px; right:-90px; top:-110px; background:radial-gradient(circle,rgba(255,122,69,.24),transparent 70%); }
        .eat-eyebrow { color:var(--eat-orange); font-weight:800; letter-spacing:.08em; text-transform:uppercase; font-size:.78rem; margin-bottom:.35rem; }
        .eat-hero h1 { margin:0; font-size:clamp(2rem,4vw,3.5rem); line-height:1.05; }
        .eat-hero p,.eat-note { color:var(--eat-muted); line-height:1.72; }
        .eat-card,.eat-food-card,.eat-metric,.eat-timeline-item,.eat-badge { padding:1rem 1.1rem; margin-bottom:.85rem; }
        .eat-food-card { background:linear-gradient(145deg,rgba(255,255,255,.95),rgba(255,245,232,.95)); border-color:rgba(255,122,69,.24); }
        .eat-food-title { display:flex; align-items:center; justify-content:space-between; gap:1rem; font-size:1.7rem; font-weight:900; margin-bottom:.45rem; }
        .eat-score-pill,.eat-chip { display:inline-flex; align-items:center; border-radius:999px; padding:.3rem .66rem; font-weight:750; font-size:.86rem; white-space:nowrap; }
        .eat-score-pill { background:linear-gradient(135deg,#ff7a45,#f43f5e); color:white; }
        .eat-chip { color:#7c2d12; background:rgba(255,122,69,.13); border:1px solid rgba(255,122,69,.14); margin:.16rem .2rem .16rem 0; }
        .eat-chip.green { color:#14532d; background:rgba(34,197,94,.13); border-color:rgba(34,197,94,.2); }
        .eat-chip.gray { color:#4b5563; background:rgba(107,114,128,.11); border-color:rgba(107,114,128,.16); }
        .eat-metric-title { color:var(--eat-muted); font-size:.82rem; font-weight:700; }
        .eat-metric-value { font-size:1.6rem; font-weight:900; margin-top:.18rem; }
        .eat-section-title { font-size:1.2rem; font-weight:900; margin:1rem 0 .6rem; }
        .eat-timeline-item { border-left:6px solid rgba(255,122,69,.75); }
        .stButton > button { border-radius:999px; border:0; font-weight:800; box-shadow:0 10px 25px rgba(244,63,94,.12); }
        .stButton > button[kind="primary"] { background:linear-gradient(135deg,#ff7a45,#f43f5e); }
        div[data-testid="stForm"] { border:1px solid rgba(255,122,69,.16); border-radius:24px; box-shadow:var(--eat-shadow); background:rgba(255,255,255,.78); }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero(title: str, subtitle: str, eyebrow: str = "eat_master") -> None:
    st.markdown(
        f"""
        <div class="eat-hero">
            <div class="eat-eyebrow">{html.escape(eyebrow)}</div>
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page_shell(title: str, subtitle: str, eyebrow: str = "eat_master") -> None:
    inject_global_styles()
    render_hero(title, subtitle, eyebrow=eyebrow)


def render_card(title: str, body: str, chips: Optional[Iterable[str]] = None) -> None:
    chip_html = "".join(f'<span class="eat-chip">{html.escape(str(chip))}</span>' for chip in chips or [])
    st.markdown(
        f"""
        <div class="eat-card">
            <div class="eat-section-title">{html.escape(title)}</div>
            <div class="eat-note">{html.escape(body)}</div>
            <div>{chip_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_metric_card(label: str, value: str, helper: str = "") -> None:
    st.markdown(
        f"""
        <div class="eat-metric">
            <div class="eat-metric-title">{html.escape(label)}</div>
            <div class="eat-metric-value">{html.escape(value)}</div>
            <div class="eat-note">{html.escape(helper)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_food_card(food, title_prefix: str = "今日天选") -> None:
    tags = []
    if food.style_tags_json:
        try:
            payload = json.loads(food.style_tags_json)
            if isinstance(payload, list):
                tags = [str(item) for item in payload]
        except Exception:
            tags = []

    tag_html = "".join(f'<span class="eat-chip">{html.escape(tag)}</span>' for tag in tags)
    hot_label = "热乎乎" if int(food.is_hot_food or 0) == 1 else "冷静派"
    st.markdown(
        f"""
        <div class="eat-food-card">
            <div class="eat-eyebrow">{html.escape(title_prefix)}</div>
            <div class="eat-food-title">
                <span>{html.escape(food.food_name)}</span>
                <span class="eat-score-pill">{float(food.score):.2f} 分</span>
            </div>
            <div>
                <span class="eat-chip green">¥ {float(food.price):.0f}</span>
                <span class="eat-chip">{html.escape(food.category)}</span>
                <span class="eat-chip gray">{html.escape(hot_label)}</span>
                <span class="eat-chip gray">辣度 {int(food.spicy_level or 0)}</span>
                <span class="eat-chip gray">健康 {int(food.healthy_level or 0)}/5</span>
            </div>
            <div style="margin-top:.45rem">{tag_html}</div>
            <div class="eat-note" style="margin-top:.65rem">{html.escape(food.description or '暂无描述，但它至少很努力地成为一顿饭。')}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
