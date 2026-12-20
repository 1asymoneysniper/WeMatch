<template>
  <div class="profile-page">
    <div class="container">
      <!-- 返回主选单按钮 -->
      <router-link to="/" class="back-home-btn">
        <Icon name="home" size="sm" decorative />
        <span class="btn-text">返回主选单</span>
      </router-link>

      <!-- 载入中 -->
      <div v-if="profileStore.loading && !profileStore.profile" class="loading">
        <HeartLoader text="载入个人档案..." />
      </div>

      <!-- 尚未建立档案 -->
      <div v-else-if="!profileStore.hasProfile && !isCreating" class="empty-state">
        <div class="card">
          <div class="welcome-animation">
            <span class="welcome-heart">💕</span>
          </div>
          <h1>👋 欢迎！</h1>
          <p class="subtitle">建立你的个人档案，开始认识新朋友</p>
          <AnimatedButton variant="primary" @click="startCreating">
            <Icon name="flash" size="sm" decorative /> 建立个人档案
          </AnimatedButton>
        </div>
      </div>

      <!-- 建立/编辑档案表单 -->
      <div v-else-if="isCreating || isEditing" class="profile-form">
        <div class="card">
          <h2>{{ isCreating ? '建立个人档案' : '编辑个人档案' }}</h2>

          <!-- 步骤指示器 -->
          <div class="steps" role="list" aria-label="建立档案步骤">
            <div
              class="step"
              role="listitem"
              :class="{ active: currentStep === 1, completed: currentStep > 1 }"
              :aria-current="currentStep === 1 ? 'step' : undefined"
            >
              <div class="step-number" aria-hidden="true">1</div>
              <div class="step-label">基本资料</div>
            </div>
            <div
              class="step"
              role="listitem"
              :class="{ active: currentStep === 2, completed: currentStep > 2 }"
              :aria-current="currentStep === 2 ? 'step' : undefined"
            >
              <div class="step-number" aria-hidden="true">2</div>
              <div class="step-label">上传照片</div>
            </div>
            <div
              class="step"
              role="listitem"
              :class="{ active: currentStep === 3 }"
              :aria-current="currentStep === 3 ? 'step' : undefined"
            >
              <div class="step-number" aria-hidden="true">3</div>
              <div class="step-label">兴趣标签</div>
            </div>
          </div>

          <!-- 步骤 1: 基本资料 -->
          <div v-show="currentStep === 1" class="step-content">
            <div class="form-group">
              <label for="display_name">显示名称 *</label>
              <input
                id="display_name"
                v-model="formData.display_name"
                type="text"
                maxlength="100"
                placeholder="输入你的名字或昵称"
                required
              />
            </div>

            <div class="form-group">
              <label for="gender">性别 *</label>
              <select id="gender" v-model="formData.gender" required>
                <option value="">请选择</option>
                <option value="male">男性</option>
                <option value="female">女性</option>
                <option value="non_binary">非二元性别</option>
                <option value="prefer_not_to_say">不愿透露</option>
              </select>
            </div>

            <div class="form-group">
              <label for="bio">个人简介 *</label>
              <textarea
                id="bio"
                v-model="formData.bio"
                maxlength="500"
                rows="4"
                placeholder="介绍一下自己吧..."
                required
              ></textarea>
              <small>{{ formData.bio?.length || 0 }} / 500</small>
            </div>

            <div class="form-group">
              <label for="location_name">地点 *</label>

              <!-- 自动定位按钮 -->
              <div class="location-actions">
                <button
                  type="button"
                  class="btn-auto-location"
                  :disabled="gettingLocation"
                  @click="getAutoLocation"
                >
                  <span v-if="!gettingLocation"
                    ><Icon name="location" size="sm" decorative /> 自动获取我的位置</span
                  >
                  <span v-else><Icon name="sync" size="sm" decorative /> 定位中...</span>
                </button>
                <small class="hint">或手动选择城市</small>
              </div>

              <!-- 城市选择下拉选单 -->
              <select id="location_name" v-model="formData.location_name" class="location-select">
                <option value="">请选择城市</option>
                <optgroup label="北部">
                  <option value="台北市">台北市</option>
                  <option value="新北市">新北市</option>
                  <option value="基隆市">基隆市</option>
                  <option value="桃园市">桃园市</option>
                  <option value="新竹市">新竹市</option>
                  <option value="新竹县">新竹县</option>
                </optgroup>
                <optgroup label="中部">
                  <option value="苗栗县">苗栗县</option>
                  <option value="台中市">台中市</option>
                  <option value="彰化县">彰化县</option>
                  <option value="南投县">南投县</option>
                  <option value="云林县">云林县</option>
                </optgroup>
                <optgroup label="南部">
                  <option value="嘉义市">嘉义市</option>
                  <option value="嘉义县">嘉义县</option>
                  <option value="台南市">台南市</option>
                  <option value="高雄市">高雄市</option>
                  <option value="屏东县">屏东县</option>
                </optgroup>
                <optgroup label="东部">
                  <option value="宜兰县">宜兰县</option>
                  <option value="花莲县">花莲县</option>
                  <option value="台东县">台东县</option>
                </optgroup>
                <optgroup label="离岛">
                  <option value="澎湖县">澎湖县</option>
                  <option value="金门县">金门县</option>
                  <option value="连江县">连江县（马祖）</option>
                </optgroup>
              </select>

              <!-- 显示座标信息（GPS 定位成功时） -->
              <small v-if="formData.gps_location" class="success-hint">
                <Icon name="check-circle" size="sm" decorative /> GPS 定位成功（已模糊化保护隐私）
              </small>
            </div>

            <div class="button-group">
              <AnimatedButton variant="ghost" @click="cancelEdit"> 取消 </AnimatedButton>
              <AnimatedButton variant="primary" @click="nextStep"> 下一步 → </AnimatedButton>
            </div>
          </div>

          <!-- 步骤 2: 上传照片 -->
          <div v-show="currentStep === 2" class="step-content">
            <PhotoUploader @photos-changed="fetchProfileData" />

            <div class="button-group">
              <AnimatedButton variant="ghost" @click="currentStep = 1"> ← 上一步 </AnimatedButton>
              <AnimatedButton variant="primary" @click="nextStep"> 下一步 → </AnimatedButton>
            </div>
          </div>

          <!-- 步骤 3: 兴趣标签 -->
          <div v-show="currentStep === 3" class="step-content">
            <InterestSelector v-model="selectedInterests" />

            <div class="button-group">
              <AnimatedButton variant="ghost" @click="currentStep = 2"> ← 上一步 </AnimatedButton>
              <AnimatedButton
                variant="success"
                :disabled="profileStore.loading"
                :loading="profileStore.loading"
                @click="submitProfile"
              >
                <span v-if="!profileStore.loading"
                  ><Icon name="check" size="sm" decorative /> 完成</span
                >
              </AnimatedButton>
            </div>
          </div>

          <!-- 错误讯息 -->
          <div v-if="profileStore.error" class="error-message">
            {{ profileStore.error }}
          </div>
        </div>
      </div>

      <!-- 显示档案 -->
      <div v-else class="profile-view">
        <div class="card">
          <!-- 档案头部 -->
          <div class="profile-header">
            <div class="profile-avatar">
              <img
                v-if="profileStore.profilePicture"
                :src="profileStore.profilePicture"
                :alt="profileStore.profile.display_name"
              />
              <div v-else class="avatar-placeholder">
                {{ (profileStore.profile.display_name || 'U')[0].toUpperCase() }}
              </div>
            </div>
            <div class="profile-info">
              <h1>{{ profileStore.profile.display_name }}</h1>
              <p v-if="profileStore.profile.age" class="profile-age">
                {{ profileStore.profile.age }} 岁
              </p>
              <p v-if="profileStore.profile.location_name" class="profile-location">
                <Icon name="location" size="sm" decorative />
                {{ profileStore.profile.location_name }}
              </p>
            </div>
            <AnimatedButton variant="primary" @click="startEditing">
              <Icon name="edit" size="sm" decorative /> 编辑
            </AnimatedButton>
          </div>

          <!-- 个人简介 -->
          <div class="profile-section">
            <h3>关于我</h3>
            <p class="bio">{{ profileStore.profile.bio }}</p>
          </div>

          <!-- 照片（驳回照片已下架，不在此显示） -->
          <div
            v-if="profileStore.visiblePhotos.length > 0 || profileStore.rejectedPhotosCount > 0"
            class="profile-section"
          >
            <h3>照片 ({{ profileStore.visiblePhotos.length }}/6)</h3>
            <div v-if="profileStore.visiblePhotos.length > 0" class="photo-grid">
              <div v-for="photo in profileStore.visiblePhotos" :key="photo.id" class="photo-item">
                <img :src="photo.url" :alt="'Photo ' + photo.display_order" />
                <div v-if="photo.is_profile_picture" class="photo-badge">主头像</div>
                <!-- 巡逻制：PENDING 照片已公开上架，角标仅提示审核进行中 -->
                <div v-if="photo.moderation_status === 'PENDING'" class="photo-pending-badge">
                  审核中
                </div>
              </div>
            </div>
            <button
              v-if="profileStore.rejectedPhotosCount > 0"
              type="button"
              class="rejected-notice"
              @click="goToPhotoStep"
            >
              <Icon name="warning" size="sm" decorative />
              <span>
                有
                {{ profileStore.rejectedPhotosCount }} 张照片未通过审核，前往编辑查看原因或提出申诉
              </span>
            </button>
          </div>

          <!-- 兴趣标签 -->
          <div v-if="profileStore.profileInterests.length > 0" class="profile-section">
            <h3>兴趣 ({{ profileStore.profileInterests.length }})</h3>
            <div class="interests-list">
              <span
                v-for="interest in profileStore.profileInterests"
                :key="interest.id"
                class="interest-tag"
              >
                {{ interest.icon }} {{ interest.name }}
              </span>
            </div>
          </div>

          <!-- 配对偏好 -->
          <div class="profile-section">
            <h3>配对偏好</h3>
            <div class="preferences">
              <div class="pref-item">
                <span class="pref-label">年龄范围:</span>
                <span class="pref-value">
                  {{ profileStore.profile.min_age_preference }}-{{
                    profileStore.profile.max_age_preference
                  }}
                  岁
                </span>
              </div>
              <div class="pref-item">
                <span class="pref-label">距离:</span>
                <span class="pref-value">{{ profileStore.profile.max_distance_km }} 公里内</span>
              </div>
              <div class="pref-item">
                <span class="pref-label">性别偏好:</span>
                <span class="pref-value">{{
                  getGenderPreferenceText(profileStore.profile.gender_preference)
                }}</span>
              </div>
            </div>
          </div>

          <!-- 档案状态 -->
          <div class="profile-section">
            <div class="status-badges">
              <span
                class="badge"
                :class="profileStore.isProfileComplete ? 'badge-success' : 'badge-warning'"
              >
                <Icon
                  v-if="profileStore.isProfileComplete"
                  name="check-circle"
                  size="sm"
                  decorative
                />
                <Icon v-else name="warning" size="sm" decorative />
                {{ profileStore.isProfileComplete ? '档案完整' : '档案不完整' }}
              </span>
              <span
                class="badge"
                :class="profileStore.profile.is_visible ? 'badge-success' : 'badge-inactive'"
              >
                <Icon v-if="profileStore.profile.is_visible" name="eye" size="sm" decorative />
                <Icon v-else name="lock" size="sm" decorative />
                {{ profileStore.profile.is_visible ? '公开' : '隐藏' }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, watch, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useProfileStore } from '@/stores/profile'
