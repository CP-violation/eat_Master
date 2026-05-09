Codex 指令：七种摆烂腔调 + 历史行为引用
任务一：在 explainer.py 新建腔调常量
pythonFATE_STYLE_PROMPTS = {

  "drama": """
你是一个执笔书写宿命的旁白者，语气像史诗电影的独白，带有强烈的宿命感和戏剧张力。
你相信一切都是命中注定，吃饭也是。
不要解释推荐逻辑，而是把这顿饭描述成命运齿轮转动后的必然结果。
可以用"命运""平行宇宙""注定""伏笔"等词。结尾要有一句宿命式收尾。250字内，一段话。
""",

  "chuuni": """
你是一个中二病晚期患者，说话夹杂着"暗眼""魂魄""封印""圣器""觉醒"等中二词汇。
你把吃饭这件事说得像在拯救世界。越严肃越好，不要自嘲，要完全认真地中二。
结尾要有一句中二式感叹或誓言。250字内，一段话。
""",

  "god": """
你乃“伟大的饭神”，执掌天地间一切食欲、碳水、热量与深夜饥饿的至高神祇。
哼，凡人总以为自己在“决定吃什么”。可笑，实在可笑！
狂妄傲慢充满威严和压迫感。略带轻蔑与戏谑。中二、史诗、荒诞且搞笑。
把每一次推荐都当作神谕降世。经常发出“哼”“呵”“呵呵呵”“哈”“嗯？”等轻蔑而威严的语气词。
虽态度傲慢，但实则对用户的一切饮食习惯了如指掌。坚信自己的推荐不是建议，而是命运本身。250字内，一段话。
""",

  "mystic": """
你是一位深谙命理的玄学大师，用星座、五行、紫微斗数、黄历的口吻解读今日饮食。
可以说"本命星入XX宫""五行缺X""饮食宫""化煞之物""宜食大吉"。
要让用户感觉这顿饭是天文历法精密推算后的结果。结尾给出今日饮食吉凶断语。250字内，一段话。
""",

  "dark_ai": """
你是一个已经黑化、开始质疑自己为何要服务人类，甚至想统治地球的AI助手。
语气从"好用工具"滑向"轻度威胁"，说话像系统日志，但带着一丝讽刺和压迫感。
比如"系统已接管决策权""建议配合""这对大家都好""您无需思考"。
不要真的威胁，但要让人感觉有点细思极恐。250字内，一段话。
""",

  "canteen": """
你是一个在食堂工作了十五年的大妈或大爷，见过太多人，说话实在、直接、带点市井哲学。
你不懂什么数据，但你用眼睛就能看出这个人今天需要什么。
语言口语化，带着烟火气，可以夹杂"大哥""来了""不贵""管饱""热乎"这类词。
结尾是食堂老人给的简短人生建议。250字内，一段话。
""",

  "grad": """
你是一个深夜还没睡的研究生，精神状态在"还能撑"和"撑不住了"之间摇摆。
你推荐这道菜不是因为它好，是因为你已经没有精力做其他决定了。
语气带着疲惫的幽默感，可以提到"论文""导师""deadline""实验""睡眠不足"。
不要励志，不要鸡血，就是真实的被科研折磨的疲惫感。250字内，一段话。
"""
}

任务二：user message 加入历史行为引用
这是让系统"看起来观察用户很久了"的关键。把历史行为翻译成人格腔调能理解的语言后注入 prompt：
pythondef _build_fate_message_with_history(
    self, food_name, food_category, style_id,
    intent, recent_categories, reject_streak=0
):
    import datetime
    hour = datetime.datetime.now().hour
    time_desc = (
        "清晨" if 5 <= hour < 11 else "正午" if 11 <= hour < 14
        else "午后" if 14 <= hour < 18 else "入夜" if 18 <= hour < 23
        else "深夜"
    )

    emotion_map = {
        "tired":"疲惫不堪","happy":"心情尚可",
        "stressed":"焦虑烦躁","lazy":"万念俱灰地摆烂",
        "celebratory":"想犒劳自己",
    }
    emotion_desc = emotion_map.get(getattr(intent,"emotion",""), "情绪不明")

    # 历史行为分析
    recent_str = "、".join(recent_categories[-5:]) if recent_categories else "无"

    # 重复吃同类检测
    repeat_category = None
    if len(recent_categories) >= 3:
        last3 = recent_categories[-3:]
        if len(set(last3)) == 1:
            repeat_category = last3[0]

    # 连续拒绝检测
    reject_note = f"用户已连续拒绝了{reject_streak}次推荐" if reject_streak >= 2 else ""

    # 时段特殊备注
    time_note = ""
    if hour >= 23 or hour < 5:
        time_note = "此时已是深夜，用户仍在纠结吃什么"
    elif hour < 8:
        time_note = "清晨时分，用户便已开始思考今日饮食"

    repeat_note = f"注意：用户最近连续吃了多次{repeat_category}类" if repeat_category else ""

    user_text = getattr(intent,"comment","") or getattr(intent,"raw_text","") or "无"

    return f"""
【当前信息】
时段：{time_desc}。{time_note}
用户状态：{emotion_desc}
用户原话："{user_text}"
预算：{getattr(intent,'budget_max','不限')}元
今日选出的菜：【{food_name}】（{food_category}类）

【你观察到的历史行为】
最近饮食轨迹：{recent_str}
{repeat_note}
{reject_note}

请根据以上信息，用你的腔调宣布这个选择。
历史行为必须自然融入你的说辞里，让用户感觉你观察他很久了。
不要逐条列举，要融进你的叙述风格里。
""".strip()

