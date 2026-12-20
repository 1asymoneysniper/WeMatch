/**
 * WebSocket Store 测试
 *
 * 重点：闲置超过 access token 效期后重连，必须先刷新 token 再认证，
 * 以及认证被拒、REST 刷新成功等情境下的重连行为。
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useWebSocketStore, ConnectionState } from '@/stores/websocket'
import { useUserStore } from '@/stores/user'
import { refreshAuthToken, handleSessionExpired } from '@/api/client'

vi.mock('@/api/client', () => ({
  refreshAuthToken: vi.fn(),
  handleSessionExpired: vi.fn(() => Promise.resolve())
}))

vi.mock('@/api/auth', () => ({
  authAPI: { logout: vi.fn() }
}))

vi.mock('@/config', () => ({
  getWebSocketUrl: () => 'ws://localhost:8000/api/ws',
  API_BASE_URL: ''
}))

const base64Url = (obj) =>
  btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const makeToken = (payload) => `header.${base64Url(payload)}.signature`

const USER_ID = 'user-1'
const nowSec = () => Math.floor(Date.now() / 1000)
const validToken = () => makeToken({ sub: USER_ID, exp: nowSec() + 1800 })
const expiredToken = () => makeToken({ sub: USER_ID, exp: nowSec() - 60 })

/** 等待 connect() 内部的非同步步骧走到建立 socket */
const waitForSocket = (store) => vi.waitFor(() => expect(store.socket).not.toBeNull())

/** 模拟伺服器端完成认证 */
const completeAuth = (store) => {
  store.socket.onopen()
  store.socket.onmessage({ data: JSON.stringify({ type: 'auth_success' }) })
}

/** 模拟 refreshAuthToken 成功：回传新 token 并像真实实作一样触发 token-refreshed 事件 */
const mockRefreshSuccess = (newToken) => {
  refreshAuthToken.mockImplementation(() => {
    localStorage.setItem('access_token', newToken)
    window.dispatchEvent(new CustomEvent('token-refreshed', { detail: { access_token: newToken } }))
    return Promise.resolve({ data: { access_token: newToken } })
  })
}

const sentAuthToken = (store) => {
  const authCall = store.socket.send.mock.calls.find(([raw]) => JSON.parse(raw).type === 'auth')
  return authCall ? JSON.parse(authCall[0]).token : null
}

