/**
 * Router Guard 测试：过期 access token 的静默续期
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { refreshAuthToken } from '@/api/client'

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal()
  // jsdom 下 tests/setup.js 把 window.location 换成纯物件，改用 memory history
  return { ...actual, createWebHistory: () => actual.createMemoryHistory() }
})

vi.mock('@/api/client', () => ({
  refreshAuthToken: vi.fn(),
  handleSessionExpired: vi.fn()
}))

vi.mock('@/utils/discreteApi', () => ({
  discreteMessage: { warning: vi.fn() }
}))

vi.mock('@/stores/profile', () => ({
  useProfileStore: () => ({ hasProfile: true, isProfileComplete: true, fetchProfile: vi.fn() })
}))

vi.mock('@/views/Home.vue', () => ({ default: { template: '<div>home</div>' } }))
vi.mock('@/views/Login.vue', () => ({ default: { template: '<div>login</div>' } }))

function makeToken(expOffsetSeconds) {
  const payload = {
    sub: 'user-1',
    email: 'u@example.com',
    email_verified: true,
    exp: Math.floor(Date.now() / 1000) + expOffsetSeconds
  }
  const b64 = (obj) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64(payload)}.sig`
}

const EXPIRED_TOKEN = makeToken(-12 * 3600)
const FRESH_TOKEN = makeToken(1800)

/** 模拟 refreshAuthToken 成功时 client.js 的行为：广播 token-refreshed */
function refreshSucceeds() {
  refreshAuthToken.mockImplementation(async () => {
    window.dispatchEvent(
      new CustomEvent('token-refreshed', { detail: { access_token: FRESH_TOKEN } })
    )
    return { data: { access_token: FRESH_TOKEN } }
  })
}

describe('Router Guard：静默续期', () => {
  let router
  let userStore

  beforeEach(async () => {
    vi.clearAllMocks()
    vi.resetModules()
    setActivePinia(createPinia())

    localStorage.getItem.mockImplementation((key) =>
      key === 'access_token' ? EXPIRED_TOKEN : null
    )

    router = (await import('@/router')).default
    userStore = (await import('@/stores/user')).useUserStore()
  })

  it('公开页（首页）重整时 token 已过期 → 仍会静默续期并恢复登入状态', async () => {
    refreshSucceeds()

    await router.push('/')

    expect(refreshAuthToken).toHaveBeenCalledTimes(1)
    expect(userStore.isAuthenticated).toBe(true)
    expect(router.currentRoute.value.path).toBe('/')
  })

  it('受保护页续期成功 → 放行', async () => {
    refreshSucceeds()

    await router.push('/settings')

    expect(refreshAuthToken).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/settings')
  })

  it('续期回 401 → 清除残留 token 并导向登入页', async () => {
    refreshAuthToken.mockRejectedValue({ response: { status: 401 } })

    await router.push('/settings')

    expect(localStorage.removeItem).toHaveBeenCalledWith('access_token')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('续期遇网路错误（无 response）→ 保留 token 供下次重试，但本次导向登入页', async () => {
    refreshAuthToken.mockRejectedValue(new Error('Network Error'))

    await router.push('/settings')

    expect(localStorage.removeItem).not.toHaveBeenCalledWith('access_token')
    expect(userStore.accessToken).toBe(EXPIRED_TOKEN)
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('续期回 5xx → 保留 token', async () => {
    refreshAuthToken.mockRejectedValue({ response: { status: 503 } })

    await router.push('/settings')

    expect(localStorage.removeItem).not.toHaveBeenCalledWith('access_token')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('localStorage 没有 token → 不尝试续期，受保护页直接导向登入页', async () => {
    localStorage.getItem.mockReturnValue(null)
    setActivePinia(createPinia())
    router = (await import('@/router')).default

    await router.push('/settings')

    expect(refreshAuthToken).not.toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/login')
  })
})
