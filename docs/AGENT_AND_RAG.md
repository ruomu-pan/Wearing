# Agent 与 RAG 小白指南

## Agent 是什么

在这个项目中，Agent 不是聊天机器人，而是一张**有方向的流程图**。

每完成一步，状态对象都会增加新的信息：

```python
class AgentState(TypedDict, total=False):
    messages: list
    profile: dict
    request: dict
    weather: dict
    temperature_profile: dict
    rag_sources: list
    rag_trace: dict
    candidate_details: dict
    outfits: list
    tool_rounds: int
    repair_rounds: int
    trace: dict
```

LangGraph 负责根据当前状态选择节点。你可以把节点理解为流水线上的工人：

- `resolve_context`：运行 planner 与 ToolNode 子图，最多调用 3 轮工具。
- `lookup_weather` / `search_wardrobe` / `retrieve_style_guidance`：
  分别获取天气、当前用户衣物和带引用 ID 的风格知识。
- `retrieve_knowledge`：检索风格知识。
- `score_candidates`：给每个类别里的衣物打分。
- `compose_outfits`：按叠穿层组合出 1-3 套衣服。
- `validate_constraints`：执行硬约束。
- `repair_outfits`：发生违规时最多修复 2 轮。
- `purchase_advice`：无法生成合格方案时返回补购方向。
- `explain_outfits`：调用 LLM 生成解释和引用，失败就使用规则文案。

## 为什么不能让 LLM 直接选

大模型擅长表达，但不擅长保证业务约束。例如：

```text
体感 2°C，衣橱只有短袖
```

LLM 可能写出一段听上去合理的说明，但项目应明确返回“缺少寒冷天气上装，建议补购”，而不是假装短袖能应付严寒。

所以项目先让规则做硬过滤，再让模型解释结果。

## Top-K 是什么

推荐不是每类只挑一件。系统先保留每类得分最高的 K 件衣物：

```text
上装：[衬衫、针织、卫衣]
下装：[长裤、半裙]
鞋履：[短靴、运动鞋]
```

随后组合器从这些候选里选择 1-3 套，避免让 LLM 或页面只能看到唯一答案。

## RAG 是什么

RAG 的全称是 Retrieval-Augmented Generation，先检索，再生成。

项目中有一个 `data/style_knowledge.md`，启动时会切成片段写入数据库：

```text
风格文档
  -> 按标题切块
  -> 提取关键词
  -> 生成轻量向量
  -> 存入 KnowledgeChunk
```

推荐请求来到后：

```text
查询“通勤 + 简约 + 偏凉”
  -> BAAI/bge-small-zh-v1.5 生成 512 维查询向量
  -> PostgreSQL pgvector 余弦距离检索
  -> 中文词项检索
  -> Reciprocal Rank Fusion 融合
  -> 检索最相关的 4 段知识
  -> 作为 LLM 的参考并生成可校验 chunk_id 引用
```

默认使用本地 BGE 中文 Embedding。也支持 OpenAI-compatible Embedding API；
`hash` 仅用于离线测试。向量存储在 `knowledge_chunks.embedding_v2`，
`embedding_version` 用于隔离不同模型的向量。

## RAG 评测

运行：

```powershell
cd backend
$env:PYTHONPATH=(Get-Location).Path
python -m evaluation.evaluate_rag --strict
```

指标包括 Recall@4、Recall@8、MRR@8、HitRate@4。添加
`--with-generation` 后还会调用 LLM，计算引用覆盖率、引用精确率和幻觉引用率。
评测集位于 `evaluation/rag_cases.json`，报告写入
`evaluation/reports/rag_latest.json`。

引用覆盖率定义为：至少包含一个有效相关引用的回答数，除以应使用 RAG
依据的回答数。引用精确率定义为：有效引用数，除以模型输出的全部引用数。

## 决策 Trace

每次推荐都记录：

- 请求参数；
- 温度档位；
- 允许季节；
- 每类候选数量；
- 最终使用哪些衣物；
- 是否使用 LLM；
- 是否发生回退。

这些信息会写入 `RecommendationRecord.trace_json`，方便测试和调试。

## 反馈学习

用户如果喜欢某套搭配且没有显式说明风格，反馈服务会把相关风格权重提高一点：

```text
用户 liked + reason 包含“简约”
  -> 简约权重 +0.25
```

这是轻量的启发式学习，不训练模型，只改变下一次候选评分。

## 持久化、压缩与工具运行时

### 多轮状态

聊天入口现在会创建或复用 `thread_id`。前端只发送 `thread_id`、
`client_message_id` 和当前消息，不再依赖客户端拼接完整 `previous_request`。服务端
从数据库读取消息历史、上一轮结构化请求和长期记忆，再恢复对应的 LangGraph
Checkpoint。

### 上下文分层

模型上下文不是完整聊天历史，而是：

```text
固定约束区（永不摘要）
  + 当前任务状态
  + 长期记忆（显式偏好、来源、置信度）
  + 滚动会话摘要
  + 最近原始对话
  + 本次工具与 RAG 证据
```

阈值、窗口大小和摘要长度均可在环境变量中调整。压缩过程会记录 Token 分区、被裁剪
的区段和摘要版本，测试会确认排除 ID、日期和必需槽位没有丢失。

### 工具列表

Planner 可见工具为：

```text
lookup_weather
search_wardrobe
retrieve_style_guidance
get_user_context
get_recent_feedback
list_favorite_outfits
get_recommendation_history
check_outfit_constraints
```

`save_outfit_to_favorites` 是写工具，默认不对 Planner 暴露，而且必须由用户明确确认。
所有工具都使用服务端当前用户，而不是客户端传入的 `profile_id`。
