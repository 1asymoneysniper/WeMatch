---
name: project-audit
description: 评估 WeMatch 专案健康状态时使用此 skill。协助检查功能完整性、前后端一致性、潜在错误和用户流程逻辑。适用于开发新功能前或 sprint 审查时。
---

# 专案审查

## 目的

检查 WeMatch 交友平台的健康状态：功能完整性、前后端一致性、用户流程逻辑。

---

## 快速检查指令

```bash
# 后端 API 端点
grep -rh "@router\.\(get\|post\|put\|patch\|delete\)" backend/app/api/ \
  | grep -oE '@router\.[a-z]+\("[^"]*"' | sort | uniq

# 前端 API 呼叫
grep -rh "apiClient\.\(get\|post\|put\|patch\|delete\)" frontend/src/ \
  | grep -oE "apiClient\.[a-z]+\('[^']*'" | sort | uniq

# 执行测试
cd backend && pytest -v --cov=app
```

---

## 审查检查清单

| 类别 | 检查点 |
|------|--------|
| 认证 | 注册、登入、Email 验证、密码重设 |
| 个人档案 | 编辑、照片上传、审核、兴趣 |
| 探索 | 浏览候选人、喜欢/跳过、偏好设定 |
| 聊天 | 即时讯息、已读状态、内容审核 |
| 安全 | 封锁、举报、举报记录 |
| 通知 | 即时通知、通知中心 |
| 管理后台 | 仪表板、举报处理、用户管理 |

---

## 参考资料

| 主题 | 档案 |
|------|------|
| 功能检查表 | [feature-status.md](references/feature-status.md) |
| 前后端差异检查 | [frontend-backend-gap.md](references/frontend-backend-gap.md) |
| E2E 测试指南 | [e2e-testing-guide.md](references/e2e-testing-guide.md) |

---

## 相关 Skills

- **wematch-quickstart** - 开发指南
- **backend-dev-fastapi** - 后端标准
- **frontend-dev-vue3** - 前端标准
