<!--
  LikesYou.vue
  谁喜欢我页面 - 列出喜欢我但我尚未回应的用户

  从这页按喜欢必定触发配对（对方已喜欢我），
  跳过则 24 小时内不再出现（与探索列表同一套规则）。
-->
<template>
  <div class="likes-you">
    <div class="container">
      <!-- 返回主选单按钮 -->
      <router-link to="/" class="back-home-btn" aria-label="返回主选单">
        <Icon name="home" size="sm" decorative class="btn-icon" />
        <span class="btn-text">返回主选单</span>
      </router-link>

      <h1 class="page-title">
        <Icon name="heart-half" size="lg" decorative class="title-heart-icon" />
        谁喜欢我
      </h1>

      <!-- 载入中 - 使用 Skeleton Loader -->
      <div
        v-if="discoveryStore.likesYouLoading && discoveryStore.likesYou.length === 0"
        class="loading-skeleton"
      >
        <div class="likers-grid">
          <SkeletonCard v-for="i in 4" :key="i" />
        </div>
      </div>

      <!-- 错误讯息 -->
      <div v-else-if="discoveryStore.error" class="error-message" role="alert">
        <div class="error-icon" aria-hidden="true">
          <Icon name="alert-outline" size="xl" decorative />
        </div>
        <p>{{ discoveryStore.error }}</p>
        <AnimatedButton variant="danger" @click="loadLikesYou">
          <Icon name="refresh" size="sm" decorative />
          重试
        </AnimatedButton>
      </div>

      <!-- 空状态 -->
      <div v-else-if="!discoveryStore.hasLikesYou" class="empty-state">
        <div class="empty-icon" aria-hidden="true">
          <Icon name="heart-outline" size="xl" decorative class="empty-heart-icon" />
        </div>
        <h2>还没有人喜欢你</h2>
        <p>多去探索、完善你的个人档案，让更多人认识你！</p>
        <AnimatedButton variant="primary" @click="$router.push('/discovery')">
          <Icon name="search" size="sm" decorative />
          开始探索
        </AnimatedButton>
        <p class="empty-matched-hint">
          已配对的对象请到<router-link to="/matches" class="matches-link">配对列表</router-link>查看
        </p>
      </div>

      <!-- 喜欢我的人列表 -->
      <div v-else>
        <div class="likers-stats">
          <Badge variant="success" size="large">
            {{ discoveryStore.likesYou.length }} 人喜欢你
          </Badge>
          <p class="likers-hint">回喜欢就会立即配对成功！</p>
        </div>

        <div class="likers-grid">
          <div
            v-for="(liker, index) in discoveryStore.likesYou"
            :key="liker.user_id"
            class="liker-card"
            :style="{ animationDelay: `${index * 0.1}s` }"
          >
            <!-- 用户头像（可点击查看详情） -->
            <div class="liker-avatar clickable" @click="openUserDetail(liker)">
              <div class="avatar-ring" :class="{ online: isOnline(liker.last_active) }">
                <img
                  v-if="liker.photos && liker.photos.length > 0"
                  :src="liker.photos[0]"
                  :alt="liker.display_name"
                />
                <div v-else class="avatar-placeholder">
                  {{ (liker.display_name || 'U')[0] }}
                </div>
              </div>
              <div v-if="isOnline(liker.last_active)" class="online-pulse"></div>
            </div>

            <!-- 用户资讯（可点击查看详情） -->
            <div class="liker-info clickable" @click="openUserDetail(liker)">
              <div class="liker-header">
                <h3 class="liker-name">{{ liker.display_name }}</h3>
                <span class="liker-age">{{ liker.age }}</span>
              </div>

              <p v-if="liker.distance_km != null" class="liker-distance">
                <Icon name="location" size="xs" decorative />
                {{ formatDistance(liker.distance_km) }}
              </p>

              <!-- 兴趣标签（共同兴趣排前并高亮，作为配对理由） -->
              <div v-if="liker.interests && liker.interests.length > 0" class="liker-interests">
                <span
                  v-for="tag in displayInterests(liker, MAX_LIKER_INTERESTS)"
                  :key="tag.name"
                  class="interest-tag"
                  :class="{ 'interest-tag--common': tag.common }"
                >
                  <template v-if="tag.common">
                    <Icon name="heart" size="xs" decorative />
                    <span class="sr-only">共同兴趣：</span>
                  </template>
                  {{ tag.name }}
                </span>
                <span v-if="liker.interests.length > MAX_LIKER_INTERESTS" class="interest-more">
                  +{{ liker.interests.length - MAX_LIKER_INTERESTS }}
                </span>
              </div>
            </div>

            <!-- 操作按钮 -->
            <div class="liker-actions">
              <button
                class="btn-like-back"
                title="回喜欢（立即配对）"
                :aria-label="`喜欢 ${liker.display_name}，将立即配对成功`"
                :disabled="actingUserId === liker.user_id"
                @click="handleLikeBack(liker)"
              >
                <Icon name="heart" size="md" decorative />
              </button>
              <button
                class="btn-pass"
                title="跳过"
                :aria-label="`跳过 ${liker.display_name}`"
                :disabled="actingUserId === liker.user_id"
                @click="handlePass(liker)"
              >
                <Icon name="close-outline" size="md" decorative />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 配对成功弹窗 -->
    <MatchModal
      :show="showMatchModal"
      :matched-user="discoveryStore.lastMatchedUser"
      @close="handleCloseMatchModal"
    />

    <!-- 用户详情弹窗 -->
    <UserDetailModal :show="showUserDetail" :user="selectedUser || {}" @close="closeUserDetail" />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import { useDiscoveryStore } from '@/stores/discovery'
