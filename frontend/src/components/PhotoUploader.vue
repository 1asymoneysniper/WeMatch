<template>
  <div class="photo-uploader">
    <h3>照片 ({{ profileStore.profilePhotos.length }}/6)</h3>
    <p class="hint">上传最多 6 张照片，拖拽可调整顺序，点击⭐设为主头像</p>

    <!-- 照片网格 -->
    <draggable
      v-model="localPhotos"
      item-key="id"
      class="photo-grid"
      :animation="200"
      ghost-class="photo-ghost"
      drag-class="photo-dragging"
      :disabled="reordering"
      filter=".photo-rejected"
      @end="handleDragEnd"
    >
      <template #item="{ element: photo }">
        <div
          class="photo-card"
          :class="{
            'photo-pending': photo.moderation_status === 'PENDING',
            'photo-rejected': photo.moderation_status === 'REJECTED'
          }"
        >
          <!-- 驳回照片的实体档案已下架，不载入避免破图（卡片底色 + 遮罩仍完整呈现状态） -->
          <img
            v-if="photo.moderation_status !== 'REJECTED'"
            :src="photo.url"
            :alt="'Photo ' + photo.display_order"
          />
          <!-- 驳回卡片的操作集中在 rejected-mask（设主头像后端会拒绝，拖拽也已停用） -->
          <div v-if="photo.moderation_status !== 'REJECTED'" class="photo-overlay">
            <button
              class="btn-delete"
              title="删除"
              aria-label="删除此照片"
              @click="handleDelete(photo.id)"
            >
              <Icon name="trash" size="sm" decorative />
            </button>
            <!-- 审核中的照片不提供手动设主头像（后端允许，但 UI 引导用户等审核通过） -->
            <button
              v-if="!photo.is_profile_picture && photo.moderation_status !== 'PENDING'"
              class="btn-set-primary"
              title="设为主头像"
              aria-label="将此照片设为主头像"
              @click="handleSetPrimary(photo.id)"
            >
              <Icon name="star" size="sm" decorative />
            </button>
            <div v-if="photo.is_profile_picture" class="photo-badge">主头像</div>
          </div>
          <!-- 审核状态标签（REJECTED 已有整面遮罩呈现状态与原因，不重复显示角标） -->
          <div
            v-if="photo.moderation_status && photo.moderation_status !== 'REJECTED'"
            class="moderation-badge"
            :class="getModerationStatusClass(photo.moderation_status)"
          >
            {{ getModerationStatusText(photo.moderation_status) }}
          </div>
          <!-- 待审核遮罩 -->
          <div v-if="photo.moderation_status === 'PENDING'" class="pending-mask">
            <span>⏳ 审核中</span>
          </div>
          <!-- 被拒绝提示 -->
          <div v-if="photo.moderation_status === 'REJECTED'" class="rejected-mask">
            <span>❌ 未通过</span>
            <small v-if="photo.rejection_reason">{{ photo.rejection_reason }}</small>
            <div class="rejected-actions">
              <button class="appeal-btn" @click.stop="openAppealModal(photo)">提出申诉</button>
              <button
                class="rejected-delete-btn"
                aria-label="删除此照片"
                @click.stop="handleDelete(photo.id)"
              >
                删除照片
              </button>
            </div>
          </div>
          <!-- 拖拽提示 -->
          <div v-if="photo.moderation_status !== 'REJECTED'" class="drag-hint">⋮⋮</div>
        </div>
      </template>
    </draggable>

    <!-- 上传按钮（独立于 draggable 外部） -->
    <div v-if="localPhotos.length < 6" class="upload-section">
      <div class="photo-card upload-card" @click="triggerFileInput">
        <div class="upload-icon">
          <span v-if="!uploading">📷</span>
          <div v-else class="spinner-small"></div>
        </div>
        <p>{{ uploading ? '上传中...' : '新增照片' }}</p>
        <input
          ref="fileInput"
          type="file"
          accept="image/*"
          aria-label="选择要上传的照片"
          style="display: none"
          @change="handleFileSelect"
        />
      </div>
    </div>

    <!-- 错误讯息 -->
    <div v-if="error" class="error-message">
      {{ error }}
    </div>

    <!-- 申诉 Modal -->
    <Teleport to="body">
      <Transition name="modal">
        <div
          v-if="showAppealModal"
          class="appeal-modal-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="照片申诉"
          @click="closeAppealModal"
          @keydown.escape="closeAppealModal"
        >
          <div class="appeal-modal" @click.stop>
            <h3>照片申诉</h3>

            <!-- 照片预览（驳回照片的实体档案已下架，显示占位提示） -->
            <div class="appeal-photo-preview appeal-photo-offline">
              <span>📷 照片已下架</span>
            </div>

            <!-- 拒绝原因 -->
            <div class="appeal-reason-display">
              <label>拒绝原因：</label>
              <p>{{ appealingPhoto?.rejection_reason || '未说明' }}</p>
            </div>

            <!-- 申诉结果说明 -->
            <p class="appeal-note">
              申诉通过后照片将自动恢复上架，并退还被扣除的信任分数；每张照片仅能申诉一次。
            </p>

            <!-- 申诉理由 -->
            <div class="appeal-form">
              <label for="appeal-reason">申诉理由：</label>
              <textarea
                id="appeal-reason"
                v-model="appealReason"
                placeholder="请详细说明为什么您认为这张照片应该通过审核（至少 20 字）"
                maxlength="1000"
                rows="4"
              ></textarea>
              <div class="char-count" :class="{ 'char-count-short': appealReason.length < 20 }">
                <template v-if="appealReason.length < 20">
                  至少需要 20 字，还差 {{ 20 - appealReason.length }} 字
                </template>
                <template v-else>{{ appealReason.length }}/1000</template>
              </div>
            </div>

            <!-- 操作按钮 -->
            <div class="appeal-actions">
              <button class="btn-cancel" @click="closeAppealModal">取消</button>
              <button
                class="btn-submit"
                :disabled="appealLoading || appealReason.length < 20"
                @click="submitAppeal"
              >
                {{ appealLoading ? '提交中...' : '提交申诉' }}
              </button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import draggable from 'vuedraggable'
