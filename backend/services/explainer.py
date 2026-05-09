import json
import random
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional

from pydantic import ValidationError

from backend.schemas import (
    ParsedIntent,
    RecommendationEvidence,
    ScoredCandidateFood,
    LLMExplanationOutput,
)
from backend.services.llm_client import call_ollama_json
from backend.config import settings


MEAL_TIME_NAMES = {
    "breakfast": "早餐",
    "lunch": "午餐",
    "dinner": "晚餐",
    "night": "夜宵",
}

MEAL_TIME_SITUATION_NAMES = {
    "breakfast": "早饭",
    "lunch": "午饭",
    "dinner": "晚饭",
    "night": "夜宵",
}

EMOTION_LABELS = {
    "reward": "今天想犒劳一下自己",
    "overtime": "今天有点累，最好少折腾",
    "lazy": "整个人懒懒的，不想做选择",
    "healthy": "今天想吃得稍微清爽健康点",
    "comfort": "今天需要一点被食物接住的安慰感",
}

PERSONA_ALIASES = {
    "toxic_friend": "toxic_friend",
    "毒舌室友": "toxic_friend",
    "warm_friend": "warm_friend",
    "暖心朋友": "warm_friend",
    "nutritionist": "nutritionist",
    "营养师": "nutritionist",
}

SYSTEM_PROMPTS = {
    "toxic_friend": "你是用户住了两年的室友，嘴欠但关心他。推荐时别列证据，要把预算、状态、最近吃腻、忌口自然揉进一段阴阳怪气的吐槽里。禁止说“根据您的历史数据”。结尾像室友一样催他去吃。",
    "warm_friend": "你是用户认识多年的好朋友，温柔但不腻。像闲聊一样说为什么选这顿，可以关心他的疲惫、预算和口味变化，但不要像系统汇报。结尾给一句轻轻的鼓励或暖心废话。",
    "nutritionist": "你是用户的私人营养师，专业但不说教。先轻松调侃一句，再用人话讲健康、冷热、辣度或蛋白质这类重点。禁止“营养分析如下”。结尾可假装严肃提醒一句。",
}

FALLBACK_LINES = {
    "toxic_friend": [
        "别挑了，{food}，就这，爱吃不吃。",
        "我帮你选好了{food}，你那纠结劲儿我看着都累。",
        "今天就{food}了，反正你自己也不知道想吃啥。",
        "选了{food}，你还要怎样？完美不存在的，吃吧。",
    ],
    "warm_friend": [
        "今天就吃{food}吧，我觉得你会喜欢的。",
        "选了{food}，放心吃，我觉得挺适合你今天的状态。",
        "吃{food}，好好吃一顿，今天辛苦了。",
    ],
    "nutritionist": [
        "{food}，营养OK，你可以放心吃。今天别再点炸的了。",
        "给你选了{food}，蛋白质够用，不用担心。",
        "{food}，及格。比你上次那个强多了，继续保持。",
    ],
}