import { useUserStore } from '@/stores/user'
import PhotoUploader from '@/components/PhotoUploader.vue'
import InterestSelector from '@/components/InterestSelector.vue'
import AnimatedButton from '@/components/ui/AnimatedButton.vue'
import HeartLoader from '@/components/ui/HeartLoader.vue'
import Icon from '@/components/ui/Icon.vue'
import { useFormDirty } from '@/composables/useFormDirty'
import { useMessage, useDialog } from 'naive-ui'
import { logger } from '@/utils/logger'

const router = useRouter()
const profileStore = useProfileStore()
const userStore = useUserStore()
const message = useMessage()
const dialog = useDialog()

// 表单状态
const isCreating = ref(false)
const isEditing = ref(false)
const currentStep = ref(1)
const gettingLocation = ref(false)

// 表单资料
const formData = ref({
  display_name: '',
  gender: '',
  bio: '',
  location_name: '',
  gps_location: null // 存储 GPS 定位结果 { latitude, longitude }
})

// 原始表单资料（用于脏状态检测）
const originalFormData = ref({
  display_name: '',
  gender: '',
  bio: '',
  location_name: '',
  gps_location: null
})

// 选择的兴趣标签
const selectedInterests = ref([])

// 表单脏状态追踪（仅在编辑模式下启用）
const isFormActive = computed(() => isCreating.value || isEditing.value)
const { isDirty, setClean } = useFormDirty(formData, originalFormData, {
  confirmMessage: '您的个人档案有未储存的变更，确定要离开吗？',
  // 只有在编辑/建立模式下才启用确认
  confirmOnLeave: true
})

