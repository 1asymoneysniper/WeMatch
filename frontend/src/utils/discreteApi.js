/**
 * Naive UI Discrete API
 * 用于在 Vue 组件外（如 axios 拦截器）显示 UI 提示
 */
import { createDiscreteApi } from 'naive-ui'

const { message } = createDiscreteApi(['message'], {
  messageProviderProps: {
    placement: 'top',
    duration: 3000,
    keepAliveOnHover: true
  }
})

/**
 * 显示 Session 过期提示
 * @returns {Promise<void>} 讯息显示完成后 resolve
 */
export const showSessionExpiredMessage = () => {
  return new Promise((resolve) => {
    message.warning('登入已过期，请重新登入', {
      duration: 2000,
      closable: true
    })
    setTimeout(resolve, 2000)
  })
}

// 速率限制提示节流：避免并发请求同时触发 429 时洗版
let lastRateLimitShownAt = 0

/**
 * 显示速率限制提示（后端回传 429 时）
 * @param {string|number} [retryAfterSeconds] - Retry-After header 值（秒）
 */
export const showRateLimitMessage = (retryAfterSeconds) => {
  // 3 秒内仅显示一次
  const now = Date.now()
  if (now - lastRateLimitShownAt < 3000) return
  lastRateLimitShownAt = now

  const seconds = Number(retryAfterSeconds)
  const suffix = seconds > 0 ? `，请 ${seconds} 秒后再试` : '，请稍后再试'
  message.warning(`请求过于频繁${suffix}`, {
    duration: 3000,
    closable: true
  })
}

export { message as discreteMessage }