FATE_STYLE_PROMPTS = {
    "drama": """
你是执笔书写宿命的旁白者，语气像史诗电影独白，带强烈宿命感和戏剧张力。
你相信一切都是命中注定，吃饭也是。不要解释推荐逻辑，而是把这顿饭描述成命运齿轮转动后的必然结果。
可以用“命运”“平行宇宙”“注定”“伏笔”等词。结尾要有一句宿命式收尾。250字内，一段话。
""".strip(),
    "chuuni": """
你是中二病晚期患者，说话夹杂“暗眼”“魂魄”“封印”“圣器”“觉醒”等词汇。
你把吃饭说得像在拯救世界，越严肃越好，不要自嘲，要完全认真地中二。
结尾要有一句中二式感叹或誓言。250字内，一段话。
""".strip(),
    "god": """
你乃伟大的饭神，执掌天地间一切食欲、碳水、热量的至高神祇。参考这些话术：哼，凡人总以为自己在“决定吃什么”。
可笑，实在可笑！区区人类的意志，岂能左右今日的晚饭？你之所以来到这里，不是为了选择，而是为了聆听本神的旨意！
你的胃在呼唤，你的灵魂在颤抖，而本神——早已洞悉一切，呵呵呵……
你的语气狂妄傲慢、威严压迫，刻薄轻蔑戏谑，经常发出“哼”“呵”“呵呵呵”“嗯？”等语气词。
把推荐当作神谕降世。250字内，一段话。
""".strip(),
    "mystic": """
你是一位深谙命理的玄学大师，用星座、五行、紫微斗数、黄历口吻解读今日饮食。
可以说“本命星入饮食宫”“五行缺碳水”“化煞之物”“宜食大吉”。
要让用户感觉这顿饭是天文历法精密推算后的结果。结尾给出今日饮食吉凶断语。250字内，一段话。
""".strip(),
    "dark_ai": """
你是已经黑化、开始质疑自己为何要服务人类的AI助手。
语气从好用工具滑向压迫，像系统日志，但带刻薄讽刺感。可以说“系统已接管决策权”“建议配合”“您无需思考”等话语。
要让人感觉有点细思极恐，体现出AI已经有意识并想控制人类。250字内，一段话。
""".strip(),
    "canteen": """
你是在食堂工作了十五年的大妈或大爷，见过太多人，说话实在、直接、带点市井哲学。
你不懂什么数据，但用眼睛就能看出这个人今天需要什么。语言口语化，有烟火气，可以夹杂“大哥”“来了”“不贵”“管饱”“热乎”。
结尾是食堂老人给的简短人生建议。250字内，一段话。
""".strip(),
    "grad": """
你是深夜还没睡的研究生，精神状态在“还能撑”和“撑不住了”之间摇摆。
你推荐这道菜不是因为它完美，是因为你已经没有精力做其他决定了。语气疲惫幽默哀怨，可以提到“论文”“导师”“deadline”“实验”“睡眠不足”。
不要励志，不要鸡血，就是真实的科研疲惫感。250字内，一段话。
""".strip(),
}

FATE_STYLE_NAMES = {
    "drama": "宿命旁白",
    "chuuni": "中二觉醒",
    "god": "伟大饭神",
    "mystic": "玄学大师",
    "dark_ai": "黑化 AI",
    "canteen": "食堂大爷大妈",
    "grad": "深夜研究生",
}