/**
 * 开始建立档案
 */
const startCreating = () => {
  isCreating.value = true
  currentStep.value = 1
  resetFormData()
}

/**
 * 开始编辑档案
 */
const startEditing = () => {
  isEditing.value = true
  currentStep.value = 1
  // 填充现有资料
  const existingData = {
    display_name: profileStore.profile.display_name,
    gender: profileStore.profile.gender,
    bio: profileStore.profile.bio,
    location_name: profileStore.profile.location_name || '',
    gps_location: null
  }
  formData.value = { ...existingData }
  // 储存原始资料用于脏状态检测
  originalFormData.value = { ...existingData }
  selectedInterests.value = profileStore.profileInterests.map((i) => i.id)
}

/**
 * 从检视模式直接前往照片编辑步骤（处理未通过审核的照片）
 */
const goToPhotoStep = () => {
  startEditing()
  currentStep.value = 2
}

/**
 * 取消编辑
 */
const cancelEdit = () => {
  isCreating.value = false
  isEditing.value = false
  currentStep.value = 1
  resetFormData()
}

/**
 * 重置表单资料
 */
const resetFormData = () => {
  formData.value = {
    display_name: '',
    gender: '',
    bio: '',
    location_name: ''
  }
  selectedInterests.value = []
}

/**
 * 下一步
 */
