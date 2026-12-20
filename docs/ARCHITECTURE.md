# 🏗️ WeMatch 架构文档

## 📋 文档目的

本文档整合专案的核心架构设计、技术选型、开发策略与实作进度，作为开发团队的技术参考指南。

---

## 1. 专案概述

### 1.1 专案定义

```yaml
专案名称: WeMatch
专案类型: Web-based Dating Platform (网页版交友平台)
目标市场: 台湾（初期）
目标用户: 18岁以上成年人
开发阶段: MVP (Minimum Viable Product)
当前状态: Week 1-6 已完成
```

### 1.2 专案目标

**主要目标：**
- 提供安全、有趣的线上交友体验
- 透过兴趣和地理位置帮助用户找到合适对象
- 建立基于配对的即时聊天平台

**技术目标：**
- ✅ 建立可扩展的技术架构
- 🔄 达到 80% 以上测试覆盖率（后端现约 68%）

---

## 2. 系统架构

### 2.1 整体架构图

```
┌──────────────────────────────────────────────────────────┐
│                     用户端 (Browser)                      │
│  ┌──────────────────────────────────────────────────┐    │
│  │           Vue.js 3 Frontend                      │    │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────────┐    │    │
│  │  │  Views   │  │  Pinia   │  │  WebSocket   │    │    │
│  │  │Components│  │  Stores  │  │    Client    │    │    │
│  │  └──────────┘  └──────────┘  └──────────────┘    │    │
│  └──────────────────────────────────────────────────┘    │
└──────────────────────┬───────────────────────────────────┘
                       │ HTTPS / WSS
                       ▼
┌─────────────────────────────────────────────────────────┐
│                   FastAPI Backend                       │
│  ┌──────────────┐  ┌─────────────┐  ┌──────────────┐    │
│  │  API Routes  │  │  Services   │  │  WebSocket   │    │
│  │              │  │             │  │   Manager    │    │
│  └──────┬───────┘  └──────┬──────┘  └──────┬───────┘    │
│         │                 │                │            │
│         └──────────┬──────┴────────────────┘            │
│                    ▼                                    │
│            ┌──────────────┐                             │
│            │  SQLAlchemy  │                             │
│            │   2.0 Async  │                             │
│            │     ORM      │                             │
│            └───────┬──────┘                             │
└────────────────────┼────────────────────────────────────┘
                     │
        ┌────────────┴─────────────┐
        ▼                          ▼
┌───────────────┐          ┌──────────────┐
│  PostgreSQL   │          │    Redis     │
│ 17 + PostGIS  │          │     8.x      │
│               │          │              │
│  - Users      │          │  - Cache     │
│  - Profiles   │          │  - Sessions  │
│  - Matches    │          │  - 登入限制   │
│  - Messages   │          │              │
│  - Reports    │          └──────────────┘
└───────────────┘
```

### 2.2 技术栈详细说明

#### 后端技术栈

| 技术 | 版本 | 用途 | 状态 |
|------|------|------|------|
| **Python** | 3.13+ | 主要开发语言 | ✅ |
| **FastAPI** | 0.137+ | Web 框架 | ✅ |
| **SQLAlchemy** | 2.0 | ORM（Async） | ✅ |
| **PostgreSQL** | 17 | 主资料库 | ✅ |
| **PostGIS** | 3.5+ | 地理位置查询 | ✅ |
| **Redis** | 8.x | 快取/Session/登入限制 | ✅ 核心多服务已整合（含内存回退模式） |
| **Pydantic** | 2.13+ | 资料验证 | ✅ |
| **JWT** | PyJWT | 认证机制 | ✅ |
| **aiosmtplib** | 5.1+ | Email 发送服务 | ✅ |
| **Mailpit** | latest | Email 测试工具（开发） | ✅ |
| **Alembic** | 1.18+ | 资料库迁移 | ✅ |
| **pytest** | 9.1+ | 测试框架 | ✅ |
| **Ruff** | 由 pre-commit 管理（见 .pre-commit-config.yaml） | Linter + Formatter | ✅ |
| **pre-commit** | 由 pre-commit 管理（见 .pre-commit-config.yaml） | Git Hook 管理 | ✅ |

