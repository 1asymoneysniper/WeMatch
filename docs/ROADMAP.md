# 技术路线图

> 本文档描述专案的开发规划和里程碑。

---

## MVP 已完成功能

> 详细功能清单请参阅 **[FEATURES.md](FEATURES.md)**

---

## Phase 2: 基础强化

**目标**: 提升注册转化率与基本安全防护

### 认证
- [ ] 社交媒体登入（Google、Facebook、Apple）
- [ ] 手机号码验证（SMS OTP）

### 安全
- [x] 全局速率限制（slowapi + Redis，60 次/分钟 per IP；认证端点 10 次/5 分钟）
- [x] 安全 Header（CSP、HSTS、X-Frame-Options、X-Content-Type-Options）
- 其余认证/安全细项（CSRF、Token 黑名单、登入锁定、Email/验证码速率限制等）已实作，详见 FEATURES.md

### 基础设施
- [ ] 整合 AWS S3 档案储存

### 内容安全
- [ ] 照片自动审核（整合 AWS Rekognition / Google Cloud Vision / Azure Computer Vision 或自建 ML 模型）
      目前照片一律走人工审核；`PhotoModerationService.auto_moderate()` 已预留接口，
      `photos.auto_moderation_score` / `auto_moderation_labels` 栏位可直接承接审核结果

### 用户体验
- [x] 每日喜欢次数限制（免费用户每日 50 次，Redis 原子计数，超限回传 429）
- [ ] 推播通知（FCM）

---

## Phase 3: 监控与稳定

**目标**: 生产环境稳定性

- [ ] Sentry 错误追踪
- [ ] Cloudflare CDN 配置

### 生产环境架构

```text
Internet
    │
    ▼
┌─────────────────┐
│   Cloudflare    │ (CDN + DDoS Protection)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│     Nginx       │ (反向代理 + SSL)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│     FastAPI     │
└────────┬────────┘
         │
    ┌────┴────┐
    ▼         ▼
┌───────┐ ┌───────┐
│ PgSQL │ │ Redis │
└───────┘ └───────┘
```

---

## Phase 4: 变现

**目标**: 建立收入来源

- [ ] VIP 会员系统
- [ ] Super Like 功能
- [ ] Boost 曝光功能
- [ ] 金流整合（绿界）

> 「查看谁喜欢我」原本列在此阶段变现，已改为 MVP **免费**功能上线（`/likes-you` 页面）。
> 理由：模糊化 teaser 的操弄感与品牌调性「安全感贯穿始终」冲突，且现阶段谈变现太早。
> 同期上线的「Rewind 撤销跳过」（`DELETE /api/discovery/pass/{user_id}`）基于同一理由也不设付费墙。
> 详见 FEATURES.md Week 3 与 MATCHING_ALGORITHM.md。

---

## Phase 5: 优化（视数据决定）

**目标**: 根据用户数据决定优化方向

### 可选功能
- [ ] 配对演算法微调
- [ ] 语音讯息
- [ ] Email 通知

### 扩展性（用户量 > 10 万时考虑）
- [ ] Redis WebSocket Pub/Sub
- [ ] 资料库索引优化
- [ ] 读写分离

---

## 已移除的规划

以下功能经评估后认为不必要或过度设计：

| 功能 | 移除原因 |
|------|----------|
| 2FA | 交友 App 不需要 |
| IP 黑名单 | 速率限制已足够 |
| 病毒扫描 | 只上传图片不需要 |
| 照片自动审核 | 成本高，可人工审核 |
| SMS 通知 | 成本高，用推播代替 |
| 实名制验证 | 成本高、用户抗拒 |
| 限时动态 | 开发成本高 |
| 线下活动配对 | 不同产品方向 |
| 群组聊天 | 交友 App 不需要 |
| 视讯通话 | WebRTC 复杂度极高 |
| ELO 分数系统 | 复杂且效果难验证 |
| 协同过滤推荐 | 需大量数据，早期没用 |
| ML/AI 功能 | 需专门团队 |

---

最后更新：2026-08-24
