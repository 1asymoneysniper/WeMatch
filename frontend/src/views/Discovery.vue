<template>
  <div class="discovery">
    <div class="container">
      <!-- 返回主选单按钮 -->
      <router-link to="/" class="back-home-btn" aria-label="返回主选单">
        <Icon name="home" size="sm" decorative class="btn-icon" />
        <span class="btn-text">返回主选单</span>
      </router-link>

      <h1 class="page-title">探索配对</h1>

      <!-- 载入中 -->
      <div
        v-if="discoveryStore.loading && !discoveryStore.currentCandidate"
        class="loading"
        aria-busy="true"
      >
        <HeartLoader text="正在为你探索附近的人..." />
      </div>

      <!-- 错误讯息 -->
      <ErrorState
        v-else-if="discoveryStore.error"
        title="无法载入候选人"
        :message="discoveryStore.error"
        @retry="loadCandidates"
      />

      <!-- 没有候选人 -->
      <div v-else-if="!discoveryStore.hasCandidates" class="empty-state">
        <div class="empty-icon" aria-hidden="true">
          <Icon name="search" size="xl" decorative class="empty-search-icon" />
        </div>

        <!-- 有放宽建议：引导一键放宽，而非死路 -->
        <template v-if="discoveryStore.expandSuggestions.length > 0">
          <h2>附近暂时没有新朋友了</h2>
          <p>放宽一点条件，还有更多人等着认识你</p>
          <div class="expand-actions">
            <button
              v-for="suggestion in discoveryStore.expandSuggestions"
              :key="suggestion.type"
              class="btn-expand"
              :disabled="applyingSuggestion"
              @click="applySuggestion(suggestion)"
            >
              <Icon
                :name="suggestion.type === 'distance' ? 'location' : 'people'"
                size="sm"
                decorative
              />
              {{ formatSuggestion(suggestion) }}
              <span class="expand-count">+{{ suggestion.additional_candidates }} 位</span>
            </button>
          </div>
        </template>

        <template v-else>
          <h2>没有更多候选人了</h2>
          <p>请稍后再回来查看</p>
        </template>

        <div class="empty-secondary-actions">
          <!-- 跳过最后一张卡也能收回，不受卡堆是否为空限制 -->
          <button
            v-if="discoveryStore.canRewind"
            class="btn-adjust"
            :disabled="isAnimating"
            @click="handleRewind"
          >
            <Icon name="undo" size="sm" decorative />
            收回上一位
          </button>
          <!-- 有放宽建议时，重新整理降为次要样式，让放宽按钮成为唯一主 CTA -->
          <button
            :class="discoveryStore.expandSuggestions.length > 0 ? 'btn-adjust' : 'btn-refresh'"
            @click="loadCandidates"
          >
            重新整理
          </button>
          <router-link to="/settings" class="btn-adjust">调整偏好</router-link>
        </div>
      </div>

      <!-- 卡片堆叠区域 -->
      <div v-else class="cards-container" role="application" :aria-label="currentCandidateAria">
        <!-- 候选人卡片 -->
        <div
          v-for="(candidate, index) in visibleCandidates"
          :key="candidate.user_id"
          class="candidate-card"
          :class="{
            'top-card': index === 0,
            'exit-right': index === 0 && exitDirection === 'right',
            'exit-left': index === 0 && exitDirection === 'left'
          }"
        >
          <!-- 照片 -->
          <div class="card-image">
            <img
              v-if="candidate.photos?.length"
              :src="candidate.photos[0]"
              :alt="candidate.display_name"
              loading="lazy"
              @error="(e) => (e.target.src = defaultAvatar)"
            />
            <div v-else class="image-placeholder">
              <span>{{ candidate.display_name[0] }}</span>
            </div>

            <!-- 配对分数标签 -->
            <div class="match-score">
              <Icon name="heart" size="sm" decorative class="score-icon" />
              <span class="score-value">{{ candidate.match_score }}%</span>
            </div>

            <!-- 举报按钮 -->
            <button
              v-if="index === 0"
              class="report-btn"
              title="举报此用户"
              aria-label="举报此用户"
              @click.stop="handleOpenReportModal(candidate)"
            >
              <Icon name="alert-outline" size="sm" decorative />
            </button>
          </div>

          <!-- 卡片资讯 -->
          <div
            class="card-info"
            :role="index === 0 ? 'button' : undefined"
            :tabindex="index === 0 ? 0 : undefined"
            :aria-label="index === 0 ? `查看 ${candidate.display_name} 的完整资料` : undefined"
            @click.stop="index === 0 ? openUserDetail(candidate) : null"
            @keydown.enter.stop="index === 0 ? openUserDetail(candidate) : null"
          >
            <div class="card-header">
              <h2 class="card-name">{{ candidate.display_name }}</h2>
              <span class="card-age">{{ candidate.age }}</span>
            </div>

            <!-- 距离 -->
            <p v-if="candidate.distance_km != null" class="card-distance">
              <Icon name="location" size="xs" decorative class="distance-icon" />
              {{ formatDistance(candidate.distance_km) }}
            </p>

            <!-- 兴趣标签（共同兴趣排前并高亮，作为配对理由） -->
            <div
              v-if="candidate.interests && candidate.interests.length > 0"
              class="card-interests"
            >
              <span
                v-for="tag in displayInterests(candidate, MAX_CARD_INTERESTS)"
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
            </div>

            <!-- 自我介绍 -->
            <p v-if="candidate.bio" class="card-bio">{{ candidate.bio }}</p>

            <!-- 点击查看详情提示 -->
            <div v-if="index === 0" class="view-detail-hint">
              <span><Icon name="hand" size="xs" decorative /> 点击查看完整资料</span>
            </div>
          </div>
        </div>
      </div>

      <!-- 荧幕阅读器播报区域 -->
      <div aria-live="polite" class="sr-only" role="status">
        {{ srAnnouncement }}
      </div>

      <!-- 键盘操作提示 -->
      <div v-if="discoveryStore.hasCandidates" class="keyboard-hint" aria-hidden="true">
        <span class="hint-key">←</span> 跳过
        <span class="hint-separator">|</span>
        <span class="hint-key">→</span> 喜欢
        <span class="hint-separator">|</span>
        <span class="hint-key">Enter</span> 查看详情
        <span class="hint-separator">|</span>
        <span class="hint-key">Backspace</span> 收回
      </div>

      <!-- 操作按钮 -->
      <div
        v-if="discoveryStore.hasCandidates"
        class="action-buttons"
        role="group"
        aria-label="配对操作"
      >
        <button
          class="action-btn rewind-btn"
          :disabled="isAnimating || !discoveryStore.canRewind"
          aria-label="收回上一位跳过的用户"
          title="收回上一位跳过的用户"
          @click="handleRewind"
        >
          <Icon name="undo" size="md" decorative class="btn-icon" />
          <span class="btn-text">收回</span>
        </button>

        <button
          class="action-btn pass-btn"
          :disabled="isAnimating"
          aria-label="跳过此用户"
          @click="handlePass"
        >
          <Icon name="close-outline" size="lg" decorative class="btn-icon" />
          <span class="btn-text">跳过</span>
          <div class="btn-ripple"></div>
        </button>

        <button
          class="action-btn like-btn"
          :disabled="isAnimating"
          aria-label="喜欢此用户"
          @click="handleLike"
        >
          <Icon name="heart" size="lg" decorative class="btn-icon" />
          <span class="btn-text">喜欢</span>
          <div class="btn-ripple"></div>
        </button>
      </div>
    </div>

    <!-- 配对成功弹窗 -->
    <MatchModal
      :show="showMatchModal"
      :matched-user="discoveryStore.lastMatchedUser"
      @close="handleCloseMatchModal"
    />

    <!-- 举报弹窗 -->
    <ReportModal
      :show="showReportModal"
      :reported-user="reportTarget"
      @close="handleCloseReportModal"
      @reported="handleReported"
    />

    <!-- 用户详情弹窗 -->
    <UserDetailModal :show="showUserDetail" :user="selectedUser || {}" @close="closeUserDetail" />
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onUnmounted } from 'vue'
import { useMessage } from 'naive-ui'
import { useDiscoveryStore } from '@/stores/discovery'
import Icon from '@/components/ui/Icon.vue'
import MatchModal from '@/components/MatchModal.vue'
import ReportModal from '@/components/ReportModal.vue'
import UserDetailModal from '@/components/UserDetailModal.vue'
import HeartLoader from '@/components/ui/HeartLoader.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { logger } from '@/utils/logger'
import { displayInterests } from '@/utils/interests'
import { formatDistance, isNearby } from '@/utils/distance'

