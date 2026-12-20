"""内容审核服务测试 - 使用 PostgreSQL"""

import json
import uuid
from datetime import date, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.moderation import ModerationLog, SensitiveWord
from app.models.user import User
from app.services.content_moderation import ContentModerationService


@pytest_asyncio.fixture
async def test_user(test_db: AsyncSession):
    """创建测试用户"""
    user = User(
        id=uuid.uuid4(),
        email="test@example.com",
        password_hash="dummy_hash",
        date_of_birth=date(1990, 1, 1),
        is_active=True,
    )
    test_db.add(user)
    await test_db.commit()
    await test_db.refresh(user)
    return user


@pytest_asyncio.fixture
async def sensitive_words(test_db: AsyncSession):
    """创建测试敏感词"""
    words = [
        SensitiveWord(
            id=uuid.uuid4(),
            word="色情",
            category="SEXUAL",
            severity="HIGH",
            action="REJECT",
            is_regex=False,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="18禁",
            category="SEXUAL",
            severity="HIGH",
            action="REJECT",
            is_regex=False,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="投资",
            category="SCAM",
            severity="LOW",
            action="WARN",
            is_regex=False,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="约炮",
            category="HARASSMENT",
            severity="HIGH",
            action="REJECT",
            is_regex=False,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="汇款",
            category="SCAM",
            severity="MEDIUM",
            action="WARN",
            is_regex=False,
            is_active=True,
        ),
    ]

    for word in words:
        test_db.add(word)

    await test_db.commit()

    # 清除快取以确保载入新的敏感词
    await ContentModerationService.clear_cache()

    return words


@pytest_asyncio.fixture
async def regex_words(test_db: AsyncSession):
    """正则敏感词（含一个无效正则，排在最前面）与英文纯文字敏感词"""
    words = [
        SensitiveWord(
            id=uuid.uuid4(),
            word="([",  # 无效正则：应被略过，不影响其他词
            category="OTHER",
            severity="CRITICAL",
            action="AUTO_BAN",
            is_regex=True,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word=r"free\s*money",
            category="SCAM",
            severity="HIGH",
            action="REJECT",
            is_regex=True,
            is_active=True,
        ),
        SensitiveWord(
            id=uuid.uuid4(),
            word="spam",
            category="OTHER",
            severity="LOW",
            action="WARN",
            is_regex=False,
            is_active=True,
        ),
    ]
    test_db.add_all(words)
    await test_db.commit()
    await ContentModerationService.clear_cache()
    return words


@pytest.mark.asyncio
class TestContentModerationBasic:
    """基本内容审核测试"""

    async def test_check_safe_content(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试正常安全内容"""
        content = "你好，很高兴认识你！"
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "TEXT"
        )

        assert is_approved is True
        assert len(violations) == 0
        assert action == "APPROVED"

    @pytest.mark.parametrize("content", ["", None])
    async def test_check_empty_or_none_content(self, test_db: AsyncSession, content):
        """测试空内容或 None"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, None, "TEXT"
        )

        assert is_approved is True
        assert len(violations) == 0
        assert action == "APPROVED"


