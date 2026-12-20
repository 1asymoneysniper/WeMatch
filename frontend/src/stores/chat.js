/**
 * Chat Store
 * 管理聊天相关状态和 API 呼叫
 *
 * 重构说明：
 * - 移除内部 WebSocket 实例，改用全域 WebSocketStore
 * - WebSocket 连接由 App.vue 统一管理
 * - 本 Store 只负责聊天业务逻辑和讯息处理器注册
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient from '@/api/client'
import { useWebSocketStore } from './websocket'
import { useUserStore } from './user'
import { useNotificationStore } from './notification'
import { logger } from '@/utils/logger'

export const useChatStore = defineStore('chat', () => {
  // 使用全域 WebSocket Store（不再自己创建实例）
  const wsStore = useWebSocketStore()

  // State
  const conversations = ref([]) // 对话列表
  const messages = ref({}) // matchId -> messages array
  const currentMatchId = ref(null)
  const loading = ref(false)
  const error = ref(null)
  const typingUsers = ref({}) // matchId -> userId (正在打字的用户)

  // Getters
  const currentConversation = computed(() => {
    return conversations.value.find((c) => c.match_id === currentMatchId.value)
  })

  const currentMessages = computed(() => {
    if (!currentMatchId.value) return []
    return messages.value[currentMatchId.value] || []
  })

  const unreadCount = computed(() => {
    return conversations.value.reduce((sum, conv) => sum + conv.unread_count, 0)
  })

  const isTyping = computed(() => {
    if (!currentMatchId.value) return false
    return !!typingUsers.value[currentMatchId.value]
  })

  /**
   * 初始化聊天讯息处理器
   *
   * 重构说明：
   * - 不再负责 WebSocket 连接（由 App.vue 统一管理）
   * - 只负责注册聊天相关的讯息处理器
   * - 返回取消注册函数，供组件卸载时调用
   *
   * @returns {function} 取消注册所有处理器的函数
   */
  const initChatHandlers = () => {
    // 注册讯息处理器
    const unsubscribers = [
      wsStore.onMessage('new_message', handleNewMessage),
      wsStore.onMessage('typing', handleTypingIndicator),
      wsStore.onMessage('read_receipt', handleReadReceipt),
      wsStore.onMessage('message_deleted', handleMessageDeleted)
    ]

    logger.debug('[ChatStore] Chat handlers registered')

    // 返回取消注册函数
    return () => {
      unsubscribers.forEach((unsub) => unsub())
      logger.debug('[ChatStore] Chat handlers unregistered')
    }
  }

  /**
   * 获取对话列表
   *
   * 优化：保留本地已读状态，避免时序竞争问题
   * - 当用户进入聊天室后，本地 unread_count 会被设为 0
   * - 但 WebSocket read_receipt 可能还没处理完成
   * - 如果此时重新载入，后端返回的 unread_count 可能还是旧值
   * - 因此需要保留本地已设为 0 的状态
   */
  const fetchConversations = async () => {
    loading.value = true
    error.value = null
    try {
      // 记录本地已标记为已读的对话（unread_count = 0）
      const localReadConversations = new Set(
        conversations.value.filter((c) => c.unread_count === 0).map((c) => c.match_id)
      )

      const response = await apiClient.get('/messages/conversations')
      const newConversations = response.data

      // 合并：保留本地已读状态
      // 如果本地 unread_count 是 0，但后端返回非 0，保留本地的 0
      // （因为用户已经看过了，只是 WebSocket 还没同步完成）
      newConversations.forEach((conv) => {
        if (localReadConversations.has(conv.match_id) && conv.unread_count > 0) {
          logger.debug('[Chat] Preserving local read state for:', conv.match_id)
          conv.unread_count = 0
        }
      })

      conversations.value = newConversations
      return newConversations
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得对话列表'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 获取聊天记录 (Cursor-based pagination)
   *
   * @param {string} matchId - 配对 ID
   * @param {string|null} beforeId - Cursor: 载入比此讯息 ID 更早的讯息
   * @param {number} limit - 每次载入数量
   * @returns {Promise<Object>} API 回应 (含 messages, has_more, next_cursor, total)
   *
   * 使用方式：
   * - 初次载入：fetchChatHistory(matchId) - 取最新 50 条
   * - 载入更多：fetchChatHistory(matchId, next_cursor) - 取更早的讯息
   */
  const fetchChatHistory = async (matchId, beforeId = null, limit = 50) => {
    loading.value = true
    error.value = null
    try {
      const params = { limit }
      if (beforeId) {
        params.before_id = beforeId
      }

      const response = await apiClient.get(`/messages/matches/${matchId}/messages`, {
        params
      })

      if (beforeId) {
        // 载入更多历史讯息：将历史讯息插入到开头
        // response.data.messages 是正序（旧的在前）
        const existingMessages = messages.value[matchId] || []
        messages.value[matchId] = [...response.data.messages, ...existingMessages]
      } else {
        // 初次载入：直接覆盖（API 是权威来源）
        messages.value[matchId] = response.data.messages
      }

      logger.debug('[Chat] Fetched messages:', {
        matchId,
        beforeId,
        count: response.data.messages.length,
        hasMore: response.data.has_more,
        nextCursor: response.data.next_cursor
      })

      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '无法取得聊天记录'
      throw err
    } finally {
      loading.value = false
    }
  }

  /**
   * 发送讯息
   */
  const sendMessage = async (matchId, content, messageType = 'TEXT') => {
    if (!content.trim()) {
      return
    }

    try {
      // 透过全域 WebSocket Store 发送
      const success = wsStore.sendChatMessage(matchId, content, messageType)

      if (!success) {
        throw new Error('WebSocket 未连接')
      }

      // 讯息会透过 WebSocket 的 new_message 事件返回并加入到列表中
    } catch (err) {
      error.value = err.message || '发送讯息失败'
      throw err
    }
  }

  /**
   * 标记讯息为已读（使用 WebSocket 即时处理）
   *
   * 重构说明：
   * - 改为只用 WebSocket 处理已读回条（业界标准做法）
   * - WebSocket 即时性更好，适合聊天场景
   * - 避免 REST API 和 WebSocket 的重复处理和竞争条件
   * - 参考：WhatsApp、Telegram 都只用 WebSocket 处理即时已读状态
   */
  const markAsRead = async (messageIds) => {
    if (!messageIds || messageIds.length === 0) {
      return
    }

    // 只通过全域 WebSocket Store 发送已读回条
    // 后端会标记资料库并通知对方
    messageIds.forEach((msgId) => {
      wsStore.sendReadReceipt(msgId)
    })

    logger.debug('[Chat] Sent read receipts via WebSocket:', messageIds)
  }

  /**
   * 标记对话中所有未读讯息为已读
   *
   * 优化：无论有没有未读讯息，都将本地 unread_count 设为 0
   * 因为用户进入聊天室就表示已经看到所有讯息
   */
  const markConversationAsRead = async (matchId) => {
    // 先更新本地对话列表的未读数（无论如何都设为 0）
    // 这确保用户离开聊天室后看到的是已读状态
    const conv = conversations.value.find((c) => c.match_id === matchId)
    if (conv && conv.unread_count > 0) {
      conv.unread_count = 0
      logger.debug('[Chat] Set conversation unread_count to 0:', matchId)
    }

    // 如果有讯息，发送已读回条
    if (!messages.value[matchId]) return

    const unreadMessages = messages.value[matchId]
      .filter((m) => !m.is_read && m.sender_id !== currentUserId())
      .map((m) => m.id)

    if (unreadMessages.length > 0) {
      await markAsRead(unreadMessages)
    }
  }

  /**
   * 删除讯息
   */
  const deleteMessage = async (messageId) => {
    try {
      await apiClient.delete(`/messages/${messageId}`)

      // 从本地状态移除（使用 filter 创建新阵列触发 Vue 响应式）
      for (const matchId in messages.value) {
        const index = messages.value[matchId].findIndex((m) => m.id === messageId)
        if (index > -1) {
          messages.value[matchId] = messages.value[matchId].filter((m) => m.id !== messageId)
          break
        }
      }
    } catch (err) {
      error.value = err.response?.data?.detail || '删除讯息失败'
      throw err
    }
  }

  /**
   * 上传聊天图片
   * @param {string} matchId - 配对 ID
   * @param {File} file - 图片档案
   * @returns {Promise<Object>} 上传结果 (含 image_url, thumbnail_url, width, height, is_gif)
   */
  const uploadChatImage = async (matchId, file) => {
    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await apiClient.post(`/messages/matches/${matchId}/upload-image`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })

      logger.debug('[Chat] Image uploaded:', response.data)
      return response.data
    } catch (err) {
      error.value = err.response?.data?.detail || '上传图片失败'
      throw err
    }
  }

  /**
   * 发送图片讯息
   * @param {string} matchId - 配对 ID
   * @param {Object} imageData - 图片资料 (来自 uploadChatImage)
   */
  const sendImageMessage = async (matchId, imageData) => {
    const content = JSON.stringify({
      image_url: imageData.image_url,
      thumbnail_url: imageData.thumbnail_url,
      width: imageData.width,
      height: imageData.height
    })

    const messageType = imageData.is_gif ? 'GIF' : 'IMAGE'

    try {
      await sendMessage(matchId, content, messageType)
      logger.debug('[Chat] Image message sent:', { matchId, messageType })
    } catch (err) {
      error.value = err.message || '发送图片讯息失败'
      throw err
    }
  }

  /**
   * 发送打字指示器
   */
  const sendTyping = (matchId, isTyping) => {
    wsStore.sendTypingIndicator(matchId, isTyping)
  }

  /**
   * 加入配对聊天室
   * @returns {Promise<Object>} API 回应 (含 has_more, next_cursor 供前端分页使用)
   */
  const joinMatchRoom = async (matchId) => {
    currentMatchId.value = matchId
    wsStore.joinMatch(matchId)

    // 每次进入聊天室都重新载入最新讯息
    // 这确保用户能看到离开期间的新讯息
    const result = await fetchChatHistory(matchId)

    // 调用后端 API 标记所有未读讯息为已读（包括因分页未载入的旧讯息）
    // 这是关键修正：确保资料库中的 is_read 被正确更新
    try {
      await apiClient.post(`/messages/matches/${matchId}/read-all`)
      logger.debug('[Chat] Marked all messages as read via API:', matchId)
    } catch (err) {
      logger.error('[Chat] Failed to mark all messages as read:', err)
    }

    // 更新本地对话列表的未读数
    const conv = conversations.value.find((c) => c.match_id === matchId)
    if (conv && conv.unread_count > 0) {
      conv.unread_count = 0
    }

    // 发送 WebSocket 已读回条（通知对方）
    await markConversationAsRead(matchId)

    // 同步清除对应的讯息通知（让通知铃铛数字也减少，并持久化到资料库）
    const notificationStore = useNotificationStore()
    await notificationStore.markMessageNotificationsAsReadByMatchIdAPI(matchId)

    // 返回结果供前端使用 cursor 资讯
    return result
  }

  /**
   * 离开配对聊天室
   */
  const leaveMatchRoom = () => {
    if (currentMatchId.value) {
      wsStore.leaveMatch(currentMatchId.value)
      currentMatchId.value = null
    }
  }

  /**
   * 处理新讯息事件
   */
  const handleNewMessage = async (data) => {
    const message = data.message
    const matchId = message.match_id

    logger.debug('[Chat] Received new message:', {
      matchId,
      messageId: message.id,
      messageType: message.message_type
    })

    // 确保该配对的讯息阵列存在，使用解构赋值确保响应式
    if (!messages.value[matchId]) {
      messages.value = {
        ...messages.value,
        [matchId]: []
      }
    }

    // 检查是否已存在 (避免重复)
    const exists = messages.value[matchId].some((m) => m.id === message.id)
    if (!exists) {
      // 使用解构赋值更新阵列，确保响应式更新
      messages.value[matchId] = [...messages.value[matchId], message]
      logger.debug('[Chat] Message added to store:', {
        matchId,
        totalMessages: messages.value[matchId].length
      })
    } else {
      logger.debug('[Chat] Message already exists, skipping')
    }

    // 更新对话列表中的最后一条讯息
    const conv = conversations.value.find((c) => c.match_id === matchId)
    if (conv) {
      conv.last_message = message

      // 处理未读计数和已读标记
      if (message.sender_id !== currentUserId()) {
        // 如果在当前聊天室，立即标记为已读
        if (matchId === currentMatchId.value) {
          // 立即标记这条讯息为已读
          await markAsRead([message.id])
        } else {
          // 不在当前聊天室，增加未读计数
          conv.unread_count = (conv.unread_count || 0) + 1
        }
      }

      // 将对话移到列表顶部
      conversations.value = [conv, ...conversations.value.filter((c) => c.match_id !== matchId)]
    }
  }

  /**
   * 处理打字指示器
   */
  const handleTypingIndicator = (data) => {
    logger.debug('[Chat] Received typing indicator:', data)
    const { match_id, user_id, is_typing } = data

    if (is_typing) {
      // 使用 spread operator 创建新物件以触发 Vue 响应式更新
      typingUsers.value = { ...typingUsers.value, [match_id]: user_id }
      logger.debug('[Chat] User typing:', { match_id, user_id })
      // 3 秒后自动清除
      setTimeout(() => {
        if (typingUsers.value[match_id] === user_id) {
          // 使用解构移除属性并创建新物件
          const { [match_id]: _, ...rest } = typingUsers.value
          typingUsers.value = rest
          logger.debug('[Chat] Typing timeout cleared')
        }
      }, 3000)
    } else {
      // 使用解构移除属性并创建新物件
      const { [match_id]: _, ...rest } = typingUsers.value
      typingUsers.value = rest
      logger.debug('[Chat] Typing stopped')
    }
  }

  /**
   * 处理已读回条
   */
  const handleReadReceipt = (data) => {
    logger.debug('[Chat] Received read receipt:', data)
    const { message_id, read_at } = data

    // 更新讯息状态（使用 map 创建新阵列触发 Vue 响应式）
    for (const matchId in messages.value) {
      const messageIndex = messages.value[matchId].findIndex((m) => m.id === message_id)
      if (messageIndex > -1) {
        // 创建新阵列以触发 Vue 响应式更新
        messages.value[matchId] = messages.value[matchId].map((m, index) =>
          index === messageIndex ? { ...m, is_read: read_at } : m
        )
        logger.debug('[Chat] Message marked as read:', message_id)
        break
      }
    }
  }

  /**
   * 处理讯息删除事件（来自 WebSocket）
   */
  const handleMessageDeleted = (data) => {
    const { message_id, match_id } = data

    logger.debug('[Chat] Received message_deleted event:', data)

    // 从本地状态移除讯息（使用 filter 创建新阵列触发 Vue 响应式）
    if (messages.value[match_id]) {
      const before = messages.value[match_id].length
      messages.value[match_id] = messages.value[match_id].filter((m) => m.id !== message_id)
      if (messages.value[match_id].length < before) {
        logger.debug('[Chat] Message removed from local state:', message_id)
      }
    }
  }

  /**
   * 获取当前用户 ID (从 user store)
   */
  const currentUserId = () => {
    const userStore = useUserStore()
    return userStore.user?.id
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
    conversations.value = []
    messages.value = {}
    currentMatchId.value = null
    loading.value = false
    error.value = null
    typingUsers.value = {}
    // 不再由 Chat Store 管理 WebSocket 连接
  }

  return {
    // State
    conversations,
    messages,
    currentMatchId,
    loading,
    error,
    typingUsers,

    // Getters
    currentConversation,
    currentMessages,
    unreadCount,
    isTyping,

    // WebSocket（全域 Store 参考）
    wsStore,
    initChatHandlers,

    // Actions
    fetchConversations,
    fetchChatHistory,
    sendMessage,
    markAsRead,
    markConversationAsRead,
    deleteMessage,
    uploadChatImage,
    sendImageMessage,
    sendTyping,
    joinMatchRoom,
    leaveMatchRoom,
    clearError,
    $reset
  }
})
