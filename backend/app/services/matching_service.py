"""配对推荐服务"""

import uuid
from datetime import UTC, datetime, timedelta

from dateutil.relativedelta import relativedelta
from geoalchemy2.functions import ST_DWithin
from sqlalchemy import Select, and_, case, exists, func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.match import BlockedUser, Like, Match, Pass
from app.models.profile import Profile
from app.models.user import User
from app.schemas.discovery import ExpandSuggestion, ProfileCard

# 配对分数最低门槛（低于此分数的用户不会出现在探索列表）
MIN_MATCH_SCORE = 15.0

# browse_candidates 分批捞取的批次上限（避免极端情况下扫描整个候选池）
MAX_BROWSE_BATCHES = 10

# 「已喜欢我」的候选人排序加权（只影响排序，不写进回传的 match_score）
# 把注定会成的配对推前，但采保守加分而非强制置顶，避免低品质暗恋者洗版整个卡堆
LIKED_ME_SORT_BONUS = 15.0

# 空池放宽建议的边界（与 schemas/profile.py 的偏好验证范围一致）
MAX_DISTANCE_KM = 500
MIN_AGE = 18
MAX_AGE = 99
AGE_EXPAND_STEP = 5


def compute_common_interests(
    viewer_interests: list[str], candidate_interests: list[str]
) -> list[str]:
    """取出双方共同兴趣，依候选人兴趣顺序输出（去重）

    与 calculate_match_score 内的交集逻辑一致，但独立成纯函式
    以免更动既有评分函式签名；回传 list 而非 set 是为了输出顺序稳定。

    探索候选人（browse_candidates）与配对列表（get_matches）共用，故为公开函式。
    """
    viewer_set = set(viewer_interests)
    seen: set[str] = set()
    common: list[str] = []
    for name in candidate_interests:
        if name in viewer_set and name not in seen:
            seen.add(name)
            common.append(name)
    return common


def _calculate_distance_score(distance_km: float) -> float:
    """计算距离分数（最高 20 分）

    Args:
        distance_km: 距离（公里）

    Returns:
        距离分数
    """
    if distance_km < 5:
        return 20
    if distance_km < 10:
        return 15
    if distance_km < 25:
        return 10
    if distance_km < 50:
        return 5
    return 0


def _calculate_activity_score(last_active) -> float:
    """计算活跃度分数（最高 20 分）

    Args:
        last_active: 最后活跃时间

    Returns:
        活跃度分数
    """
    if not last_active:
        return 0

    if isinstance(last_active, str):
        last_active = datetime.fromisoformat(last_active)  # Python 3.11+ 已支援 "Z" 结尾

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


def _calculate_completeness_score(candidate: dict) -> float:
    """计算档案完整度分数（最高 5 分）

    权重调整：原 10 分改为 5 分，腾出 5 分给信任分数

    Args:
        candidate: 候选人资料

    Returns:
        完整度分数
    """
    score = 0.0
    # 照片：每张 0.5 分，最多 3 分
    photo_count = candidate.get("photo_count", 0)
    score += min(photo_count * 0.5, 3)
    # 自我介绍：2 分
    if candidate.get("bio"):
        score += 2
    return score


def _calculate_trust_score_weight(trust_score: int) -> float:
    """计算信任分数权重（最高 5 分）

    信任分数映射：
    - trust_score >= 70: 5 分（高度信任）
    - trust_score >= 50: 4 分（正常）
    - trust_score >= 30: 2.5 分（需关注）
    - trust_score >= 20: 1 分（受限）
    - trust_score < 20: 0 分（高度可疑）

    Args:
        trust_score: 用户信任分数 (0-100)

    Returns:
        信任权重分数
    """
    if trust_score >= 70:
        return 5.0
    if trust_score >= 50:
        return 4.0
    if trust_score >= 30:
        return 2.5
    if trust_score >= 20:
        return 1.0
    return 0.0