import { useProfileStore } from '@/stores/profile'
import apiClient from '@/api/client'
import { logger } from '@/utils/logger'
import Icon from '@/components/ui/Icon.vue'

const emit = defineEmits(['photos-changed'])

const profileStore = useProfileStore()
const fileInput = ref(null)
const uploading = ref(false)
const error = ref(null)
const reordering = ref(false)

// 本地照片顺序状态（用于拖拽）
const localPhotos = ref([])

// 同步 store 照片到本地（以阵列长度和 ID 顺序作为浅层比较依据）
watch(
  () => profileStore.profilePhotos.map((p) => p.id).join(','),
  () => {
    localPhotos.value = [...profileStore.profilePhotos]
  },
  { immediate: true }
)

// 申诉相关状态
const showAppealModal = ref(false)
const appealingPhoto = ref(null)
const appealReason = ref('')
const appealLoading = ref(false)

/**
 * 触发档案选择
 */
const triggerFileInput = () => {
  if (!uploading.value) {
    fileInput.value?.click()
  }
}

/**
 * 处理档案选择
 */
const handleFileSelect = async (event) => {
  const file = event.target.files?.[0]
  if (!file) return

  // 验证档案类型
  if (!file.type.startsWith('image/')) {
    error.value = '只能上传图片档案'
    return
  }

  // 验证档案大小 (5MB，与后端 MAX_UPLOAD_SIZE 一致)
  if (file.size > 5 * 1024 * 1024) {
    error.value = '图片大小不能超过 5MB'
    return
  }

  // 上传
  uploading.value = true
  error.value = null

  try {
    await profileStore.uploadPhoto(file)
    emit('photos-changed')
    // 清除档案输入
    if (fileInput.value) {
      fileInput.value.value = ''
    }
  } catch (err) {
    error.value = err.response?.data?.detail || '上传失败'
  } finally {
    uploading.value = false
  }
}

/**
 * 取得审核状态文字
 */
