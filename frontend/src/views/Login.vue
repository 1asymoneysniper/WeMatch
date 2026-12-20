<template>
  <div class="auth-container">
    <div class="auth-card">
      <div class="auth-header">
        <div class="logo-animation">
          <div class="logo-hearts">
            <Icon name="heart" size="xl" decorative class="heart-icon heart-main" />
            <Icon name="heart" size="lg" decorative class="heart-icon heart-small" />
          </div>
        </div>
        <h1>欢迎回来</h1>
        <p>登入 WeMatch 开始配对</p>
      </div>

      <!-- 锁定警告 -->
      <div v-if="isLocked" class="lockout-warning">
        <div class="lockout-icon"><Icon name="lock" size="xl" decorative /></div>
        <div class="lockout-message">帐号已暂时锁定</div>
        <div class="lockout-countdown">请于 {{ formatCountdown(lockoutCountdown) }} 后再试</div>
      </div>

      <form v-else class="auth-form" @submit.prevent="handleLogin">
        <!-- Email -->
        <FloatingInput
          id="email"
          v-model="formData.email"
          label="Email"
          type="email"
          autocomplete="email"
          :disabled="isLoading"
          :required="true"
        />

        <!-- 密码 -->
        <FloatingInput
          id="password"
          v-model="formData.password"
          label="密码"
          type="password"
          autocomplete="current-password"
          :disabled="isLoading"
          :required="true"
          :error="error"
          :show-password-toggle="true"
        />

        <!-- 剩余尝试次数警告 -->
        <div v-if="showAttemptsWarning" class="attempts-warning">
          <Icon name="warning" size="sm" decorative /> 剩余
          {{ loginLimitInfo.remainingAttempts }} 次尝试机会
        </div>

        <!-- 忘记密码连结 -->
        <div class="forgot-password-link">
          <router-link to="/forgot-password">忘记密码？</router-link>
        </div>

        <!-- 送出按钮 -->
        <AnimatedButton
          type="submit"
          variant="primary"
          :disabled="!isFormValid"
          :loading="isLoading"
        >
          <span v-if="!isLoading"><Icon name="flash" size="sm" decorative /> 登入</span>
        </AnimatedButton>
      </form>

      <!-- 前往注册 -->
      <div class="auth-footer">
        <p>
          还没有帐号？
          <router-link to="/register" class="register-link">立即注册 →</router-link>
        </p>
      </div>
    </div>

    <!-- 装饰性背景元素 -->
    <div class="bg-decoration">
      <div class="circle circle-1"></div>
      <div class="circle circle-2"></div>
      <div class="circle circle-3"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { resetRedirectFlag } from '@/api/client'
import { discreteMessage } from '@/utils/discreteApi'
import AnimatedButton from '@/components/ui/AnimatedButton.vue'
import FloatingInput from '@/components/ui/FloatingInput.vue'
import Icon from '@/components/ui/Icon.vue'

const router = useRouter()
const userStore = useUserStore()

// 表单资料
const formData = ref({
  email: '',
  password: ''
})

// 错误讯息
const error = ref('')

// 载入状态
const isLoading = computed(() => userStore.isLoading)

// 登入限制状态
const loginLimitInfo = computed(() => userStore.loginLimitInfo)
const isLocked = computed(() => loginLimitInfo.value.isLocked)

// 倒计时相关
const lockoutCountdown = ref(0)
let countdownTimer = null

// 是否显示剩余次数警告（少于等于 3 次时显示）
const showAttemptsWarning = computed(() => {
  const remaining = loginLimitInfo.value.remainingAttempts
  return remaining !== null && remaining <= 3 && remaining > 0
})

// 格式化倒计时（分:秒）
const formatCountdown = (seconds) => {
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

// 开始倒计时
const startCountdown = (seconds) => {
  lockoutCountdown.value = seconds
  clearInterval(countdownTimer)

  countdownTimer = setInterval(() => {
    lockoutCountdown.value--
    if (lockoutCountdown.value <= 0) {
      clearInterval(countdownTimer)
      // 重置锁定状态
      userStore.resetLoginLimitInfo()
    }
  }, 1000)
}

// 监听锁定状态变化
watch(
  () => loginLimitInfo.value.lockoutSeconds,
  (newVal) => {
    if (newVal > 0) {
      startCountdown(newVal)
    }
  }
)

// 重置登入跳转旗标，避免 client.js 中 isRedirectingToLogin 永久卡在 true
onMounted(() => {
  resetRedirectFlag()
})

// 清理定时器
onUnmounted(() => {
  clearInterval(countdownTimer)
})

// 表单验证
const isFormValid = computed(() => {
  return formData.value.email && formData.value.password
})

/**
 * 处理登入
 */
const handleLogin = async () => {
  error.value = ''

  // 呼叫 API
  const success = await userStore.login({
    email: formData.value.email,
    password: formData.value.password
  })

  if (success) {
    // 宽限期内登入触发帐号复原（取消删除程序）
    if (userStore.accountRestored) {
      discreteMessage.success('帐号已成功复原，欢迎回来！')
    }
    // 登入成功，导向首页
    router.push('/')
  } else {
    // 显示错误讯息
    error.value = userStore.error
  }
}
</script>

<style scoped>
.auth-container {
  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--color-primary-gradient);
  padding: var(--space-5);
  overflow: hidden;
}

