# RESTful 设计原则

> 本文件只记录专案特有范例。通用 REST 知识请直接询问 Claude。

---

## HTTP 方法速查

| 方法 | 用途 | 幂等性 |
|------|------|--------|
| GET | 获取资源 | ✅ |
| POST | 创建资源 | ❌ |
| PUT | 完整更新 | ✅ |
| PATCH | 部分更新 | ❌ |
| DELETE | 删除资源 | ✅ |

---

## WeMatch API 范例

### Profile（个人档案）

```
GET    /api/profile                        # 获取个人档案
PATCH  /api/profile                        # 更新档案（部分更新）
PUT    /api/profile/interests              # 更新兴趣
POST   /api/profile/photos                 # 上传照片
DELETE /api/profile/photos/{photo_id}      # 删除照片
```

### Discovery（探索配对）

```
GET    /api/discovery/browse               # 浏览候选人
POST   /api/discovery/like/{user_id}       # 喜欢用户
POST   /api/discovery/pass/{user_id}       # 跳过用户
GET    /api/discovery/matches              # 配对列表
```

### Messages（讯息）

```
GET    /api/messages/conversations                  # 对话列表
GET    /api/messages/matches/{match_id}/messages    # 聊天记录
DELETE /api/messages/{message_id}                   # 删除讯息
```

### Safety（安全）

```
POST   /api/safety/block/{user_id}         # 封锁用户
DELETE /api/safety/block/{user_id}         # 解除封锁
GET    /api/safety/blocked                 # 封锁列表
POST   /api/safety/report                  # 举报用户
```

---

## 相关资源

- [SKILL.md](../SKILL.md) - 核心规则
