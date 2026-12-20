/**
 * User Store 单元测试
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useUserStore } from '@/stores/user'
import { authAPI } from '@/api/auth'

// Mock authAPI
vi.mock('@/api/auth', () => ({
  authAPI: {
    register: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
    verifyEmail: vi.fn(),
    resendVerification: vi.fn(),
    deleteAccount: vi.fn()
  }
}))

describe('User Store', () => {
  beforeEach(() => {
    // 每次测试前创建新的 Pinia 实例
    setActivePinia(createPinia())

    // 清除 localStorage 并设置预设返回值为 null
    localStorage.clear()
    localStorage.getItem.mockReturnValue(null)
    localStorage.getItem.mockClear()
    localStorage.setItem.mockClear()
    localStorage.removeItem.mockClear()

    // 清除所有 mock
    vi.clearAllMocks()
  })

  describe('初始状态', () => {
    it('应该初始化为未登入状态', () => {
      const store = useUserStore()

      expect(store.user).toBeNull()
      expect(store.accessToken).toBeNull()
      expect(store.isAuthenticated).toBe(false)
      expect(store.isLoading).toBe(false)
      expect(store.error).toBeNull()
    })

    it('应该从 localStorage 载入 access token', () => {
      localStorage.getItem.mockImplementation((key) => {
        if (key === 'access_token') return 'stored_access_token'
        return null
      })

      const store = useUserStore()

      expect(store.accessToken).toBe('stored_access_token')
    })

    it('初始化时应清除旧版遗留在 localStorage 的 refresh token', () => {
      useUserStore()

      expect(localStorage.removeItem).toHaveBeenCalledWith('refresh_token')
    })
  })

  describe('注册功能', () => {
    it('应该成功注册用户', async () => {
      const store = useUserStore()
      const mockResponse = {
        access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwiZW1haWwiOiJ0ZXN0QGV4YW1wbGUuY29tIiwiZW1haWxfdmVyaWZpZWQiOmZhbHNlfQ.test',
        refresh_token: 'mock_refresh_token'
      }

      authAPI.register.mockResolvedValue(mockResponse)

      const result = await store.register({
        email: 'test@example.com',
        password: 'Password123',
        date_of_birth: '1995-01-01'
      })

      expect(result).toBe(true)
      expect(store.accessToken).toBe(mockResponse.access_token)
      expect(store.isAuthenticated).toBe(true)
      expect(store.user).toBeTruthy()
      expect(store.user.id).toBe('user123')
      expect(store.user.email).toBe('test@example.com')
      expect(localStorage.setItem).toHaveBeenCalledWith('access_token', mockResponse.access_token)
      // refresh token 仅存于 HttpOnly Cookie，不写入 localStorage
      expect(localStorage.setItem).not.toHaveBeenCalledWith('refresh_token', expect.anything())
    })

    it('应该处理注册失败（电子邮件已被使用）', async () => {
      const store = useUserStore()
      const mockError = {
        response: {
          data: {
            detail: '电子邮件已被使用'
          }
        }
      }

      authAPI.register.mockRejectedValue(mockError)

      const result = await store.register({
        email: 'test@example.com',
        password: 'Password123',
        date_of_birth: '1995-01-01'
      })

      expect(result).toBe(false)
      expect(store.error).toBe('电子邮件已被使用')
      expect(store.isAuthenticated).toBe(false)
      expect(store.user).toBeNull()
    })

    it('应该处理注册失败（无详细讯息）', async () => {
      const store = useUserStore()
      authAPI.register.mockRejectedValue(new Error('Network error'))

      const result = await store.register({
        email: 'test@example.com',
        password: 'Password123'
      })

      expect(result).toBe(false)
      expect(store.error).toBe('注册失败')
    })
  })

  describe('登入功能', () => {
    it('应该成功登入用户', async () => {
      const store = useUserStore()
      // authAPI.login 返回 { success, data } 格式
      const mockResponse = {
        success: true,
        data: {
          access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwiZW1haWwiOiJ0ZXN0QGV4YW1wbGUuY29tIn0.test',
          refresh_token: 'mock_refresh_token'
        }
      }

      authAPI.login.mockResolvedValue(mockResponse)

      const result = await store.login({
        email: 'test@example.com',
        password: 'Password123'
      })

      expect(result).toBe(true)
      expect(store.isAuthenticated).toBe(true)
      expect(store.user).toBeTruthy()
      expect(authAPI.login).toHaveBeenCalledWith({
        email: 'test@example.com',
        password: 'Password123'
      })
    })

    it('登入回应含 account_restored 时应更新状态', async () => {
      const store = useUserStore()
      const mockResponse = {
        success: true,
        data: {
          access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwiZW1haWwiOiJ0ZXN0QGV4YW1wbGUuY29tIn0.test',
          refresh_token: 'mock_refresh_token',
          account_restored: true
        }
      }

      authAPI.login.mockResolvedValue(mockResponse)

      await store.login({ email: 'test@example.com', password: 'Password123' })

      expect(store.accountRestored).toBe(true)
    })

    it('一般登入 accountRestored 应为 false', async () => {
      const store = useUserStore()
      const mockResponse = {
        success: true,
        data: {
          access_token: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwiZW1haWwiOiJ0ZXN0QGV4YW1wbGUuY29tIn0.test',
          refresh_token: 'mock_refresh_token',
          account_restored: false
        }
      }

      authAPI.login.mockResolvedValue(mockResponse)

      await store.login({ email: 'test@example.com', password: 'Password123' })

      expect(store.accountRestored).toBe(false)
    })

    it('应该处理登入失败（密码错误）', async () => {
      const store = useUserStore()
      // authAPI.login 失败时返回 { success: false, error, ... } 格式
      const mockResponse = {
        success: false,
        error: '电子邮件或密码错误',
        remainingAttempts: 4,
        lockoutSeconds: 0,
        isLocked: false
      }

      authAPI.login.mockResolvedValue(mockResponse)

      const result = await store.login({
        email: 'test@example.com',
        password: 'WrongPassword'
      })

      expect(result).toBe(false)
      expect(store.error).toBe('电子邮件或密码错误')
      expect(store.isAuthenticated).toBe(false)
    })
  })

  describe('登出功能', () => {
    it('应该正确登出并清除状态', async () => {
      const store = useUserStore()

      // 设置已登入状态
      store.accessToken = 'test_token'
      store.user = { id: '123', email: 'test@example.com' }

      // Mock logout API
      authAPI.logout.mockResolvedValue({ message: '登出成功' })

      await store.logout()

      expect(store.user).toBeNull()
      expect(store.accessToken).toBeNull()
      expect(store.isAuthenticated).toBe(false)
      expect(localStorage.removeItem).toHaveBeenCalledWith('access_token')
    })
  })

  describe('删除帐号', () => {
    it('应该成功删除帐号并清除本地状态', async () => {
      const store = useUserStore()

      // 设置已登入状态
      store.accessToken = 'test_token'
      store.user = { id: '123', email: 'test@example.com' }

      authAPI.deleteAccount.mockResolvedValue({
        message: '帐号已排定删除，30 天内重新登入可复原',
        deleted_at: '2026-06-12T00:00:00Z',
        restore_deadline: '2026-07-12T00:00:00Z'
      })

      const result = await store.deleteAccount('Password123')

      expect(result).toBe(true)
      expect(authAPI.deleteAccount).toHaveBeenCalledWith({ password: 'Password123' })
      expect(store.user).toBeNull()
      expect(store.accessToken).toBeNull()
      expect(localStorage.removeItem).toHaveBeenCalledWith('access_token')
    })

    it('密码错误时应保留状态并设置错误讯息', async () => {
      const store = useUserStore()

      store.accessToken = 'test_token'
      store.user = { id: '123', email: 'test@example.com' }

      authAPI.deleteAccount.mockRejectedValue({
        response: {
          data: {
            detail: '密码错误'
          }
        }
      })

      const result = await store.deleteAccount('WrongPassword')

      expect(result).toBe(false)
      expect(store.error).toBe('密码错误')
      expect(store.accessToken).toBe('test_token')
      expect(store.user).toBeTruthy()
    })
  })

  describe('Email 验证', () => {
    it('应该成功验证 Email', async () => {
      const store = useUserStore()
      store.user = { id: '123', email: 'test@example.com', email_verified: false }

      authAPI.verifyEmail.mockResolvedValue({ success: true })

      const result = await store.verifyEmail('123456')

      expect(result).toBe(true)
      expect(store.user.email_verified).toBe(true)
      expect(authAPI.verifyEmail).toHaveBeenCalledWith({
        email: 'test@example.com',
        verification_code: '123456'
      })
    })

    it('应该处理验证失败（无用户 Email）', async () => {
      const store = useUserStore()
      store.user = null

      const result = await store.verifyEmail('123456')

      expect(result).toBe(false)
      expect(store.error).toBe('找不到用户 Email')
    })

    it('应该处理验证失败（验证码错误）', async () => {
      const store = useUserStore()
      store.user = { id: '123', email: 'test@example.com' }

      authAPI.verifyEmail.mockRejectedValue({
        response: {
          data: {
            detail: '验证码错误'
          }
        }
      })

      const result = await store.verifyEmail('000000')

      expect(result).toBe(false)
      expect(store.error).toBe('验证码错误')
    })
  })

  describe('重新发送验证码', () => {
    it('应该成功重新发送验证码', async () => {
      const store = useUserStore()
      store.user = { id: '123', email: 'test@example.com' }

      authAPI.resendVerification.mockResolvedValue({ success: true })

      const result = await store.resendVerification()

      expect(result).toBe(true)
      expect(authAPI.resendVerification).toHaveBeenCalledWith('test@example.com')
    })

    it('应该处理无用户 Email 的情况', async () => {
      const store = useUserStore()
      store.user = null

      const result = await store.resendVerification()

      expect(result).toBe(false)
      expect(store.error).toBe('找不到用户 Email')
    })
  })

  describe('Token 管理', () => {
    it('应该正确储存 Access Token（refresh token 不写入 localStorage）', () => {
      const store = useUserStore()

      store.saveTokens({
        access_token: 'new_access_token',
        refresh_token: 'new_refresh_token'
      })

      expect(store.accessToken).toBe('new_access_token')
      expect(localStorage.setItem).toHaveBeenCalledWith('access_token', 'new_access_token')
      expect(localStorage.setItem).not.toHaveBeenCalledWith('refresh_token', expect.anything())
    })

    it('应该正确清除 Tokens', () => {
      const store = useUserStore()
      store.accessToken = 'test_token'
      store.user = { id: '123' }

      store.clearTokens()

      expect(store.accessToken).toBeNull()
      expect(store.user).toBeNull()
      expect(localStorage.removeItem).toHaveBeenCalledWith('access_token')
    })

    it('应该从 JWT Token 正确解析用户资料', () => {
      const store = useUserStore()

      // 有效的 JWT token (payload: {sub: "user123", email: "test@example.com", email_verified: true})
      const validToken = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwiZW1haWwiOiJ0ZXN0QGV4YW1wbGUuY29tIiwiZW1haWxfdmVyaWZpZWQiOnRydWV9.test'

      store.accessToken = validToken
      store.initializeFromToken()

      expect(store.user).toBeTruthy()
      expect(store.user.id).toBe('user123')
      expect(store.user.email).toBe('test@example.com')
      expect(store.user.email_verified).toBe(true)
    })

    it('应该处理无效的 JWT Token', () => {
      const store = useUserStore()
      store.accessToken = 'invalid_token'

      store.initializeFromToken()

      expect(store.user).toBeNull()
      expect(store.accessToken).toBeNull()
    })
  })

  describe('Computed 属性', () => {
    it('isAuthenticated 应该根据 accessToken 正确计算', () => {
      const store = useUserStore()

      expect(store.isAuthenticated).toBe(false)

      // 建立带有效 exp 的假 JWT（exp 设为未来时间）
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256' }))
      const payload = btoa(JSON.stringify({ exp: futureExp }))
      store.accessToken = `${header}.${payload}.fake_signature`
      expect(store.isAuthenticated).toBe(true)

      store.accessToken = null
      expect(store.isAuthenticated).toBe(false)
    })

    it('userEmail 应该正确返回用户 Email', () => {
      const store = useUserStore()

      expect(store.userEmail).toBeNull()

      store.user = { id: '123', email: 'test@example.com' }
      expect(store.userEmail).toBe('test@example.com')
    })
  })

  describe('错误处理', () => {
    it('应该正确清除错误讯息', () => {
      const store = useUserStore()
      store.error = '某个错误讯息'

      store.clearError()

      expect(store.error).toBeNull()
    })
  })
})