/* 装饰性背景动画 */
.bg-decoration {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  overflow: hidden;
  pointer-events: none;
  z-index: 0;
}

.circle {
  position: absolute;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.1);
  animation: float 60s infinite ease-in-out;
}

.circle-1 {
  width: 300px;
  height: 300px;
  top: -100px;
  left: -100px;
  animation-delay: 0s;
}

.circle-2 {
  width: 200px;
  height: 200px;
  bottom: -50px;
  right: -50px;
  animation-delay: 5s;
}

.circle-3 {
  width: 150px;
  height: 150px;
  top: 50%;
  right: 10%;
  animation-delay: 10s;
}

@keyframes float {
  0%,
  100% {
    transform: translate(0, 0);
  }
  50% {
    transform: translate(10px, -10px);
  }
}

.auth-card {
  position: relative;
  z-index: 1;
  background: rgba(255, 255, 255, 0.97);
  border-radius: var(--radius-2xl);
  padding: var(--space-12);
  max-width: 450px;
  width: 100%;
  box-shadow:
    var(--shadow-2xl),
    0 0 0 1px rgba(255, 255, 255, 0.2);
  animation: slideUp var(--duration-slower) var(--easing-out);
}

@keyframes slideUp {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.auth-header {
  text-align: center;
  margin-bottom: 40px;
}

.logo-animation {
  margin-bottom: 20px;
}

.logo-hearts {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 80px;
  height: 64px;
}

.heart-icon {
  color: var(--color-like);
  filter: drop-shadow(0 4px 8px rgba(255, 107, 107, 0.3));
}

.heart-main {
  animation: heartBeat 1.5s infinite;
}

.heart-small {
  position: absolute;
  right: 0;
  bottom: 0;
  color: #f093fb;
  animation: heartBeat 1.5s infinite;
  animation-delay: 0.2s;
}

@keyframes heartBeat {
  0%,
  100% {
    transform: scale(1);
  }
  10%,
  30% {
    transform: scale(1.1);
  }
  20%,
  40% {
    transform: scale(0.9);
  }
}

.auth-header h1 {
  font-size: var(--font-size-3xl);
  font-weight: var(--font-weight-bold);
  background: var(--color-primary-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  margin-bottom: var(--space-2);
}

.auth-header p {
  color: var(--color-text-secondary);
  font-size: 1rem;
  font-weight: 500;
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* 锁定警告样式 */
.lockout-warning {
  text-align: center;
  padding: var(--space-8);
  background: var(--color-like-gradient);
  border-radius: var(--radius-md);
  color: white;
  margin-bottom: var(--space-6);
}

.lockout-icon {
  font-size: 3rem;
  margin-bottom: 1rem;
}

.lockout-message {
  font-size: 1.2rem;
  font-weight: 600;
  margin-bottom: 0.5rem;
}

.lockout-countdown {
  font-size: 1.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

/* 剩余尝试次数警告 */
.attempts-warning {
  background: #fff3cd;
  border: 1px solid #ffc107;
  color: #856404;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  margin-bottom: 0.5rem;
  text-align: center;
  font-weight: 500;
}

.forgot-password-link {
  text-align: right;
  margin-top: 4px;
  margin-bottom: 8px;
}

.forgot-password-link a {
  color: var(--color-primary-600);
  text-decoration: none;
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-medium);
  transition: color var(--duration-slow) var(--easing-default);
}

.forgot-password-link a:hover {
  color: var(--color-primary-700);
  text-decoration: underline;
}

.auth-footer {
  margin-top: 32px;
  text-align: center;
  padding-top: 24px;
  border-top: 1px solid var(--color-border);
}

.auth-footer p {
  color: var(--color-text-secondary);
  font-size: 0.95rem;
}

.register-link {
  color: var(--color-primary-600);
  text-decoration: none;
  font-weight: var(--font-weight-semibold);
  transition: all var(--duration-slow) var(--easing-default);
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}

.register-link:hover {
  color: var(--color-primary-700);
  gap: var(--space-2);
}

/* 响应式设计 */
@media (max-width: 480px) {
  .auth-card {
    padding: 32px 24px;
  }

  .auth-header h1 {
    font-size: 1.8rem;
  }

  .logo-hearts {
    width: 64px;
    height: 52px;
  }
}

/* prefers-reduced-motion 由 tokens.css 全域处理 */
</style>
