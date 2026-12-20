# 🎉 WeMatch 交友平台

**项目维护者** · 7even

[![Python](https://img.shields.io/badge/Python-3.13+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.137-green.svg)](https://fastapi.tiangolo.com/)
[![Vue.js](https://img.shields.io/badge/Vue.js-3.5-brightgreen.svg)](https://vuejs.org/)
[![Vite](https://img.shields.io/badge/Vite-8.x-purple.svg)](https://vite.dev/)
[![Pinia](https://img.shields.io/badge/Pinia-3.x-yellow.svg)](https://pinia.vuejs.org/)
[![Node.js](https://img.shields.io/badge/Node.js-24+-green.svg)](https://nodejs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-blue.svg)](https://www.postgresql.org/)
[![PostGIS](https://img.shields.io/badge/PostGIS-3.5-blue.svg)](https://postgis.net/)
[![Redis](https://img.shields.io/badge/Redis-8-red.svg)](https://redis.io/)
[![WebSocket](https://img.shields.io/badge/WebSocket-Real--time-orange.svg)](https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API)
[![Docker](https://img.shields.io/badge/Docker-Ready-blue.svg)](https://www.docker.com/)

交友平台 MVP - FastAPI + Vue 3 + PostgreSQL + PostGIS

**特色**：多维度配对推荐 ｜ 信任分数机制 ｜ 即时聊天 ｜ Claude Code 整合开发

## 📋 专案资讯

| 项目 | 说明 |
|------|------|
| **版本** | 1.0.0 MVP |
| **开发进度** | ✅ Week 1-6 已完成 |
| **代码规模** | 纯程式码约 37,267 行（后端 7,495 + 前端 18,613 + 测试 11,159），含空行和注释共 53,279 行 |

### 技术栈

| 层级 | 技术 | 版本 |
|------|------|------|
| **后端** | Python / FastAPI / SQLAlchemy 2.0 Async | 3.13+ |
| **前端** | Vue 3 / Composition API | 3.5.x |
| **路由** | Vue Router | 5.0.x |
| **状态管理** | Pinia | 3.0.x |
| **建置工具** | Vite | 8.0.x |
| **UI 框架** | Naive UI | 2.44.x |
| **资料库** | PostgreSQL + PostGIS | 17 |
| **快取** | Redis | 8.x |
| **即时通讯** | WebSocket | - |

## 📸 画面截图

截图使用虚构的演示账号和示例数据。

首页

![WeMatch 首页](./docs/screenshots/01-home-welcome.png)

配对页面

![](./docs/screenshots/02-discovery-swipe.png)

帐号设定

![](./docs/screenshots/03-settings-preferences.png)

配对列表

![](./docs/screenshots/04-matches-list.png)

谁喜欢我

![](./docs/screenshots/07-likes-you.png)

聊天与通知

![](./docs/screenshots/05-chat-notifications.png)

管理后台

![](./docs/screenshots/06-admin-dashboard.png)

## 🚀 快速开始

### 前置需求

- Docker & Docker Compose
- Python 3.13+
- Node.js 24+

### 手动设置

#### 1. 启动基础服务

```bash
docker compose up -d
```

启动 PostgreSQL、Redis 和 Mailpit

> 开发环境使用预设密码，可直接启动。正式环境请复制根目录 `.env.example` 为 `.env` 并设定安全密码（会覆写 docker-compose.yml 中的预设值）。

#### 2. 设置后端

```bash
cd backend

# 建立虚拟环境
python3 -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt
pip install -r requirements-test.txt
pip install -r requirements-dev.txt   # 开发工具（Ruff, pre-commit）

# 安装 Git pre-commit hooks（首次设置）
pre-commit install

# 复制环境变数（已预设开发环境密码 wematch123）
cp .env.example .env

# 执行资料库迁移（建立表结构）
alembic upgrade head

# 初始化兴趣标签（新环境首次设置时执行）
python scripts/init_interest_tags.py

# 启动后端
uvicorn app.main:app --reload
```

#### 3. 设置前端

```bash
cd frontend

# 安装依赖
npm install

# 启动前端
npm run dev
```

#### 4. 访问应用

- 前端: http://localhost:5173
- 后端: http://localhost:8000

## 🧪 测试

```bash
cd backend && pytest -v --cov=app    # 后端测试
cd frontend && npm run test          # 前端测试
```

- 后端测试: 498 个（覆盖率约 68%，目标 >80%）
- 前端测试: 86 个（Vitest）

## 📊 专案结构

```text
wematch/
├── backend/                  # 后端 FastAPI 应用
│   ├── app/
│   │   ├── api/              # API 路由
│   │   ├── core/             # 核心配置 (config, security, database)
│   │   ├── middleware/       # 中介层 (安全标头、最后活跃时间)
│   │   ├── models/           # SQLAlchemy 模型
│   │   ├── schemas/          # Pydantic Schemas
│   │   ├── services/         # 业务逻辑
│   │   ├── websocket/        # WebSocket 管理
│   │   └── main.py           # 主应用
│   ├── alembic/              # 资料库迁移
│   ├── tests/                # pytest 测试
│   ├── uploads/              # 档案上传
│   └── scripts/              # 初始化脚本
│
├── frontend/                 # 前端 Vue 3 应用
│   └── src/
│       ├── views/            # 页面组件
│       ├── components/       # 共用组件
│       ├── assets/           # 静态资源
│       ├── stores/           # Pinia Stores
│       ├── composables/      # Vue Composables
│       ├── api/              # API 客户端
│       ├── utils/            # 工具函数
│       └── router/           # Vue Router
│
├── docs/                     # 专案文档
└── docker-compose.yml        # Docker 配置
```

## 🔧 开发工具

| 工具 | 网址 | 说明 |
|------|------|------|
| API 文档 (Swagger) | http://localhost:8000/docs | REST API 互动式文档 |
| Mailpit | http://localhost:8025 | Email 测试工具（查看验证码、密码重置连结等） |
| 管理后台 | http://localhost:5173/admin/login | 管理员登入入口（帐号设置见[管理员设置指南](./docs/管理員設置指南.md)） |

**pgAdmin（资料库管理）**：预设未启用，需在 `docker-compose.yml` 中取消 pgadmin 服务的注解后执行 `docker compose up -d`

### 程式码品质工具

commit 时会透过 pre-commit 自动执行以下检查：

| 工具 | 范围 | 功能 |
|------|------|------|
| [Ruff](https://docs.astral.sh/ruff/) | 后端 | Python linter + formatter（取代 flake8/black/isort） |
| [ESLint](https://eslint.org/) | 前端 | Vue/JS 程式码品质检查 |
| [Prettier](https://prettier.io/) | 前端 | 程式码格式化 |

```bash
# 手动执行全部检查
pre-commit run --all-files

# 单独执行
ruff check backend/             # 后端 lint
ruff format backend/             # 后端 format
cd frontend && npx eslint src/   # 前端 lint
cd frontend && npx prettier --write src/  # 前端 format
```

## 🤖 AI 辅助开发

本专案使用 [Claude Code](https://claude.ai/code) 进行开发，提供以下 Skills：

| Skill | 用途 |
|-------|------|
| [`wematch-quickstart`](.claude/skills/wematch-quickstart/) | 开发环境设置与故障排除 |
| [`backend-dev-fastapi`](.claude/skills/backend-dev-fastapi/) | 后端开发模式（FastAPI + SQLAlchemy） |
| [`frontend-dev-vue3`](.claude/skills/frontend-dev-vue3/) | 前端开发模式（Vue 3 + Pinia） |
| [`api-routing-standards`](.claude/skills/api-routing-standards/) | API 路由规范（禁止尾随斜线） |
| [`project-audit`](.claude/skills/project-audit/) | 专案健康检查 |

> 详见 [CLAUDE.md](./CLAUDE.md)

## 📝 核心功能

| 模组 | 功能 |
|------|------|
| **认证系统** | 注册、登入、Email 验证、密码重置、JWT Token |
| **个人档案** | 资料管理、照片上传（6张）、兴趣标签、地理位置 |
| **探索配对** | Tinder 风格卡片、按钮与键盘快捷键操作、5 维度配对演算法、谁喜欢我、撤销跳过、空池一键放宽 |
| **即时聊天** | WebSocket、图片讯息、已读回条、打字指示器 |
| **安全功能** | 封锁、举报、内容审核、信任分数系统 |
| **管理后台** | 统计仪表板、举报管理、用户管理 |
| **通知系统** | 通知中心、未读计数、即时推送 |

→ [功能清单详细文档](./docs/FEATURES.md)

## 🧠 技术特色

### 配对演算法

5 维度加权评分配对系统，综合评估兴趣匹配（50%）、地理距离（20%）、活跃度（20%）、档案完整度（5%）和信任分数（5%），为用户推荐最适合的对象。

MVP 阶段采用可解释的规则式评分（rule-based scoring）——权重透明、可调参、可单元测试，避免无行为资料时导入 ML 的冷启动问题；待累积足够互动资料后，可演进为学习式排序。

| 维度 | 权重 | 说明 |
|------|------|------|
| 兴趣匹配 | 50% | 每个共同兴趣 10 分，最高 50 分 |
| 地理距离 | 20% | 使用 PostGIS 计算，越近分数越高 |
| 活跃度 | 20% | 根据最后上线时间评分 |
| 档案完整度 | 5% | 照片数量 + 自我介绍 |
| 信任分数 | 5% | 用户信誉评分 |

→ [配对演算法详细文档](./docs/MATCHING_ALGORITHM.md)

### 信任分数系统

自动追踪用户行为的信誉机制，奖励正向互动、限制违规用户，确保平台健康安全。

- **正向行为加分**：Email 验证 +5、被喜欢 +1、配对成功 +2
- **负向行为扣分**：举报确认 -10、违规内容 -3、被封锁 -2
- **自动限制**：低信任用户（< 20 分）每日讯息上限 20 则，配对曝光降低

→ [信任分数系统详细文档](./docs/TRUST_SCORE_SYSTEM.md)

## 📚 文档

### 核心系统

| 文档 | 说明 |
|------|------|
| [技术架构](./docs/ARCHITECTURE.md) | 系统架构、资料库设计、API 设计 |
| [安全机制](./docs/SECURITY.md) | 认证授权、资料保护、安全措施 |

### 功能与开发

| 文档 | 说明 |
|------|------|
| [游标分页](./docs/CURSOR_PAGINATION.md) | 分页实作方式 |
| [测试指南](./docs/testing/TESTING_GUIDE.md) | 测试策略与执行方式 |
| [管理员设置指南](./docs/管理員設置指南.md) | 管理员帐号配置 |

## 📌 相关连结

- [FastAPI](https://fastapi.tiangolo.com/)
- [Vue 3](https://vuejs.org/)
- [Pinia](https://pinia.vuejs.org/)
- [SQLAlchemy](https://www.sqlalchemy.org/)

## 📄 授权

本项目采用 [Apache License 2.0](./LICENSE)。