@pytest.mark.asyncio
class TestSensitiveWords:
    """敏感词测试"""

    @pytest.mark.parametrize(
        "content,expected_word,expected_action",
        [
            ("想要看色情影片吗？", "色情", "REJECT"),
            ("18禁的内容", "18禁", "REJECT"),
            ("加入我们的投资计划", "投资", "WARN"),
            ("约炮吗", "约炮", "REJECT"),
            ("请汇款到这个帐号", "汇款", "WARN"),
        ],
    )
    async def test_detect_sensitive_words(
        self,
        test_db: AsyncSession,
        test_user: User,
        sensitive_words,
        content: str,
        expected_word: str,
        expected_action: str,
    ):
        """测试敏感词侦测（涵盖色情、18禁、金融诈骗、性交易、联络方式）"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        # WARN 动作仍然算通过，但有违规
        if expected_action == "WARN":
            assert is_approved is True
        else:  # REJECT
            assert is_approved is False

        assert len(violations) > 0
        assert any(expected_word in v for v in violations)
        assert action == expected_action


@pytest.mark.asyncio
class TestSuspiciousPatterns:
    """可疑模式测试"""

    async def test_detect_line_id(self, test_db: AsyncSession, test_user: User, sensitive_words):
        """测试 LINE ID 侦测"""
        content = "加我LINE: abc123"
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        # 可疑模式预设为 WARN，仍算通过但有警告
        assert is_approved is True
        assert violations == [r"包含可疑内容: line\s*[:：]?\s*\w+"]
        assert action == "WARN"

    async def test_detect_phone_number(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试电话号码侦测"""
        content = "我的电话是 0912345678"
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is True  # WARN 仍算通过
        assert len(violations) > 0

    @pytest.mark.parametrize(
        "content", ["点击这个连结 http://scam.com", "访问 https://suspicious-site.com 获取更多资讯"]
    )
    async def test_detect_url(
        self, test_db: AsyncSession, test_user: User, sensitive_words, content: str
    ):
        """测试 URL 侦测（HTTP/HTTPS）"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is True  # WARN 仍算通过
        assert len(violations) > 0

    async def test_detect_wechat_id(self, test_db: AsyncSession, test_user: User, sensitive_words):
        """测试 WeChat ID 侦测"""
        content = "加我 wechat: myid123"
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is True  # WARN 仍算通过
        assert len(violations) > 0

    @pytest.mark.parametrize(
        "content",
        [
            "只需 $100 就能获得",
            "NT$5000 投资回报",
            "USD1000 快速赚钱",
        ],
    )
    async def test_detect_money_amount(
        self, test_db: AsyncSession, test_user: User, sensitive_words, content: str
    ):
        """测试金额侦测"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is True  # WARN 仍算通过
        assert len(violations) > 0


@pytest.mark.asyncio
class TestContentSanitization:
    """内容清理测试"""

    async def test_sanitize_sensitive_words(self, test_db: AsyncSession, sensitive_words):
        """测试敏感词替换"""
        content = "这里有色情内容"
        sanitized = await ContentModerationService.sanitize_content(content, test_db)

        assert sanitized == "这里有***内容"

    async def test_sanitize_url(self, test_db: AsyncSession, sensitive_words):
        """测试 URL 移除"""
        content = "访问 http://example.com 查看"
        sanitized = await ContentModerationService.sanitize_content(content, test_db)

        assert sanitized == "访问 [已移除连结] 查看"

    async def test_sanitize_regex_and_case_insensitive(self, test_db: AsyncSession, regex_words):
        """测试正则与纯文字敏感词皆不分大小写替换；无效正则被略过而非中断后续替换"""
        content = "Get FREE   Money, no SPAM"
        sanitized = await ContentModerationService.sanitize_content(content, test_db)

        assert sanitized == "Get ***, no ***"

    @pytest.mark.parametrize("content,expected", [("", ""), (None, None)])
    async def test_sanitize_empty_or_none_content(self, test_db: AsyncSession, content, expected):
        """测试空内容或 None 清理"""
        sanitized = await ContentModerationService.sanitize_content(content, test_db)
        assert sanitized == expected


