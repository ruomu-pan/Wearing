# Agent 与 RAG 小白指南

## Agent 是什么

在这个项目中，Agent 不是聊天机器人，而是一张**有方向的流程图**。

每完成一步，状态对象都会增加新的信息：

```python
class AgentState(TypedDict, total=False):
    profile: dict
    request: dict
    weather: dict
    temperature_profile: dict
    rag_sources: list
    candidate_details: dict
    outfits: list
    trace: dict
```

LangGraph 负责按顺序调用这些节点。你可以把节点理解为流水线上的工人：

- `load_context`：读取用户和目标，获取天气。
- `retrieve_knowledge`：检索风格知识。
- `score_candidates`：给每个类别里的衣物打分。
- `compose_outfits`：按叠穿层组合出 1-3 套衣服。
- `explain_outfits`：调用 LLM 生成解释，失败就使用规则文案。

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
  -> 关键词匹配 + 向量相似度
  -> 检索最相关的 4 段知识
  -> 作为 LLM 的参考
```

默认使用一个无需下载模型的本地哈希向量。要使用更强的语义检索时，可以替换为 `sentence-transformers` 或接入外部 embedding API。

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
