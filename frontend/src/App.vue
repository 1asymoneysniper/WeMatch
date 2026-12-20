<template>
  <n-config-provider>
    <n-message-provider>
      <n-dialog-provider>
        <n-notification-provider>
          <div id="app">
            <!-- 全域导航栏（已登入时显示） -->
            <NavBar />

            <!-- 主要内容区域 -->
            <main :class="{ 'with-navbar': userStore.isAuthenticated }">
              <RouterView />
            </main>
          </div>
        </n-notification-provider>
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup>
import { onMounted, watch } from 'vue'
import { RouterView } from 'vue-router'
import { NConfigProvider, NMessageProvider, NDialogProvider, NNotificationProvider } from 'naive-ui'
import { useUserStore } from '@/stores/user'
import { useWebSocketStore } from '@/stores/websocket'
import { useNotificationStore } from '@/stores/notification'
import { useChatStore } from '@/stores/chat'
import { useProfileStore } from '@/stores/profile'
import NavBar from '@/components/layout/NavBar.vue'

const userStore = useUserStore()
const wsStore = useWebSocketStore()
const notificationStore = useNotificationStore()
const chatStore = useChatStore()
const profileStore = useProfileStore()

// 初始化：从 token 恢复用户资料
onMounted(() => {
  userStore.initializeFromToken()

  // 初始化通知监听器（注册三种通知类型的处理器）
  notificationStore.initNotificationListeners()

  // 初始化聊天讯息处理器
  chatStore.initChatHandlers()

  // 启动全域 WebSocket 自动连接监听
  wsStore.initAutoConnect()
})

// 统一处理登入/登出状态变化（包含页面刷新时的初始载入）
watch(
  () => userStore.isAuthenticated,
  async (isAuth) => {
    if (isAuth) {
      // 用户登入时，并行载入 profile 和通知
      await Promise.all([
        profileStore.fetchProfile().catch(() => {
          // Profile 不存在是正常情况（新用户）
        }),
        notificationStore.fetchNotifications().catch((err) => {
          console.error('Failed to fetch notifications:', err)
        })
      ])
    } else {
      // 用户登出时，重置状态
      profileStore.$reset()
      notificationStore.$reset()
      chatStore.$reset()
    }
  },
  { immediate: true } // 页面载入时立即执行，处理刷新情况
)
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
  background-color: var(--color-background-light);
}

#app {
  min-height: 100vh;
}

/* 有导航栏时，主要内容区域需要留出顶部空间 */
main.with-navbar {
  padding-top: 56px; /* NavBar 高度 */
}

/* Naive UI n-avatar 的 object-fit prop 无预设值（undefined → fill），
 * 非正方形照片会被拉伸变形，全域强制 cover 防漏（含 fallback-src 的 img） */
.n-avatar img {
  object-fit: cover;
}

/* prefers-reduced-motion 由 tokens.css 全域处理，此处不重复 */
</style>
