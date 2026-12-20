"""add photo moderation fields

Revision ID: 007_photo_moderation
Revises: e44e390409f1
Create Date: 2025-12-15

"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "007_photo_moderation"
down_revision = "e44e390409f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """新增照片审核栏位"""
    # 新增 moderation_status 栏位（现有照片预设为 APPROVED）
    op.add_column(
        "photos",
        sa.Column(
            "moderation_status", sa.String(length=20), nullable=False, server_default="APPROVED"
        ),
    )

    # 新增拒绝原因栏位
    op.add_column("photos", sa.Column("rejection_reason", sa.Text(), nullable=True))

    # 新增审核者栏位
    op.add_column("photos", sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True))

    # 新增审核时间栏位
    op.add_column("photos", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))

    # 新增自动审核分数栏位（预留扩展）
    op.add_column("photos", sa.Column("auto_moderation_score", sa.Integer(), nullable=True))

    # 新增自动审核标签栏位（预留扩展）
    op.add_column("photos", sa.Column("auto_moderation_labels", sa.Text(), nullable=True))

    # 建立 moderation_status 索引
    op.create_index("ix_photos_moderation_status", "photos", ["moderation_status"])

    # 建立外键约束
    op.create_foreign_key(
        "fk_photos_reviewed_by", "photos", "users", ["reviewed_by"], ["id"], ondelete="SET NULL"
    )

    # 将现有照片标记为已审核，并设定审核时间为建立时间
    op.execute("""
        UPDATE photos
        SET moderation_status = 'APPROVED',
            reviewed_at = created_at
        WHERE moderation_status = 'APPROVED'
    """)

    # 移除预设值，让新上传的照片使用模型定义的预设值 PENDING
    op.alter_column("photos", "moderation_status", server_default=None)


def downgrade() -> None:
    """移除照片审核栏位"""
    # 移除外键约束
    op.drop_constraint("fk_photos_reviewed_by", "photos", type_="foreignkey")

    # 移除索引
    op.drop_index("ix_photos_moderation_status", table_name="photos")

    # 移除栏位
    op.drop_column("photos", "auto_moderation_labels")
    op.drop_column("photos", "auto_moderation_score")
    op.drop_column("photos", "reviewed_at")
    op.drop_column("photos", "reviewed_by")
    op.drop_column("photos", "rejection_reason")
    op.drop_column("photos", "moderation_status")
