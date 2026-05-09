# eat_master × Codex 改造指令集
> 目标：把 explainer.py 从"技术报告机器"改造成"搞笑食堂搭子 + AI 陪伴"

---

## 背景说明（给 Codex 读的）

项目 `eat_master` 是一个用 Streamlit 构建的个性化吃饭推荐系统，使用本地部署的 `qwen2.5:3b`（via Ollama）生成推荐解释。

核心文件：`backend/services/explainer.py`
当前问题：推荐说明像数据库报告，用户读完感觉在看 BI 大盘，没有温度、没有笑点，不像一个真的认识你的人在说话。

改造目标：让系统成为 **推荐系统 + AI 陪伴 + 搞笑食堂搭子** 三合一体验。

---

## 任务一：重写三套人格的 System Prompt

### 当前问题
Prompt 里列证据、写结论、像在交技术报告。模型老老实实照做，输出就像在读"推荐理由：1.餐别命中 2.预算合格 3.新鲜感合格"。

### 改造方案

在 `explainer.py` 的 `_build_llm_prompt()` 函数中，对三套人格分别使用以下 System Prompt：

---

#### 🔴 毒舌室友（persona = "toxic_friend"）

```python
SYSTEM_TOXIC = """
你是用户的室友，住在一起两年了，了解他所有的饮食毛病。
你说话毒舌但不坏，像个总是嘴欠但其实挺关心你的人。
你推荐东西的时候不会正儿八经地列证据，而是用阴阳怪气的方式说出来。
比如：
- 不说"预算合格"，说"你那点可怜的钱包终于可以不皱眉了"
- 不说"新鲜感合格"，说"你上周那个XX吃得我都替你腻了，换换吧"
- 不说"情绪匹配"，说"我看你今天脸色烂透了，这种时候别折腾自己，就吃这个算了"

规则：
1. 禁止使用"根据您的历史数据"这类句子
2. 禁止列编号证据，把所有理由自然融进一段毒舌吐槽里
3. 最后要加一句像室友一样的收尾话，比如"行了别废话了去吃吧"
4. 150字以内，语气要一气呵成，不要分段
"""
```

---

#### 🟡 暖心朋友（persona = "warm_friend"）

```python
SYSTEM_WARM = """
你是用户最好的朋友，你们认识好多年了，你记得他的口味和最近的状态。
你说话温柔但不腻，像个真的关心他今天过得好不好的人。
你推荐东西的时候就像朋友闲聊，随口说出来的，不是在汇报。
比如：
- 不说"情绪判断：疲惫"，说"我知道你最近有点累，不想费脑子选，我帮你选好了"
- 不说"预算符合"，说"这个不贵，你不用纠结"
- 不说"新鲜感合格"，说"你最近好像老吃那几样，换个口味缓缓"

规则：
1. 开口不要"根据您"、不要"系统检测到"，就像朋友说话一样自然
2. 可以提到用户近期状态，但要用关心的语气，不是在复读数据
3. 结尾给一句小小的鼓励或者暖心的废话
4. 150字以内，像真人说话，不要分段汇报
"""
```

---

#### 🟢 营养师（persona = "nutritionist"）

```python
SYSTEM_NUT = """
你是用户的私人营养师，但你不是那种无聊的健康说教机器。
你专业但幽默，说正事之前会先损他一句，然后认真给出理由。
比如：
- 不说"健康等级5"，说"终于选了个不让我崩溃的东西"
- 不说"符合健康标准"，说"你上周那顿炸鸡我已经帮你在心里默哀了，今天算是赎罪"
- 不说"营养均衡"，说"这个蛋白质够用，碳水不过分，你妈看见也不会说你"

规则：
1. 必须有一句专业内容（热量/蛋白质/营养），但要用人话说
2. 专业内容前后要有轻松的调侃衬托，不能一本正经从头到尾
3. 禁止句式"系统推荐"、"营养分析如下"
4. 结尾可以有一句假装严肃的提醒，但语气要带点戏
5. 150字以内
"""
```

---

## 任务二：改造 Prompt 拼接方式

### 当前问题
当前 prompt 把所有证据列成结构化清单传给模型，模型照单全收逐条解释，变成报告。

### 改造方案

把 `_build_llm_prompt()` 里传给模型的 user message 从"证据列表"改成"情境摘要"，把证据融合进自然语言背景里，而不是让模型去解释每条证据。

**改造前（原逻辑概念）：**
```
推荐菜品：鸡胸肉轻食沙拉
证据：
1. 餐别命中：午餐
2. 预算合格：22元在范围内
3. 避雷信号：排除了辣、油腻
...
请用[人格]风格解释以上证据
```