import AnimatedButton from '@/components/ui/AnimatedButton.vue'
import SkeletonCard from '@/components/ui/SkeletonCard.vue'
import Badge from '@/components/ui/Badge.vue'
import MatchModal from '@/components/MatchModal.vue'
import UserDetailModal from '@/components/UserDetailModal.vue'
import Icon from '@/components/ui/Icon.vue'
import { displayInterests } from '@/utils/interests'
import { formatDistance } from '@/utils/distance'
import { logger } from '@/utils/logger'

// 卡片最多显示的兴趣数
const MAX_LIKER_INTERESTS = 3

const message = useMessage()
const discoveryStore = useDiscoveryStore()

// 操作中的用户 ID（防止同一张卡重复点击）
const actingUserId = ref(null)

// 配对成功弹窗
const showMatchModal = ref(false)

// 用户详情 Modal 状态
const showUserDetail = ref(false)
const selectedUser = ref(null)

/**
 * 载入谁喜欢我列表
 */
const loadLikesYou = async () => {
  try {
    await discoveryStore.fetchLikesYou()
  } catch (error) {
    logger.error('载入谁喜欢我列表失败:', error)
  }
}

/**
 * 回喜欢（对方已喜欢我，必定触发配对）
 */
const handleLikeBack = async (liker) => {
  if (actingUserId.value) return
  actingUserId.value = liker.user_id
  try {
    const result = await discoveryStore.likeUser(liker.user_id, liker)
    discoveryStore.removeFromLikesYou(liker.user_id)
    if (result?.is_match) {
      showMatchModal.value = true
    }
  } catch (error) {
    logger.error('回喜欢失败:', error)
    message.error(discoveryStore.error || '操作失败，请稍后再试')
  } finally {
    actingUserId.value = null
  }
}

/**
 * 跳过（24 小时内不再出现，与探索列表同一套规则）
 */
const handlePass = async (liker) => {
  if (actingUserId.value) return
  actingUserId.value = liker.user_id
  try {
    await discoveryStore.passUser(liker.user_id)
    discoveryStore.removeFromLikesYou(liker.user_id)
  } catch (error) {
    logger.error('跳过失败:', error)
    message.error(discoveryStore.error || '操作失败，请稍后再试')
  } finally {
    actingUserId.value = null
  }
}

/**
 * 关闭配对成功弹窗
 */
const handleCloseMatchModal = () => {
  showMatchModal.value = false
  discoveryStore.clearLastMatch()
}

/**
 * 开启用户详情 Modal
 */
const openUserDetail = (liker) => {
  selectedUser.value = liker
  showUserDetail.value = true
}

/**
 * 关闭用户详情 Modal
 */
const closeUserDetail = () => {
  showUserDetail.value = false
  selectedUser.value = null
}