#### 前端技术栈

| 技术 | 版本 | 用途 | 状态 |
|------|------|------|------|
| **Vue.js** | 3.x | 前端框架 | ✅ |
| **Vite** | 8.x | 建构工具 | ✅ |
| **Pinia** | 3.x | 状态管理 | ✅ |
| **Vue Router** | 5.x | 路由管理 | ✅ |
| **Axios** | 1.x | HTTP 客户端 | ✅ |
| **WebSocket API** | 原生 | 即时通讯 | ✅ |
| **ESLint** | 10.x | Linter | ✅ |
| **Prettier** | 3.x | Formatter | ✅ |

### 2.3 资料库架构

#### 资料模型关系图

```
┌───────────────────────────┐
│           User            │  (用户基本资料)
├───────────────────────────┤
│ id (PK)                   │
│ email                     │
│ password_hash             │
│ email_verified            │
│ date_of_birth             │
│ trust_score               │
│ warning_count             │
│ is_active                 │
│ is_admin                  │
│ ban_reason                │
│ banned_until              │
│ password_reset_token      │
│ password_reset_expires    │
│ deleted_at                │  ← 软删除时间
│ created_at                │
│ updated_at                │
└─────────────┬─────────────┘
              │
              │ 1:1
              ▼
┌───────────────────────────┐
│          Profile          │  (个人档案)
├───────────────────────────┤
│ id (PK)                   │
│ user_id (FK)              │
│ display_name              │  ← 显示名称
│ bio                       │
│ gender                    │
│ location (PostGIS Point)  │
│ location_name             │
│ min_age_preference        │
│ max_age_preference        │
│ max_distance_km           │
│ gender_preference         │
│ is_complete               │
│ is_visible                │
│ last_active               │
│ created_at                │
│ updated_at                │
└─────────────┬─────────────┘
              │
      ┌───────┴──────────────────────────────────┐
      │ 1:N(一对多)                               │ N:M (多对多)
      ▼                                          ▼
┌─────────────────────────┐     ┌─────────────────────────┐
│          Photo          │     │       InterestTag       │  (兴趣标签)
│                         │     ├─────────────────────────┤
├─────────────────────────┤     │ id (PK)                 │
│ id (PK)                 │     │ name                    │
│ profile_id (FK)         │     │ category                │
│ url                     │     │ icon                    │
│ thumbnail_url           │     │ is_active               │
│ is_profile_picture      │     │ created_at              │
│ display_order           │     └─────────────────────────┘
│ file_size               │
│ width                   │
│ height                  │
│ mime_type               │
│ moderation_status       │  ← 审核状态 (pending/approved/rejected)
│ rejection_reason        │
│ reviewed_by             │
│ reviewed_at             │
│ auto_moderation_score   │
│ auto_moderation_labels  │
│ created_at              │
└─────────────────────────┘


┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│      Like       │     │      Pass       │     │      Match      │  (配对记录)
├─────────────────┤     ├─────────────────┤     ├─────────────────┤
│ id (PK)         │     │ id (PK)         │     │ id (PK)         │
│ from_user_id    │     │ from_user_id    │     │ user1_id        │
│ to_user_id      │     │ to_user_id      │     │ user2_id        │
│ created_at      │     │ passed_at       │     │ status          │
└────────┬────────┘     └────────┬────────┘     │ matched_at      │
         │                       │              │ unmatched_at    │
         │                       │              │ unmatched_by    │
         ▼                       ▼              └────────┬────────┘
   永久不再出现           24小时内不出现                     │
   在探索页              24小时后重新出现                    │
         │                       │                       │
         └───────────┬───────────┘                       │
                     │                                   │
                     └────── 互相喜欢时建立 Match ─────────┘
                                    │
                                    │ 1:N (一对多)
                                    ▼
                          ┌─────────────────────┐
                          │       Message       │  (聊天讯息)
                          ├─────────────────────┤
                          │ id (PK)             │
                          │ match_id (FK)       │
                          │ sender_id           │
                          │ content             │
                          │ message_type        │  (TEXT/IMAGE/GIF)
                          │ is_read (DateTime)  │  ← 读取时间
                          │ deleted_at          │  (软删除)
                          │ sent_at             │
                          └─────────────────────┘


┌─────────────────────┐          ┌─────────────────────┐
│     BlockedUser     │          │        Report       │  (举报记录)
├─────────────────────┤          ├─────────────────────┤
│ id (PK)             │          │ id (PK)             │
│ blocker_id          │          │ reporter_id         │
│ blocked_id          │          │ reported_user_id    │
│ reason              │          │ report_type         │
│ created_at          │          │ reason              │
└─────────────────────┘          │ evidence            │
                                 │ status              │
                                 │ admin_notes         │  ← 管理员备注
                                 │ reviewed_by         │
                                 │ reviewed_at         │
                                 │ created_at          │
                                 │ updated_at          │
                                 └─────────────────────┘


┌─────────────────────┐
│     Notification    │  (通知记录 - 持久化)
├─────────────────────┤
│ id (PK)             │  ← WebSocket 通知包含此 ID
│ user_id             │
│ type                │  (message/match/liked)
│ title               │
│ content             │
│ data (JSONB)        │
│ is_read             │  ← 前端透过 API 标记已读
│ created_at          │
└─────────────────────┘

**WebSocket 通知 Payload**（所有类型都包含 `notification_id` 供前端标记已读）:

| 类型                 | 栏位                                                    |
|----------------------|---------------------------------------------------------|
| notification_message | notification_id, match_id, sender_id, sender_name, preview, timestamp |
| notification_match   | notification_id, match_id, matched_user_id, matched_user_name, matched_user_avatar, timestamp |
| notification_liked   | notification_id, timestamp                              |


┌─────────────────────┐   ┌─────────────────────┐   ┌─────────────────────┐
│    SensitiveWord    │   │    ContentAppeal    │   │    ModerationLog    │
├─────────────────────┤   ├─────────────────────┤   ├─────────────────────┤
│ id (PK)             │   │ id (PK)             │   │ id (PK)             │
│ word                │   │ user_id             │   │ user_id             │
│ category            │   │ appeal_type         │   │ content_type        │
│ severity            │   │ rejected_content    │   │ original_content    │
│ action              │   │ violations          │   │ is_approved         │
│ (WARN/REJECT/       │   │ reason              │   │ violations          │
│  AUTO_BAN)          │   │ status              │   │ triggered_word_ids  │
│ is_active           │   │ admin_response      │   │ action_taken        │
│ is_regex            │   │ reviewed_by         │   │ created_at          │
│ description         │   │ reviewed_at         │   └─────────────────────┘
│ created_by          │   │ created_at          │
│ created_at          │   │ updated_at          │
│ updated_at          │   └─────────────────────┘
└─────────────────────┘


┌─────────────────────┐
│    TrustScoreLog    │  (信任分数变更审计日志 - User 1:N，admin「信任历史」UI)
├─────────────────────┤
│ id (PK)             │
│ user_id (FK)        │  ← 对应 User，1:N
│ action              │
│ adjustment          │
│ new_score           │
│ reason              │
│ created_at          │
└─────────────────────┘
```

