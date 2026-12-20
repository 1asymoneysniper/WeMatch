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
        <h1>加入 WeMatch</h1>
        <p>开始你的交友之旅</p>
      </div>

      <form class="auth-form" @submit.prevent="handleRegister">
        <!-- Email -->
        <FloatingInput
          id="email"
          v-model="formData.email"
          label="Email"
          type="email"
          :disabled="isLoading"
          :required="true"
        />

        <!-- 密码 -->
        <div class="password-group">
          <FloatingInput
            id="password"
            v-model="formData.password"
            label="密码"
            type="password"
            :disabled="isLoading"
            :required="true"
            :show-password-toggle="true"
          />
          <div class="password-strength">
            <div class="strength-bar" :class="passwordStrengthClass"></div>
          </div>
          <small class="hint">必须包含大小写字母和数字，至少 8 个字元</small>
        </div>

        <!-- 确认密码 -->
        <FloatingInput
          id="confirmPassword"
          v-model="formData.confirmPassword"
          label="确认密码"
          type="password"
          :disabled="isLoading"
          :required="true"
          :error="passwordMismatchError"
          :show-password-toggle="true"
        />

        <!-- 出生日期 -->
        <div class="date-group">
          <label for="dateOfBirth" class="date-label">出生日期</label>
          <input
            id="dateOfBirth"
            v-model="formData.date_of_birth"
            type="date"
            class="date-input"
            required
            :disabled="isLoading"
            :max="maxDate"
          />
          <small class="hint">必须年满 18 岁</small>
        </div>

        <!-- 错误讯息 -->
        <div v-if="error" class="error-message">
          <Icon name="warning" size="sm" decorative />
          <span>{{ error }}</span>
        </div>

        <!-- 送出按钮 -->
        <AnimatedButton
          type="submit"
          variant="secondary"
          :disabled="!isFormValid"
          :loading="isLoading"
        >
          <span v-if="!isLoading"><Icon name="rocket" size="sm" decorative /> 注册</span>
        </AnimatedButton>
      </form>

      <!-- 前往登入 -->
      <div class="auth-footer">
        <p>
          已有帐号？
          <router-link to="/login" class="login-link">立即登入 →</router-link>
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
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import AnimatedButton from '@/components/ui/AnimatedButton.vue'
import FloatingInput from '@/components/ui/FloatingInput.vue'
import Icon from '@/components/ui/Icon.vue'

const router = useRouter()
const userStore = useUserStore()

// 表单资料
const formData = ref({
  email: '',
  password: '',
  confirmPassword: '',
  date_of_birth: ''
})

// 错误讯息
const error = ref('')

// 载入状态
const isLoading = computed(() => userStore.isLoading)

// 计算 18 年前的日期（用于日期选择器的最大值）
const maxDate = computed(() => {
  const date = new Date()
  date.setFullYear(date.getFullYear() - 18)
  return date.toISOString().split('T')[0]
})

// 密码强度计算
const passwordStrength = computed(() => {
  const password = formData.value.password
  if (!password) return 0

  let strength = 0
  if (password.length >= 8) strength++
  if (/[A-Z]/.test(password)) strength++
  if (/[a-z]/.test(password)) strength++
  if (/\d/.test(password)) strength++
  if (/[^A-Za-z0-9]/.test(password)) strength++

  return strength
})

const passwordStrengthClass = computed(() => {
  const strength = passwordStrength.value
  if (strength <= 1) return 'weak'
  if (strength <= 3) return 'medium'
  return 'strong'
})

// 密码不匹配错误
const passwordMismatchError = computed(() => {
  if (!formData.value.confirmPassword) return ''
  if (formData.value.password !== formData.value.confirmPassword) {
    return '密码不一致'
  }
  return ''
})

// 表单验证
const isFormValid = computed(() => {
  return (
    formData.value.email &&
    formData.value.password.length >= 8 &&
    formData.value.password === formData.value.confirmPassword &&
    formData.value.date_of_birth &&
    passwordStrength.value >= 3
  )
})

/**
 * 处理注册
 */
