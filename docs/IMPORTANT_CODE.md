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

文件：`backend/app/agent/graph.py`

```python
graph = StateGraph(AgentState)
graph.add_node("load_context", load_context)
graph.add_node("retrieve_knowledge", retrieve_knowledge)
graph.add_node("score_candidates", score_candidates)
graph.add_node("compose_outfits", compose_outfits)
graph.add_node("explain_outfits", explain_outfits)
```

LangGraph 的节点返回部分状态，框架负责合并状态并按边流转。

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
class RagService:
    async def retrieve(self, query, preferred_styles, top_k=4):
        ...
        keyword_score = _bm25_score(query_tokens, doc_tokens)
        vector_score = _cosine(query_vector, chunk.embedding) * 2.0
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in ranked[:top_k]]
```

默认本地向量是一个轻量哈希向量，允许项目在没有外部模型时跑通 RAG。

## 5. LLM 解释回退

文件：`backend/app/services/llm.py`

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
