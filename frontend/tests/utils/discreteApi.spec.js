/**
 * discreteApi 测试
 *
 * 测试速率限制提示（showRateLimitMessage）的讯息内容与节流逻辑
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

// vi.hoisted：让 mock 函数与被提升的 vi.mock 一同初始化
const { warningMock } = vi.hoisted(() => ({ warningMock: vi.fn() }))

// Mock Naive UI discrete API（避免在测试环境挂载真实 DOM）
vi.mock('naive-ui', () => ({
  createDiscreteApi: () => ({ message: { warning: warningMock } })
}))

import { showRateLimitMessage } from '@/utils/discreteApi'

describe('showRateLimitMessage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('带 Retry-After 秒数时，讯息包含等待秒数', () => {
    vi.setSystemTime(10_000)
    showRateLimitMessage('5')

    expect(warningMock).toHaveBeenCalledTimes(1)
    expect(warningMock.mock.calls[0][0]).toContain('5 秒')
  })

  it('未带秒数时，显示「请稍后再试」', () => {
    vi.setSystemTime(20_000)
    showRateLimitMessage()

    expect(warningMock).toHaveBeenCalledTimes(1)
    expect(warningMock.mock.calls[0][0]).toContain('请稍后再试')
  })

  it('3 秒内重复触发只显示一次（节流，避免并发请求洗版）', () => {
    vi.setSystemTime(30_000)
    showRateLimitMessage('3')
    showRateLimitMessage('3')
    showRateLimitMessage('3')

    expect(warningMock).toHaveBeenCalledTimes(1)

    // 超过节流窗口后可再次显示
    vi.setSystemTime(34_000)
    showRateLimitMessage('3')
    expect(warningMock).toHaveBeenCalledTimes(2)
  })
})
