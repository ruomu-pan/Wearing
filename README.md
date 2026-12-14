# 今天穿什么？

“今天穿什么？”在 AIWardrobe 的基础上加入了账号、定位、批量衣物录入、赛博衣柜、聊天式推荐、衣物喜爱度和搭配收藏。

## 与原项目的主要差异

| 能力 | 原项目 | AIWardrobe Pro |
| --- | --- | --- |
| 推荐决策 | 单类别打分 | Agent 图编排 + Top-K 候选组合 |
| 输出 | 一套搭配 | 1-3 套候选搭配 |
| 评分 | 星座、幸运色参与评分 | 场景与个人风格主导 |
| 反馈 | 无 | 用户反馈驱动风格偏好学习 |
| 季节策略 | 单件季节过滤 | 支持秋冬叠穿层 |
| 购买建议 | 温度兜底关键词 | 结合身高体重三围与风格 |
| RAG | 无 | 风格知识检索与决策证据 |
| 可观测 | 基础日志 | 决策 Trace + 黄金场景评估 |
| 账号与定位 | 单用户默认位置 | 创建独立账号并保存常用位置 |
| 衣物管理 | 单张图片录入 | 批量上传、ONNX U2Net 抠图、改名、按季节/类别展示 |
| 推荐入口 | 表单参数 | 自然语言聊天，LLM 提取场景和风格 |
| 偏好 | 星座/幸运色 | 场景、个人风格和衣物喜爱度 |
| 收藏 | 无 | 收藏完整推荐搭配 |

## 技术栈

- 后端：FastAPI、LangGraph、SQLAlchemy 2、Pydantic、httpx
- 认证：Argon2 密码哈希、HttpOnly JWT Cookie、当前用户数据隔离
- 数据：PostgreSQL + pgvector；Alembic 管理版本；SQLite 用于测试和旧数据迁移
- 检索：BGE 中文 Embedding + pgvector 余弦检索 + 词项检索 RRF 融合
- 前端：Next.js、React、TypeScript、Tailwind CSS
- 存储：本地目录或 S3 兼容对象存储（R2/COS/S3）
- 测试：unittest + 50 条推荐黄金场景 + 15 条 RAG 黄金查询 + Playwright
- 部署：Docker Compose

## Agent 运行时升级

当前版本已经不是单次 `ainvoke` 的无状态原型，而是一套可恢复、可治理的运行时：

- **持久化 Checkpointer**：PostgreSQL 使用官方异步 Checkpointer，SQLite 测试使用内存
  saver。Checkpoint State 只保存可序列化业务快照，数据库 Session、ORM 对象和客户端
  全部通过 `AgentContext` 运行时注入。
- **会话与运行模型**：新增 conversation、message、run、tool execution、memory 和
  checkpoint metadata 表。聊天请求支持 `thread_id`、`client_message_id` 和
  `resume=true`，同一会话使用 `active_run_id` 做并发保护，已完成请求按客户端消息 ID
  幂等返回。
- **上下文工程**：每次模型调用按固定约束区、长期记忆、滚动摘要和最近对话窗口组装；
  使用确定性的 Token 估算和工作预算，在达到阈值时压缩旧对话，硬约束和排除 ID 永不
  被摘要覆盖。
- **分层记忆**：会话摘要和当前任务状态属于短期记忆；`memory_items` 保存用户显式偏好
  等长期记忆，记录来源、置信度和状态，提供查询与删除接口。
- **工具运行时**：天气、衣橱、RAG、用户安全画像、近期反馈、收藏摘要、推荐历史和约束
  校验均为结构化只读工具；写收藏工具默认不对 Planner 暴露，并要求用户显式确认。
- **可观测性**：HTTP 请求日志、推荐业务 Trace、节点级 span、上下文预算清单、RAG Trace
  和工具执行记录共用一个 `trace_id`/`run_id` 关联。

新增会话与记忆 API：

| API | 作用 |
| --- | --- |
| `POST /api/conversations` | 创建独立会话 |
| `GET /api/conversations` | 列出当前用户会话 |
| `GET /api/conversations/{thread_id}` | 查看消息、运行记录与工具轨迹 |
| `PATCH /api/conversations/{thread_id}` | 重命名会话 |
| `DELETE /api/conversations/{thread_id}` | 删除会话及其 Checkpoint/记忆 |
| `GET /api/memories` | 查看当前用户生效中的长期记忆 |
| `DELETE /api/memories/{id}` | 删除一条长期记忆 |

聊天请求示例：

```json
{
  "thread_id": null,
  "client_message_id": "d5dbb6de-86fc-4da0-adbf-3f76b3e26fb8",
  "message": "明天通勤想简约一点"
}
```

若进程在运行中断，客户端可沿用相同 `thread_id` 和 `client_message_id`，并传入
`"resume": true`，LangGraph 会从最近 Checkpoint 恢复。

## 快速开始

```bash
docker compose up -d db
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/migrate_db.py
uvicorn app.main:app --reload --port 8000
```

默认 Embedding 配置：

```text
EMBEDDING_PROVIDER=sentence_transformers
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_DIMENSIONS=512
```

