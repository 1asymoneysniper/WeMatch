# 信任分数系统（Trust Score System）

## 📋 系统概述

信任分数系统是 WeMatch 平台的信誉管理机制，透过自动追踪用户行为来维护平台健康度与安全性。

### 核心目标

1. **奖励正向行为** - 鼓励用户完成验证、积极互动
2. **惩罚负向行为** - 遏制违规、骚扰、诈骗等不当行为
3. **优化配对品质** - 优先推荐高信任度用户
4. **自动功能限制** - 限制低信任用户的破坏行为

---

## 🎯 分数系统设计

### 分数范围

| 分数范围 | 状态 | 说明 |
|----------|------|------|
| 70-100 | 高度信任 | 配对排序优先，无限制 |
| 50-69 | 正常 | 新用户预设值，正常使用 |
| 30-49 | 需关注 | 配对排序略降，建议改善行为 |
| 20-29 | 受限 | 配对排序大幅降低 |
| 0-19 | 高度可疑 | 配对不推荐，每日讯息上限 20 则 |

**预设分数**: 50（新用户注册时）

---

## 📊 分数调整规则

### 正向行为（加分）

| 行为 | 分数变化 | 触发条件 | 实作位置 |
|------|----------|----------|----------|
| Email 验证完成 | **+5** | 首次验证 Email 成功 | `auth.py` verify_email |
| 被喜欢 | **+1** | 其他用户喜欢你 | `discovery.py` like_user |
| 配对成功 | **+2** | 双方互相喜欢 | `discovery.py` like_user |
| 正向互动 | **+1** | 用户轮流发送讯息时双方各获得（上一发送者≠当前发送者才算回应，每配对每日三次，每人每日上限 +3） | `websocket.py` handle_chat_message |
| 申诉通过（误判救济） | **+3** | 照片/内容申诉通过，退还驳回时扣除的分（`content_violation` 的镜像退还，不受恢复行为的 50 分上限限制；同一内容限申诉一次防刷分） | `moderation.py` review_appeal |

### 负向行为（扣分）

| 行为 | 分数变化 | 触发条件 | 实作位置 |
|------|----------|----------|----------|
| 举报被确认 | **-10** | 管理员确认举报成立 | `admin.py` review_report |
| 发送违规内容 | **-3** | 讯息包含敏感词/可疑模式 | `websocket.py` handle_chat_message |
| 照片审核驳回 | **-3** | 管理员驳回照片（同 `content_violation` 事件） | `photo_moderation.py` review_photo |
| 被封锁 | **-2** | 其他用户封锁你 | `safety.py` block_user |

### 恢复行为（加分，上限为预设分 50）

| 行为 | 分数变化 | 触发条件 | 实作位置 |
|------|----------|----------|----------|
| 举报被驳回 | **+5** | 管理员驳回举报（每笔举报仅补偿一次） | `admin.py` review_report |
| 每日自动恢复 | **+1** | 低于 50 分的活跃用户，每日批次执行 | `trust_score_recovery.py` |

> 恢复行为（`RECOVERY_ACTIONS`）以预设分 50 为上限且不降低现有分数：
> 被误报用户可逐步翻身，真正违规者无法靠时间恢复高信任状态。

---

## 🔄 自动恢复机制

低信任分数会降低配对排序权重，导致被推荐机率减少，形成「被误报 → 没有互动 → 无法加分」的恶性循环。自动恢复机制提供两条出路：

### 1. 每日衰减恢复

- **规则**: `trust_score < 50` 的用户每日 +1，封顶于 50
- **排除**: 软删除（`deleted_at`）与停权（`is_active = False`）用户
- **执行方式**: lifespan 背景任务每小时检查，以 Redis 日期锁（`trust:daily_recovery:{YYYY-MM-DD}`，SET NX，TTL 48h）确保每日只执行一次（应用重启不重复加分；执行失败时释放锁让下一轮重试）
- **审计**: 每笔恢复写入 `trust_score_logs`（action = `daily_recovery`）
- **恢复速度**: 举报成立一次（-10）约需 10 天自然恢复，违规成本仍然显著

### 2. 举报驳回补偿

- **规则**: 管理员驳回举报（REJECTED）时，被举报用户 +5（上限 50）
- **防重复**: 仅在举报「首次转为 REJECTED」时发放，重复审核不重复加分
- **审计**: 写入 `trust_score_logs`（action = `report_rejected`，reason 含举报 ID）

**实作位置**:
- 服务: `backend/app/services/trust_score_recovery.py`
- 驳回补偿: `backend/app/api/admin.py` `review_report()`
- 测试: `backend/tests/test_trust_score_recovery.py`

