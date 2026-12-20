"""add_pass_table_for_skip_functionality

新增 passes 表记录跳过操作，24 小时内跳过的用户不会再次出现。
类似 Tinder 做法，24 小时后可重新配对，给用户第二次机会。

Revision ID: 10bf13f37414
Revises: 006
Create Date: 2025-12-09 15:38:48.554461

"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "10bf13f37414"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 创建 passes 表
    op.create_table(
        "passes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("from_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "passed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        # 外键
        sa.ForeignKeyConstraint(["from_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["to_user_id"], ["users.id"], ondelete="CASCADE"),
        # 约束
        sa.CheckConstraint("from_user_id != to_user_id", name="no_self_pass"),
        sa.UniqueConstraint("from_user_id", "to_user_id", name="unique_pass"),
    )

    # 创建索引（优化查询效能）
    op.create_index("ix_passes_from_user_passed_at", "passes", ["from_user_id", "passed_at"])


def downgrade() -> None:
    # 删除索引
    op.drop_index("ix_passes_from_user_passed_at", "passes")

    # 删除表
    op.drop_table("passes")