const message = useMessage()
const discoveryStore = useDiscoveryStore()

// 预设头像（图片加载失败时使用）
const defaultAvatar = '/default-avatar.svg'

// 卡片最多显示的兴趣数
const MAX_CARD_INTERESTS = 5

// 荧幕阅读器播报文字
const srAnnouncement = ref('')

// 动画状态
const isAnimating = ref(false)
const exitDirection = ref('')

// 配对成功弹窗
const showMatchModal = ref(false)

// 举报弹窗
const showReportModal = ref(false)
const reportTarget = ref(null)

// 用户详情弹窗
const showUserDetail = ref(false)
const selectedUser = ref(null)

// 显示的候选人（最多显示 3 张卡片）
const visibleCandidates = computed(() => {
  return discoveryStore.candidates.slice(0, 3)
})

// 当前候选人的 aria-label
const currentCandidateAria = computed(() => {
  const c = discoveryStore.currentCandidate
  if (!c) return '没有候选人'
  const parts = [`候选人：${c.display_name}，${c.age}岁`]
  if (c.distance_km != null) {
    parts.push(isNearby(c.distance_km) ? '就在附近' : `距离${formatDistance(c.distance_km)}`)
  }
  if (c.match_score) parts.push(`配对分数${c.match_score}%`)
  parts.push('按左方向键跳过，右方向键喜欢，Enter查看详情')
  return parts.join('，')
})

