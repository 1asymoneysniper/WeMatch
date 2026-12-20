"""内容审核服务 - 基于资料库的动态敏感词管理

支援 Redis 快取（优先）和内存回退。
当 Redis 不可用时，自动回退到内存快取并记录警告。

Redis Key 设计：
- moderation:words - 敏感词列表 (value: JSON 序列化, TTL: 300 秒)
"""

import asyncio
import json
import logging
import re
import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.moderation import ModerationLog, SensitiveWord

logger = logging.getLogger(__name__)

# Redis Key 常量
REDIS_KEY_SENSITIVE_WORDS = "moderation:words"


class ContentModerationService:
    """内容审核服务 - 负责检测敏感词和不当内容

    支援 Redis 快取（优先）和内存回退。
    当 Redis 不可用时，自动回退到内存快取并记录警告。
    """

    # Redis 连线
    _redis: aioredis.Redis | None = None
    _use_redis: bool = False

    # 内存回退快取（只快取一份完整的敏感词列表）
    _cache: list[dict] | None = None
    _cache_time: datetime | None = None
    _cache_ttl: int = 300  # 快取 5 分钟
    _cache_lock: asyncio.Lock | None = None  # 快取锁（延迟初始化）

    # Session factory（供测试注入）
    _session_factory: async_sessionmaker | None = None

    # 处理动作的严重程度（多个栏位取最严重者）
    ACTION_PRIORITY = {"APPROVED": 0, "WARN": 1, "REJECT": 2, "AUTO_BAN": 3}

    # 可疑模式（正则表达式）- 保留静态模式
    SUSPICIOUS_PATTERNS = [
        r"\b\d{10,16}\b",  # 可能的信用卡号或手机号码
        r"line\s*[:：]?\s*\w+",  # LINE ID
        r"wechat\s*[:：]?\s*\w+",  # WeChat ID
        r"(?:http|https)://\S+",  # URL 连结
        r"\$\d+|NT\$?\d+|USD?\d+",  # 金额
    ]

    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        """获取或创建快取锁（延迟初始化避免事件循环问题）"""
        if cls._cache_lock is None:
            cls._cache_lock = asyncio.Lock()
        return cls._cache_lock

    @classmethod
    def set_session_factory(cls, factory: async_sessionmaker) -> None:
        """设定 session factory（供测试注入）

        Args:
            factory: SQLAlchemy async session maker
        """
        cls._session_factory = factory

    @classmethod
    def reset_session_factory(cls) -> None:
        """重设 session factory 为预设（正式环境）"""
        cls._session_factory = None

    @classmethod
    def _get_session_factory(cls) -> async_sessionmaker:
        """取得要使用的 session factory

        Returns:
            注入的 factory（如果有设定），否则预设的 AsyncSessionLocal
        """
        if cls._session_factory is not None:
            return cls._session_factory
        from app.core.database import AsyncSessionLocal

        return AsyncSessionLocal

    @classmethod
    async def set_redis(cls, redis_client: aioredis.Redis) -> None:
        """设置或更新 Redis 连线

        Args:
            redis_client: Redis 连线
        """
        cls._redis = redis_client
        cls._use_redis = True
        logger.info("ContentModerationService Redis connection configured")

    @classmethod
    def is_using_redis(cls) -> bool:
        """检查是否正在使用 Redis

        Returns:
            bool: True 如果使用 Redis，False 如果使用内存回退
        """
        return cls._use_redis and cls._redis is not None

    @classmethod
    async def _try_load_from_redis(cls) -> list[dict] | None:
        """尝试从 Redis 载入敏感词

        Returns:
            敏感词列表（如果快取命中），否则 None
        """
        if not (cls._redis and cls._use_redis):
            return None

        try:
            cached = await cls._redis.get(REDIS_KEY_SENSITIVE_WORDS)
            if cached:
                logger.debug("Sensitive words loaded from Redis cache")
                return json.loads(cached)
        except aioredis.RedisError as e:
            logger.warning(f"Redis unavailable for sensitive words, falling back to memory: {e}")
            cls._use_redis = False

        return None

    @classmethod
    def _try_load_from_memory_cache(cls) -> list[dict] | None:
        """尝试从内存快取载入敏感词

        Returns:
            敏感词列表（如果快取有效），否则 None
        """
        if cls._cache is None or cls._cache_time is None:
            return None

        if (datetime.now(UTC) - cls._cache_time).total_seconds() >= cls._cache_ttl:
            return None

        logger.debug("Sensitive words loaded from memory cache")
        return cls._cache

    @classmethod
    async def _cache_to_redis(cls, words_data: list[dict]) -> None:
        """将敏感词快取到 Redis

        Args:
            words_data: 敏感词列表
        """
        if not (cls._redis and cls._use_redis):
            return

        try:
            await cls._redis.set(
                REDIS_KEY_SENSITIVE_WORDS,
                json.dumps(words_data, ensure_ascii=False),
                ex=cls._cache_ttl,
            )
            logger.info(f"Sensitive words cached to Redis ({len(words_data)} words)")
        except aioredis.RedisError as e:
            logger.warning(f"Failed to cache sensitive words to Redis: {e}")

    @classmethod
    def _cache_to_memory(cls, words_data: list[dict]) -> None:
        """将敏感词快取到内存

        Args:
            words_data: 敏感词列表
        """
        cls._cache = words_data
        cls._cache_time = datetime.now(UTC)
        logger.info(f"Sensitive words cached to memory ({len(words_data)} words)")

    @classmethod
    async def _load_sensitive_words(cls, db: AsyncSession) -> list[dict]:
        """
        从 Redis 或资料库载入敏感词（协调器函数）

        优先顺序：
        1. Redis 快取（如果可用）
        2. 内存快取（如果有效）
        3. 资料库载入（快取失效时）

        Args:
            db: 资料库 session

        Returns:
            敏感词字典列表（已序列化，可安全缓存）
        """
        # 1. 尝试从 Redis 读取
        redis_result = await cls._try_load_from_redis()
        if redis_result is not None:
            return redis_result

        # 2. 尝试内存快取（需要锁保护）
        async with cls._get_lock():
            memory_result = cls._try_load_from_memory_cache()
            if memory_result is not None:
                return memory_result

            # 3. 快取失效，从资料库载入启用的敏感词
            result = await db.execute(
                select(SensitiveWord).where(SensitiveWord.is_active.is_(True))
            )
            words = result.scalars().all()

            # 序列化为字典（避免 SQLAlchemy DetachedInstanceError）
            words_data = [
                {
                    "id": str(w.id),
                    "word": w.word,
                    "category": w.category,
                    "severity": w.severity,
                    "action": w.action,
                    "is_regex": w.is_regex,
                }
                for w in words
            ]

            # 4. 存入 Redis
            await cls._cache_to_redis(words_data)

            # 5. 存入内存快取
            cls._cache_to_memory(words_data)

            return words_data

    @classmethod
    async def clear_cache(cls):
        """清除敏感词快取（Redis + 内存）"""
        # 清除 Redis 快取
        if cls._redis and cls._use_redis:
            try:
                await cls._redis.delete(REDIS_KEY_SENSITIVE_WORDS)
                logger.info("Redis cache cleared for sensitive words")
            except aioredis.RedisError as e:
                logger.warning(f"Failed to clear Redis cache: {e}")

        # 清除内存快取
        async with cls._get_lock():
            cls._cache = None
            cls._cache_time = None
            logger.info("Memory cache cleared")

    @classmethod
    def _match_sensitive_word(cls, word_obj: dict, content: str, content_lower: str) -> bool:
        """匹配单个敏感词

        Args:
            word_obj: 敏感词字典
            content: 原始内容
            content_lower: 小写内容

        Returns:
            是否匹配成功
        """
        if word_obj["is_regex"]:
            try:
                pattern = re.compile(word_obj["word"], re.IGNORECASE)
                return bool(pattern.search(content))
            except re.error:
                return False
        return word_obj["word"] in content_lower

    @classmethod
    def _check_sensitive_words(
        cls, sensitive_words: list[dict], content: str, content_lower: str
    ) -> tuple[list[str], list[uuid.UUID], str | None, str]:
        """检查所有敏感词

        Args:
            sensitive_words: 敏感词列表
            content: 原始内容
            content_lower: 小写内容

        Returns:
            (violations, triggered_word_ids, max_severity, action_to_take)
        """
        violations = []
        triggered_word_ids = []
        max_severity = None
        action_to_take = "APPROVED"
        severity_order = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}

        for word_obj in sensitive_words:
            if not cls._match_sensitive_word(word_obj, content, content_lower):
                continue

            violations.append(f"{word_obj['category']}: {word_obj['word']}")
            triggered_word_ids.append(uuid.UUID(word_obj["id"]))

            # 更新最高严重程度
            current_severity = severity_order.get(word_obj["severity"], 0)
            max_severity_value = severity_order.get(max_severity, 0) if max_severity else 0

            if current_severity > max_severity_value:
                max_severity = word_obj["severity"]
                action_to_take = word_obj["action"]

        return violations, triggered_word_ids, max_severity, action_to_take

    @classmethod
    def _check_suspicious_patterns(
        cls, content: str, current_violations: list[str], current_action: str
    ) -> tuple[list[str], str]:
        """检查可疑模式

        Args:
            content: 原始内容
            current_violations: 当前违规列表
            current_action: 当前动作

        Returns:
            (updated_violations, updated_action)
        """
        violations = current_violations.copy()
        action_to_take = current_action

        for pattern in cls.SUSPICIOUS_PATTERNS:
            matches = re.findall(pattern, content, re.IGNORECASE)
            if matches:
                violations.append(f"包含可疑内容: {pattern}")
                if action_to_take == "APPROVED":
                    action_to_take = "WARN"

        return violations, action_to_take

    @staticmethod
    def _should_log_moderation(
        user_id: uuid.UUID | None, violations: list[str], is_approved: bool
    ) -> bool:
        """判断是否需要记录审核日志

        Args:
            user_id: 用户 ID
            violations: 违规列表
            is_approved: 是否通过

        Returns:
            是否需要记录日志
        """
        return bool(user_id and (violations or not is_approved))

    @classmethod
    async def check_content(
        cls,
        content: str,
        db: AsyncSession,
        user_id: uuid.UUID | None = None,
        content_type: str = "TEXT",
    ) -> tuple[bool, list[str], list[uuid.UUID], str]:
        """
        检查内容是否包含敏感词或不当内容（协调器函数）

        Args:
            content: 要检查的内容
            db: 资料库 session
            user_id: 用户 ID（用于日志记录）
            content_type: 内容类型（MESSAGE, PROFILE, PHOTO）

        Returns:
            (is_approved, violations, triggered_word_ids, action):
            (是否通过, 违规项目列表, 触发的敏感词ID, 应采取的动作)
        """
        # 空内容直接通过
        if not content:
            return True, [], [], "APPROVED"

        content_lower = content.lower()

        # 1. 载入敏感词
        sensitive_words = await cls._load_sensitive_words(db)

        # 2. 检查敏感词
        violations, triggered_word_ids, _, action_to_take = cls._check_sensitive_words(
            sensitive_words, content, content_lower
        )

        # 3. 检查可疑模式
        violations, action_to_take = cls._check_suspicious_patterns(
            content, violations, action_to_take
        )

        # 4. 判断是否通过
        is_approved = action_to_take in ["APPROVED", "WARN"]

        # 5. 记录审核日志
        if cls._should_log_moderation(user_id, violations, is_approved):
            await cls._log_moderation(
                user_id=user_id,
                content_type=content_type,
                content=content,
                is_approved=is_approved,
                violations=violations,
                triggered_word_ids=triggered_word_ids,
                action_taken=action_to_take,
            )

        return is_approved, violations, triggered_word_ids, action_to_take

    @classmethod
    async def _log_moderation(
        cls,
        user_id: uuid.UUID,
        content_type: str,
        content: str,
        is_approved: bool,
        violations: list[str],
        triggered_word_ids: list[uuid.UUID],
        action_taken: str,
    ):
        """
        记录审核日志（独立事务，确保日志永久保存）

        Args:
            user_id: 用户 ID
            content_type: 内容类型
            content: 原始内容
            is_approved: 是否通过
            violations: 违规项目
            triggered_word_ids: 触发的敏感词 ID
            action_taken: 采取的动作
        """
        SessionFactory = cls._get_session_factory()

        # 使用独立的资料库 session 确保审核日志永久保存
        # 即使主事务回滚，审核记录也会保留（审计需求）
        async with SessionFactory() as log_db:
            try:
                log = ModerationLog(
                    user_id=user_id,
                    content_type=content_type,
                    original_content=content,
                    is_approved=is_approved,
                    violations=(json.dumps(violations, ensure_ascii=False) if violations else None),
                    triggered_word_ids=(
                        json.dumps([str(wid) for wid in triggered_word_ids])
                        if triggered_word_ids
                        else None
                    ),
                    action_taken=action_taken,
                )

                log_db.add(log)
                await log_db.commit()
            except Exception as e:
                # 日志记录失败不应影响主流程
                logger.error(f"Failed to log moderation: {e}", exc_info=True)
                await log_db.rollback()

    @classmethod
    async def sanitize_content(cls, content: str, db: AsyncSession) -> str:
        """
        清理内容，移除或替换敏感词

        Args:
            content: 原始内容
            db: 资料库 session

        Returns:
            清理后的内容
        """
        if not content:
            return content

        sanitized = content

        # 载入敏感词
        sensitive_words = await cls._load_sensitive_words(db)

        # 替换敏感词为 ***
        for word_obj in sensitive_words:
            if word_obj["is_regex"]:
                try:
                    pattern = re.compile(word_obj["word"], re.IGNORECASE)
                    sanitized = pattern.sub("***", sanitized)
                except re.error:
                    continue
            else:
                pattern = re.compile(re.escape(word_obj["word"]), re.IGNORECASE)
                sanitized = pattern.sub("***", sanitized)

        # 移除可疑的 URL
        sanitized = re.sub(r"(?:http|https)://\S+", "[已移除连结]", sanitized)

        return sanitized

    @classmethod
    async def check_profile_content(
        cls, db: AsyncSession, user_id: uuid.UUID, bio: str = None, interests: list[str] = None
    ) -> tuple[bool, list[str], str]:
        """
        检查个人档案内容

        Args:
            db: 资料库 session
            user_id: 用户 ID
            bio: 个人简介
            interests: 兴趣列表

        Returns:
            (is_approved, violations, action): (是否通过, 违规项目列表, 应采取的动作)
        """
        fields = [("个人简介", bio)] if bio else []
        fields += [(f"兴趣标签 '{interest}'", interest) for interest in interests or []]

        all_violations = []
        max_action = "APPROVED"
        for label, text in fields:
            _, violations, _, action = await cls.check_content(text, db, user_id, "PROFILE")
            all_violations.extend(f"{label} - {v}" for v in violations)
            # 取最严重的动作（与检查顺序无关：AUTO_BAN 不可被之后的 REJECT 覆写）
            if cls.ACTION_PRIORITY.get(action, 0) > cls.ACTION_PRIORITY[max_action]:
                max_action = action

        is_approved = max_action in ["APPROVED", "WARN"]
        return is_approved, all_violations, max_action

    @classmethod
    async def check_message_content(
        cls, message: str, db: AsyncSession, user_id: uuid.UUID
    ) -> tuple[bool, list[str], str]:
        """
        检查聊天讯息内容

        Args:
            message: 聊天讯息
            db: 资料库 session
            user_id: 用户 ID

        Returns:
            (is_approved, violations, action): (是否通过, 违规项目列表, 应采取的动作)
        """
        is_approved, violations, word_ids, action = await cls.check_content(
            message, db, user_id, "MESSAGE"
        )
        return is_approved, violations, action
