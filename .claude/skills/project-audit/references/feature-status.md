# 功能检查表

> 审查时逐项确认前后端功能是否对应完整。

---

## 认证系统

| 功能 | 后端 | 前端 | 状态 |
|-----|------|------|------|
| 用户注册 | `POST /api/auth/register` | Register.vue | ✅ |
| 用户登入 | `POST /api/auth/login` | Login.vue | ✅ |
| Email 验证 | `POST /api/auth/verify-email` | VerifyEmail.vue | ✅ |
| 忘记密码 | `POST /api/auth/forgot-password` | ForgotPassword.vue | ✅ |
| 重设密码 | `POST /api/auth/reset-password` | ResetPassword.vue | ✅ |
| 重设 Token 验证 | `GET /api/auth/verify-reset-token` | ResetPassword.vue | ✅ |
| 重发验证信 | `POST /api/auth/resend-verification` | VerifyEmail.vue | ✅ |
| 修改密码 | `POST /api/auth/change-password`（需旧密码，修改后 Token 失效） | Settings | ✅ |
| Token 刷新 | `POST /api/auth/refresh` | apiClient 拦截器 | ✅ |
| 登出 | `POST /api/auth/logout` | user.js | ✅ |
| 帐号删除（30 天宽限） | `POST /api/auth/delete-account` | Settings | ✅ |
| 管理员登入 | `POST /api/auth/admin-login` | AdminLogin.vue | ✅ |

## 个人档案

| 功能 | 后端 | 前端 |
|-----|------|------|
| 建立/获取/更新档案 | `POST/GET/PATCH /api/profile` | Profile.vue |
| 照片上传 | `POST /api/profile/photos` | PhotoUploader |
| 兴趣标签 | `PUT /api/profile/interests` | InterestSelector |

## 探索配对

| 功能 | 后端 | 前端 | 状态 |
|-----|------|------|------|
| 浏览候选人 | `GET /api/discovery/browse` | Discovery.vue | ✅ |
| 喜欢 | `POST /api/discovery/like/{user_id}` | Discovery.vue | ✅ |
| Pass 跳过 | `POST /api/discovery/pass/{user_id}`（matching 排除 24h 内 pass，背景清理 `pass_cleanup.py`） | Discovery.vue | ✅ |
| 撤销跳过 Rewind | `DELETE /api/discovery/pass/{user_id}`（只撤 Pass 不撤 Like；无记录回 404） | Discovery.vue「↩ 上一个」 | ✅ |
| 谁喜欢我 | `GET /api/discovery/likes-you`（免费开放；排除已喜欢／已配对／双向封锁／24h 内跳过） | LikesYou.vue（`/likes-you`） | ✅ |
| 空池放宽建议 | `GET /api/discovery/expand-suggestions`（距离 ×2、年龄 ±5 试算「+N 位」，后端不自动改偏好） | Discovery.vue 空池一键套用 → `PATCH /api/profile` | ✅ |
| 已喜欢我优先曝光 | `LIKED_ME_SORT_BONUS=15`，豁免 `MIN_MATCH_SCORE`，只影响排序不外泄（matching_service.py） | 卡片不透露（刻意） | ✅ |
| 每日 like 上限 | `FREE_DAILY_LIKE_LIMIT=50`，Redis 原子计数，超限回 HTTP 429（discovery.py:61,408,440） | Discovery.vue | ✅ |
| 配对列表 | `GET /api/discovery/matches`（含 `distance_km`、`common_interests`、`last_active`） | Matches.vue（距离／共同兴趣／在线状态） | ✅ |

## 聊天系统

| 功能 | 后端 | 前端 |
|-----|------|------|
| 对话列表 | `GET /api/messages/conversations` | ChatList.vue |
| 聊天记录 | `GET /api/messages/matches/{id}/messages` | Chat.vue |
| 即时讯息 | WebSocket `/ws` | useWebSocketStore |

## 安全功能

| 功能 | 后端 | 前端 |
|-----|------|------|
| 封锁用户 | `POST /api/safety/block/{id}` | ReportModal |
| 封锁列表 | `GET /api/safety/blocked` | Blocked.vue |
| 举报用户 | `POST /api/safety/report` | ReportModal |
| 我的举报 | `GET /api/safety/reports` | MyReports.vue |

## 安全 / 信任

| 功能 | 后端 | 前端 | 状态 |
|-----|------|------|------|
| 内容/敏感词审核 | `services/content_moderation.py` + 敏感词 CRUD `GET/POST/PATCH/DELETE /api/moderation/sensitive-words` | AdminDashboard | ✅ |
| 审核日志/统计 | `GET /api/moderation/logs`、`GET /api/moderation/stats` | AdminDashboard | ✅ |
| 申诉 appeals | `POST /api/moderation/appeals`、`GET /api/moderation/appeals\|appeals/my`、`POST /api/moderation/appeals/{id}/review`（照片申诉通过自动还原上架＋退信任分；同一内容限申诉一次） | AdminDashboard 申诉管理分页 | ✅ |
| 信任分数系统 | `services/trust_score.py` + 每日恢复 `trust_score_recovery.py` + 配对加权 `matching_service.py` | — | ✅ |
| 帐号删除 30 天宽限 | `POST /api/auth/delete-account`（auth.py:923）+ `services/account_cleanup.py` | Settings | ✅ |

## 通知系统

| 功能 | 后端 | 前端 |
|-----|------|------|
| 通知列表 | `GET /api/notifications` | Notifications.vue |
| 即时通知 | WebSocket | NotificationBell |

## 管理后台

| 功能 | 后端 | 前端 | 状态 |
|-----|------|------|------|
| 统计数据 | `GET /api/admin/stats` | AdminDashboard | ✅ |
| 举报处理 | `GET/POST /api/admin/reports` | AdminDashboard | ✅ |
| 照片审核 | `GET/POST /api/admin/photos/*`（pending/stats/{id}/review，驳回入隔离区；隔离照片预览 `GET /api/admin/photos/quarantine/{user_id}/{filename}`） | AdminDashboard | ✅ |
| 用户管理 | `GET /api/admin/users`（admin.py:270） | AdminDashboard | ✅ |
| 封禁/解封 | `POST /api/admin/users/ban\|unban`（admin.py:368,409） | AdminDashboard | ✅ |
| 信任分数历史 | `GET /api/admin/users/{user_id}/trust-logs`（admin.py:330） | AdminDashboard「信任分数历史」Modal | ✅ |

---

## 状态标记

| 标记 | 说明 |
|-----|------|
| ✅ | 前后端皆完成 |
| ⚠️ | 部分实现 |
| ❌ | 功能缺失 |
