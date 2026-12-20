# 开发工具

> Claude 已内建 Context7 和 Chrome DevTools MCP 的使用能力。本文件仅记录专案特有的使用场景。

---

## Context7 常用查询

### 后端

```bash
# FastAPI
context7: get-library-docs "/fastapi" topic="routing"
context7: get-library-docs "/fastapi" topic="websocket"
context7: get-library-docs "/fastapi" topic="dependencies"

# SQLAlchemy Async
context7: get-library-docs "/sqlalchemy" topic="async session"
context7: get-library-docs "/sqlalchemy" topic="relationship loading"

# Pydantic
context7: get-library-docs "/pydantic" topic="validation"
```

### 前端

```bash
# Vue 3
context7: get-library-docs "/vuejs/core" topic="composition api"
context7: get-library-docs "/vuejs/core" topic="reactivity"

# Pinia
context7: get-library-docs "/vuejs/pinia" topic="actions"

# Vue Router
context7: get-library-docs "/vuejs/router" topic="navigation guards"
```

---

## Chrome DevTools 调试

### 404 错误排查

1. Network 标签 → 找到失败请求
2. 检查 Request URL 是否有尾随斜线
   ```
   ❌ http://localhost:8000/api/profile/
   ✅ http://localhost:8000/api/profile
   ```
3. 修复前端 axios 呼叫

### 认证问题排查

1. Application → Cookies → 优先检查 `access_token`、`csrf_token`（HttpOnly Cookie + CSRF Token 为主验证）
2. Application → LocalStorage → 检查 `access_token`（向后相容回退）
3. Network → 选择请求 → Headers → 检查 `Authorization`
4. 若 Token 无效：Console 执行 `localStorage.removeItem('access_token')`

### Vue 状态检查

1. Vue DevTools → Components → 查看 props/state
2. Vue DevTools → Pinia → 查看 store 状态
3. Console 手动触发：
   ```javascript
   const store = useProfileStore()
   await store.fetchProfile()
   ```
