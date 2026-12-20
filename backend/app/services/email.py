"""Email 发送服务

使用 aiosmtplib 进行非同步 Email 发送。
开发环境使用 Mailpit (localhost:1025)，生产环境可切换至 SendGrid/AWS SES。

使用范例：
    from app.services.email import EmailService

    # 发送密码重置邮件
    await EmailService.send_password_reset_email(
        to_email="user@example.com",
        username="User",
        reset_token="abc123..."
    )
"""

import logging
from datetime import UTC, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailService:
    """Email 发送服务"""

    @staticmethod
    async def send_email(
        to_email: str, subject: str, html_content: str, text_content: str | None = None
    ) -> bool:
        """
        发送邮件

        Args:
            to_email: 收件人 Email
            subject: 邮件主旨
            html_content: HTML 内容
            text_content: 纯文字内容 (选填，作为备用)

        Returns:
            bool: 是否成功发送

        Raises:
            不会抛出异常，失败时会记录错误并返回 False
        """
        try:
            # 建立 MIME 邮件
            message = MIMEMultipart("alternative")
            message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
            message["To"] = to_email
            message["Subject"] = subject

            # 添加纯文字版本 (备用)
            if text_content:
                part1 = MIMEText(text_content, "plain", "utf-8")
                message.attach(part1)

            # 添加 HTML 版本
            part2 = MIMEText(html_content, "html", "utf-8")
            message.attach(part2)

            # 发送邮件
            await aiosmtplib.send(
                message,
                hostname=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                username=settings.SMTP_USER if settings.SMTP_USER else None,
                password=settings.SMTP_PASSWORD if settings.SMTP_PASSWORD else None,
                use_tls=settings.SMTP_TLS,
            )

            logger.info(f"Email sent successfully to {to_email}: {subject}")
            return True

        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {str(e)}", exc_info=True)
            return False

    @staticmethod
    async def send_password_reset_email(to_email: str, username: str, reset_token: str) -> bool:
        """
        发送密码重置邮件

        Args:
            to_email: 收件人 Email
            username: 用户名称（用于个性化邮件）
            reset_token: 密码重置 Token (32+ 字符)

        Returns:
            bool: 是否成功发送
        """
        reset_url = f"{settings.FRONTEND_URL}/reset-password?token={reset_token}"
        expire_minutes = settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES

        # HTML 邮件模板
        html_content = f"""  # noqa: E501
<!DOCTYPE html>
<html lang="zh-TW">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 0; background-color: #f5f5f5; }}
        .container {{ max-width: 600px; margin: 20px auto; padding: 0; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px 30px; text-align: center; border-radius: 12px 12px 0 0; }}
        .header h1 {{ margin: 0; font-size: 28px; font-weight: 600; }}
        .content {{ background: white; padding: 40px 30px; border-radius: 0 0 12px 12px; box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1); }}
        .button {{ display: inline-block; padding: 16px 32px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white !important; text-decoration: none; border-radius: 8px; font-weight: 600; font-size: 16px; margin: 24px 0; }}
        .button:hover {{ opacity: 0.9; }}
        .url-box {{ background: #f8f9fa; padding: 12px; border-radius: 6px; word-break: break-all; font-size: 14px; color: #666; margin: 16px 0; border: 1px solid #e9ecef; }}
        .warning {{ background: #fff3cd; border-left: 4px solid #ffc107; padding: 16px; margin: 24px 0; border-radius: 0 8px 8px 0; }}
        .warning strong {{ color: #856404; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 20px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔐 密码重置</h1>
        </div>
        <div class="content">
            <p>Hi <strong>{username}</strong>,</p>
            <p>我们收到了您的密码重置请求。请点击下方按钮重置您的密码：</p>

            <div style="text-align: center;">
                <a href="{reset_url}" class="button">重置密码</a>
            </div>

            <p>或复制以下链接到浏览器：</p>
            <div class="url-box">{reset_url}</div>

            <div class="warning">
                <p><strong>⚠️ 安全提醒：</strong></p>
                <ul style="margin: 8px 0; padding-left: 20px;">
                    <li>此链接将在 <strong>{expire_minutes} 分钟</strong>后失效</li>
                    <li>如果您没有请求重置密码，请忽略此邮件</li>
                    <li>请勿将此链接分享给他人</li>
                </ul>
            </div>
        </div>
        <div class="footer">
            <p>© 2025 WeMatch. All rights reserved.</p>
            <p>这是系统自动发送的邮件，请勿直接回覆。</p>
        </div>
    </div>
</body>
</html>
        """

        # 纯文字版本
        text_content = f"""
Hi {username},

我们收到了您的密码重置请求。

请复制以下链接到浏览器重置密码：
{reset_url}

⚠️ 安全提醒：
- 此链接将在 {expire_minutes} 分钟后失效
- 如果您没有请求重置密码，请忽略此邮件
- 请勿将此链接分享给他人

© 2025 WeMatch
这是系统自动发送的邮件，请勿直接回覆。
        """

        return await EmailService.send_email(
            to_email=to_email,
            subject="🔐 WeMatch - 密码重置请求",
            html_content=html_content,
            text_content=text_content,
        )

    @staticmethod
    async def send_verification_email(to_email: str, username: str, verification_code: str) -> bool:
        """
        发送 Email 验证邮件

        Args:
            to_email: 收件人 Email
            username: 用户名称
            verification_code: 6 位数验证码

        Returns:
            bool: 是否成功发送
        """
        html_content = f"""  # noqa: E501
<!DOCTYPE html>
<html lang="zh-TW">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 0; background-color: #f5f5f5; }}
        .container {{ max-width: 600px; margin: 20px auto; padding: 0; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px 30px; text-align: center; border-radius: 12px 12px 0 0; }}
        .header h1 {{ margin: 0; font-size: 28px; }}
        .content {{ background: white; padding: 40px 30px; border-radius: 0 0 12px 12px; box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1); }}
        .code {{ font-size: 36px; font-weight: bold; letter-spacing: 8px; text-align: center; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; background-clip: text; padding: 24px; margin: 24px 0; border: 2px dashed #667eea; border-radius: 12px; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 20px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>✉️ Email 验证</h1>
        </div>
        <div class="content">
            <p>Hi <strong>{username}</strong>,</p>
            <p>欢迎加入 WeMatch！请使用以下验证码完成注册：</p>
            <div class="code">{verification_code}</div>
            <p><strong>⚠️ 注意：</strong></p>
            <ul style="margin: 8px 0; padding-left: 20px;">
                <li>此验证码将在 <strong>10 分钟</strong>后失效</li>
                <li>请勿将验证码分享给他人</li>
            </ul>
        </div>
        <div class="footer">
            <p>© 2025 WeMatch. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
        """

        text_content = f"""
Hi {username},

欢迎加入 WeMatch！

您的验证码是：{verification_code}

⚠️ 此验证码将在 10 分钟后失效，请勿分享给他人。

© 2025 WeMatch
        """

        return await EmailService.send_email(
            to_email=to_email,
            subject="✉️ WeMatch - Email 验证码",
            html_content=html_content,
            text_content=text_content,
        )

    @staticmethod
    async def send_password_changed_email(to_email: str, username: str) -> bool:
        """
        发送密码变更通知邮件

        Args:
            to_email: 收件人 Email
            username: 用户名称

        Returns:
            bool: 是否成功发送
        """
        change_time = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

        html_content = f"""  # noqa: E501
<!DOCTYPE html>
<html lang="zh-TW">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 0; background-color: #f5f5f5; }}
        .container {{ max-width: 600px; margin: 20px auto; padding: 0; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px 30px; text-align: center; border-radius: 12px 12px 0 0; }}
        .header h1 {{ margin: 0; font-size: 28px; font-weight: 600; }}
        .content {{ background: white; padding: 40px 30px; border-radius: 0 0 12px 12px; box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1); }}
        .info-box {{ background: #e8f5e9; border-left: 4px solid #4caf50; padding: 16px; margin: 24px 0; border-radius: 0 8px 8px 0; }}
        .warning {{ background: #fff3cd; border-left: 4px solid #ffc107; padding: 16px; margin: 24px 0; border-radius: 0 8px 8px 0; }}
        .warning strong {{ color: #856404; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 20px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔒 密码已变更</h1>
        </div>
        <div class="content">
            <p>Hi <strong>{username}</strong>,</p>
            <p>您的 WeMatch 帐号密码已成功变更。</p>

            <div class="info-box">
                <p><strong>✅ 变更资讯：</strong></p>
                <p>变更时间：{change_time}</p>
            </div>

            <div class="warning">
                <p><strong>⚠️ 安全提醒：</strong></p>
                <p>如果这不是您本人的操作，请立即：</p>
                <ul style="margin: 8px 0; padding-left: 20px;">
                    <li>使用「忘记密码」功能重置密码</li>
                    <li>联系客服寻求协助</li>
                </ul>
            </div>
        </div>
        <div class="footer">
            <p>© 2025 WeMatch. All rights reserved.</p>
            <p>这是系统自动发送的邮件，请勿直接回覆。</p>
        </div>
    </div>
</body>
</html>
        """

        text_content = f"""
Hi {username},

您的 WeMatch 帐号密码已成功变更。

变更时间：{change_time}

⚠️ 安全提醒：
如果这不是您本人的操作，请立即：
- 使用「忘记密码」功能重置密码
- 联系客服寻求协助

© 2025 WeMatch
这是系统自动发送的邮件，请勿直接回覆。
        """

        return await EmailService.send_email(
            to_email=to_email,
            subject="🔒 WeMatch - 密码变更通知",
            html_content=html_content,
            text_content=text_content,
        )

    @staticmethod
    async def send_account_deleted_email(
        to_email: str, username: str, restore_deadline: datetime
    ) -> bool:
        """
        发送帐号删除通知邮件（30 天宽限期说明）

        Args:
            to_email: 收件人 Email
            username: 用户名称
            restore_deadline: 复原期限（此时间后永久删除）

        Returns:
            bool: 是否成功发送
        """
        deadline_str = restore_deadline.strftime("%Y-%m-%d %H:%M:%S")

        html_content = f"""  # noqa: E501
<!DOCTYPE html>
<html lang="zh-TW">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 0; background-color: #f5f5f5; }}
        .container {{ max-width: 600px; margin: 20px auto; padding: 0; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px 30px; text-align: center; border-radius: 12px 12px 0 0; }}
        .header h1 {{ margin: 0; font-size: 28px; font-weight: 600; }}
        .content {{ background: white; padding: 40px 30px; border-radius: 0 0 12px 12px; box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1); }}
        .info-box {{ background: #e8f5e9; border-left: 4px solid #4caf50; padding: 16px; margin: 24px 0; border-radius: 0 8px 8px 0; }}
        .warning {{ background: #fff3cd; border-left: 4px solid #ffc107; padding: 16px; margin: 24px 0; border-radius: 0 8px 8px 0; }}
        .warning strong {{ color: #856404; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 20px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>👋 帐号删除确认</h1>
        </div>
        <div class="content">
            <p>Hi <strong>{username}</strong>,</p>
            <p>我们已收到您的帐号删除请求，帐号已停用并进入 30 天宽限期。</p>

            <div class="warning">
                <p><strong>⚠️ 重要资讯：</strong></p>
                <ul style="margin: 8px 0; padding-left: 20px;">
                    <li>您的帐号将于 <strong>{deadline_str}</strong> 后永久删除</li>
                    <li>届时所有个人资料、配对与聊天记录将无法恢复</li>
                </ul>
            </div>

            <div class="info-box">
                <p><strong>💡 改变心意了吗？</strong></p>
                <p>在期限前重新登入 WeMatch，帐号即会自动复原。</p>
            </div>

            <p>感谢您曾使用 WeMatch，期待未来再相见。</p>
        </div>
        <div class="footer">
            <p>© 2025 WeMatch. All rights reserved.</p>
            <p>这是系统自动发送的邮件，请勿直接回覆。</p>
        </div>
    </div>
</body>
</html>
        """

        text_content = f"""
Hi {username},

我们已收到您的帐号删除请求，帐号已停用并进入 30 天宽限期。

⚠️ 重要资讯：
- 您的帐号将于 {deadline_str} 后永久删除
- 届时所有个人资料、配对与聊天记录将无法恢复

💡 改变心意了吗？
在期限前重新登入 WeMatch，帐号即会自动复原。

感谢您曾使用 WeMatch，期待未来再相见。

© 2025 WeMatch
这是系统自动发送的邮件，请勿直接回覆。
        """

        return await EmailService.send_email(
            to_email=to_email,
            subject="👋 WeMatch - 帐号删除确认",
            html_content=html_content,
            text_content=text_content,
        )
