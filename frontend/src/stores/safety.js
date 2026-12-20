/**
 * Safety Store
 * 管理封锁和举报相关状态和 API 呼叫
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient from '@/api/client'

export const useSafetyStore = defineStore('safety', () => {
  // State
  const blockedUsers = ref([])
  const myReports = ref([])
  const myAppeals = ref([])
  const appealsTotal = ref(0)
  const loading = ref(false)
  const error = ref(null)

  // Getters
  const hasBlockedUsers = computed(() => blockedUsers.value.length > 0)
  const blockedUserIds = computed(() => blockedUsers.value.map((u) => u.blocked_user_id))

  /**
   * 封锁用户
   * @param {string} userId - 用户 ID
   * @param {string} reason - 封锁原因
   */
  const blockUser = async (userId, reason = null) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.post(`/safety/block/${userId}`, {
        reason
      })

      // 重新载入封锁列表
      await fetchBlockedUsers()

      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '封锁失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 解除封锁用户
   * @param {string} userId - 用户 ID
   */
  const unblockUser = async (userId) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.delete(`/safety/block/${userId}`)

      // 从列表中移除
      blockedUsers.value = blockedUsers.value.filter((u) => u.blocked_user_id !== userId)

      return true
    } catch (err) {
      error.value = err.response?.data?.detail || '解除封锁失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得封锁列表
   */
  const fetchBlockedUsers = async () => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/safety/blocked')
      blockedUsers.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得封锁列表'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 检查用户是否已被封锁
   * @param {string} userId - 用户 ID
   */
  const isBlocked = (userId) => {
    return blockedUserIds.value.includes(userId)
  }

  /**
   * 举报用户
   * @param {Object} reportData - 举报资料
   */
  const reportUser = async (reportData) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.post('/safety/report', reportData)
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '举报失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得我的举报记录
   */
  const fetchMyReports = async () => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/safety/reports')
      myReports.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得举报记录'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得我的照片申诉记录
   */
  const fetchMyAppeals = async () => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/moderation/appeals/my')
      myAppeals.value = response.data.appeals
      appealsTotal.value = response.data.total
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得申诉记录'
      throw err
    } finally {
      loading.value = false
    }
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
    blockedUsers.value = []
    myReports.value = []
    myAppeals.value = []
    appealsTotal.value = 0
    loading.value = false
    error.value = null
  }

  return {
    // State
    blockedUsers,
    myReports,
    myAppeals,
    appealsTotal,
    loading,
    error,

    // Getters
    hasBlockedUsers,
    blockedUserIds,

    // Actions
    blockUser,
    unblockUser,
    fetchBlockedUsers,
    isBlocked,
    reportUser,
    fetchMyReports,
    fetchMyAppeals,
    clearError,
    $reset
  }
})
