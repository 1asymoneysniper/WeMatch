/**
 * 认证相关 API
 */
import apiClient from './client'

export const authAPI = {
  /**
   * 用户注册
   * @param {Object} data - 注册资料
   * @param {string} data.email - Email
   * @param {string} data.password - 密码
   * @param {string} data.date_of_birth - 出生日期 (YYYY-MM-DD)
   * @returns {Promise} 包含 access_token 和 refresh_token
   */
  async register(data) {
    const response = await apiClient.post('/auth/register', data)
    return response.data
  },

  /**
   * 用户登入
   * @param {Object} credentials - 登入凭证
   * @param {string} credentials.email - Email
   * @param {string} credentials.password - 密码
   * @returns {Promise} 包含 success 状态、data 或错误资讯（含登入限制资讯）
   */
  async login(credentials) {
    try {
      const response = await apiClient.post('/auth/login', credentials)
      return { success: true, data: response.data }
    } catch (err) {
      // 解析登入限制相关的 headers
      const headers = err.response?.headers || {}
      const remainingAttempts = parseInt(headers['x-ratelimit-remaining'], 10)
      const lockoutSeconds = parseInt(headers['x-lockout-seconds'], 10)

      return {
        success: false,
        error: err.response?.data?.detail || '登入失败',
        remainingAttempts: isNaN(remainingAttempts) ? null : remainingAttempts,
        lockoutSeconds: isNaN(lockoutSeconds) ? 0 : lockoutSeconds,
        isLocked: err.response?.status === 429
      }
    }
  },

  /**
   * 验证 Email
   * @param {Object} data - 验证资料
   * @param {string} data.email - Email
   * @param {string} data.verification_code - 验证码
   * @returns {Promise}
   */
  async verifyEmail(data) {
    const response = await apiClient.post('/auth/verify-email', data)
    return response.data
  },

  /**
   * 重新发送验证码
   * @param {string} email - Email
   * @returns {Promise}
   */
  async resendVerification(email) {
    const response = await apiClient.post('/auth/resend-verification', null, {
      params: { email }
    })
    return response.data
  },

  /**
   * 修改密码（已登入用户）
   * @param {Object} data - 密码资料
   * @param {string} data.current_password - 当前密码
   * @param {string} data.new_password - 新密码
   * @returns {Promise} 包含 message 和 tokens_invalidated
   */
  async changePassword(data) {
    const response = await apiClient.post('/auth/change-password', data)
    return response.data
  },

  /**
   * 用户登出
   *
   * - 将 Access Token 和 Refresh Token 加入黑名单
   * - 清除所有认证 Cookie
   * @returns {Promise} 包含 message、user_id、tokens_invalidated
   */
  async logout() {
    const response = await apiClient.post('/auth/logout')
    return response.data
  },

  /**
   * 删除帐号（软删除 + 30 天宽限期）
   * @param {Object} data - 验证资料
   * @param {string} data.password - 当前密码
   * @returns {Promise} 包含 message、deleted_at、restore_deadline
   */
  async deleteAccount(data) {
    const response = await apiClient.post('/auth/delete-account', data)
    return response.data
  }
}