describe('WebSocket Store', () => {
  let userStore

  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.getItem.mockReturnValue(null)
    vi.clearAllMocks()
    userStore = useUserStore()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  const loginWith = (token) => {
    userStore.saveTokens({ access_token: token })
    userStore.initializeFromToken()
  }

  describe('connect：连线前的 token 检查', () => {
    it('token 仍有效时不刷新，直接用原 token 认证', async () => {
      const token = validToken()
      loginWith(token)
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      completeAuth(store)
      await connecting

      expect(refreshAuthToken).not.toHaveBeenCalled()
      expect(sentAuthToken(store)).toBe(token)
      expect(store.connectionState).toBe(ConnectionState.CONNECTED)
      expect(store.reconnectAttempts).toBe(0)
    })

    it('token 已过期时先刷新，再用新 token 认证', async () => {
      loginWith(expiredToken())
      const newToken = validToken()
      mockRefreshSuccess(newToken)
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      completeAuth(store)
      await connecting

      expect(refreshAuthToken).toHaveBeenCalledTimes(1)
      expect(sentAuthToken(store)).toBe(newToken)
      expect(store.connectionState).toBe(ConnectionState.CONNECTED)
    })

    it('token 将在 30 秒内过期也视为需要刷新', async () => {
      loginWith(makeToken({ sub: USER_ID, exp: nowSec() + 10 }))
      const newToken = validToken()
      mockRefreshSuccess(newToken)
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      completeAuth(store)
      await connecting

      expect(refreshAuthToken).toHaveBeenCalledTimes(1)
      expect(sentAuthToken(store)).toBe(newToken)
    })

    it('刷新回 401（refresh token 也失效）时走 session 过期流程，不排程重连', async () => {
      vi.useFakeTimers()
      loginWith(expiredToken())
      refreshAuthToken.mockRejectedValue({ response: { status: 401 } })
      const store = useWebSocketStore()

      await expect(store.connect()).rejects.toMatchObject({ response: { status: 401 } })

      expect(handleSessionExpired).toHaveBeenCalledTimes(1)
      expect(store.reconnectAttempts).toBe(0)
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)
      expect(store.socket).toBeNull()
    })

    it('刷新因网路错误失败时排程重连，之后重试会再次刷新', async () => {
      vi.useFakeTimers()
      loginWith(expiredToken())
      refreshAuthToken.mockRejectedValueOnce(new Error('Network Error'))
      const store = useWebSocketStore()

      await expect(store.connect()).rejects.toThrow('Network Error')

      expect(handleSessionExpired).not.toHaveBeenCalled()
      expect(store.reconnectAttempts).toBe(1)
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)

      // 重连计时器到期 → 再次 connect → 再次尝试刷新
      mockRefreshSuccess(validToken())
      await vi.advanceTimersByTimeAsync(2000)
      expect(refreshAuthToken).toHaveBeenCalledTimes(2)
      expect(store.socket).not.toBeNull()
    })

    it('没有 token 时拒绝连线', async () => {
      const store = useWebSocketStore()
      await expect(store.connect()).rejects.toThrow('User not authenticated')
      expect(refreshAuthToken).not.toHaveBeenCalled()
    })
  })

  describe('认证阶段被伺服器关闭', () => {
    it('认证前收到关闭（1008）：reject、排程重连，且下一次连线强制刷新 token', async () => {
      vi.useFakeTimers()
      const token = validToken()
      loginWith(token)
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      store.socket.onopen()
      // 后端验证 token 失败，以 1008 关闭
      store.socket.onclose({ code: 1008, reason: 'Authentication failed' })

      await expect(connecting).rejects.toThrow('closed before auth')
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)
      expect(store.reconnectAttempts).toBe(1)
      expect(refreshAuthToken).not.toHaveBeenCalled()

      // 重连：即使本地 token 看起来未过期，也要先刷新（伺服器可能已撤销）
      const newToken = validToken() + 'new'
      mockRefreshSuccess(newToken)
      await vi.advanceTimersByTimeAsync(2000)
      await waitForSocket(store)

      expect(refreshAuthToken).toHaveBeenCalledTimes(1)
      expect(store.connectionState).toBe(ConnectionState.RECONNECTING)
      store.socket.onopen()
      expect(sentAuthToken(store)).toBe(newToken)
    })

    it('认证前以 1000 关闭（旧版后端行为）也视为异常并重连', async () => {
      vi.useFakeTimers()
      loginWith(validToken())
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      store.socket.onopen()
      store.socket.onclose({ code: 1000, reason: '' })

      await expect(connecting).rejects.toThrow('closed before auth')
      expect(store.reconnectAttempts).toBe(1)
    })

    it('认证成功后正常关闭（1000）不重连', async () => {
      loginWith(validToken())
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      const socket = store.socket
      completeAuth(store)
      await connecting

      socket.onclose({ code: 1000, reason: 'Client disconnect' })
      expect(store.reconnectAttempts).toBe(0)
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)
    })

    it('认证成功后异常断线（1006）会排程重连', async () => {
      vi.useFakeTimers()
      loginWith(validToken())
      const store = useWebSocketStore()

      const connecting = store.connect()
      await waitForSocket(store)
      const socket = store.socket
      completeAuth(store)
      await connecting

      socket.onclose({ code: 1006, reason: '' })
      expect(store.reconnectAttempts).toBe(1)
    })
  })

  describe('token-refreshed 事件', () => {
    it('WS 已断线且重试已放弃时，REST 刷新成功会重设重试次数并重新连线', async () => {
      vi.useFakeTimers()
      const token = validToken()
      loginWith(token)
      const store = useWebSocketStore()
      store.initAutoConnect()

      // initAutoConnect 的 immediate watch 会发起连线，先让它完成
      await waitForSocket(store)
      const socket = store.socket
      completeAuth(store)
      await vi.waitFor(() => expect(store.connectionState).toBe(ConnectionState.CONNECTED))

      // 模拟「重试已放弃」：disconnect() 会把 reconnectAttempts 推到上限
      socket.onclose({ code: 1006, reason: '' })
      store.disconnect()
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)
      const attemptsBefore = store.reconnectAttempts
      expect(attemptsBefore).toBeGreaterThan(0)

      // REST 流程刷新 token 成功
      const newToken = validToken() + 'rest'
      userStore.saveTokens({ access_token: newToken })
      window.dispatchEvent(
        new CustomEvent('token-refreshed', { detail: { access_token: newToken } })
      )

      await waitForSocket(store)
      store.socket.onopen()
      expect(sentAuthToken(store)).toBe(newToken)
      store.socket.onmessage({ data: JSON.stringify({ type: 'auth_success' }) })
      expect(store.connectionState).toBe(ConnectionState.CONNECTED)
      expect(store.reconnectAttempts).toBe(0)
    })

    it('WS 连线中或已连线时忽略 token-refreshed', async () => {
      loginWith(validToken())
      const store = useWebSocketStore()
      store.initAutoConnect()

      await waitForSocket(store)
      const socket = store.socket
      completeAuth(store)
      await vi.waitFor(() => expect(store.connectionState).toBe(ConnectionState.CONNECTED))

      window.dispatchEvent(
        new CustomEvent('token-refreshed', { detail: { access_token: validToken() } })
      )
      await Promise.resolve()

      // 仍是同一条 socket，没有重建
      expect(store.socket).toBe(socket)
      expect(store.connectionState).toBe(ConnectionState.CONNECTED)
    })

    it('登出后（没有 token）忽略 token-refreshed', async () => {
      loginWith(validToken())
      const store = useWebSocketStore()
      store.initAutoConnect()
      await waitForSocket(store)
      completeAuth(store)
      await vi.waitFor(() => expect(store.connectionState).toBe(ConnectionState.CONNECTED))

      userStore.clearTokens()
      await vi.waitFor(() => expect(store.connectionState).toBe(ConnectionState.DISCONNECTED))

      window.dispatchEvent(new CustomEvent('token-refreshed', { detail: { access_token: null } }))
      await Promise.resolve()

      expect(store.socket).toBeNull()
      expect(store.connectionState).toBe(ConnectionState.DISCONNECTED)
    })
  })
})
