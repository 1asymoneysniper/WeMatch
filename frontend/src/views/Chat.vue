<template>
  <div class="chat-page">
    <n-spin :show="chatStore.loading">
      <!-- 聊天室头部 -->
      <div class="chat-header">
        <n-button text class="back-button" @click="goBack">
          <template #icon>
            <Icon name="back" size="md" label="返回" />
          </template>
        </n-button>

        <div
          v-if="currentConversation"
          class="chat-user-info clickable"
          role="button"
          tabindex="0"
          :aria-label="`查看 ${currentConversation.other_user_name} 的详情`"
          @click="openUserDetail"
          @keydown.enter="openUserDetail"
        >
          <n-avatar
            :src="
              currentConversation.other_user_avatar_thumb || currentConversation.other_user_avatar
            "
            :fallback-src="defaultAvatar"
            size="medium"
            round
            object-fit="cover"
          />
          <div class="user-details">
            <div class="user-name">{{ currentConversation.other_user_name }}</div>
            <div class="user-hint">点击查看详情</div>
          </div>
        </div>

        <!-- 更多选项按钮 -->
        <n-dropdown
          v-if="currentConversation"
          :options="moreOptions"
          trigger="click"
          @select="handleMoreAction"
        >
          <n-button text class="more-button">
            <template #icon>
              <Icon name="ellipsis-vertical" size="md" label="更多选项" />
            </template>
          </n-button>
        </n-dropdown>
      </div>

      <!-- 讯息列表 -->
      <div ref="messageListRef" class="message-list" @scroll="handleScroll">
        <div v-if="!chatStore.currentMessages.length" class="empty-state">
          <n-empty description="还没有讯息，开始聊天吧！" />
        </div>

        <div v-else class="messages-container">
          <!-- 载入更多指示器 -->
          <div v-if="isLoadingMore" class="loading-more">
            <n-spin size="small" />
            <span>载入中...</span>
          </div>
          <div v-else-if="!hasMore && chatStore.currentMessages.length > 0" class="no-more">
            <span>没有更多讯息了</span>
          </div>

          <MessageBubble
            v-for="message in chatStore.currentMessages"
            :key="message.id"
            :message="message"
            :is-own="message.sender_id === userStore.user?.id"
            :show-avatar="message.sender_id !== userStore.user?.id"
            :other-user-avatar="
              currentConversation?.other_user_avatar_thumb || currentConversation?.other_user_avatar
            "
            @delete="handleDeleteMessage"
            @preview-image="handlePreviewImage"
          />
        </div>
      </div>

      <!-- 打字指示器（固定在输入框上方） -->
      <div v-if="chatStore.isTyping" class="typing-indicator-fixed">
        <div class="typing-dots">
          <span></span>
          <span></span>
          <span></span>
        </div>
        <span class="typing-text">{{ currentConversation?.other_user_name }} 正在输入...</span>
      </div>

      <!-- 输入区域 -->
      <div class="chat-input-area">
        <!-- 图片选择器 -->
        <ChatImagePicker
          :match-id="matchId"
          :disabled="!wsStore.isConnected"
          @image-sent="handleImageSent"
        />

        <n-input
          v-model:value="messageInput"
          type="textarea"
          placeholder="输入讯息..."
          :autosize="{
            minRows: 1,
            maxRows: 4
          }"
          :disabled="!wsStore.isConnected"
          @keydown.enter.exact="handleSendMessage"
          @input="handleTyping"
        />
        <n-button
          type="primary"
          :disabled="!messageInput.trim() || !wsStore.isConnected"
          class="send-button"
          @click="handleSendMessage"
        >
          <template #icon>
            <Icon name="send" size="sm" decorative />
          </template>
          发送
        </n-button>
      </div>

      <!-- WebSocket 连接状态提示（只在初始化完成后显示，避免初始连接时闪现） -->
      <div v-if="!isInitializing && !wsStore.isConnected" class="connection-warning">
        <n-alert type="warning" :show-icon="false"> 连接已断开，正在重新连接... </n-alert>
      </div>
    </n-spin>

    <!-- 举报对话框 -->
    <ReportModal
      :show="showReportModal"
      :reported-user="reportedUserData"
      @close="showReportModal = false"
      @reported="handleReported"
    />

    <!-- 图片预览灯箱 -->
    <ImagePreviewModal v-model:show="showImagePreview" :image-url="previewImageUrl" />

    <!-- 用户详情弹窗 -->
    <UserDetailModal :show="showUserDetail" :user="matchedUser || {}" @close="closeUserDetail" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick, watch, h } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NButton,
  NIcon,
  NAvatar,
  NInput,
  NEmpty,
  NSpin,
  NAlert,
  NDropdown,
  useMessage,
  useDialog
} from 'naive-ui'
// 保留 NIcon 和图标导入用于 h() 渲染 dropdown 选项（n-dropdown API 要求）
import { BanOutline, AlertCircleOutline } from '@vicons/ionicons5'
import { useChatStore } from '@/stores/chat'
import Icon from '@/components/ui/Icon.vue'
import { useUserStore } from '@/stores/user'
import { useSafetyStore } from '@/stores/safety'
import { useWebSocketStore } from '@/stores/websocket'
import { useDiscoveryStore } from '@/stores/discovery'
import MessageBubble from '@/components/chat/MessageBubble.vue'
import ChatImagePicker from '@/components/chat/ChatImagePicker.vue'
import ImagePreviewModal from '@/components/chat/ImagePreviewModal.vue'
import ReportModal from '@/components/ReportModal.vue'
import UserDetailModal from '@/components/UserDetailModal.vue'
import { logger } from '@/utils/logger'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const chatStore = useChatStore()
const userStore = useUserStore()
const safetyStore = useSafetyStore()
const wsStore = useWebSocketStore()
const discoveryStore = useDiscoveryStore()