/**
 * 播报荧幕阅读器讯息
 */
const announce = (text) => {
  // 先清空再设值，确保相同文字也能重新播报
  srAnnouncement.value = ''
  nextTick(() => {
    srAnnouncement.value = text
  })
}

/**
 * 键盘事件处理
 */
const handleKeydown = (event) => {
  // 在输入框内不拦截方向键
  const tag = event.target.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || event.target.isContentEditable) return

  if (isAnimating.value) return

  // 收回不依赖 currentCandidate：跳过最后一张卡（空池）也能收回
  if (event.key === 'Backspace') {
    event.preventDefault()
    handleRewind()
    return
  }

  if (!discoveryStore.currentCandidate) return

  switch (event.key) {
    case 'ArrowLeft':
      event.preventDefault()
      handlePass()
      if (isAnimating.value) announce('已跳过')
      break
    case 'ArrowRight':
      event.preventDefault()
      handleLike()
      if (isAnimating.value) announce('已喜欢')
      break
    case 'Enter':
      event.preventDefault()
      openUserDetail(discoveryStore.currentCandidate)
      break
  }
}

/**
 * 载入候选人列表
 */
const loadCandidates = async () => {
  try {
    await discoveryStore.browseCandidates(20)
    // 空池时才查放宽建议（失败由 store 吞掉，不影响空池画面）
    if (!discoveryStore.hasCandidates) {
      await discoveryStore.fetchExpandSuggestions()
    }
  } catch (error) {
    logger.error('载入候选人失败:', error)
  }
}

// 放宽建议
const applyingSuggestion = ref(false)

/**
 * 放宽建议的按钮文案
 * @param {{ type: 'distance' | 'age' }} suggestion
 */
const formatSuggestion = (suggestion) => {
  if (suggestion.type === 'distance') {
    return `距离放宽到 ${suggestion.suggested_max_distance_km} 公里`
  }
  return `年龄放宽到 ${suggestion.suggested_min_age}–${suggestion.suggested_max_age} 岁`
}

