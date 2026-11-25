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
`backend/uploads`，衣物记录会写入 `backend/aiwardrobe_pro.db`。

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
