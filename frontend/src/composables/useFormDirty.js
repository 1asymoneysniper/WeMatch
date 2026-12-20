/**
 * useFormDirty Composable
 * 追踪表单脏状态并防止用户意外遗失未储存的资料
 *
 * 功能：
 * - 比对当前表单资料与原始资料
 * - 页面离开前显示确认对话框
 * - 关闭浏览器前显示警告
 *
 * 使用方式:
 * ```js
 * const formData = ref({ name: '', email: '' })
 * const originalData = ref({ name: '', email: '' })
 *
 * const { isDirty, reset, setClean } = useFormDirty(formData, originalData)
 *
 * // 储存成功后标记为干净
 * const handleSave = async () => {
 *   await saveData()
 *   setClean()
 * }
 * ```
 */

import { computed, watch, onMounted, onUnmounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'

/**
 * 深度比较两个值是否相等
 *
 * 限制：
 * - 不支援 Date、RegExp、Map、Set 等特殊类型
 * - 阵列会作为对象比较（索引作为键）
 * - 不处理循环引用
 *
 * 适用于：经过 JSON 序列化后的表单资料
 *
 * @param {*} a - 第一个要比较的值
 * @param {*} b - 第二个要比较的值
 * @returns {boolean} - 两个值是否相等
 */
const deepEqual = (a, b) => {
  if (a === b) return true
  if (a == null || b == null) return false
  if (typeof a !== typeof b) return false

  if (typeof a === 'object') {
    const keysA = Object.keys(a)
    const keysB = Object.keys(b)

    if (keysA.length !== keysB.length) return false

    for (const key of keysA) {
      if (!keysB.includes(key)) return false
      if (!deepEqual(a[key], b[key])) return false
    }

    return true
  }

  return false
}

/**
 * 表单脏状态追踪 Composable
 *
 * @param {Ref} formData - 当前表单资料的 ref
 * @param {Ref} originalData - 原始表单资料的 ref
 * @param {Object} options - 选项
 * @param {boolean} options.confirmOnLeave - 是否在离开页面前确认 (预设: true)
 * @param {string} options.confirmMessage - 确认讯息 (预设: '您有未储存的变更，确定要离开吗？')
 * @param {boolean} options.warnOnClose - 是否在关闭浏览器前警告 (预设: true)
 * @returns {Object} - { isDirty, reset, setClean }
 */
export function useFormDirty(formData, originalData, options = {}) {
  const {
    confirmOnLeave = true,
    confirmMessage = '您有未储存的变更，确定要离开吗？',
    warnOnClose = true
  } = options

  // 内部追踪原始资料的副本
  const originalSnapshot = ref(null)

  // 是否为脏状态
  const isDirty = computed(() => {
    if (!originalSnapshot.value) return false
    return !deepEqual(formData.value, originalSnapshot.value)
  })

  /**
   * 设定原始资料快照
   */
  const setSnapshot = () => {
    originalSnapshot.value = JSON.parse(JSON.stringify(originalData?.value || formData.value))
  }

  /**
   * 重置表单资料为原始值
   */
  const reset = () => {
    if (originalSnapshot.value) {
      Object.assign(formData.value, JSON.parse(JSON.stringify(originalSnapshot.value)))
    }
  }

  /**
   * 标记当前状态为干净（通常在储存成功后调用）
   */
  const setClean = () => {
    setSnapshot()
  }

  /**
   * 处理浏览器关闭/重新整理事件
   */
  const handleBeforeUnload = (event) => {
    if (isDirty.value && warnOnClose) {
      event.preventDefault()
      // 标准方式设定警告讯息（部分浏览器会忽略自订讯息）
      event.returnValue = confirmMessage
      return confirmMessage
    }
  }

  // 监听原始资料变化，更新快照
  watch(
    () => originalData?.value,
    () => {
      if (originalData?.value) {
        setSnapshot()
      }
    },
    { immediate: true, deep: true }
  )

  // 初始化时设定快照
  onMounted(() => {
    if (!originalSnapshot.value) {
      setSnapshot()
    }

    // 添加浏览器关闭警告
    if (warnOnClose) {
      window.addEventListener('beforeunload', handleBeforeUnload)
    }
  })

  // 清理事件监听器
  onUnmounted(() => {
    window.removeEventListener('beforeunload', handleBeforeUnload)
  })

  // Vue Router 导航守卫
  if (confirmOnLeave) {
    onBeforeRouteLeave((to, from, next) => {
      if (isDirty.value) {
        const answer = window.confirm(confirmMessage)
        if (!answer) {
          return next(false)
        }
      }
      next()
    })
  }

  return {
    /**
     * 是否有未储存的变更
     */
    isDirty,

    /**
     * 重置表单为原始值
     */
    reset,

    /**
     * 标记当前状态为干净
     */
    setClean
  }
}
