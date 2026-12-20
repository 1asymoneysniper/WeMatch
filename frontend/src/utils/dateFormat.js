/**
 * 安全的日期格式化函数
 * 处理无效日期字符串和负数时间差
 *
 * @param {string} dateString - ISO 8601 日期字符串
 * @returns {string} 格式化后的日期字符串
 */
export function safeFormatDate(dateString) {
  // 1. 验证输入
  if (!dateString || typeof dateString !== 'string') {
    return ''
  }

  const date = new Date(dateString)

  // 2. 验证日期有效性
  if (isNaN(date.getTime())) {
    return ''
  }

  const now = new Date()
  const diffInMs = Math.max(0, now - date) // 避免负数 (服务器时间比客户端快的情况)
  const diffMins = Math.floor(diffInMs / (1000 * 60))
  const diffHours = Math.floor(diffInMs / (1000 * 60 * 60))
  const diffDays = Math.floor(diffInMs / (1000 * 60 * 60 * 24))

  if (diffMins < 1) return '刚刚'
  if (diffMins < 60) return `${diffMins} 分钟前`
  if (diffHours < 24) return `${diffHours} 小时前`
  if (diffDays < 7) return `${diffDays} 天前`

  // 超过 7 天显示完整日期
  return date.toLocaleDateString('zh-TW', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  })
}

/**
 * 格式化配对日期 (扩展版本，用于 Matches.vue)
 *
 * @param {string} dateString - ISO 8601 日期字符串
 * @returns {string} 格式化后的日期字符串
 */
export function formatMatchDate(dateString) {
  // 验证输入
  if (!dateString || typeof dateString !== 'string') {
    return ''
  }

  const date = new Date(dateString)

  // 验证日期有效性
  if (isNaN(date.getTime())) {
    return ''
  }

  const now = new Date()
  const diffInMs = Math.max(0, now - date)
  const diffInDays = Math.floor(diffInMs / (1000 * 60 * 60 * 24))

  if (diffInDays === 0) {
    return '今天'
  } else if (diffInDays === 1) {
    return '昨天'
  } else if (diffInDays < 7) {
    return `${diffInDays} 天前`
  } else if (diffInDays < 30) {
    const weeks = Math.floor(diffInDays / 7)
    return `${weeks} 周前`
  } else {
    return date.toLocaleDateString('zh-TW', {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    })
  }
}