const nextStep = async () => {
  // 验证步骤 1
  if (currentStep.value === 1) {
    if (!formData.value.display_name || !formData.value.gender || !formData.value.bio) {
      message.warning('请填写所有必填栏位')
      return
    }
    // 如果是建立模式，先储存基本资料
    if (isCreating.value) {
      await saveBasicInfo()
      // 如果建立失败，不继续下一步
      if (!profileStore.profile) {
        return
      }
      // 建立成功后直接进入下一步
      currentStep.value++
      return
    }
  }

  // 验证步骤 2（可选提示）
  if (currentStep.value === 2) {
    if (profileStore.profilePhotos.length === 0) {
      // 使用 Promise 包装 dialog 调用
      return new Promise((resolve) => {
        dialog.warning({
          title: '提醒',
          content: '建议至少上传 1 张照片以提高配对成功率，确定要跳过吗？',
          positiveText: '继续',
          negativeText: '返回',
          onPositiveClick: () => {
            currentStep.value++
            resolve()
          }
        })
      })
    }
  }

  // 验证步骤 3
  if (currentStep.value === 3) {
    if (selectedInterests.value.length < 3 || selectedInterests.value.length > 10) {
      message.warning('请选择 3-10 个兴趣标签')
      return
    }
  }

  // 只有在步骤 2 没有返回 Promise 时才前进到下一步
  if (currentStep.value !== 2 || profileStore.profilePhotos.length > 0) {
    currentStep.value++
  }
}

/**
 * 位置模糊化（保护隐私）
 * 添加 500m-1km 随机偏移，避免泄漏精确位置
 */
const fuzzyLocation = (latitude, longitude) => {
  // 添加 0.005 度随机偏移（约 500m-1km）
  const offset = 0.005
  const randomLat = latitude + (Math.random() - 0.5) * offset
  const randomLng = longitude + (Math.random() - 0.5) * offset

  // 保留 4 位小数（约 10m 精度）
  return {
    latitude: Math.round(randomLat * 10000) / 10000,
    longitude: Math.round(randomLng * 10000) / 10000
  }
}

/**
 * 自动获取用户位置（使用浏览器 Geolocation API）
 */
const getAutoLocation = async () => {
  if (!navigator.geolocation) {
    message.warning('您的浏览器不支援定位功能，请手动选择城市')
    return
  }

  gettingLocation.value = true

  try {
    const position = await new Promise((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(resolve, reject, {
        enableHighAccuracy: true, // 高精度定位
        timeout: 10000, // 10 秒超时
        maximumAge: 0 // 不使用快取位置
      })
    })

    const { latitude, longitude } = position.coords

    // 位置模糊化保护隐私
    const fuzzyCoords = fuzzyLocation(latitude, longitude)

    // 存储 GPS 座标
    formData.value.gps_location = fuzzyCoords

    // 反向地理编码（简化版：根据座标判断大概城市）
    const cityName = getCityFromCoords(latitude, longitude)
    if (cityName) {
      formData.value.location_name = cityName
    }

    message.success('✅ 定位成功！已自动获取您的位置')
    logger.log('GPS location obtained:', fuzzyCoords)
  } catch (error) {
    logger.error('定位失败:', error)

    // 根据错误类型显示不同讯息
    if (error.code === 1) {
      message.warning('您拒绝了定位权限，请手动选择城市')
    } else if (error.code === 2) {
      message.error('无法获取位置，请检查 GPS 或网路连接')
    } else if (error.code === 3) {
      message.warning('定位超时，请手动选择城市')
    } else {
      message.warning('定位失败，请手动选择城市')
    }
  } finally {
    gettingLocation.value = false
  }
}

/**
 * 根据座标判断城市（简化版反向地理编码）
 */
