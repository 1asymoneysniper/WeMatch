/**
 * 距离显示工具测试
 */
import { describe, it, expect } from 'vitest'
import { formatDistance, isNearby } from '@/utils/distance'

describe('formatDistance', () => {
  it('同一座标（0 公里）显示「附近」，而非 0m', () => {
    // 回归测试：后端曾用 falsy 判断把 0.0 丢成 null，导致距离完全不显示
    expect(formatDistance(0)).toBe('附近')
  })

  it('极近距离模糊化为「附近」', () => {
    expect(formatDistance(0.05)).toBe('附近')
  })

  it('1 公里内以公尺显示', () => {
    expect(formatDistance(0.1)).toBe('100m')
    expect(formatDistance(0.8)).toBe('800m')
  })

  it('10 公里内保留一位小数', () => {
    expect(formatDistance(2.44)).toBe('2.4km')
    expect(formatDistance(9.9)).toBe('9.9km')
  })

  it('10 公里以上取整数', () => {
    expect(formatDistance(10)).toBe('10km')
    expect(formatDistance(133.32)).toBe('133km')
  })

  it('无距离资料时回传空字串', () => {
    expect(formatDistance(null)).toBe('')
    expect(formatDistance(undefined)).toBe('')
  })
})

describe('isNearby', () => {
  it('0 公里算「附近」', () => {
    expect(isNearby(0)).toBe(true)
  })

  it('达到门槛就不算「附近」', () => {
    expect(isNearby(0.1)).toBe(false)
    expect(isNearby(3)).toBe(false)
  })

  it('无距离资料不算「附近」', () => {
    // 没有位置资料 ≠ 就在附近，两者不可混为一谈
    expect(isNearby(null)).toBe(false)
    expect(isNearby(undefined)).toBe(false)
  })
})
