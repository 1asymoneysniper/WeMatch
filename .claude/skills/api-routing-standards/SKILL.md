---
name: api-routing-standards
description: 在 WeMatch 专案中建立或修改 API 路由时使用此 skill。它强制执行「禁止尾随斜线」标准以防止 404 错误。适用于处理 FastAPI 路由、修复 404 错误或审查 API 端点定义时。
---

# API 路由标准

## 目的

透过确保所有 FastAPI 路由遵循专案的「无尾随斜线」惯例，防止常见的 404 错误。

---

## 重要规则：禁止尾随斜线

本专案中所有 API 端点必须不使用尾随斜线。这是由 FastAPI 配置强制执行的。

### 正确范例

```python
# 后端路由 - 无尾随斜线
@router.get("")                      # GET /api/profile
@router.post("")                     # POST /api/profile
@router.put("/interests")            # PUT /api/profile/interests
@router.get("/browse")               # GET /api/discovery/browse
@router.post("/like/{user_id}")      # POST /api/discovery/like/{id}
```

```javascript
// 前端 axios 呼叫 - 无尾随斜线
await axios.get('/api/profile')
await axios.put('/api/profile/interests', data)
await axios.post('/api/profile/photos', formData)
```

### 错误范例（会导致 404）

```python
# 这些会导致 404 错误
@router.post("/")                    # 404
@router.put("/interests/")           # 404
@router.post("/like/{user_id}/")     # 404
```

```javascript
// 这些会导致 404 错误
await axios.get('/api/profile/')     // 404
await axios.put('/api/profile/interests/', data)  // 404
```

---

## 为什么这很重要

FastAPI 应用程式配置了 `redirect_slashes=False`：

```python
# backend/app/main.py
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    redirect_slashes=False,  # 不自动重定向
)
```

这意味着：
- `/api/profile` 返回 HTTP 200（正确）
- `/api/profile/` 返回 HTTP 404（错误）
- Authorization headers 在重定向时会丢失

---

## 快速检查清单

创建或修改 API 路由时：

- [ ] 路由定义无尾随斜线
- [ ] HTTP 方法正确（GET/POST/PUT/PATCH/DELETE）
- [ ] 路径参数使用 `{param}` 格式
- [ ] 回应模型使用 `response_model` 定义
- [ ] 错误处理使用 `HTTPException`
- [ ] 前端 axios 呼叫与后端路由完全匹配

---

## 参考资料

详细资讯请参考以下参考文件：

| 主题 | 档案 |
|------|------|
| 尾随斜线规则 | [trailing-slash-rules.md](references/trailing-slash-rules.md) |
| RESTful 原则 | [restful-principles.md](references/restful-principles.md) |

---

## 相关 Skills

- **backend-dev-fastapi** - FastAPI 开发指南
- **frontend-dev-vue3** - Vue 3 开发指南