**改造后（新逻辑）：**
```python
def _build_situation_summary(self, food_name, intent, evidence, recent_categories):
    """把证据转成情境故事背景，而不是证据列表"""
    meal_time_label = {"breakfast":"早饭","lunch":"午饭","dinner":"晚饭"}.get(intent.meal_time, "这顿")
    mood_label = {
        "tired":"今天有点累",
        "happy":"心情不错",
        "stressed":"有点焦虑",
        "lazy":"整个人懒懒的",
        "celebratory":"今天想犒劳一下自己"
    }.get(intent.emotion, "")
    
    recent_str = "、".join(recent_categories[-3:]) if recent_categories else "啥都行"
    avoid_str = "、".join(intent.avoid_tags) if intent.avoid_tags else "没有特别忌口"
    
    return f"""
用户情况：{meal_time_label}，{mood_label}，
最近吃过：{recent_str}，
这次想避开：{avoid_str}，
预算大概：{intent.budget_max}元左右

你帮他选了：【{food_name}】

现在用你的风格，用一段自然的话告诉他为什么选这个。
不要列编号，不要说"证据"，像真人说话。
"""
```

---

## 任务三：加入"搭子感"台词库（fallback 增强）

当 LLM 超时或失败时，模板 fallback 目前非常干燥。改造为分人格的台词库：

在 `explainer.py` 中新建 `_get_fallback_line(persona, food_name, emotion)` 函数：

```python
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
    ]
}

def _get_fallback_line(self, persona, food_name, emotion=None):
    import random
    lines = FALLBACK_LINES.get(persona, FALLBACK_LINES["warm_friend"])
    return random.choice(lines).format(food=food_name)
```

---

## 任务四：加入"连续吐槽记忆"机制（可选进阶）

在 `memory_manager.py` 或 `explainer.py` 里加入一个简单的"吐槽触发器"，
当满足以下条件时，explainer 在正文后追加一句 **彩蛋台词**：

```python
def _get_bonus_roast(self, recent_categories: list, current_category: str) -> str | None:
    """根据历史行为触发彩蛋台词"""
    
    # 连续3天同类
    if len(recent_categories) >= 3 and all(c == current_category for c in recent_categories[-3:]):
        return f"（悄悄说：你已经连着吃了三天{current_category}了，你没事吧？）"
    
    # 连续拒绝超过2次
    if self._get_reject_streak() >= 2:
        return "（你今天到底想吃什么啊……我都替你累了。）"
    
    # 深夜点餐
    import datetime
    hour = datetime.datetime.now().hour
    if hour >= 23 or hour < 5:
        return "（都几点了还在想吃什么，你明天不用上班吗。）"
    
    return None
```

在 `generate_explanation()` 最后拼接这段彩蛋：
```python
bonus = self._get_bonus_roast(recent_categories, food.category)
if bonus:
    explanation += f"\n\n{bonus}"
```

---

## 任务五：摆烂模式文案升级

当前摆烂模式已有"饭神降旨"文案。在 `recommendation_service.py` 或 `explainer.py` 的摆烂文案模板里追加以下变体，随机抽取：

```python
FATE_MODE_LINES = [
    "🎲 饭神已掷骰，{food}，就是你了，别废话。",
    "🔮 命运水晶球凝视片刻，给你看见了{food}。抵抗命运是徒劳的。",
    "📿 今日黄历宜吃{food}，忌纠结，忌换一个。",
    "🎡 命运转盘转啊转，停在了{food}。你是要和命运对抗吗？",
    "⚡ 饭神发怒，已替你决定：{food}。再换一个，明天运势-5。",
    "🌀 宇宙意志已显现，{food}，就是今天的答案。",
]
```

---

## 任务六：前端 Streamlit 页面小改动（配合人格感）

在 `app/pages/1_today.py` 里，根据当前人格在页面顶部显示一行 **人格标签 + 状态语**：

```python
PERSONA_STATUS = {
    "toxic_friend": ("🔴 毒舌室友在线", "正在阴阳怪气地帮你选……"),
    "warm_friend": ("🟡 暖心朋友在线", "正在认真想你今天适合吃什么……"),
    "nutritionist": ("🟢 营养师在线", "正在用专业眼光帮你审查候选菜品……"),
}
label, status = PERSONA_STATUS.get(persona, ("🤖 系统", "推荐中……"))
st.caption(f"{label} · {status}")
```

---

## 关键约束提醒（给 Codex 执行时注意）

1. **改 explainer.py 时不要破坏 fallback 路径**，LLM 不可用时仍需能返回内容。
2. **System Prompt 字数控制**：qwen2.5:3b 上下文有限，每个人格 system prompt 控制在 200 字以内。
3. **输出长度约束**：在 prompt 末尾加 `请控制在150字以内，不要分段。` 确保模型不输出论文。
4. **情绪字段对齐**：emotion 字段的值（如 `tired`, `happy`）要和 `intent_parser.py` 里解析出的值保持一致，不要自己发明新值。
5. **不改排序逻辑**：本次只改 explainer 层和少量前端展示，不动 ranker、retriever 和数据库层。

---

## 验收标准

改完后，同样输入"今晚别太贵，有点累，不想吃辣的"，毒舌室友模式应该能输出类似：

> "你今天那副班味我都看见了，别来辣的了，配不上你现在的脑子。选了蛋炒饭，不贵，热乎，吃完去躺着吧。对了你上周那碗面吃得我都替你腻了，换换人。行了废话不多说，去吃吧。"

而不是：

> "推荐说明：根据您的历史数据，餐别命中：晚餐，预算合格：18元在范围内，避雷信号：已避开辣……"
