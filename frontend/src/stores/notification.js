/**
 * Notification Store
 * 管理即时通知状态（含持久化）
 *
 * ========== 实作三种通知类型 ==========
 * 1. notification_message - 新讯息通知（接收者不在聊天室时）
 * 2. notification_match - 新配对通知（互相喜欢时）
 * 3. notification_liked - 有人喜欢你通知（单方喜欢时）
 * ========================================
 *
 * ========== API 端点 ==========
 * GET  /api/notifications         - 取得通知列表（分页）
 * GET  /api/notifications/unread-count - 取得未读数量
 * PUT  /api/notifications/{id}/read    - 标记单个为已读
 * PUT  /api/notifications/read-all     - 标记全部已读
 * PUT  /api/notifications/read-by-match/{match_id} - 标记指定配对的讯息通知为已读
 * DELETE /api/notifications/{id}       - 删除单个通知
 * ==============================
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useWebSocketStore } from './websocket'
import { useChatStore } from './chat'
import { logger } from '@/utils/logger'
import apiClient from '@/api/client'

// 通知类型常量
export const NotificationType = {
  // 【通知类型 1】新讯息通知
  NEW_MESSAGE: 'notification_message',
  // 【通知类型 2】新配对通知
  NEW_MATCH: 'notification_match',
  // 【通知类型 3】有人喜欢你通知
  SOMEONE_LIKED_YOU: 'notification_liked'
}

export const useNotificationStore = defineStore('notification', () => {
  // State
  const notifications = ref([]) // 通知列表
  const loading = ref(false)

  // Getters
  /**
   * 未读通知数量
   */
  const unreadCount = computed(() => {
    return notifications.value.filter((n) => !n.read).length
  })

  /**
   * 最近通知（用于下拉列表显示，最多 20 笔）
   */
  const recentNotifications = computed(() => {
    return notifications.value.slice(0, 20)
  })

  /**
   * 取得通知图示类型（用于 UI 显示）
   * @param {string} type - 通知类型
   * @returns {string} 图示名称
   */
  const getNotificationIcon = (type) => {
    switch (type) {
      case NotificationType.NEW_MESSAGE:
        return 'ChatbubbleEllipses'
      case NotificationType.NEW_MATCH:
        return 'Heart'
      case NotificationType.SOMEONE_LIKED_YOU:
        return 'PersonAdd'
      default:
        return 'Notifications'
    }
  }

  /**
   * 新增通知
   * @param {object} notification - 通知资料
   */
  const addNotification = (notification) => {
    const newNotification = {
      // 优先使用传入的 ID（资料库 ID），否则生成临时 ID
      id: notification.id || Date.now().toString() + Math.random().toString(36).substr(2, 9),
      ...notification,
      read: false,
      createdAt: new Date()
    }

    // 插入到列表开头
    notifications.value.unshift(newNotification)

    // 限制通知数量（最多保留 100 笔）
    if (notifications.value.length > 100) {
      notifications.value = notifications.value.slice(0, 100)
    }

    logger.debug('[Notification] Added:', newNotification.type)
    return newNotification
  }

  /**
   * 【通知类型 1】处理新讯息通知
   * @param {object} data - WebSocket 讯息资料
   */
  const handleMessageNotification = (data) => {
    logger.debug('[Notification] Received notification_message:', data)

    addNotification({
      id: data.notification_id, // 使用资料库通知 ID
      type: NotificationType.NEW_MESSAGE,
      title: `${data.sender_name} 发送了讯息`,
      content: data.preview || '新讯息',
      data: {
        matchId: data.match_id,
        senderId: data.sender_id
      },
      timestamp: data.timestamp,
      fromAPI: !!data.notification_id // 有资料库 ID 则标记为 API 来源
    })

    // 同时更新 ChatList 的未读计数
    const chatStore = useChatStore()
    const conv = chatStore.conversations.find((c) => c.match_id === data.match_id)
    if (conv) {
      conv.unread_count = (conv.unread_count || 0) + 1
      conv.last_message = {
        content: data.preview,
        sent_at: data.timestamp,
        sender_id: data.sender_id
      }
      // 将对话移到列表顶部
      chatStore.conversations = [
        conv,
        ...chatStore.conversations.filter((c) => c.match_id !== data.match_id)
      ]
      logger.debug('[Notification] Updated conversation unread_count:', conv.unread_count)
    }
  }

  /**
   * 【通知类型 2】处理新配对通知
   * @param {object} data - WebSocket 讯息资料
   */
  const handleMatchNotification = (data) => {
    logger.debug('[Notification] Received notification_match:', data)

    addNotification({
      id: data.notification_id, // 使用资料库通知 ID
      type: NotificationType.NEW_MATCH,
      title: '恭喜！你有新配对',
      content: `你和 ${data.matched_user_name} 互相喜欢！`,
      data: {
        matchId: data.match_id,
        userId: data.matched_user_id,
        userName: data.matched_user_name,
        userAvatar: data.matched_user_avatar
      },
      timestamp: data.timestamp,
      fromAPI: !!data.notification_id // 有资料库 ID 则标记为 API 来源
    })
  }

  /**
   * 【通知类型 3】处理有人喜欢你通知
   * @param {object} data - WebSocket 讯息资料
   */
  const handleLikedNotification = (data) => {
    logger.debug('[Notification] Received notification_liked:', data)

    addNotification({
      id: data.notification_id, // 使用资料库通知 ID
      type: NotificationType.SOMEONE_LIKED_YOU,
      title: '有人喜欢你',
      content: '有人对你表示好感，快去看看是谁吧！',
      data: {}, // 通知本身不透露是谁喜欢，点击导向谁喜欢我页揭晓
      timestamp: data.timestamp,
      fromAPI: !!data.notification_id // 有资料库 ID 则标记为 API 来源
    })
  }

  /**
   * 初始化通知监听器
   * 注册 WebSocket 讯息处理器
   * @returns {function} 取消注册函数
   */
  const initNotificationListeners = () => {
    const wsStore = useWebSocketStore()

    // 注册三种通知类型的处理器
    const unsubscribers = [
      // 【通知类型 1】新讯息通知
      wsStore.onMessage('notification_message', handleMessageNotification),
      // 【通知类型 2】新配对通知
      wsStore.onMessage('notification_match', handleMatchNotification),
      // 【通知类型 3】有人喜欢你通知
      wsStore.onMessage('notification_liked', handleLikedNotification)
    ]

    logger.log('[Notification] Listeners initialized for 3 notification types')

    // 返回取消注册函数
    return () => {
      unsubscribers.forEach((unsub) => unsub())
      logger.log('[Notification] Listeners unregistered')
    }
  }

  /**
   * 标记单个通知为已读
   * @param {string} notificationId - 通知 ID
   */
  const markAsRead = (notificationId) => {
    const notification = notifications.value.find((n) => n.id === notificationId)
    if (notification && !notification.read) {
      notification.read = true
      logger.debug('[Notification] Marked as read:', notificationId)
    }
  }

  /**
   * 标记所有通知为已读
   */
  const markAllAsRead = () => {
    let count = 0
    notifications.value.forEach((n) => {
      if (!n.read) {
        n.read = true
        count++
      }
    })
    logger.debug('[Notification] Marked all as read:', count)
  }

  /**
   * 移除单个通知
   * @param {string} notificationId - 通知 ID
   */
  const removeNotification = (notificationId) => {
    const index = notifications.value.findIndex((n) => n.id === notificationId)
    if (index > -1) {
      notifications.value.splice(index, 1)
      logger.debug('[Notification] Removed:', notificationId)
    }
  }

  /**
   * 标记指定配对的讯息通知为已读
   * 当用户进入聊天室时调用，同步清除对应的通知
   * @param {string} matchId - 配对 ID
   */
  const markMessageNotificationsAsReadByMatchId = (matchId) => {
    let count = 0
    notifications.value.forEach((n) => {
      // 只处理讯息类型的通知，且 matchId 匹配
      // 注意：WebSocket 通知用 camelCase (matchId)，API 通知用 snake_case (match_id)
      const notificationMatchId = n.data?.matchId || n.data?.match_id
      if (n.type === NotificationType.NEW_MESSAGE && !n.read && notificationMatchId === matchId) {
        n.read = true
        count++
      }
    })
    if (count > 0) {
      logger.debug(
        '[Notification] Marked message notifications as read for match:',
        matchId,
        'count:',
        count
      )
    }
  }

  /**
   * 清空所有通知
   */
  const clearAll = () => {
    notifications.value = []
    logger.debug('[Notification] Cleared all')
  }

  // ========== API 方法（持久化） ==========

  /**
   * 从 API 载入通知
   * @param {object} options - 查询选项
   * @param {number} options.limit - 每页数量（预设 20）
   * @param {number} options.offset - 偏移量（预设 0）
   * @param {boolean} options.unreadOnly - 只取未读（预设 false）
   */
  const fetchNotifications = async (options = {}) => {
    const { limit = 20, offset = 0, unreadOnly = false } = options

    loading.value = true
    try {
      const params = new URLSearchParams()
      params.append('limit', limit)
      params.append('offset', offset)
      if (unreadOnly) params.append('unread_only', 'true')

      const response = await apiClient.get(`/notifications?${params.toString()}`)
      const data = response.data

      // 将 API 回应转换为前端格式
      const apiNotifications = data.notifications.map((n) => ({
        id: n.id,
        type: n.type,
        title: n.title,
        content: n.content,
        data: n.data || {},
        read: n.is_read,
        createdAt: new Date(n.created_at),
        // 用于区分 API 载入的通知和 WebSocket 即时通知
        fromAPI: true
      }))

      // 如果是第一页，覆盖现有通知；否则追加
      if (offset === 0) {
        notifications.value = apiNotifications
      } else {
        notifications.value = [...notifications.value, ...apiNotifications]
      }

      logger.debug(
        '[Notification] Fetched from API:',
        apiNotifications.length,
        'total:',
        data.total
      )
      return data
    } catch (error) {
      logger.error('[Notification] Failed to fetch:', error)
      throw error
    } finally {
      loading.value = false
    }
  }

  /**
   * 取得未读通知数量
   * @returns {Promise<number>} 未读数量
   */
  const fetchUnreadCount = async () => {
    try {
      const response = await apiClient.get('/notifications/unread-count')
      logger.debug('[Notification] Unread count from API:', response.data.unread_count)
      return response.data.unread_count
    } catch (error) {
      logger.error('[Notification] Failed to fetch unread count:', error)
      throw error
    }
  }

  /**
   * 呼叫 API 标记单个通知为已读
   * @param {string} notificationId - 通知 ID
   */
  const markAsReadAPI = async (notificationId) => {
    try {
      await apiClient.put(`/notifications/${notificationId}/read`)
      // 同步更新本地状态
      markAsRead(notificationId)
      logger.debug('[Notification] Marked as read via API:', notificationId)
    } catch (error) {
      logger.error('[Notification] Failed to mark as read:', error)
      throw error
    }
  }

  /**
   * 呼叫 API 标记全部通知为已读
   */
  const markAllAsReadAPI = async () => {
    try {
      await apiClient.put('/notifications/read-all')
      // 同步更新本地状态
      markAllAsRead()
      logger.debug('[Notification] Marked all as read via API')
    } catch (error) {
      logger.error('[Notification] Failed to mark all as read:', error)
      throw error
    }
  }

  /**
   * 呼叫 API 删除单个通知
   * @param {string} notificationId - 通知 ID
   */
  const deleteNotificationAPI = async (notificationId) => {
    try {
      await apiClient.delete(`/notifications/${notificationId}`)
      // 同步更新本地状态
      removeNotification(notificationId)
      logger.debug('[Notification] Deleted via API:', notificationId)
    } catch (error) {
      logger.error('[Notification] Failed to delete:', error)
      throw error
    }
  }

  /**
   * 呼叫 API 批量标记指定配对的讯息通知为已读
   * 当用户进入聊天室时调用，确保资料库同步更新
   * @param {string} matchId - 配对 ID
   */
  const markMessageNotificationsAsReadByMatchIdAPI = async (matchId) => {
    try {
      await apiClient.put(`/notifications/read-by-match/${matchId}`)
      // 成功后更新本地状态
      markMessageNotificationsAsReadByMatchId(matchId)
      logger.debug(
        '[Notification] Marked message notifications as read via API for match:',
        matchId
      )
    } catch (error) {
      logger.error('[Notification] Failed to mark message notifications as read:', error)
      throw error
    }
  }

  /**
   * 重置 Store
   */
  const $reset = () => {
    notifications.value = []
    loading.value = false
  }

  return {
    // State
    notifications,
    loading,

    // Getters
    unreadCount,
    recentNotifications,

    // Methods
    getNotificationIcon,
    addNotification,
    initNotificationListeners,
    markAsRead,
    markAllAsRead,
    markMessageNotificationsAsReadByMatchId,
    removeNotification,
    clearAll,
    $reset,

    // API Methods
    fetchNotifications,
    fetchUnreadCount,
    markAsReadAPI,
    markAllAsReadAPI,
    deleteNotificationAPI,
    markMessageNotificationsAsReadByMatchIdAPI,

    // Constants
    NotificationType
  }
})
