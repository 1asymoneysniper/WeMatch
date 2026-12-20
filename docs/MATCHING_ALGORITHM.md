# WeMatch 配对演算法文档

**实现位置**: `backend/app/services/matching_service.py`

---

## 📊 演算法概述

WeMatch 使用**多因素评分系统**计算配对分数（0-100 分），综合考虑兴趣匹配、地理距离、用户活跃度、档案完整度和信任分数，为用户推荐最合适且安全的配对对象。

**设计理念**: 简单但有效，采用业界常见的多因素评分模式，同时整合信任分数保障平台安全。

---

## 🎯 评分系统（总分 100 分）

### 评分因素权重（v2.0）

| 因素 | 权重 | 最高分 | 说明 |
|------|------|--------|------|
| **兴趣匹配** | 50% | 50 分 | 共同兴趣数量 |
| **地理距离** | 20% | 20 分 | 物理距离远近 |
| **活跃度** | 20% | 20 分 | 最后上线时间 |
| **档案完整度** | 5% | 5 分 | 照片数量和 Bio（v1.0 为 10 分） |
| **信任分数** | 5% | 5 分 | 用户信誉评分（v2.0 新增） |

---

## 📐 详细评分规则

### 1. 兴趣匹配（50 分）

**计算方式**: 每个共同兴趣 10 分，最多 5 个共同兴趣

```python
user_interests = {"旅游", "摄影", "美食"}
candidate_interests = {"旅游", "摄影", "健身"}
common_interests = {"旅游", "摄影"}  # 2 个

score = min(2 * 10, 50) = 20 分
```

**评分表**:
```
0 个共同兴趣 → 0 分（不太适合）
1 个共同兴趣 → 10 分
2 个共同兴趣 → 20 分
3 个共同兴趣 → 30 分（良好）
4 个共同兴趣 → 40 分（很好）
5+ 个共同兴趣 → 50 分（完美）
```

**实现代码**:
```python
# backend/app/services/matching_service.py（calculate_match_score：兴趣匹配）
user_interests = set(user_profile.get("interests", []))
candidate_interests = set(candidate.get("interests", []))
common_interests = user_interests & candidate_interests
score += min(len(common_interests) * 10, 50)
```

---

### 2. 地理距离（20 分）

**计算方式**: 使用 PostGIS 计算球面距离（公里）

```python
distance_km = 3.5  # PostGIS 自动计算

if distance_km < 5:     score = 20 分  # 非常近
elif distance_km < 10:  score = 15 分  # 近
elif distance_km < 25:  score = 10 分  # 中等
elif distance_km < 50:  score = 5 分   # 远
else:                   score = 0 分   # 太远（不会出现）
```

**评分表**:
```
0-5 km    → 20 分（同区域，约会方便）
5-10 km   → 15 分（邻近区域）
10-25 km  → 10 分（同城市）
25-50 km  → 5 分（不同区域）
> 50 km   → 0 分（根据偏好设定，不会显示）
```

**实现代码**:
```python
# backend/app/services/matching_service.py（_calculate_distance_score 函数）
def _calculate_distance_score(distance_km: float) -> float:
    if distance_km < 5:
        return 20
    if distance_km < 10:
        return 15
    if distance_km < 25:
        return 10
    if distance_km < 50:
        return 5
    return 0
```

**PostGIS 计算**（在查询时完成）:
```python
# backend/app/services/matching_service.py（browse_candidates：PostGIS 距离计算）
distance_label = (
    func.ST_Distance(
        Profile.location,
        my_profile.location,
        True  # use_spheroid=True（球面计算）
    ) / 1000  # 转换为公里
).label('distance_km')
```

---

### 3. 活跃度（20 分）

**计算方式**: 根据最后上线时间（last_active）

> **实作状态**: `last_active` 由 `LastActiveMiddleware`（纯 ASGI middleware）自动更新，使用 Redis 节流机制，同一用户每 5 分钟最多更新一次 DB。

```python
last_active = datetime.now(UTC) - timedelta(hours=5)  # 5 小时前上线
hours_ago = 5

if hours_ago < 1:       score = 20 分  # 刚上线
elif hours_ago < 24:    score = 15 分  # 今天活跃
elif hours_ago < 72:    score = 10 分  # 3 天内活跃
elif hours_ago < 168:   score = 5 分   # 7 天内活跃
else:                   score = 0 分   # 不活跃
```

**评分表**:
```
< 1 小时   → 20 分（线上中，极可能回应）
< 24 小时  → 15 分（今日活跃，很可能回应）
< 3 天     → 10 分（本周活跃，可能回应）
< 7 天     → 5 分（上周活跃，较慢回应）
> 7 天     → 0 分（不活跃，可能不回应）
```

