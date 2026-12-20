<template>
  <Transition name="modal">
    <div
      v-if="show"
      class="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="举报用户"
      @click="handleClose"
      @keydown.escape="handleClose"
    >
      <div class="modal-content" @click.stop>
        <div class="modal-header">
          <h2>举报用户</h2>
          <button class="close-btn" aria-label="关闭举报视窗" @click="handleClose">
            <Icon name="close" size="md" decorative />
          </button>
        </div>

        <div class="modal-body">
          <p class="warning-text">请提供详细的举报理由，协助我们建立更安全的社群环境。</p>

          <!-- 举报类型 -->
          <div class="form-group">
            <label for="report-type">举报类型 *</label>
            <select id="report-type" v-model="reportType" class="form-control" :disabled="loading">
              <option value="">请选择举报类型</option>
              <option value="INAPPROPRIATE">不当内容或行为</option>
              <option value="HARASSMENT">骚扰或霸凌</option>
              <option value="FAKE">假帐号或冒充</option>
              <option value="SCAM">诈骗或欺诈</option>
              <option value="OTHER">其他</option>
            </select>
          </div>

          <!-- 举报原因 -->
          <div class="form-group">
            <label for="reason">详细原因 * (至少 10 字)</label>
            <textarea
              id="reason"
              v-model="reason"
              class="form-control"
              rows="4"
              placeholder="请详细描述举报原因..."
              :disabled="loading"
              maxlength="1000"
            ></textarea>
            <div class="char-count">{{ reason.length }} / 1000</div>
          </div>

          <!-- 证据说明 (选填) -->
          <div class="form-group">
            <label for="evidence">证据说明 (选填)</label>
            <textarea
              id="evidence"
              v-model="evidence"
              class="form-control"
              rows="3"
              placeholder="如有相关证据或截图，请说明..."
              :disabled="loading"
              maxlength="2000"
            ></textarea>
            <div class="char-count">{{ evidence.length }} / 2000</div>
          </div>

          <!-- 错误讯息 -->
          <div v-if="error" class="error-message">
            <Icon name="close" size="sm" decorative /> {{ error }}
          </div>

          <!-- 成功讯息 -->
          <div v-if="success" class="success-message">
            <Icon name="check-circle" size="sm" decorative /> 举报已送出，感谢您的协助！
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn btn-cancel" :disabled="loading" @click="handleClose">取消</button>
          <button class="btn btn-report" :disabled="!canSubmit || loading" @click="handleSubmit">
            {{ loading ? '送出中...' : '送出举报' }}
          </button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useSafetyStore } from '@/stores/safety'
import Icon from '@/components/ui/Icon.vue'

const props = defineProps({
  show: {
    type: Boolean,
    required: true
  },
  reportedUser: {
    type: Object,
    default: null
  }
})

const emit = defineEmits(['close', 'reported'])

const safetyStore = useSafetyStore()

// 表单资料
const reportType = ref('')
const reason = ref('')
const evidence = ref('')
const loading = ref(false)
const error = ref(null)
const success = ref(false)
let closeTimer = null

// 表单验证
const canSubmit = computed(() => {
  return reportType.value && reason.value.length >= 10 && !loading.value && !success.value
})

// 处理送出
const handleSubmit = async () => {
  if (!canSubmit.value || !props.reportedUser) return

  loading.value = true
  error.value = null

  try {
    await safetyStore.reportUser({
      reported_user_id: props.reportedUser.user_id,
      report_type: reportType.value,
      reason: reason.value,
      evidence: evidence.value || null
    })

    success.value = true
    emit('reported')

    // 2 秒后自动关闭
    closeTimer = setTimeout(() => {
      handleClose()
    }, 2000)
  } catch (err) {
    error.value = err.response?.data?.detail || '举报失败，请稍后再试'
  } finally {
    loading.value = false
  }
}

// 处理关闭
const handleClose = () => {
  if (loading.value) return
  emit('close')
}

// 重置表单
const resetForm = () => {
  reportType.value = ''
  reason.value = ''
  evidence.value = ''
  error.value = null
  success.value = false
  if (closeTimer) {
    clearTimeout(closeTimer)
    closeTimer = null
  }
}