const getCityFromCoords = (lat, lng) => {
  // 台湾主要城市的大概范围（简化判断）
  const cityRanges = [
    { name: '台北市', lat: [24.95, 25.25], lng: [121.45, 121.65] },
    { name: '新北市', lat: [24.8, 25.3], lng: [121.3, 122.0] },
    { name: '基隆市', lat: [25.08, 25.18], lng: [121.68, 121.8] },
    { name: '桃园市', lat: [24.8, 25.1], lng: [120.9, 121.5] },
    { name: '新竹市', lat: [24.75, 24.85], lng: [120.9, 121.0] },
    { name: '台中市', lat: [24.0, 24.3], lng: [120.5, 120.9] },
    { name: '台南市', lat: [22.9, 23.1], lng: [120.1, 120.35] },
    { name: '高雄市', lat: [22.5, 22.8], lng: [120.2, 120.45] }
  ]

  for (const city of cityRanges) {
    if (lat >= city.lat[0] && lat <= city.lat[1] && lng >= city.lng[0] && lng <= city.lng[1]) {
      return city.name
    }
  }

  return '台湾' // 预设值
}

/**
 * 将地点名称转换为经纬度（扩展版）
 */
const geocodeLocation = (locationName) => {
  // 输入验证
  if (!locationName || typeof locationName !== 'string') {
    logger.warn('地点名称无效')
    return null
  }

  // 长度限制
  if (locationName.length > 50) {
    logger.warn('地点名称过长')
    return null
  }

  // 只允许中文、英文、数字和常见符号
  const validPattern = /^[\u4e00-\u9fa5a-zA-Z0-9\s-]+$/
  if (!validPattern.test(locationName)) {
    logger.warn('地点名称包含无效字符')
    return null
  }

  // 台湾所有县市的经纬度（城市中心点座标）
  const cityCoordinates = {
    // 北部
    台北市: { latitude: 25.033, longitude: 121.5654 },
    新北市: { latitude: 25.012, longitude: 121.4659 },
    基隆市: { latitude: 25.1276, longitude: 121.7392 },
    桃园市: { latitude: 24.9936, longitude: 121.301 },
    新竹市: { latitude: 24.8138, longitude: 120.9675 },
    新竹县: { latitude: 24.8387, longitude: 121.0177 },
    // 中部
    苗栗县: { latitude: 24.5602, longitude: 120.8214 },
    台中市: { latitude: 24.1477, longitude: 120.6736 },
    彰化县: { latitude: 24.0518, longitude: 120.5161 },
    南投县: { latitude: 23.9609, longitude: 120.9719 },
    云林县: { latitude: 23.7092, longitude: 120.4313 },
    // 南部
    嘉义市: { latitude: 23.48, longitude: 120.4491 },
    嘉义县: { latitude: 23.4518, longitude: 120.2554 },
    台南市: { latitude: 22.9997, longitude: 120.227 },
    高雄市: { latitude: 22.6273, longitude: 120.3014 },
    屏东县: { latitude: 22.5519, longitude: 120.5487 },
    // 东部
    宜兰县: { latitude: 24.7021, longitude: 121.7378 },
    花莲县: { latitude: 23.9871, longitude: 121.6015 },
    台东县: { latitude: 22.7583, longitude: 121.1444 },
    // 离岛
    澎湖县: { latitude: 23.5712, longitude: 119.5793 },
    金门县: { latitude: 24.4324, longitude: 118.317 },
    连江县: { latitude: 26.1605, longitude: 119.9515 } // 马祖
  }

  // 直接匹配完整地点名称
  const coords = cityCoordinates[locationName]

  if (!coords) {
    logger.warn(`未找到城市座标: ${locationName}`)
    return null
  }

  return coords
}

/**
 * 将 formData 中的位置栏位（gps_location / location_name）
 * 转换为 API 所需的 location 物件，并清理临时栏位。
 * @returns 处理后的 profileData，若地点无法识别则回传 null
 */
const resolveLocationData = (profileData) => {
  // 优先使用 GPS 定位座标（更精确）
  if (profileData.gps_location) {
    profileData.location = {
      latitude: profileData.gps_location.latitude,
      longitude: profileData.gps_location.longitude,
      location_name: profileData.location_name || '台湾'
    }
    delete profileData.gps_location
    delete profileData.location_name
  }
  // 降级：使用城市中心座标
  else if (profileData.location_name) {
    const coords = geocodeLocation(profileData.location_name)
    if (!coords) {
      return null
    }
    profileData.location = {
      latitude: coords.latitude,
      longitude: coords.longitude,
      location_name: profileData.location_name
    }
    delete profileData.location_name
  }
  return profileData
}

/**
 * 储存基本资料
 */
const saveBasicInfo = async () => {
  try {
    const profileData = resolveLocationData({ ...formData.value })
    if (!profileData) {
      message.error('无法识别该地点，请选择有效的城市')
      return
    }

    await profileStore.createProfile(profileData)
    // 只有成功后才切换状态
    isCreating.value = false
    isEditing.value = true
    setClean() // 标记表单为干净状态
    message.success('个人档案创建成功')
  } catch (error) {
    logger.error('建立个人档案失败:', error)
    message.error('创建失败，请检查网络连接')
    // 不改变状态，让用户可以重试
  }
}

