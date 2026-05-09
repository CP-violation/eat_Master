# eat_master
这是一个决策今天吃什么的小项目，由用户输入信息，如“今晚很累，想吃点方便的”，系统解析意图，再召回候选，再排序再解释，系统根据人格输出推荐的菜品和理由，再将记录保存到数据库，再根据反馈更新历史和偏好，把反馈变成下一轮的推荐和训练数据。

现在项目分成两层：

- `rule` 模式：用规则和启发式打分，保证无模型时也能跑。
- `neural` 模式：用你自己训练的 GRU 小神经网络，根据历史记录、输入文本和候选菜信息学习“用户会不会接受这个推荐”。

## 项目结构

- `app/`：Streamlit 页面
- `backend/services/`：意图解析、候选召回、排序、解释生成
- `db/`：SQLAlchemy 模型和数据库连接
- `training/`：训练样本构造、数据集、GRU 排序模型、训练与评估脚本

## 推荐链路

1. 用户输入一句抱怨或需求，比如“今晚别太贵，想奖励自己，但别来面类了”。
2. `intent_parser` 把文本解析成结构化约束。
3. `retriever` 先从菜品库里筛出可选项。
4. `ranker` 根据历史记录和当前输入打分。
5. `explainer` 用毒舌室友 / 暖心朋友 / 营养师口吻输出一段解释。
6. 用户点击“就吃这个”或“换一个”，系统把反馈继续写回数据库，后面可用来训练模型。

## Embedding 召回

项目现在支持两种候选召回方式：

- `sql`：纯规则 SQL 过滤，简单稳定
- `hybrid` / `embedding`：先做规则过滤，再根据菜品向量和用户意图向量做语义召回

菜品向量默认优先使用 `sentence-transformers`，如果当前环境没有该依赖，会自动退回到字符 n-gram 哈希向量，保证脚本仍然可跑。

## Cross-Encoder 精排

项目现在支持在排序阶段加入 Cross-Encoder 精排：

- `off`：关闭 Cross-Encoder
- `hybrid`：在规则分或 GRU 分基础上，再加入一层 query-candidate 相关性加分

Cross-Encoder 优先尝试加载 `sentence-transformers` 模型；
如果当前环境没有可用模型，就退回到词面重叠的轻量 fallback，仍然保留“精排层”的架构。

## 神经网络排序器

这次补上的模型不是大而空的“训练一个 LLM”，而是更适合入门和本地实验的方案：

- 输入 1：用户文本 + 解析后的意图 + 最近吃过的类别
- 输入 2：候选菜名 + 类别 + 标签 + 描述
- 输入 3：预算差、热食匹配、重复惩罚、情绪 one-hot 等数值特征
- 模型：字符级 Embedding + 双 GRU 编码 + MLP 二分类
- 输出：用户接受该推荐的概率

这个方案很适合学习：

- 怎么把业务问题转成训练样本
- 怎么把文本和结构化特征一起送进神经网络
- 怎么把训练结果接回线上推理链路

## 训练步骤

1. 先积累数据  
   在页面里多做几轮推荐，点“就吃这个”或“换一个”。

2. 也可以直接使用内置训练数据起步  
   项目现在包含 `data/training/sample_ranker_scenarios.json`，里面有多组带正负样本的吃饭场景。`training/build_samples.py` 会自动把这些样本和数据库反馈样本合并，避免冷启动时完全没有训练数据。

3. 导出训练样本检查

```bash
python training/build_samples.py
```

## 从零启动

1. 初始化数据库

```bash
python db/init_db.py
```

2. 导入默认菜品

```bash
python scripts/seed_foods.py
```

3. 计算菜品 embedding

```bash
python scripts/compute_food_embeddings.py
```

4. 配置本地大模型

项目默认通过 Ollama 调用本地 `qwen2.5:3b`，用于意图解析、推荐解释和长期记忆总结。确认 `.env` 中配置如下：

```env
LLM_MODEL_NAME=qwen2.5:3b
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_TIMEOUT=60
```

5. 根据历史和反馈重建长期记忆

```bash
python scripts/rebuild_memory.py
```

6. 启动页面

```bash
streamlit streamlit run app/streamlit_app.py
```

2. 训练模型

```bash
python training/train_ranker.py
```

3. 评估模型

```bash
python training/eval.py
```

4. 启用神经网络排序

在 `.env` 里加入：

```env
RANKER_MODE=neural
RANKER_MODEL_PATH=training/artifacts/gru_ranker.pt
RANKER_VOCAB_PATH=training/artifacts/gru_ranker_vocab.json
```

如果模型文件不存在，系统会自动回退到规则排序。

## 后续很适合你继续学的大模型方向

- 用 LLM 做意图解析、吐槽解释和长期记忆总结，让小神经网络负责真正排序
- 把 `MealHistory` + `RecommendationLog` 扩展成 pairwise ranking 样本
- 给“毒舌室友”做成可学习的人设风格库
- 加入“连续三天都吃太油时，开始阴阳怪气地提醒你”这种搞笑记忆机制
