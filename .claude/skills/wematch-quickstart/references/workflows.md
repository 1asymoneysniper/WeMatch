# 开发工作流程

> 仅列出专案规范。通用 Git/TDD 知识请直接询问 Claude。

---

## 分支命名

```
feature/   - 新功能      例: feature/user-profile-photos
fix/       - 错误修复    例: fix/login-404-error
refactor/  - 重构        例: refactor/auth-service
docs/      - 文档更新    例: docs/api-guide
test/      - 测试相关    例: test/profile-coverage
```

---

## Commit Message

使用 Conventional Commits 格式：

```
<type>: <subject>

类型:
feat      新功能
fix       错误修复
refactor  重构
style     格式调整
test      测试相关
docs      文档更新
chore     维护任务
perf      效能优化
```

范例：
```bash
git commit -m "feat: 新增照片上传功能"
git commit -m "fix: 修复 API 尾随斜线导致的 404 错误"
git commit -m "feat!: 更新认证机制为 JWT（破坏性变更）"
```

---

## 测试目标

| 指标 | 目标 |
|------|------|
| 总体覆盖率 | >80% |
| 关键业务逻辑 | >90% |

```bash
# 后端
pytest --cov=app --cov-report=term-missing

# 前端
npm run test:coverage
```
