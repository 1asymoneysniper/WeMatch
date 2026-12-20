<template>
  <div class="chat-image-picker">
    <!-- 图片选择按钮 -->
    <n-button text :disabled="disabled" @click="triggerFileInput">
      <template #icon>
        <Icon name="image" size="md" label="选择图片" />
      </template>
    </n-button>

    <!-- 隐藏的档案输入 -->
    <input
      ref="fileInputRef"
      type="file"
      accept="image/jpeg,image/png,image/gif,image/webp"
      style="display: none"
      @change="handleFileSelect"
    />

    <!-- 预览 Modal -->
    <n-modal
      v-model:show="showPreview"
      preset="card"
      :title="isGif ? '发送 GIF' : '发送图片'"
      style="width: 90%; max-width: 500px"
      :bordered="false"
    >
      <div class="image-preview">
        <img :src="previewUrl" :alt="isGif ? 'GIF 预览' : '图片预览'" />
      </div>

      <template #footer>
        <div class="preview-actions">
          <n-button @click="cancelUpload">取消</n-button>
          <n-button type="primary" :loading="uploading" @click="confirmUpload"> 发送 </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { NButton, NModal, useMessage } from 'naive-ui'
import { useChatStore } from '@/stores/chat'
import Icon from '@/components/ui/Icon.vue'

const props = defineProps({
  matchId: {
    type: String,
    required: true
  },
  disabled: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['image-sent'])

const message = useMessage()
const chatStore = useChatStore()

const fileInputRef = ref(null)
const showPreview = ref(false)
const previewUrl = ref('')
const selectedFile = ref(null)
const uploading = ref(false)

// 判断是否为 GIF
const isGif = computed(() => {
  return selectedFile.value?.type === 'image/gif'
})

// 触发档案选择
const triggerFileInput = () => {
  fileInputRef.value?.click()
}

// 处理档案选择
const handleFileSelect = (event) => {
  const file = event.target.files?.[0]
  if (!file) return

  // 验证档案类型
  const allowedTypes = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
  if (!allowedTypes.includes(file.type)) {
    message.error('不支援的图片格式，仅支援 JPEG, PNG, GIF, WebP')
    resetFileInput()
    return
  }

  // 验证档案大小 (5MB)
  const maxSize = 5 * 1024 * 1024
  if (file.size > maxSize) {
    message.error('档案过大，最大允许 5MB')
    resetFileInput()
    return
  }

  // 设定预览
  selectedFile.value = file
  previewUrl.value = URL.createObjectURL(file)
  showPreview.value = true
}

// 重设档案输入
const resetFileInput = () => {
  if (fileInputRef.value) {
    fileInputRef.value.value = ''
  }
  selectedFile.value = null
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
  }
}

// 取消上传
const cancelUpload = () => {
  showPreview.value = false
  resetFileInput()
}

// 确认上传并发送
const confirmUpload = async () => {
  if (!selectedFile.value || !props.matchId) return

  uploading.value = true

  try {
    // 上传图片
    const uploadResult = await chatStore.uploadChatImage(props.matchId, selectedFile.value)

    // 发送图片讯息
    await chatStore.sendImageMessage(props.matchId, uploadResult)

    message.success('图片已发送')
    emit('image-sent', uploadResult)

    // 关闭预览并重设
    showPreview.value = false
    resetFileInput()
  } catch (error) {
    message.error(error.message || '发送图片失败')
  } finally {
    uploading.value = false
  }
}
</script>

<style scoped>
.chat-image-picker {
  display: flex;
  align-items: center;
}

.image-preview {
  display: flex;
  justify-content: center;
  align-items: center;
  max-height: 400px;
  overflow: hidden;
  border-radius: 8px;
  background-color: var(--color-background-light);
}

.image-preview img {
  max-width: 100%;
  max-height: 400px;
  object-fit: contain;
}

.preview-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