首次启动会下载中文 Embedding 模型，并为知识片段生成 pgvector 向量。
离线测试可使用 `EMBEDDING_PROVIDER=hash`，该模式只用于确定性地验证工程链路。

Windows：

```powershell
docker compose up -d db
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/migrate_db.py
python -m uvicorn app.main:app --reload --port 8000
```

前端：

```bash
cd frontend
npm install
npm run dev
```

访问：

- 前端：http://localhost:3000
- 后端 API：http://127.0.0.1:8000
- 接口文档：http://127.0.0.1:8000/docs

## 图片上传闭环

衣物照片通过 `POST /api/upload` 上传，必须使用 multipart 表单：

```text
profile_id: 1
file: JPEG / PNG / WebP 图片
```

处理流程：

```text
文件类型与大小校验
  -> Pillow 图片完整性校验
  -> 本地 ONNX U2Net 抠图（失败时保留原图）
  -> 视觉模型识别
  -> Pydantic 字段校验
  -> 类别与叠穿层归一化
  -> 抠图结果写入 backend/uploads
  -> 衣物记录写入 SQLite
```

视觉识别需要配置：

```text
LLM_API_BASE=https://api.deepseek.com
LLM_API_KEY=你的本地Key
LLM_MODEL=deepseek-flash
```

未配置 Key 时接口返回明确的 503，不会把推测数据写入衣橱。图片最大 10MB。

旧衣物图片可以通过 `POST /api/wardrobe/items/{id}/cutout` 或衣柜卡片上的
“重新抠图”按钮迁移为透明 PNG。抠图文件和衣物记录是分两步写入的，接口不会
因为视觉模型不可用而丢掉已经生成的衣物记录。

## 多轮对话、天气与雨天鞋履

聊天推荐请求支持 `history` 和 `previous_request`。例如：

```text
第一轮：明天上课穿什么？
第二轮：我不想穿运动鞋。
```

后端会把用户明确排除的衣物候选分数置为 0，并从下一套方案中移除；如果整个类别
都被排除，则返回对应类别的补购建议。用户原话中的今天、明天、后天和显式日期
优先于模型的日期输出。

解析器还会把对话转成确定性 Agent 指令，例如“为什么不加入衣柜里的外套”会生成
`required_slots=["outer"]` 和“外套”关键词，Agent 必须增加外套槽位。若天气为雨雪
或降水概率达到 30%，未标记 `rain_safe` 的鞋履会被硬性排除，而不是只在分数上降权。

天气结果包含目标日期、室外最低/最高温、体感温度、早晨/晚间温度、室内估算温度、
降水概率和穿搭注意事项。鞋履新增 `rain_safe` 字段：雨天安全鞋获得天气加分，
未标记的鞋在雨雪场景中直接排除并转为补购建议。

推荐结果始终附带袜子和配饰建议，即使用户没有上传这两类物品。20°C 左右且早晚
体感低于 21°C 时，温度策略会自动增加轻薄春秋外套槽位。

购买建议会结合用户明确风格、衣柜常见风格和历史风格偏好，返回商品标题、推荐
风格、主色、版型、关键词、尺码建议和可选 `image_url`。账号可填写身高、体重、
三围以及鞋码与尺码标准；鞋履购买建议会直接使用用户鞋码筛选。

## 主要页面

- `/account`：注册、登录、退出，编辑身体数据、鞋码和常用位置。
- `/wardrobe`：批量上传、拍摄指南、按季节与类别分组的赛博衣柜。
- `/recommend`：聊天式穿搭推荐，不再让用户填写 Top-K 和城市。
- `/favorites`：保存并管理喜欢的搭配。

首次启动新版时，请进入 `/account` 注册第一个账号。若数据库中存在旧版无登录
信息的 profile，第一个注册账号会自动接管该 profile，从而保留原有衣柜数据。
后续账号严格按登录用户隔离。

## 常用 API

| API | 作用 |
| --- | --- |
| `POST /api/upload` | 上传、抠图、视觉识别并写入衣柜 |
| `POST /api/auth/register` | 注册并建立 HttpOnly 登录会话 |
| `POST /api/auth/login` | 登录 |
| `GET /api/auth/me` | 获取当前登录用户 |
| `GET /api/wardrobe` | 获取当前用户的赛博衣柜 |
| `PATCH /api/wardrobe/items/{id}` | 修改名称、标签、类别、颜色和雨天适用性 |
| `POST /api/wardrobe/items/{id}/cutout` | 重新抠图并替换为透明 PNG |
| `DELETE /api/wardrobe/items/{id}/membership` | 仅从当前季节/分类移除衣物关联 |
| `DELETE /api/wardrobe/items/{id}` | 删除衣物并清理关联图片 |
| `POST /api/chat/recommendation` | 从聊天需求生成 1-3 套搭配 |
| `POST /api/favorites` | 收藏搭配 |
| `GET /api/favorites` | 查看当前用户的收藏 |
| `PATCH /api/profiles/me` | 修改当前用户资料 |
| `DELETE /api/profiles/me` | 删除当前账号及关联数据 |

