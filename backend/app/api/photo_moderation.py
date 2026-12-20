"""照片审核 API

管理员用于审核用户上传的照片。
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_admin_user
from app.models.user import User
from app.schemas.photo_moderation import (
    PendingPhotoResponse,
    PendingPhotosListResponse,
    PhotoDetailResponse,
    PhotoReviewRequest,
    PhotoReviewResponse,
    PhotoStatsResponse,
)
from app.services.file_storage import file_storage
from app.services.photo_moderation import PhotoModerationService

router = APIRouter()


@router.get("/quarantine/{user_id}/{filename}")
async def get_quarantined_photo(
    user_id: str,
    filename: str,
    current_admin: User = Depends(get_current_admin_user),
):
    """
    检视隔离区照片（申诉审阅用）

    驳回下架的照片已移出 /uploads 静态目录，不对外服务；
    仅管理员可透过此端点检视，作为申诉审阅的依据。
    """
    path = file_storage.get_quarantined_path(f"/uploads/photos/{user_id}/{filename}")
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="隔离照片不存在")

    return FileResponse(path, media_type="image/jpeg")


@router.get("/pending", response_model=PendingPhotosListResponse)
async def get_pending_photos(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    status: str | None = Query(
        None, pattern="^(PENDING|APPROVED|REJECTED)$", description="筛选状态"
    ),
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得待审核照片列表

    - 预设只显示待审核（PENDING）照片
    - 可透过 status 参数筛选其他状态
    - 按上传时间排序（最旧优先）
    """
    photos, total = await PhotoModerationService.get_pending_photos(
        db=db, page=page, page_size=page_size, status=status
    )

    return PendingPhotosListResponse(
        photos=[PendingPhotoResponse(**photo) for photo in photos],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", response_model=PhotoStatsResponse)
async def get_photo_stats(
    current_admin: User = Depends(get_current_admin_user), db: AsyncSession = Depends(get_db)
):
    """
    取得照片审核统计

    返回：
    - 总照片数
    - 待审核数
    - 已通过数
    - 已拒绝数
    - 今日新增待审核数
    - 今日已审核数
    """
    stats = await PhotoModerationService.get_stats(db)
    return PhotoStatsResponse(**stats)


@router.get("/{photo_id}", response_model=PhotoDetailResponse)
async def get_photo_detail(
    photo_id: UUID,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    取得照片详情

    返回照片的完整资讯，包含审核历史。
    """
    # FastAPI 自动验证 UUID 格式，无效的 UUID 会返回 422 错误
    photo_detail = await PhotoModerationService.get_photo_detail(db, photo_id)

    if not photo_detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="照片不存在")

    return photo_detail


@router.post("/{photo_id}/review", response_model=PhotoReviewResponse)
async def review_photo(
    photo_id: UUID,
    request: PhotoReviewRequest,
    current_admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """
    审核照片

    - APPROVED: 通过审核
    - REJECTED: 拒绝（需提供原因，会扣除用户信任分数）
    """
    # FastAPI 自动验证 UUID 格式，无效的 UUID 会返回 422 错误

    # 验证拒绝时必须提供原因
    if request.status == "REJECTED" and not request.rejection_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="拒绝照片时必须提供原因"
        )

    success, message = await PhotoModerationService.review_photo(
        db=db,
        photo_id=photo_id,
        admin_id=current_admin.id,
        status=request.status,
        rejection_reason=request.rejection_reason,
    )

    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)

    return PhotoReviewResponse(
        success=True, message=message, photo_id=str(photo_id), status=request.status
    )