---

## 🔧 技术实作

### 服务层设计

**档案位置**: `backend/app/services/trust_score.py`

#### 核心方法

```python
class TrustScoreService:
    # 常数定义
    MIN_SCORE = 0
    MAX_SCORE = 100
    DEFAULT_SCORE = 50
    RESTRICTION_THRESHOLD = 20
    LOW_TRUST_MESSAGE_LIMIT = 20

    # 主要方法
    async def adjust_score(db, user_id, action, reason=None) -> int
    async def get_score(db, user_id) -> int
    async def is_restricted(db, user_id) -> bool
    async def check_message_rate_limit(user_id, trust_score, redis) -> (bool, int)
    async def record_message_sent(user_id, redis) -> int
```

### 调用范例

```python
# Email 验证加分
await TrustScoreService.adjust_score(db, user.id, "email_verified")

# 举报确认扣分（管理员审核通过后才执行，reason 写入审计日志）
await TrustScoreService.adjust_score(
    db, reported_user_id, "report_confirmed", reason=f"举报 {report.id} 成立"
)

# 检查讯息限制
can_send, remaining = await TrustScoreService.check_message_rate_limit(
    user_id, trust_score, redis
)
```

---

## 📜 审计日志（trust_score_logs）

每次 `adjust_score` 都会在**同一交易**中写入一笔变更日志，供用户对扣分提出争议时追溯原因与时间点。

### 表结构

| 栏位 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| user_id | UUID | 用户 ID（FK，CASCADE 删除） |
| action | String(50) | 行为类型（ADJUSTMENTS 的 key） |
| adjustment | Integer | 名目调整值（实际变化受 0-100 边界影响，以 new_score 为准） |
| new_score | Integer | 调整后的实际分数 |
| reason | Text | 调整原因（可选，如举报 ID） |
| created_at | timestamptz | 变更时间 |

复合索引 `(user_id, created_at)` 支援依用户查询历史。

### 管理员查询端点

```
GET /api/admin/users/{user_id}/trust-logs?limit=50
```

回传该用户的变更历史（最新在前，limit 1-200，预设 50），需管理员权限。

**实作位置**:
- Model: `backend/app/models/trust_score_log.py`
- Migration: `backend/alembic/versions/011_add_trust_score_logs.py`
- 端点: `backend/app/api/admin.py` `get_user_trust_logs()`
- 测试: `backend/tests/test_trust_score_log.py`

---

## 🎲 配对算法整合

### 权重分配（总分 100）

| 维度 | 权重 | 说明 |
|------|------|------|
| 兴趣匹配 | 50 分 | 每个共同兴趣 10 分 |
| 距离 | 20 分 | 越近分数越高 |
| 活跃度 | 20 分 | 最近活跃分数越高 |
| 完整度 | 5 分 | 照片数量 + 自我介绍 |
| **信任分数** | **5 分** | **新增维度** |

### 信任分数映射

```python
trust_score >= 70  →  5.0 分（高度信任）
trust_score >= 50  →  4.0 分（正常）
trust_score >= 30  →  2.5 分（需关注）
trust_score >= 20  →  1.0 分（受限）
trust_score < 20   →  0.0 分（高度可疑）
```

**实作位置**: `backend/app/services/matching_service.py` `_calculate_trust_score_weight()`

---

## 🚫 功能限制机制

### 讯息发送限制

**触发条件**: `trust_score < 20`

**限制内容**:
- 每日讯息上限：20 则
- 计数重置：每日午夜（UTC）
- 超过限制：拒绝发送并回传错误

**Redis Key 设计**:
```
trust:daily_messages:{user_id}:{YYYY-MM-DD}
TTL: 86400 秒（24 小时）
```

**正向互动配对计数**:
```
trust:positive_interaction:{match_id}:{YYYY-MM-DD}
TTL: 86400 秒（24 小时）
值: 整数 1-N（使用 INCR 原子递增，≤3 时给予奖励）
```

**实作位置**: `backend/app/api/websocket.py` `handle_chat_message()`

### 检查流程

```python
1. 用户发送讯息
   ↓
2. 检查 trust_score
   ↓
3. 若 < 20，查询 Redis 计数
   ↓
4. 若超过 20 则，拒绝发送
   ↓
5. 若未超过，增加计数并允许发送
```

---

## 🧪 测试覆盖

### 测试档案

**位置**: `backend/tests/test_trust_score.py`

### 测试分类