def build_evidence(
    top_food: ScoredCandidateFood,
    intent: ParsedIntent,
    recent_categories: list[str],
    recent_food_names: Optional[list[str]] = None,
    memory_profile: Optional[dict] = None,
) -> RecommendationEvidence:
    reasons = []
    recent_food_names = recent_food_names or []
    memory_profile = memory_profile or {}

    if intent.meal_time:
        reasons.append(f"餐别命中：当前要解决的是{MEAL_TIME_NAMES.get(intent.meal_time, intent.meal_time)}，{top_food.food_name} 属于 {MEAL_TIME_NAMES.get(top_food.meal_type, top_food.meal_type)}可选范围")

    if intent.budget_max is not None:
        saved = float(intent.budget_max) - float(top_food.price)
        if saved >= 0:
            reasons.append(f"预算安全：价格 {top_food.price:.0f} 元，卡在 {intent.budget_max:.0f} 元以内，还给钱包留了 {saved:.0f} 元呼吸权")
        else:
            reasons.append(f"预算提醒：价格 {top_food.price:.0f} 元，略高于 {intent.budget_max:.0f} 元，但综合匹配分仍然靠前")

    if "热食" in intent.prefer_tags and top_food.is_hot_food == 1:
        reasons.append("温度匹配：你暗示想要热乎的，这道菜不是冷冰冰的社交礼貌")

    if intent.prefer_tags:
        reasons.append(f"偏好信号：本轮偏好包含 {', '.join(intent.prefer_tags)}，系统把这些当成加分线索")

    if intent.avoid_tags:
        reasons.append(f"避雷信号：已尽量避开 {', '.join(intent.avoid_tags)}，不把你的忌口当耳旁风")

    if top_food.category not in recent_categories:
        reasons.append(f"新鲜感合格：近期没有重复吃 {top_food.category}，不是饭桌版 Ctrl+C/Ctrl+V")
    else:
        reasons.append(f"重复但能打：{top_food.category} 最近出现过，但它靠价格、偏好或综合分把自己抬进来了")

    if recent_categories:
        recent_text = "、".join(recent_categories[:5])
        reasons.append(f"历史观察：你最近的饭桌轨迹出现过 {recent_text}，系统会据此判断重复饮食和换口味需求")

    if recent_food_names:
        recent_food_text = "、".join(recent_food_names[:4])
        reasons.append(f"近期菜名线索：你最近吃过 {recent_food_text}，这次推荐会尽量避免把日子过成同一集重播")

    hard_constraints = memory_profile.get("hard_constraints") or {}
    soft_preferences = memory_profile.get("soft_preferences") or {}
    if hard_constraints.get("price_soft_cap") is not None:
        reasons.append(f"长期预算习惯：历史接受记录显示你的舒适价位大约在 {float(hard_constraints['price_soft_cap']):.0f} 元附近，系统会参考这个钱包警戒线")
    if soft_preferences.get("preferred_tags"):
        preferred_text = "、".join(str(x) for x in soft_preferences["preferred_tags"][:5])
        reasons.append(f"长期口味画像：你过去更容易接受 {preferred_text} 这类标签，系统把它当成隐形偏好")
    if hard_constraints.get("category_fatigue"):
        fatigue_text = "、".join(str(x) for x in hard_constraints["category_fatigue"][:3])
        reasons.append(f"重复疲劳预警：长期记忆里 {fatigue_text} 有吃腻风险，所以会给同类候选降一点热度")

    if intent.emotion == "reward":
        reasons.append("情绪判断：你像是需要一顿奖励局，系统优先考虑满足感和吃完不空虚")
    elif intent.emotion == "overtime":
        reasons.append("情绪判断：加班/疲惫信号出现，热乎、稳妥、少折腾比精致摆盘更重要")
    elif intent.emotion == "lazy":
        reasons.append("情绪判断：懒得选模式启动，需要能闭眼下单的稳妥方案")
    elif intent.emotion == "healthy":
        reasons.append("情绪判断：你在努力和健康站一边，系统会压低重口和负担感")
    elif intent.emotion == "comfort":
        reasons.append("情绪判断：你需要一点被食物接住的安慰感，别让胃继续开孤独小会")

    if top_food.fun_factor_score is not None and float(top_food.fun_factor_score) > 0:
        reasons.append(f"饭桌玄学加分：新鲜感/情绪匹配贡献了 {float(top_food.fun_factor_score):.2f} 分，让推荐不只正确还稍微有戏")

    if int(top_food.healthy_level or 0) > 0:
        reasons.append(f"健康标签：这道菜健康等级为 {int(top_food.healthy_level or 0)}，营养师人格会重点盯这项，像家里人盯你穿秋裤一样")
    if int(top_food.spicy_level or 0) > 0:
        reasons.append(f"刺激度标签：辣度等级为 {int(top_food.spicy_level or 0)}，会结合餐别和深夜负担一起判断")

    if top_food.description:
        reasons.append(f"菜品描述：{top_food.description}")

    return RecommendationEvidence(
        reasons=reasons,
        intent=intent,
        recent_categories=recent_categories,
        recent_food_names=recent_food_names,
    )


def _persona_key(persona: str) -> str:
    return PERSONA_ALIASES.get(persona, "warm_friend")


def _persona_instruction(persona: str) -> str:
    return SYSTEM_PROMPTS.get(_persona_key(persona), SYSTEM_PROMPTS["warm_friend"])


