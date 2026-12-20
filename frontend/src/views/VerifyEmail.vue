<template>
  <div class="auth-container">
    <div class="auth-card">
      <div class="auth-header">
        <div class="logo-animation">
          <Icon name="chat" size="xl" decorative />
        </div>
        <h1>验证您的 Email</h1>
        <p>我们已发送验证码至</p>
        <p class="email-display">{{ userEmail }}</p>
      </div>

      <!-- 验证成功状态 -->
      <div v-if="verifySuccess" class="success-state">
        <div class="success-icon"><Icon name="check-circle" size="xl" decorative /></div>
        <h2>验证成功！</h2>
        <p class="success-text">正在前往个人资料页面...</p>
      </div>

      <!-- 验证码输入表单 -->
      <form v-else class="auth-form" @submit.prevent="handleVerify">
        <p class="instruction">请输入 6 位数验证码</p>

        <!-- 6 位数验证码输入框 -->
        <div class="code-inputs">
          <input
            v-for="i in 6"
            :key="i"
            :ref="
              (el) => {
                if (el) codeInputs[i - 1] = el
              }
            "
            v-model="codeDigits[i - 1]"
            type="text"
            inputmode="numeric"
            maxlength="1"
            :disabled="isLoading"
            :aria-label="`验证码第 ${i} 位，共 6 位`"
            class="code-input"
            :class="{ 'has-value': codeDigits[i - 1] }"
            @input="handleCodeInput(i - 1, $event)"
            @keydown="handleKeyDown(i - 1, $event)"
            @paste="handlePaste"
            @focus="handleFocus(i - 1)"
          />
        </div>

        <!-- 错误讯息 -->
        <p v-if="error" class="error-message">{{ error }}</p>

        <!-- 验证按钮 -->
        <AnimatedButton
          type="submit"
          variant="primary"
          :disabled="!isCodeComplete || isLoading"
          :loading="isLoading"
        >
          <span v-if="!isLoading">验证 Email</span>
        </AnimatedButton>

        <!-- 重新发送区块 -->
        <div class="resend-section">
          <p v-if="cooldownSeconds > 0" class="cooldown-text">
            {{ cooldownSeconds }} 秒后可重新发送
          </p>
          <button
            v-else
            type="button"
            :disabled="isResending"
            class="resend-btn"
            @click="handleResend"
          >
            {{ isResending ? '发送中...' : '重新发送验证码' }}
          </button>
          <p v-if="resendSuccess" class="resend-success">验证码已重新发送，请查收邮件</p>
        </div>

        <!-- 提示 -->
        <div class="hint-section">
          <p class="hint-text">没有收到邮件？请检查垃圾邮件资料夹</p>
        </div>
      </form>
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
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import AnimatedButton from '@/components/ui/AnimatedButton.vue'
import Icon from '@/components/ui/Icon.vue'

const router = useRouter()
const userStore = useUserStore()

// 验证码相关
const codeDigits = ref(['', '', '', '', '', ''])
const codeInputs = ref([])

// 状态
const isLoading = ref(false)
const isResending = ref(false)
const error = ref('')
const verifySuccess = ref(false)
const resendSuccess = ref(false)

// 60 秒冷却倒计时
const cooldownSeconds = ref(0)
let cooldownTimer = null

// 计算属性
const userEmail = computed(() => userStore.user?.email || '您的邮箱')
const isCodeComplete = computed(() => codeDigits.value.every((d) => d !== ''))
const verificationCode = computed(() => codeDigits.value.join(''))

// 处理验证码输入
const handleCodeInput = (index, event) => {
  const value = event.target.value.replace(/\D/g, '')
  codeDigits.value[index] = value

  // 自动聚焦下一个输入框
  if (value && index < 5) {
    codeInputs.value[index + 1]?.focus()
  }
}

// 处理键盘事件
const handleKeyDown = (index, event) => {
  // Backspace 时聚焦前一个输入框
  if (event.key === 'Backspace' && !codeDigits.value[index] && index > 0) {
    codeInputs.value[index - 1]?.focus()
  }

  // 左箭头
  if (event.key === 'ArrowLeft' && index > 0) {
    codeInputs.value[index - 1]?.focus()
  }

  // 右箭头
  if (event.key === 'ArrowRight' && index < 5) {
    codeInputs.value[index + 1]?.focus()
  }
}

// 处理贴上
const handlePaste = (event) => {
  event.preventDefault()
  const pastedData = event.clipboardData.getData('text').replace(/\D/g, '')

  for (let i = 0; i < Math.min(pastedData.length, 6); i++) {
    codeDigits.value[i] = pastedData[i]
  }

  // 聚焦到最后一个填入的输入框或第六个
  const lastIndex = Math.min(pastedData.length - 1, 5)
  if (lastIndex >= 0) {
    codeInputs.value[lastIndex]?.focus()
  }
}

// 处理聚焦
const handleFocus = (index) => {
  // 选中当前输入框的内容
  codeInputs.value[index]?.select()
}

// 处理验证
const handleVerify = async () => {
  if (!isCodeComplete.value || isLoading.value) return

  error.value = ''
  isLoading.value = true

  try {
    const success = await userStore.verifyEmail(verificationCode.value)

    if (success) {
      verifySuccess.value = true
      // 2 秒后导向个人资料页
      setTimeout(() => {
        router.push('/profile')
      }, 2000)
    } else {
      error.value = userStore.error || '验证失败，请检查验证码'
      // 清空验证码输入
      codeDigits.value = ['', '', '', '', '', '']
      codeInputs.value[0]?.focus()
    }
  } finally {
    isLoading.value = false
  }
}

