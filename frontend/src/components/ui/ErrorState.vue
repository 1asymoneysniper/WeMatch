<!--
  ErrorState.vue
  错误状态元件 - 提供可操作的错误显示

  使用方式:
  <ErrorState
    title="无法载入资料"
    message="请检查网路连线后重试"
    @retry="handleRetry"
  />

  <ErrorState
    variant="warning"
    title="找不到资料"
    :show-retry="false"
  />
-->
<template>
  <div class="error-state" :class="variant" role="alert" aria-live="polite">
    <!-- 图标 -->
    <div class="error-icon" aria-hidden="true">
      <n-icon :size="iconSize">
        <component :is="iconComponent" />
      </n-icon>
    </div>

    <!-- 标题 -->
    <h3 class="error-title">{{ title }}</h3>

    <!-- 描述讯息 -->
    <p v-if="message" class="error-message">{{ message }}</p>

    <!-- 操作按钮 -->
    <div v-if="showRetry" class="error-actions">
      <AnimatedButton :variant="buttonVariant" @click="$emit('retry')">
        <Icon name="refresh" size="sm" decorative />
        {{ retryText }}
      </AnimatedButton>
    </div>

    <!-- 自订操作插槽 -->
    <div v-if="$slots.actions" class="error-actions">
      <slot name="actions"></slot>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { NIcon } from 'naive-ui'
// 保留 NIcon 和图标导入用于动态 iconComponent（依据 variant 切换图标）
import { AlertCircleOutline, WarningOutline, InformationCircleOutline } from '@vicons/ionicons5'
import AnimatedButton from './AnimatedButton.vue'
import Icon from './Icon.vue'

const props = defineProps({
  /**
   * 错误标题
   */
  title: {
    type: String,
    default: '发生错误'
  },
  /**
   * 错误描述讯息
   */
  message: {
    type: String,
    default: ''
  },
  /**
   * 变体类型
   * @type {'error' | 'warning' | 'info'}
   */
  variant: {
    type: String,
    default: 'error',
    validator: (value) => ['error', 'warning', 'info'].includes(value)
  },
  /**
   * 是否显示重试按钮
   */
  showRetry: {
    type: Boolean,
    default: true
  },
  /**
   * 重试按钮文字
   */
  retryText: {
    type: String,
    default: '重试'
  },
  /**
   * 图标大小
   */
  iconSize: {
    type: Number,
    default: 56
  }
})

defineEmits(['retry'])

// 根据变体选择图标
const iconComponent = computed(() => {
  const icons = {
    error: AlertCircleOutline,
    warning: WarningOutline,
    info: InformationCircleOutline
  }
  return icons[props.variant]
})

// 根据变体选择按钮样式
const buttonVariant = computed(() => {
  const variants = {
    error: 'danger',
    warning: 'secondary',
    info: 'primary'
  }
  return variants[props.variant]
})
</script>

<style scoped>
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: var(--space-12) var(--space-6);
  min-height: 300px;
  animation: fadeIn 0.4s var(--easing-out);
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

/* 图标 */
.error-icon {
  margin-bottom: var(--space-5);
  animation: pulse 2s ease-in-out infinite;
}

@keyframes pulse {
  0%,
  100% {
    transform: scale(1);
    opacity: 1;
  }
  50% {
    transform: scale(1.05);
    opacity: 0.9;
  }
}

/* 变体颜色 */
.error-state.error .error-icon {
  color: var(--color-error-500);
}

.error-state.warning .error-icon {
  color: var(--color-warning-500);
}

.error-state.info .error-icon {
  color: var(--color-primary-500);
}

/* 标题 */
.error-title {
  font-size: var(--font-size-xl);
  font-weight: var(--font-weight-bold);
  color: var(--color-text-primary);
  margin: 0 0 var(--space-3);
}

/* 讯息 */
.error-message {
  font-size: var(--font-size-base);
  color: var(--color-text-secondary);
  margin: 0 0 var(--space-6);
  max-width: 400px;
  line-height: var(--line-height-relaxed);
}

/* 操作按钮 */
.error-actions {
  display: flex;
  gap: var(--space-4);
  flex-wrap: wrap;
  justify-content: center;
}

/* 响应式 */
@media (max-width: 480px) {
  .error-state {
    padding: var(--space-8) var(--space-4);
    min-height: 250px;
  }

  .error-title {
    font-size: var(--font-size-lg);
  }

  .error-message {
    font-size: var(--font-size-sm);
  }
}

/* prefers-reduced-motion 由 tokens.css 全域处理 */
</style>
