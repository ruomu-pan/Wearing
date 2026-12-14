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

## P0-P4 运行时分层

当前代码将 Agent 进一步拆成五层：

```text
HTTP/Conversation API
  -> RecommendationApplicationService   # 线程、幂等、配额、事务
  -> LangGraph Recommendation Graph      # 可恢复业务状态
       -> Context Subgraph               # 有界工具调用
  -> AgentContext                        # session/用户/run 等运行时依赖
  -> PostgreSQL Checkpointer             # 节点级状态快照
```

### 状态与 Checkpoint

- `AgentState` 只声明可序列化字段；ORM 对象、`AsyncSession` 和客户端不进入 State。
- `wardrobe_snapshot` 保存衣物投影，`profile` 只保存非敏感偏好字段。
- PostgreSQL 使用异步 Checkpointer，SQLite 测试使用内存 saver。
- `thread_id` 标识对话，`run_id` 标识单轮运行，`client_message_id` 用于幂等。
- `active_run_id` 与租约超时避免同一会话并发覆盖；失败请求可以通过 `resume=true`
  从最近 Checkpoint 恢复。
- Checkpoint 和业务表不是同一个事务。业务侧使用 run 状态、幂等键和最终对账，
  不假设二者可以原子提交。

### 上下文生命周期

每次模型调用按以下优先级组装：

1. 当前排除项、必需层位、目标日期和真实候选 ID；
2. 当前任务状态；
3. 结构化长期记忆；
4. 滚动会话摘要；
5. 最近若干条原始对话。

`app/agent/memory/context.py` 使用确定性的 Token 估算，在工作预算达到阈值后压缩旧
历史。摘要不会引入模型生成的新事实，硬约束不会被摘要覆盖。图 Checkpoint 中的旧
消息也会通过 `RemoveMessage` 修剪，避免长期会话无限膨胀。

### 工具治理

- 工具注册表描述版本、权限、参数 Schema、是否只读、是否幂等和是否对 Planner 可见。
- Planner 只能调用只读工具；写收藏工具不对 Planner 暴露，并要求 `confirmed=true`。
- 每次工具调用返回统一状态、错误码、版本和耗时，并写入 `tool_execution_records`。
- RAG、天气和数据库工具都只能通过 `ToolRuntime` 中的当前用户上下文访问数据。

### 评测与可观测性

- 推荐 Trace 保存节点 span、RAG Trace、工具轮数、修复轮数、上下文预算和 Checkpoint
  元数据。
- HTTP 访问日志使用 `X-Request-ID`；Agent 运行使用 `trace_id` 和 `run_id` 关联。
- 测试除原有业务单测外，还验证会话隔离、幂等重放、多轮 Checkpoint、上下文压缩、
  工具权限和删除清理。