const matchId = computed(() => route.params.matchId)

// 用户详情 Modal 状态
const showUserDetail = ref(false)
const matchedUser = ref(null)
const messageInput = ref('')
const messageListRef = ref(null)
const typingTimer = ref(null)
const defaultAvatar = '/default-avatar.svg'

// Cursor-based 分页载入状态
const nextCursor = ref(null) // 下一页的 cursor（最旧讯息 ID）
const hasMore = ref(true)
const isLoadingMore = ref(false)

// WebSocket 初始化状态（避免初始化期间显示断线警告）
const isInitializing = ref(true)

// WebSocket 错误处理器取消订阅函数
let unsubscribeError = null

// 图片预览灯箱
const showImagePreview = ref(false)
const previewImageUrl = ref('')

// 举报功能
const showReportModal = ref(false)
const reportedUserData = computed(() => {
  if (!currentConversation.value) return null
  return {
    user_id: currentConversation.value.other_user_id,
    display_name: currentConversation.value.other_user_name
  }
})

const currentConversation = computed(() => chatStore.currentConversation)
const otherUserId = computed(() => currentConversation.value?.other_user_id)

// 更多选项下拉选单
const moreOptions = computed(() => [
  {
    label: '封锁用户',
    key: 'block',
    icon: () => h(NIcon, null, { default: () => h(BanOutline) })
  },
  {
    label: '举报用户',
    key: 'report',
    icon: () => h(NIcon, null, { default: () => h(AlertCircleOutline) })
  }
])

// 返回上一页
const goBack = () => {
  router.push('/messages')
}

/**
 * 开启用户详情 Modal
 * 从 discoveryStore 获取完整的 ProfileCard 资料
 */
