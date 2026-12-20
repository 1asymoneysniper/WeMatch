---
name: backend-dev-fastapi
description: 在 WeMatch 开发后端功能时使用此 skill。提供 FastAPI + SQLAlchemy 2.0 Async + PostgreSQL/PostGIS 的开发模式指南，包含路由、模型、Pydantic 验证、JWT 认证、WebSocket 和错误处理。
---

# FastAPI 后端开发指南

## 目的

建立 WeMatch 专案中 FastAPI + SQLAlchemy 2.0 Async 开发的一致模式。

---

## 专案结构

```
backend/
├── app/
│   ├── api/                    # API 路由
│   │   ├── auth.py             # 认证
│   │   ├── profile.py          # 用户档案
│   │   ├── discovery.py        # 探索/配对
│   │   ├── messages.py         # 聊天讯息
│   │   ├── websocket.py        # 即时聊天
│   │   ├── safety.py           # 安全功能
│   │   ├── admin.py            # 管理后台
│   │   ├── moderation.py       # 内容审核
│   │   ├── photo_moderation.py # 照片审核
│   │   └── notifications.py    # 通知
│   ├── core/                   # 核心配置
│   │   ├── config.py           # 环境设定
│   │   ├── security.py         # JWT/密码处理
│   │   ├── dependencies.py     # 依赖注入
│   │   ├── database.py         # 资料库连线
│   │   ├── utils.py            # 工具函数
│   │   └── cookie_utils.py     # Cookie 处理
│   ├── models/                 # SQLAlchemy 模型
│   ├── schemas/                # Pydantic schemas
│   ├── services/               # 业务逻辑
│   ├── websocket/              # WebSocket 管理
│   │   └── manager.py          # 连线管理器
│   └── main.py                 # FastAPI 应用程式
├── tests/                      # pytest 测试
└── alembic/                    # 资料库迁移
```

---

## 快速检查清单

建立新功能时：

- [ ] 路由无尾随斜线（参考 api-routing-standards skill）
- [ ] 所有路由处理器使用 `async def`
- [ ] 资料库操作使用 `AsyncSession`
- [ ] 定义 Pydantic `response_model`
- [ ] 受保护路由加上 `Depends(get_current_user)`
- [ ] 错误处理使用 `HTTPException`
- [ ] 为 API 文件加上 docstring
- [ ] 保持函数复杂度 <= 10 (C901)

---

## 核心模式

### 路由定义

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()  # prefix 与 tags 于 main.py 集中注册

@router.get("", response_model=ProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取用户档案。"""
    if not current_user.profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found"
        )
    return current_user.profile
```

### SQLAlchemy 2.0 非同步查询

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

async def get_profile(user_id: str, db: AsyncSession):
    result = await db.execute(
        select(Profile).where(Profile.user_id == user_id)
    )
    return result.scalar_one_or_none()
```

### Pydantic Schema

```python
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List

class ProfileResponse(BaseModel):
    id: str
    name: str
    age: int
    bio: Optional[str] = None
    photos: List[str] = []

    model_config = ConfigDict(from_attributes=True)  # Pydantic v2
```

### JWT 认证

> 实际认证为 Cookie+CSRF 双模式并含黑名单/全局失效检查，请勿自行重写。
> 直接使用既有依赖 `get_current_user`。

```python
from fastapi import APIRouter, Depends
from app.core.dependencies import get_current_user

@router.get("", response_model=ProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取用户档案。"""
    return current_user.profile
```

若需手动解码 token，使用封装的 `decode_token`：

```python
from app.core.security import decode_token

payload = decode_token(token)
```

---

## 常见错误

### 缺少 async/await

```python
# 错误
@router.get("")
def get_profile(db: AsyncSession = Depends(get_db)):
    profile = db.execute(select(Profile))  # 缺少 await

# 正确
@router.get("")
async def get_profile(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Profile))
    profile = result.scalar_one_or_none()
```

### 尾随斜线（导致 404）

```python
# 错误
@router.get("/")  # 会导致 404

# 正确
@router.get("")
```

### 缺少 commit

```python
# 错误 - 资料不会持久化
profile.bio = "New bio"
return profile

# 正确
profile.bio = "New bio"
await db.commit()
await db.refresh(profile)
return profile
```

---

## 测试

```python
import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_get_profile(client: AsyncClient, auth_headers):
    response = await client.get("/api/profile", headers=auth_headers)
    assert response.status_code == 200
    assert "id" in response.json()

@pytest.mark.asyncio
async def test_unauthorized_access(client: AsyncClient):
    response = await client.get("/api/profile")
    assert response.status_code == 401
```

---

## 相关 Skills

- **api-routing-standards** - API 路由规则（必读）
- **frontend-dev-vue3** - 前端整合