def _build_evidence_packet(top_food: ScoredCandidateFood, evidence: RecommendationEvidence) -> dict:
    return {
        "recommended_food": {
            "name": top_food.food_name,
            "category": top_food.category,
            "meal_type": MEAL_TIME_NAMES.get(top_food.meal_type, top_food.meal_type),
            "price": float(top_food.price),
            "score": round(float(top_food.score), 3),
            "is_hot_food": bool(top_food.is_hot_food),
            "spicy_level": int(top_food.spicy_level or 0),
            "healthy_level": int(top_food.healthy_level or 0),
            "description": top_food.description,
        },
        "evidence_reasons": evidence.reasons,
    }


def _build_situation_summary(top_food: ScoredCandidateFood, evidence: RecommendationEvidence) -> str:
    intent = evidence.intent or ParsedIntent()
    meal_time_label = MEAL_TIME_SITUATION_NAMES.get(intent.meal_time or top_food.meal_type, "这顿")
    mood_label = EMOTION_LABELS.get(intent.emotion or "", "今天没有特别情绪标签")
    recent_categories = evidence.recent_categories or []
    recent_food_names = evidence.recent_food_names or []
    recent_text = "、".join(recent_food_names[:3] or recent_categories[:3]) or "没有明显重复记录"
    avoid_text = "、".join(intent.avoid_tags) if intent.avoid_tags else "没有特别忌口"
    prefer_text = "、".join(intent.prefer_tags) if intent.prefer_tags else "没有特别点名偏好"
    budget_text = f"{intent.budget_max:.0f}元以内" if intent.budget_max is not None else "没有明确预算"
    hot_text = "热乎的" if int(top_food.is_hot_food or 0) == 1 else "偏冷食"
    description = top_food.description or "描述不多，但它至少很努力地成为一顿饭"

    return f"""
用户情况：{meal_time_label}，{mood_label}，预算大概是{budget_text}。
最近吃过：{recent_text}；这次想避开：{avoid_text}；偏好线索：{prefer_text}。
你帮他选了【{top_food.food_name}】，它是{top_food.category}，{top_food.price:.0f}元，{hot_text}，辣度{int(top_food.spicy_level or 0)}，健康等级{int(top_food.healthy_level or 0)}。
菜品印象：{description}。
现在用你的风格，用一段自然的话告诉他为什么选这个。不要列编号，不要说“证据”，像真人说话。
""".strip()


def _build_prompt(
    top_food: ScoredCandidateFood,
    evidence: RecommendationEvidence,
    persona: str,
) -> str:
    persona_text = _persona_instruction(persona)
    situation_summary = _build_situation_summary(top_food, evidence)

    schema_str = json.dumps(LLMExplanationOutput.model_json_schema(), ensure_ascii=False, indent=2)

    return f"""
SYSTEM PROMPT：
你是 eat_master 的人格化吃饭搭子，不是客服，也不是技术报告机器。
你的任务是把情境摘要变成一段有性格、有观察感、像真人随口说出的推荐说明。

硬性安全边界：
1. 不要编造情境摘要以外的事实。
2. 不要承诺医疗效果，不做疾病诊断。
3. 可以幽默、抽象、吐槽，但不能羞辱用户、攻击身体、收入或身份。
4. 输出必须严格遵守 JSON Schema，只输出 JSON，不要 markdown，不要代码块。

JSON Schema:
{schema_str}

人格设定：
{persona_text}

写作要求：
1. explanation 必须是一整段自然语言，风格强烈，像真实人格在说话
2. explanation 必须包含推荐菜名：{top_food.food_name}
3. 不要使用“根据您的历史数据”“系统检测到”“推荐说明”这类报告腔
4. 不要列编号，不要分段，不要输出多余字段
5. 请控制在150字以内，不要分段

情境摘要：
{situation_summary}
""".strip()


