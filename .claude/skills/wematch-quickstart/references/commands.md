# 指令参考

> 仅列出专案特有指令。通用 Git/Linux 知识请直接询问 Claude。

---

## Docker

```bash
# 启动/停止
docker compose up -d
docker compose stop
docker compose down -v          # 完全清理（含资料卷）⚠️

# 状态与日志
docker compose ps
docker compose logs -f postgres

# 进入容器
docker exec -it wematch_postgres psql -U wematch -d wematch
docker exec -it wematch_redis redis-cli -a wematch_redis123
```

---

## 资料库

### psql 指令

```bash
docker exec -it wematch_postgres psql -U wematch -d wematch
```

```sql
\dt                    -- 列出资料表
\d+ users              -- 查看表结构
\q                     -- 退出
```

### Alembic 迁移

```bash
cd backend
alembic current                                    # 当前版本
alembic revision --autogenerate -m "描述"          # 生成迁移
alembic upgrade head                               # 执行迁移
alembic downgrade -1                               # 回退一版
```

### 备份

```bash
docker exec wematch_postgres pg_dump -U wematch wematch > backup.sql
docker exec -i wematch_postgres psql -U wematch -d wematch < backup.sql
```

---

## 后端

```bash
cd backend

# 启动
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 依赖
pip install -r requirements.txt
pip install -r requirements-dev.txt   # 开发工具（Ruff, pre-commit）
pip install -r requirements-test.txt  # 测试相依套件（pytest, httpx, faker）

# 程式码品质
ruff check app/                       # lint
ruff check app/ --fix                 # lint + 自动修复
ruff format app/                      # 格式化
```

---

## 前端

```bash
cd frontend

# 启动
npm run dev

# 建置
npm run build
npm run preview

# 依赖
npm install
rm -rf node_modules package-lock.json && npm install  # 清理重装

# 程式码品质
npm run lint                          # ESLint 检查
npm run lint:fix                      # ESLint 自动修复
npm run format                        # Prettier 格式化
npm run format:check                  # Prettier 检查（不修改）
```

---

## 测试

### 后端 (pytest)

```bash
cd backend
pytest -v                              # 详细输出
pytest -v --cov=app                    # 覆盖率
pytest --cov=app --cov-report=html     # HTML 报告
pytest tests/test_profile.py           # 特定档案
pytest -x                              # 失败即停
pytest --lf                            # 重跑失败
```

### 前端 (vitest)

```bash
cd frontend
npm run test
npm run test:coverage
```

---

## API 测试

```bash
# 健康检查
curl http://localhost:8000/health

# 登入
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"password"}'

# 需认证的端点
curl http://localhost:8000/api/profile \
  -H "Authorization: Bearer $TOKEN"
```