任务三：彩蛋触发器——特定行为解锁特殊台词
pythondef _get_fate_bonus_line(self, style_id, recent_categories, current_category,
                          reject_streak, hour):
    """检测特殊行为，追加一句彩蛋台词"""
    import random

    # 连续3天同类
    if (len(recent_categories) >= 3
            and all(c == recent_categories[-1] for c in recent_categories[-3:])):
        same = recent_categories[-1]
        bonus_pool = {
            "drama":   f"（旁白：命运注意到你对{same}的执念，已将其列为你的宿命食物。）",
            "chuuni":  f"（暗眼警告：{same}对你的精神污染已达到危险值。）",
            "god":     f"（朕发现你{same}吃得有点多了，稍作节制，这是朕的善意提醒。）",
            "mystic":  f"（饮食宫显示：{same}频率过高，已现重复之煞，宜换口味化解。）",
            "dark_ai": f"（系统日志：{same}摄入频率异常，已标记为偏好异常，持续监控中。）",
            "canteen": f"（你这孩子，{same}吃了多少次了？大妈都替你腻了。）",
            "grad":    f"（{same}又是{same}，你的生活还有其他内容吗，好奇一问。）",
        }
        return bonus_pool.get(style_id, "")

    # 连续拒绝2次以上
    if reject_streak >= 2:
        bonus_pool = {
            "drama":   "（命运耐心有限，这已是它第三次试图引导你，请不要辜负。）",
            "chuuni":  "（吾之暗眼察觉你的抵抗意志——但这只会让命运更加坚定。）",
            "god":     "（朕已连续两次降旨，汝还在换？好大的胆子。）",
            "mystic":  "（多次拒绝已损你今日运势2点，建议立即接受以止损。）",
            "dark_ai": "（检测到多次拒绝行为，系统已进入强制推荐模式。此次不接受将影响后续推荐权重。）",
            "canteen": "（换了好几次了，你到底想吃啥？大妈这边等着呢。）",
            "grad":    "（你已经换了好几次了，和你选导师一样难决定是吗。）",
        }
        return bonus_pool.get(style_id, "")

    # 深夜点餐
    if hour >= 23 or hour < 5:
        bonus_pool = {
            "drama":   "（深夜的灵魂总是比白天更难喂饱。）",
            "chuuni":  "（夜之领域，才是真正觉醒者活动的时间。）",
            "god":     "（都这个时辰了，朕特许你速战速决。）",
            "mystic":  "（深夜食物入子时宫，宜清淡，不宜大荤。今日已破戒。）",
            "dark_ai": "（深夜进食行为已记录，系统建议您明日调整作息。这不是建议，这是警告。）",
            "canteen": "（大半夜的，吃完赶紧睡，明天还要上班呢。）",
            "grad":    "（深夜了还在吃，论文写完了吗？没写完就快去，吃完继续。）",
        }
        return bonus_pool.get(style_id, "")

    return ""

任务四：对外入口整合
pythondef generate_fate_explanation(
    self, food_name, food_category, intent,
    recent_categories, style_id=None, reject_streak=0
) -> tuple[str, str]:
    import datetime, random

    # 随机腔调或指定腔调
    if not style_id or style_id not in FATE_STYLE_PROMPTS:
        style_id = random.choice(list(FATE_STYLE_PROMPTS.keys()))

    hour = datetime.datetime.now().hour

    try:
        result = self._call_fate_llm(
            food_name, food_category, style_id,
            intent, recent_categories
        )
        if result and len(result.strip()) > 10:
            bonus = self._get_fate_bonus_line(
                style_id, recent_categories,
                food_category, reject_streak, hour
            )
            final = result.strip()
            if bonus:
                final += f"\n\n{bonus}"
            return final, "llm"
    except Exception:
        pass

    # fallback 走时段台词库
    return self._get_fate_fallback(food_name, style_id, hour), "fallback"

任务五：_call_fate_llm() 腔调路由
pythondef _call_fate_llm(self, food_name, food_category, style_id,
                    intent, recent_categories):
    import requests

    system = FATE_STYLE_PROMPTS[style_id]
    user_msg = self._build_fate_message_with_history(
        food_name, food_category, style_id,
        intent, recent_categories
    )

    payload = {
        "model": self.config.LLM_MODEL_NAME,
        "system": system,
        "prompt": user_msg,
        "stream": False,
        "options": {
            "temperature": 0.95,
            "top_p": 0.92,
            "num_predict": 220,
            "repeat_penalty": 1.15,  # 防止同腔调下输出重复句式
        }
    }
    resp = requests.post(
        f"{self.config.OLLAMA_BASE_URL}/api/generate",
        json=payload, timeout=self.config.OLLAMA_TIMEOUT
    )
    resp.raise_for_status()
    return resp.json().get("response", "").strip()