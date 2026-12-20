# WeMatch 测试指南

**测试范围**: Week 1-6 功能
**最后更新**: 2025-12-26

---

## 目录

1. [环境准备](#1-環境準備)
2. [测试帐号资讯](#2-測試帳號資訊)
3. [功能测试流程](#3-功能測試流程)
4. [测试检查清单](#4-測試檢查清單)
5. [API 测试命令](#5-api-測試命令)
6. [常见问题排查](#6-常見問題排查)

---

## 1. 环境准备

### 1.1 启动开发环境

```bash
# 1. 启动资料库和 Redis
docker compose up -d

# 2. 启动后端（新终端）
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 3. 启动前端（新终端）
cd frontend
npm run dev
```

### 1.2 验证服务状态

| 服务 | 网址 | 预期结果 |
|------|------|----------|
| 后端 API | http://localhost:8000/health | `status: healthy` JSON 回应 |
| API 文档 | http://localhost:8000/docs | Swagger UI |
| 前端应用 | http://localhost:5173 | Vue 应用 |

### 1.3 浏览器要求

- Chrome 100+ / Edge 100+ / Firefox 100+ / Safari 15+
- 需启用：JavaScript、Cookies、LocalStorage、WebSocket

### 1.4 测试前准备

开启浏览器开发者工具（`F12`）：

- **Console**：查看错误讯息
- **Network**：监控 API 请求
- **Application**：查看 LocalStorage

---

## 2. 测试帐号资讯

### 建议测试帐号（需自行注册）

| 帐号 | Email | 密码 | 性别 |
|------|-------|------|------|
| Alice | alice@example.com | Password123 | 女性 |
| Bob | bob@example.com | Password123 | 男性 |
| Carol | carol@example.com | Password123 | 女性 |
| David | david@example.com | Password123 | 男性 |

> **注意**: 密码必须包含至少一个大写字母。如果帐号不存在，需要先自行注册。

### 测试资料范例

**个人档案：**

- 显示名称：Alice / Bob
- 性别：女性 / 男性
- 生日：1995-06-15 / 1990-03-20
- 位置：台北市信义区 (25.0330, 121.5654)

**兴趣标签：** 选择 3-10 个（旅游、美食、运动、音乐等）

---

## 3. 功能测试流程

### 3.1 用户注册与登入

#### 测试案例：新用户注册

1. 访问 http://localhost:5173/register
2. 填写表单：

   ```text
   Email: test_user@example.com
   密码: TestPass123!
   姓名: 测试用户
   性别: 男性
   生日: 1995-06-15
   ```

3. 点击「注册」

**预期结果：**

- 注册成功，自动跳转
- Network: `POST /api/auth/register` 返回 `201`

#### 测试案例：用户登入

1. 访问 http://localhost:5173/login
2. 填写 Email 和密码
3. 点击「登入」

**预期结果：**

- 登入成功，跳转到首页
- LocalStorage 储存 `access_token`（主验证机制为 HttpOnly Cookie + CSRF Token，localStorage 仅为向后相容回退）
- Network: `POST /api/auth/login` 返回 `200`

---

### 3.2 个人档案管理

#### 测试案例：建立/编辑个人档案

1. 访问 http://localhost:5173/profile
2. 填写：显示名称、性别、个人简介、地理位置
3. 点击「储存」

**预期结果：**

- Network: `POST /api/profile` 返回 `201` 或 `PATCH /api/profile` 返回 `200`

#### 测试案例：上传照片

1. 在个人档案页面点击「上传照片」
2. 选择 1-6 张照片（JPG/PNG，< 5MB）
3. 上传

**预期结果：**

- 照片显示在个人档案中
- 第一张自动设为主头像
- Network: `POST /api/profile/photos` 返回 `201`

#### 测试案例：设定兴趣标签

1. 点击「编辑兴趣」
2. 选择 3-10 个标签
3. 储存

**预期结果：**

- Network: `PUT /api/profile/interests` 返回 `200`

---

### 3.3 探索与配对

#### 测试案例：浏览候选人

1. 访问 http://localhost:5173/discovery
2. 观察显示的候选人卡片

**预期结果：**

- 显示：照片、姓名、年龄、距离、共同兴趣、配对分数
- 候选人符合偏好设定
- Network: `GET /api/discovery/browse` 返回 `200`

#### 测试案例：喜欢候选人

1. 点击「❤️」按钮或按键盘 → 方向键

**预期结果：**

- 卡片滑出，显示下一位
- Network: `POST /api/discovery/like/{user_id}` 返回 `200`
- 若双方互相喜欢：显示「配对成功」弹窗

#### 测试案例：跳过候选人

1. 点击「✖️」按钮或按键盘 ← 方向键

**预期结果：**

- 卡片滑出，该用户 24 小时内不再出现
- Network: `POST /api/discovery/pass/{user_id}` 返回 `200`

#### 测试案例：撤销跳过（Rewind）

1. 先跳过一位候选人
2. 点击卡堆上方的「↩ 上一个」按钮

**预期结果：**

- 该用户回到卡堆顶端，按钮变回不可点（一次只能撤销最后一位）
- Network: `DELETE /api/discovery/pass/{user_id}` 返回 `200`
- 重新整理后仍不再被 24h 规则排除（后端记录已删除）
- 只支援撤销跳过；喜欢（含已成配对者）不提供撤销

#### 测试案例：空池放宽建议

1. 把偏好调到极窄（例如距离 1 公里）让候选池为空
2. 观察空池画面

**预期结果：**

- Network: `GET /api/discovery/expand-suggestions` 返回 `200`
- 显示「距离放宽到 N 公里（+M 位）」之类的一键按钮（没有帮助时不显示）
- 点击后 `PATCH /api/profile` 真的更新偏好，并重新载入候选人

#### 测试案例：谁喜欢我

1. 用另一个帐号喜欢目前登入的用户
2. 访问 http://localhost:5173/likes-you （或点击「有人喜欢你」通知）

**预期结果：**

- Network: `GET /api/discovery/likes-you` 返回 `200`
- 列出该用户，依喜欢时间新到旧排序
- 在这页按喜欢 → **必定**显示「配对成功」弹窗
- 已回应（喜欢或 24h 内跳过）的人不再出现在列表

---

### 3.4 即时聊天

#### 测试案例：进入聊天室

1. 从配对列表点击一个配对

**预期结果：**

- 跳转到 `/messages/{match_id}`
- WebSocket 连接成功（Console 显示 "WebSocket connected"）
- Network: WebSocket 连接到 `ws://localhost:8000/ws`

#### 测试案例：即时讯息（需两个浏览器）

1. **视窗 A**：Alice 登入，进入与 Bob 的聊天室
2. **视窗 B**：Bob 登入（无痕模式），进入与 Alice 的聊天室
3. Alice 发送讯息

**预期结果：**

- Alice 视窗：讯息立即显示在右侧
- Bob 视窗：**即时**收到讯息（不需刷新），显示在左侧

#### 测试案例：已读状态（即时更新）

1. **视窗 A**：Alice 发送讯息给 Bob
2. **视窗 B**：Bob 进入聊天室查看讯息

**预期结果：**

- Alice 视窗的讯息**即时**从「✓ 已送达」变成「✓✓ 已读」（不需刷新）
- Network: `POST /api/messages/matches/{match_id}/read-all` 返回 `204`
- WebSocket: Alice 收到 `read_receipt` 事件，触发 UI 即时更新

#### 测试案例：删除讯息

1. 右键点击自己的讯息
2. 选择「删除」

**预期结果：**

- 讯息消失
- Network: `DELETE /api/messages/{message_id}` 返回 `204`

---

### 3.5 安全功能

#### 测试案例：封锁用户

1. 在聊天室点击「⋮」按钮
2. 选择「封锁」并确认

**预期结果：**

- 该用户从探索列表消失
- 配对状态变为 BLOCKED
- Network: `POST /api/safety/block/{user_id}` 返回 `201`

#### 测试案例：查看/解除封锁

1. 访问 http://localhost:5173/blocked
2. 点击「解除封锁」

**预期结果：**

- Network: `DELETE /api/safety/block/{user_id}` 返回 `200`

#### 测试案例：举报用户

1. 点击「举报」按钮
2. 选择类型（INAPPROPRIATE / HARASSMENT / FAKE / SCAM / OTHER）
3. 填写原因并提交

**预期结果：**

- Network: `POST /api/safety/report` 返回 `201`

---

## 4. 测试检查清单

### 用户认证（Week 1）

- [ ] 新用户注册成功
- [ ] 用户登入成功
- [ ] Token 正确储存
- [ ] 登出功能正常

### 个人档案（Week 2）

- [ ] 建立个人档案
- [ ] 上传 1-6 张照片
- [ ] 设定 3-10 个兴趣标签
- [ ] 编辑/删除功能正常
- [ ] 档案完整度检查正确

### 探索与配对（Week 3）

- [ ] 浏览候选人（符合偏好）
- [ ] Like / Pass 功能正常
- [ ] 配对成功提示
- [ ] 配对列表正确显示

### 即时聊天（Week 4）

- [ ] WebSocket 连接成功
- [ ] 发送/接收讯息即时
- [ ] 已读状态更新
- [ ] 删除讯息功能
- [ ] 聊天记录载入

### 安全功能（Week 5）

- [ ] 封锁/解除封锁用户
- [ ] 举报用户（5 种类型）
- [ ] 封锁列表查看

### 效能与稳定性

- [ ] 页面载入 < 2 秒
- [ ] API 回应 < 500ms
- [ ] Console 无红色错误
- [ ] WebSocket 稳定连接

---

## 5. API 测试命令

```bash
# 取得 Token
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","password":"Password123"}' | jq -r '.access_token')

# 浏览候选人
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/browse?limit=10"

# 喜欢用户
curl -X POST -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/like/{USER_ID}"

# 撤销跳过（Rewind，只支援撤销 pass）
curl -X DELETE -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/pass/{USER_ID}"

# 谁喜欢我
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/likes-you"

# 空池放宽建议
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/expand-suggestions"

# 查看配对
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/discovery/matches"

# 查看对话列表
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/messages/conversations"

# 查看聊天记录
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/messages/matches/{MATCH_ID}/messages"
```

---

## 6. 常见问题排查

### 问题 1：配对列表一直转圈圈

**排查：**

1. Console 查看错误讯息
2. Network 检查 `/api/discovery/matches` 状态码：
   - `200` ✅ 正常
   - `401` ❌ Token 失效
   - `307` ❌ URL 格式错误（检查尾随斜线）

**解决：** 重新登入或 `localStorage.clear()`

---

### 问题 2：WebSocket 无法连接

**排查：**

1. Console 检查 WebSocket 状态
2. Network > WS 标签，确认 `101 Switching Protocols`
3. 确认后端运行：`curl http://localhost:8000/health`

**解决：** 重新整理页面或重启后端

---

### 问题 3：讯息没有即时更新

**排查：**

1. 确认 WebSocket 连接状态
2. 确认在正确的聊天室（URL 包含正确的 match_id）

**解决：** 重新整理页面

---

### 问题 4：307 重定向错误

**原因：** API URL 尾随斜线格式错误

**确认：**

- ✅ 正确: `/api/profile`
- ❌ 错误: `/api/profile/`

**解决：** 清除浏览器快取

---

### 问题 5：图片无法上传

**可能原因：**

- 档案过大（> 5MB）
- 格式不支援（只支援 JPG/PNG）
- 已达 6 张上限

**解决：** 压缩图片或删除旧照片

---

## 自动化测试

### 后端测试（pytest）

```bash
# 运行 pytest 测试
cd backend
pytest tests/ -v

# 查看测试覆盖率
pytest --cov=app --cov-report=html
```

### 前端测试（Vitest）

```bash
cd frontend
npm run test            # watch 模式
npm run test:coverage   # 覆盖率报告
```

---

## 进阶测试场景

### 场景 1：多人配对

1. 创建 4 个用户（Alice, Bob, Carol, Dave）
2. Alice 喜欢 Bob 和 Dave
3. 测试多个配对同时聊天

### 场景 2：配对后封锁

1. Alice 和 Bob 配对成功并开始聊天
2. Alice 封锁 Bob
3. 验证配对解除、无法发送讯息

### 场景 3：压力测试

1. 创建 10+ 个用户
2. 同时在多个聊天室发送讯息
3. 测试 WebSocket 稳定性