/**
 * 判断是否在线（最近 5 分钟活跃）
 */
const isOnline = (lastActive) => {
  if (!lastActive) return false
  const lastActiveDate = new Date(lastActive)
  const now = new Date()
  const diffInMinutes = (now - lastActiveDate) / (1000 * 60)
  return diffInMinutes < 5
}

onMounted(() => {
  loadLikesYou()
})
</script>

<style scoped>
/* Screen Reader Only - 仅对荧幕阅读器可见 */
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border-width: 0;
}

.likes-you {
  min-height: 100vh;
  background: linear-gradient(135deg, var(--color-primary-50) 0%, var(--color-primary-100) 100%);
  padding: var(--space-5);
}

.container {
  max-width: 1200px;
  margin: 0 auto;
}

/* 返回主选单按钮 */
.back-home-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  background: rgba(255, 255, 255, 0.95);
  color: var(--color-like-accessible);
  text-decoration: none;
  border-radius: var(--radius-full);
  font-weight: var(--font-weight-semibold);
  font-size: var(--font-size-sm);
  box-shadow: var(--shadow-button);
  transition: all var(--duration-slow) var(--easing-default);
  margin-bottom: var(--space-4);
}

.back-home-btn:hover {
  background: white;
  transform: translateY(-2px);
  box-shadow: 0 6px 20px var(--color-like-alpha-20);
}

.back-home-btn .btn-icon {
  display: inline-flex;
}

.page-title {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-3);
  text-align: center;
  font-size: var(--font-size-4xl);
  font-weight: var(--font-weight-extrabold);
  color: var(--color-text-primary);
  margin-bottom: var(--space-8);
  text-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
}

.title-heart-icon {
  color: var(--color-like);
}

/* 载入中 - Skeleton */
.loading-skeleton {
  padding: var(--space-5) 0;
}

/* 错误讯息 */
.error-message {
  text-align: center;
  padding: var(--space-16) var(--space-5);
}

.error-icon {
  color: var(--color-error-500);
  margin-bottom: var(--space-4);
}

.error-message p {
  color: var(--color-error-600);
  font-size: var(--font-size-lg);
  margin-bottom: var(--space-6);
  font-weight: var(--font-weight-semibold);
}

/* 空状态 */
.empty-state {
  text-align: center;
  padding: 80px 20px;
  animation: fadeIn 0.6s ease;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.empty-icon {
  display: inline-flex;
  color: var(--color-like);
  margin-bottom: var(--space-8);
}

/* 放大空状态爱心图标 */
.empty-heart-icon {
  transform: scale(2); /* 96px / 48px = 2 */
}

.empty-state h2 {
  font-size: var(--font-size-2xl);
  color: var(--color-text-primary);
  margin-bottom: var(--space-4);
  font-weight: 700;
}

.empty-state p {
  font-size: var(--font-size-base);
  color: var(--color-text-muted);
  margin-bottom: var(--space-8);
  max-width: 400px;
  margin-left: auto;
  margin-right: auto;
}

/* 配对后对方会从此页移到配对列表，提示去向 */
.empty-matched-hint {
  font-size: var(--font-size-sm);
  margin-top: var(--space-6);
  margin-bottom: 0;
}

.matches-link {
  color: var(--color-primary-600);
  font-weight: var(--font-weight-semibold);
  text-decoration: underline;
  text-underline-offset: 3px;
  margin: 0 var(--space-1);
}

.matches-link:hover {
  color: var(--color-primary-700);
}

.matches-link:focus-visible {
  outline: 2px solid var(--color-primary-600);
  outline-offset: 2px;
  border-radius: var(--radius-sm);
}

/* 统计与提示 */
.likers-stats {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-8);
}

.likers-hint {
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  margin: 0;
}

/* 网格 */
.likers-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
  gap: 24px;
}

/* 喜欢我的人卡片 */
.liker-card {
  position: relative;
  background: white;
  border-radius: var(--radius-xl);
  padding: 24px;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.08);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  display: flex;
  gap: 20px;
  align-items: flex-start;
  border: 2px solid transparent;
  animation: slideIn 0.5s ease-out both;
  overflow: hidden;
}

