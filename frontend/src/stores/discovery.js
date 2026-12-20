/**
 * Discovery Store
 * 管理探索与配对相关状态和 API 呼叫
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient from '@/api/client'

export const useDiscoveryStore = defineStore('discovery', () => {
  // State
  const candidates = ref([])
  const matches = ref([])
  const currentCandidate = ref(null)
  const loading = ref(false)
  const error = ref(null)
  const lastMatchedUser = ref(null) // 用于显示配对成功弹窗
  const expandSuggestions = ref([]) // 空池时的偏好放宽建议
  const suggestionsLoading = ref(false)
  const likesYou = ref([]) // 谁喜欢我列表
  const likesYouLoading = ref(false)
  const lastPassedCandidate = ref(null) // 本 session 最后一次从卡堆跳过的候选人（供 Rewind）

  // Getters
  const hasCandidates = computed(() => candidates.value.length > 0)
  const hasMatches = computed(() => matches.value.length > 0)
  const matchCount = computed(() => matches.value.length)
  const hasLikesYou = computed(() => likesYou.value.length > 0)
  const canRewind = computed(() => lastPassedCandidate.value !== null)

  /**
   * 浏览候选人列表
   * @param {number} limit - 限制数量 (预设 20)
   */
  const browseCandidates = async (limit = 20) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/discovery/browse', {
        params: { limit }
      })
      candidates.value = response.data

      // 设置当前候选人为第一个
      if (candidates.value.length > 0) {
        currentCandidate.value = candidates.value[0]
      } else {
        currentCandidate.value = null
      }

      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得候选人列表'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得空池时的偏好放宽建议
   * 建议属加值功能：失败时回传空阵列、不抛错，空池画面仍可正常显示
   * @returns {Promise<Array>} 建议列表（type: 'distance' | 'age'）
   */
  const fetchExpandSuggestions = async () => {
    suggestionsLoading.value = true
    try {
      const response = await apiClient.get('/discovery/expand-suggestions')
      expandSuggestions.value = response.data?.suggestions || []
    } catch {
      expandSuggestions.value = []
    } finally {
      suggestionsLoading.value = false
    }
    return expandSuggestions.value
  }

  /**
   * 套用一则放宽建议：真的更新用户偏好（PATCH /profile），再重新载入候选人
   * @param {Object} suggestion - fetchExpandSuggestions 回传的其中一则
   */
  const applyExpandSuggestion = async (suggestion) => {
    const patch =
      suggestion.type === 'distance'
        ? { max_distance_km: suggestion.suggested_max_distance_km }
        : {
            min_age_preference: suggestion.suggested_min_age,
            max_age_preference: suggestion.suggested_max_age
          }

    error.value = null
    try {
      await apiClient.patch('/profile', patch)
    } catch (err) {
      error.value = err.response?.data?.detail || '更新偏好失败'
      throw err
    }

    expandSuggestions.value = []
    return browseCandidates()
  }

  /**
   * 喜欢某个用户
   * @param {string} userId - 用户 ID
   * @param {Object|null} sourceCard - 发起喜欢的卡片资料（谁喜欢我页传入；
   *   探索卡堆不用传，预设取 currentCandidate），配对成功时用于弹窗显示
   * @returns {Object} { liked, is_match, match_id? }（对齐后端 LikeResponse）
   */
  const likeUser = async (userId, sourceCard = null) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.post(`/discovery/like/${userId}`)
      const result = response.data

      // 如果配对成功，保存配对用户资讯用于显示弹窗
      if (result.is_match) {
        lastMatchedUser.value = sourceCard || currentCandidate.value
        // 重新取得配对列表
        await fetchMatches()
      }

      // 候选人移除改由呼叫端在退场动画结束后呼叫 removeCurrentCandidate()
      return result
    } catch (err) {
      const detail = err.response?.data?.detail
      if (err.response?.status === 429 && typeof detail === 'object') {
        error.value = detail.message || '今日喜欢次数已达上限'
      } else {
        error.value = typeof detail === 'string' ? detail : '操作失败'
      }
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 跳过某个用户
   * @param {string} userId - 用户 ID
   */
  const passUser = async (userId) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.post(`/discovery/pass/${userId}`)

      // 从卡堆跳过时记住这张卡，供 Rewind 撤销（谁喜欢我页的跳过不进卡堆，不记）
      if (currentCandidate.value?.user_id === userId) {
        lastPassedCandidate.value = currentCandidate.value
      }

      // 候选人移除改由呼叫端在退场动画结束后呼叫 removeCurrentCandidate()
      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '操作失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 撤销上一次跳过（Rewind）
   * 删除后端跳过记录并把该候选人放回卡堆顶端。
   * 后端回 404（记录已被清理）视同成功——对方本来就不再被排除。
   * @returns {Object|null} 被撤销的候选人卡片，无可撤销时回 null
   */
  const rewindLastPass = async () => {
    const card = lastPassedCandidate.value
    if (!card) return null

    error.value = null
    try {
      await apiClient.delete(`/discovery/pass/${card.user_id}`)
    } catch (err) {
      if (err.response?.status !== 404) {
        error.value = err.response?.data?.detail || '撤销失败'
        throw err
      }
    }

    // 放回卡堆顶端
    candidates.value.unshift(card)
    currentCandidate.value = card
    lastPassedCandidate.value = null
    return card
  }

  /**
   * 取得谁喜欢我列表
   * 从这页按喜欢必定触发配对（对方已喜欢我）
   */
  const fetchLikesYou = async () => {
    likesYouLoading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/discovery/likes-you')
      likesYou.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得谁喜欢我列表'
      throw err
    } finally {
      likesYouLoading.value = false
    }
  }

  /**
   * 从谁喜欢我列表移除指定用户（回喜欢或跳过后呼叫）
   * @param {string} userId - 用户 ID
   */
  const removeFromLikesYou = (userId) => {
    likesYou.value = likesYou.value.filter((card) => card.user_id !== userId)
  }

  /**
   * 取得配对列表
   */
  const fetchMatches = async () => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/discovery/matches')
      matches.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得配对列表'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取消配对
   * @param {string} matchId - 配对 ID
   */
  const unmatch = async (matchId) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.delete(`/discovery/unmatch/${matchId}`)

      // 从列表中移除
      matches.value = matches.value.filter((m) => m.match_id !== matchId)

      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '取消配对失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 移除当前候选人并切换到下一个
   */
  const removeCurrentCandidate = () => {
    if (candidates.value.length > 0) {
      candidates.value.shift()
      currentCandidate.value = candidates.value[0] || null
    }
  }

  /**
   * 清除上次配对成功的用户（关闭弹窗后调用）
   */
  const clearLastMatch = () => {
    lastMatchedUser.value = null
  }

  /**
   * 清除错误讯息
   */
  const clearError = () => {
    error.value = null
  }

  /**
   * 重置 Store
   */
  const $reset = () => {
    candidates.value = []
    matches.value = []
    currentCandidate.value = null
    loading.value = false
    error.value = null
    lastMatchedUser.value = null
    expandSuggestions.value = []
    suggestionsLoading.value = false
    likesYou.value = []
    likesYouLoading.value = false
    lastPassedCandidate.value = null
  }

  return {
    // State
    candidates,
    matches,
    currentCandidate,
    loading,
    error,
    lastMatchedUser,
    expandSuggestions,
    suggestionsLoading,
    likesYou,
    likesYouLoading,
    lastPassedCandidate,

    // Getters
    hasCandidates,
    hasMatches,
    matchCount,
    hasLikesYou,
    canRewind,

    // Actions
    browseCandidates,
    fetchExpandSuggestions,
    applyExpandSuggestion,
    likeUser,
    passUser,
    rewindLastPass,
    fetchLikesYou,
    removeFromLikesYou,
    fetchMatches,
    unmatch,
    removeCurrentCandidate,
    clearLastMatch,
    clearError,
    $reset
  }
})
