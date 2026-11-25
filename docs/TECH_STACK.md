# 技术栈说明

## 后端

| 技术 | 用途 |
| --- | --- |
| FastAPI | HTTP API、参数校验和文档 |
| LangGraph | Agent 状态图与节点编排 |
| SQLAlchemy 2 | 异步 ORM |
| Pydantic | 请求、响应和领域模型 |
| httpx | 天气与 LLM 请求 |
| SQLite | 本地开发默认数据库 |
| PostgreSQL + pgvector | 生产部署时的向量检索扩展 |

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
| Embedding | 本地哈希向量 | sentence-transformers 或外部 embedding |
| 天气 | Open-Meteo | 自定义天气服务 |

## 为什么这样分层

Agent 图、评分器、RAG 和 LLM 都通过独立服务类组织。更换大模型供应商时，不需要修改推荐流程；更换向量实现时，不需要修改 Agent 图。

## 部署

Docker Compose 提供三种服务：

- `db`：PostgreSQL + pgvector；
- `backend`：FastAPI；
- `frontend`：Next.js。