const openUserDetail = async () => {
  if (!currentConversation.value) return

  try {
    // 确保已载入配对列表
    if (!discoveryStore.matches.length) {
      await discoveryStore.fetchMatches()
    }

    // 从配对列表中找到对应的用户资料
    const match = discoveryStore.matches.find((m) => m.match_id === matchId.value)

    if (match) {
      matchedUser.value = match.matched_user
      showUserDetail.value = true
    } else {
      // 如果在配对列表中找不到，使用基本资讯
      matchedUser.value = {
        display_name: currentConversation.value.other_user_name,
        photos: currentConversation.value.other_user_avatar
          ? [currentConversation.value.other_user_avatar]
          : []
      }
      showUserDetail.value = true
    }
  } catch (error) {
    logger.error('无法载入用户详情:', error)
    message.error('无法载入用户详情')
  }
}

/**
 * 关闭用户详情 Modal
 */
const closeUserDetail = () => {
  showUserDetail.value = false
  matchedUser.value = null
}

// 删除讯息
const handleDeleteMessage = (messageId) => {
  dialog.warning({
    title: '删除讯息',
    content: '确定要删除这则讯息吗？此操作无法复原。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await chatStore.deleteMessage(messageId)
        message.success('讯息已删除')
      } catch (error) {
        message.error(error.message || '删除失败')
      }
    }
  })
}

// 处理更多选项动作
const handleMoreAction = (key) => {
  if (!otherUserId.value) {
    message.error('无法获取用户资讯')
    return
  }

  if (key === 'block') {
    handleBlockUser()
  } else if (key === 'report') {
    handleReportUser()
  }
}

// 封锁用户
const handleBlockUser = () => {
  dialog.warning({
    title: '封锁用户',
    content: `确定要封锁 ${currentConversation.value?.other_user_name} 吗？封锁后将无法看到对方的个人资料、无法配对，且对方无法向你发送讯息。`,
    positiveText: '确定封锁',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await safetyStore.blockUser(otherUserId.value, '从聊天页面封锁')
        message.success('已成功封锁该用户')
        // 封锁成功后返回讯息列表
        router.push('/messages')
      } catch (error) {
        message.error(error.message || '封锁失败')
      }
    }
  })
}

// 举报用户
const handleReportUser = () => {
  if (!otherUserId.value) {
    message.error('无法获取用户资讯')
    return
  }
  showReportModal.value = true
}

// 举报成功处理
const handleReported = () => {
  message.success('举报已送出，感谢您的协助')
  showReportModal.value = false
}

// 处理图片预览
const handlePreviewImage = (imageUrl) => {
  previewImageUrl.value = imageUrl
  showImagePreview.value = true
}

/**
 * 处理 WebSocket 错误讯息（包含内容审核失败提示）
 */
const handleWebSocketError = (data) => {
  const errorMessage = data.message || '操作失败'

  // 检查是否为内容审核相关错误
  if (
    errorMessage.includes('不当内容') ||
    errorMessage.includes('已被系统拒绝') ||
    errorMessage.includes('内容违规') ||
    errorMessage.includes('审核')
  ) {
    message.warning(errorMessage, { duration: 5000 })
    logger.warn('[Chat.vue] Content moderation error:', errorMessage)
  } else {
    message.error(errorMessage)
    logger.error('[Chat.vue] WebSocket error:', errorMessage)
  }
}

// 处理图片发送完成
const handleImageSent = () => {
  // 滚动到底部
  nextTick(() => {
    scrollToBottom()
  })
}

// 发送讯息
const handleSendMessage = async (event) => {
  // 如果是 Shift + Enter，允许换行
  if (event?.shiftKey) {
    return
  }

  event?.preventDefault()

  if (!messageInput.value.trim()) {
    return
  }

  try {
    await chatStore.sendMessage(matchId.value, messageInput.value.trim())
    messageInput.value = ''

    // 停止打字指示器
    chatStore.sendTyping(matchId.value, false)

    // 滚动到底部
    await nextTick()
    scrollToBottom()
  } catch (error) {
    message.error(error.message || '发送失败')
  }
}

