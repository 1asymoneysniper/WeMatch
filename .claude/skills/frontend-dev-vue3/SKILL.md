---
name: frontend-dev-vue3
description: 在 WeMatch 开发前端功能时使用此 skill。提供 Vue 3 Composition API + Pinia + Vue Router 的开发模式指南，包含组件设计、状态管理、路由、API 整合和 WebSocket 处理。
---

# Vue 3 前端开发指南

## 目的

建立 WeMatch 专案中 Vue 3 + Pinia + Vue Router 开发的一致模式。

---

## 专案结构

```
frontend/
├── src/
│   ├── components/             # 可重用 Vue 组件
│   │   ├── InterestSelector.vue
│   │   ├── MatchModal.vue
│   │   ├── PhotoUploader.vue
│   │   ├── ReportModal.vue
│   │   ├── NotificationBell.vue
│   │   ├── UserDetailModal.vue
│   │   ├── chat/               # 聊天相关组件
│   │   │   ├── MessageBubble.vue
│   │   │   ├── ChatImagePicker.vue
│   │   │   └── ImagePreviewModal.vue
│   │   ├── layout/             # 布局组件
│   │   │   └── NavBar.vue
│   │   └── ui/                 # UI 基础组件
│   │       ├── AnimatedButton.vue
│   │       ├── Badge.vue
│   │       ├── FeatureCard.vue
│   │       ├── FloatingInput.vue
│   │       ├── GlassCard.vue
│   │       └── HeartLoader.vue
│   ├── views/                  # 页面视图
│   │   ├── Home.vue
│   │   ├── Register.vue
│   │   ├── Login.vue
│   │   ├── Profile.vue
│   │   ├── Discovery.vue
│   │   ├── Matches.vue
│   │   ├── ChatList.vue
│   │   ├── Chat.vue
│   │   ├── Blocked.vue
│   │   ├── ForgotPassword.vue
│   │   ├── MyReports.vue
│   │   ├── Notifications.vue
│   │   ├── ResetPassword.vue
│   │   ├── Settings.vue
│   │   ├── VerifyEmail.vue
│   │   └── admin/              # 管理后台
│   │       ├── AdminDashboard.vue
│   │       └── AdminLogin.vue
│   ├── stores/                 # Pinia stores
│   │   ├── user.js             # 用户认证状态
│   │   ├── profile.js          # 用户档案
│   │   ├── discovery.js        # 探索/配对
│   │   ├── chat.js             # 聊天
│   │   ├── safety.js           # 安全功能
│   │   ├── notification.js     # 通知
│   │   └── websocket.js        # WebSocket 状态
│   ├── composables/            # Vue composables
│   ├── router/                 # Vue Router
│   │   └── index.js
│   └── api/                    # API 客户端
│       ├── client.js           # Axios 实例
│       └── auth.js             # 认证 API
└── vite.config.js
```

---

## 快速检查清单

建立新组件时：

- [ ] 使用 `<script setup>` 语法
- [ ] 使用 `defineProps` 定义 props
- [ ] 使用 `defineEmits` 定义 emits
- [ ] 使用 `ref` 或 `reactive` 定义响应式状态
- [ ] 使用 `computed` 定义衍生状态
- [ ] API URL 无尾随斜线
- [ ] 使用 try/catch 进行错误处理
- [ ] 为非同步操作加上载入状态

---

## 核心模式

### 使用 Composition API 的组件

```vue
<script setup>
import { ref, computed, onMounted } from 'vue'
import { useProfileStore } from '@/stores/profile'

// Props
const props = defineProps({
  userId: {
    type: String,
    required: true
  }
})

// Emits
const emit = defineEmits(['update', 'delete'])

// Store
const profileStore = useProfileStore()

// 响应式状态
const loading = ref(false)
const error = ref(null)

// Computed
const hasPhotos = computed(() => {
  return profileStore.profile?.photos?.length > 0
})

// 方法
const handleUpdate = async () => {
  loading.value = true
  try {
    await profileStore.updateProfile(props.userId)
    emit('update')
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

// 生命周期
onMounted(async () => {
  await profileStore.fetchProfile(props.userId)
})
</script>

<template>
  <div class="profile-component">
    <div v-if="loading">载入中...</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- 内容 -->
    </div>
  </div>
</template>
```

### Pinia Store（Composition API 风格）

```javascript
// stores/profile.js
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient from '@/api/client'

export const useProfileStore = defineStore('profile', () => {
  // State
  const profile = ref(null)
  const photos = ref([])
  const loading = ref(false)
  const error = ref(null)

  // Getters
  const hasProfile = computed(() => profile.value !== null)
  const primaryPhoto = computed(() => {
    return photos.value.find(photo => photo.is_primary)
  })

  // Actions
  const fetchProfile = async () => {
    loading.value = true
    try {
      // 无尾随斜线
      const response = await apiClient.get('/profile')
      profile.value = response.data
    } catch (err) {
      error.value = err.message
      throw err
    } finally {
      loading.value = false
    }
  }

  const updateProfile = async (profileData) => {
    // 无尾随斜线
    const response = await apiClient.patch('/profile', profileData)
    profile.value = response.data
    return response.data
  }

  return {
    // State
    profile,
    photos,
    loading,
    error,
    // Getters
    hasProfile,
    primaryPhoto,
    // Actions
    fetchProfile,
    updateProfile
  }
})
```

### 带有认证守卫的 Vue Router

```javascript
// router/index.js
import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/',
    name: 'Home',
    component: () => import('@/views/Home.vue')
  },
  {
    path: '/profile',
    name: 'Profile',
    component: () => import('@/views/Profile.vue'),
    meta: { requiresAuth: true }
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, from, next) => {
  const userStore = useUserStore()

  if (to.meta.requiresAuth && !userStore.isAuthenticated) {
    next('/login')
  } else {
    next()
  }
})

export default router
```

---

## 常见错误

### API URL 带尾随斜线（导致 404）

```javascript
// 错误
await axios.get('/api/profile/')     // 404
await axios.post('/api/photos/')     // 404

// 正确
await axios.get('/api/profile')
await axios.post('/api/photos', formData)
```

### 非响应式变数

```javascript
// 错误
let loading = false  // 不是响应式的

// 正确
const loading = ref(false)
```

### 直接修改 props

```vue
<script setup>
const props = defineProps(['value'])

// 错误 - props 是唯读的
props.value = 'new'

// 正确 - 使用 emit
const emit = defineEmits(['update:value'])
emit('update:value', 'new')
</script>
```

### 缺少错误处理

```javascript
// 错误
async function fetchData() {
  const response = await axios.get('/api/profile')
  profile.value = response.data
}

// 正确
async function fetchData() {
  try {
    const response = await axios.get('/api/profile')
    profile.value = response.data
  } catch (error) {
    console.error('获取失败:', error)
    // 显示用户友善的错误讯息
  }
}
```

---

## 相关 Skills

- **api-routing-standards** - API URL 规则（必读）
- **backend-dev-fastapi** - 后端 API 整合
