---
name: wematch-quickstart
description: 设定 WeMatch 开发环境、执行服务、排除故障或学习开发流程时使用此 skill。涵盖 Docker、FastAPI、Vue 3、PostgreSQL、Redis、测试和常用指令。
---

# WeMatch 快速入门指南

## 目的

提供 WeMatch 专案的完整开发流程指南，包含环境设定、常用指令和故障排除。

---

## 快速开始（3 步骤）

### 步骤 1：启动基础设施

```bash
# 启动 PostgreSQL 和 Redis
docker compose up -d

# 验证服务
docker compose ps
# 预期结果: postgres (Up), redis (Up), mailpit (Up)
# Mailpit Web UI: http://localhost:8025（Email 测试）
```

### 步骤 2：启动后端

```bash
cd backend

# 安装依赖（首次）
pip install -r requirements.txt
pip install -r requirements-dev.txt   # 开发工具（Ruff, pre-commit）

# 安装 Git pre-commit hooks（首次）
pre-commit install

# 启动 FastAPI
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

API 文件: http://localhost:8000/docs

### 步骤 3：启动前端

```bash
cd frontend

# 安装依赖（首次）
npm install

# 启动开发伺服器
npm run dev
```

应用程式: http://localhost:5173/

---

## 常用指令

### 资料库

```bash
# 连接到 PostgreSQL
docker exec -it wematch_postgres psql -U wematch -d wematch

# 常用 SQL 指令
\dt                    # 列出资料表
\d+ users              # 描述资料表
\q                     # 退出
```

### 资料库迁移（Alembic）

```bash
cd backend

alembic revision --autogenerate -m "Add new field"
alembic upgrade head
alembic downgrade -1
alembic history
```

### 测试

```bash
cd backend

pytest                           # 执行所有测试
pytest -v                        # 详细输出
pytest --cov=app                 # 含覆盖率
pytest tests/test_profile.py    # 特定档案
```

### Docker

```bash
docker compose ps                # 状态
docker compose logs -f postgres  # 追踪日志
docker compose down              # 停止
docker compose down -v           # 停止并移除资料卷
```

---

## 故障排除

### 后端无法启动

**错误**: `sqlalchemy.exc.OperationalError: could not connect to server`

```bash
# 检查资料库是否运行
docker compose ps

# 重启资料库
docker compose restart postgres

# 测试连接
docker exec -it wematch_postgres psql -U wematch -d wematch -c "SELECT 1;"
```

### 前端无法连接后端

**错误**: `Network Error` 或 `CORS Error`

```bash
# 验证后端是否运行
curl http://localhost:8000/health

# 检查 backend/app/core/config.py 中的 CORS 设定
# 确保 BACKEND_CORS_ORIGINS 包含 "http://localhost:5173"
```

### API 返回 404

**最常见原因**: URL 有尾随斜线

```python
# 错误
@router.get("/")           # 404

# 正确
@router.get("")
```

```javascript
// 错误
await axios.get('/api/profile/')   // 404

// 正确
await axios.get('/api/profile')
```

详细资讯请参考 **api-routing-standards** skill。

---

## 参考资料

详细资讯请参考：

| 主题 | 档案 |
|------|------|
| 所有指令 | [commands.md](references/commands.md) |
| 故障排除 | [troubleshooting.md](references/troubleshooting.md) |
| 开发工具 | [tools.md](references/tools.md) |
| Git 工作流程 | [workflows.md](references/workflows.md) |

---

## 相关 Skills

- **api-routing-standards** - API 路由规则
- **backend-dev-fastapi** - 后端开发
- **frontend-dev-vue3** - 前端开发
- **project-audit** - 专案健康检查