// 处理打字事件
const handleTyping = () => {
  logger.debug('[Chat.vue] User typing, matchId:', matchId.value)

  // 发送正在打字的状态
  chatStore.sendTyping(matchId.value, true)

  // 清除之前的计时器
  if (typingTimer.value) {
    clearTimeout(typingTimer.value)
  }

  // 3 秒后自动停止打字状态
  typingTimer.value = setTimeout(() => {
    logger.debug('[Chat.vue] Typing timeout, sending stop')
    chatStore.sendTyping(matchId.value, false)
  }, 3000)
}

// 滚动到底部
const scrollToBottom = (smooth = true) => {
  if (messageListRef.value) {
    messageListRef.value.scrollTo({
      top: messageListRef.value.scrollHeight,
      behavior: smooth ? 'smooth' : 'auto'
    })
  }
}

// 载入更多历史讯息 (Cursor-based pagination)
const loadMoreMessages = async () => {
  if (isLoadingMore.value || !hasMore.value || !nextCursor.value) {
    return
  }

  isLoadingMore.value = true

  try {
    // 保存当前滚动高度
    const scrollHeightBefore = messageListRef.value?.scrollHeight || 0
    const scrollTopBefore = messageListRef.value?.scrollTop || 0

    // 使用 cursor 载入更早的讯息
    const result = await chatStore.fetchChatHistory(matchId.value, nextCursor.value)

    // 更新分页状态
    hasMore.value = result.has_more
    nextCursor.value = result.next_cursor

    // 等待 DOM 更新后恢复滚动位置
    await nextTick()

    // 恢复滚动位置（加上新载入内容的高度）
    if (messageListRef.value) {
      const scrollHeightAfter = messageListRef.value.scrollHeight
      const heightDiff = scrollHeightAfter - scrollHeightBefore
      messageListRef.value.scrollTop = scrollTopBefore + heightDiff
    }
  } catch (error) {
    logger.error('载入更多讯息失败:', error)
    message.error('载入更多讯息失败')
  } finally {
    isLoadingMore.value = false
  }
}

// 处理滚动事件（实现滚动载入更多）
const handleScroll = () => {
  if (messageListRef.value) {
    const { scrollTop } = messageListRef.value

    // 如果滚动到顶部，载入更多历史讯息
    if (scrollTop < 100 && !isLoadingMore.value && hasMore.value) {
      loadMoreMessages()
    }
  }
}

// 监听讯息变化，自动滚动到底部
watch(
  () => chatStore.currentMessages.length,
  async (newLength, oldLength) => {
    if (newLength > oldLength) {
      await nextTick()
      scrollToBottom()
    }
  }
)

onMounted(async () => {
  // 重置分页状态
  nextCursor.value = null
  hasMore.value = true
  isLoadingMore.value = false

  // 注册 WebSocket 错误处理器（用于内容审核失败提示）
  unsubscribeError = wsStore.onMessage('error', handleWebSocketError)

  // 初始化 WebSocket 并等待连接成功
  // 全域 WebSocket 已在 App.vue 中自动连接，这里只需确认连接状态
  if (!wsStore.isConnected) {
    try {
      await wsStore.connect()
      logger.debug('[Chat.vue] WebSocket connected successfully')
    } catch (error) {
      logger.error('[Chat.vue] Failed to connect WebSocket:', error)
      message.error('WebSocket 连接失败')
    }
  }

  // 载入对话列表（如果还没载入）
  if (chatStore.conversations.length === 0) {
    await chatStore.fetchConversations()
  }

  // 加入聊天室并取得 cursor 资讯
  const result = await chatStore.joinMatchRoom(matchId.value)

  // 从 API 回应中取得分页资讯
  if (result) {
    hasMore.value = result.has_more ?? true
    nextCursor.value = result.next_cursor ?? null
  }

  // 滚动到底部
  await nextTick()
  scrollToBottom(false)

  // 初始化完成，现在可以显示断线警告了
  isInitializing.value = false
})

