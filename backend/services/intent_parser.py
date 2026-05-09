import json
import re
import urllib.error
from typing import List, Optional

from pydantic import BaseModel, Field, ConfigDict, ValidationError

from backend.schemas import ParsedIntent
from backend.services.llm_client import call_ollama_json


class LLMIntentOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    meal_time: Optional[str] = Field(
        default=None,
        description="仅允许 breakfast/lunch/dinner/night 之一；如果无法判断则为 null"
    )
    budget_min: Optional[float] = Field(
        default=None,
        description="预算下限，没有就填 null"
    )
    budget_max: Optional[float] = Field(
        default=None,
        description="预算上限，没有就填 null"
    )
    prefer_tags: List[str] = Field(
        default_factory=list,
        description="偏好标签列表，例如 热食、清淡、高满足感、辣"
    )
    avoid_tags: List[str] = Field(
        default_factory=list,
        description="避免标签列表，例如 冷食、面类、辣、轻食类"
    )
    emotion: Optional[str] = Field(
        default=None,
        description="可选值：reward / overtime / lazy / healthy / comfort / null"
    )
    comment: Optional[str] = Field(
        default=None,
        description="对用户输入的简短归纳，可为空"
    )


def _build_prompt(user_text: str) -> str:
    schema_str = json.dumps(LLMIntentOutput.model_json_schema(), ensure_ascii=False, indent=2)

    return f"""
你是一个“吃饭决策系统”的意图解析器。
你的任务是把用户输入解析成结构化 JSON。
你必须严格遵守下面的 JSON Schema。
不要输出解释，不要输出 markdown，不要输出代码块，只输出 JSON。

JSON Schema:
{schema_str}

规则：
1. meal_time 只能是 breakfast / lunch / dinner / night / null
2. budget_min 和 budget_max 必须是数字或 null
3. prefer_tags 和 avoid_tags 必须是字符串数组
4. emotion 只能是 reward / overtime / lazy / healthy / comfort / null
5. 如果用户说“别太贵”“便宜点”，budget_max 可推断为 25
6. 如果用户说“想奖励自己”，emotion 可设为 reward
7. 如果用户说“加班”“下班晚”，emotion 可设为 overtime
8. 如果用户说“摆烂”“懒得选”，emotion 可设为 lazy
9. 如果用户说“想吃点安慰感”“治愈一点”，emotion 可设为 comfort
10. 如果无法判断，就填 null 或空数组

用户输入：
{user_text}
""".strip()