| 类别 | 用途 |
|------|------|
| `TestTrustScoreAdjustments` | 各种行为的分数调整 |
| `TestScoreBoundaries` | 分数边界处理 |
| `TestGetScore` | 分数查询 |
| `TestRestrictions` | 功能限制判断 |
| `TestMessageRateLimiting` | 讯息速率限制 |
| `TestMultipleAdjustments` | 累积调整 |
| `TestPositiveInteractionMatchLimit` | 正向互动配对限制（位于 test_websocket.py） |
| `TestAdjustScoreWritesLog` | 审计日志写入（位于 test_trust_score_log.py） |
| `TestTrustLogsEndpoint` | 管理员日志查询端点（位于 test_trust_score_log.py） |
| `TestDailyRecovery` 等 | 每日衰减恢复与举报驳回补偿（位于 test_trust_score_recovery.py） |

### 测试执行

```bash
# 查看完整测试清单
pytest tests/test_trust_score.py --collect-only -q

# 执行所有信任分数测试
pytest tests/test_trust_score.py -v
```

### 整合测试

验证各 API 端点触发分数调整：

```bash
# Email 验证测试
pytest tests/test_auth.py::test_verify_email_success -v

# 配对测试
pytest tests/test_discovery.py::test_mutual_like_creates_match -v

# 举报测试
pytest tests/test_safety.py::test_report_user_success -v
```

---

## 🔄 工作流程范例

### 场景 1：正常用户成长路径

```
新用户注册
├─ 初始分数: 50
├─ Email 验证: +5 → 55
├─ 被 3 人喜欢: +3 → 58
├─ 配对成功 2 次: +4 → 62
├─ 正向互动 3 次（每日上限）: +3 → 65
└─ 最终分数: 65（正常用户）
```

### 场景 2：违规用户降级路径

```
正常用户
├─ 初始分数: 50
├─ 发送违规内容: -3 → 47
├─ 举报确认 2 次: -20 → 27
└─ 最终分数: 27（需关注）
```

### 场景 3：严重违规用户

```
问题用户
├─ 初始分数: 50
├─ 举报确认 3 次: -30 → 20
├─ 被封锁 3 次: -6 → 14
└─ 最终分数: 14（受限模式）
    ├─ 配对排序极低
    ├─ 每日讯息上限 20 则
    └─ 建议管理员审查
```

---

## 🛡️ 安全考量

### 1. 并发安全

所有分数调整使用资料库事务保证原子性：

```python
async def adjust_score(...):
    # 查询用户
    user = await db.execute(select(User).where(User.id == user_id))

    # 计算新分数
    new_score = user.trust_score + adjustment

    # 更新分数（事务保证）
    user.trust_score = new_score
    await db.commit()  # 原子操作
```

### 2. 分数边界保护

```python
# 确保分数在 0-100 范围内
new_score = max(MIN_SCORE, min(MAX_SCORE, new_score))
```

### 3. Redis 快取失败回退

讯息限制功能在 Redis 异常时自动回退，不影响正常用户：

```python
try:
    # Redis 操作
    ...
except Exception:
    # 异常时允许发送（不阻挡用户）
    return True, None
```

### 4. 配对奖励原子计数

使用 Redis INCR 原子操作确保并发安全：

```python
# 原子递增，返回新值（若 key 不存在，初始化为 0 再加 1）
match_count = await redis.incr(match_reward_key)
if match_count == 1:
    await redis.expire(match_reward_key, 86400)  # 设定 TTL
if match_count > 3:
    return  # 超过每配对每日上限，不奖励
```

**原子性保证**：
- 即使多个请求同时到达，INCR 保证每个请求获得唯一的递增值
- 避免 check-then-set 竞态条件（旧实作使用 `exists()` + `setex()` 有此问题）

---

## 🔮 未来扩展

详见 **[ROADMAP.md](ROADMAP.md#信任分數系統增強)**

---

## 🧮 配对排序影响范例

### 范例候选人比较

**用户 A** (高信任度)
```
兴趣匹配: 30 分（3 个共同兴趣）
距离: 15 分（8 km）
活跃度: 20 分（30 分钟前）
完整度: 5 分（6 张照片 + 自介）
信任分数: 5 分（trust_score = 75）
─────────────────────────
总分: 75 分
```

**用户 B** (低信任度)
```
兴趣匹配: 30 分（3 个共同兴趣）
距离: 15 分（8 km）
活跃度: 20 分（30 分钟前）
完整度: 5 分（6 张照片 + 自介）
信任分数: 0 分（trust_score = 15）
─────────────────────────
总分: 70 分
```

**结果**: 用户 A 排序优先于用户 B（即使其他条件相同）

---

## 🐛 已知限制

1. **单一阈值**
   - 仅有一个限制阈值（20 分）
   - 未来可考虑多级限制
