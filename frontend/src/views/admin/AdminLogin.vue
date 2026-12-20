<template>
  <div class="admin-login-page">
    <div class="login-container">
      <div class="login-header">
        <h1>WeMatch 管理后台</h1>
        <p>管理员登入</p>
      </div>

      <n-form
        ref="formRef"
        :model="formData"
        :rules="rules"
        label-placement="top"
        require-mark-placement="right-hanging"
      >
        <n-form-item label="Email" path="email">
          <n-input
            v-model:value="formData.email"
            placeholder="请输入管理员 Email"
            type="text"
            @keydown.enter="handleLogin"
          />
        </n-form-item>

        <n-form-item label="密码" path="password">
          <n-input
            v-model:value="formData.password"
            placeholder="请输入密码"
            type="password"
            show-password-on="click"
            @keydown.enter="handleLogin"
          />
        </n-form-item>

        <n-button type="primary" block size="large" :loading="loading" @click="handleLogin">
          登入管理后台
        </n-button>
      </n-form>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { NForm, NFormItem, NInput, NButton, useMessage } from 'naive-ui'
import apiClient from '@/api/client'
import { useUserStore } from '@/stores/user'
import { logger } from '@/utils/logger'

const router = useRouter()
const message = useMessage()
const userStore = useUserStore()

const formRef = ref(null)
const loading = ref(false)
const formData = ref({
  email: '',
  password: ''
})

const rules = {
  email: [
    { required: true, message: '请输入 Email', trigger: 'blur' },
    { type: 'email', message: '请输入有效的 Email', trigger: ['blur', 'input'] }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, message: '密码至少 6 个字元', trigger: ['blur', 'input'] }
  ]
}

const handleLogin = async () => {
  try {
    await formRef.value?.validate()

    loading.value = true

    // 调用管理员登入 API
    const response = await apiClient.post('/auth/admin-login', {
      email: formData.value.email,
      password: formData.value.password
    })

    // 储存 token（refresh token 仅存于 HttpOnly Cookie）
    userStore.saveTokens({
      access_token: response.data.access_token
    })

    // 初始化用户状态（is_admin 会从 token 解析）
    userStore.initializeFromToken()

    message.success('登入成功')
    router.push('/admin')
  } catch (error) {
    logger.error('登入失败:', error)
    message.error(error.response?.data?.detail || '登入失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.admin-login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--color-primary-gradient);
  padding: 20px;
}

.login-container {
  background: white;
  border-radius: 16px;
  padding: 40px;
  width: 100%;
  max-width: 420px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

.login-header {
  text-align: center;
  margin-bottom: 32px;
}

.login-header h1 {
  font-size: 28px;
  font-weight: 700;
  color: var(--color-text-primary);
  margin-bottom: 8px;
}

.login-header p {
  font-size: 16px;
  color: var(--color-text-muted);
}
</style>
