/**
 * 用户状态管理 (Pinia Store)
 *
 * Token 存储安全策略：
 * 1. Access Token：HttpOnly Cookie（优先）+ localStorage（回退，
 *    供 WebSocket 首讯息认证与 Bearer 模式使用，效期仅 30 分钟）
 * 2. Refresh Token：仅存于后端设置的 HttpOnly Cookie，前端不持久化，
 *    避免 XSS 窃取 30 天长效凭证
 *
 * 认证流程：
 * - 登入/注册：后端设置 HttpOnly Cookie，同时返回 Access Token 给前端存储
 * - 请求：前端自动带 Cookie + CSRF Token，或回退到 Bearer Token
 * - 刷新：以 Cookie 中的 refresh token 呼叫 /auth/refresh（见 api/client.js）
 * - 登出：呼叫后端 API 使 Token 失效 + 清除 Cookie + 清除 localStorage
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { authAPI } from '@/api/auth'
import { logger } from '@/utils/logger'
import { decodeJwtPayload, isJwtExpired } from '@/utils/jwt'

export const useUserStore = defineStore('user', () => {
  // 迁移清理：旧版本曾将 refresh token 镜射到 localStorage，现已改为仅存 HttpOnly Cookie
  localStorage.removeItem('refresh_token')

  // 状态
  const user = ref(null)
  const accessToken = ref(localStorage.getItem('access_token') || null)
  const isLoading = ref(false)
  const error = ref(null)

  // 登入限制状态
  const loginLimitInfo = ref({
    remainingAttempts: null,
    lockoutSeconds: 0,
    isLocked: false
  })

  // 本次登入是否触发帐号复原（取消删除程序）
  const accountRestored = ref(false)

  /**
   * 检查 JWT Token 是否已过期
   * @returns {boolean} true 表示已过期或无法解析
   */
  const isTokenExpired = () => isJwtExpired(accessToken.value)

  // 计算属性
  const isAuthenticated = computed(() => !!accessToken.value && !isTokenExpired())
  const userEmail = computed(() => user.value?.email || null)
  const isAdmin = computed(() => user.value?.is_admin === true)

  /**
   * 储存 Access Token 到 localStorage 和状态
   *
   * Refresh Token 不经前端持久化，仅存于后端设置的 HttpOnly Cookie。
   */
  const saveTokens = (tokens) => {
    accessToken.value = tokens.access_token

    localStorage.setItem('access_token', tokens.access_token)
  }

  /**
   * 清除 Token
   */
  const clearTokens = () => {
    accessToken.value = null
    user.value = null

    localStorage.removeItem('access_token')
  }

  /**
   * 用户注册
   * @param {Object} registerData - 注册资料
   * @returns {Promise<boolean>} 是否成功
   */
  const register = async (registerData) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await authAPI.register(registerData)
      saveTokens(response)

      // 从 Token 初始化用户资讯（包含 user.id）
      initializeFromToken()

      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '注册失败'
      logger.error('注册错误:', err)
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 用户登入
   * @param {Object} credentials - 登入凭证
   * @returns {Promise<boolean>} 是否成功
   */
  const login = async (credentials) => {
    isLoading.value = true
    error.value = null
    // 重置登入限制状态
    loginLimitInfo.value = { remainingAttempts: null, lockoutSeconds: 0, isLocked: false }

    try {
      const result = await authAPI.login(credentials)

      if (result.success) {
        saveTokens(result.data)
        accountRestored.value = !!result.data.account_restored
        // 从 Token 初始化用户资讯（包含 user.id）
        initializeFromToken()
        return true
      } else {
        // 登入失败，更新限制状态
        error.value = result.error
        loginLimitInfo.value = {
          remainingAttempts: result.remainingAttempts,
          lockoutSeconds: result.lockoutSeconds,
          isLocked: result.isLocked
        }
        return false
      }
    } catch (err) {
      error.value = '登入失败'
      logger.error('登入错误:', err)
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 重置登入限制状态
   */
  const resetLoginLimitInfo = () => {
    loginLimitInfo.value = {
      remainingAttempts: null,
      lockoutSeconds: 0,
      isLocked: false
    }
  }

  /**
   * 用户登出
   *
   * 完整登出流程：
   * 1. 呼叫后端 API 使 Token 失效（加入黑名单）
   * 2. 后端清除 HttpOnly Cookie
   * 3. 前端清除 localStorage（向后兼容）
   *
   * @returns {Promise<boolean>} 是否成功
   */
  const logout = async () => {
    try {
      // 呼叫后端登出 API（会清除 Cookie 并使 Token 失效）
      await authAPI.logout()
      logger.info('登出成功，Token 已失效')
    } catch (err) {
      // 即使 API 失败也要清除本地状态（例如网路错误）
      logger.warn('登出 API 失败，仍清除本地状态:', err.message)
    } finally {
      // 无论如何都清除本地状态
      clearTokens()
    }
  }

  /**
   * 删除帐号（软删除 + 30 天宽限期）
   *
   * 后端已使所有 Token 失效并清除 Cookie，
   * 因此不呼叫 logout API（会 401），只清除本地状态。
   *
   * @param {string} password - 当前密码（验证本人身分）
   * @returns {Promise<boolean>} 是否成功
   */
  const deleteAccount = async (password) => {
    isLoading.value = true
    error.value = null

    try {
      await authAPI.deleteAccount({ password })
      clearTokens()
      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '删除帐号失败'
      logger.error('删除帐号错误:', err)
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 验证 Email
   * @param {string} verificationCode - 验证码
   * @returns {Promise<boolean>} 是否成功
   */
  const verifyEmail = async (verificationCode) => {
    if (!user.value?.email) {
      error.value = '找不到用户 Email'
      return false
    }

    isLoading.value = true
    error.value = null

    try {
      await authAPI.verifyEmail({
        email: user.value.email,
        verification_code: verificationCode
      })

      // 更新用户状态
      if (user.value) {
        user.value.email_verified = true
      }

      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '验证失败'
      logger.error('验证错误:', err)
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 重新发送验证码
   * @returns {Promise<boolean>} 是否成功
   */
  const resendVerification = async () => {
    if (!user.value?.email) {
      error.value = '找不到用户 Email'
      return false
    }

    isLoading.value = true
    error.value = null

    try {
      await authAPI.resendVerification(user.value.email)
      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '重新发送失败'
      logger.error('重新发送错误:', err)
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 清除错误讯息
   */
  const clearError = () => {
    error.value = null
  }

  /**
   * 从 JWT Token 解析用户资料并初始化
   * is_admin 直接从 token 解析，更安全（无法被用户伪造）
   */
  const initializeFromToken = () => {
    if (!accessToken.value) {
      return
    }

    // 解析 JWT token (格式: header.payload.signature)
    const decodedPayload = decodeJwtPayload(accessToken.value)
    if (!decodedPayload) {
      logger.error('Failed to decode token')
      // Token 无效，清除
      clearTokens()
      return
    }

    // 从 token 提取用户资讯（包含 is_admin）
    if (decodedPayload.sub) {
      user.value = {
        id: decodedPayload.sub,
        email: decodedPayload.email || null,
        email_verified: decodedPayload.email_verified || false,
        is_admin: decodedPayload.is_admin || false
      }
    }
  }

  /**
   * 监听 Token 刷新事件
   *
   * 当 client.js 自动刷新 Token 成功后，会触发 'token-refreshed' 事件，
   * 这里监听并更新 Pinia Store 状态，确保前端状态与实际 Token 同步。
   *
   * 解决问题：Token 刷新后 Pinia Store 不同步
   */
  if (typeof window !== 'undefined') {
    window.addEventListener('token-refreshed', (event) => {
      const { access_token } = event.detail
      if (access_token) {
        saveTokens({ access_token })
        initializeFromToken()
        logger.debug('Token refreshed, store updated')
      }
    })

    // 监听 Session 过期事件
    // 当 client.js 的 Token 刷新失败时触发，清除前端认证状态
    // 确保 router guard 不会因 isAuthenticated=true 挡住跳转到 login 页
    window.addEventListener('session-expired', () => {
      clearTokens()
      logger.debug('Session expired, store cleared')
    })
  }

  return {
    // 状态
    user,
    accessToken,
    isLoading,
    error,
    loginLimitInfo,
    accountRestored,
    // 计算属性
    isAuthenticated,
    userEmail,
    isAdmin,
    // 方法
    register,
    login,
    logout,
    deleteAccount,
    verifyEmail,
    resendVerification,
    clearError,
    saveTokens,
    clearTokens,
    initializeFromToken,
    resetLoginLimitInfo
  }
})
