/**
 * Discovery Store 单元测试
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useDiscoveryStore } from '@/stores/discovery'
import apiClient from '@/api/client'

// Mock apiClient
vi.mock('@/api/client', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn()
  }
}))

describe('Discovery Store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  describe('初始状态', () => {
    it('应该初始化为空状态', () => {
      const store = useDiscoveryStore()

      expect(store.candidates).toEqual([])
      expect(store.matches).toEqual([])
      expect(store.currentCandidate).toBeNull()
      expect(store.loading).toBe(false)
      expect(store.error).toBeNull()
      expect(store.lastMatchedUser).toBeNull()
    })
  })

  describe('浏览候选人', () => {
    it('应该成功获取候选人列表', async () => {
      const store = useDiscoveryStore()
      const mockCandidates = [
        { id: 'user1', display_name: 'Alice', age: 25, bio: 'Hello' },
        { id: 'user2', display_name: 'Bob', age: 28, bio: 'Hi' },
        { id: 'user3', display_name: 'Charlie', age: 30, bio: 'Hey' }
      ]

      apiClient.get.mockResolvedValue({ data: mockCandidates })

      const result = await store.browseCandidates(20)

      expect(apiClient.get).toHaveBeenCalledWith('/discovery/browse', {
        params: { limit: 20 }
      })
      expect(store.candidates).toEqual(mockCandidates)
      expect(store.currentCandidate).toEqual(mockCandidates[0])
      expect(result).toEqual(mockCandidates)
      expect(store.loading).toBe(false)
    })

    it('应该处理空候选人列表', async () => {
      const store = useDiscoveryStore()

      apiClient.get.mockResolvedValue({ data: [] })

      await store.browseCandidates()

      expect(store.candidates).toEqual([])
      expect(store.currentCandidate).toBeNull()
    })

    it('应该处理获取候选人失败', async () => {
      const store = useDiscoveryStore()

      apiClient.get.mockRejectedValue({
        response: {
          data: {
            detail: '无法取得候选人列表'
          }
        }
      })

      await expect(store.browseCandidates()).rejects.toThrow()
      expect(store.error).toBe('无法取得候选人列表')
    })

    it('应该使用预设限制数量', async () => {
      const store = useDiscoveryStore()

      apiClient.get.mockResolvedValue({ data: [] })

      await store.browseCandidates()

      expect(apiClient.get).toHaveBeenCalledWith('/discovery/browse', {
        params: { limit: 20 }
      })
    })
  })

  describe('喜欢用户', () => {
    it('应该成功喜欢用户（未配对）', async () => {
      const store = useDiscoveryStore()

      store.candidates = [
        { id: 'user1', display_name: 'Alice' },
        { id: 'user2', display_name: 'Bob' }
      ]
      store.currentCandidate = store.candidates[0]

      apiClient.post.mockResolvedValue({
        data: { liked: true, is_match: false }
      })

      const result = await store.likeUser('user1')

      expect(apiClient.post).toHaveBeenCalledWith('/discovery/like/user1')
      expect(result.liked).toBe(true)
      expect(result.is_match).toBe(false)
      // likeUser 不再移除候选人，移除改由呼叫端在退场动画后呼叫
      expect(store.candidates.length).toBe(2)
      expect(store.currentCandidate.id).toBe('user1')
    })

    it('应该成功喜欢用户并配对成功', async () => {
      const store = useDiscoveryStore()

      store.candidates = [
        { id: 'user1', display_name: 'Alice' },
        { id: 'user2', display_name: 'Bob' }
      ]
      store.currentCandidate = store.candidates[0]

      apiClient.post.mockResolvedValue({
        data: { liked: true, is_match: true, match_id: 'match123' }
      })

      // Mock fetchMatches
      apiClient.get.mockResolvedValue({
        data: [{ match_id: 'match123', user: { id: 'user1', display_name: 'Alice' } }]
      })

      const result = await store.likeUser('user1')

      expect(result.is_match).toBe(true)
      expect(result.match_id).toBe('match123')
      expect(store.lastMatchedUser).toEqual({ id: 'user1', display_name: 'Alice' })
      expect(store.matches.length).toBe(1)
    })

    it('喜欢用户后不应自动移除候选人（移除由呼叫端负责）', async () => {
      const store = useDiscoveryStore()

      store.candidates = [{ id: 'user1', display_name: 'Alice' }]
      store.currentCandidate = store.candidates[0]

      apiClient.post.mockResolvedValue({
        data: { liked: true, is_match: false }
      })

      await store.likeUser('user1')

      // likeUser 只负责 API 与配对处理，不移除候选人；移除改由呼叫端在退场动画后执行
      expect(store.candidates.length).toBe(1)
      expect(store.currentCandidate.id).toBe('user1')
    })

    it('应该处理喜欢用户失败', async () => {
      const store = useDiscoveryStore()

      apiClient.post.mockRejectedValue({
        response: {
          data: {
            detail: '操作失败'
          }
        }
      })

      await expect(store.likeUser('user1')).rejects.toThrow()
      expect(store.error).toBe('操作失败')
    })
  })

  describe('跳过用户', () => {
    it('应该成功跳过用户', async () => {
      const store = useDiscoveryStore()

      store.candidates = [
        { id: 'user1', display_name: 'Alice' },
        { id: 'user2', display_name: 'Bob' }
      ]
      store.currentCandidate = store.candidates[0]

      apiClient.post.mockResolvedValue({ data: { success: true } })

      const result = await store.passUser('user1')

      expect(apiClient.post).toHaveBeenCalledWith('/discovery/pass/user1')
      expect(result).toBe(true)
      // passUser 不再移除候选人，移除改由呼叫端在退场动画后呼叫
      expect(store.candidates.length).toBe(2)
      expect(store.currentCandidate.id).toBe('user1')
    })

    it('应该处理跳过用户失败', async () => {
      const store = useDiscoveryStore()

      apiClient.post.mockRejectedValue({
        response: {
          data: {
            detail: '操作失败'
          }
        }
      })

      await expect(store.passUser('user1')).rejects.toThrow()
      expect(store.error).toBe('操作失败')
    })
  })

  describe('获取配对列表', () => {
    it('应该成功获取配对列表', async () => {
      const store = useDiscoveryStore()
      const mockMatches = [
        { match_id: 'match1', user: { id: 'user1', display_name: 'Alice' } },
        { match_id: 'match2', user: { id: 'user2', display_name: 'Bob' } }
      ]

      apiClient.get.mockResolvedValue({ data: mockMatches })

      const result = await store.fetchMatches()

      expect(apiClient.get).toHaveBeenCalledWith('/discovery/matches')
      expect(store.matches).toEqual(mockMatches)
      expect(result).toEqual(mockMatches)
    })

    it('应该处理获取配对列表失败', async () => {
      const store = useDiscoveryStore()

      apiClient.get.mockRejectedValue({
        response: {
          data: {
            detail: '无法取得配对列表'
          }
        }
      })

      await expect(store.fetchMatches()).rejects.toThrow()
      expect(store.error).toBe('无法取得配对列表')
    })
  })

  describe('取消配对', () => {
    it('应该成功取消配对', async () => {
      const store = useDiscoveryStore()

      store.matches = [
        { match_id: 'match1', user: { id: 'user1' } },
        { match_id: 'match2', user: { id: 'user2' } }
      ]

      apiClient.delete.mockResolvedValue({ status: 204 })

      const result = await store.unmatch('match1')

      expect(apiClient.delete).toHaveBeenCalledWith('/discovery/unmatch/match1')
      expect(result).toBe(true)
      expect(store.matches.length).toBe(1)
      expect(store.matches[0].match_id).toBe('match2')
    })

    it('应该处理取消配对失败', async () => {
      const store = useDiscoveryStore()

      apiClient.delete.mockRejectedValue({
        response: {
          data: {
            detail: '取消配对失败'
          }
        }
      })

      await expect(store.unmatch('match1')).rejects.toThrow()
      expect(store.error).toBe('取消配对失败')
    })
  })

  describe('移除当前候选人', () => {
    it('应该移除当前候选人并切换到下一个', () => {
      const store = useDiscoveryStore()

      store.candidates = [
        { id: 'user1', display_name: 'Alice' },
        { id: 'user2', display_name: 'Bob' },
        { id: 'user3', display_name: 'Charlie' }
      ]
      store.currentCandidate = store.candidates[0]

      store.removeCurrentCandidate()

      expect(store.candidates.length).toBe(2)
      expect(store.currentCandidate.id).toBe('user2')
    })

    it('应该在移除最后一个候选人时设置 currentCandidate 为 null', () => {
      const store = useDiscoveryStore()

      store.candidates = [{ id: 'user1', display_name: 'Alice' }]
      store.currentCandidate = store.candidates[0]

      store.removeCurrentCandidate()

      expect(store.candidates).toEqual([])
      expect(store.currentCandidate).toBeNull()
    })
  })

  describe('清除上次配对', () => {
    it('应该清除 lastMatchedUser', () => {
      const store = useDiscoveryStore()

      store.lastMatchedUser = { id: 'user1', display_name: 'Alice' }

      store.clearLastMatch()

      expect(store.lastMatchedUser).toBeNull()
    })
  })

  describe('Computed 属性', () => {
    it('hasCandidates 应该正确判断是否有候选人', () => {
      const store = useDiscoveryStore()

      expect(store.hasCandidates).toBe(false)

      store.candidates = [{ id: 'user1' }]

      expect(store.hasCandidates).toBe(true)
    })

    it('hasMatches 应该正确判断是否有配对', () => {
      const store = useDiscoveryStore()

      expect(store.hasMatches).toBe(false)

      store.matches = [{ match_id: 'match1' }]

      expect(store.hasMatches).toBe(true)
    })

    it('matchCount 应该正确计算配对数量', () => {
      const store = useDiscoveryStore()

      expect(store.matchCount).toBe(0)

      store.matches = [
        { match_id: 'match1' },
        { match_id: 'match2' },
        { match_id: 'match3' }
      ]

      expect(store.matchCount).toBe(3)
    })
  })

  describe('错误处理', () => {
    it('应该正确清除错误讯息', () => {
      const store = useDiscoveryStore()

      store.error = '某个错误讯息'

      store.clearError()

      expect(store.error).toBeNull()
    })
  })

  describe('重置 Store', () => {
    it('应该正确重置所有状态', () => {
      const store = useDiscoveryStore()

      // 设置一些状态
      store.candidates = [{ id: 'user1' }]
      store.matches = [{ match_id: 'match1' }]
      store.currentCandidate = { id: 'user1' }
      store.lastMatchedUser = { id: 'user2' }
      store.error = 'Some error'

      store.$reset()

      expect(store.candidates).toEqual([])
      expect(store.matches).toEqual([])
      expect(store.currentCandidate).toBeNull()
      expect(store.lastMatchedUser).toBeNull()
      expect(store.error).toBeNull()
      expect(store.loading).toBe(false)
    })
  })
  describe('expandSuggestions', () => {
    const distanceSuggestion = {
      type: 'distance',
      current_max_distance_km: 50,
      suggested_max_distance_km: 100,
      additional_candidates: 12
    }
    const ageSuggestion = {
      type: 'age',
      current_min_age: 22,
      current_max_age: 27,
      suggested_min_age: 18,
      suggested_max_age: 32,
      additional_candidates: 3
    }

    it('应该取得空池放宽建议', async () => {
      const store = useDiscoveryStore()
      apiClient.get.mockResolvedValue({ data: { suggestions: [distanceSuggestion] } })

      const result = await store.fetchExpandSuggestions()

      expect(apiClient.get).toHaveBeenCalledWith('/discovery/expand-suggestions')
      expect(result).toEqual([distanceSuggestion])
      expect(store.expandSuggestions).toEqual([distanceSuggestion])
    })

    it('取得建议失败时应回传空阵列而不抛错（建议为加值功能）', async () => {
      const store = useDiscoveryStore()
      store.expandSuggestions = [distanceSuggestion]
      apiClient.get.mockRejectedValue(new Error('Network Error'))

      const result = await store.fetchExpandSuggestions()

      expect(result).toEqual([])
      expect(store.expandSuggestions).toEqual([])
    })

    it('套用距离建议应 PATCH 偏好并重新载入候选人', async () => {
      const store = useDiscoveryStore()
      store.expandSuggestions = [distanceSuggestion]
      apiClient.patch.mockResolvedValue({ data: {} })
      apiClient.get.mockResolvedValue({ data: [{ user_id: 'u1', display_name: 'Far' }] })

      await store.applyExpandSuggestion(distanceSuggestion)

      expect(apiClient.patch).toHaveBeenCalledWith('/profile', { max_distance_km: 100 })
      expect(apiClient.get).toHaveBeenCalledWith('/discovery/browse', { params: { limit: 20 } })
      expect(store.candidates).toHaveLength(1)
      expect(store.expandSuggestions).toEqual([])
    })

    it('套用年龄建议应 PATCH 年龄区间', async () => {
      const store = useDiscoveryStore()
      apiClient.patch.mockResolvedValue({ data: {} })
      apiClient.get.mockResolvedValue({ data: [] })

      await store.applyExpandSuggestion(ageSuggestion)

      expect(apiClient.patch).toHaveBeenCalledWith('/profile', {
        min_age_preference: 18,
        max_age_preference: 32
      })
    })

    it('套用建议失败时应设定错误并抛出', async () => {
      const store = useDiscoveryStore()
      apiClient.patch.mockRejectedValue({ response: { data: { detail: '更新失败' } } })

      await expect(store.applyExpandSuggestion(distanceSuggestion)).rejects.toBeDefined()
      expect(store.error).toBe('更新失败')
      expect(apiClient.get).not.toHaveBeenCalled()
    })

    it('$reset 应清除建议', () => {
      const store = useDiscoveryStore()
      store.expandSuggestions = [distanceSuggestion]

      store.$reset()

      expect(store.expandSuggestions).toEqual([])
    })
  })

  describe('谁喜欢我（Likes You）', () => {
    const mockLikers = [
      { user_id: 'user1', display_name: 'Alice', age: 25 },
      { user_id: 'user2', display_name: 'Bob', age: 28 }
    ]

    it('应该成功取得谁喜欢我列表', async () => {
      const store = useDiscoveryStore()
      apiClient.get.mockResolvedValue({ data: mockLikers })

      const result = await store.fetchLikesYou()

      expect(apiClient.get).toHaveBeenCalledWith('/discovery/likes-you')
      expect(store.likesYou).toEqual(mockLikers)
      expect(store.hasLikesYou).toBe(true)
      expect(result).toEqual(mockLikers)
      expect(store.likesYouLoading).toBe(false)
    })

    it('应该处理取得列表失败', async () => {
      const store = useDiscoveryStore()
      apiClient.get.mockRejectedValue({
        response: { data: { detail: '无法取得谁喜欢我列表' } }
      })

      await expect(store.fetchLikesYou()).rejects.toBeDefined()
      expect(store.error).toBe('无法取得谁喜欢我列表')
    })

    it('removeFromLikesYou 应该移除指定用户', () => {
      const store = useDiscoveryStore()
      store.likesYou = [...mockLikers]

      store.removeFromLikesYou('user1')

      expect(store.likesYou).toHaveLength(1)
      expect(store.likesYou[0].user_id).toBe('user2')
    })

    it('likeUser 带 sourceCard 时配对成功应以其显示弹窗（供谁喜欢我页使用）', async () => {
      const store = useDiscoveryStore()
      const sourceCard = { user_id: 'user1', display_name: 'Alice' }
      store.currentCandidate = { user_id: 'other', display_name: 'Other' }

      apiClient.post.mockResolvedValue({
        data: { liked: true, is_match: true, match_id: 'match123' }
      })
      apiClient.get.mockResolvedValue({ data: [] }) // fetchMatches

      await store.likeUser('user1', sourceCard)

      expect(store.lastMatchedUser).toEqual(sourceCard)
    })

    it('$reset 应清除谁喜欢我状态', () => {
      const store = useDiscoveryStore()
      store.likesYou = [...mockLikers]

      store.$reset()

      expect(store.likesYou).toEqual([])
    })
  })

  describe('收回上一位（Rewind）', () => {
    const aliceCard = { user_id: 'user1', display_name: 'Alice' }

    it('从卡堆跳过时应记住该卡供收回', async () => {
      const store = useDiscoveryStore()
      store.candidates = [aliceCard]
      store.currentCandidate = aliceCard
      apiClient.post.mockResolvedValue({ data: { passed: true } })

      await store.passUser('user1')

      expect(store.lastPassedCandidate).toEqual(aliceCard)
      expect(store.canRewind).toBe(true)
    })

    it('非卡堆跳过（谁喜欢我页）不应记住卡片', async () => {
      const store = useDiscoveryStore()
      store.currentCandidate = { user_id: 'other', display_name: 'Other' }
      apiClient.post.mockResolvedValue({ data: { passed: true } })

      await store.passUser('user1')

      expect(store.lastPassedCandidate).toBeNull()
      expect(store.canRewind).toBe(false)
    })

    it('收回应删除跳过记录并把卡片放回卡堆顶端', async () => {
      const store = useDiscoveryStore()
      store.candidates = [{ user_id: 'user2', display_name: 'Bob' }]
      store.currentCandidate = store.candidates[0]
      store.lastPassedCandidate = aliceCard
      apiClient.delete.mockResolvedValue({ data: { rewound: true } })

      const card = await store.rewindLastPass()

      expect(apiClient.delete).toHaveBeenCalledWith('/discovery/pass/user1')
      expect(card).toEqual(aliceCard)
      expect(store.candidates[0]).toEqual(aliceCard)
      expect(store.currentCandidate).toEqual(aliceCard)
      expect(store.lastPassedCandidate).toBeNull()
    })

    it('没有可收回的卡片时应回 null 且不呼叫 API', async () => {
      const store = useDiscoveryStore()

      const card = await store.rewindLastPass()

      expect(card).toBeNull()
      expect(apiClient.delete).not.toHaveBeenCalled()
    })

    it('后端回 404（记录已被清理）视同成功，仍放回卡片', async () => {
      const store = useDiscoveryStore()
      store.lastPassedCandidate = aliceCard
      apiClient.delete.mockRejectedValue({ response: { status: 404 } })

      const card = await store.rewindLastPass()

      expect(card).toEqual(aliceCard)
      expect(store.candidates[0]).toEqual(aliceCard)
      expect(store.lastPassedCandidate).toBeNull()
    })

    it('其他错误应设定错误并抛出，不放回卡片', async () => {
      const store = useDiscoveryStore()
      store.lastPassedCandidate = aliceCard
      apiClient.delete.mockRejectedValue({
        response: { status: 500, data: { detail: '撤销失败' } }
      })

      await expect(store.rewindLastPass()).rejects.toBeDefined()
      expect(store.error).toBe('撤销失败')
      expect(store.candidates).toEqual([])
      expect(store.lastPassedCandidate).toEqual(aliceCard)
    })

    it('$reset 应清除收回状态', () => {
      const store = useDiscoveryStore()
      store.lastPassedCandidate = aliceCard

      store.$reset()

      expect(store.lastPassedCandidate).toBeNull()
      expect(store.canRewind).toBe(false)
    })
  })
})
