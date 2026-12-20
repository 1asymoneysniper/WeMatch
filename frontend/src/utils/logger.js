/**
 * 条件化日志工具
 *
 * 生产环境自动禁用 debug/log 输出，仅保留 error/warn
 * 避免敏感信息泄露到浏览器控制台
 */

const isDev = import.meta.env.DEV || import.meta.env.MODE === 'development'

/**
 * Logger 实例
 * 用法与 console 相同，但会根据环境条件化输出
 *
 * @example
 * import { logger } from '@/utils/logger'
 * logger.log('一般讯息')      // 仅开发环境输出
 * logger.debug('调试讯息')    // 仅开发环境输出
 * logger.warn('警告讯息')     // 所有环境输出
 * logger.error('错误讯息')    // 所有环境输出
 */
export const logger = {
  /**
   * 一般日志（仅开发环境）
   */
  log: (...args) => {
    if (isDev) {
      console.log(...args)
    }
  },

  /**
   * 调试日志（仅开发环境）
   */
  debug: (...args) => {
    if (isDev) {
      console.debug(...args)
    }
  },

  /**
   * 信息日志（仅开发环境）
   */
  info: (...args) => {
    if (isDev) {
      console.info(...args)
    }
  },

  /**
   * 警告日志（所有环境，但不含敏感数据）
   */
  warn: (...args) => {
    console.warn(...args)
  },

  /**
   * 错误日志（所有环境，但不含敏感数据）
   */
  error: (...args) => {
    console.error(...args)
  },

  /**
   * 群组日志（仅开发环境）
   */
  group: (...args) => {
    if (isDev) {
      console.group(...args)
    }
  },

  /**
   * 结束群组（仅开发环境）
   */
  groupEnd: () => {
    if (isDev) {
      console.groupEnd()
    }
  },

  /**
   * 表格日志（仅开发环境）
   */
  table: (...args) => {
    if (isDev) {
      console.table(...args)
    }
  }
}

export default logger