// 启动冷却倒计时
const startCooldown = () => {
  cooldownSeconds.value = 60
  cooldownTimer = setInterval(() => {
    cooldownSeconds.value--
    if (cooldownSeconds.value <= 0) {
      clearInterval(cooldownTimer)
    }
  }, 1000)
}

// 处理重新发送
const handleResend = async () => {
  if (cooldownSeconds.value > 0 || isResending.value) return

  isResending.value = true
  resendSuccess.value = false
  error.value = ''

  try {
    const success = await userStore.resendVerification()

    if (success) {
      resendSuccess.value = true
      startCooldown()

      // 3 秒后隐藏成功讯息
      setTimeout(() => {
        resendSuccess.value = false
      }, 3000)
    } else {
      error.value = userStore.error || '重新发送失败'
    }
  } finally {
    isResending.value = false
  }
}

// 生命周期
onMounted(() => {
  // 检查用户是否已登入
  if (!userStore.isAuthenticated) {
    router.push('/login')
    return
  }

  // 检查是否已验证
  if (userStore.user?.email_verified) {
    router.push('/profile')
    return
  }

  // 自动聚焦第一个输入框
  setTimeout(() => {
    codeInputs.value[0]?.focus()
  }, 100)
})

onUnmounted(() => {
  if (cooldownTimer) {
    clearInterval(cooldownTimer)
  }
})
</script>

<style scoped>
.auth-container {
  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%);
  padding: 20px;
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
  border-radius: 24px;
  padding: 48px;
  max-width: 480px;
  width: 100%;
  box-shadow:
    0 20px 60px rgba(0, 0, 0, 0.3),
    0 0 0 1px rgba(255, 255, 255, 0.2);
  animation: slideUp 0.5s ease-out;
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
  margin-bottom: 20px;
}

.logo-icon {
  display: inline-block;
  font-size: 4rem;
  animation: pulse 2s infinite;
  filter: drop-shadow(0 4px 8px rgba(17, 153, 142, 0.3));
}

@keyframes pulse {
  0%,
  100% {
    transform: scale(1);
  }
  50% {
    transform: scale(1.05);
  }
}

.auth-header h1 {
  font-size: 2rem;
  font-weight: 700;
  background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  margin-bottom: 12px;
}

.auth-header p {
  color: var(--color-text-muted);
  font-size: 0.95rem;
  margin: 4px 0;
}

.email-display {
  color: #11998e !important;
  font-weight: 600;
  font-size: 1.1rem !important;
}

/* 成功状态 */
.success-state {
  text-align: center;
  padding: 20px 0;
}

.success-icon {
  font-size: 4rem;
  margin-bottom: 20px;
  animation: bounce 0.6s ease-out;
}

@keyframes bounce {
  0%,
  100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-10px);
  }
}

.success-state h2 {
  color: var(--color-success-500);
  font-size: 1.8rem;
  margin-bottom: 16px;
  font-weight: 600;
}

.success-text {
  color: var(--color-text-muted);
  font-size: 1.1rem;
}

/* 表单 */
.auth-form {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.instruction {
  text-align: center;
  color: var(--color-text-muted);
  font-size: 0.95rem;
  margin-bottom: 8px;
}

/* 验证码输入框 */
.code-inputs {
  display: flex;
  justify-content: center;
  gap: 12px;
}

.code-input {
  width: 52px;
  height: 60px;
  text-align: center;
  font-size: 1.8rem;
  font-weight: 600;
  border: 2px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-background-light);
  color: var(--color-text-primary);
  transition: all 0.3s ease;
  outline: none;
}

.code-input:focus {
  border-color: var(--color-success-500);
  background: var(--color-surface);
  box-shadow: 0 0 0 3px var(--color-success-alpha-10);
}

.code-input.has-value {
  border-color: var(--color-success-400);
  background: var(--color-surface);
}

.code-input:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* 错误讯息 */
.error-message {
  color: var(--color-error-500);
  font-size: 0.9rem;
  text-align: center;
  padding: 12px;
  background: #ffebee;
  border-radius: var(--radius-sm);
}

/* 重新发送区块 */
.resend-section {
  text-align: center;
  margin-top: 8px;
}

.cooldown-text {
  color: var(--color-text-muted);
  font-size: 0.9rem;
}

.resend-btn {
  background: none;
  border: none;
  color: var(--color-success-600);
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  padding: 8px 16px;
  border-radius: 8px;
  transition: all 0.3s ease;
}

.resend-btn:hover:not(:disabled) {
  background: var(--color-success-alpha-10);
}

.resend-btn:disabled {
  color: var(--color-text-light);
  cursor: not-allowed;
}

.resend-success {
  color: var(--color-success-500);
  font-size: 0.9rem;
  margin-top: 8px;
  animation: fadeIn 0.3s ease;
}

@keyframes fadeIn {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

/* 提示区块 */
.hint-section {
  text-align: center;
  padding-top: 16px;
  border-top: 1px solid var(--color-border);
}

.hint-text {
  color: var(--color-text-muted);
  font-size: 0.85rem;
}

/* 响应式设计 */
@media (max-width: 480px) {
  .auth-card {
    padding: 32px 24px;
  }

  .auth-header h1 {
    font-size: 1.6rem;
  }

  .logo-icon,
  .success-icon {
    font-size: 3rem;
  }

  .code-inputs {
    gap: 8px;
  }

  .code-input {
    width: 44px;
    height: 52px;
    font-size: 1.5rem;
  }
}
</style>