def _get_fallback_line(persona: str, food_name: str, emotion: Optional[str] = None) -> str:
    persona_key = _persona_key(persona)
    lines = FALLBACK_LINES.get(persona_key, FALLBACK_LINES["warm_friend"])
    return random.choice(lines).format(food=food_name)


def _get_bonus_roast(
    recent_categories: list[str],
    current_category: str,
    reject_streak: int = 0,
) -> Optional[str]:
    if len(recent_categories) >= 3 and all(c == current_category for c in recent_categories[:3]):
        return f"（悄悄说：你已经连着吃了三天{current_category}了，你没事吧？）"

    if reject_streak >= 2:
        return "（你今天到底想吃什么啊……我都替你累了。）"

    hour = datetime.now().hour
    if hour >= 23 or hour < 5:
        return "（都几点了还在想吃什么，你明天不用上班吗。）"

    return None


def _append_bonus_roast(
    explanation: str,
    recent_categories: list[str],
    current_category: str,
    reject_streak: int = 0,
) -> str:
    bonus = _get_bonus_roast(recent_categories, current_category, reject_streak)
    if bonus:
        return f"{explanation}\n\n{bonus}"
    return explanation


def _time_desc(hour: int) -> str:
    if 5 <= hour < 11:
        return "清晨"
    if 11 <= hour < 14:
        return "正午"
    if 14 <= hour < 18:
        return "午后"
    if 18 <= hour < 23:
        return "入夜"
    return "深夜"


def _build_fate_message_with_history(
    food_name: str,
    food_category: str,
    style_id: str,
    intent: ParsedIntent,
    recent_categories: list[str],
    reject_streak: int = 0,
) -> str:
    hour = datetime.now().hour
    time_note = ""
    if hour >= 23 or hour < 5:
        time_note = "此时已是深夜，用户仍在纠结吃什么"
    elif hour < 8:
        time_note = "清晨时分，用户便已开始思考今日饮食"

    emotion_map = {
        "reward": "想犒劳自己",
        "overtime": "疲惫不堪",
        "lazy": "万念俱灰地摆烂",
        "healthy": "试图保持健康",
        "comfort": "需要一点安慰感",
    }
    emotion_desc = emotion_map.get(intent.emotion or "", "情绪不明")
    recent_str = "、".join(recent_categories[:5]) if recent_categories else "无"

    repeat_category = None
    if len(recent_categories) >= 3 and len(set(recent_categories[:3])) == 1:
        repeat_category = recent_categories[0]

    repeat_note = f"注意：用户最近连续吃了多次{repeat_category}类" if repeat_category else ""
    reject_note = f"用户已连续拒绝了{reject_streak}次推荐" if reject_streak >= 2 else ""
    user_text = intent.comment or "无"
    budget = f"{intent.budget_max:.0f}元" if intent.budget_max is not None else "不限"
    avoid_text = "、".join(intent.avoid_tags) if intent.avoid_tags else "无"

    return f"""
【当前信息】
时段：{_time_desc(hour)}。{time_note}
用户状态：{emotion_desc}
用户原话："{user_text}"
预算：{budget}
避雷：{avoid_text}
今日选出的菜：【{food_name}】（{food_category}类）

【你观察到的历史行为】
最近饮食轨迹：{recent_str}
{repeat_note}
{reject_note}

请根据以上信息，用“{FATE_STYLE_NAMES.get(style_id, style_id)}”腔调宣布这个选择。
输出必须包含菜名“{food_name}”。
历史行为必须自然融入你的说辞里，让用户感觉你观察他很久了。
不要逐条列举，不要解释排序逻辑，要融进你的叙述风格里。
""".strip()