赛博衣柜提供春夏秋冬四个季节按钮，以及上装、下装、鞋履、外套、配饰分类按钮。
一件带有多个季节标签的衣物可以出现在多个季节中；外套只进入“外套”分类，不再
重复计入“上装”，同一季节的同一小分类内也不会重复展示。

每件衣物卡片提供“移动到”分类下拉框，可把衣物调整为上装、下装、鞋履、外套或
配饰。删除按钮作用于当前季节和分类：只有在衣物没有其他季节关联时才会删除衣物
记录，否则仅从当前季节移除。对应接口为
`DELETE /api/wardrobe/items/{id}/membership?season=春&category=outer`。
“春季、春季/秋季、春秋、初冬、四季”等标签会先归一化为标准季节，再执行逐季删除。

搭配卡片的收藏入口使用星标：未收藏为 `☆`，收藏后为 `★` 并显示“已收藏”提示。
收藏快照会自动补齐每件衣物的图片路径，收藏页可直接查看服装图片。

每套方案独立选择槽位。即使多套方案复用同一双鞋，也不会因为前一方案已经使用而
让后续方案缺少鞋履；用户追问“方案 2 没有鞋子”时会重新生成完整方案。

## 安全、配额与可观测性

- 所有业务 API 都通过 HttpOnly Cookie 或 Bearer Token 获取当前用户，不再接受客户端
  任意传入的 `profile_id`。
- 密码使用 Argon2 哈希，JWT 默认有效期 7 天。生产环境必须配置至少 32 字节随机
  `JWT_SECRET`，并设置 `AUTH_COOKIE_SECURE=true`。
- 默认每用户每日最多 30 次推荐和 60 次衣物上传，可通过环境变量调整。
- LLM 请求带超时和指数退避重试。
- 每次 HTTP 请求输出 JSON 日志，包含 request_id、路径、状态码、用户 ID 和耗时。
- 推荐结果在返回前经过硬约束校验：排除项、必需层、雨天鞋履和重复衣物不合格的
  方案会被移除。

## 数据库迁移与对象存储

```powershell
cd backend
$env:PYTHONPATH=(Get-Location).Path
D:\anaconda3\envs\aiwardrobe\python.exe scripts\migrate_db.py
```

PostgreSQL 设置示例：

```text
DATABASE_URL=postgresql+asyncpg://user:password@host:5432/wardrobe
```

应用运行时使用 asyncpg；Alembic 和同步迁移脚本会自动转换为 psycopg。

从旧 SQLite 迁移业务数据：

```powershell
cd backend
$env:PYTHONPATH=(Get-Location).Path
D:\anaconda3\envs\aiwardrobe\python.exe scripts\migrate_sqlite_to_postgres.py
```

迁移前会保留 `aiwardrobe_pro.pre_postgres_20261124.db` 备份，并在复制完成后校验源表与目标表的行数。

默认 `STORAGE_PROVIDER=local`，图片保存在 `backend/uploads`。生产环境可设置：

```text
STORAGE_PROVIDER=s3
STORAGE_BUCKET=your-bucket
STORAGE_ENDPOINT_URL=https://your-s3-endpoint
STORAGE_ACCESS_KEY=...
STORAGE_SECRET_KEY=...
STORAGE_PUBLIC_BASE_URL=https://cdn.example.com
STORAGE_PREFIX=wardrobe
```

## 自动化测试

```powershell
cd backend
$env:PYTHONPATH=(Get-Location).Path
D:\anaconda3\envs\aiwardrobe\python.exe -m unittest discover -s tests -v

cd ..\frontend
npm run test:e2e
```

Playwright 使用独立 `e2e.db`、上传目录和 8010/3010 端口，不会修改真实衣柜数据。

## 目录结构

```text
AIWardrobePro/
├── backend/
│   ├── app/
│   │   ├── agent/           # LangGraph 状态与节点
│   │   ├── api/             # FastAPI 路由
│   │   ├── core/            # 配置
│   │   ├── db/              # SQLAlchemy
│   │   ├── domain/          # 领域模型
│   │   ├── services/        # RAG、LLM、天气、评分、叠穿
│   │   └── main.py
│   └── requirements.txt
├── frontend/
│   ├── app/
│   ├── components/
│   ├── lib/
│   └── package.json
├── data/
│   └── style_knowledge.md
├── docs/
├── docker-compose.yml
└── .env.example
```

## 学习文档

- [系统架构](docs/ARCHITECTURE.md)
- [Agent 与 RAG 小白指南](docs/AGENT_AND_RAG.md)
- [RAG 评测说明](docs/RAG_EVALUATION.md)
- [技术栈说明](docs/TECH_STACK.md)
- [重要代码演示](docs/IMPORTANT_CODE.md)
- [安装与运行](docs/SETUP.md)
- [产品决策](docs/PRODUCT_DECISIONS.md)

## 隐私原则

身高、体重和三围属于高敏感信息。只有用户明确授权时，系统才会在本地使用这些字段生成购买建议。默认返回和日志中均使用脱敏值，不把三围直接写入 LLM Prompt。

