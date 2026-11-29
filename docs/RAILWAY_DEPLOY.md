# Railway 云端部署

该方案把 FastAPI 后端、PostgreSQL 和衣物图片持久卷部署到 Railway。
部署完成后，本机 FastAPI、Docker 数据库和 `cloudflared` 都可以停止。

当前线上后端：

```text
https://aiwardrobe-api-production.up.railway.app
```

## 架构

```text
浏览器
  -> Cloudflare Worker: wearing.de5.net
  -> /api 和 /uploads 转发
  -> Railway FastAPI: aiwardrobe-api
  -> Railway pgvector PostgreSQL
  -> Railway Volume: /data/wardrobe-uploads
```

## 创建项目

1. 使用 GitHub 登录 [Railway](https://railway.com/)。
2. 新建空项目，名称填写 `aiwardrobe`。
3. 在项目中点击 **Create**，创建一个 **Empty Service**。
4. 在服务设置中连接 GitHub 仓库 `ruomu-pan/Wearing`，分支选择 `main`。
5. Railway 会读取根目录的 `railway.json`，使用 `backend/Dockerfile` 构建。
6. 给服务添加 Volume，挂载路径填写 `/data`。
7. 点击 **Create**，通过 pgvector 模板创建 PostgreSQL：
   <https://railway.com/deploy/pgvector>
8. 把 pgvector 服务部署到同一个 Railway 项目中。

仓库已经完成上述资源创建。不要重复新建项目，只在新环境重建时需要执行。

## 后端变量

在 `aiwardrobe-api` 服务中设置：

```text
APP_ENV=production
DATABASE_URL=${{pgvector.DATABASE_URL}}
FRONTEND_ORIGIN=https://wearing.de5.net
UPLOAD_DIR=/data/wardrobe-uploads
STORAGE_PROVIDER=local
AUTO_MIGRATE=true
AUTH_COOKIE_SECURE=true
AUTH_COOKIE_SAMESITE=lax
AUTH_COOKIE_DOMAIN=wearing.de5.net
JWT_SECRET=至少32字节的随机字符串
LLM_API_BASE=https://api.deepseek.com
LLM_MODEL=deepseek-flash
LLM_API_KEY=你的DeepSeek Key
EMBEDDING_PROVIDER=sentence_transformers
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_DIMENSIONS=512
DAILY_RECOMMENDATION_LIMIT=30
DAILY_UPLOAD_LIMIT=60
```

如果 pgvector 服务名称不是 `pgvector`，需要把
`${{pgvector.DATABASE_URL}}` 中的服务名改为实际名称。

## 生成公网域名

1. 在 `aiwardrobe-api` 的 **Settings > Networking** 中点击 **Generate Domain**。
2. 记录形如 `https://aiwardrobe-api-production.up.railway.app` 的地址。
3. 执行：

```powershell
cd C:\Users\若木\Documents\ChatGPT\AIWardrobePro
.\scripts\set_backend_origin.ps1 "https://你的Railway地址"
```

脚本会更新本地 `.env.cloudflare.local` 并重新部署 Worker。

## 验收

```text
GET  https://wearing.de5.net/api/health
GET  https://api.wearing.de5.net/health
POST https://wearing.de5.net/api/auth/register
POST https://wearing.de5.net/api/chat/recommendation
```

全部通过后，可以停止本机 FastAPI、`cloudflared` 和 Docker 数据库。
本地 PostgreSQL 建议先保留几天作为备份，再自行删除。

## 更新后端

代码修改后，在项目根目录执行：

```powershell
npm install
npm run railway:deploy
```

部署完成后检查：

```powershell
curl.exe https://wearing.de5.net/api/health
```