**实现代码**:
```python
# backend/app/services/matching_service.py（_calculate_activity_score 函数）
def _calculate_activity_score(last_active) -> float:
    if not last_active:
        return 0
    hours_ago = (datetime.now(UTC) - last_active).total_seconds() / 3600

    if hours_ago < 1:
        return 20
    if hours_ago < 24:
        return 15
    if hours_ago < 72:
        return 10
    if hours_ago < 168:  # 7天
        return 5
    return 0
```

---

### 4. 档案完整度（5 分）- v2.0 更新

**计算方式**: 照片数量 + Bio（权重调整）

```python
photo_count = 4
has_bio = True

照片分数 = min(4 * 0.5, 3) = 2 分  # 每张照片 0.5 分，最多 3 分
Bio 分数 = 2 分（有）或 0 分（无）

总分 = 2 + 2 = 4 分
```

**评分表**:
```
0 张照片 + 无 Bio  → 0 分（档案空）
1-2 张照片 + 无 Bio → 0.5-1 分（档案不完整）
3-4 张照片 + 无 Bio → 1.5-2 分（还行）
任意照片 + 有 Bio  → +2 分
6 张照片 + 有 Bio  → 5 分（完美档案）
```

**实现代码**:
```python
# backend/app/services/matching_service.py（calculate_match_score：档案完整度）
photo_count = candidate.get("photo_count", 0)
score += min(photo_count * 0.5, 3)  # 照片：最多 3 分
if candidate.get("bio"):
    score += 2                       # Bio：2 分
```

---

### 5. 信任分数（5 分）- v2.0 新增

**计算方式**: 根据用户信任分数映射到权重

```python
trust_score = 65  # 用户当前信任分数（0-100）

if trust_score >= 70:    weight = 5.0 分  # 高度信任
elif trust_score >= 50:  weight = 4.0 分  # 正常
elif trust_score >= 30:  weight = 2.5 分  # 需关注
elif trust_score >= 20:  weight = 1.0 分  # 受限
else:                    weight = 0.0 分  # 高度可疑
```

**评分表**:
```
trust_score = 75  → 5.0 分（优先推荐）
trust_score = 55  → 4.0 分（正常推荐）
trust_score = 35  → 2.5 分（降低推荐）
trust_score = 22  → 1.0 分（极少推荐）
trust_score = 10  → 0.0 分（几乎不推荐）
```

**目的**:
- 优先推荐高信任度用户（减少诈骗、骚扰）
- 降低低信任用户曝光（保护平台安全）
- 配合讯息限制（< 20 分用户每日 20 则上限）

**实现代码**:
```python
# backend/app/services/matching_service.py（calculate_match_score：信任分数）
trust_score = candidate.get("trust_score", 50)  # 预设 50 分
score += _calculate_trust_score_weight(trust_score)
```

**函数定义**: `_calculate_trust_score_weight()`（位于 matching_service.py）

**信任分数如何变化**: 参见 [TRUST_SCORE_SYSTEM.md](TRUST_SCORE_SYSTEM.md)

---

## 🔍 筛选条件（browse API）

在计算分数前，候选人必须通过以下筛选：

### 基本筛选

```python
# backend/app/services/matching_service.py（browse_candidates：基本筛选）
1. ✅ 排除自己
2. ✅ 档案可见且完整
3. ✅ 帐号启用中
4. ✅ 符合年龄偏好（用户设定的 min_age ~ max_age）
5. ✅ 符合距离偏好（PostGIS 范围查询）
6. ✅ 符合性别偏好（male/female/both/all）
```

### 排除已互动用户

```python
# backend/app/services/matching_service.py（browse_candidates：排除已互动用户）
7. ✅ 排除已喜欢的用户（likes 表）
8. ✅ 排除已配对的用户（matches 表）
9. ✅ 排除已封锁的用户（blocked_users 表）
10. ✅ 排除封锁我的用户（blocked_users 表）
11. ✅ 排除 24 小时内跳过的用户（passes 表）
```

### 配对分数门槛

```python
# backend/app/services/matching_service.py（模组层级常数）
MIN_MATCH_SCORE = 15.0  # 最低配对分数门槛

# 计算分数后过滤（browse_candidates 中）
12. ✅ 配对分数 >= 15% 才会显示（两个例外见下）
```

**设计理由**:
- 低于 15% 的配对几乎没有共同点，显示无意义
- 提升推荐品质，避免用户滑过一堆不相关的人