onUnmounted(() => {
  // 离开聊天室
  chatStore.leaveMatchRoom()

  // 清除打字计时器
  if (typingTimer.value) {
    clearTimeout(typingTimer.value)
  }

  // 取消 WebSocket 错误处理器订阅
  if (unsubscribeError) {
    unsubscribeError()
    unsubscribeError = null
  }
})
</script>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background-color: var(--color-background-light);
}

/* 修复 n-spin 组件破坏 flex 布局的问题 */
.chat-page :deep(.n-spin-container),
.chat-page :deep(.n-spin-content) {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0; /* 关键：允许 flex 子元素缩小 */
  overflow: hidden;
}

.chat-header {
  display: flex;
  align-items: center;
  padding: var(--space-3) var(--space-4);
  background-color: var(--color-surface);
  border-bottom: 1px solid var(--color-border-light);
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.05);
  gap: var(--space-3);
}

.back-button {
  font-size: var(--font-size-2xl);
}

.chat-user-info {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex: 1;
}

.chat-user-info.clickable {
  cursor: pointer;
  padding: 8px;
  margin: -8px;
  border-radius: var(--radius-sm);
  transition: background-color 0.2s;
}

.chat-user-info.clickable:hover {
  background-color: rgba(0, 0, 0, 0.04);
}

.user-hint {
  font-size: var(--font-size-xs);
  color: var(--color-text-muted);
  margin-top: 2px;
}

.more-button {
  font-size: var(--font-size-2xl);
  flex-shrink: 0;
}

.user-details {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.user-name {
  font-size: var(--font-size-base);
  font-weight: 600;
  color: var(--color-text-primary);
}

/* 打字指示器（固定在输入框上方） */
.typing-indicator-fixed {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  background: var(--color-primary-alpha-10);
  border-left: 3px solid var(--color-primary-500);
  font-size: var(--font-size-sm);
  color: var(--color-primary-500);
  animation: slideDown 0.3s ease;
}

.typing-dots {
  display: flex;
  gap: var(--space-1);
}

.typing-dots span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: var(--color-primary-500);
  animation: typing 1.4s infinite;
}

.typing-dots span:nth-child(2) {
  animation-delay: 0.2s;
}

.typing-dots span:nth-child(3) {
  animation-delay: 0.4s;
}

.typing-text {
  font-weight: 500;
}

@keyframes typing {
  0%,
  60%,
  100% {
    transform: translateY(0);
    opacity: 0.7;
  }
  30% {
    transform: translateY(-6px);
    opacity: 1;
  }
}

@keyframes slideDown {
  from {
    opacity: 0;
    transform: translateY(-10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.message-list {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-4);
  background-color: var(--color-background-light);
}

.empty-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}

.messages-container {
  display: flex;
  flex-direction: column;
}

.loading-more {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-3);
  color: var(--color-text-muted);
  font-size: var(--font-size-sm);
}

.no-more {
  display: flex;
  justify-content: center;
  padding: var(--space-3);
  color: var(--color-text-muted);
  font-size: var(--font-size-xs);
}

.chat-input-area {
  display: flex;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  background-color: var(--color-surface);
  border-top: 1px solid var(--color-border-light);
  align-items: flex-end;
}

.chat-input-area :deep(.n-input) {
  flex: 1;
}

.send-button {
  flex-shrink: 0;
}

.connection-warning {
  position: fixed;
  bottom: 80px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 1000;
  width: 90%;
  max-width: 400px;
}

/* 滚动条样式 */
.message-list::-webkit-scrollbar {
  width: 6px;
}

.message-list::-webkit-scrollbar-track {
  background: transparent;
}

.message-list::-webkit-scrollbar-thumb {
  background: var(--color-border);
  border-radius: 3px;
}

.message-list::-webkit-scrollbar-thumb:hover {
  background: var(--color-text-light);
}
</style>
