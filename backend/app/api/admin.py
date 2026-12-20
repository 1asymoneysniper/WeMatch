"""管理后台 API"""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_admin_user
from app.core.utils import mask_email
from app.models.match import BlockedUser, Match, Message
from app.models.report import Report
from app.models.trust_score_log import TrustScoreLog
from app.models.user import User
from app.schemas.admin import (
    BanUserRequest,
    BanUserResponse,
    DashboardStatsResponse,
    ReportDetailResponse,
    ReviewReportRequest,
    ReviewReportResponse,
    TrustScoreLogResponse,
    UnbanUserRequest,
    UnbanUserResponse,
    UserManagementResponse,
)
from app.services.trust_score import TrustScoreService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/stats", response_model=DashboardStatsResponse)
async def get_dashboard_stats(
    current_admin: User = Depends(get_current_admin_user), db: AsyncSession = Depends(get_db)
):
    """
    取得管理后台统计数据

    返回：
    - 用户统计（总数、活跃、封禁）
    - 配对统计（总数、活跃）
    - 讯息统计
    - 举报统计（总数、待处理）
    - 封锁统计
    """
    # 用户统计（1 次查询取代 3 次）
    users_result = await db.execute(
        select(
            func.count(User.id).label("total"),
            func.count(User.id).filter(User.is_active.is_(True)).label("active"),
            func.count(User.id).filter(User.is_active.is_(False)).label("banned"),
        )
    )
    users_row = users_result.one()

    # 配对统计（1 次查询取代 2 次）
    matches_result = await db.execute(
        select(
            func.count(Match.id).label("total"),
            func.count(Match.id).filter(Match.status == "ACTIVE").label("active"),
        )
    )
    matches_row = matches_result.one()

    # 讯息统计
    total_messages_result = await db.execute(select(func.count(Message.id)))
    total_messages = total_messages_result.scalar()

    # 举报统计（1 次查询取代 2 次）
    reports_result = await db.execute(
        select(
            func.count(Report.id).label("total"),
            func.count(Report.id).filter(Report.status == "PENDING").label("pending"),
        )
    )
    reports_row = reports_result.one()

    # 封锁统计
    total_blocked_result = await db.execute(select(func.count(BlockedUser.id)))
    total_blocked_users = total_blocked_result.scalar()

    return DashboardStatsResponse(
        total_users=users_row.total,
        active_users=users_row.active,
        banned_users=users_row.banned,
        total_matches=matches_row.total,
        active_matches=matches_row.active,
        total_messages=total_messages,
        total_reports=reports_row.total,
        pending_reports=reports_row.pending,
        total_blocked_users=total_blocked_users,
    )