### 2.4 PostGIS 地理位置查询

#### 为什么使用 PostGIS

WeMatch 作为交友平台，**地理位置搜索是核心功能**：
- 用户需要找到「附近的人」
- 配对算法需要计算用户间的实际距离
- 距离是配对评分的重要因素（占 20%）

**技术选型理由**：

| 方案 | 优点 | 缺点 | 结论 |
|------|------|------|------|
| **PostGIS** | 精确球面计算、原生 SQL 支援、高效空间索引 | 需要额外扩展 | ✅ 采用 |
| 应用层计算 | 简单 | 效能差、无法利用索引 | ❌ |
| Elasticsearch Geo | 全文搜索整合 | 额外维护成本 | ❌ |

#### Docker 映像选择

```yaml
# docker-compose.yml
services:
  postgres:
    image: postgis/postgis:17-3.5
```

**版本说明**：
- **PostgreSQL 17**：2024-09 发布，效能优化、JSON_TABLE 支援
- **PostGIS 3.5**：2024 年发布，支援最新空间函数
- **官方映像**：由 PostGIS 团队维护，预先安装扩展

#### 资料类型选择

```python
# backend/app/models/profile.py
from geoalchemy2 import Geography

class Profile(Base):
    # 使用 Geography 类型（而非 Geometry）
    location = Column(Geography(geometry_type='POINT', srid=4326))
```