def _normalize_meal_time(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None

    value = value.strip().lower()

    mapping = {
        "breakfast": "breakfast",
        "早餐": "breakfast",
        "早饭": "breakfast",
        "早上": "breakfast",
        "早晨": "breakfast",
        "上午": "breakfast",
        "lunch": "lunch",
        "午餐": "lunch",
        "午饭": "lunch",
        "中午": "lunch",
        "dinner": "dinner",
        "晚餐": "dinner",
        "晚饭": "dinner",
        "傍晚": "dinner",
        "今晚": "dinner",
        "night": "night",
        "夜宵": "night",
        "宵夜": "night",
    }
    return mapping.get(value, value if value in ["breakfast", "lunch", "dinner", "night"] else None)


def _normalize_emotion(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None

    value = value.strip().lower()

    mapping = {
        "reward": "reward",
        "奖励自己": "reward",
        "overtime": "overtime",
        "加班": "overtime",
        "lazy": "lazy",
        "摆烂": "lazy",
        "healthy": "healthy",
        "健康": "healthy",
        "comfort": "comfort",
        "安慰": "comfort",
        "治愈": "comfort",
    }
    return mapping.get(value, value if value in ["reward", "overtime", "lazy", "healthy", "comfort"] else None)


def _dedupe_keep_order(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        x = str(item).strip()
        if not x:
            continue
        if x not in seen:
            seen.add(x)
            result.append(x)
    return result


def _extract_budget_max(text: str) -> Optional[float]:
    cheap_words = ["别太贵", "便宜点", "实惠点", "省钱", "不贵"]
    if any(word in text for word in cheap_words):
        return 25

    patterns = [
        r"预算\s*(\d+(?:\.\d+)?)",
        r"(\d+(?:\.\d+)?)\s*(?:元|块)?\s*(?:以内|以下|内)",
        r"不(?:要|超过|超)\s*(\d+(?:\.\d+)?)\s*(?:元|块)?",
        r"控制在\s*(\d+(?:\.\d+)?)\s*(?:元|块)?",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return float(match.group(1))
    return None


def _apply_text_overrides(intent: ParsedIntent, user_text: str) -> ParsedIntent:
    text = user_text.strip()
    prefer_tags = list(intent.prefer_tags)
    avoid_tags = list(intent.avoid_tags)

    if intent.budget_max is None:
        intent.budget_max = _extract_budget_max(text)

    if any(word in text for word in ["热的", "热食", "热乎", "暖胃", "热乎点"]):
        prefer_tags.append("热食")
    if "清淡" in text:
        prefer_tags.append("清淡")
    if any(word in text for word in ["满足感", "顶饱", "管饱", "主食"]):
        prefer_tags.append("高满足感")

    if any(word in text for word in ["不想吃冷的", "别冷", "不要冷"]):
        avoid_tags.append("冷食")
    if "不想吃面" in text or "别吃面" in text or "不要面" in text or "刚吃面" in text:
        avoid_tags.append("面类")
    if "吃腻面" in text or "面吃腻" in text or "总是牛肉面" in text or "老是牛肉面" in text:
        avoid_tags.extend(["面类", "粉面类"])
    if "不吃辣" in text or "别辣" in text or "不要辣" in text:
        avoid_tags.append("辣")

    if "中午" in text and intent.meal_time is None:
        intent.meal_time = "lunch"
    if any(word in text for word in ["今晚", "晚上", "晚饭", "晚餐"]) and not any(word in text for word in ["夜宵", "宵夜"]):
        intent.meal_time = "dinner"
    if any(word in text for word in ["夜宵", "宵夜"]):
        intent.meal_time = "night"

    if intent.emotion is None:
        if "奖励自己" in text:
            intent.emotion = "reward"
        elif "加班" in text or "下班晚" in text:
            intent.emotion = "overtime"
        elif "摆烂" in text or "懒得选" in text:
            intent.emotion = "lazy"
        elif "健康" in text or "轻负担" in text:
            intent.emotion = "healthy"
        elif "治愈" in text or "安慰" in text:
            intent.emotion = "comfort"

    intent.prefer_tags = _dedupe_keep_order(prefer_tags)
    intent.avoid_tags = _dedupe_keep_order(avoid_tags)
    return intent


def _fallback_rule_parser(user_text: str) -> ParsedIntent:
    text = user_text.strip()

    meal_time = None
    budget_min = None
    budget_max = None
    prefer_tags = []
    avoid_tags = []
    emotion = None

    if "早餐" in text or "早饭" in text or "早上" in text or "早晨" in text or "上午" in text:
        meal_time = "breakfast"
    elif "午饭" in text or "午餐" in text or "中午" in text:
        meal_time = "lunch"
    elif "晚饭" in text or "晚餐" in text or "今晚" in text or "傍晚" in text:
        meal_time = "dinner"
    elif "夜宵" in text or "宵夜" in text:
        meal_time = "night"

    if "别太贵" in text or "便宜点" in text:
        budget_max = 25
    elif "30以内" in text or "预算30" in text:
        budget_max = 30
    elif "20以内" in text or "预算20" in text:
        budget_max = 20

    if "不想吃冷的" in text or "热的" in text or "热食" in text or "热乎" in text:
        prefer_tags.append("热食")
    if "清淡" in text:
        prefer_tags.append("清淡")
    if "治愈" in text or "安慰" in text or "暖胃" in text:
        prefer_tags.append("治愈")
    if "满足感" in text or "顶饱" in text or "主食" in text:
        prefer_tags.append("高满足感")

    if "不想吃冷的" in text:
        avoid_tags.append("冷食")
    if "昨天刚吃面" in text or "刚吃面" in text or "不想吃面" in text or "别吃面" in text or "不要面" in text:
        avoid_tags.append("面类")
    if "吃腻面" in text or "面吃腻" in text or "总是牛肉面" in text or "老是牛肉面" in text:
        avoid_tags.append("面类")
        avoid_tags.append("粉面类")
    if "不吃辣" in text or "别辣" in text:
        avoid_tags.append("辣")

    if "奖励自己" in text:
        emotion = "reward"
    elif "加班" in text:
        emotion = "overtime"
    elif "摆烂" in text:
        emotion = "lazy"

    if meal_time is None:
        meal_time = "dinner"

    return _apply_text_overrides(ParsedIntent(
        meal_time=meal_time,
        budget_min=budget_min,
        budget_max=budget_max,
        prefer_tags=_dedupe_keep_order(prefer_tags),
        avoid_tags=_dedupe_keep_order(avoid_tags),
        emotion=emotion,
        comment=text,
    ), user_text)


def parse_intent(user_text: str) -> ParsedIntent:
    prompt = _build_prompt(user_text)

    try:
        parsed = call_ollama_json(prompt, LLMIntentOutput, temperature=0.0)

        meal_time = _normalize_meal_time(parsed.meal_time)
        emotion = _normalize_emotion(parsed.emotion)

        result = ParsedIntent(
            meal_time=meal_time or "dinner",
            budget_min=parsed.budget_min,
            budget_max=parsed.budget_max,
            prefer_tags=_dedupe_keep_order(parsed.prefer_tags),
            avoid_tags=_dedupe_keep_order(parsed.avoid_tags),
            emotion=emotion,
            comment=parsed.comment or user_text.strip(),
        )

        return _apply_text_overrides(result, user_text)
    
    except (ValidationError, KeyError, ValueError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        # 真实模型失败时，回退到原来的规则版，保证系统不中断
        return _fallback_rule_parser(user_text)