const getModerationStatusText = (status) => {
  const statusText = {
    PENDING: '审核中',
    APPROVED: '已通过',
    REJECTED: '未通过'
  }
  return statusText[status] || status
}

/**
 * 取得审核状态样式类别
 */
const getModerationStatusClass = (status) => {
  return {
    'status-pending': status === 'PENDING',
    'status-approved': status === 'APPROVED',
    'status-rejected': status === 'REJECTED'
  }
}

/**
 * 处理拖拽结束
 */
const handleDragEnd = async () => {
  // 检查顺序是否有变化
  const currentOrder = profileStore.profilePhotos.map((p) => p.id)
  const newOrder = localPhotos.value.map((p) => p.id)

  // 如果顺序相同，不需要更新
  if (JSON.stringify(currentOrder) === JSON.stringify(newOrder)) {
    return
  }

  reordering.value = true
  error.value = null

  try {
    await profileStore.reorderPhotos(newOrder)
    emit('photos-changed')
    logger.debug('[PhotoUploader] Photos reordered successfully')
  } catch (err) {
    // 失败时恢复原顺序
    localPhotos.value = [...profileStore.profilePhotos]
    error.value = err.response?.data?.detail || '调整顺序失败'
    logger.error('[PhotoUploader] Reorder failed:', err)
  } finally {
    reordering.value = false
  }
}

/**
 * 处理删除照片
 */
const handleDelete = async (photoId) => {
  if (!confirm('确定要删除这张照片吗？')) {
    return
  }

  error.value = null

  try {
    await profileStore.deletePhoto(photoId)
    emit('photos-changed')
  } catch (err) {
    error.value = err.response?.data?.detail || '删除失败'
  }
}

/**
 * 处理设定主头像
 */
const handleSetPrimary = async (photoId) => {
  error.value = null

  try {
    await profileStore.setProfilePicture(photoId)
    emit('photos-changed')
    logger.debug('[PhotoUploader] Profile picture set successfully')
  } catch (err) {
    error.value = err.response?.data?.detail || '设定主头像失败'
    logger.error('[PhotoUploader] Set profile picture failed:', err)
  }
}

/**
 * 开启申诉 Modal
 */
const openAppealModal = (photo) => {
  appealingPhoto.value = photo
  appealReason.value = ''
  showAppealModal.value = true
}

/**
 * 关闭申诉 Modal
 */
const closeAppealModal = () => {
  showAppealModal.value = false
  appealingPhoto.value = null
  appealReason.value = ''
}

/**
 * 提交申诉
 */
const submitAppeal = async () => {
  if (appealReason.value.length < 20) {
    error.value = '申诉理由至少需要 20 字'
    return
  }

  appealLoading.value = true
  error.value = null

  try {
    await apiClient.post('/moderation/appeals', {
      appeal_type: 'PHOTO',
      rejected_content: appealingPhoto.value.url,
      violations: appealingPhoto.value.rejection_reason || '未说明',
      reason: appealReason.value
    })

    logger.debug('[PhotoUploader] Appeal submitted successfully')
    alert('申诉已提交，请等待审核')
    closeAppealModal()
  } catch (err) {
    logger.error('[PhotoUploader] Appeal failed:', err)
    // 422 验证错误的 detail 是阵列，直接显示会变成 [object Object]
    const detail = err.response?.data?.detail
    const msg = typeof detail === 'string' ? detail : '申诉提交失败'
    error.value = msg
    alert(msg)
  } finally {
    appealLoading.value = false
  }
}
</script>

<style scoped>
.photo-uploader {
  margin: 1.5rem 0;
}

.photo-uploader h3 {
  margin-bottom: 0.5rem;
  color: var(--color-text-primary);
}

.hint {
  color: var(--color-text-muted);
  font-size: 0.9rem;
  margin-bottom: 1rem;
}

.photo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 1rem;
}

.photo-card {
  position: relative;
  aspect-ratio: 1;
  border-radius: var(--radius-md);
  overflow: hidden;
  background: var(--color-background-light);
  cursor: grab;
  user-select: none;
}

