# 安装与运行

## 本地后端

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

## 本地前端

```powershell
cd frontend
npm install
npm run dev
```

浏览器访问 http://localhost:3000。

## 配置 LLM

复制 `.env.example` 为 `.env`：

```text
LLM_API_BASE=https://api.deepseek.com
LLM_API_KEY=你的Key
LLM_MODEL=deepseek-flash
```

项目根目录的 `.env` 会被后端自动加载；如果使用 `backend/.env`，它会覆盖根目录配置。
修改 `.env` 后需要重启后端，因为配置对象会缓存。

没有配置 Key 时，推荐使用规则回退，不会因模型不可用而失败。

图片上传识别必须配置 Key；否则 `/api/upload` 会返回 503。上传图片会写入
`backend/uploads`，业务记录默认写入 PostgreSQL。

## 配置 Embedding

默认使用本地中文 BGE：

```text
EMBEDDING_PROVIDER=sentence_transformers
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_DIMENSIONS=512
```

首次启动会下载模型并生成知识片段向量。模型必须输出 512 维向量，以匹配
`knowledge_chunks.embedding_v2`。配置变化后更新 `EMBEDDING_VERSION`，
启动时会对缺失或旧版本的向量重新建索引。

也可以配置 OpenAI-compatible Embedding API：

```text
EMBEDDING_PROVIDER=openai_compatible
EMBEDDING_MODEL=your-embedding-model
EMBEDDING_DIMENSIONS=512
EMBEDDING_API_BASE=https://your-provider.example/v1
EMBEDDING_API_KEY=...
```

`EMBEDDING_PROVIDER=hash` 只用于离线测试，不作为语义检索生产方案。

## Docker Compose

```bash
docker compose up --build
```

注意生产环境应修改 PostgreSQL 密码，并通过 Secret 管理 LLM Key。

## 验证接口

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api
Invoke-RestMethod http://127.0.0.1:8000/docs
```

## 初始化知识库

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/knowledge/seed
```

## Agent 运行时配置

生产环境默认启用 PostgreSQL Checkpointer。首次启动会创建 LangGraph 专用表，并自动
创建会话、消息、运行、工具轨迹、长期记忆和 Checkpoint 元数据表。

```text
CHECKPOINT_ENABLED=true
CHECKPOINT_POOL_MIN_SIZE=1
CHECKPOINT_POOL_MAX_SIZE=5
STALE_RUN_SECONDS=300
CONTEXT_MAX_TOKENS=6000
CONTEXT_COMPACTION_RATIO=0.72
CONTEXT_RECENT_MESSAGES=8
CONTEXT_SUMMARY_MAX_CHARS=1800
MEMORY_MAX_ITEMS_PER_PROFILE=30
```

SQLite 只用于本地测试时，Checkpointer 自动切换为内存实现；PostgreSQL 才会持久化到
数据库。测试完成或重启进程后，内存 Checkpoint 不会保留。

运行中断后恢复请求：

```text
POST /api/chat/recommendation
{
  "thread_id": "已有会话 ID",
  "client_message_id": "原请求 ID",
  "message": "原消息",
  "resume": true
}
```
