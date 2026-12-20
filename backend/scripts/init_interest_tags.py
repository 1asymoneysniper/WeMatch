"""初始化兴趣标签数据"""

import asyncio
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent.parent))

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.models.profile import InterestTag

# 预设兴趣标签
DEFAULT_INTEREST_TAGS = [
    # 运动 Sports
    {"name": "篮球", "category": "sports", "icon": "🏀"},
    {"name": "足球", "category": "sports", "icon": "⚽"},
    {"name": "羽毛球", "category": "sports", "icon": "🏸"},
    {"name": "健身", "category": "sports", "icon": "💪"},
    {"name": "瑜伽", "category": "sports", "icon": "🧘"},
    {"name": "游泳", "category": "sports", "icon": "🏊"},
    {"name": "登山", "category": "sports", "icon": "⛰️"},
    # 音乐 Music
    {"name": "流行音乐", "category": "music", "icon": "🎵"},
    {"name": "摇滚乐", "category": "music", "icon": "🎸"},
    {"name": "爵士乐", "category": "music", "icon": "🎷"},
    {"name": "古典音乐", "category": "music", "icon": "🎻"},
    {"name": "唱歌", "category": "music", "icon": "🎤"},
    # 美食 Food
    {"name": "烹饪", "category": "food", "icon": "🍳"},
    {"name": "烘焙", "category": "food", "icon": "🍰"},
    {"name": "咖啡", "category": "food", "icon": "☕"},
    {"name": "品酒", "category": "food", "icon": "🍷"},
    {"name": "美食探索", "category": "food", "icon": "🍽️"},
    # 旅游 Travel
    {"name": "旅行", "category": "travel", "icon": "✈️"},
    {"name": "露营", "category": "travel", "icon": "🏕️"},
    {"name": "摄影", "category": "travel", "icon": "📸"},
    {"name": "背包旅行", "category": "travel", "icon": "🎒"},
    # 艺术 Art
    {"name": "绘画", "category": "art", "icon": "🎨"},
    {"name": "手作", "category": "art", "icon": "✂️"},
    {"name": "设计", "category": "art", "icon": "🖌️"},
    {"name": "书法", "category": "art", "icon": "✍️"},
    # 阅读 Reading
    {"name": "阅读", "category": "reading", "icon": "📚"},
    {"name": "小说", "category": "reading", "icon": "📖"},
    {"name": "漫画", "category": "reading", "icon": "📕"},
    {"name": "诗歌", "category": "reading", "icon": "📜"},
    # 科技 Tech
    {"name": "程式设计", "category": "tech", "icon": "💻"},
    {"name": "游戏", "category": "tech", "icon": "🎮"},
    {"name": "摄影后制", "category": "tech", "icon": "🖥️"},
    {"name": "3C产品", "category": "tech", "icon": "📱"},
    # 宠物 Pets
    {"name": "猫咪", "category": "pets", "icon": "🐱"},
    {"name": "狗狗", "category": "pets", "icon": "🐶"},
    {"name": "宠物", "category": "pets", "icon": "🐾"},
    # 电影与戏剧 Entertainment
    {"name": "看电影", "category": "entertainment", "icon": "🎬"},
    {"name": "追剧", "category": "entertainment", "icon": "📺"},
    {"name": "动漫", "category": "entertainment", "icon": "🎭"},
    {"name": "戏剧", "category": "entertainment", "icon": "🎪"},
    # 其他 Others
    {"name": "投资理财", "category": "others", "icon": "💰"},
    {"name": "志工服务", "category": "others", "icon": "🤝"},
    {"name": "冥想", "category": "others", "icon": "🧘‍♂️"},
    {"name": "占星", "category": "others", "icon": "⭐"},
]


async def init_tags():
    """初始化兴趣标签"""
    print("🚀 开始初始化兴趣标签...")

    # 建立引擎
    engine = create_async_engine(settings.DATABASE_URL, echo=True)

    # 建立 Session
    AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        # 建立所有表格
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        # 检查是否已有标签
        result = await session.execute(select(InterestTag))
        existing_tags = result.scalars().all()

        if existing_tags:
            print(f"⚠️  已存在 {len(existing_tags)} 个兴趣标签，跳过初始化")
            return

        # 添加所有标签
        for tag_data in DEFAULT_INTEREST_TAGS:
            tag = InterestTag(**tag_data)
            session.add(tag)

        await session.commit()
        print(f"✅ 成功添加 {len(DEFAULT_INTEREST_TAGS)} 个兴趣标签")

    # 清除 Redis 兴趣标签快取
    r = None
    try:
        r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        keys = [key async for key in r.scan_iter(match="cache:interest_tags*")]
        if keys:
            await r.delete(*keys)
        print("🗑️  已清除兴趣标签 Redis 快取")
    except (aioredis.RedisError, ConnectionError):
        print("⚠️  Redis 快取清除失败（Redis 可能未启动）")
    finally:
        if r:
            await r.aclose()

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(init_tags())
