"""通用工具函数"""


def mask_email(email: str) -> str:
    """
    Email 脱敏处理，保护用户隐私

    示例:
    - user@example.com -> us***r@example.com
    - abc@test.com -> a***@test.com
    - longname@domain.com -> lo***e@domain.com

    Args:
        email: 原始 email 地址

    Returns:
        脱敏后的 email 地址
    """
    if not email or "@" not in email:
        return "***@***"

    local, domain = email.split("@", 1)

    # 短的只保留第一个字符；其余保留前两个和最后一个字符，中间替换为 ***
    masked_local = local[:1] + "***" if len(local) <= 3 else local[:2] + "***" + local[-1]

    return f"{masked_local}@{domain}"