**门槛的两个例外**:
- **已喜欢我的人豁免**：配对必成，不该被门槛挡掉（见下方「优先曝光」）
- **合格池耗尽时自动放宽**：扫描过程中低于门槛者另存，若合格者为零则改回传这批低分候选人，
  避免用户撞上「没有更多候选人」死路。门槛是内部实作细节，用户无感，API 回传格式不变。
  只要还有任何合格候选人就不会混入低分者。

---

## 💘 已喜欢我的人优先曝光

`likes` 表中「对方已喜欢我、我尚未回应」的候选人，原本就在候选池内（排除条件只看我发出的 like），
但可能被门槛挡掉或排在很后面。为了把注定会成的配对推到眼前：

```python
# backend/app/services/matching_service.py（模组层级常数）
LIKED_ME_SORT_BONUS = 15.0  # 只影响排序，不写进回传的 match_score
```

1. **DB 扫描顺序排前**：`ORDER BY CASE(EXISTS likes) , user_id`——browse 是分批扫描、凑满 limit 就停，
   若不在 SQL 层排前，排在后面批次的人永远捞不到
2. **豁免 `MIN_MATCH_SCORE`**
3. **排序加 +15**：保守加分而非强制置顶，避免低品质暗恋者洗版整个卡堆

**红线**：此讯号只用于排序。卡片上的 `match_score` 维持真实分数，browse 回传的 `ProfileCard`
**不带任何栏位**透露「他喜欢你」。名单要看是在 `/likes-you`（见下节）——那是使用者主动点进去、
心里有底的情境；卡堆若也标记出来，用户会只滑那些人，等于让演算法失去意义。
`test_browse_does_not_expose_liked_me_signal` 锁住此约束。

---

## 💌 谁喜欢我（likes-you）

「已喜欢我的人」在卡堆里是**暗的**（上一节），要看名单得走独立端点。免费开放、不做模糊化 teaser。

```
GET /api/discovery/likes-you?limit=50
→ list[ProfileCard]   # 依对方喜欢我的时间排序（新到旧）
```

- 语意是「喜欢我**但我尚未回应**」，从这页按喜欢**必定触发配对**（对方已喜欢我）
- 排除条件刻意与 `_candidate_query()` 对齐：我已喜欢的（互相喜欢必成配对，涵盖已配对与曾配对）、
  已配对的（防御性排除）、双向封锁、**24 小时内我跳过的**
- 与 browse 不同，**不需完成个人档案即可查看**；浏览者未设位置时 `distance_km` 回 `None`
- 不套 `MIN_MATCH_SCORE`、不算 `match_score`——对方已经表态，分数在这里没有意义
- 「有人喜欢你」通知的文案是「快去看看是谁吧」，点击直接导向这一页

---

## ↩️ 撤销跳过（Rewind）

滑错是真实痛点，尤其键盘快捷键误触。

```
DELETE /api/discovery/pass/{user_id}
→ { "rewound": true, "message": "已撤销跳过" }   # 无记录时 404
```

- 删掉 `passes` 那笔记录，对方立即重新回到候选池（24h 排除条件不再命中）
- **只支援撤销 Pass**：Like 可能已触发配对与通知，对方甚至已发讯息，撤销会伤及对方体验
- 前端只记「本 session 从卡堆跳过的最后一位」，撤销后把卡片放回堆顶；
  后端回 404（背景 `pass_cleanup.py` 已清掉记录）视同成功——对方本来就不再被排除

---

## 🧭 空池放宽建议（expand-suggestions）

距离、年龄是用户自订的偏好，后端**不会**暗中覆写。候选池为空时，前端另呼叫：

```
GET /api/discovery/expand-suggestions
→ { "suggestions": [
      { "type": "distance", "current_max_distance_km": 50, "suggested_max_distance_km": 100, "additional_candidates": 12 },
      { "type": "age", "current_min_age": 22, "current_max_age": 27, "suggested_min_age": 18, "suggested_max_age": 32, "additional_candidates": 3 }
  ] }
```

- 距离 ×2（上限 500 km）、年龄 ±5（18–99），各自试算「放宽后可多看到几位」，**只回传有增加的建议**
- 计数使用与 browse 完全相同的筛选与排除条件（共用 `_candidate_query()`），不套 `MIN_MATCH_SCORE`
- 前端显示「距离放宽到 100 公里（+12 位）」一键按钮，点击后 `PATCH /api/profile` 真的更新偏好再重新载入
- 已是上限（距离 500 / 年龄 18–99）时不建议；放宽后仍无人则不回任何建议
- **不会**放回 24 小时内跳过的人——用户刚明确拒绝的人不该马上回来，24h 后自然重现

