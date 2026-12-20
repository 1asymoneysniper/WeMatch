/**
 * 通用工具函数
 */

/**
 * 防抖函数 - 延迟执行，重复调用会重置计时器
 * 适用于：搜寻输入、表单验证
 *
 * @param {Function} fn - 要执行的函数
 * @param {number} delay - 延迟时间（毫秒）
 * @returns {Function} 防抖后的函数
 */
export function debounce(fn, delay = 300) {
  let timeoutId = null

  const debouncedFn = function (...args) {
    if (timeoutId) {
      clearTimeout(timeoutId)
    }

    timeoutId = setTimeout(() => {
      fn.apply(this, args)
      timeoutId = null
    }, delay)
  }

  // 提供取消方法
  debouncedFn.cancel = function () {
    if (timeoutId) {
      clearTimeout(timeoutId)
      timeoutId = null
    }
  }

  return debouncedFn
}

/**
 * 节流函数 - 固定时间内只执行一次
 * 适用于：按钮点击、滚动事件
 *
 * @param {Function} fn - 要执行的函数
 * @param {number} limit - 时间间隔（毫秒）
 * @returns {Function} 节流后的函数
 */
export function throttle(fn, limit = 300) {
  let inThrottle = false

  return function (...args) {
    if (!inThrottle) {
      fn.apply(this, args)
      inThrottle = true
      setTimeout(() => {
        inThrottle = false
      }, limit)
    }
  }
}

/**
 * 防止重复点击的装饰器
 * 适用于：API 请求按钮
 *
 * @param {Function} fn - 异步函数
 * @returns {Function} 包装后的函数
 */
export function preventDoubleClick(fn) {
  let isProcessing = false

  return async function (...args) {
    if (isProcessing) {
      return
    }

    isProcessing = true
    try {
      return await fn.apply(this, args)
    } finally {
      isProcessing = false
    }
  }
}

/**
 * 带状态的防重复点击 composable
 * 适用于：需要显示 loading 状态的按钮
 *
 * @returns {Object} { isLoading, execute }
 */
export function useAsyncAction() {
  let isLoading = false

  const execute = async (fn) => {
    if (isLoading) {
      return
    }

    isLoading = true
    try {
      return await fn()
    } finally {
      isLoading = false
    }
  }

  return { isLoading, execute }
}
