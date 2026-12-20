# WeMatch 安全策略文档

## 认证与授权

### 双重认证机制（HttpOnly Cookie + Bearer Token）

WeMatch 支援两种认证方式，优先使用 HttpOnly Cookie 提供更高安全性。

**主要认证方式：HttpOnly Cookie（推荐）**
- Access Token: 30 分钟有效期（预设，可透过环境变数调整）
- Refresh Token: 30 天有效期
- 存储位置: HttpOnly Cookie（防止 XSS 攻击）
- 传输方式: 浏览器自动携带 Cookie + CSRF Token Header
- CSRF 防护: Double Submit Cookie Pattern

**备用认证方式：Bearer Token**
- 存储位置: localStorage（仅 Access Token；Refresh Token 仅存于 HttpOnly Cookie，前端不持久化，避免 XSS 窃取长效凭证）
- 传输方式: HTTP Authorization Header (`Bearer <token>`)
- CSRF 防护: 不需要（Token 本身即防护）

**Token 刷新（静默续期）：**
- 前端以 Cookie 中的 Refresh Token 呼叫 `/api/auth/refresh`（此端点不要求 CSRF Header）
- 触发时机：API 回 401 时（axios 拦截器）与进入需认证路由时（router guard），共用刷新 Mutex 避免 Token Rotation 竞态
- Refresh Token 每次刷新即轮换，旧 Token 加入黑名单

**技术实现位置：**
- Cookie 工具: `backend/app/core/cookie_utils.py`
- CSRF 验证: `backend/app/core/dependencies.py`（`get_current_user`）
- 前端整合: `frontend/src/stores/user.js`

**JWT Token Payload：**
| 栏位 | 说明 | 范例 |
|------|------|------|
| `sub` | 用户 ID | `"958dfaec-93a2-4988-a45a-aea93f9d2df6"` |
| `email` | 用户 Email | `"user@example.com"` |
| `email_verified` | Email 验证状态 | `true` |
| `is_admin` | 管理员权限（仅管理员登入时包含） | `true` |
| `iat` | Token 签发时间（用于全局失效检查） | `1766576000` |
| `exp` | Token 过期时间（iat + 30 分钟） | `1766577800` |
| `type` | Token 类型 | `"access"` |

> **安全设计**：`is_admin` 直接从 JWT Token 解析，而非存储在 localStorage，防止用户伪造管理员权限。

---

## CSRF (Cross-Site Request Forgery) 防护

### Double Submit Cookie Pattern

当使用 HttpOnly Cookie 认证时，系统自动启用 CSRF 防护：

**运作流程：**
1. **登入时**
   - 后端生成 CSRF Token (32 bytes 乱数，Base64 URL-safe 编码后约 43 字元)
   - 设置为非 HttpOnly Cookie (`csrf_token`)
   - 前端可读取此 Cookie

2. **发送请求时**
   - 前端从 Cookie 读取 `csrf_token`
   - 将 Token 放入 `X-CSRF-Token` Header
   - 浏览器自动附加 `csrf_token` Cookie

3. **后端验证**
   - 比对 Header 和 Cookie 中的 Token
   - 两者一致才允许请求

**适用范围：**
- 以 Cookie 认证的所有请求（含 GET）都必须带 `X-CSRF-Token`，缺少或不一致回 403
- 使用 Bearer Token 认证时不需要（Token 本身即防护）
- `/api/auth/refresh` 不经 `get_current_user`，不要求 CSRF Header

**实作位置：**
- CSRF 生成: `backend/app/core/cookie_utils.py:generate_csrf_token()`
- CSRF 验证: `backend/app/core/dependencies.py:_extract_token_from_cookie()`

---

## XSS (Cross-Site Scripting) 保护

### 已实施措施

1. **输入验证与清理**
   - Pydantic schemas 验证所有输入
   - 内容审核系统过滤恶意内容
   - 文件: `backend/app/services/content_moderation.py`

2. **输出编码**
   - FastAPI 自动 JSON 编码
   - 防止 HTML/JavaScript 注入

3. **HttpOnly Cookie**
   - Token 存储在 HttpOnly Cookie
   - JavaScript 无法读取（即使发生 XSS）