class MatchingService:
    """配对推荐服务"""

    def calculate_match_score(self, user_profile: dict, candidate: dict) -> float:
        """
        计算配对分数

        评分因素（总分 100 分）:
        - 兴趣匹配: 50 分 (每个共同兴趣 10 分)
        - 距离: 20 分
        - 活跃度: 20 分
        - 档案完整度: 5 分（原 10 分）
        - 信任分数: 5 分（新增）

        Args:
            user_profile: 当前用户的档案资料
            candidate: 候选人的档案资料

        Returns:
            配对分数 (0-100)
        """
        score = 0.0

        # 1. 兴趣匹配（最高 50 分）
        user_interests = set(user_profile.get("interests", []))
        candidate_interests = set(candidate.get("interests", []))
        common_interests = user_interests & candidate_interests
        score += min(len(common_interests) * 10, 50)

        # 2. 距离因素（最高 20 分）
        score += _calculate_distance_score(candidate.get("distance_km", 999))

        # 3. 活跃度（最高 20 分）
        score += _calculate_activity_score(candidate.get("last_active"))

        # 4. 档案完整度（最高 5 分）
        score += _calculate_completeness_score(candidate)

        # 5. 信任分数（最高 5 分）
        trust_score = candidate.get("trust_score", 50)  # 预设 50 分
        score += _calculate_trust_score_weight(trust_score)

        return min(score, 100)

    def _candidate_query(
        self,
        viewer_id: uuid.UUID,
        my_profile: Profile,
        *,
        min_age: int,
        max_age: int,
        max_distance_km: int,
    ) -> Select:
        """建立候选人筛选查询（browse 与空池放宽建议共用，确保条件不漂移）

        条件：可见、完整、启用、年龄区间、距离内、性别偏好，
        并排除已喜欢、已配对、已封锁（双向）、24h 内跳过的用户。

        回传 ``select(Profile)``，呼叫端可再 ``add_columns`` / ``options`` / ``order_by``，
        或包成 subquery 做 count。
        """
        today = datetime.today().date()
        max_birth_date = today - relativedelta(years=min_age)
        min_birth_date = today - relativedelta(years=max_age + 1)

        query = (
            select(Profile)
            .join(User, Profile.user_id == User.id)
            .where(
                and_(
                    Profile.user_id != viewer_id,
                    Profile.is_visible.is_(True),
                    Profile.is_complete.is_(True),
                    User.is_active.is_(True),
                    # 年龄筛选：生日恰为 min_birth_date 者今天满 max_age + 1 岁，须排除
                    User.date_of_birth > min_birth_date,
                    User.date_of_birth <= max_birth_date,
                    # 距离筛选 (PostGIS)
                    ST_DWithin(
                        Profile.location,
                        my_profile.location,
                        max_distance_km * 1000,  # 转换为公尺
                        True,  # use_spheroid=True，使用球面计算
                    ),
                )
            )
        )

        # 性别筛选
        gender_preference = my_profile.gender_preference
        if gender_preference and gender_preference != "all":
            if gender_preference == "both":
                query = query.where(Profile.gender.in_(["male", "female"]))
            else:
                query = query.where(Profile.gender == gender_preference)

        # 排除用户：已喜欢、已配对、已封锁（双向）、24h 内跳过
        # 合并成一个 UNION 子查询，只做一次 anti-join
        pass_cutoff = datetime.now(UTC) - timedelta(hours=24)
        excluded_users = union_all(
            # 已喜欢的用户
            select(Like.to_user_id.label("user_id")).where(Like.from_user_id == viewer_id),
            # 已配对的用户
            select(
                case((Match.user1_id == viewer_id, Match.user2_id), else_=Match.user1_id).label(
                    "user_id"
                )
            ).where(
                or_(Match.user1_id == viewer_id, Match.user2_id == viewer_id),
                Match.status == "ACTIVE",
            ),
            # 我封锁的用户
            select(BlockedUser.blocked_id.label("user_id")).where(
                BlockedUser.blocker_id == viewer_id
            ),
            # 封锁我的用户
            select(BlockedUser.blocker_id.label("user_id")).where(
                BlockedUser.blocked_id == viewer_id
            ),
            # 24h 内跳过的用户
            select(Pass.to_user_id.label("user_id")).where(
                Pass.from_user_id == viewer_id,
                Pass.passed_at > pass_cutoff,
            ),
        ).subquery("excluded")
        return query.where(Profile.user_id.notin_(select(excluded_users.c.user_id)))

    async def browse_candidates(
        self,
        db: AsyncSession,
        viewer_id: uuid.UUID,
        my_profile: Profile,
        limit: int,
    ) -> list[ProfileCard]:
        """浏览可配对候选人

        依偏好设定（年龄、距离、性别）过滤，排除已喜欢、已配对、已封锁（双向）、
        24h 内跳过的用户，计算配对分数后过滤低分者并依分数排序。

        「已喜欢我」的候选人优先曝光：DB 扫描顺序排前（确保会被捞到）、
        豁免 MIN_MATCH_SCORE 门槛、排序加 LIKED_ME_SORT_BONUS。
        此讯号只用于排序，**不可**透过 ProfileCard 泄漏给前端。

        空池放宽：合格池（>= MIN_MATCH_SCORE）耗尽时，改回传扫描到的低分候选人，
        避免用户撞上「没有更多候选人」死路。门槛是内部实作细节，用户无感，
        故不回报放宽状态；距离／年龄等用户自订偏好则由 expand_suggestions 另行建议。

        分批捞取：每批 limit*3 笔，过滤低分者后不足 limit 笔就再捞下一批，
        直到凑满、扫完候选池或达 MAX_BROWSE_BATCHES 上限。

        Args:
            db: 资料库 session
            viewer_id: 浏览者的 user_id
            my_profile: 浏览者的 Profile（需预先加载 interests）
            limit: 返回数量上限

        Returns:
            依配对分数排序（高到低）的 ProfileCard 列表
        """
        min_age = my_profile.min_age_preference or 18
        max_age = my_profile.max_age_preference or 99
        max_distance_km = my_profile.max_distance_km or 50
        today = datetime.today().date()

        # 计算距离作为标签，避免 N+1 查询
        distance_label = (
            func.ST_Distance(
                Profile.location,
                my_profile.location,
                True,  # use_spheroid=True
            )
            / 1000  # 转换为公里
        ).label("distance_km")

        # 已喜欢我的候选人先扫（否则凑满 limit 就停，排在后面批次的永远捞不到）
        liked_me = exists(
            select(Like.id).where(
                Like.from_user_id == Profile.user_id, Like.to_user_id == viewer_id
            )
        )
        query = (
            self._candidate_query(
                viewer_id,
                my_profile,
                min_age=min_age,
                max_age=max_age,
                max_distance_km=max_distance_km,
            )
            .add_columns(distance_label)
            .options(
                selectinload(Profile.user),
                selectinload(Profile.photos),
                selectinload(Profile.interests),
            )
            # 固定排序（喜欢我的优先，其余依 user_id），确保 offset 分页不重复、不遗漏
            .order_by(case((liked_me, 0), else_=1), Profile.user_id)
        )

        # 浏览者资料（每批共用；评分只用到兴趣，偏好条件已在查询中过滤）
        user_data = {"interests": [interest.name for interest in my_profile.interests]}

        liked_me_ids: set[uuid.UUID] = set(
            (
                await db.execute(select(Like.from_user_id).where(Like.to_user_id == viewer_id))
            ).scalars()
        )

        batch_size = limit * 3
        # (排序分数, 卡片)：排序分数含 liked_me 加权，卡片的 match_score 维持真实分数
        scored_cards: list[tuple[float, ProfileCard]] = []
        # 低于门槛者另存，只在合格池为空时作为放宽结果回传
        below_threshold: list[tuple[float, ProfileCard]] = []

        for batch_index in range(MAX_BROWSE_BATCHES):
            result = await db.execute(query.offset(batch_index * batch_size).limit(batch_size))
            rows = result.all()

            for profile, distance_km in rows:
                # 计算年龄
                age = relativedelta(today, profile.user.date_of_birth).years

                # 取得兴趣标签与照片（仅公开可见照片，排除审核驳回）
                interests = [interest.name for interest in profile.interests]
                photos = [photo.url for photo in profile.public_photos]

                # 计算配对分数
                match_score = self.calculate_match_score(
                    user_data,
                    {
                        "interests": interests,
                        "distance_km": distance_km,
                        "last_active": profile.last_active,
                        "photo_count": len(photos),
                        "bio": profile.bio,
                        "trust_score": profile.user.trust_score,
                    },
                )

                is_liked_me = profile.user_id in liked_me_ids
                sort_score = match_score + (LIKED_ME_SORT_BONUS if is_liked_me else 0)
                card = ProfileCard(
                    user_id=profile.user_id,
                    display_name=profile.display_name,
                    age=age,
                    gender=profile.gender,
                    bio=profile.bio,
                    location_name=profile.location_name,
                    distance_km=round(distance_km, 1) if distance_km is not None else None,
                    interests=interests,
                    common_interests=compute_common_interests(user_data["interests"], interests),
                    photos=photos,
                    match_score=round(match_score, 1),
                )

                # 低于门槛者先搁置（已喜欢我的豁免：配对必成，不该被门槛挡掉）
                if match_score < MIN_MATCH_SCORE and not is_liked_me:
                    below_threshold.append((sort_score, card))
                else:
                    scored_cards.append((sort_score, card))

            # 已凑满或候选池已扫完
            if len(scored_cards) >= limit or len(rows) < batch_size:
                break

        # 合格池耗尽 → 放宽门槛，回传低分候选人
        if not scored_cards:
            scored_cards = below_threshold

        # 依排序分数（含 liked_me 加权）高到低排序并限制返回数量
        scored_cards.sort(key=lambda item: item[0], reverse=True)
        return [card for _, card in scored_cards[:limit]]

    async def expand_suggestions(
        self,
        db: AsyncSession,
        viewer_id: uuid.UUID,
        my_profile: Profile,
    ) -> list[ExpandSuggestion]:
        """空池时的偏好放宽建议

        分别试算「距离 ×2（上限 MAX_DISTANCE_KM）」与「年龄 ±AGE_EXPAND_STEP（18–99）」
        能多看到几位候选人，只回传有增加的建议。不自动修改偏好——
        放宽是用户的决定，由前端一键套用。

        计数不套用 MIN_MATCH_SCORE（browse 已会在合格池空时放宽门槛）。
        """
        min_age = my_profile.min_age_preference or 18
        max_age = my_profile.max_age_preference or 99
        max_distance_km = my_profile.max_distance_km or 50

        async def _count(**prefs: int) -> int:
            subquery = self._candidate_query(viewer_id, my_profile, **prefs).subquery()
            return (await db.execute(select(func.count()).select_from(subquery))).scalar_one()

        current = await _count(min_age=min_age, max_age=max_age, max_distance_km=max_distance_km)
        suggestions: list[ExpandSuggestion] = []

        suggested_distance = min(max_distance_km * 2, MAX_DISTANCE_KM)
        if suggested_distance > max_distance_km:
            additional = (
                await _count(min_age=min_age, max_age=max_age, max_distance_km=suggested_distance)
                - current
            )
            if additional > 0:
                suggestions.append(
                    ExpandSuggestion(
                        type="distance",
                        current_max_distance_km=max_distance_km,
                        suggested_max_distance_km=suggested_distance,
                        additional_candidates=additional,
                    )
                )

        suggested_min_age = max(min_age - AGE_EXPAND_STEP, MIN_AGE)
        suggested_max_age = min(max_age + AGE_EXPAND_STEP, MAX_AGE)
        if (suggested_min_age, suggested_max_age) != (min_age, max_age):
            additional = (
                await _count(
                    min_age=suggested_min_age,
                    max_age=suggested_max_age,
                    max_distance_km=max_distance_km,
                )
                - current
            )
            if additional > 0:
                suggestions.append(
                    ExpandSuggestion(
                        type="age",
                        current_min_age=min_age,
                        current_max_age=max_age,
                        suggested_min_age=suggested_min_age,
                        suggested_max_age=suggested_max_age,
                        additional_candidates=additional,
                    )
                )

        return suggestions


# 单例模式
matching_service = MatchingService()