.photo-card:active {
  cursor: grabbing;
}

/* 拖拽时的幽灵效果 */
.photo-ghost {
  opacity: 0.5;
  background: var(--color-primary-100) !important;
  border: 2px dashed var(--color-primary-500);
}

/* 正在拖拽的元素 */
.photo-dragging {
  opacity: 0.9;
  transform: scale(1.02);
  box-shadow: 0 8px 25px rgba(0, 0, 0, 0.2);
}

/* 拖拽提示图标 */
.drag-hint {
  position: absolute;
  top: 8px;
  left: 8px;
  background: rgba(0, 0, 0, 0.5);
  color: white;
  padding: 4px 6px;
  border-radius: 4px;
  font-size: 0.8rem;
  opacity: 0;
  transition: opacity 0.2s;
  pointer-events: none;
}

.photo-card:hover .drag-hint {
  opacity: 1;
}

.photo-card img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.photo-overlay {
  position: absolute;
  inset: 0;
  background: rgba(0, 0, 0, 0);
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.3s;
}

.photo-card:hover .photo-overlay {
  background: rgba(0, 0, 0, 0.5);
}

.btn-delete,
.btn-set-primary {
  background: white;
  border: none;
  border-radius: 50%;
  width: var(--touch-target-min, 44px);
  height: var(--touch-target-min, 44px);
  font-size: 1.2rem;
  cursor: pointer;
  opacity: 0;
  transition:
    opacity 0.3s,
    transform 0.2s;
  position: absolute;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-delete {
  top: 50%;
  left: calc(50% - 25px);
  transform: translateY(-50%);
}

.btn-set-primary {
  top: 50%;
  left: calc(50% + 25px);
  transform: translateY(-50%);
}

.photo-card:hover .btn-delete,
.photo-card:hover .btn-set-primary {
  opacity: 1;
}

.btn-delete:hover,
.btn-set-primary:hover {
  transform: translateY(-50%) scale(1.1);
}

.btn-set-primary:hover {
  background: #fff3cd;
}

.photo-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  background: var(--color-primary-600);
  color: white;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
}

/* 上传区域 */
.upload-section {
  margin-top: 1rem;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 1rem;
}

.upload-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 2px dashed var(--color-border);
  background: var(--color-background-light);
  transition:
    border-color 0.3s,
    background 0.3s;
  cursor: pointer;
}

.upload-card:hover {
  border-color: var(--color-primary-500);
  background: var(--color-primary-50);
}

.upload-icon {
  font-size: 3rem;
  margin-bottom: 0.5rem;
}

.upload-card p {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 0.9rem;
}