const applySuggestion = async (suggestion) => {
  if (applyingSuggestion.value) return
  applyingSuggestion.value = true
  try {
    await discoveryStore.applyExpandSuggestion(suggestion)
    message.success(`已${formatSuggestion(suggestion)}`)
    // 放宽后仍是空池 → 再查一次还能不能放宽
    if (!discoveryStore.hasCandidates) {
      await discoveryStore.fetchExpandSuggestions()
    }
  } catch (error) {
    logger.error('套用放宽建议失败:', error)
    message.error(discoveryStore.error || '更新偏好失败，请稍后再试')
  } finally {
    applyingSuggestion.value = false
  }
}

/**
 * 等待退场动画完成
 */
const waitForExitAnimation = () => {
  return new Promise((resolve) => {
    const card = document.querySelector('.top-card')
    if (!card) return resolve()

    const cleanup = () => {
      card.removeEventListener('animationend', onEnd)
      clearTimeout(timer)
      resolve()
    }
    const onEnd = () => cleanup()
    card.addEventListener('animationend', onEnd, { once: true })
    // 安全逾时：与动画时长 0.35s 匹配，加上缓冲
    const timer = setTimeout(cleanup, 400)
  })
}

/**
 * 统一处理卡片退场动作（喜欢/跳过）
 */
const handleCardAction = async (direction, apiCall) => {
  if (!discoveryStore.currentCandidate || isAnimating.value) return

  isAnimating.value = true
  const userId = discoveryStore.currentCandidate.user_id

  // 动画与 API 同时进行
  exitDirection.value = direction
  const [, result] = await Promise.all([
    waitForExitAnimation(),
    apiCall(userId).catch((error) => {
      logger.error('操作失败:', error)
      message.error(discoveryStore.error || '操作失败，请稍后再试')
      return null
    })
  ])

  // 动画播完 + API 完成后，才移除卡片并晋升下一张
  discoveryStore.removeCurrentCandidate()
  exitDirection.value = ''

  if (result?.is_match) {
    showMatchModal.value = true
  }

  if (discoveryStore.candidates.length < 5) {
    loadCandidates()
  }

  isAnimating.value = false
}

// isAnimating 已防止重复执行，不需额外 throttle
const handleLike = () => handleCardAction('right', (uid) => discoveryStore.likeUser(uid))
const handlePass = () => handleCardAction('left', (uid) => discoveryStore.passUser(uid))

/**
 * 收回上一位跳过的用户（Rewind）
 * 只支援撤销跳过：喜欢可能已触发配对与通知，不可撤销
 */
