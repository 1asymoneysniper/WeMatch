"""Add composite indexes for performance optimization

Revision ID: 006
Revises: 005
Create Date: 2024-01-21 00:00:00

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 添加 matches 表的复合索引：用于快速查询用户的所有配对
    # 优化查询如：SELECT * FROM matches WHERE (user1_id = ? OR user2_id = ?) AND status = 'ACTIVE'
    op.create_index(
        "ix_matches_user1_user2_status", "matches", ["user1_id", "user2_id", "status"], unique=False
    )

    # 添加 messages 表的复合索引：用于快速查询配对的讯息历史（按时间排序）
    # 优化查询如：SELECT * FROM messages WHERE match_id = ? ORDER BY sent_at DESC
    op.create_index("ix_messages_match_sent", "messages", ["match_id", "sent_at"], unique=False)

    # 添加 likes 表的复合索引：用于快速检查双向喜欢
    # 优化查询如：SELECT * FROM likes WHERE from_user_id = ? AND to_user_id = ?
    op.create_index(
        "ix_likes_from_to",
        "likes",
        ["from_user_id", "to_user_id"],
        unique=True,  # 一个用户只能喜欢另一个用户一次
    )

    # 添加 messages 表的复合索引：用于快速计算未读讯息数
    # 优化查询如：SELECT COUNT(*) FROM messages WHERE match_id = ? AND sender_id = ? AND is_read IS NULL
    op.create_index(
        "ix_messages_match_sender_read",
        "messages",
        ["match_id", "sender_id", "is_read"],
        unique=False,
    )


def downgrade() -> None:
    # 删除索引（按创建顺序的反向）
    op.drop_index("ix_messages_match_sender_read", table_name="messages")
    op.drop_index("ix_likes_from_to", table_name="likes")
    op.drop_index("ix_messages_match_sent", table_name="messages")
    op.drop_index("ix_matches_user1_user2_status", table_name="matches")