@router.get("/reports", response_model=list[ReportDetailResponse])
async def get_all_reports(
    status_filter: str = Query(None, description="筛选状态: PENDING, APPROVED, REJECTED"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得所有举报记录

    支援：
    - 状态筛选
    - 分页
    """
    query = select(Report)

    # 状态筛选
    if status_filter:
        query = query.where(Report.status == status_filter)

    # 排序（最新的在前）
    query = query.order_by(Report.created_at.desc())

    # 分页
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    reports = result.scalars().all()

    if not reports:
        return []

    # 批次载入：收集所有相关用户 ID（修复：避免 N+1 查询）
    user_ids = set()
    for report in reports:
        user_ids.add(report.reporter_id)
        user_ids.add(report.reported_user_id)

    # 批次查询所有用户（1 次查询取代 2N 次）
    users_result = await db.execute(select(User).where(User.id.in_(user_ids)))
    users_by_id = {u.id: u for u in users_result.scalars().all()}

    # 组装响应
    response = []
    for report in reports:
        reporter = users_by_id.get(report.reporter_id)
        reported_user = users_by_id.get(report.reported_user_id)

        if reporter and reported_user:
            response.append(
                ReportDetailResponse(
                    id=str(report.id),
                    reporter_id=str(report.reporter_id),
                    reporter_email=mask_email(reporter.email),  # 脱敏处理保护隐私
                    reported_user_id=str(report.reported_user_id),
                    reported_user_email=mask_email(reported_user.email),  # 脱敏处理保护隐私
                    report_type=report.report_type,
                    reason=report.reason,
                    evidence=report.evidence,
                    status=report.status,
                    admin_notes=report.admin_notes,
                    created_at=report.created_at,
                    reviewed_at=report.reviewed_at,
                    reviewed_by=str(report.reviewed_by) if report.reviewed_by else None,
                )
            )

    return response


@router.post("/reports/{report_id}/review", response_model=ReviewReportResponse)
async def review_report(
    report_id: uuid.UUID,
    request: ReviewReportRequest,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    处理举报

    管理员可以：
    - 批准举报 (APPROVED)
    - 拒绝举报 (REJECTED)
    - 标记为审查中 (UNDER_REVIEW)
    - 对被举报用户采取行动（警告、封禁）
    """
    # 取得举报
    result = await db.execute(select(Report).where(Report.id == report_id))
    report = result.scalar_one_or_none()

    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="举报不存在")

    # 记录原状态：成立扣分／驳回补偿都仅在「首次转为该状态」时发放，
    # 避免重复审核对同一用户重复加扣分
    previous_status = report.status
    newly_approved = request.status == "APPROVED" and previous_status != "APPROVED"
    newly_rejected = request.status == "REJECTED" and previous_status != "REJECTED"

    # 更新举报状态
    report.status = request.status
    report.admin_notes = request.admin_notes
    report.reviewed_at = func.now()
    report.reviewed_by = current_admin.id

    # 取得被举报用户（action 或 APPROVED 都需要）
    reported_user = None
    if request.action or request.status == "APPROVED":
        user_result = await db.execute(select(User).where(User.id == report.reported_user_id))
        reported_user = user_result.scalar_one_or_none()

    # 根据处理结果采取行动
    if request.action and reported_user:
        if request.action == "BAN_USER":
            reported_user.is_active = False
            reported_user.ban_reason = f"举报: {report.reason}"
        elif request.action == "WARNING":
            reported_user.warning_count += 1

    # 举报被确认时（首次 APPROVED），扣分 -10 并增加警告次数（避免与 action=WARNING 重复累加）
    if newly_approved and reported_user and request.action != "WARNING":
        reported_user.warning_count += 1

    await db.commit()

    if newly_approved:
        await TrustScoreService.adjust_score(
            db, report.reported_user_id, "report_confirmed", reason=f"举报 {report.id} 成立"
        )
        logger.info("Trust score -10 for user %s (report_confirmed)", report.reported_user_id)

    # 举报驳回：补偿被误报用户（上限为预设分 50，由 RECOVERY_ACTIONS 规则控制）
    if newly_rejected:
        await TrustScoreService.adjust_score(
            db, report.reported_user_id, "report_rejected", reason=f"举报 {report.id} 驳回补偿"
        )
        logger.info("Trust score +5 for user %s (report_rejected)", report.reported_user_id)

    return {
        "success": True,
        "message": "举报已处理",
        "report_id": str(report.id),
        "status": report.status,
    }


def escape_like_pattern(pattern: str) -> str:
    """
    转义 SQL LIKE 模式中的特殊字符

    LIKE 特殊字符：
    - % : 匹配任意数量字符
    - _ : 匹配单个字符
    - \\ : 转义字符本身

    Args:
        pattern: 原始搜寻字串

    Returns:
        转义后的安全字串
    """
    # 先转义反斜线，再转义 % 和 _
    pattern = pattern.replace("\\", "\\\\")
    pattern = pattern.replace("%", "\\%")
    pattern = pattern.replace("_", "\\_")
    return pattern


@router.get("/users", response_model=list[UserManagementResponse])
async def get_all_users(
    search: str = Query(None, description="搜寻 email", max_length=100),
    is_active: bool = Query(None, description="筛选启用状态"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得所有用户列表

    支援：
    - Email 搜寻（安全过滤）
    - 状态筛选
    - 分页
    """
    query = select(User)

    # 搜寻（修复：多层安全防护）
    if search:
        # 1. 只允许安全字符：字母、数字、@、.、-（移除 _ 因为它是 LIKE 特殊字符）
        safe_search = re.sub(r"[^\w@.\-]", "", search)
        if safe_search:
            # 2. 转义 LIKE 特殊字符（防止 LIKE 注入）
            escaped_search = escape_like_pattern(safe_search)
            # 3. 使用参数化查询（SQLAlchemy ORM 自动处理）
            query = query.where(User.email.ilike(f"%{escaped_search}%"))

    # 状态筛选
    if is_active is not None:
        query = query.where(User.is_active == is_active)

    # 排序
    query = query.order_by(User.created_at.desc())

    # 分页
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    users = result.scalars().all()

    return [
        UserManagementResponse(
            id=str(user.id),
            email=user.email,
            is_active=user.is_active,
            is_admin=user.is_admin,
            trust_score=user.trust_score,  # Pydantic validator 处理 NULL
            warning_count=user.warning_count,  # Pydantic validator 处理 NULL
            ban_reason=user.ban_reason,
            banned_until=user.banned_until,
            created_at=user.created_at,
            email_verified=user.email_verified,
        )
        for user in users
    ]


@router.get("/users/{user_id}/trust-logs", response_model=list[TrustScoreLogResponse])
async def get_user_trust_logs(
    user_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200, description="回传笔数上限"),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    查询用户信任分数变更历史（最新在前）

    供用户对扣分提出争议时追溯原因与时间点
    """
    # 确认用户存在
    result = await db.execute(select(User.id).where(User.id == user_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    result = await db.execute(
        select(TrustScoreLog)
        .where(TrustScoreLog.user_id == user_id)
        .order_by(TrustScoreLog.created_at.desc())
        .limit(limit)
    )
    logs = result.scalars().all()

    return [
        TrustScoreLogResponse(
            id=str(log.id),
            action=log.action,
            adjustment=log.adjustment,
            new_score=log.new_score,
            reason=log.reason,
            created_at=log.created_at,
        )
        for log in logs
    ]


@router.post("/users/ban", response_model=BanUserResponse)
async def ban_user(
    request: BanUserRequest,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    封禁用户

    可设定封禁期限，或永久封禁
    """
    # 取得用户
    result = await db.execute(select(User).where(User.id == request.user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    # 不能封禁管理员
    if user.is_admin:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能封禁管理员")

    # 设定封禁
    user.is_active = False
    user.ban_reason = request.reason

    if request.duration_days:
        user.banned_until = datetime.now(UTC) + timedelta(days=request.duration_days)
    else:
        user.banned_until = None  # 永久封禁

    await db.commit()

    return {
        "success": True,
        "message": "用户已被封禁",
        "user_id": str(user.id),
        "banned_until": user.banned_until.isoformat() if user.banned_until else "永久",
    }


@router.post("/users/unban", response_model=UnbanUserResponse)
async def unban_user(
    request: UnbanUserRequest,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    解封用户
    """
    # 取得用户
    result = await db.execute(select(User).where(User.id == request.user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    # 解封
    user.is_active = True
    user.ban_reason = None
    user.banned_until = None

    await db.commit()

    return {"success": True, "message": "用户已解封", "user_id": str(user.id)}
