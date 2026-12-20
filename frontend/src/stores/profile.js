/**
 * Profile Store
 * 管理个人档案相关状态和 API 呼叫
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient from '@/api/client'

export const useProfileStore = defineStore('profile', () => {
  // State
  const profile = ref(null)
  const interestTags = ref([])
  const loading = ref(false)
  const error = ref(null)

  // Getters
  const hasProfile = computed(() => profile.value !== null)
  const isProfileComplete = computed(() => profile.value?.is_complete || false)
  const profilePhotos = computed(() => profile.value?.photos || [])
  // 驳回照片实体档案已删除，url 会 404，展示面一律使用此清单
  const visiblePhotos = computed(() =>
    profilePhotos.value.filter((p) => p.moderation_status !== 'REJECTED')
  )
  const rejectedPhotosCount = computed(
    () => profilePhotos.value.length - visiblePhotos.value.length
  )
  const profileInterests = computed(() => profile.value?.interests || [])
  const profilePicture = computed(() => {
    const photos = visiblePhotos.value
    const mainPhoto = photos.find((p) => p.is_profile_picture)
    return mainPhoto?.url || photos[0]?.url || null
  })

  /**
   * 取得自己的个人档案
   */
  const fetchProfile = async () => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.get('/profile')
      profile.value = response.data
      return response.data
    } catch (err) {
      if (err.response?.status === 404) {
        // 档案不存在是正常情况
        profile.value = null
      } else {
        error.value = err.response?.data?.detail || '无法取得个人档案'
        throw err
      }
    } finally {
      loading.value = false
    }
  }

  /**
   * 建立个人档案
   * @param {Object} data - 档案资料
   * @param {string} data.display_name - 显示名称
   * @param {string} data.gender - 性别 ('male', 'female', 'non_binary', 'prefer_not_to_say')
   * @param {string} data.bio - 个人简介
   * @param {Object} data.location - 地理位置 { latitude, longitude, location_name }
   */
  const createProfile = async (data) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.post('/profile', data)
      profile.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '建立个人档案失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 更新个人档案
   * @param {Object} data - 要更新的栏位
   */
  const updateProfile = async (data) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.patch('/profile', data)
      profile.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '更新个人档案失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 更新兴趣标签
   * @param {Array<string>} interestIds - 兴趣标签 ID 阵列 (3-10 个)
   */
  const updateInterests = async (interestIds) => {
    loading.value = true
    error.value = null
    try {
      const response = await apiClient.put('/profile/interests', {
        interest_ids: interestIds
      })
      profile.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '更新兴趣标签失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 上传照片
   * @param {File} file - 图片档案
   */
  const uploadPhoto = async (file) => {
    loading.value = true
    error.value = null
    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await apiClient.post('/profile/photos', formData, {
        headers: {
          'Content-Type': 'multipart/form-data'
        }
      })

      // 重新取得完整档案以更新照片列表
      await fetchProfile()
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '上传照片失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 删除照片
   * @param {string} photoId - 照片 ID
   */
  const deletePhoto = async (photoId) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.delete(`/profile/photos/${photoId}`)
      // 重新取得完整档案以更新照片列表
      await fetchProfile()
    } catch (err) {
      error.value = err.response?.data?.detail || '删除照片失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 调整照片顺序
   * @param {Array<string>} photoIds - 照片 ID 阵列，按新顺序排列
   */
  const reorderPhotos = async (photoIds) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.put('/profile/photos/order', {
        photo_ids: photoIds
      })
      // 重新取得完整档案以更新照片列表
      await fetchProfile()
    } catch (err) {
      error.value = err.response?.data?.detail || '调整顺序失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 设定主头像
   * @param {string} photoId - 照片 ID
   */
  const setProfilePicture = async (photoId) => {
    loading.value = true
    error.value = null
    try {
      await apiClient.put(`/profile/photos/${photoId}/primary`)
      // 重新取得完整档案以更新照片列表
      await fetchProfile()
    } catch (err) {
      error.value = err.response?.data?.detail || '设定主头像失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得所有兴趣标签
   * @param {string} category - 可选的分类筛选
   */
  const fetchInterestTags = async (category = null) => {
    loading.value = true
    error.value = null
    try {
      const params = category ? { category } : {}
      const response = await apiClient.get('/profile/interest-tags', { params })
      interestTags.value = response.data
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得兴趣标签'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 依分类分组兴趣标签
   */
  const getTagsByCategory = computed(() => {
    const grouped = {}
    interestTags.value.forEach((tag) => {
      if (!grouped[tag.category]) {
        grouped[tag.category] = []
      }
      grouped[tag.category].push(tag)
    })
    return grouped
  })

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
    profile.value = null
    interestTags.value = []
    loading.value = false
    error.value = null
  }

  return {
    // State
    profile,
    interestTags,
    loading,
    error,

    // Getters
    hasProfile,
    isProfileComplete,
    profilePhotos,
    visiblePhotos,
    rejectedPhotosCount,
    profileInterests,
    profilePicture,
    getTagsByCategory,

    // Actions
    fetchProfile,
    createProfile,
    updateProfile,
    updateInterests,
    uploadPhoto,
    deletePhoto,
    reorderPhotos,
    setProfilePicture,
    fetchInterestTags,
    clearError,
    $reset
  }
})