const handleRewind = async () => {
  if (isAnimating.value || !discoveryStore.canRewind) return

  isAnimating.value = true
  try {
    const card = await discoveryStore.rewindLastPass()
    if (card) {
      announce(`已收回 ${card.display_name}`)
      message.success(`已收回 ${card.display_name}`)
    }
  } catch (error) {
    logger.error('收回失败:', error)
    message.error(discoveryStore.error || '收回失败，请稍后再试')
  } finally {
    isAnimating.value = false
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
 * 开启举报弹窗
 */
const handleOpenReportModal = (candidate) => {
  reportTarget.value = candidate
  showReportModal.value = true
}

/**
 * 关闭举报弹窗
 */
const handleCloseReportModal = () => {
  showReportModal.value = false
  reportTarget.value = null
}

/**
 * 举报成功处理
 */
const handleReported = () => {
  // 举报成功后，自动跳过该用户
  if (discoveryStore.currentCandidate) {
    handlePass()
  }
}

/**
 * 开启用户详情弹窗
 */
const openUserDetail = (candidate) => {
  selectedUser.value = candidate
  showUserDetail.value = true
}

/**
 * 关闭用户详情弹窗
 */
const closeUserDetail = () => {
  showUserDetail.value = false
  selectedUser.value = null
}

// 绑定全域事件监听器
onMounted(async () => {
  document.addEventListener('keydown', handleKeydown)
  await loadCandidates()
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
})
</script>

<style scoped>
.discovery {
  min-height: 100vh;
  background: linear-gradient(135deg, var(--color-primary-50) 0%, var(--color-primary-100) 100%);
  padding: var(--space-5);
}

.container {
  max-width: 600px;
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

.back-home-btn .btn-text {
  font-size: var(--font-size-base);
}

.page-title {
  text-align: center;
  font-size: var(--font-size-4xl);
  font-weight: 700;
  color: var(--color-text-primary);
  margin-bottom: var(--space-8);
}

/* 载入中 */
.loading {
  text-align: center;
  padding: var(--space-16) var(--space-5);
  display: flex;
  justify-content: center;
  align-items: center;
}

/* 错误讯息 */
.error-message {
  text-align: center;
  padding: var(--space-10) var(--space-5);
}

.error-message p {
  color: var(--color-error-500);
  font-size: var(--font-size-base);
  margin-bottom: var(--space-5);
}

.btn-retry {
  padding: var(--space-3) var(--space-8);
  background: var(--color-like);
  color: white;
  border: none;
  border-radius: var(--radius-full);
  font-size: var(--font-size-base);
  font-weight: var(--font-weight-semibold);
  cursor: pointer;
  transition: all var(--duration-slow) var(--easing-default);
}

.btn-retry:hover {
  background: var(--color-like-hover);
  transform: translateY(-2px);
}

/* 空状态 */
.empty-state {
  text-align: center;
  padding: var(--space-16) var(--space-5);
}

.empty-icon {
  margin-bottom: var(--space-5);
  color: var(--color-like);
}

/* 放大空状态搜寻图标 */
.empty-search-icon {
  transform: scale(1.67); /* 80px / 48px ≈ 1.67 */
}

.empty-state h2 {
  font-size: var(--font-size-2xl);
  color: var(--color-text-primary);
  margin-bottom: var(--space-3);
}

.empty-state p {
  font-size: var(--font-size-base);
  color: var(--color-text-muted);
  margin-bottom: var(--space-8);
}

.btn-refresh {
  padding: var(--space-3) var(--space-8);
  background: var(--color-like);
  color: white;
  border: none;
  border-radius: var(--radius-full);
  font-size: var(--font-size-base);
  font-weight: var(--font-weight-semibold);
  cursor: pointer;
  transition: all var(--duration-slow) var(--easing-default);
}

.btn-refresh:hover {
  background: var(--color-like-hover);
  transform: translateY(-2px);
}

/* 放宽建议 */
.expand-actions {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-6);
}

.btn-expand {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 44px;
  padding: var(--space-3) var(--space-6);
  background: var(--color-primary-gradient);
  color: #fff;
  border: none;
  border-radius: var(--radius-full);
  font-size: var(--font-size-base);
  font-weight: var(--font-weight-semibold);
  cursor: pointer;
  box-shadow: var(--shadow-md);
  transition: all var(--duration-slow) var(--easing-default);
}

.btn-expand:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: var(--shadow-lg);
}

.btn-expand:disabled {
  opacity: 0.6;
  cursor: wait;
}

.expand-count {
  padding: 2px var(--space-2);
  background: rgba(255, 255, 255, 0.25);
  border-radius: var(--radius-full);
  font-size: var(--font-size-sm);
}

.empty-secondary-actions {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: var(--space-4);
  flex-wrap: wrap;
}

.btn-adjust {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: var(--space-3) var(--space-6);
  background: transparent;
  border: none;
  cursor: pointer;
  color: var(--color-primary-accessible);
  font-size: var(--font-size-base);
  font-weight: var(--font-weight-semibold);
  text-decoration: none;
  border-radius: var(--radius-full);
  transition: background var(--duration-slow) var(--easing-default);
}

.btn-adjust:hover {
  background: var(--color-primary-alpha-10);
}

/* 键盘操作提示 */
.keyboard-hint {
  text-align: center;
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  margin-bottom: var(--space-2);
}

.hint-key {
  display: inline-block;
  padding: 2px 8px;
  background: rgba(255, 255, 255, 0.8);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  font-family: monospace;
  font-size: var(--font-size-xs);
  font-weight: var(--font-weight-semibold);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.1);
}

.hint-separator {
  margin: 0 var(--space-2);
  color: var(--color-border);
}

/* 卡片容器 */
.cards-container {
  position: relative;
  width: 100%;
  height: min(600px, 70vh);
  margin-bottom: var(--space-8);
}

