# WeMatch 开发指南

> 详细开发流程请使用 **Skill: wematch-quickstart**

---

## 专案资讯

- **专案名称**: WeMatch 交友平台
- **技术栈**: FastAPI + Vue 3 + PostgreSQL + PostGIS + Redis
- **开发阶段**: MVP（Week 1-6 已完成）
- **测试覆盖率**: 目标 >80%（后端现约 68%）

---

## 快速开始（3 步骤）

```bash
# 1. 启动基础设施 (postgres / redis / mailpit)
docker compose up -d

# 2. 启动后端 (http://localhost:8000/docs)
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 3. 启动前端 (http://localhost:5173)
cd frontend && npm run dev
```

---

## 可用的 Skills

| Skill | 用途 |
|-------|------|
| **api-routing-standards** | API 路由规则 - 强制「无尾随斜线」以防止 404 错误 |
| **backend-dev-fastapi** | FastAPI + SQLAlchemy 2.0 Async 开发模式 |
| **frontend-dev-vue3** | Vue 3 Composition API + Pinia 开发模式 |
| **wematch-quickstart** | 完整开发流程、指令和故障排除 |
| **project-audit** | 专案健康检查 - 功能完整性和一致性 |
| **ui-ux-pro-max** | UI/UX 设计智能 - 67 种样式、96 种配色、字型配对与元件范例 |

### Skills 结构

```
.claude/skills/
├── api-routing-standards/
│   ├── SKILL.md
│   └── references/           # 尾随斜线规则、RESTful 原则
├── backend-dev-fastapi/
│   └── SKILL.md
├── frontend-dev-vue3/
│   └── SKILL.md
├── wematch-quickstart/
│   ├── SKILL.md
│   └── references/           # 指令、工具、故障排除、工作流程
├── project-audit/
│   ├── SKILL.md
│   └── references/           # 功能状态、前后端差异、E2E 测试指南
└── ui-ux-pro-max/
    ├── SKILL.md
    ├── data/
    └── scripts/
```

---

## 重要规则：禁止尾随斜线

所有 API 端点必须不使用尾随斜线。这是由 `redirect_slashes=False` 强制执行的。

```python
# 正确
@router.get("")                  # GET /api/profile
@router.put("/interests")        # PUT /api/profile/interests

# 错误（会导致 404）
@router.get("/")                 # 404
@router.put("/interests/")       # 404
```

```javascript
// 前端也必须没有尾随斜线
await axios.get('/api/profile')          // 正确
await axios.get('/api/profile/')         // 404
```

详细资讯请使用 **Skill: api-routing-standards**

---

## 专案结构

> 详见 [README.md](README.md#-專案結構)

---

## 常用指令

```bash
# 资料库
docker exec -it wematch_postgres psql -U wematch -d wematch

# 测试
cd backend && pytest -v --cov=app

# 程式码品质（commit 时自动执行）
pre-commit run --all-files            # 手动执行全部检查
ruff check backend/ --fix             # 后端 lint + 自动修复
ruff format backend/                  # 后端格式化
cd frontend && npm run lint:fix       # 前端 lint + 自动修复
cd frontend && npm run format         # 前端格式化

# 重置
docker compose down -v && docker compose up -d
```

完整指令列表请使用 **Skill: wematch-quickstart**

---

## 相关文件

- **README.md** - 专案概述（含快速开始）
- **docs/ARCHITECTURE.md** - 技术架构

---

## 核心原则

1. **禁止尾随斜线** - 所有 API 端点不使用 `/` 结尾
2. **非同步优先** - 后端使用 async/await
3. **Composition API** - 前端使用 `<script setup>`
4. **测试驱动** - TDD 开发流程
5. **使用 Skills** - 开发时参考 skills

---

## Design Context

### Users
- **目标用户**: 台湾 18+ 年轻族群，寻找真诚交友关系
- **使用情境**: 通勤、休息时间浏览，晚间深度互动
- **核心需求**: 在安全可靠的环境中认识新朋友，不追求速食式配对

### Brand Personality
- **三个关键词**: 活泼、时尚、年轻
- **语调**: 亲切友善、带点俏皮但不轻浮，像朋友间的对话
- **情感目标**: 安心与信任 + 期待与兴奋 + 轻松与愉悦 + 自信与被重视

### Aesthetic Direction
- **视觉风格**: 玫瑰红为主色的浪漫暖色系，搭配玻璃拟态与渐层效果
- **主题模式**: 仅亮色模式，以暖白色调（#fff1f2）为底
- **参考方向**: 注重个人特质展示、真诚交友的现代感设计
- **反面教材**: 避免 Tinder 式的随意/速食感 — 不要过度强调外貌滑卡，要突出个人特质与共同兴趣
- **UI 框架**: Naive UI + 自订元件，纯 CSS Variables Token 系统（无 Tailwind）
- **图示**: @vicons/ionicons5
- **动效**: 微互动为主（涟漪、光泽、浮动），尊重 `prefers-reduced-motion`

### Design Principles
1. **真诚优先于肤浅** — 设计应引导用户展示个人特质与兴趣，而非仅靠外貌吸引。卡片资讯布局、互动方式都应强化「了解这个人」的体验
2. **温暖但不廉价** — 使用玫瑰红渐层和微动效营造浪漫氛围，但保持设计的精致度与留白，避免过度装饰
3. **安全感贯穿始终** — 从视觉到互动都传递信任感。使用柔和阴影、圆角、温暖色调；避免突兀的弹窗或侵入性设计
4. **愉悦的微互动** — 每个操作都有适度的视觉回馈（配对成功的心跳动画、按钮涟漪效果），让交友过程充满期待感
5. **无障碍即包容** — WCAG AA 合规，触控目标 44px+，支援减少动效偏好，高对比文字变体。让每位用户都感到被重视