.spinner-small {
  width: 30px;
  height: 30px;
  border: 3px solid var(--color-border);
  border-top-color: var(--color-primary-500);
  border-radius: 50%;
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.error-message {
  margin-top: 1rem;
  padding: 12px;
  background: #fee;
  border: 1px solid #fcc;
  border-radius: var(--radius-sm);
  color: var(--color-error-500);
  font-size: 0.9rem;
}

/* 审核状态相关样式 */
.photo-pending {
  opacity: 0.7;
}

.photo-rejected {
  border: 2px solid var(--color-error-500);
}

.moderation-badge {
  position: absolute;
  bottom: 8px;
  left: 8px;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 0.7rem;
  font-weight: 600;
  color: white;
  z-index: 10;
}

.moderation-badge.status-pending {
  background: rgba(250, 173, 20, 0.9);
}

.moderation-badge.status-approved {
  background: rgba(82, 196, 26, 0.9);
}

.moderation-badge.status-rejected {
  background: rgba(255, 77, 79, 0.9);
}

.pending-mask {
  position: absolute;
  inset: 0;
  background: rgba(250, 173, 20, 0.3);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.pending-mask span {
  background: rgba(0, 0, 0, 0.6);
  color: white;
  padding: 8px 12px;
  border-radius: 4px;
  font-size: 0.85rem;
  font-weight: 500;
}

.rejected-mask {
  position: absolute;
  inset: 0;
  background: rgba(255, 77, 79, 0.3);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  pointer-events: none;
  gap: 4px;
}

.rejected-mask span {
  background: rgba(0, 0, 0, 0.7);
  color: white;
  padding: 8px 12px;
  border-radius: 4px;
  font-size: 0.85rem;
  font-weight: 500;
}

.rejected-mask small {
  background: rgba(0, 0, 0, 0.7);
  color: white;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 0.7rem;
  max-width: 80%;
  text-align: center;
  word-break: break-word;
}

@media (max-width: 768px) {
  .photo-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (max-width: 360px) {
  .photo-grid {
    grid-template-columns: repeat(2, 1fr);
    gap: 0.5rem;
  }

  .upload-section {
    grid-template-columns: 1fr;
  }
}

/* 驳回卡片操作列 */
.rejected-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

/* 申诉按钮 */
.appeal-btn {
  padding: 6px 12px;
  background: rgba(255, 255, 255, 0.9);
  color: var(--color-like);
  border: 1px solid var(--color-like);
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  pointer-events: auto;
  transition: all 0.2s;
}

.appeal-btn:hover {
  background: var(--color-like);
  color: white;
}

/* 驳回卡片删除按钮 */
.rejected-delete-btn {
  padding: 6px 12px;
  background: rgba(0, 0, 0, 0.7);
  color: white;
  border: 1px solid rgba(255, 255, 255, 0.5);
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  pointer-events: auto;
  transition: all 0.2s;
}

.rejected-delete-btn:hover {
  background: rgba(0, 0, 0, 0.9);
  border-color: white;
}

/* 申诉 Modal */
.appeal-modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

.appeal-modal {
  background: white;
  border-radius: var(--radius-lg);
  max-width: 450px;
  width: 100%;
  padding: 24px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
}

.appeal-modal h3 {
  margin: 0 0 20px;
  font-size: 1.25rem;
  color: var(--color-text-primary);
  text-align: center;
}

.appeal-photo-preview {
  width: 100%;
  height: 200px;
  border-radius: var(--radius-sm);
  overflow: hidden;
  margin-bottom: 16px;
}

.appeal-photo-offline {
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--color-background-light);
  color: var(--color-text-muted);
}

.appeal-reason-display {
  margin-bottom: 16px;
}

.appeal-reason-display label {
  display: block;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--color-text-muted);
  margin-bottom: 4px;
}

.appeal-reason-display p {
  margin: 0;
  padding: 10px;
  background: #fff5f5;
  border-radius: 6px;
  color: var(--color-error-500);
  font-size: 0.9rem;
}

.appeal-note {
  margin: 0 0 16px;
  padding: 10px;
  background: #fffbeb;
  border: 1px solid rgba(255, 152, 0, 0.3);
  border-radius: 6px;
  color: #92400e;
  font-size: 0.85rem;
  line-height: 1.6;
}

.appeal-form {
  margin-bottom: 20px;
}

.appeal-form label {
  display: block;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--color-text-muted);
  margin-bottom: 8px;
}

.appeal-form textarea {
  width: 100%;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  resize: vertical;
  font-family: inherit;
}

.appeal-form textarea:focus {
  outline: none;
  border-color: var(--color-like);
}

.char-count {
  text-align: right;
  font-size: 0.75rem;
  color: var(--color-text-muted);
  margin-top: 4px;
}

.char-count-short {
  color: #e65100;
  font-weight: 600;
}

.appeal-actions {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.btn-cancel {
  padding: 10px 20px;
  background: var(--color-background-light);
  color: var(--color-text-muted);
  border: none;
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-cancel:hover {
  background: var(--color-border);
}

.btn-submit {
  padding: 10px 20px;
  background: var(--color-like);
  color: white;
  border: none;
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-submit:hover:not(:disabled) {
  background: var(--color-like-hover);
}

.btn-submit:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* Modal 过渡效果 */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.3s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-active .appeal-modal,
.modal-leave-active .appeal-modal {
  transition: transform 0.3s ease;
}

.modal-enter-from .appeal-modal,
.modal-leave-to .appeal-modal {
  transform: translateY(-20px);
}
</style>
