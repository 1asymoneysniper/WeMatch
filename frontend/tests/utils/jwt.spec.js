/**
 * JWT 工具测试
 */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { base64UrlDecode, decodeJwtPayload, isJwtExpired } from '@/utils/jwt'

const base64Url = (obj) =>
  btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

const makeToken = (payload) => `header.${base64Url(payload)}.signature`

describe('jwt utils', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  describe('base64UrlDecode', () => {
    it('应能解码未补 padding 的 base64url 字串', () => {
      // "ab" 的 base64 为 "YWI="，base64url 会去掉 "="
      expect(base64UrlDecode('YWI')).toBe('ab')
    })

    it('应把 - 与 _ 还原为 + 与 /', () => {
      const raw = String.fromCharCode(0xfb, 0xff)
      const standard = btoa(raw) // "+/8="
      const url = standard.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
      expect(base64UrlDecode(url)).toBe(raw)
    })
  })

  describe('decodeJwtPayload', () => {
    it('应解析出 payload 物件', () => {
      const token = makeToken({ sub: 'user-1', exp: 123 })
      expect(decodeJwtPayload(token)).toEqual({ sub: 'user-1', exp: 123 })
    })

    it('非字串、片段数不对或 payload 非 JSON 时回传 null', () => {
      expect(decodeJwtPayload(null)).toBeNull()
      expect(decodeJwtPayload(undefined)).toBeNull()
      expect(decodeJwtPayload('only.two')).toBeNull()
      expect(decodeJwtPayload('a.!!!.c')).toBeNull()
      expect(decodeJwtPayload(`a.${btoa('not json')}.c`)).toBeNull()
    })
  })

  describe('isJwtExpired', () => {
    const nowSec = 1_700_000_000

    it('exp 在未来时为未过期', () => {
      vi.useFakeTimers()
      vi.setSystemTime(nowSec * 1000)
      expect(isJwtExpired(makeToken({ exp: nowSec + 60 }))).toBe(false)
    })

    it('exp 已过或刚好等于现在时为已过期', () => {
      vi.useFakeTimers()
      vi.setSystemTime(nowSec * 1000)
      expect(isJwtExpired(makeToken({ exp: nowSec - 1 }))).toBe(true)
      expect(isJwtExpired(makeToken({ exp: nowSec }))).toBe(true)
    })

    it('leewaySeconds 会把即将过期的 token 提前视为过期', () => {
      vi.useFakeTimers()
      vi.setSystemTime(nowSec * 1000)
      const token = makeToken({ exp: nowSec + 20 })
      expect(isJwtExpired(token)).toBe(false)
      expect(isJwtExpired(token, 30)).toBe(true)
    })

    it('没有 exp 栏位视为未过期；无法解析或没有 token 视为已过期', () => {
      expect(isJwtExpired(makeToken({ sub: 'x' }))).toBe(false)
      expect(isJwtExpired('garbage')).toBe(true)
      expect(isJwtExpired(null)).toBe(true)
    })
  })
})
