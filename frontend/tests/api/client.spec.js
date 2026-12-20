/**
 * API Client 测试
 *
 * 测试 Token 刷新的 Race Condition 修复
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import axios from 'axios'
import { refreshAuthToken, resetRedirectFlag } from '@/api/client'
import { showSessionExpiredMessage } from '@/utils/discreteApi'

// Mock axios
vi.mock('axios', () => {
  return {
    default: {
      create: vi.fn(() => ({
        interceptors: {
          request: { use: vi.fn() },
          response: { use: vi.fn() }
        }
      })),
      post: vi.fn()
    }
  }
})

// Mock discreteApi
vi.mock('@/utils/discreteApi', () => ({
  showSessionExpiredMessage: vi.fn(() => Promise.resolve())
}))

// handleSessionExpired 会动态 import router
vi.mock('@/router', () => ({ default: { push: vi.fn() } }))

// 模组载入时 axios.create 已被呼叫，先把 response 拦截器的错误处理函式抓出来
// （后续 beforeEach 的 vi.clearAllMocks 会清掉 mock.results）
const responseErrorHandler =
  axios.create.mock.results[0].value.interceptors.response.use.mock.calls[0][1]

describe('Token Refresh Mutex', () => {
  let refreshPromise = null

  beforeEach(() => {
    refreshPromise = null
    vi.clearAllMocks()
  })

  afterEach(() => {
    refreshPromise = null
  })

  /**
   * 模拟 client.js 中的 mutex 逻辑
   */
  const simulateRefreshWithMutex = async () => {
    if (!refreshPromise) {
      refreshPromise = axios.post('/api/auth/refresh', {}, { withCredentials: true })
        .finally(() => {
          refreshPromise = null
        })
    }
    return refreshPromise
  }

  it('多个并发刷新请求应该只发送一次 API 请求', async () => {
    // 模拟刷新成功
    axios.post.mockResolvedValueOnce({
      data: { access_token: 'new_token', refresh_token: 'new_refresh' }
    })

    // 同时发送 3 个刷新请求
    const results = await Promise.all([
      simulateRefreshWithMutex(),
      simulateRefreshWithMutex(),
      simulateRefreshWithMutex()
    ])

    // axios.post 应该只被呼叫一次
    expect(axios.post).toHaveBeenCalledTimes(1)

    // 所有请求应该得到相同的结果
    expect(results[0]).toBe(results[1])
    expect(results[1]).toBe(results[2])
  })

  it('刷新完成后应该允许下一次刷新', async () => {
    // 第一次刷新
    axios.post.mockResolvedValueOnce({
      data: { access_token: 'token1', refresh_token: 'refresh1' }
    })

    await simulateRefreshWithMutex()

    // 第二次刷新（应该发送新的请求）
    axios.post.mockResolvedValueOnce({
      data: { access_token: 'token2', refresh_token: 'refresh2' }
    })

    await simulateRefreshWithMutex()

    // axios.post 应该被呼叫两次
    expect(axios.post).toHaveBeenCalledTimes(2)
  })

  it('刷新失败时所有等待的请求都应该收到错误', async () => {
    // 模拟刷新失败
    const error = new Error('Refresh failed')
    axios.post.mockRejectedValueOnce(error)

    // 同时发送 3 个刷新请求
    const promises = [
      simulateRefreshWithMutex().catch(e => e),
      simulateRefreshWithMutex().catch(e => e),
      simulateRefreshWithMutex().catch(e => e)
    ]

    const results = await Promise.all(promises)

    // 所有请求应该收到相同的错误
    expect(results[0]).toBe(error)
    expect(results[1]).toBe(error)
    expect(results[2]).toBe(error)

    // axios.post 应该只被呼叫一次
    expect(axios.post).toHaveBeenCalledTimes(1)
  })
})

describe('refreshAuthToken', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('并发呼叫只发送一次刷新请求，并只将 access token 存入 localStorage', async () => {
    axios.post.mockResolvedValueOnce({ data: { access_token: 'new_access' } })

    await Promise.all([refreshAuthToken(), refreshAuthToken(), refreshAuthToken()])

    expect(axios.post).toHaveBeenCalledTimes(1)
    expect(axios.post).toHaveBeenCalledWith('/api/auth/refresh', {}, { withCredentials: true })
    expect(localStorage.setItem).toHaveBeenCalledWith('access_token', 'new_access')
    // refresh token 仅存于 HttpOnly Cookie，不写入 localStorage
    expect(localStorage.setItem).not.toHaveBeenCalledWith('refresh_token', expect.anything())
  })

  it('刷新成功应广播 token-refreshed 事件同步 Pinia Store', async () => {
    axios.post.mockResolvedValueOnce({ data: { access_token: 'evt_token' } })
    const handler = vi.fn()
    window.addEventListener('token-refreshed', handler)

    await refreshAuthToken()

    expect(handler).toHaveBeenCalledTimes(1)
    expect(handler.mock.calls[0][0].detail).toEqual({ access_token: 'evt_token' })

    window.removeEventListener('token-refreshed', handler)
  })

  it('刷新失败应抛出错误且不写入 localStorage', async () => {
    const error = new Error('Refresh failed')
    axios.post.mockRejectedValueOnce(error)

    await expect(refreshAuthToken()).rejects.toThrow('Refresh failed')
    expect(localStorage.setItem).not.toHaveBeenCalled()
  })
})

describe('Response 拦截器：401 后刷新失败的处理', () => {
  const unauthorized = (url = '/api/profile') => ({
    config: { url },
    response: { status: 401 }
  })

  beforeEach(() => {
    vi.clearAllMocks()
    resetRedirectFlag()
  })

  it('刷新回 401 → 视为 Session 过期，显示提示并跳转', async () => {
    const refreshError = { response: { status: 401 } }
    axios.post.mockRejectedValueOnce(refreshError)

    await expect(responseErrorHandler(unauthorized())).rejects.toBe(refreshError)

    expect(showSessionExpiredMessage).toHaveBeenCalledTimes(1)
  })

  it('刷新遇网路错误 → 不视为 Session 过期，不跳转，只回报错误', async () => {
    const refreshError = new Error('Network Error')
    axios.post.mockRejectedValueOnce(refreshError)

    await expect(responseErrorHandler(unauthorized())).rejects.toBe(refreshError)

    expect(showSessionExpiredMessage).not.toHaveBeenCalled()
  })

  it('刷新回 5xx → 不视为 Session 过期', async () => {
    const refreshError = { response: { status: 502 } }
    axios.post.mockRejectedValueOnce(refreshError)

    await expect(responseErrorHandler(unauthorized())).rejects.toBe(refreshError)

    expect(showSessionExpiredMessage).not.toHaveBeenCalled()
  })
})