const handleRegister = async () => {
  error.value = ''

  // 验证密码一致
  if (formData.value.password !== formData.value.confirmPassword) {
    error.value = '密码不一致'
    return
  }

  // 验证密码强度
  const password = formData.value.password
  if (!/[A-Z]/.test(password)) {
    error.value = '密码必须包含至少一个大写字母'
    return
  }
  if (!/[a-z]/.test(password)) {
    error.value = '密码必须包含至少一个小写字母'
    return
  }
  if (!/\d/.test(password)) {
    error.value = '密码必须包含至少一个数字'
    return
  }

  // 呼叫 API
  const success = await userStore.register({
    email: formData.value.email,
    password: formData.value.password,
    date_of_birth: formData.value.date_of_birth
  })

  if (success) {
    // 注册成功，导向 Email 验证页面
    router.push('/verify-email')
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
  background: var(--color-secondary-gradient);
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
  animation: float 20s infinite ease-in-out;
}

.circle-1 {
  width: 300px;
  height: 300px;
  top: -100px;
  right: -100px;
  animation-delay: 0s;
}

.circle-2 {
  width: 200px;
  height: 200px;
  bottom: -50px;
  left: -50px;
  animation-delay: 5s;
}

.circle-3 {
  width: 150px;
  height: 150px;
  top: 50%;
  left: 10%;
  animation-delay: 10s;
}

@keyframes float {
  0%,
  100% {
    transform: translate(0, 0) scale(1);
  }
  33% {
    transform: translate(30px, -30px) scale(1.1);
  }
  66% {
    transform: translate(-20px, 20px) scale(0.9);
  }
}

.auth-card {
  position: relative;
  z-index: 1;
  background: rgba(255, 255, 255, 0.97);
  border-radius: var(--radius-2xl);
  padding: var(--space-10);
  max-width: 480px;
  width: 100%;
  box-shadow:
    var(--shadow-2xl),
    0 0 0 1px rgba(255, 255, 255, 0.2);
  animation: slideUp var(--duration-slower) var(--easing-out);
  max-height: 90vh;
  overflow-y: auto;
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
  margin-bottom: 32px;
}

.logo-animation {
  margin-bottom: 16px;
}

.logo-hearts {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 58px;
}

.heart-icon {
  color: #f5576c;
  filter: drop-shadow(0 4px 8px rgba(245, 87, 108, 0.3));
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
  font-size: var(--font-size-2xl);
  font-weight: var(--font-weight-bold);
  background: var(--color-secondary-gradient);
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

.password-group {
  margin-bottom: 16px;
}

.password-strength {
  width: 100%;
  height: 4px;
  background: var(--color-border);
  border-radius: 2px;
  overflow: hidden;
  margin-top: -16px;
  margin-bottom: 4px;
}

.strength-bar {
  height: 100%;
  transition: all 0.3s ease;
  border-radius: 2px;
}

.strength-bar.weak {
  width: 33%;
  background: linear-gradient(90deg, #f44336, #e91e63);
}

.strength-bar.medium {
  width: 66%;
  background: linear-gradient(90deg, #ff9800, #ffc107);
}

.strength-bar.strong {
  width: 100%;
  background: linear-gradient(90deg, #4caf50, #66bb6a);
}

.hint {
  color: var(--color-text-secondary);
  font-size: 0.8rem;
  font-weight: 500;
  margin-top: -8px;
  display: block;
}

.date-group {
  margin-bottom: 16px;
}

.date-label {
  display: block;
  font-weight: 600;
  color: var(--color-text-primary);
  font-size: 0.85rem;
  margin-bottom: 8px;
}

.date-input {
  width: 100%;
  padding: 14px 16px;
  border: 2px solid var(--color-border);
  border-radius: 12px;
  font-size: 1rem;
  background: white;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  outline: none;
  font-family: inherit;
}

.date-input:focus {
  border-color: #f5576c;
  box-shadow: 0 0 0 4px rgba(245, 87, 108, 0.1);
}

.date-input:disabled {
  background-color: var(--color-background-light);
  cursor: not-allowed;
  opacity: 0.7;
}

.error-message {
  display: flex;
  align-items: center;
  gap: 8px;
  background: linear-gradient(135deg, #fff5f5, #ffe5e5);
  color: var(--color-error-500);
  padding: 12px 16px;
  border-radius: 12px;
  font-size: 0.9rem;
  border: 1px solid #ffcccc;
  animation: shake 0.5s ease;
}

@keyframes shake {
  0%,
  100% {
    transform: translateX(0);
  }
  25% {
    transform: translateX(-10px);
  }
  75% {
    transform: translateX(10px);
  }
}

.error-icon {
  font-size: 1.2rem;
}

.auth-footer {
  margin-top: 24px;
  text-align: center;
  padding-top: 20px;
  border-top: 1px solid var(--color-border);
}

.auth-footer p {
  color: var(--color-text-secondary);
  font-size: 0.95rem;
}

.login-link {
  color: var(--color-secondary-500);
  text-decoration: none;
  font-weight: var(--font-weight-semibold);
  transition: all var(--duration-slow) var(--easing-default);
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}

.login-link:hover {
  color: var(--color-secondary-600);
  gap: var(--space-2);
}

/* 自定义滚动条 */
.auth-card::-webkit-scrollbar {
  width: 6px;
}

.auth-card::-webkit-scrollbar-track {
  background: transparent;
}

.auth-card::-webkit-scrollbar-thumb {
  background: linear-gradient(135deg, #f093fb, #f5576c);
  border-radius: 3px;
}

/* 响应式设计 */
@media (max-width: 480px) {
  .auth-card {
    padding: 32px 24px;
  }

  .auth-header h1 {
    font-size: 1.75rem;
  }

  .logo-hearts {
    width: 60px;
    height: 48px;
  }
}

/* prefers-reduced-motion 由 tokens.css 全域处理 */
</style>
