/**
 * JWT 工具
 *
 * 仅做前端的「可读性」解析（不验证签章），用于：
 * - 从 access token 取出 sub / email / is_admin 等资讯
 * - 在送出请求或建立 WebSocket 前，预先判断 token 是否已过期
 */

/**
 * Base64URL 解码
 * @param {string} str - Base64URL 编码的字串
 * @returns {string} 解码后的字串
 */
export const base64UrlDecode = (str) => {
  let base64 = str.replace(/-/g, '+').replace(/_/g, '/')
  const pad = base64.length % 4
  if (pad) {
    base64 += '='.repeat(4 - pad)
  }
  return atob(base64)
}

/**
 * 解析 JWT payload
 * @param {string|null|undefined} token - JWT 字串
 * @returns {object|null} payload 物件；格式错误时回传 null
 */
export const decodeJwtPayload = (token) => {
  if (typeof token !== 'string') return null
  const parts = token.split('.')
  if (parts.length !== 3) return null
  try {
    return JSON.parse(base64UrlDecode(parts[1]))
  } catch {
    return null
  }
}

/**
 * 判断 JWT 是否已过期（或即将过期）
 *
 * @param {string|null|undefined} token - JWT 字串
 * @param {number} leewaySeconds - 提前视为过期的秒数（预设 0）。
 *   建立 WebSocket 等「拿到 token 后还要一段时间才送到伺服器」的情境可给一点缓冲。
 * @returns {boolean} true 表示已过期、无法解析或没有 token；payload 没有 exp 栏位则视为未过期
 */
export const isJwtExpired = (token, leewaySeconds = 0) => {
  const payload = decodeJwtPayload(token)
  if (!payload) return true
  if (!payload.exp) return false
  return Date.now() >= (payload.exp - leewaySeconds) * 1000
}
