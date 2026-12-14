# 重要代码演示

## 1. 评分器

文件：`backend/app/services/scoring.py`

```python
def score_item(item, *, allowed_seasons, goal, preferred, weather):
    total = 5.0
    total += 3.0 if is_temperature_compatible(item, allowed_seasons) else 0.0
    total += goal_match_score(item, goal)
    total += style_match_score(item, preferred)
    if item.category == "shoes" and weather.get("condition") in {"雨", "雪"}:
        total += 2.0 if is_waterproof(item) else 0.0
    return total
```

核心思想：分数由确定性的业务条件组成。候选保留 Top-K，而不是只保留最高分一件。

## 2. Agent 图

文件：`backend/app/agent/graph_builder.py`

```python
graph = StateGraph(AgentState, context_schema=AgentContext)
graph.add_node("resolve_context", resolve_context)
graph.add_node("retrieve_knowledge", retrieve_knowledge)
graph.add_node("score_candidates", score_candidates)
graph.add_node("compose_outfits", compose_outfits)
graph.add_node("validate_constraints", validate_constraints)
graph.add_node("repair_outfits", repair_outfits)
graph.add_node("explain_outfits", explain_outfits)
return graph.compile(checkpointer=checkpointer)
```

LangGraph 的节点返回部分状态，框架负责合并状态并按边流转。业务节点位于
`backend/app/agent/nodes/`，数据库 Session 等运行时依赖通过 `AgentContext` 注入，
不会写入 Checkpoint。`graph.py` 仅保留兼容导出。

## 3. Top-K 组合

```python
def _pick_candidate(candidates, used_ids, k):
    for candidate in candidates[:k]:
        if candidate["item_id"] not in used_ids:
            return candidate
    return None
```

同一个方案内不会重复使用同一件单品。不同方案可以复用不同候选。

## 4. RAG 检索

文件：`backend/app/services/rag.py`

```python
fused_ids = reciprocal_rank_fusion(
    vector_ids=vector_ids,
    lexical_ids=lexical_ids,
    k=60,
)
```

生产默认使用 BGE 512 维向量和 pgvector 余弦距离；词项候选先在 SQL 中限定范围，
再与向量排名做 RRF 融合。哈希 Embedding 仅用于离线测试。

## 5. LLM 解释回退

文件：`backend/app/agent/nodes/explanation.py`

```python
class LLMService:
    async def complete_json(self, system, user):
        ...
        content = response.json()["choices"][0]["message"]["content"]
        return _extract_json(content)
```

调用失败时，Agent 图中的 `explain_outfits` 使用规则文案回退。

## 6. 反馈学习

文件：`backend/app/services/feedback.py`

```python
async def update_learned_style(session, profile, reason):
    weights = dict(profile.learned_style_weights or {})
    ...
    weights[style] = weights.get(style, 0.0) + 0.25
```

只有用户没有显式风格偏好时，系统才根据反馈调整启发式权重。

## 7. 身体数据隐私

文件：`backend/app/services/body_profile.py`

```python
def build_body_advice(profile, category):
    if not profile.measurements_consent:
        return None
    ...
    return "建议选择高腰或九分款式，视觉上拉长腿部比例。"
```

三围默认不写入 LLM Prompt，只在本地产出简短建议。
