# RAG 评测

## 目标

RAG 评测分为两个层次：

1. 检索层：只运行 Embedding、pgvector 和混合排序，验证召回是否稳定。
2. 生成层：调用 LLM，验证解释是否引用本次检索到的知识。

## 数据格式

`backend/evaluation/rag_cases.json` 中每条查询包含：

```json
{
  "id": "rag-01",
  "query": "通勤上班衬衫直筒长裤乐福鞋怎么搭配",
  "relevant_titles": ["简约通勤"],
  "preferred_styles": ["简约", "通勤"],
  "must_cite": true
}
```

相关性必须由人工根据知识内容标注，不能由被评测的检索器自动生成。

## 指标

```text
Recall@K =
  Top-K 中命中的相关片段数 / 全部相关片段数
```

```text
引用覆盖率 =
  至少包含一个有效相关引用的回答数 / 应使用 RAG 依据的回答数
```

```text
引用精确率 =
  有效引用数 / 模型输出的全部引用数
```

同时统计 MRR@8、HitRate@4、幻觉引用率和不同向量后端的用例数量。

## 运行

```powershell
cd backend
$env:PYTHONPATH=(Get-Location).Path
python -m evaluation.evaluate_rag --strict
python -m evaluation.evaluate_rag --strict --with-generation
```

CI 使用固定哈希 Embedding，只运行确定性的检索评测。真实 BGE 与 LLM
引用评测应在配置模型后运行，避免把外部网络波动混入基础质量门禁。

## 初始门槛

```text
Recall@4 >= 0.80
MRR@8 >= 0.70
引用覆盖率 >= 0.85
引用精确率 >= 0.95
幻觉引用率 = 0
```
