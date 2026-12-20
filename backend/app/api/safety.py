"""安全功能 API - 封锁与举报"""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.match import BlockedUser, Match
from app.models.profile import Profile
from app.models.report import Report
from app.models.user import User
from app.schemas.safety import (
    BlockedUserResponse,
    BlockResponse,
    BlockUserRequest,
    ReportResponse,
    ReportUserRequest,
    UnblockResponse,
)
from app.services.trust_score import TrustScoreService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/block/{user_id}", status_code=status.HTTP_201_CREATED, response_model=BlockResponse)
async def block_user(
    user_id: uuid.UUID,
    request: BlockUserRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    封锁用户

    - 封锁后自动取消配对
    - 被封锁用户不会出现在探索页面
    - 不能封锁自己
    """
    # 验证不能封锁自己
    if current_user.id == user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无法封锁自己")

    # 检查用户是否存在
    result = await db.execute(select(User).where(User.id == user_id))
    target_user = result.scalar_one_or_none()

    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    # 检查是否已经封锁
    result = await db.execute(
        select(BlockedUser).where(
            and_(BlockedUser.blocker_id == current_user.id, BlockedUser.blocked_id == user_id)
        )
    )
    existing_block = result.scalar_one_or_none()

    if existing_block:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="已经封锁此用户")

    # 创建封锁记录
    new_block = BlockedUser(blocker_id=current_user.id, blocked_id=user_id, reason=request.reason)
    db.add(new_block)

    # 如果有配对，自动取消
    result = await db.execute(
        select(Match).where(
            and_(
                Match.status == "ACTIVE",
                or_(
                    and_(Match.user1_id == current_user.id, Match.user2_id == user_id),
                    and_(Match.user1_id == user_id, Match.user2_id == current_user.id),
                ),
            )
        )
    )
    match = result.scalar_one_or_none()

    if match:
        match.status = "UNMATCHED"
        match.unmatched_at = func.now()
        match.unmatched_by = current_user.id

    await db.commit()

    # 信任分数减分：被封锁者 -2 分
    await TrustScoreService.adjust_score(db, user_id, "blocked")
    logger.info(f"Trust score -2 for user {user_id} (blocked)")

    return {"blocked": True, "message": "已封锁用户", "match_cancelled": match is not None}


@router.delete("/block/{user_id}", response_model=UnblockResponse)
async def unblock_user(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """解除封锁用户"""
    # 查找封锁记录
    result = await db.execute(
        select(BlockedUser).where(
            and_(BlockedUser.blocker_id == current_user.id, BlockedUser.blocked_id == user_id)
        )
    )
    block = result.scalar_one_or_none()

    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未封锁此用户")

    await db.delete(block)
    await db.commit()

    return {"unblocked": True, "message": "已解除封锁"}


@router.get("/blocked", response_model=list[BlockedUserResponse])
async def get_blocked_users(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """
    取得封锁列表

    优化：批次载入用户资讯，避免 N+1 查询问题
    """
    result = await db.execute(
        select(BlockedUser)
        .where(BlockedUser.blocker_id == current_user.id)
        .order_by(BlockedUser.created_at.desc())
    )
    blocked_users = result.scalars().all()

    if not blocked_users:
        return []

    # 批次载入：收集所有被封锁用户 ID
    blocked_user_ids = [block.blocked_id for block in blocked_users]

    # 批次查询所有被封锁用户的 display_name（只选需要的栏位）
    profiles_result = await db.execute(
        select(Profile.user_id, Profile.display_name).where(Profile.user_id.in_(blocked_user_ids))
    )
    display_names = {row[0]: row[1] for row in profiles_result.all()}

    # 组装回应
    response = []
    for block in blocked_users:
        display_name = display_names.get(block.blocked_id, "未知用户")
        response.append(
            BlockedUserResponse(
                id=str(block.id),
                blocked_user_id=str(block.blocked_id),
                blocked_user_display_name=display_name,
                reason=block.reason,
                created_at=block.created_at,
            )
        )

    return response


@router.post("/report", status_code=status.HTTP_201_CREATED, response_model=ReportResponse)
async def report_user(
    request: ReportUserRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    举报用户

    - 可举报不当行为、骚扰、假帐号、诈骗等
    - 不能举报自己
    - 需提供举报原因（至少 10 字）
    """
    # UUID 格式已在 Schema 层验证，这里直接转换
    reported_user_uuid = uuid.UUID(request.reported_user_id)

    # 验证不能举报自己（使用统一的 UUID 类型）
    if current_user.id == reported_user_uuid:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无法举报自己")

    # 检查被举报用户是否存在（使用统一的 UUID 类型）
    result = await db.execute(select(User).where(User.id == reported_user_uuid))
    reported_user = result.scalar_one_or_none()

    if not reported_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="被举报用户不存在")

    # 验证举报类型
    valid_types = ["INAPPROPRIATE", "HARASSMENT", "FAKE", "SCAM", "OTHER"]
    if request.report_type not in valid_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的举报类型。有效类型：{', '.join(valid_types)}",
        )

    # 重复举报检查：同一举报者对同一用户不可有 PENDING 或 UNDER_REVIEW 的举报
    existing_report = await db.execute(
        select(Report).where(
            Report.reporter_id == current_user.id,
            Report.reported_user_id == reported_user_uuid,
            Report.status.in_(["PENDING", "UNDER_REVIEW"]),
        )
    )
    if existing_report.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="您已对该用户提交过举报，目前正在处理中",
        )

    # 创建举报记录（使用统一的 UUID 对象）
    new_report = Report(
        reporter_id=current_user.id,
        reported_user_id=reported_user_uuid,
        report_type=request.report_type,
        reason=request.reason,
        evidence=request.evidence,
        status="PENDING",
    )
    db.add(new_report)

    await db.commit()
    await db.refresh(new_report)

    return ReportResponse(
        id=str(new_report.id),
        reported_user_id=str(new_report.reported_user_id),
        report_type=new_report.report_type,
        reason=new_report.reason,
        status=new_report.status,
        created_at=new_report.created_at,
    )


@router.get("/reports", response_model=list[ReportResponse])
async def get_my_reports(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """取得我的举报记录"""
    result = await db.execute(
        select(Report)
        .where(Report.reporter_id == current_user.id)
        .order_by(Report.created_at.desc())
    )
    reports = result.scalars().all()

    return [
        ReportResponse(
            id=str(report.id),
            reported_user_id=str(report.reported_user_id),
            report_type=report.report_type,
            reason=report.reason,
            status=report.status,
            created_at=report.created_at,
        )
        for report in reports
    ]
