# Cursor-based Pagination 技术说明

## 概述

WeMatch 的聊天讯息 API 使用 **Cursor-based Pagination**（游标分页），这是聊天应用的业界标准做法。

Slack、Discord 等主流聊天应用的 API 都采用类似的 cursor-based 分页机制。

## 为什么选择 Cursor-based Pagination？

### Offset-based vs Cursor-based 比较

| 比较项目 | Offset-based | Cursor-based |
|---------|--------------|--------------|
| 新资料插入 | 会导致资料重复或遗漏 | 不受影响 |
| 效能 | 大 offset 时效能差 (O(n)) | 使用索引，效能稳定 (O(1)) |
| 即时场景 | 不适合聊天等即时应用 | 专为即时场景设计 |
| 实现复杂度 | 简单 | 稍复杂 |

### 为什么 Offset-based 在聊天场景有问题？

假设有 100 条讯息，每页显示 10 条：

```
原始状态：
Page 1: [91-100]  ← 用户正在看
Page 2: [81-90]

此时对方发送新讯息（ID 101）

新状态：
Page 1: [92-101]
Page 2: [82-91]  ← 用户载入 Page 2，讯息 91 重复了！
```

Cursor-based 则不会有这个问题：
```
before_id=91 → 取 ID < 91 的讯息 → [81-90]
无论有多少新讯息插入，结果都是正确的
```

## API 使用方式

### 端点

```
GET /api/messages/matches/{match_id}/messages
```

### 查询参数

| 参数 | 类型 | 必填 | 预设值 | 说明 |
|------|------|------|--------|------|
| `before_id` | UUID | 否 | null | Cursor: 载入比此讯息 ID 更早的讯息 |
| `limit` | int | 否 | 50 | 每次载入数量（1-100）|

### 回应格式

```json
{
  "messages": [
    {
      "id": "uuid",
      "match_id": "uuid",
      "sender_id": "uuid",
      "content": "Hello!",
      "message_type": "TEXT",
      "is_read": "2025-12-10T10:00:00Z",
      "sent_at": "2025-12-10T09:55:00Z"
    }
  ],
  "has_more": true,
  "next_cursor": "uuid-of-oldest-message",
  "total": 150
}
```

### 栏位说明

- `messages`: 讯息列表，按时间正序排列（旧的在前，新的在后）
- `has_more`: 是否还有更早的讯息
- `next_cursor`: 本次结果中最旧讯息的 ID，供下次查询使用
- `total`: 总讯息数（供 UI 显示，如「共 150 则讯息」）

## 使用流程

### 1. 初次载入（进入聊天室）

不传 `before_id`，取最新 N 条讯息：

```javascript
// 前端
const result = await api.get('/messages/matches/{matchId}/messages')
// result: { messages: [...最新50条], has_more: true, next_cursor: "uuid", total: 150 }
```

```bash
# curl 测试
curl -X GET "http://localhost:8000/api/messages/matches/{match_id}/messages" \
  -H "Authorization: Bearer {token}"
```

### 2. 载入更多（向上滚动）

传入 `before_id`（上次的 `next_cursor`），取更早的讯息：

```javascript
// 前端
const result = await api.get('/messages/matches/{matchId}/messages', {
  params: { before_id: nextCursor }
})
// result: { messages: [...更早的讯息], has_more: false, next_cursor: null, total: 150 }
```

```bash
# curl 测试
curl -X GET "http://localhost:8000/api/messages/matches/{match_id}/messages?before_id={cursor}" \
  -H "Authorization: Bearer {token}"
```

### 3. 判断是否还有更多

当 `has_more` 为 `false` 时，表示已载入所有历史讯息。

## 前端实现范例

### Store (Pinia)

```javascript
const fetchChatHistory = async (matchId, beforeId = null, limit = 50) => {
  const params = { limit }
  if (beforeId) {
    params.before_id = beforeId
  }

  const response = await apiClient.get(`/messages/matches/${matchId}/messages`, { params })

  if (beforeId) {
    // 载入更多：将历史讯息插入到开头
    messages.value[matchId] = [
      ...response.data.messages,
      ...messages.value[matchId]
    ]
  } else {
    // 初次载入：直接覆盖
    messages.value[matchId] = response.data.messages
  }

  return response.data
}
```

### 页面 (Vue)

```javascript
// 状态
const nextCursor = ref(null)
const hasMore = ref(true)

// 初次载入
onMounted(async () => {
  const result = await chatStore.fetchChatHistory(matchId)
  hasMore.value = result.has_more
  nextCursor.value = result.next_cursor
})

// 载入更多（滚动到顶部时触发）
const loadMoreMessages = async () => {
  if (!hasMore.value || !nextCursor.value) return

  const result = await chatStore.fetchChatHistory(matchId, nextCursor.value)
  hasMore.value = result.has_more
  nextCursor.value = result.next_cursor
}
```

## 后端实现要点

### 1. 查询逻辑

```python
# 构建查询条件
conditions = [
    Message.match_id == match_id,
    Message.deleted_at.is_(None)
]

# 如果有 cursor，添加 before 条件
if before_id:
    # 反查游标讯息的 sent_at（端点内 inline 查询）
    cursor_result = await db.execute(
        select(Message.sent_at).where(Message.id == before_id)
    )
    cursor_sent_at = cursor_result.scalar_one_or_none()
    if cursor_sent_at:
        # 处理相同时间戳的讯息
        conditions.append(
            or_(
                Message.sent_at < cursor_sent_at,
                and_(
                    Message.sent_at == cursor_sent_at,
                    Message.id < before_id
                )
            )
        )

# 倒序取 limit+1 条（多取一条判断 has_more）
query = (
    select(Message)
    .where(and_(*conditions))
    .order_by(desc(Message.sent_at), desc(Message.id))
    .limit(limit + 1)
)
```

### 2. 处理结果

```python
# 判断是否有更多
has_more = len(messages) > limit
if has_more:
    messages = messages[:limit]

# 反转为正序（前端期望旧的在前）
messages = list(reversed(messages))

# 计算 next_cursor
next_cursor = messages[0].id if messages and has_more else None
```

## 注意事项

1. **索引优化**：确保 `(match_id, sent_at)` 有复合索引，提升查询效能
2. **相同时间戳**：使用 `(sent_at, id)` 组合排序，处理同一秒发送的多条讯息
3. **删除讯息**：软删除不影响 cursor，因为使用 `sent_at` 而非 `id` 排序

## 相关档案

- 后端 API: `backend/app/api/messages.py`
- 后端 Schema: `backend/app/schemas/message.py`
- 前端 Store: `frontend/src/stores/chat.js`
- 前端页面: `frontend/src/views/Chat.vue`
- 测试: `backend/tests/test_messages.py`