**Geography vs Geometry**：

| 特性 | Geography | Geometry |
|------|-----------|----------|
| 座标系统 | 球面（地球表面） | 平面（笛卡尔） |
| 距离计算 | 公尺（精确） | 座标单位（需转换） |
| 适用范围 | 全球 | 小区域（城市级） |
| 效能 | 稍慢 | 较快 |
| **本专案选择** | ✅ 采用 | - |

**选择 Geography 的原因**：
- 交友平台用户分布全台湾，需要精确的球面距离
- `ST_Distance` 直接返回公尺，无需额外转换
- 未来扩展到其他国家时无需修改

#### 使用的 PostGIS 函数

| 函数 | 用途 | 使用位置 |
|------|------|----------|
| `ST_MakePoint(lng, lat)` | 从经纬度创建点 | 创建/更新个人档案 |
| `ST_SetSRID(..., 4326)` | 设定座标系统 | 创建/更新个人档案 |
| `ST_Distance(a, b, true)` | 计算球面距离（公尺） | 配对算法距离评分 |
| `ST_DWithin(a, b, dist, true)` | 范围内筛选 | 探索功能距离过滤 |

**代码范例**：

```python
# 1. 创建位置点（create_profile 函数）
from geoalchemy2.functions import ST_MakePoint, ST_SetSRID

profile.location = ST_SetSRID(
    ST_MakePoint(longitude, latitude),  # 注意：经度在前
    4326
)

# 2. 计算距离（MatchingService.browse_candidates 方法）
from sqlalchemy import func

distance_km = (
    func.ST_Distance(
        Profile.location,
        my_profile.location,
        True  # use_spheroid=True
    ) / 1000
).label('distance_km')

# 3. 范围筛选（MatchingService.browse_candidates 方法）
from geoalchemy2.functions import ST_DWithin

ST_DWithin(
    Profile.location,
    my_profile.location,
    max_distance_km * 1000,  # 公里转公尺
    True
)
```

#### 效能优化

- 使用 `ST_DWithin` 而非 `ST_Distance < X`（可利用 GIST 索引）
- 距离计算作为 SELECT 栏位，避免二次查询
- `selectinload` 预载入关联资料

#### ORM 整合（GeoAlchemy2）

```txt
# backend/requirements.txt
geoalchemy2==0.20.0
```

**GeoAlchemy2 功能**：
- SQLAlchemy 2.0 Async 支援
- 自动类型转换（WKB ↔ Python）
- PostGIS 函数映射（`ST_*` → Python 函数）

#### 测试配置

```python
# backend/tests/conftest.py
async with engine.begin() as conn:
    # 测试资料库需要启用 PostGIS 扩展
    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
```

#### 常见问题排除

**错误 1**：`function st_distance does not exist`
```bash
# 解决方案：启用 PostGIS 扩展
docker exec wematch_postgres psql -U wematch -d wematch \
  -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

**错误 2**：距离计算结果为 `None`
```python
# 原因：用户未设定位置
# 解决：检查 location 是否为空
if profile.location is None:
    distance_km = None
