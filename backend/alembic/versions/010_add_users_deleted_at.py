"""users 加入 deleted_at 软删除栏位

删除帐号功能：用户请求删除时标记 deleted_at（30 天宽限期），
到期后由背景清理任务真正删除。索引供清理任务扫描使用。

Revision ID: 010
Revises: 009
Create Date: 2026-06-12
"""

import sqlalchemy as sa

from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_users_deleted_at", table_name="users")
    op.drop_column("users", "deleted_at")