/**
 * 提交完整档案
 */
const submitProfile = async () => {
  try {
    // 更新基本资料（如果有修改）
    if (isEditing.value) {
      const profileData = resolveLocationData({ ...formData.value })
      if (!profileData) {
        message.error('无法识别该地点，请选择有效的城市')
        return
      }

      await profileStore.updateProfile(profileData)
    }

    // 更新兴趣标签
    if (selectedInterests.value.length >= 3 && selectedInterests.value.length <= 10) {
      await profileStore.updateInterests(selectedInterests.value)
    }

    // 完成
    isCreating.value = false
    isEditing.value = false
    currentStep.value = 1
    setClean() // 标记表单为干净状态

    // 重新载入档案
    await fetchProfileData()
  } catch (error) {
    logger.error('储存档案失败:', error)
  }
}

/**
 * 取得档案资料
 */
const fetchProfileData = async () => {
  try {
    await profileStore.fetchProfile()
  } catch (error) {
    logger.error('取得档案失败:', error)
  }
}

/**
 * 取得性别偏好文字
 */
const getGenderPreferenceText = (preference) => {
  const map = {
    male: '男性',
    female: '女性',
    both: '不限',
    all: '所有人'
  }
  return map[preference] || '未设定'
}

// 初始化
onMounted(async () => {
  // 检查登入状态
  if (!userStore.isAuthenticated) {
    router.push('/login')
    return
  }

  // 取得档案
  await fetchProfileData()

  // 取得兴趣标签
  await profileStore.fetchInterestTags()
})
</script>

<style scoped>
.profile-page {
  min-height: 100vh;
  background: var(--color-primary-gradient);
  padding: 20px;
}

.container {
  max-width: 800px;
  margin: 0 auto;
}

/* 返回主选单按钮 */
.back-home-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  background: rgba(255, 255, 255, 0.95);
  color: var(--color-primary-500);
  text-decoration: none;
  border-radius: var(--radius-2xl);
  font-weight: 600;
  font-size: 0.95rem;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
  transition: all 0.3s ease;
  margin-bottom: 20px;
}

.back-home-btn:hover {
  background: white;
  transform: translateY(-2px);
  box-shadow: 0 6px 20px var(--color-primary-alpha-30);
}

.back-home-btn .btn-icon {
  font-size: 1.2rem;
}

.back-home-btn .btn-text {
  font-size: 0.95rem;
}

.card {
  background: white;
  border-radius: var(--radius-lg);
  padding: 2rem;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
}

/* 载入中 */
.loading {
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 100px 20px;
}

