<template>
  <div class="interest-selector">
    <h3>兴趣标签</h3>
    <p class="hint">
      选择 3-10 个兴趣标签 (已选择: {{ selectedCount }}/10)
      <span v-if="selectedCount < 3" class="warning"
        ><Icon name="warning" size="sm" decorative /> 至少选择 3 个</span
      >
      <span v-else-if="selectedCount >= 3 && selectedCount <= 10" class="success"
        ><Icon name="check-circle" size="sm" decorative
      /></span>
    </p>

    <!-- 分类标签 -->
    <div v-if="Object.keys(tagsByCategory).length > 0" class="categories">
      <div v-for="(tags, category) in tagsByCategory" :key="category" class="category-section">
        <h4 class="category-title">{{ getCategoryName(category) }}</h4>
        <div class="tags-grid">
          <button
            v-for="tag in tags"
            :key="tag.id"
            class="tag-button"
            :class="{ selected: isSelected(tag.id) }"
            :disabled="!isSelected(tag.id) && selectedCount >= 10"
            @click="toggleTag(tag.id)"
          >
            <span class="tag-icon">{{ tag.icon }}</span>
            <span class="tag-name">{{ tag.name }}</span>
            <span v-if="isSelected(tag.id)" class="tag-check">✓</span>
          </button>
        </div>
      </div>
    </div>

    <!-- 载入中 -->
    <div v-else-if="profileStore.loading" class="loading">
      <div class="spinner-small"></div>
      <p>载入标签中...</p>
    </div>

    <!-- 无资料 -->
    <div v-else class="empty-state">
      <p>目前没有可用的兴趣标签</p>
    </div>
  </div>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useProfileStore } from '@/stores/profile'
import Icon from '@/components/ui/Icon.vue'

const props = defineProps({
  modelValue: {
    type: Array,
    default: () => []
  }
})

const emit = defineEmits(['update:modelValue'])

const profileStore = useProfileStore()

// 已选择的标签数量
const selectedCount = computed(() => props.modelValue.length)

// 依分类分组的标签
const tagsByCategory = computed(() => profileStore.getTagsByCategory)

/**
 * 取得分类名称
 */
const getCategoryName = (category) => {
  const names = {
    sports: '🏃 运动',
    music: '🎵 音乐',
    food: '🍽️ 美食',
    travel: '✈️ 旅游',
    art: '🎨 艺术',
    reading: '📚 阅读',
    tech: '💻 科技',
    pets: '🐾 宠物',
    entertainment: '🎬 影视娱乐',
    others: '✨ 其他'
  }
  return names[category] || category
}

/**
 * 检查是否已选择
 */
const isSelected = (tagId) => {
  return props.modelValue.includes(tagId)
}

/**
 * 切换标签选择状态
 */
const toggleTag = (tagId) => {
  const selected = [...props.modelValue]

  if (isSelected(tagId)) {
    // 取消选择
    const index = selected.indexOf(tagId)
    selected.splice(index, 1)
  } else {
    // 选择（最多 10 个）
    if (selected.length < 10) {
      selected.push(tagId)
    }
  }

  emit('update:modelValue', selected)
}
</script>

<style scoped>
.interest-selector {
  margin: 1.5rem 0;
}

.interest-selector h3 {
  margin-bottom: 0.5rem;
  color: var(--color-text-primary);
}

.hint {
  color: var(--color-text-muted);
  font-size: 0.9rem;
  margin-bottom: 1.5rem;
}

.hint .warning {
  color: var(--color-warning-500);
  font-weight: 600;
  margin-left: 0.5rem;
}

.hint .success {
  color: var(--color-success-500);
  font-weight: 600;
  margin-left: 0.5rem;
}

.categories {
  display: flex;
  flex-direction: column;
  gap: 2rem;
}

.category-section {
  margin-bottom: 1rem;
}

.category-title {
  margin-bottom: 1rem;
  color: var(--color-text-secondary);
  font-size: 1.1rem;
  font-weight: 600;
  padding-bottom: 0.5rem;
  border-bottom: 2px solid var(--color-border-light);
}

.tags-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 0.75rem;
}

.tag-button {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  padding: 1rem;
  background: white;
  border: 2px solid var(--color-border);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: all 0.3s;
  min-height: 80px;
}

.tag-button:hover:not(:disabled) {
  border-color: var(--color-primary-500);
  transform: translateY(-2px);
  box-shadow: 0 4px 12px var(--color-primary-alpha-20);
}

.tag-button.selected {
  border-color: var(--color-primary-500);
  background: linear-gradient(135deg, var(--color-primary-alpha-10), rgba(225, 29, 72, 0.05));
}

.tag-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.tag-icon {
  font-size: 1.8rem;
}

.tag-name {
  font-size: 0.9rem;
  color: var(--color-text-primary);
  text-align: center;
}

.tag-check {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 20px;
  height: 20px;
  background: var(--color-primary-500);
  color: white;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.75rem;
  font-weight: 600;
}

.loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1rem;
  padding: 2rem;
  color: var(--color-text-muted);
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

.empty-state {
  text-align: center;
  padding: 2rem;
  color: var(--color-text-muted);
}

@media (max-width: 768px) {
  .tags-grid {
    grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  }

  .tag-button {
    min-height: 70px;
    padding: 0.75rem;
  }

  .tag-icon {
    font-size: 1.5rem;
  }

  .tag-name {
    font-size: 0.85rem;
  }
}
</style>
