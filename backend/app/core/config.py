"""应用程式配置"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用程式设定"""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    # 专案资讯
    PROJECT_NAME: str = "WeMatch"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api"

    # 资料库（必须从环境变数设定）
    DATABASE_URL: str = (
        "postgresql+asyncpg://wematch:YOUR_DB_PASSWORD_HERE@localhost:5432/wematch"
    )

    # Redis（用于 Token 黑名单、登入限制、信任分数、内容审核快取）
    # ⚠️ 正式环境请更换为安全密码
    REDIS_URL: str = "redis://:wematch_redis123@localhost:6379/0"
    REDIS_MAX_CONNECTIONS: int = 50

    # 全域 IP 速率限制（slowapi，storage 共用 REDIS_URL）
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_GLOBAL: str = "60/minute"  # 所有端点共用的 per-IP 限制
    RATE_LIMIT_AUTH: str = "10/5minutes"  # 登入/注册（与 email-based LoginLimiter 互补）

    # 环境设定
    ENVIRONMENT: str = "development"

    # JWT（SECRET_KEY 生产环境必须从环境变数设定）
    SECRET_KEY: str = "dev-secret-key-CHANGE-THIS-IN-PRODUCTION-min-32-chars-required-for-security"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # 资料库连线池配置
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # 快取 TTL 配置（秒）
    CACHE_TTL_SENSITIVE_WORDS: int = 300  # 5 分钟

    # CORS
    BACKEND_CORS_ORIGINS: list = ["http://localhost:5173", "http://localhost:3000"]

    # 档案上传
    MAX_UPLOAD_SIZE: int = 5 * 1024 * 1024  # 5MB
    UPLOAD_DIR: str = "uploads"

    # WebSocket 讯息限制
    MAX_MESSAGE_LENGTH: int = 2000  # 即时聊天讯息长度限制

    # Email 服务配置 (开发环境使用 Mailpit)
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str = "wematch"
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@wematch.example"
    SMTP_FROM_NAME: str = "WeMatch"
    SMTP_TLS: bool = False

    # 前端 URL (用于生成重置密码链接)
    FRONTEND_URL: str = "http://localhost:5173"

    # 密码重置 Token 有效期 (分钟)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # Cookie 安全配置（HttpOnly Cookie 防止 XSS 攻击）
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"  # 开发: lax, 生产: strict
    COOKIE_DOMAIN: str = ""  # 空字串表示当前域名
    COOKIE_PATH: str = "/"

    # CSRF Token 配置
    CSRF_TOKEN_LENGTH: int = 32

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # 验证 SECRET_KEY（生产环境强制要求）
        if self.ENVIRONMENT == "production":
            if self.SECRET_KEY.startswith("dev-secret-key"):
                raise ValueError(
                    "SECRET_KEY must be set in environment variables for production. "
                    "Generate one with: openssl rand -hex 32"
                )
            if len(self.SECRET_KEY) < 32:
                raise ValueError(
                    f"SECRET_KEY must be at least 32 characters long. "
                    f"Current length: {len(self.SECRET_KEY)}"
                )


settings = Settings()