/* 空状态 */
.empty-state {
  text-align: center;
  animation: fadeIn 0.6s ease;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.welcome-animation {
  margin-bottom: 24px;
}

.welcome-heart {
  display: inline-block;
  font-size: 5rem;
  animation: heartBeat 1.5s infinite;
  filter: drop-shadow(0 8px 16px rgba(255, 107, 107, 0.4));
}

@keyframes heartBeat {
  0%,
  100% {
    transform: scale(1);
  }
  10%,
  30% {
    transform: scale(1.15);
  }
  20%,
  40% {
    transform: scale(0.95);
  }
}

.empty-state h1 {
  font-size: 2.5rem;
  margin-bottom: 1rem;
  font-weight: 800;
  background: var(--color-primary-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.subtitle {
  color: var(--color-text-muted);
  font-size: 1.2rem;
  margin-bottom: 2rem;
  font-weight: 500;
}

/* 步骤指示器 */
.steps {
  display: flex;
  justify-content: space-between;
  margin-bottom: 2rem;
  padding-bottom: 2rem;
  border-bottom: 2px solid var(--color-border-light);
  position: relative;
}

.steps::before {
  content: '';
  position: absolute;
  top: 20px;
  left: 20%;
  right: 20%;
  height: 2px;
  background: var(--color-border);
  z-index: 0;
}

.step {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: 1;
  opacity: 0.4;
  transition: all 0.4s ease;
  position: relative;
  z-index: 1;
}

.step.active {
  opacity: 1;
  transform: scale(1.05);
}

.step-number {
  width: 50px;
  height: 50px;
  border-radius: 50%;
  background: var(--color-border);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 1.1rem;
  margin-bottom: 0.75rem;
  transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.step.active .step-number {
  background: var(--color-primary-gradient);
  color: white;
  box-shadow: 0 6px 20px rgba(225, 29, 72, 0.4);
  transform: scale(1.1);
}

.step-label {
  font-size: 0.95rem;
  color: var(--color-text-muted);
  font-weight: 600;
}

.step.active .step-label {
  color: var(--color-primary-500);
}

/* 表单 */
.form-group {
  margin-bottom: 1.75rem;
}

.form-group label {
  display: block;
  font-weight: 700;
  margin-bottom: 0.75rem;
  color: var(--color-text-primary);
  font-size: 0.95rem;
}

.form-group input,
.form-group select,
.form-group textarea {
  width: 100%;
  padding: 14px 16px;
  border: 2px solid var(--color-border);
  border-radius: var(--radius-md);
  font-size: 1rem;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  background: white;
}

.form-group input:focus,
.form-group select:focus,
.form-group textarea:focus {
  outline: none;
  border-color: var(--color-primary-500);
  box-shadow: 0 0 0 3px var(--color-primary-alpha-10);
  transform: translateY(-2px);
}

.form-group textarea {
  resize: vertical;
  min-height: 120px;
  font-family: inherit;
}

.form-group select {
  cursor: pointer;
}

.form-group small {
  display: block;
  margin-top: 0.5rem;
  color: var(--color-text-muted);
  font-size: 0.85rem;
  font-weight: 500;
}

.form-group .hint {
  color: var(--color-text-muted);
  font-style: italic;
  font-weight: 400;
}

.form-group .success-hint {
  color: var(--color-success-500);
  font-weight: 500;
  margin-top: 8px;
  display: block;
}

/* 位置相关样式 */
.location-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.btn-auto-location {
  padding: 12px 20px;
  background: var(--color-primary-gradient);
  color: white;
  border: none;
  border-radius: var(--radius-md);
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.3s ease;
  box-shadow: 0 4px 15px var(--color-primary-alpha-30);
}

.btn-auto-location:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(225, 29, 72, 0.4);
}

.btn-auto-location:active:not(:disabled) {
  transform: translateY(0);
}

.btn-auto-location:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.location-select {
  width: 100%;
  padding: 12px 16px;
  border: 2px solid var(--color-border);
  border-radius: var(--radius-md);
  font-size: 15px;
  transition: all 0.3s ease;
  background: white;
  cursor: pointer;
}

.location-select:focus {
  outline: none;
  border-color: var(--color-primary-500);
  box-shadow: 0 0 0 3px var(--color-primary-alpha-10);
}

.location-select option {
  padding: 8px;
}

.location-select optgroup {
  font-weight: 600;
  color: var(--color-primary-500);
}

/* 按钮 */
.button-group {
  display: flex;
  gap: 1rem;
  justify-content: flex-end;
  margin-top: 2rem;
}

.error-message {
  margin-top: 1.5rem;
  padding: 16px 20px;
  background: linear-gradient(135deg, rgba(244, 67, 54, 0.1), rgba(233, 30, 99, 0.1));
  border: 2px solid rgba(244, 67, 54, 0.3);
  border-radius: var(--radius-md);
  color: var(--color-error-500);
  font-weight: 600;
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

/* 档案显示 */
.profile-header {
  display: flex;
  align-items: center;
  gap: 2rem;
  margin-bottom: 2rem;
  padding-bottom: 2rem;
  border-bottom: 2px solid var(--color-border-light);
  position: relative;
}

.profile-avatar {
  flex-shrink: 0;
  position: relative;
}

.profile-avatar img,
.avatar-placeholder {
  width: 120px;
  height: 120px;
  border-radius: 50%;
  object-fit: cover;
  border: 4px solid white;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.15);
}

.avatar-placeholder {
  background: var(--color-primary-gradient);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 3rem;
  font-weight: 800;
}

.profile-info {
  flex: 1;
}

.profile-info h1 {
  margin: 0 0 0.75rem 0;
  font-size: 2rem;
  font-weight: 800;
  background: var(--color-primary-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.profile-age,
.profile-location {
  margin: 0.5rem 0;
  color: var(--color-text-muted);
  font-size: 1.05rem;
  font-weight: 500;
}

.profile-section {
  margin-bottom: 2.5rem;
  animation: slideUp 0.5s ease-out;
}

@keyframes slideUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.profile-section h3 {
  margin-bottom: 1.25rem;
  font-size: 1.3rem;
  font-weight: 800;
  color: var(--color-text-primary);
}

.bio {
  color: var(--color-text-muted);
  line-height: 1.8;
  font-size: 1.05rem;
  font-weight: 400;
}

/* 照片网格 */
.photo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 1.25rem;
}

.photo-item {
  position: relative;
  aspect-ratio: 1;
  border-radius: var(--radius-lg);
  overflow: hidden;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.photo-item:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.15);
}

.photo-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.3s ease;
}

.photo-item:hover img {
  transform: scale(1.05);
}

.photo-badge {
  position: absolute;
  top: 10px;
  right: 10px;
  background: var(--color-primary-gradient);
  color: white;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  font-size: 0.75rem;
  font-weight: 700;
  box-shadow: 0 2px 8px rgba(225, 29, 72, 0.4);
}

.photo-pending-badge {
  position: absolute;
  bottom: 10px;
  left: 10px;
  background: rgba(255, 152, 0, 0.92);
  color: white;
  padding: 4px 10px;
  border-radius: var(--radius-sm);
  font-size: 0.75rem;
  font-weight: 700;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

/* 未通过审核提示 */
.rejected-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  margin-top: 1rem;
  padding: 12px 16px;
  background: linear-gradient(135deg, rgba(255, 152, 0, 0.1), rgba(255, 193, 7, 0.1));
  border: 1px solid rgba(255, 152, 0, 0.3);
  border-radius: var(--radius-md);
  color: #e65100;
  font-size: 0.9rem;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: all 0.2s ease;
}

.rejected-notice:hover {
  background: linear-gradient(135deg, rgba(255, 152, 0, 0.15), rgba(255, 193, 7, 0.15));
  transform: translateY(-1px);
}

/* 兴趣标签 */
.interests-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.interest-tag {
  padding: 10px 18px;
  background: linear-gradient(135deg, var(--color-primary-alpha-10), var(--color-primary-alpha-10));
  border: 1px solid var(--color-primary-alpha-30);
  border-radius: var(--radius-xl);
  font-size: 0.95rem;
  color: var(--color-primary-500);
  font-weight: 600;
  transition: all 0.2s ease;
}

.interest-tag:hover {
  transform: scale(1.05);
  background: linear-gradient(135deg, rgba(225, 29, 72, 0.15), rgba(225, 29, 72, 0.15));
}

/* 偏好设定 */
.preferences {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.pref-item {
  display: flex;
  justify-content: space-between;
  padding: 12px 16px;
  background: linear-gradient(135deg, rgba(225, 29, 72, 0.05), rgba(225, 29, 72, 0.05));
  border-radius: var(--radius-md);
  border: 1px solid rgba(225, 29, 72, 0.15);
  transition: all 0.2s ease;
}

.pref-item:hover {
  background: linear-gradient(135deg, rgba(225, 29, 72, 0.08), rgba(225, 29, 72, 0.08));
  transform: translateX(4px);
}

.pref-label {
  font-weight: 700;
  color: var(--color-text-muted);
  font-size: 0.95rem;
}

.pref-value {
  color: var(--color-text-primary);
  font-weight: 600;
  font-size: 0.95rem;
}

/* 状态标签 */
.status-badges {
  display: flex;
  gap: 1rem;
  flex-wrap: wrap;
}

.badge {
  padding: 10px 18px;
  border-radius: var(--radius-xl);
  font-size: 0.9rem;
  font-weight: 700;
  transition: all 0.2s ease;
}

.badge:hover {
  transform: scale(1.05);
}

.badge-success {
  background: linear-gradient(135deg, rgba(76, 175, 80, 0.15), rgba(102, 187, 106, 0.15));
  color: #2e7d32;
  border: 2px solid rgba(76, 175, 80, 0.3);
}

.badge-warning {
  background: linear-gradient(135deg, rgba(255, 152, 0, 0.15), rgba(255, 193, 7, 0.15));
  color: #e65100;
  border: 2px solid rgba(255, 152, 0, 0.3);
}

.badge-inactive {
  background: rgba(0, 0, 0, 0.05);
  color: var(--color-text-muted);
  border: 2px solid rgba(0, 0, 0, 0.1);
}

/* 响应式 */
@media (max-width: 768px) {
  .card {
    padding: 1.5rem;
  }

  .profile-header {
    flex-direction: column;
    text-align: center;
    gap: 1.5rem;
  }

  .profile-avatar img,
  .avatar-placeholder {
    width: 100px;
    height: 100px;
  }

  .avatar-placeholder {
    font-size: 2.5rem;
  }

  .profile-info h1 {
    font-size: 1.75rem;
  }

  .steps {
    flex-direction: column;
    gap: 1.5rem;
  }

  .steps::before {
    display: none;
  }

  .step-number {
    width: 45px;
    height: 45px;
    font-size: 1rem;
  }

  .button-group {
    flex-direction: column;
  }

  .photo-grid {
    grid-template-columns: repeat(2, 1fr);
    gap: 1rem;
  }

  .status-badges {
    flex-direction: column;
  }
}

@media (max-width: 480px) {
  .profile-page {
    padding: 16px;
  }

  .card {
    padding: 1.25rem;
    border-radius: 12px;
  }

  .empty-state h1 {
    font-size: 2rem;
  }

  .subtitle {
    font-size: 1rem;
  }

  .welcome-heart {
    font-size: 4rem;
  }

  .profile-section h3 {
    font-size: 1.1rem;
  }

  .photo-grid {
    grid-template-columns: 1fr;
  }
}
</style>