4. **Content Security Policy**
   - API 响应采最严格策略：`default-src 'none'; img-src 'self'; frame-ancestors 'none'`
   - `/docs`、`/redoc` 豁免（Swagger UI / ReDoc 需载入 CDN 脚本）
   - 同时设置 HSTS、X-Content-Type-Options、X-Frame-Options、Referrer-Policy
   - 文件: `backend/app/middleware/security_headers.py`

---

## SQL 注入防护

### 已实施措施

1. **使用 SQLAlchemy ORM**
   - 自动参数化查询
   - 防止 SQL 注入

2. **输入清理**
   - 搜索参数清理: `backend/app/api/admin.py`
   ```python
   # 只允许安全字符：字母、数字、@、.、-、_
   safe_search = re.sub(r'[^\w@.\-]', '', search)
   ```

---

## 敏感资料保护

### 密码安全

1. **密码杂凑**
   - 使用 bcrypt 演算法
   - 自动加盐 (salt)
   - SHA256 预处理避免 bcrypt 72 bytes 限制
   - 密码最大长度 128 字元（防 DoS）
   - 文件: `backend/app/core/security.py`

2. **密码强度要求**
   - 最少 8 个字元
   - 必须包含大写、小写、数字
   - 拒绝常见弱密码
   - 文件: `backend/app/schemas/auth.py`

### 个人资讯保护

1. **Email 脱敏**
   - 管理后台显示时自动脱敏
   - 范例: `user@example.com` → `us***r@example.com`
   - 函数: `backend/app/core/utils.py` (`mask_email`)
   - 使用: `backend/app/api/admin.py`

2. **Email 枚举防护**
   - 验证码错误与用户不存在返回相同错误讯息
   - 重新发送验证码无论用户是否存在都返回成功
   - 已验证的 Email 重新发送也返回成功（不泄露验证状态）
   - 防止攻击者透过错误讯息探测有效 Email

3. **密码重置后 Token 全局失效**
   - 密码变更后使该用户所有现有 Token 失效
   - 使用 Redis 记录失效时间戳（TTL: 7 天）
   - Token 验证时检查 `iat` 是否早于失效时间
   - 文件: `backend/app/services/token_invalidator.py`

4. **最小权限原则**
   - 普通用户无法查看其他用户的完整 email
   - 只有管理员可以查看（且经过脱敏）
   - 密码重置验证返回遮罩 email（如 `us***r@example.com`）

---

## WebSocket 安全

### Token 验证

1. **连接时验证**
   - 支援 Cookie 或 Bearer Token
   - 检查 Token 类型（必须是 access token）
   - 检查 Token 过期时间
   - 检查 Token 是否在黑名单中（已登出）
   - 文件: `backend/app/websocket/manager.py`

2. **异常连接清理**
   - 30 秒心跳间隔发送 ping
   - 90 秒无回应超时检测
   - 自动清理异常断线
   - 防止资源泄漏
   - 文件: `backend/app/websocket/manager.py`

### 配对授权检查

1. **聊天讯息（chat_message）**
   - 发送前验证发送者为配对成员且配对为 ACTIVE（DB 查询）
   - 非成员无法向配对发送讯息

2. **加入聊天室（join_match）**
   - 加入房间前验证成员资格（DB 查询）
   - 防止非成员取得 match_id 后加入房间窃听讯息

3. **打字指示器（typing）**
   - 发送者必须已在房间内才可广播（in-memory 检查）
   - 房间成员资格已由 join_match 的 DB 验证把关，
     高频打字事件因此无需逐次查询 DB
   - 防止非成员对任意配对伪造打字状态
   - 文件: `backend/app/api/websocket.py`

---

## 速率限制（Rate Limiting）

### 已实施措施