@keyframes slideIn {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.liker-card:hover {
  transform: translateY(-6px);
  box-shadow: 0 12px 30px rgba(255, 107, 107, 0.15);
  border-color: rgba(255, 107, 107, 0.3);
}

/* 可点击区域 */
.clickable {
  cursor: pointer;
  transition: opacity 0.2s;
}

.clickable:hover {
  opacity: 0.85;
}

/* 用户头像 */
.liker-avatar {
  position: relative;
  flex-shrink: 0;
}

.avatar-ring {
  position: relative;
  padding: 4px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--color-background-light), var(--color-border));
  transition: all 0.3s ease;
}

.avatar-ring.online {
  background: linear-gradient(135deg, #4caf50, #66bb6a);
}

.avatar-ring img,
.avatar-placeholder {
  width: 90px;
  height: 90px;
  border-radius: 50%;
  object-fit: cover;
  border: 3px solid white;
}

.avatar-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #ff6b6b, #ff8e53);
  color: white;
  font-size: var(--font-size-4xl);
  font-weight: 800;
}

.online-pulse {
  position: absolute;
  bottom: 8px;
  right: 8px;
  width: 20px;
  height: 20px;
  background: var(--color-success-500);
  border-radius: 50%;
  border: 3px solid white;
  animation: pulse 2s ease-in-out infinite;
}

@keyframes pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(76, 175, 80, 0.7);
  }
  50% {
    box-shadow: 0 0 0 10px rgba(76, 175, 80, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba(76, 175, 80, 0);
  }
}

/* 用户资讯 */
.liker-info {
  flex: 1;
  min-width: 0;
}

.liker-header {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 6px;
}

.liker-name {
  font-size: 1.4rem;
  font-weight: 800;
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  background: var(--color-primary-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.liker-age {
  font-size: 1.2rem;
  color: var(--color-text-muted);
  font-weight: 600;
  flex-shrink: 0;
}

.liker-distance {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  margin: 0 0 var(--space-2);
  font-weight: var(--font-weight-medium);
}

.liker-interests {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.interest-tag {
  display: inline-flex;
  align-items: center;
  padding: 6px 14px;
  background: var(--color-primary-alpha-10);
  color: var(--color-primary-500);
  border: 1px solid var(--color-primary-alpha-30);
  border-radius: var(--radius-lg);
  font-size: 0.8rem;
  font-weight: 600;
}

/* 共同兴趣：实色主色底 + 白字（对比 ≈ 4.9:1，符合 WCAG AA 小字） */
.interest-tag--common {
  gap: var(--space-1);
  background: var(--color-primary-600);
  color: #fff;
  border-color: var(--color-primary-600);
}

.interest-more {
  display: inline-flex;
  align-items: center;
  padding: 6px 10px;
  color: var(--color-text-muted);
  font-size: 0.8rem;
  font-weight: 600;
}

/* 操作按钮 */
.liker-actions {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  flex-shrink: 0;
}

.btn-like-back,
.btn-pass {
  width: 48px;
  height: 48px;
  border: none;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
}

.btn-like-back {
  background: var(--color-like-gradient);
  color: white;
}

.btn-like-back:hover:not(:disabled) {
  transform: scale(1.12);
  box-shadow: var(--shadow-like-hover);
}

.btn-pass {
  background: var(--color-background-light);
  color: var(--color-text-muted);
  border: 2px solid var(--color-border);
}

.btn-pass:hover:not(:disabled) {
  background: var(--color-border);
  color: var(--color-text-primary);
  transform: scale(1.12);
}

.btn-like-back:disabled,
.btn-pass:disabled {
  opacity: 0.5;
  cursor: wait;
}

.btn-like-back:focus-visible,
.btn-pass:focus-visible {
  outline: 3px solid var(--color-primary-600);
  outline-offset: 3px;
}

/* 响应式设计 */
@media (max-width: 480px) {
  .likers-grid {
    grid-template-columns: 1fr;
  }

  .liker-card {
    padding: 16px;
    gap: 12px;
  }

  .avatar-ring img,
  .avatar-placeholder {
    width: 70px;
    height: 70px;
  }
}

/* 尊重减少动效偏好 */
@media (prefers-reduced-motion: reduce) {
  .liker-card {
    animation: none;
  }

  .online-pulse {
    animation: none;
  }
}
</style>