```

#### 相关文件

| 文件 | 说明 |
|------|------|
| `backend/app/models/profile.py` | Profile 模型定义（location 栏位） |
| `backend/app/api/profile.py` | 位置设定 API |
| `backend/app/services/matching_service.py` | 距离搜索逻辑（`browse_candidates`） |
| `docs/MATCHING_ALGORITHM.md` | 配对算法（距离评分） |

---

## 3. 功能与路线图

> 功能清单和开发路线图已独立维护，避免重复：

| 文档 | 说明 |
|------|------|
| **[FEATURES.md](FEATURES.md)** | 已完成功能清单（Week 1-6 详细说明） |
| **[ROADMAP.md](ROADMAP.md)** | 技术路线图（未来开发规划） |

---

## 4. 开发策略

> 详见 **Skill: wematch-quickstart** 的 [workflows.md](../.claude/skills/wematch-quickstart/references/workflows.md)

包含：
- Git 工作流程与分支策略
- Conventional Commits 规范
- TDD 测试流程（覆盖率 >80%）
- CI/CD 与发布流程

程式码规范详见 Skills：**[backend-dev-fastapi](../.claude/skills/backend-dev-fastapi/SKILL.md)**、**[frontend-dev-vue3](../.claude/skills/frontend-dev-vue3/SKILL.md)**

---

## 5. API 端点

> 完整 API 文档请参阅：http://localhost:8000/docs

---

## 6. 前端架构

| 目录 | 说明 |
|------|------|
| `src/views/` | 页面组件 |
| `src/components/` | 共用组件 |
| `src/stores/` | Pinia 状态管理 |
| `src/composables/` | Vue Composables |
| `src/api/` | API 客户端 |
| `src/router/` | 路由配置 |
| `src/assets/` | 静态资源 |
| `src/utils/` | 工具函式 |

---

## 7. 测试架构

### 7.1 测试概况

| 项目 | 说明 |
|------|------|
| 测试档案位置 | `backend/tests/` |
| 测试案例数 | 详见 `pytest --collect-only` |
| 覆盖率目标 | >80% |
| 测试框架 | pytest + pytest-asyncio |

> 最新测试统计请参考 [README.md](../README.md#-測試) 或执行 `pytest -v --cov=app`

### 7.2 测试工具

```python
# backend/pytest.ini
[pytest]
testpaths = tests
python_files = test_*.py
python_classes = Test*
python_functions = test_*
asyncio_mode = auto

# 测试命令
pytest -v                    # 详细输出
pytest --cov=app            # 测试覆盖率
pytest tests/test_safety.py # 特定档案
pytest -m unit              # 特定标记
```

---

## 8. 安全措施

> 详细安全策略请参考 **[SECURITY.md](SECURITY.md)**

**已实作的安全机制：**
- HttpOnly Cookie + CSRF 防护
- JWT 认证（Access + Refresh Token）
- 密码杂凑（bcrypt + SHA256 预处理）
- SQL 注入防护（SQLAlchemy ORM）
- XSS 防护（输入验证 + 输出编码）
- WebSocket Token 验证 + 异常连接清理
- 登入失败限制（Redis，5 次/15 分钟）
- 信任分数系统（自动行为监控）
- 内容审核系统（敏感词过滤）

---

## 9. 关键决策记录

### 9.1 技术选型

**选择 FastAPI（而非 Django）：**
- ✅ 原生支援 Async/Await
- ✅ 自动生成 API 文档
- ✅ 优秀的效能表现
- ✅ 现代化的开发体验

**选择 Vue 3（而非 React）：**
- ✅ Composition API 更直觉
- ✅ 轻量级框架
- ✅ 优秀的中文文档
- ✅ 学习曲线较平缓

**选择 PostgreSQL + PostGIS：**
- ✅ 强大的地理位置查询
- ✅ JSONB 支援
- ✅ 完善的关联式资料库
- ✅ 免费开源

### 9.2 架构决策

**采用前后端分离：**
- ✅ 前后端独立开发
- ✅ 更好的可扩展性
- ✅ 支援多端（Web、Mobile）

**使用 WebSocket（而非长轮询）：**
- ✅ 真正的即时通讯
- ✅ 减少伺服器负载
- ✅ 更好的用户体验

**TDD 开发方式：**
- ✅ 提高程式码品质
- ✅ 重构更安全
- ✅ 文档化测试案例

---

**文档版本：** 2.8.0
**最后更新：** 2025-12-26
**维护者：** 7even

---

**Happy Coding!**
