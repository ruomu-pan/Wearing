# 系统架构

## 总览

AIWardrobe Pro 将一次推荐拆成多个职责独立的阶段：

```mermaid
flowchart LR
  UI["Next.js 前端"] --> API["FastAPI /api"]
  API --> G["LangGraph Agent"]
  G --> W["天气服务"]
  G --> DB["SQLAlchemy + PostgreSQL"]
  G --> T["有限工具调用循环"]
  T --> RAG["BGE Embedding + pgvector + RRF"]
  G --> S["规则评分"]
  G --> LLM["OpenAI 兼容 LLM"]
  S --> O["Top-K 组合与叠穿"]
  O --> LLM
  O --> RES["1-3 套方案"]
```

## 职责边界

| 层 | 职责 | 不允许做的事 |
| --- | --- | --- |
| 天气服务 | 获取温度与体感 | 自行决定穿什么 |
| RAG | 检索风格、场景、叠穿知识 | 把结果当硬约束 |
| 评分器 | 对温度合规候选打分并保留 Top-K | 把星座或幸运色加入评分 |
| 组合器 | 按层生成 1-3 套方案 | 让不同类别重复使用同一件单品 |
| LLM | 解释已有候选和组合 | 重新筛选、补造不存在的候选 |
| 反馈服务 | 根据用户选择更新风格权重 | 未经授权读取身体数据 |

## Agent 图

后端使用 LangGraph 定义状态图：

```text
resolve_context
  -> planner <-> tools
  -> finalize_context
  -> retrieve_knowledge
  -> score_candidates
  -> compose_outfits
  -> validate_constraints
      -> explain_outfits
      -> repair_outfits -> validate_constraints
      -> purchase_advice
  -> END
```

上下文工具循环最多 3 轮，修复循环最多 2 轮，并受 LangGraph
`recursion_limit` 约束。工具通过 `ToolRuntime` 获取数据库会话和当前用户 ID，
不能跨用户读取衣物。

## 数据流

推荐请求：

```text
profile + location + goal + top_k + max_outfits
  -> 天气/衣橱/知识工具循环
  -> 风格偏好
  -> BGE 查询向量 + pgvector + 词项 RRF
  -> 衣橱候选中硬过滤
  -> 每类保留 Top-K 并打分
  -> 按叠穿层组合
  -> 约束校验与有限修复
  -> LLM 解释与引用校验
  -> 推荐 Trace + RAG Trace
```

## 隐私边界

身高、体重和三围字段只在使用者明确授权后进入购买建议模块。LLM Prompt 默认不包含三围，只在本地规则中生成简短、不含具体数值的提示。