---

## 📈 实际范例

### 范例 1：高分配对（v2.0）

**用户 A**:
- 兴趣：旅游、摄影、美食、健身
- 位置：台北市中正区
- 偏好：25-35 岁，50km 内

**候选人 B**:
- 兴趣：旅游、摄影、美食（3 个共同）
- 位置：台北市大安区（距离 3km）
- 活跃度：2 小时前上线
- 档案：5 张照片 + Bio
- 信任分数：75（高度信任）

**评分计算**:
```
兴趣匹配：3 × 10 = 30 分
地理距离：3km < 5km = 20 分
活跃度：2h < 24h = 15 分
档案完整度：2.5 + 2 = 4.5 分
信任分数：75 ≥ 70 = 5 分
───────────────────────────
总分：74.5 分（高配对度）
```

---

### 范例 2：中等配对（v2.0）

**用户 A**:
- 兴趣：阅读、音乐、电影
- 位置：台北市

**候选人 C**:
- 兴趣：音乐、健身（1 个共同）
- 位置：新北市（距离 15km）
- 活跃度：5 天前上线
- 档案：2 张照片，无 Bio
- 信任分数：55（正常）

**评分计算**:
```
兴趣匹配：1 × 10 = 10 分
地理距离：15km → 10 分
活跃度：5 天 → 5 分
档案完整度：1 + 0 = 1 分
信任分数：55 ≥ 50 = 4 分
───────────────────────────
总分：30 分（中低配对度）
```

---

### 范例 3：低分配对（v2.0）

**候选人 D**:
- 兴趣：运动、游戏（0 个共同）
- 位置：40km 远
- 活跃度：10 天前上线
- 档案：1 张照片，无 Bio
- 信任分数：15（受限用户）

**评分计算**:
```
兴趣匹配：0 分
地理距离：40km → 5 分
活跃度：10 天 → 0 分
档案完整度：0.5 + 0 = 0.5 分
信任分数：15 < 20 = 0 分
───────────────────────────
总分：5.5 分（极低配对度，几乎不推荐）
```

---

## 🚀 API 使用流程

### 浏览候选人流程

```
1. 用户请求: GET /api/discovery/browse?limit=20

2. 后端处理:
   a. 取得用户档案和偏好设定
   b. PostGIS 地理查询（距离筛选）
   c. 排除已互动用户（喜欢、配对、封锁、跳过）
   d. 取 limit × 3 个候选人，已喜欢我的人排在扫描顺序最前
      （候选人不足时会分批续捞，每批 limit×3，最多 10 批）
   e. 计算每个候选人的配对分数与共同兴趣（common_interests）
   f. 门槛过滤（已喜欢我的豁免；低分者另存，合格池空时作为放宽结果）
   g. 依排序分数（match_score + 已喜欢我 +15）排序
   h. 返回 top limit 个

3. 前端显示:
   - 卡片堆叠（显示前 3 张）
   - 显示配对分数百分比、共同兴趣排前并高亮（详情弹窗另有「你们都喜欢」区块）
   - 用户可透过按钮或键盘快捷键喜欢或跳过
   - 跳过后可按「↩ 上一个」撤销（DELETE /api/discovery/pass/{user_id}）
   - 候选池为空 → 呼叫 expand-suggestions，显示一键放宽距离／年龄按钮
```

### 配对列表流程

`GET /api/discovery/matches` 除了配对本身，也回传与探索卡片同一套衍生资讯，让列表能呈现「为什么配上」：

- `distance_km`：与浏览者的距离，用 PostGIS `ST_Distance` 在同一次批次查询里算出（不额外发查询）；
  浏览者未设定位置时为 `None`。注意 **0 公里是合法值**，前端判断有无资料要用 `!= null` 而非 falsy
- `common_interests`：共用 `compute_common_interests()`，与卡片的配对理由同一份逻辑
- `last_active`：供前端显示在线状态

浏览者未建档不阻挡配对列表（视为无兴趣、无位置），毕竟配对早已成立。

### 分数计算流程

```
用户档案 + 候选人档案
    ↓
MatchingService.calculate_match_score()
    ↓
计算 5 个因素分数（兴趣、距离、活跃度、完整度、信任）
    ↓
加总（最高 100 分）
    ↓
返回配对分数
```

---

## 📖 相关文档

- [技术架构](./ARCHITECTURE.md) - 系统整体架构
- [开发路线图](./ROADMAP.md) - 未来规划（含配对演算法优化）
- [API 文档](http://localhost:8000/docs) - FastAPI Swagger UI