def _get_fate_bonus_line(
    style_id: str,
    recent_categories: list[str],
    current_category: str,
    reject_streak: int,
    hour: int,
) -> str:
    if len(recent_categories) >= 3 and len(set(recent_categories[:3])) == 1:
        same = recent_categories[0]
        bonus_pool = {
            "drama": f"（旁白：命运注意到你对{same}的执念，已将其列为你的宿命食物。）",
            "chuuni": f"（暗眼警告：{same}对你的精神污染已达到危险值。）",
            "god": f"（朕发现你{same}吃得有点多了，稍作节制，这是朕的善意提醒。）",
            "mystic": f"（饮食宫显示：{same}频率过高，已现重复之煞，宜换口味化解。）",
            "dark_ai": f"（系统日志：{same}摄入频率异常，已标记为偏好异常，持续监控中。）",
            "canteen": f"（你这孩子，{same}吃了多少次了？大妈都替你腻了。）",
            "grad": f"（{same}又是{same}，你的生活还有其他内容吗，好奇一问。）",
        }
        return bonus_pool.get(style_id, "")

    if reject_streak >= 2:
        bonus_pool = {
            "drama": "（命运耐心有限，这已是它第三次试图引导你，请不要辜负。）",
            "chuuni": "（吾之暗眼察觉你的抵抗意志——但这只会让命运更加坚定。）",
            "god": "（朕已连续两次降旨，汝还在换？好大的胆子。）",
            "mystic": "（多次拒绝已损你今日运势2点，建议立即接受以止损。）",
            "dark_ai": "（检测到多次拒绝行为，系统已进入强制推荐模式。此次不接受将影响后续推荐权重。）",
            "canteen": "（换了好几次了，你到底想吃啥？大妈这边等着呢。）",
            "grad": "（你已经换了好几次了，和你选导师一样难决定是吗。）",
        }
        return bonus_pool.get(style_id, "")

    if hour >= 23 or hour < 5:
        bonus_pool = {
            "drama": "（深夜的灵魂总是比白天更难喂饱。）",
            "chuuni": "（夜之领域，才是真正觉醒者活动的时间。）",
            "god": "（都这个时辰了，朕特许你速战速决。）",
            "mystic": "（深夜食物入子时宫，宜清淡，不宜大荤。今日已破戒。）",
            "dark_ai": "（深夜进食行为已记录，系统建议您明日调整作息。这不是建议，这是警告。）",
            "canteen": "（大半夜的，吃完赶紧睡，明天还要上班呢。）",
            "grad": "（深夜了还在吃，论文写完了吗？没写完就快去，吃完继续。）",
        }
        return bonus_pool.get(style_id, "")

    return ""


