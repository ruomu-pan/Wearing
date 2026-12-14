# 技术栈说明

## 后端

| 技术 | 用途 |
| --- | --- |
| FastAPI | HTTP API、参数校验和文档 |
| LangGraph | Agent 状态图与节点编排 |
| langgraph-checkpoint-postgres | PostgreSQL 持久化会话 Checkpoint、恢复与线程删除 |
| SQLAlchemy 2 | 异步 ORM |
| Pydantic | 请求、响应和领域模型 |
| httpx | 天气与 LLM 请求 |
| PostgreSQL + pgvector | 默认业务数据库、真实向量存储与余弦检索 |
| SQLite | 单元测试、端到端测试与旧数据迁移 |
| sentence-transformers | 本地 BGE 中文 Embedding 生成 |

Agent 运行时还包含 `/api/conversations` 会话管理、`/api/memories` 长期记忆接口、
Token Budget 上下文压缩器、带权限元数据的工具注册表、工具执行轨迹和节点级 Trace span。

## 前端

| 技术 | 用途 |
| --- | --- |
| Next.js | 服务端渲染与路由 |
| React | 组件模型 |
| TypeScript | 类型安全 |
| Tailwind CSS | 样式 |

## 检索与模型

| 组件 | 默认实现 | 可替换实现 |
| --- | --- | --- |
| LLM | DeepSeek OpenAI-compatible API | 任意 OpenAI-compatible 服务 |
| Embedding | BAAI/bge-small-zh-v1.5，512 维 | OpenAI-compatible Embedding API；测试使用哈希回退 |
| 检索 | pgvector + 中文词项检索 + RRF 融合 | 可替换为其他 PostgreSQL 向量索引实现 |
| RAG 评测 | Recall@4/8、MRR、引用覆盖率、引用精确率 | 黄金检索集与可选生成评测 |
| 天气 | Open-Meteo | 自定义天气服务 |

## 为什么这样分层

Agent 图、评分器、RAG 和 LLM 都通过独立服务类组织。上下文阶段使用最多
3 轮的有限工具循环，推荐核心仍由确定性规则和最多 2 轮修复循环控制。

## 部署

Docker Compose 提供三种服务：

- `db`：PostgreSQL + pgvector；
- `backend`：FastAPI；
- `frontend`：Next.js。