/* 候选人卡片 */
.candidate-card {
  position: absolute;
  width: 100%;
  height: 100%;
  background: var(--color-surface);
  border-radius: var(--radius-xl);
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.15);
  overflow: hidden;
  transition:
    transform 0.3s ease,
    opacity 0.3s ease;
  border: 1px solid rgba(255, 255, 255, 0.8);
}

.candidate-card:nth-child(2) {
  transform: scale(0.95) translateY(10px);
  opacity: 0.8;
  z-index: 1;
}

.candidate-card:nth-child(3) {
  transform: scale(0.9) translateY(20px);
  opacity: 0.6;
  z-index: 0;
}

.top-card {
  z-index: 10;
}

/* will-change 仅在动画期间启用，避免永久占用 GPU 记忆体 */
.candidate-card.exit-right,
.candidate-card.exit-left {
  will-change: transform, opacity;
}

.top-card:hover {
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.2);
}

/* 卡片退场动画 — 使用 @keyframes 取代 transition，更流畅 */
.candidate-card.exit-right {
  animation: exit-right 0.35s var(--easing-default) forwards;
}

.candidate-card.exit-left {
  animation: exit-left 0.35s var(--easing-default) forwards;
}

@keyframes exit-right {
  0% {
    transform: translateX(0) rotate(0deg);
    opacity: 1;
  }
  100% {
    transform: translateX(120%) rotate(15deg);
    opacity: 0;
  }
}

@keyframes exit-left {
  0% {
    transform: translateX(0) rotate(0deg);
    opacity: 1;
  }
  100% {
    transform: translateX(-120%) rotate(-15deg);
    opacity: 0;
  }
}

/* 卡片图片 */
.card-image {
  position: relative;
  width: 100%;
  height: 360px; /* 减少高度以确保 card-info 完全显示 */
  overflow: hidden;
}

.card-image img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.image-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #ff6b6b, #ff8e53);
  color: white;
  font-size: 120px;
  font-weight: bold;
}

/* 配对分数标签 */
.match-score {
  position: absolute;
  top: 20px;
  right: 20px;
  background: rgba(255, 255, 255, 0.95);
  padding: 8px 16px;
  border-radius: var(--radius-xl);
  display: flex;
  align-items: center;
  gap: var(--space-2);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
}

.score-icon {
  display: inline-flex;
  color: var(--color-like);
}

.score-value {
  font-size: var(--font-size-base);
  font-weight: var(--font-weight-bold);
  color: var(--color-like-accessible);
}

/* 举报按钮 */
.report-btn {
  position: absolute;
  top: 20px;
  left: 20px;
  width: 44px;
  height: 44px;
  background: rgba(255, 255, 255, 0.95);
  border: none;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--font-size-xl);
  cursor: pointer;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
  transition: all 0.2s ease;
  z-index: 10;
}

.report-btn:hover {
  background: var(--color-surface);
  transform: scale(1.1);
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.15);
}

.report-btn:active {
  transform: scale(0.95);
}

/* 卡片资讯 */
.card-info {
  padding: var(--space-5);
  cursor: pointer;
  transition: background-color 0.2s ease;
}

.top-card .card-info:hover {
  background-color: var(--color-surface-hover);
}

.card-header {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.card-name {
  font-size: var(--font-size-3xl);
  font-weight: 700;
  color: var(--color-text-primary);
  margin: 0;
}

.card-age {
  font-size: var(--font-size-2xl);
  color: var(--color-text-muted);
}

.card-distance {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  margin: 0 0 var(--space-4);
}

.distance-icon {
  display: inline-flex;
}

.card-interests {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
  margin-bottom: var(--space-4);
}

.interest-tag {
  display: inline-block;
  padding: var(--space-2) var(--space-3);
  background: var(--color-primary-alpha-10);
  color: var(--color-primary-600);
  border-radius: var(--radius-lg);
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-medium);
}

/* 共同兴趣：实色主色底 + 白字（对比 ≈ 4.9:1，符合 WCAG AA 小字） */
.interest-tag--common {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  background: var(--color-primary-600);
  color: #fff;
  font-weight: var(--font-weight-semibold);
}

.card-bio {
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  line-height: 1.5;
  margin: 0;
}