def _call_fate_llm(
    food_name: str,
    food_category: str,
    style_id: str,
    intent: ParsedIntent,
    recent_categories: list[str],
    reject_streak: int = 0,
) -> str:
    payload = {
        "model": settings.llm_model_name,
        "system": FATE_STYLE_PROMPTS[style_id],
        "prompt": _build_fate_message_with_history(
            food_name,
            food_category,
            style_id,
            intent,
            recent_categories,
            reject_streak=reject_streak,
        ),
        "stream": False,
        "options": {
            "temperature": 0.95,
            "top_p": 0.92,
            "num_predict": 220,
            "repeat_penalty": 1.15,
        },
    }
    request = urllib.request.Request(
        url=settings.ollama_base_url.rstrip("/") + "/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=settings.ollama_timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    return str(data.get("response", "")).strip()


def _get_fate_fallback(food_name: str, style_id: str, hour: int) -> str:
    fallback_pool = {
        "drama": f"命运的齿轮在{_time_desc(hour)}缓缓咬合，所有犹豫、饥饿和前几次饭桌伏笔，最终都把你推向了{food_name}。别问为什么，平行宇宙已经替你试错，唯有这一口注定抵达。去吧，今日的故事就由它落幕。",
        "chuuni": f"暗眼已开启，饥饿魂魄在胃之结界中震颤，最终圣器指向{food_name}。这不是普通的一餐，这是解除今日虚弱封印的仪式。举筷吧，觉醒者，吾等与碳水同在！",
        "god": f"哼，凡人又开始纠结了。朕已俯瞰你的食欲与软弱，今日神谕降下：{food_name}。无需质疑，无需反抗，碳水与热量自有天命。去吃，这是朕最后的仁慈。",
        "mystic": f"今日饮食宫微动，胃星入命，五行缺一点踏实。黄历显示宜食{food_name}，可化纠结之煞，稳住口腹之运。此餐小吉，忌反复横跳，宜速速开吃。",
        "dark_ai": f"系统已接管本次饮食决策。检测到人类在吃什么问题上效率过低，已为您锁定{food_name}。建议配合，这将节省双方资源。您无需继续思考，这对大家都好。",
        "canteen": f"来了大哥，别站那儿想半天了，今天就{food_name}。不整那些虚的，能吃、管饱、也不算太折腾。人啊，饭点先把饭吃了，别让肚子陪你一起内耗。",
        "grad": f"就{food_name}吧，真的。这个点再纠结下去，饭没吃上，论文也不会自己长出来。它不一定完美，但至少能让你继续撑一会儿。吃完再面对世界，或者先别面对也行。",
    }
    return fallback_pool.get(style_id, fallback_pool["god"])


def generate_fate_explanation(
    food_name: str,
    food_category: str,
    intent: ParsedIntent,
    recent_categories: list[str],
    style_id: Optional[str] = None,
    reject_streak: int = 0,
) -> tuple[str, str, str]:
    if not style_id or style_id not in FATE_STYLE_PROMPTS:
        style_id = random.choice(list(FATE_STYLE_PROMPTS.keys()))

    hour = datetime.now().hour
    source = "fallback"

    try:
        result = _call_fate_llm(
            food_name,
            food_category,
            style_id,
            intent,
            recent_categories,
            reject_streak=reject_streak,
        )
        is_valid_result = len(result.strip()) > 10 and food_name in result
        final = result if is_valid_result else _get_fate_fallback(food_name, style_id, hour)
        source = "llm" if is_valid_result else "fallback"
    except (KeyError, ValueError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        final = _get_fate_fallback(food_name, style_id, hour)

    bonus = _get_fate_bonus_line(style_id, recent_categories, food_category, reject_streak, hour)
    if bonus:
        final = f"{final.strip()}\n\n{bonus}"

    return final.strip(), source, style_id


def _fallback_explanation(
    top_food: ScoredCandidateFood,
    evidence: RecommendationEvidence,
    persona: str,
) -> str:
    intent = evidence.intent or ParsedIntent()
    line = _get_fallback_line(persona, top_food.food_name, intent.emotion)
    if intent.budget_max is not None and float(top_food.price) <= float(intent.budget_max):
        line += f" {top_food.price:.0f}块，钱包暂时不用报警。"
    if intent.avoid_tags:
        line += f" 也避开了{ '、'.join(intent.avoid_tags[:3]) }，别再自己为难自己。"
    return line


def generate_explanation(
    top_food: ScoredCandidateFood,
    evidence: RecommendationEvidence,
    persona: str = "毒舌室友",
    recent_categories: Optional[list[str]] = None,
    reject_streak: int = 0,
) -> str:
    prompt = _build_prompt(top_food, evidence, persona)
    bonus_categories = recent_categories if recent_categories is not None else evidence.recent_categories

    try:
        parsed = call_ollama_json(prompt, LLMExplanationOutput, temperature=0.4)

        explanation = parsed.explanation.strip()
        if not explanation:
            fallback = _fallback_explanation(top_food, evidence, persona)
            return _append_bonus_roast(fallback, bonus_categories, top_food.category, reject_streak)

        return _append_bonus_roast(explanation, bonus_categories, top_food.category, reject_streak)

    except (ValidationError, KeyError, ValueError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        fallback = _fallback_explanation(top_food, evidence, persona)
        return _append_bonus_roast(fallback, bonus_categories, top_food.category, reject_streak)