0. **全域 IP 速率限制（slowapi + Redis）**
   - 所有 API 端点共用 60 次/分钟 per IP（application-level 共享计数）
   - 登入/注册/管理员登入另设 10 次/5 分钟 per IP（装饰器独立计数，与下方 email-based 限制互补）
   - `/health` 健康检查豁免（供监控轮询）；`/uploads` 静态档案不计入
   - Redis 不可用时自动回退内存计数（单实例部署下行为一致）
   - 429 回应带 `Retry-After` 与 `X-RateLimit-*` headers（已加入 CORS expose_headers）
   - ⚠️ 反向代理部署时 uvicorn 需以 `--proxy-headers --forwarded-allow-ips='<代理 IP>'` 启动，才能取得真实用户 IP
   - 文件: `backend/app/core/rate_limit.py`、测试: `backend/tests/test_rate_limit.py`

1. **登入失败限制**
   - 使用 Redis 追踪失败次数
   - 5 次失败后锁定 15 分钟
   - 文件: `backend/app/services/login_limiter.py`

2. **验证码暴力破解防护**
   - 使用 Redis 追踪验证失败次数
   - 5 次失败后锁定 15 分钟
   - 成功验证后自动清除计数
   - 文件: `backend/app/services/verification_limiter.py`

3. **低信任用户讯息限制**
   - 见「信任分数系统」章节

4. **每日喜欢次数限制**
   - 使用 Redis 追踪每日喜欢次数（`like:daily:{user_id}:{date}`，TTL 24h）
   - 免费用户 50 次/日，超限回传 429 Too Many Requests
   - Redis 不可用时放行（不阻断核心功能）
   - 文件: `backend/app/api/discovery.py`

---

## 信任分数系统

### 自动行为监控

WeMatch 使用信任分数系统自动追踪用户行为，维护平台安全。

**安全应用：**

1. **配对排序整合**
   - 高信任用户优先推荐（5 分权重）
   - 低信任用户（< 20 分）几乎不被推荐

2. **自动功能限制**
   - 低信任用户（< 20 分）每日讯息上限 20 则
   - 使用 Redis 追踪每日发送次数
   - 防止垃圾讯息和骚扰行为

3. **并发安全**
   - 使用资料库事务保证分数更新原子性
   - 分数边界保护（0-100）

**实作位置：**
- 服务层: `backend/app/services/trust_score.py`
- 测试: `backend/tests/test_trust_score.py`
- 文档: [TRUST_SCORE_SYSTEM.md](./TRUST_SCORE_SYSTEM.md)

---

## 安全配置清单

### ✅ 已实施

- [x] HttpOnly Cookie 认证（防 XSS）
- [x] CSRF Token 防护（Double Submit Cookie）
- [x] SameSite Cookie 属性
- [x] CORS 配置
- [x] 密码杂凑 (bcrypt)
- [x] 密码强度验证
- [x] SQL 注入防护 (ORM)
- [x] XSS 输入验证
- [x] WebSocket token 验证
- [x] WebSocket 配对授权检查（chat_message / join_match / typing）
- [x] 异常连接清理
- [x] 资料库索引优化
- [x] Email 脱敏
- [x] 内容审核系统
- [x] 输入长度限制
- [x] 登入失败次数限制（Redis，5 次/15 分钟）
- [x] 验证码暴力破解防护（Redis，5 次/15 分钟）
- [x] 密码重置后 Token 全局失效（Redis）
- [x] Email 枚举防护
- [x] 验证码使用加密安全随机数生成（secrets.choice）
- [x] 信任分数系统（自动行为监控 + 功能限制）
- [x] Redis 密码认证（requirepass + 端口仅绑定 127.0.0.1）
- [x] HTTP 安全 Headers（HSTS、CSP、X-Frame-Options、X-Content-Type-Options、Referrer-Policy）
- [x] 照片 EXIF 元资料去除（重新编码去除 GPS / 设备资讯，并先套用 Orientation 转正）
- [x] 驳回照片移出公开服务（实体档案移入 `/uploads` 静态挂载之外的隔离目录，仅管理员预览端点可存取，含认证与路径穿越防护）
- [x] Docker Compose 密码可由环境变数覆写（根目录 `.env`，见 `.env.example`）
- [x] 全域 IP 速率限制（slowapi + Redis，60 次/分钟 per IP；认证端点 10 次/5 分钟）

### ⚠️ 建议改进

详见 [ROADMAP.md](./ROADMAP.md) Phase 2 安全相关项目。
