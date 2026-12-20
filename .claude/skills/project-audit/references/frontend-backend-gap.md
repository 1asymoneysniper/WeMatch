# 前后端差异检查

> 检查前后端 API 是否对应完整。

---

## 检查指令

### 列出后端 API

```bash
grep -rh "@router\.\(get\|post\|put\|patch\|delete\)" backend/app/api/ \
  | grep -oE '@router\.[a-z]+\("[^"]*"' | sort | uniq
```

### 列出前端 API 呼叫

```bash
grep -rh "apiClient\.\(get\|post\|put\|patch\|delete\)" frontend/src/ \
  | grep -oE "apiClient\.[a-z]+\('[^']*'" | sort | uniq
```

### 搜寻特定 API

```bash
# 后端是否有此端点
grep -rn "/api/some-endpoint" backend/app/api/

# 前端是否有呼叫
grep -rn "/api/some-endpoint" frontend/src/
```

---

## API 对应表

| 后端模组 | API 前缀 | 前端 Store/Component |
|---------|---------|---------------------|
| auth.py | `/api/auth/*` | user.js |
| profile.py | `/api/profile/*` | profile.js |
| discovery.py | `/api/discovery/*` | discovery.js |
| messages.py | `/api/messages/*` | chat.js |
| safety.py | `/api/safety/*` | safety.js |
| notifications.py | `/api/notifications/*` | notification.js |
| moderation.py | `/api/moderation/*` | AdminDashboard.vue |
| photo_moderation.py | `/api/admin/photos/*` | AdminDashboard.vue |
| websocket.py | `/ws/*` | websocket.js |
| admin.py | `/api/admin/*` | AdminDashboard.vue |

---

## 常见问题

| 类型 | 说明 |
|------|------|
| 后端有，前端无 | API 存在但前端未实现 |
| 前端有，后端无 | 前端呼叫但 API 不存在（404） |
| 参数不一致 | 栏位名称或类型不匹配 |