@pytest.mark.asyncio
class TestProfileContentCheck:
    """个人档案内容审核测试"""

    async def test_check_safe_profile(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试安全的个人档案"""
        bio = "我喜欢旅游和美食"
        interests = ["旅游", "美食", "摄影"]

        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio=bio, interests=interests
        )

        assert is_approved is True
        assert len(violations) == 0

    async def test_check_unsafe_bio(self, test_db: AsyncSession, test_user: User, sensitive_words):
        """测试包含敏感词的个人简介（WARN 级别）"""
        bio = "想要投资赚钱吗？"

        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio=bio
        )

        # "投资" 是 WARN 级别，仍然通过但有警告
        assert is_approved is True
        assert violations == ["个人简介 - SCAM: 投资"]
        assert action == "WARN"

    async def test_check_rejected_bio(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试包含严重敏感词的个人简介（REJECT 级别）"""
        bio = "约炮吗"

        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio=bio
        )

        # "约炮" 是 REJECT 级别，不通过
        assert is_approved is False
        assert len(violations) > 0
        assert action == "REJECT"

    async def test_check_unsafe_interests(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试包含敏感词的兴趣标签"""
        interests = ["旅游", "色情", "摄影"]

        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, interests=interests
        )

        assert is_approved is False
        assert violations == ["兴趣标签 '色情' - SEXUAL: 色情"]
        assert action == "REJECT"

    async def test_check_warned_interest(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试兴趣标签只命中 WARN 级别：通过但仍回报违规"""
        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, interests=["投资"]
        )

        assert (is_approved, action) == (True, "WARN")
        assert violations == ["兴趣标签 '投资' - SCAM: 投资"]

    async def test_later_warning_does_not_downgrade_reject(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试简介已被拒绝时，后面兴趣标签的 WARN 不会把结果降级成通过"""
        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio="约炮吗", interests=["投资"]
        )

        assert (is_approved, action) == (False, "REJECT")
        assert violations == ["个人简介 - HARASSMENT: 约炮", "兴趣标签 '投资' - SCAM: 投资"]

    @pytest.fixture
    async def auto_ban_word(self, test_db: AsyncSession, sensitive_words):
        test_db.add(
            SensitiveWord(
                word="炸弹",
                category="VIOLENCE",
                severity="CRITICAL",
                action="AUTO_BAN",
                is_regex=False,
                is_active=True,
            )
        )
        await test_db.commit()
        await ContentModerationService.clear_cache()

    @pytest.mark.parametrize("field", ["bio", "interests"])
    async def test_auto_ban_word_rejects_profile(
        self, test_db: AsyncSession, test_user: User, auto_ban_word, field: str
    ):
        """测试命中 AUTO_BAN 敏感词时不通过，且动作为 AUTO_BAN"""
        kwargs = {"bio": "我有炸弹"} if field == "bio" else {"interests": ["炸弹"]}

        is_approved, _, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, **kwargs
        )

        assert (is_approved, action) == (False, "AUTO_BAN")

    async def test_later_reject_does_not_downgrade_auto_ban(
        self, test_db: AsyncSession, test_user: User, auto_ban_word
    ):
        """测试简介命中 AUTO_BAN 时，之后兴趣标签的 REJECT 不会把动作降级"""
        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio="我有炸弹", interests=["色情"]
        )

        assert (is_approved, action) == (False, "AUTO_BAN")
        assert violations == ["个人简介 - VIOLENCE: 炸弹", "兴趣标签 '色情' - SEXUAL: 色情"]

    async def test_profile_violations_logged_as_profile(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试简介与兴趣标签的违规都以 PROFILE 类型记录在该用户名下"""
        await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio="想投资吗", interests=["色情"]
        )

        result = await test_db.execute(
            select(ModerationLog).where(ModerationLog.user_id == test_user.id)
        )
        logs = result.scalars().all()
        assert sorted((log.original_content, log.content_type) for log in logs) == [
            ("想投资吗", "PROFILE"),
            ("色情", "PROFILE"),
        ]

    async def test_check_profile_with_none_values(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试 None 值的个人档案"""
        is_approved, violations, action = await ContentModerationService.check_profile_content(
            db=test_db, user_id=test_user.id, bio=None, interests=None
        )

        assert is_approved is True
        assert len(violations) == 0


@pytest.mark.asyncio
class TestMessageContentCheck:
    """聊天讯息内容审核测试"""

    async def test_check_safe_message(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试安全的聊天讯息"""
        message = "今天天气真好，要不要一起去喝咖啡？"

        is_approved, violations, action = await ContentModerationService.check_message_content(
            message, test_db, test_user.id
        )

        assert is_approved is True
        assert len(violations) == 0

    async def test_check_warned_message(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试包含可疑内容的聊天讯息（WARN 级别）"""
        message = "加我LINE: abc123，我们私下聊"

        is_approved, violations, action = await ContentModerationService.check_message_content(
            message, test_db, test_user.id
        )

        # 可疑模式是 WARN，仍然通过但有警告
        assert is_approved is True
        assert len(violations) > 0
        assert action == "WARN"

    async def test_check_rejected_message(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试包含严重敏感词的聊天讯息（REJECT 级别）"""
        message = "色情影片"

        is_approved, violations, action = await ContentModerationService.check_message_content(
            message, test_db, test_user.id
        )

        assert is_approved is False
        assert len(violations) > 0
        assert action == "REJECT"


@pytest.mark.asyncio
class TestModerationLogging:
    """审核日志测试"""

    async def test_moderation_log_created(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试审核日志是否正确创建"""
        content = "色情内容"

        is_approved, violations, action = await ContentModerationService.check_message_content(
            content, test_db, test_user.id
        )

        # 日志由独立 session 提交，重新查询即可看到
        result = await test_db.execute(
            select(ModerationLog).where(ModerationLog.user_id == test_user.id)
        )
        logs = result.scalars().all()

        assert is_approved is False
        assert len(logs) == 1
        log = logs[0]
        assert log.content_type == "MESSAGE"
        assert log.original_content == content
        assert log.is_approved is False
        assert log.action_taken == "REJECT"
        assert json.loads(log.violations) == violations
        assert "色情" in log.violations  # ensure_ascii=False：后台可直接阅读中文
        triggered = next(w for w in sensitive_words if w.word == "色情")
        assert json.loads(log.triggered_word_ids) == [str(triggered.id)]

    async def test_suspicious_pattern_log_has_no_word_ids(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试只命中可疑模式（未命中敏感词）时仍记录日志，且 triggered_word_ids 为空"""
        is_approved, _, _, action = await ContentModerationService.check_content(
            "看这里 https://example.com", test_db, test_user.id, "MESSAGE"
        )

        result = await test_db.execute(
            select(ModerationLog).where(ModerationLog.user_id == test_user.id)
        )
        log = result.scalar_one()
        assert (is_approved, action) == (True, "WARN")
        assert log.is_approved is True
        assert log.triggered_word_ids is None

    async def test_clean_content_not_logged(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试正常内容不写审核日志（避免每则聊天讯息都进日志表）"""
        await ContentModerationService.check_content("你好", test_db, test_user.id, "MESSAGE")

        result = await test_db.execute(select(ModerationLog))
        assert result.scalars().all() == []

    async def test_violation_without_user_not_logged(self, test_db: AsyncSession, sensitive_words):
        """测试未提供 user_id 时只回传审核结果，不写日志"""
        is_approved, _, _, _ = await ContentModerationService.check_content(
            "色情内容", test_db, None, "MESSAGE"
        )

        result = await test_db.execute(select(ModerationLog))
        assert is_approved is False
        assert result.scalars().all() == []


@pytest.mark.asyncio
class TestEdgeCases:
    """边界案例测试"""

    async def test_case_insensitive_detection(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试大小写不敏感侦测"""
        # 测试英文关键词大小写
        content1 = "加我LINE: abc123"
        content2 = "加我line: abc123"
        content3 = "加我Line: abc123"

        result1 = await ContentModerationService.check_content(
            content1, test_db, test_user.id, "MESSAGE"
        )
        result2 = await ContentModerationService.check_content(
            content2, test_db, test_user.id, "MESSAGE"
        )
        result3 = await ContentModerationService.check_content(
            content3, test_db, test_user.id, "MESSAGE"
        )

        # 都应该被侦测到（WARN 级别，仍通过）
        assert result1[0] is True  # is_approved
        assert result2[0] is True
        assert result3[0] is True
        assert len(result1[1]) > 0  # violations
        assert len(result2[1]) > 0
        assert len(result3[1]) > 0

    async def test_multiple_violations(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试多重违规"""
        content = "色情网站 http://bad.com 快加我LINE: baduser"

        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        # 应该因为"色情"被拒绝（REJECT 优先级最高）
        assert is_approved is False
        # 应该至少有 3 个违规：色情、URL、LINE ID
        assert len(violations) >= 3
        assert action == "REJECT"

    async def test_long_content(self, test_db: AsyncSession, test_user: User, sensitive_words):
        """测试长内容"""
        content = "正常内容 " * 100 + " 色情 " + "正常内容 " * 100

        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is False
        assert len(violations) > 0


@pytest.mark.asyncio
class TestCaching:
    """快取机制测试"""

    async def test_cache_mechanism(self, test_db: AsyncSession, test_user: User, sensitive_words):
        """测试敏感词快取机制"""
        content = "色情内容"

        # 第一次呼叫（会载入并快取）
        result1 = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        # 停用该词：快取期间仍沿用旧词库（因此管理 API 异动后必须 clear_cache）
        await test_db.execute(
            update(SensitiveWord).where(SensitiveWord.word == "色情").values(is_active=False)
        )
        await test_db.commit()
        result2 = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        await ContentModerationService.clear_cache()
        result3 = await ContentModerationService.check_content(
            content, test_db, test_user.id, "MESSAGE"
        )

        assert result1[0] is False
        assert result2[0] is False  # 命中快取
        assert result3[0] is True  # 清除快取后重新载入

    async def test_memory_cache_expires_after_ttl(
        self, test_db: AsyncSession, test_user: User, sensitive_words
    ):
        """测试内存快取超过 TTL 后重新从资料库载入"""
        await ContentModerationService.check_content("色情内容", test_db, test_user.id, "MESSAGE")
        await test_db.execute(
            update(SensitiveWord).where(SensitiveWord.word == "色情").values(is_active=False)
        )
        await test_db.commit()

        # 把快取时间往前推到刚好过期
        ContentModerationService._cache_time -= timedelta(
            seconds=ContentModerationService._cache_ttl
        )
        is_approved, _, _, _ = await ContentModerationService.check_content(
            "色情内容", test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is True

    async def test_clear_cache(self, test_db: AsyncSession):
        """测试清除快取"""
        # 清除快取不应该抛出异常
        await ContentModerationService.clear_cache()

        # 再次清除也应该正常
        await ContentModerationService.clear_cache()


@pytest.mark.asyncio
class TestRegexSensitiveWords:
    """正则敏感词测试"""

    async def test_regex_word_matches_case_insensitively(
        self, test_db: AsyncSession, test_user: User, regex_words
    ):
        """测试正则敏感词不分大小写比对"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            "Get FREE   Money now", test_db, test_user.id, "MESSAGE"
        )

        assert (is_approved, action) == (False, "REJECT")
        assert violations == [r"SCAM: free\s*money"]
        assert word_ids == [regex_words[1].id]

    async def test_plain_word_matches_case_insensitively(
        self, test_db: AsyncSession, test_user: User, regex_words
    ):
        """测试英文纯文字敏感词不分大小写比对"""
        is_approved, violations, word_ids, action = await ContentModerationService.check_content(
            "NO SPAM please", test_db, test_user.id, "MESSAGE"
        )

        assert (is_approved, action) == (True, "WARN")
        assert violations == ["OTHER: spam"]
        assert word_ids == [regex_words[2].id]

    async def test_invalid_regex_never_matches(
        self, test_db: AsyncSession, test_user: User, regex_words
    ):
        """测试无效正则视为不命中（不抛错、不误判）"""
        is_approved, violations, _, action = await ContentModerationService.check_content(
            "([ 括号", test_db, test_user.id, "MESSAGE"
        )

        assert (is_approved, violations, action) == (True, [], "APPROVED")


class TestSeverityPriority:
    """多个敏感词同时命中时的严重程度排序"""

    @staticmethod
    def _word(word: str, severity: str, action: str) -> dict:
        return {
            "id": str(uuid.uuid4()),
            "word": word,
            "category": "OTHER",
            "severity": severity,
            "action": action,
            "is_regex": False,
        }

    @pytest.mark.parametrize(
        "lower,higher",
        [
            (("LOW", "WARN"), ("MEDIUM", "REJECT")),
            (("MEDIUM", "WARN"), ("HIGH", "REJECT")),
            (("HIGH", "REJECT"), ("CRITICAL", "AUTO_BAN")),
        ],
    )
    @pytest.mark.parametrize("higher_first", [False, True])
    def test_highest_severity_decides_action(self, lower, higher, higher_first):
        """测试以最高严重程度那个词的动作为准，与词库顺序无关"""
        words = [self._word("甲", *lower), self._word("乙", *higher)]
        if higher_first:
            words.reverse()

        violations, word_ids, max_severity, action = (
            ContentModerationService._check_sensitive_words(words, "甲乙", "甲乙")
        )

        assert (max_severity, action) == higher
        assert len(violations) == len(word_ids) == 2


@pytest.mark.asyncio
class TestRedisCache:
    """Redis 快取测试（正式环境路径；其余测试未设定 Redis，走内存快取）"""

    @pytest.fixture(autouse=True)
    def _restore_redis_state(self, monkeypatch):
        """测试后还原 class 层级的 Redis 状态，避免影响其他测试"""
        monkeypatch.setattr(ContentModerationService, "_redis", None)
        monkeypatch.setattr(ContentModerationService, "_use_redis", False)

    async def test_words_cached_to_redis(
        self, test_db: AsyncSession, test_user: User, sensitive_words, mock_redis
    ):
        """测试从资料库载入的敏感词写入 Redis（含 TTL）"""
        await ContentModerationService.set_redis(mock_redis)
        assert ContentModerationService.is_using_redis() is True

        await ContentModerationService.check_content("你好", test_db, test_user.id, "MESSAGE")

        mock_redis.set.assert_called_once()
        (key, payload), kwargs = mock_redis.set.call_args
        assert key == "moderation:words"
        assert kwargs == {"ex": 300}
        assert "色情" in payload  # ensure_ascii=False
        assert {w["word"] for w in json.loads(payload)} == {w.word for w in sensitive_words}

    async def test_redis_cache_hit_skips_db(
        self, test_db: AsyncSession, test_user: User, mock_redis
    ):
        """测试 Redis 有快取时直接使用（资料库中没有这个词）"""
        cached = [
            {
                "id": str(uuid.uuid4()),
                "word": "暗号",
                "category": "OTHER",
                "severity": "HIGH",
                "action": "REJECT",
                "is_regex": False,
            }
        ]
        mock_redis._storage["moderation:words"] = json.dumps(cached, ensure_ascii=False)
        await ContentModerationService.set_redis(mock_redis)

        is_approved, violations, _, _ = await ContentModerationService.check_content(
            "对暗号", test_db, test_user.id, "MESSAGE"
        )

        assert is_approved is False
        assert violations == ["OTHER: 暗号"]

    async def test_redis_error_falls_back_to_db(
        self, test_db: AsyncSession, test_user: User, sensitive_words, mock_redis_error
    ):
        """测试 Redis 故障时回退资料库，审核照常运作，且之后不再读写 Redis"""
        await ContentModerationService.set_redis(mock_redis_error)

        results = [
            await ContentModerationService.check_content(
                "色情内容", test_db, test_user.id, "MESSAGE"
            )
            for _ in range(2)
        ]

        assert [r[0] for r in results] == [False, False]
        assert ContentModerationService.is_using_redis() is False
        mock_redis_error.get.assert_called_once()  # 第二次不再尝试故障的 Redis
        mock_redis_error.set.assert_not_called()

    async def test_clear_cache_deletes_redis_key(self, mock_redis):
        """测试清除快取时一并删除 Redis 中的敏感词快取（否则其他 worker 仍读到旧词库）"""
        mock_redis._storage["moderation:words"] = "[]"
        await ContentModerationService.set_redis(mock_redis)

        await ContentModerationService.clear_cache()

        assert "moderation:words" not in mock_redis._storage

    async def test_clear_cache_after_fallback_skips_redis(
        self, test_db: AsyncSession, test_user: User, sensitive_words, mock_redis_error
    ):
        """测试 Redis 故障回退后，清除快取只清内存，不再呼叫故障的 Redis"""
        await ContentModerationService.set_redis(mock_redis_error)
        await ContentModerationService.check_content("你好", test_db, test_user.id, "MESSAGE")

        await ContentModerationService.clear_cache()

        mock_redis_error.delete.assert_not_called()
        assert ContentModerationService._cache is None

    async def test_clear_cache_tolerates_redis_error(self, mock_redis_error):
        """测试 Redis 故障时清除快取不抛错"""
        await ContentModerationService.set_redis(mock_redis_error)

        await ContentModerationService.clear_cache()

        mock_redis_error.delete.assert_called_once_with("moderation:words")