/* 点击查看详情提示 */
.view-detail-hint {
  margin-top: var(--space-3);
  text-align: center;
  font-size: var(--font-size-sm);
  color: var(--color-like-accessible);
  font-weight: var(--font-weight-medium);
  transition: all var(--duration-normal) var(--easing-default);
}

.top-card .card-info:hover .view-detail-hint {
  color: var(--color-like-hover);
  transform: scale(1.05);
}

/* 操作按钮 */
.action-buttons {
  display: flex;
  justify-content: center;
  gap: var(--space-10);
  padding: var(--space-5) 0;
}

.action-btn {
  position: relative;
  width: 90px;
  height: 90px;
  border: none;
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 8px 25px rgba(0, 0, 0, 0.18);
  overflow: hidden;
}

.action-btn::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  width: 0;
  height: 0;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.3);
  transform: translate(-50%, -50%);
  transition:
    width 0.6s,
    height 0.6s;
}

.action-btn:active::before {
  width: 300px;
  height: 300px;
  transition:
    width 0s,
    height 0s;
}

.action-btn:hover:not(:disabled) {
  transform: scale(1.15) translateY(-3px);
}

.action-btn:active:not(:disabled) {
  transform: scale(1.05);
}

.action-btn:focus-visible {
  outline: 3px solid var(--color-primary-600);
  outline-offset: 4px;
}

.action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 收回按钮：比主按钮小一号，amber 色系与跳过/喜欢区隔 */
.rewind-btn {
  width: 64px;
  height: 64px;
  align-self: center;
  background: var(--color-surface);
  color: var(--color-warning-600);
  border: 3px solid var(--color-warning-400);
}

.rewind-btn:hover:not(:disabled) {
  background: var(--color-warning-400);
  color: white;
  box-shadow: 0 10px 30px rgba(234, 179, 8, 0.35);
}

.pass-btn {
  background: var(--color-background-light);
  color: var(--color-text-muted);
  border: 3px solid var(--color-border);
}

.pass-btn:hover:not(:disabled) {
  background: var(--color-border);
  color: var(--color-text-primary);
  border-color: var(--color-border);
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.2);
}

.like-btn {
  background: var(--color-like-gradient);
  color: white;
  border: 3px solid transparent;
}

.like-btn:hover:not(:disabled) {
  background: linear-gradient(135deg, var(--color-like-hover), var(--color-like));
  box-shadow: var(--shadow-like-hover);
}

.action-btn .btn-icon {
  display: flex;
  position: relative;
  z-index: 1;
  transition: transform var(--duration-slow) var(--easing-default);
}

.action-btn:hover:not(:disabled) .btn-icon {
  transform: scale(1.1);
}

.btn-text {
  font-size: var(--font-size-xs);
  font-weight: 700;
  margin-top: var(--space-1);
  position: relative;
  z-index: 1;
  letter-spacing: 0.5px;
}

.btn-ripple {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  border-radius: 50%;
}

/* 响应式设计 */
@media (max-width: 768px) {
  .cards-container {
    height: min(500px, 65vh);
  }

  .card-image {
    height: 350px;
  }

  .card-name {
    font-size: 24px;
  }

  .action-btn {
    width: 75px;
    height: 75px;
  }

  .action-btn.rewind-btn {
    width: 56px;
    height: 56px;
  }

  .btn-icon {
    font-size: 32px;
  }
}

@media (max-width: 480px) {
  .cards-container {
    height: min(450px, 60vh);
  }

  .card-image {
    height: 280px;
  }

  .action-buttons {
    gap: var(--space-6);
  }

  .action-btn {
    width: 70px;
    height: 70px;
  }

  .action-btn.rewind-btn {
    width: 52px;
    height: 52px;
  }
}

/* 功能性动画：卡片退场与晋升需要视觉回馈，在减少动态偏好下保留但用更柔和的效果 */
@media (prefers-reduced-motion: reduce) {
  .candidate-card.exit-right,
  .candidate-card.exit-left {
    animation-duration: 0.3s !important;
  }

  .candidate-card {
    transition-duration: 0.25s !important;
  }
}
</style>
