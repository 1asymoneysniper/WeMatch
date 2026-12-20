/**
 * 全域 WebSocket Store
 *
 * 管理全域 WebSocket 连接，在用户认证状态变化时自动连接/断开
 * 提供统一的讯息处理器注册机制
 */
import { defineStore } from 'pinia'
import { ref, computed, watch } from 'vue'
import { useUserStore } from './user'
import { logger } from '@/utils/logger'
import { getWebSocketUrl } from '@/config'
import { refreshAuthToken, handleSessionExpired } from '@/api/client'
import { isJwtExpired } from '@/utils/jwt'

// WebSocket 连接状态
export const ConnectionState = {
  DISCONNECTED: 'disconnected',
  CONNECTING: 'connecting',
  CONNECTED: 'connected',
  RECONNECTING: 'reconnecting'
}

export const useWebSocketStore = defineStore('websocket', () => {
  // State
  const socket = ref(null)
  const connectionState = ref(ConnectionState.DISCONNECTED)
  const reconnectAttempts = ref(0)
  const maxReconnectAttempts = 10 // 增加重试次数
  const baseReconnectDelay = 1000
  // Access token 剩余效期低于此秒数就先刷新，避免送达伺服器时刚好过期
  const tokenExpiryLeewaySeconds = 30

  // 使用普通 Map（不用 ref 包裹，避免序列化问题）
  // 这个 Map 不需要响应式，因为它只在内部使用
  const messageHandlers = new Map()

  // 储存正在进行的连接 Promise（避免重复连接）
  let connectingPromise = null
  let reconnectTimer = null
  // 上次连线在认证阶段被伺服器拒绝（token 过期/撤销），下次连线前强制刷新 token
  let forceTokenRefresh = false

  // Getters
  const isConnected = computed(() => connectionState.value === ConnectionState.CONNECTED)
  const isConnecting = computed(
    () =>
      connectionState.value === ConnectionState.CONNECTING ||
      connectionState.value === ConnectionState.RECONNECTING
  )

  /**
   * 指数退避重连延迟
   * @returns {number} 延迟毫秒数
   */
  const getReconnectDelay = () => {
    return Math.min(baseReconnectDelay * Math.pow(2, reconnectAttempts.value), 30000)
  }

  /**
   * 取得可用于 WebSocket 认证的 access token
   *
   * localStorage / Pinia 中的 access token 效期只有 30 分钟，闲置后重连时很可能已过期。
   * 已过期（或上次认证被伺服器拒绝）就先以 HttpOnly Cookie 中的 refresh token 静默换新，
   * 再拿新的 token 去连线，避免反覆用过期 token 重试到放弃。
   *
   * @param {object} userStore - user store
   * @returns {Promise<string>} 可用的 access token
   */
  const ensureFreshToken = async (userStore) => {
    const token = userStore.accessToken
    if (!forceTokenRefresh && !isJwtExpired(token, tokenExpiryLeewaySeconds)) {
      return token
    }

    logger.log('[GlobalWS] Access token expired or rejected, refreshing before connect...')
    const response = await refreshAuthToken()
    forceTokenRefresh = false
    // refreshAuthToken 会透过 'token-refreshed' 事件同步 user store，这里直接取回应值最保险
    return response.data.access_token
  }

  /**
   * 开启 WebSocket 并完成首次讯息认证
   *
   * @param {string} token - access token
   * @param {string} userId - 用户 ID
   * @returns {Promise<void>} 认证成功时 resolve；认证失败、连线关闭或超时时 reject
   */
  const openSocket = (token, userId) => {
    return new Promise((resolve, reject) => {
      let authTimeout = null
      let authenticated = false

      const wsUrl = getWebSocketUrl()
      logger.log(`[GlobalWS] Connecting to ${wsUrl}...`)

      socket.value = new WebSocket(wsUrl)

      // 连接成功后立即发送认证讯息
      socket.value.onopen = () => {
        logger.log('[GlobalWS] Connected, sending auth...')

        if (!socket.value) {
          logger.error('[GlobalWS] Socket closed before auth')
          reject(new Error('WebSocket closed unexpectedly'))
          return
        }

        // 发送认证讯息
        socket.value.send(
          JSON.stringify({
            type: 'auth',
            token: token,
            user_id: userId
          })
        )

        // 等待认证成功回应
        authTimeout = setTimeout(() => {
          logger.error('[GlobalWS] Authentication timeout')
          socket.value?.close()
          reject(new Error('Authentication timeout'))
        }, 5000)

        // 暂存 onmessage 处理器以接收认证回应
        const tempMessageHandler = (event) => {
          try {
            const data = JSON.parse(event.data)

            if (data.type === 'auth_success') {
              clearTimeout(authTimeout)
              logger.log('[GlobalWS] Authenticated successfully')
              authenticated = true
              connectionState.value = ConnectionState.CONNECTED
              reconnectAttempts.value = 0

              // 移除临时处理器，启用正常讯息处理
              socket.value.onmessage = normalMessageHandler
              resolve()
            } else if (data.type === 'error' && data.message?.includes('auth')) {
              clearTimeout(authTimeout)
              logger.error('[GlobalWS] Authentication failed:', data.message)
              forceTokenRefresh = true
              socket.value?.close()
              reject(new Error('Authentication failed'))
            }
          } catch (error) {
            logger.error('[GlobalWS] Error parsing auth response:', error)
          }
        }

        socket.value.onmessage = tempMessageHandler
      }

      // 正常讯息处理器
      const normalMessageHandler = (event) => {
        try {
          const data = JSON.parse(event.data)
          handleMessage(data)
        } catch (error) {
          logger.error('[GlobalWS] Error parsing message:', error)
        }
      }

      // 连接关闭
      socket.value.onclose = (event) => {
        logger.log('[GlobalWS] Closed:', event.code, event.reason)
        clearTimeout(authTimeout)
        connectionState.value = ConnectionState.DISCONNECTED
        socket.value = null

        // 认证完成前就被关闭：伺服器拒绝认证（后端以 1008 关闭），下次连线前先刷新 token
        const closedBeforeAuth = !authenticated
        if (closedBeforeAuth) {
          forceTokenRefresh = true
          reject(new Error(`WebSocket closed before auth (code ${event.code})`))
        }

        // 尝试重新连接（除非是正常关闭或达到上限）
        if (
          (event.code !== 1000 || closedBeforeAuth) &&
          reconnectAttempts.value < maxReconnectAttempts
        ) {
          scheduleReconnect()
        }
      }

      // 连接错误
      socket.value.onerror = (error) => {
        logger.error('[GlobalWS] Error:', error)
        reject(error)
      }
    })
  }

  /**
   * 建立 WebSocket 连接（使用首次讯息认证）
   *
   * 连线前会确保 access token 有效（必要时先刷新），详见 ensureFreshToken。
   * @returns {Promise<void>}
   */
  const connect = () => {
    const userStore = useUserStore()

    // 已连接，直接返回
    if (socket.value?.readyState === WebSocket.OPEN) {
      logger.log('[GlobalWS] Already connected')
      return Promise.resolve()
    }

    // 正在连接中，返回现有的 Promise
    if (
      connectingPromise &&
      (connectionState.value === ConnectionState.CONNECTING ||
        connectionState.value === ConnectionState.RECONNECTING)
    ) {
      logger.log('[GlobalWS] Connection in progress, waiting...')
      return connectingPromise
    }

    // 以「是否持有 token」而非 isAuthenticated 判断：
    // isAuthenticated 会把过期 token 视为未登入，但过期 token 正是这里要先刷新再连线的情境
    if (!userStore.accessToken || !userStore.user?.id) {
      logger.error('[GlobalWS] Cannot connect: User not authenticated')
      return Promise.reject(new Error('User not authenticated'))
    }

    connectionState.value =
      reconnectAttempts.value > 0 ? ConnectionState.RECONNECTING : ConnectionState.CONNECTING

    connectingPromise = ensureFreshToken(userStore)
      .catch((refreshError) => {
        connectionState.value = ConnectionState.DISCONNECTED

        if (refreshError?.response?.status === 401) {
          // refresh token 也失效：整个 session 过期，走与 REST 相同的登出流程
          logger.warn('[GlobalWS] Refresh token rejected, session expired')
          handleSessionExpired()
        } else if (reconnectAttempts.value < maxReconnectAttempts) {
          // 网路等暂时性错误：稍后重试
          logger.error('[GlobalWS] Token refresh failed, will retry:', refreshError?.message)
          scheduleReconnect()
        }
        throw refreshError
      })
      .then((token) => openSocket(token, userStore.user.id))
      .catch((error) => {
        if (connectionState.value !== ConnectionState.CONNECTED) {
          connectionState.value = ConnectionState.DISCONNECTED
        }
        throw error
      })
      .finally(() => {
        connectingPromise = null
      })

    return connectingPromise
  }

  /**
   * 安排重新连接（指数退避）
   */
  const scheduleReconnect = () => {
    const userStore = useUserStore()

    // 清除之前的重连计时器
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
    }

    reconnectAttempts.value++
    const delay = getReconnectDelay()
    logger.log(
      `[GlobalWS] Reconnecting in ${delay}ms... (${reconnectAttempts.value}/${maxReconnectAttempts})`
    )

    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      // 只要还持有 token 就重连；token 过期会在 connect() 内先刷新
      if (userStore.accessToken) {
        connect().catch((err) => {
          logger.error('[GlobalWS] Reconnect failed:', err?.message)
        })
      }
    }, delay)
  }

  /**
   * 断开连接
   */
  const disconnect = () => {
    logger.log('[GlobalWS] Disconnecting...')

    // 清除重连计时器
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }

    connectingPromise = null
    forceTokenRefresh = false

    if (socket.value) {
      socket.value.close(1000, 'Client disconnect')
      socket.value = null
    }

    connectionState.value = ConnectionState.DISCONNECTED
    reconnectAttempts.value = maxReconnectAttempts // 防止自动重连
  }

  /**
   * 发送讯息
   * @param {object} data - 要发送的资料
   * @returns {boolean} 是否发送成功
   */
  const send = (data) => {
    if (!socket.value || socket.value.readyState !== WebSocket.OPEN) {
      logger.error('[GlobalWS] Not connected, readyState:', socket.value?.readyState)
      return false
    }

    try {
      logger.debug('[GlobalWS] Sending:', data.type)
      socket.value.send(JSON.stringify(data))
      return true
    } catch (error) {
      logger.error('[GlobalWS] Error sending:', error)
      return false
    }
  }

  /**
   * 发送聊天讯息
   */
  const sendChatMessage = (matchId, content, messageType = 'TEXT') => {
    return send({
      type: 'chat_message',
      match_id: matchId,
      content,
      message_type: messageType
    })
  }

  /**
   * 发送打字指示器
   */
  const sendTypingIndicator = (matchId, isTyping) => {
    return send({
      type: 'typing',
      match_id: matchId,
      is_typing: isTyping
    })
  }

  /**
   * 发送已读回条
   */
  const sendReadReceipt = (messageId) => {
    return send({
      type: 'read_receipt',
      message_id: messageId
    })
  }

  /**
   * 加入配对聊天室
   */
  const joinMatch = (matchId) => {
    logger.debug('[GlobalWS] Joining match:', matchId)
    return send({
      type: 'join_match',
      match_id: matchId
    })
  }

  /**
   * 离开配对聊天室
   */
  const leaveMatch = (matchId) => {
    return send({
      type: 'leave_match',
      match_id: matchId
    })
  }

  /**
   * 注册讯息处理器
   * @param {string} type - 讯息类型
   * @param {function} handler - 处理函数
   * @returns {function} 取消注册函数
   */
  const onMessage = (type, handler) => {
    if (!messageHandlers.has(type)) {
      messageHandlers.set(type, [])
    }
    messageHandlers.get(type).push(handler)

    // 返回取消注册函数
    return () => {
      const handlers = messageHandlers.get(type)
      if (handlers) {
        const index = handlers.indexOf(handler)
        if (index > -1) {
          handlers.splice(index, 1)
        }
      }
    }
  }

  /**
   * 发送心跳回应 (pong)
   */
  const sendPong = () => {
    return send({ type: 'pong' })
  }

  /**
   * 处理收到的讯息
   * @param {object} data - 讯息资料
   */
  const handleMessage = (data) => {
    const { type } = data

    // 执行已注册的处理器
    const handlers = messageHandlers.get(type) || []
    handlers.forEach((handler) => {
      try {
        handler(data)
      } catch (error) {
        logger.error(`[GlobalWS] Handler error for ${type}:`, error)
      }
    })

    // 预设处理
    switch (type) {
      case 'ping':
        sendPong()
        logger.debug('[GlobalWS] Received ping, sent pong')
        break
      case 'error':
        logger.error('[GlobalWS] Server error:', data.message)
        break
      default:
        // 由具体的处理器处理
        break
    }
  }

  /**
   * 初始化：监听用户认证状态自动连接/断开
   */
  const initAutoConnect = () => {
    const userStore = useUserStore()

    watch(
      () => userStore.isAuthenticated,
      (isAuth) => {
        if (isAuth) {
          logger.log('[GlobalWS] User authenticated, connecting...')
          connect().catch((err) => {
            logger.error('[GlobalWS] Auto-connect failed:', err)
          })
        } else {
          logger.log('[GlobalWS] User logged out, disconnecting...')
          disconnect()
        }
      },
      { immediate: true }
    )

    // REST 流程刷新 token 成功（api/client.js 触发）：
    // 若 WS 已断线且重试已放弃，用新 token 重新连线，避免聊天/通知停摆到重新整理页面
    if (typeof window !== 'undefined') {
      window.addEventListener('token-refreshed', () => {
        if (connectionState.value !== ConnectionState.DISCONNECTED) return
        if (!userStore.accessToken || !userStore.user?.id) return

        logger.log('[GlobalWS] Token refreshed while disconnected, reconnecting...')
        if (reconnectTimer) {
          clearTimeout(reconnectTimer)
          reconnectTimer = null
        }
        reconnectAttempts.value = 0
        connect().catch((err) => {
          logger.error('[GlobalWS] Reconnect after token refresh failed:', err?.message)
        })
      })
    }
  }

  /**
   * 重置 Store
   */
  const $reset = () => {
    disconnect()
    messageHandlers.clear()
    reconnectAttempts.value = 0
  }

  return {
    // State
    socket,
    connectionState,
    reconnectAttempts,

    // Getters
    isConnected,
    isConnecting,

    // Methods
    connect,
    disconnect,
    send,
    sendChatMessage,
    sendTypingIndicator,
    sendReadReceipt,
    joinMatch,
    leaveMatch,
    onMessage,
    initAutoConnect,
    $reset,

    // Constants
    ConnectionState
  }
})
