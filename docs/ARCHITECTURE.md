# 系统架构

## 总览

AIWardrobe Pro 将一次推荐拆成多个职责独立的阶段：

```mermaid
flowchart LR
  UI["Next.js 前端"] --> API["FastAPI /api"]
  API --> G["LangGraph Agent"]
  G --> W["天气服务"]
  G --> DB["SQLAlchemy + SQLite/PostgreSQL"]
  G --> RAG["风格知识检索"]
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
load_context
  -> retrieve_knowledge
  -> score_candidates
  -> compose_outfits
  -> explain_outfits
  -> END
```

每个节点都只读取和写入明确的状态字段。这样可以单独测试每一个节点，也可以把 RAG、评分或 LLM 替换成其他实现。

## 数据流

推荐请求：

```text
profile + location + goal + top_k + max_outfits
  -> 天气
  -> 风格偏好
  -> RAG 风格知识
  -> 衣橱候选中硬过滤
  -> 每类保留 Top-K 并打分
  -> 按叠穿层组合
  -> LLM 解释
  -> 决策 Trace
```

## 隐私边界

身高、体重和三围字段只在使用者明确授权后进入购买建议模块。LLM Prompt 默认不包含三围，只在本地规则中生成简短、不含具体数值的提示。
