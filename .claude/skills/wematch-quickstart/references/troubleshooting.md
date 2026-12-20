# 故障排除指南

> 本文件只记录专案特有的问题。通用问题（CORS、JWT、Axios 等）请直接询问 Claude。

## 目录

- [PostGIS 问题](#postgis-問題)
- [Alembic 迁移问题](#alembic-遷移問題)
- [连接池问题](#連接池問題)

---

## PostGIS 问题

### 问题：PostGIS 函数找不到

**错误讯息**:
```
sqlalchemy.exc.ProgrammingError: function st_distance(geometry, geometry) does not exist
```

**诊断**:
```bash
# 检查 PostGIS 扩展是否存在
docker exec -it wematch_postgres psql -U wematch -d wematch -c \
  "SELECT * FROM pg_extension WHERE extname = 'postgis';"

# 检查 PostGIS 版本
docker exec -it wematch_postgres psql -U wematch -d wematch -c \
  "SELECT PostGIS_version();"
```

**解决方案**:
```bash
# 启用 PostGIS 扩展
docker exec -it wematch_postgres psql -U wematch -d wematch -c \
  "CREATE EXTENSION IF NOT EXISTS postgis;"
```

---

## Alembic 迁移问题

### 问题：找不到迁移版本

**错误讯息**:
```
alembic.util.exc.CommandError: Can't locate revision identified by 'abc123'
```

**诊断**:
```bash
cd backend
alembic current   # 当前版本
alembic history   # 迁移历史
```

**解决方案**:

```bash
# 方案 A：重置（开发环境）
docker compose down -v
docker compose up -d
sleep 10
cd backend && alembic upgrade head

# 方案 B：标记为已完成（资料表已存在）
alembic stamp head
```

### 问题：资料表不存在

**错误讯息**:
```
sqlalchemy.exc.ProgrammingError: relation "users" does not exist
```

**解决方案**:
```bash
cd backend
alembic upgrade head
```

---

## 连接池问题

### 问题：连接池耗尽

**错误讯息**:
```
sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached
```

**诊断**:
```bash
# 检查活动连接数
docker exec -it wematch_postgres psql -U wematch -d wematch -c \
  "SELECT COUNT(*) FROM pg_stat_activity;"
```

**解决方案**:

```python
# backend/app/core/database.py
engine = create_async_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=40,
    pool_pre_ping=True,
    pool_recycle=3600,
)
```

或重启资料库：
```bash
docker compose restart postgres
```

---

## 其他问题

常见问题已在 [SKILL.md](../SKILL.md) 的故障排除章节说明：
- 资料库连接问题
- CORS 错误
- API 404（尾随斜线问题）

通用问题请直接询问 Claude。
