/**
 * API 客户端配置
 *
 * 支援双模式认证：
 * 1. HttpOnly Cookie + CSRF Token（优先）- Web 前端使用，防止 XSS
 * 2. Bearer Token（回退）- 向后兼容，API 客户端 / 移动端使用
 */
import axios from 'axios'
import { showSessionExpiredMessage, showRateLimitMessage } from '@/utils/discreteApi'
import { API_BASE_URL } from '@/config'

/**
 * 从 Cookie 中获取指定的值
 * @param {string} name - Cookie 名称
 * @returns {string|null} Cookie 值
 */
function getCookie(name) {
  const value = `; ${document.cookie}`
  const parts = value.split(`; ${name}=`)
  if (parts.length === 2) return parts.pop().split(';').shift()
  return null
}

/**
 * Token 刷新 Mutex
 *
 * 防止多个请求同时刷新 Token 导致 Race Condition：
 * - 当多个请求同时收到 401 时，只有第一个会执行刷新
 * - 其他请求等待刷新完成后重试
 * - 避免 Token Rotation 机制导致旧 Token 被 blacklist 后第二个刷新失败
 *
 * 修复：commit 598c2d0 之后发现的 Race Condition bug
 */
let refreshPromise = null
let isRedirectingToLogin = false

/**
 * 重置登入跳转旗标
 * 在 Login 页面挂载时呼叫，确保旗标不会永久卡在 true
 */
export function resetRedirectFlag() {
  isRedirectingToLogin = false
}

/**
 * 以 HttpOnly Cookie 中的 refresh token 静默刷新 Access Token
 *
 * Mutex：多处同时呼叫（多个 401 请求、router guard）只会发出一次刷新请求，
 * 避免 Token Rotation 机制导致旧 Token 被 blacklist 后第二次刷新失败。
 *
 * 成功时更新 localStorage 并透过 'token-refreshed' 事件同步 Pinia Store。
 *
 * @returns {Promise} /auth/refresh 的 axios 回应
 */
export function refreshAuthToken() {
  if (!refreshPromise) {
    refreshPromise = axios
      .post(
        '/api/auth/refresh',
        {},
        {
          withCredentials: true
        }
      )
      .then((response) => {
        // 刷新成功后，Cookie 已自动更新
        // Access Token 也存到 localStorage（供 WebSocket 认证与 Bearer 回退）
        // Refresh Token 仅存于 HttpOnly Cookie，不写入 localStorage
        if (response.data.access_token) {
          localStorage.setItem('access_token', response.data.access_token)
        }

        // 通知 Pinia Store 更新状态（避免循环依赖，使用 CustomEvent）
        window.dispatchEvent(
          new CustomEvent('token-refreshed', {
            detail: {
              access_token: response.data.access_token
            }
          })
        )

        return response
      })
      .finally(() => {
        // 刷新完成后清除 Promise，允许下次刷新
        refreshPromise = null
      })
  }
  return refreshPromise
}

/**
 * 处理 Session 过期（refresh token 也失效）
 *
 * 显示提示、通知 Pinia Store 清除认证状态、导向登入页。
 * 以旗标确保多个请求同时失败时只跳转一次。
 * 供 axios 拦截器与 WebSocket Store（连线前刷新 token 失败）共用。
 *
 * @returns {Promise<void>}
 */
export async function handleSessionExpired() {
  if (isRedirectingToLogin) return
  isRedirectingToLogin = true

  await showSessionExpiredMessage()
  // 通知 Pinia Store 清除认证状态（避免循环依赖，使用 CustomEvent）
  // 必须在 router.push 之前，否则 router guard 会因 isAuthenticated=true 挡住跳转
  window.dispatchEvent(new CustomEvent('session-expired'))
  // 使用 dynamic import 避免与 router → stores → client 的循环依赖
  const { default: router } = await import('@/router')
  router.push('/login')
}

// 建立 axios 实例
const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  withCredentials: true, // 允许 Cookie 跨域传送
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器：自动注入 Token
apiClient.interceptors.request.use(
  (config) => {
    // 1. 优先注入 CSRF Token（Cookie 认证模式）
    const csrfToken = getCookie('csrf_token')
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken
    }

    // 2. 如果没有 CSRF Token（Cookie 模式未启用），回退到 Bearer Token
    //    这提供向后兼容，支援开发过渡期
    const accessToken = localStorage.getItem('access_token')
    if (!csrfToken && accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`
    }

    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 回应拦截器：处理错误和 Token 刷新
apiClient.interceptors.response.use(
  (response) => {
    return response
  },
  async (error) => {
    const originalRequest = error.config

    // 登入相关 API 不需要 Token 刷新（这些 API 本身就是获取 Token 的）
    const authEndpoints = ['/auth/login', '/auth/register', '/auth/admin-login']
    const isAuthEndpoint = authEndpoints.some((endpoint) => originalRequest.url?.includes(endpoint))

    // 429 速率限制：全域显示提示
    // 认证端点（登入/注册）的 429 交由元件自行处理（如登入锁定提示），避免重复提示
    if (error.response?.status === 429 && !isAuthEndpoint) {
      showRateLimitMessage(error.response.headers['retry-after'])
      return Promise.reject(error)
    }

    // 如果是 401 且还没重试过，且不是登入相关 API，尝试刷新 Token
    if (error.response?.status === 401 && !originalRequest._retry && !isAuthEndpoint) {
      originalRequest._retry = true

      try {
        await refreshAuthToken()

        // 重新发送原本的请求
        return apiClient(originalRequest)
      } catch (refreshError) {
        // 只有后端明确拒绝 refresh（401）才视为 Session 过期；
        // 网路错误或 5xx 属瞬断，保留登入状态，让原请求以错误回报即可
        if (refreshError.response?.status === 401) {
          // 只有第一个失败的请求显示提示并跳转
          // 避免多个请求同时跳转造成多次提示
          await handleSessionExpired()
        }

        return Promise.reject(refreshError)
      }
    }

    return Promise.reject(error)
  }
)

export default apiClient
