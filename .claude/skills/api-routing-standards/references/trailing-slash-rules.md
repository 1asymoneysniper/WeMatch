# 尾随斜线规则详细说明

> 基本规则已在 [SKILL.md](../SKILL.md) 说明。本文件提供检查工具和测试方法。

---

## 检查现有程式码

### 后端：搜寻错误的路由定义

```bash
cd backend

# 搜寻 @router.get("/") 等错误模式
grep -rn '@router\.get\("\/"\)' app/api/
grep -rn '@router\.post\("\/"\)' app/api/
grep -rn '@router\.put\("\/"\)' app/api/

# 搜寻任何以 / 结尾的路由
grep -rn '@router\.\w*\(".*\/"\)' app/api/
```

### 前端：搜寻带尾随斜线的 API 呼叫

```bash
cd frontend

# 搜寻 axios 呼叫中的尾随斜线
grep -rn "axios\.\w*('/api/.*/')" src/
grep -rn 'axios\.\w*("/api/.*/")' src/
```

---

## 快速测试

```bash
# 正确格式 - 应该返回 200
curl -w "\nHTTP: %{http_code}\n" -s -o /dev/null \
  http://localhost:8000/api/profile \
  -H "Authorization: Bearer $TOKEN"

# 错误格式 - 应该返回 404
curl -w "\nHTTP: %{http_code}\n" -s -o /dev/null \
  http://localhost:8000/api/profile/ \
  -H "Authorization: Bearer $TOKEN"
```

---

## 相关资源

- [SKILL.md](../SKILL.md) - 核心规则与范例
- [RESTful 原则](restful-principles.md)