// 监听 show 变化，重置表单
watch(
  () => props.show,
  (newVal) => {
    if (newVal) {
      resetForm()
    }
  }
)
</script>

<style scoped>
/* Modal 遮罩 */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

/* Modal 内容 */
.modal-content {
  background: white;
  border-radius: var(--radius-xl);
  max-width: min(500px, calc(100vw - 40px));
  width: 100%;
  max-height: 90vh;
  overflow-y: auto;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
}

/* Modal 标题 */
.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--space-6) var(--space-6) var(--space-4);
  border-bottom: 1px solid var(--color-border-light);
}

.modal-header h2 {
  font-size: var(--font-size-2xl);
  font-weight: 700;
  color: var(--color-text-primary);
  margin: 0;
}

.close-btn {
  background: none;
  border: none;
  font-size: var(--font-size-3xl);
  color: var(--color-text-muted);
  cursor: pointer;
  padding: 0;
  min-width: var(--touch-target-min);
  min-height: var(--touch-target-min);
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  transition: all 0.2s ease;
}

.close-btn:hover {
  background: var(--color-background-light);
  color: var(--color-text-muted);
}

/* Modal 内容区 */
.modal-body {
  padding: var(--space-6);
}

.warning-text {
  font-size: var(--font-size-sm);
  color: var(--color-text-muted);
  margin-bottom: var(--space-5);
  padding: var(--space-3);
  background: #fff3e0;
  border-left: 3px solid #ff9800;
  border-radius: 4px;
}

/* 表单群组 */
.form-group {
  margin-bottom: var(--space-5);
}

.form-group label {
  display: block;
  font-size: var(--font-size-sm);
  font-weight: 600;
  color: var(--color-text-primary);
  margin-bottom: var(--space-2);
}

.form-control {
  width: 100%;
  padding: var(--space-3);
  border: 2px solid var(--color-border);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-sm);
  font-family: inherit;
  transition: border-color 0.2s ease;
}

.form-control:focus {
  outline: none;
  border-color: var(--color-like);
  box-shadow: 0 0 0 3px rgba(255, 107, 107, 0.2);
}

.form-control:disabled {
  background: var(--color-background-light);
  cursor: not-allowed;
}

select.form-control {
  cursor: pointer;
}

textarea.form-control {
  resize: vertical;
  min-height: 100px;
}

.char-count {
  text-align: right;
  font-size: var(--font-size-xs);
  color: var(--color-text-muted);
  margin-top: 4px;
}

/* 讯息 */
.error-message,
.success-message {
  padding: var(--space-3);
  border-radius: var(--radius-sm);
  margin-top: 16px;
  font-size: var(--font-size-sm);
}

.error-message {
  background: #ffebee;
  color: #c62828;
  border-left: 3px solid #c62828;
}

.success-message {
  background: #e8f5e9;
  color: #2e7d32;
  border-left: 3px solid #2e7d32;
}

/* Modal 底部 */
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-6) var(--space-6);
  border-top: 1px solid var(--color-border-light);
}

.btn {
  padding: var(--space-3) var(--space-6);
  border: none;
  border-radius: var(--radius-sm);
  font-size: var(--font-size-sm);
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  min-height: var(--touch-target-min);
}

.btn:focus-visible {
  outline: 3px solid var(--color-primary-600);
  outline-offset: 2px;
}

.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-cancel {
  background: var(--color-background-light);
  color: var(--color-text-muted);
}

.btn-cancel:hover:not(:disabled) {
  background: var(--color-border);
}

.btn-report {
  background: var(--color-like);
  color: white;
}

.btn-report:hover:not(:disabled) {
  background: var(--color-like-hover);
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(255, 107, 107, 0.3);
}

/* 动画 */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.3s ease;
}

.modal-enter-active .modal-content,
.modal-leave-active .modal-content {
  transition: transform 0.3s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .modal-content,
.modal-leave-to .modal-content {
  transform: scale(0.9);
}

/* 响应式设计 */
@media (max-width: 768px) {
  .modal-content {
    max-height: 95vh;
  }

  .modal-header h2 {
    font-size: var(--font-size-xl);
  }

  .modal-body {
    padding: 20px 16px;
  }

  .modal-footer {
    padding: 12px 16px 20px;
    flex-direction: column;
  }

  .btn {
    width: 100%;
  }
}
</style>
