<template>
  <div class="admin-dashboard">
    <!-- 顶部导航 -->
    <div class="admin-header">
      <h1>WeMatch 管理后台</h1>
      <div class="header-actions">
        <span class="admin-email">{{ userStore.user?.email }}</span>
        <n-button @click="handleLogout">登出</n-button>
      </div>
    </div>

    <!-- Tab 导航 -->
    <div class="admin-tabs">
      <n-tabs v-model:value="activeTab" type="line" animated @update:value="handleTabChange">
        <n-tab-pane name="dashboard">
          <template #tab>
            <span class="tab-label"><Icon name="stats" size="sm" decorative /> 仪表板</span>
          </template>
          <div class="tab-content">
            <!-- 统计卡片 -->
            <div class="stats-section">
              <h2>系统统计</h2>
              <div class="stats-grid">
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="people" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.total_users }}</div>
                    <div class="stat-label">总用户数</div>
                  </div>
                </div>

                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="checkmark-done" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.active_users }}</div>
                    <div class="stat-label">活跃用户</div>
                  </div>
                </div>

                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="heart-half" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.active_matches }}</div>
                    <div class="stat-label">活跃配对</div>
                  </div>
                </div>

                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="chatbubbles" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.total_messages }}</div>
                    <div class="stat-label">讯息总数</div>
                  </div>
                </div>

                <div class="stat-card warning">
                  <div class="stat-icon">
                    <Icon name="flag" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.pending_reports }}</div>
                    <div class="stat-label">待处理举报</div>
                  </div>
                </div>

                <div class="stat-card danger">
                  <div class="stat-icon">
                    <Icon name="ban" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.banned_users }}</div>
                    <div class="stat-label">被封禁用户</div>
                  </div>
                </div>
              </div>
            </div>

            <!-- 举报管理 -->
            <div class="reports-section">
              <div class="section-header">
                <h2>举报管理</h2>
                <n-button @click="loadReports">刷新</n-button>
              </div>

              <n-spin :show="loading">
                <ErrorState
                  v-if="reports.length === 0"
                  variant="info"
                  title="暂无待处理举报"
                  message="目前没有需要处理的举报，系统运作正常"
                  :show-retry="false"
                  :icon-size="48"
                />

                <div v-else class="reports-list">
                  <div v-for="report in reports" :key="report.id" class="report-item">
                    <div class="report-header">
                      <n-tag :type="getReportTypeColor(report.report_type)">
                        {{ formatReportType(report.report_type) }}
                      </n-tag>
                      <n-tag :type="getStatusColor(report.status)">
                        {{ formatStatus(report.status) }}
                      </n-tag>
                    </div>

                    <div class="report-body">
                      <p><strong>举报者:</strong> {{ report.reporter_email }}</p>
                      <p><strong>被举报:</strong> {{ report.reported_user_email }}</p>
                      <p><strong>原因:</strong> {{ report.reason }}</p>
                      <p class="report-time">{{ formatDate(report.created_at) }}</p>
                    </div>

                    <div v-if="report.status === 'PENDING'" class="report-actions">
                      <n-button
                        size="small"
                        type="success"
                        @click="() => reviewReport(report.id, 'APPROVED', 'WARNING')"
                      >
                        批准 (警告)
                      </n-button>
                      <n-button
                        size="small"
                        type="error"
                        @click="() => reviewReport(report.id, 'APPROVED', 'BAN_USER')"
                      >
                        批准 (封禁)
                      </n-button>
                      <n-button
                        size="small"
                        @click="() => reviewReport(report.id, 'REJECTED', 'NO_ACTION')"
                      >
                        拒绝
                      </n-button>
                    </div>
                  </div>
                </div>
              </n-spin>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="moderation">
          <template #tab>
            <span class="tab-label"
              ><Icon name="shield-check" size="sm" decorative /> 内容审核</span
            >
          </template>
          <div class="tab-content">
            <!-- 审核统计 -->
            <div class="moderation-stats">
              <h2>审核统计</h2>
              <div class="stats-grid">
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="document-text" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ moderationStats.total_sensitive_words }}</div>
                    <div class="stat-label">敏感词总数</div>
                  </div>
                </div>
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="checkmark-done" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ moderationStats.active_sensitive_words }}</div>
                    <div class="stat-label">启用敏感词</div>
                  </div>
                </div>
                <div class="stat-card warning">
                  <div class="stat-icon">
                    <Icon name="hourglass" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ moderationStats.pending_appeals }}</div>
                    <div class="stat-label">待审核申诉</div>
                  </div>
                </div>
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="stats" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ moderationStats.total_violations_today }}</div>
                    <div class="stat-label">今日违规</div>
                  </div>
                </div>
              </div>
            </div>

            <!-- 敏感词管理 -->
            <div class="sensitive-words-section">
              <div class="section-header">
                <h2>敏感词管理</h2>
                <n-button type="primary" @click="showAddWordModal = true">新增敏感词</n-button>
              </div>

              <div class="filter-bar">
                <n-select
                  v-model:value="wordFilters.category"
                  placeholder="选择分类"
                  :options="categoryOptions"
                  style="width: 200px"
                  clearable
                  @update:value="() => loadSensitiveWords(true)"
                />
                <n-select
                  v-model:value="wordFilters.is_active"
                  placeholder="选择状态"
                  :options="activeOptions"
                  style="width: 150px"
                  clearable
                  @update:value="() => loadSensitiveWords(true)"
                />
              </div>

              <n-spin :show="loadingWords">
                <n-data-table
                  :columns="wordColumns"
                  :data="sensitiveWords"
                  :pagination="wordPagination"
                  :bordered="false"
                  @update:page="handleWordPageChange"
                />
              </n-spin>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="appeals">
          <template #tab>
            <span class="tab-label">
              <Icon name="clipboard" size="sm" decorative /> 申诉管理
              <span v-if="moderationStats.pending_appeals > 0" class="tab-badge">
                {{ moderationStats.pending_appeals }}
              </span>
            </span>
          </template>
          <div class="tab-content">
            <!-- 内容申诉管理 -->
            <div class="appeals-section">
              <div class="section-header">
                <h2>内容申诉管理</h2>
                <n-button @click="loadAppeals">刷新</n-button>
              </div>

              <n-spin :show="loadingAppeals">
                <ErrorState
                  v-if="appeals.length === 0"
                  variant="info"
                  title="暂无待处理申诉"
                  message="目前没有需要处理的内容申诉"
                  :show-retry="false"
                  :icon-size="48"
                />

                <div v-else class="appeals-list">
                  <div v-for="appeal in appeals" :key="appeal.id" class="appeal-item">
                    <div class="appeal-header">
                      <n-tag :type="getAppealTypeColor(appeal.appeal_type)">
                        {{ formatAppealType(appeal.appeal_type) }}
                      </n-tag>
                      <n-tag :type="getAppealStatusColor(appeal.status)">
                        {{ formatAppealStatus(appeal.status) }}
                      </n-tag>
                    </div>

                    <div class="appeal-body">
                      <p><strong>用户 ID:</strong> {{ appeal.user_id }}</p>
                      <p><strong>被拒绝的内容:</strong> {{ appeal.rejected_content }}</p>
                      <div v-if="appeal.appeal_type === 'PHOTO'" class="appeal-photo">
                        <img
                          v-if="
                            appealPhotoUrls[appeal.id] && appealPhotoUrls[appeal.id] !== 'error'
                          "
                          :src="appealPhotoUrls[appeal.id]"
                          alt="申诉照片（隔离区）"
                        />
                        <p v-else class="appeal-photo-missing">📷 隔离照片已清除或不存在</p>
                      </div>
                      <p><strong>触发的违规:</strong> {{ appeal.violations }}</p>
                      <p><strong>申诉理由:</strong> {{ appeal.reason }}</p>
                      <p class="appeal-time">{{ formatDate(appeal.created_at) }}</p>
                    </div>

                    <div v-if="appeal.status === 'PENDING'" class="appeal-actions">
                      <n-input
                        v-model:value="appealResponses[appeal.id]"
                        type="textarea"
                        placeholder="输入管理员回覆（至少 10 字）..."
                        :rows="2"
                        style="margin-bottom: 8px"
                      />
                      <div class="action-buttons">
                        <n-button
                          size="small"
                          type="success"
                          @click="() => reviewAppeal(appeal.id, 'APPROVED')"
                        >
                          批准申诉
                        </n-button>
                        <n-button
                          size="small"
                          type="error"
                          @click="() => reviewAppeal(appeal.id, 'REJECTED')"
                        >
                          拒绝申诉
                        </n-button>
                      </div>
                    </div>

                    <div
                      v-if="appeal.status !== 'PENDING' && appeal.admin_response"
                      class="admin-response"
                    >
                      <p><strong>管理员回覆:</strong> {{ appeal.admin_response }}</p>
                      <p class="response-time">{{ formatDate(appeal.reviewed_at) }}</p>
                    </div>
                  </div>
                </div>
              </n-spin>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="users">
          <template #tab>
            <span class="tab-label"><Icon name="people" size="sm" decorative /> 用户管理</span>
          </template>
          <div class="tab-content">
            <!-- 用户管理统计 -->
            <div class="users-stats-section">
              <h2>用户统计</h2>
              <div class="stats-grid">
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="people" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.total_users }}</div>
                    <div class="stat-label">总用户数</div>
                  </div>
                </div>
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="checkmark-done" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.active_users }}</div>
                    <div class="stat-label">活跃用户</div>
                  </div>
                </div>
                <div class="stat-card danger">
                  <div class="stat-icon">
                    <Icon name="ban" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ stats.banned_users }}</div>
                    <div class="stat-label">被封禁用户</div>
                  </div>
                </div>
              </div>
            </div>

            <!-- 用户搜寻和筛选 -->
            <div class="users-management-section">
              <div class="section-header">
                <h2>用户列表</h2>
                <n-button @click="loadUsers">刷新</n-button>
              </div>

              <div class="filter-bar">
                <n-input
                  v-model:value="userFilters.search"
                  placeholder="搜寻 Email..."
                  style="width: 300px"
                  clearable
                  @keyup.enter="() => loadUsers(true)"
                >
                  <template #prefix><Icon name="search" size="sm" decorative /></template>
                </n-input>
                <n-select
                  v-model:value="userFilters.is_active"
                  placeholder="选择状态"
                  :options="userStatusOptions"
                  style="width: 150px"
                  clearable
                  @update:value="() => loadUsers(true)"
                />
                <n-button type="primary" @click="() => loadUsers(true)">搜寻</n-button>
              </div>

              <n-spin :show="loadingUsers">
                <n-data-table
                  :columns="userColumns"
                  :data="users"
                  :pagination="userPagination"
                  :bordered="false"
                  @update:page="handleUserPageChange"
                />
              </n-spin>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="photo-moderation">
          <template #tab>
            <span class="tab-label"><Icon name="image" size="sm" decorative /> 照片审核</span>
          </template>
          <div class="tab-content">
            <!-- 照片审核统计 -->
            <div class="photo-stats-section">
              <h2>照片审核统计</h2>
              <div class="stats-grid">
                <div class="stat-card warning">
                  <div class="stat-icon">
                    <Icon name="hourglass" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ photoStats.pending_photos }}</div>
                    <div class="stat-label">待审核照片</div>
                  </div>
                </div>
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="checkmark-done" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ photoStats.approved_photos }}</div>
                    <div class="stat-label">已通过</div>
                  </div>
                </div>
                <div class="stat-card danger">
                  <div class="stat-icon">
                    <Icon name="close-circle" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ photoStats.rejected_photos }}</div>
                    <div class="stat-label">已拒绝</div>
                  </div>
                </div>
                <div class="stat-card">
                  <div class="stat-icon">
                    <Icon name="stats" size="lg" decorative />
                  </div>
                  <div class="stat-info">
                    <div class="stat-value">{{ photoStats.today_reviewed }}</div>
                    <div class="stat-label">今日已审核</div>
                  </div>
                </div>
              </div>
            </div>

            <!-- 待审核照片列表 -->
            <div class="pending-photos-section">
              <div class="section-header">
                <h2>待审核照片</h2>
                <n-button @click="loadPendingPhotos">刷新</n-button>
              </div>

              <n-spin :show="loadingPhotos">
                <ErrorState
                  v-if="pendingPhotos.length === 0"
                  variant="info"
                  title="暂无待审核照片"
                  message="目前没有需要审核的用户照片"
                  :show-retry="false"
                  :icon-size="48"
                />

                <div v-else class="photos-grid">
                  <div v-for="photo in pendingPhotos" :key="photo.id" class="photo-card">
                    <div class="photo-image" @click="showPhotoDetail(photo)">
                      <img :src="getMediaUrl(photo.url)" :alt="photo.display_name" />
                    </div>
                    <div class="photo-info">
                      <p class="photo-name">
                        <strong>{{ photo.display_name }}</strong>
                      </p>
                      <p class="photo-email">{{ photo.user_email }}</p>
                      <p class="photo-time">{{ formatDate(photo.created_at) }}</p>
                    </div>
                    <div class="photo-actions">
                      <n-button
                        size="small"
                        type="success"
                        @click="reviewPhoto(photo.id, 'APPROVED')"
                      >
                        通过
                      </n-button>
                      <n-button size="small" type="error" @click="showRejectModal(photo)">
                        拒绝
                      </n-button>
                    </div>
                  </div>
                </div>
              </n-spin>

              <!-- 分页 -->
              <n-pagination
                v-if="photoTotal > photoPageSize"
                v-model:page="photoPage"
                :page-count="Math.ceil(photoTotal / photoPageSize)"
                style="margin-top: 20px; justify-content: center"
                @update:page="handlePhotoPageChange"
              />
            </div>
          </div>
        </n-tab-pane>
      </n-tabs>
    </div>

    <!-- 封禁用户 Modal -->
    <n-modal v-model:show="showBanUserModal" preset="dialog" title="封禁用户">
      <div v-if="banningUser" style="margin-bottom: 16px">
        <p><strong>用户:</strong> {{ banningUser.email }}</p>
        <p><strong>信任分数:</strong> {{ banningUser.trust_score }}</p>
      </div>
      <n-form>
        <n-form-item label="封禁原因">
          <n-input
            v-model:value="banReason"
            type="textarea"
            placeholder="请输入封禁原因"
            :rows="3"
          />
        </n-form-item>
        <n-form-item label="封禁天数">
          <n-input-number
            v-model:value="banDurationDays"
            :min="0"
            placeholder="留空或 0 表示永久封禁"
            style="width: 100%"
          />
          <template #feedback>
            <span style="color: #999; font-size: 12px">留空或设为 0 表示永久封禁</span>
          </template>
        </n-form-item>
      </n-form>
      <template #action>
        <n-button @click="showBanUserModal = false">取消</n-button>
        <n-button type="error" @click="confirmBanUser">确认封禁</n-button>
      </template>
    </n-modal>

    <!-- 信任分数历史 Modal -->
    <n-modal
      v-model:show="showTrustLogsModal"
      preset="card"
      title="信任分数历史"
      style="width: 720px; max-width: 90vw"
    >
      <div v-if="trustLogsUser" style="margin-bottom: 16px">
        <p><strong>用户:</strong> {{ trustLogsUser.email }}</p>
        <p><strong>目前信任分数:</strong> {{ trustLogsUser.trust_score }}</p>
      </div>
      <n-spin :show="loadingTrustLogs">
        <n-data-table
          :columns="trustLogColumns"
          :data="trustLogs"
          :bordered="false"
          size="small"
          :max-height="400"
        >
          <template #empty>
            <span style="color: #999">尚无信任分数变更纪录</span>
          </template>
        </n-data-table>
      </n-spin>
    </n-modal>

    <!-- 拒绝照片理由 Modal -->
    <n-modal v-model:show="showRejectReasonModal" preset="dialog" title="拒绝照片">
      <n-form>
        <n-form-item label="拒绝理由">
          <n-select
            v-model:value="rejectReason"
            :options="rejectReasonOptions"
            placeholder="选择拒绝理由"
          />
        </n-form-item>
        <n-form-item v-if="rejectReason === 'OTHER'" label="其他原因">
          <n-input
            v-model:value="customRejectReason"
            type="textarea"
            placeholder="请说明拒绝原因"
            :rows="3"
          />
        </n-form-item>
      </n-form>
      <template #action>
        <n-button @click="showRejectReasonModal = false">取消</n-button>
        <n-button type="error" @click="confirmRejectPhoto">确认拒绝</n-button>
      </template>
    </n-modal>

    <!-- 照片详情 Modal -->
    <n-modal
      v-model:show="showPhotoDetailModal"
      preset="card"
      title="照片详情"
      style="width: 600px"
    >
      <div v-if="selectedPhoto" class="photo-detail">
        <img :src="getMediaUrl(selectedPhoto.url)" style="max-width: 100%; border-radius: 8px" />
        <div class="detail-info">
          <p><strong>用户:</strong> {{ selectedPhoto.display_name }}</p>
          <p><strong>Email:</strong> {{ selectedPhoto.user_email }}</p>
          <p><strong>尺寸:</strong> {{ selectedPhoto.width }} x {{ selectedPhoto.height }}</p>
          <p><strong>大小:</strong> {{ formatFileSize(selectedPhoto.file_size) }}</p>
          <p><strong>上传时间:</strong> {{ formatDate(selectedPhoto.created_at) }}</p>
        </div>
        <div class="detail-actions" style="margin-top: 16px; display: flex; gap: 8px">
          <n-button type="success" @click="approveAndCloseDetail(selectedPhoto.id)">
            通过
          </n-button>
          <n-button type="error" @click="rejectAndCloseDetail(selectedPhoto)"> 拒绝 </n-button>
        </div>
      </div>
    </n-modal>

    <!-- 新增敏感词 Modal -->
    <n-modal v-model:show="showAddWordModal" preset="dialog" title="新增敏感词">
      <n-form ref="wordFormRef" :model="newWord" :rules="wordFormRules">
        <n-form-item label="敏感词" path="word">
          <n-input v-model:value="newWord.word" placeholder="输入敏感词" />
        </n-form-item>

        <n-form-item label="分类" path="category">
          <n-select v-model:value="newWord.category" :options="categoryOptions" />
        </n-form-item>

        <n-form-item label="严重程度" path="severity">
          <n-select v-model:value="newWord.severity" :options="severityOptions" />
        </n-form-item>

        <n-form-item label="处理动作" path="action">
          <n-select v-model:value="newWord.action" :options="actionOptions" />
        </n-form-item>

        <n-form-item label="正则表达式">
          <n-checkbox v-model:checked="newWord.is_regex">使用正则表达式</n-checkbox>
        </n-form-item>

        <n-form-item label="描述">
          <n-input
            v-model:value="newWord.description"
            type="textarea"
            placeholder="选填"
            :rows="3"
          />
        </n-form-item>
      </n-form>

      <template #action>
        <n-button @click="showAddWordModal = false">取消</n-button>
        <n-button type="primary" @click="handleAddWord">新增</n-button>
      </template>
    </n-modal>

    <!-- 编辑敏感词 Modal -->
    <n-modal v-model:show="showEditWordModal" preset="dialog" title="编辑敏感词">
      <n-form ref="editFormRef" :model="editingWord" :rules="wordFormRules">
        <n-form-item label="敏感词">
          <n-input :value="editingWord.word" disabled />
        </n-form-item>

        <n-form-item label="分类" path="category">
          <n-select v-model:value="editingWord.category" :options="categoryOptions" />
        </n-form-item>

        <n-form-item label="严重程度" path="severity">
          <n-select v-model:value="editingWord.severity" :options="severityOptions" />
        </n-form-item>

        <n-form-item label="处理动作" path="action">
          <n-select v-model:value="editingWord.action" :options="actionOptions" />
        </n-form-item>

        <n-form-item label="正则表达式">
          <n-checkbox v-model:checked="editingWord.is_regex">使用正则表达式</n-checkbox>
        </n-form-item>

        <n-form-item label="启用">
          <n-checkbox v-model:checked="editingWord.is_active">启用此敏感词</n-checkbox>
        </n-form-item>

        <n-form-item label="描述">
          <n-input
            v-model:value="editingWord.description"
            type="textarea"
            placeholder="选填"
            :rows="3"
          />
        </n-form-item>
      </n-form>

      <template #action>
        <n-button @click="showEditWordModal = false">取消</n-button>
        <n-button type="primary" @click="handleUpdateWord">更新</n-button>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { ref, onMounted, h } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NTag,
  NSpin,
  NSpace,
  NTabs,
  NTabPane,
  NDataTable,
  NSelect,
  NModal,
  NForm,
  NFormItem,
  NInput,
  NCheckbox,
  NPagination,
  NInputNumber,
  useMessage,
  useDialog
} from 'naive-ui'
import apiClient from '@/api/client'
import { getMediaUrl } from '@/config'
import { useUserStore } from '@/stores/user'
import { logger } from '@/utils/logger'
import Icon from '@/components/ui/Icon.vue'
import ErrorState from '@/components/ui/ErrorState.vue'

const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const userStore = useUserStore()

const activeTab = ref('dashboard')
const loading = ref(false)
const stats = ref({
  total_users: 0,
  active_users: 0,
  banned_users: 0,
  total_matches: 0,
  active_matches: 0,
  total_messages: 0,
  total_reports: 0,
  pending_reports: 0,
  total_blocked_users: 0
})
const reports = ref([])

// Moderation related states
const moderationStats = ref({
  total_sensitive_words: 0,
  active_sensitive_words: 0,
  total_appeals: 0,
  pending_appeals: 0,
  approved_appeals: 0,
  rejected_appeals: 0,
  total_violations_today: 0,
  total_violations_this_week: 0,
  total_violations_this_month: 0
})
const sensitiveWords = ref([])
const appeals = ref([])
const appealResponses = ref({})
// 申诉照片预览（appeal.id -> objectURL 或 'error'）
const appealPhotoUrls = ref({})
const loadingWords = ref(false)
const loadingAppeals = ref(false)

// Photo moderation related states
const photoStats = ref({
  total_photos: 0,
  pending_photos: 0,
  approved_photos: 0,
  rejected_photos: 0,
  today_pending: 0,
  today_reviewed: 0
})
const pendingPhotos = ref([])
const loadingPhotos = ref(false)
const photoPage = ref(1)
const photoPageSize = ref(20)
const photoTotal = ref(0)
const showRejectReasonModal = ref(false)
const showPhotoDetailModal = ref(false)
const selectedPhoto = ref(null)
const rejectingPhoto = ref(null)
const rejectReason = ref(null)
const customRejectReason = ref('')

// Reject reason options
const rejectReasonOptions = [
  { label: '裸露内容', value: 'NUDITY' },
  { label: '暴力内容', value: 'VIOLENCE' },
  { label: '仇恨言论', value: 'HATE' },
  { label: '假照片/非本人', value: 'FAKE' },
  { label: '垃圾内容', value: 'SPAM' },
  { label: '其他', value: 'OTHER' }
]

// User management related states
const users = ref([])
const loadingUsers = ref(false)
const userFilters = ref({
  search: '',
  is_active: null
})
const userPagination = ref({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  onChange: (page) => {
    userPagination.value.page = page
    loadUsers()
  }
})
const showBanUserModal = ref(false)
const banningUser = ref(null)
const banReason = ref('')
const banDurationDays = ref(null)

// Trust score logs related states
const showTrustLogsModal = ref(false)
const trustLogsUser = ref(null)
const trustLogs = ref([])
const loadingTrustLogs = ref(false)

const userStatusOptions = [
  { label: '活跃', value: true },
  { label: '已封禁', value: false }
]

const showAddWordModal = ref(false)
const showEditWordModal = ref(false)
const newWord = ref({
  word: '',
  category: 'OTHER',
  severity: 'MEDIUM',
  action: 'WARN',
  is_regex: false,
  description: ''
})
const editingWord = ref({
  id: '',
  word: '',
  category: 'OTHER',
  severity: 'MEDIUM',
  action: 'WARN',
  is_regex: false,
  is_active: true,
  description: ''
})

const wordFilters = ref({
  category: null,
  is_active: null
})

const wordPagination = ref({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  onChange: (page) => {
    wordPagination.value.page = page
    loadSensitiveWords()
  }
})

// Options
const categoryOptions = [
  { label: '色情相关', value: 'SEXUAL' },
  { label: '诈骗相关', value: 'SCAM' },
  { label: '骚扰相关', value: 'HARASSMENT' },
  { label: '暴力相关', value: 'VIOLENCE' },
  { label: '个人资讯', value: 'PERSONAL_INFO' },
  { label: '其他', value: 'OTHER' }
]

const severityOptions = [
  { label: '低', value: 'LOW' },
  { label: '中', value: 'MEDIUM' },
  { label: '高', value: 'HIGH' },
  { label: '严重', value: 'CRITICAL' }
]

const actionOptions = [
  { label: '警告', value: 'WARN' },
  { label: '拒绝', value: 'REJECT' },
  { label: '自动封禁', value: 'AUTO_BAN' }
]

const activeOptions = [
  { label: '启用', value: true },
  { label: '停用', value: false }
]

// User columns for data table
const userColumns = [
  {
    title: 'Email',
    key: 'email',
    width: 250,
    ellipsis: { tooltip: true }
  },
  {
    title: '状态',
    key: 'is_active',
    width: 100,
    render: (row) => {
      return h(
        NTag,
        {
          type: row.is_active ? 'success' : 'error'
        },
        { default: () => (row.is_active ? '活跃' : '已封禁') }
      )
    }
  },
  {
    title: '信任分数',
    key: 'trust_score',
    width: 100,
    render: (row) => {
      const score = row.trust_score || 0
      let type = 'success'
      if (score < 50) type = 'error'
      else if (score < 80) type = 'warning'
      return h(NTag, { type }, { default: () => score })
    }
  },
  {
    title: '警告次数',
    key: 'warning_count',
    width: 100
  },
  {
    title: 'Email 验证',
    key: 'email_verified',
    width: 100,
    render: (row) => {
      return h(
        NTag,
        {
          type: row.email_verified ? 'success' : 'error',
          size: 'small'
        },
        { default: () => (row.email_verified ? '已验证' : '未验证') }
      )
    }
  },
  {
    title: '管理员',
    key: 'is_admin',
    width: 80,
    render: (row) => {
      if (row.is_admin) {
        return h(NTag, { type: 'info', size: 'small' }, { default: () => '管理员' })
      }
      return '-'
    }
  },
  {
    title: '封禁原因',
    key: 'ban_reason',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => row.ban_reason || '-'
  },
  {
    title: '注册时间',
    key: 'created_at',
    width: 180,
    render: (row) => formatDate(row.created_at)
  },
  {
    title: '操作',
    key: 'actions',
    width: 200,
    render: (row) => {
      const buttons = [
        h(
          NButton,
          {
            size: 'small',
            tertiary: true,
            onClick: () => showTrustLogs(row)
          },
          { default: () => '信任历史' }
        )
      ]
      if (!row.is_admin) {
        buttons.push(
          row.is_active
            ? h(
                NButton,
                {
                  size: 'small',
                  type: 'error',
                  onClick: () => showBanModal(row)
                },
                { default: () => '封禁' }
              )
            : h(
                NButton,
                {
                  size: 'small',
                  type: 'success',
                  onClick: () => handleUnbanUser(row)
                },
                { default: () => '解封' }
              )
        )
      }
      return h(NSpace, { size: 'small', wrap: false }, { default: () => buttons })
    }
  }
]

// 信任分数行为中文标签（对应 TrustScoreService.ADJUSTMENTS 的 key）
const TRUST_ACTION_LABELS = {
  email_verified: 'Email 验证',
  received_like: '收到喜欢',
  match_created: '成功配对',
  positive_interaction: '正常互动',
  report_confirmed: '举报成立',
  content_violation: '内容违规',
  blocked: '被封锁',
  report_rejected: '举报驳回补偿',
  daily_recovery: '每日自动恢复'
}

// Trust score log columns for data table
const trustLogColumns = [
  {
    title: '时间',
    key: 'created_at',
    width: 170,
    render: (row) => formatDate(row.created_at)
  },
  {
    title: '行为',
    key: 'action',
    width: 130,
    render: (row) => TRUST_ACTION_LABELS[row.action] || row.action
  },
  {
    title: '调整',
    key: 'adjustment',
    width: 80,
    render: (row) =>
      h(
        NTag,
        { type: row.adjustment >= 0 ? 'success' : 'error', size: 'small' },
        { default: () => (row.adjustment > 0 ? `+${row.adjustment}` : `${row.adjustment}`) }
      )
  },
  {
    title: '变更后',
    key: 'new_score',
    width: 90
  },
  {
    title: '原因',
    key: 'reason',
    ellipsis: { tooltip: true },
    render: (row) => row.reason || '-'
  }
]

// Word columns for data table
const wordColumns = [
  {
    title: '敏感词',
    key: 'word',
    width: 150
  },
  {
    title: '分类',
    key: 'category',
    width: 120,
    render: (row) => {
      const cat = categoryOptions.find((o) => o.value === row.category)
      return cat ? cat.label : row.category
    }
  },
  {
    title: '严重程度',
    key: 'severity',
    width: 100,
    render: (row) => {
      const sev = severityOptions.find((o) => o.value === row.severity)
      return h(
        NTag,
        {
          type:
            row.severity === 'CRITICAL' ? 'error' : row.severity === 'HIGH' ? 'warning' : 'default'
        },
        { default: () => (sev ? sev.label : row.severity) }
      )
    }
  },
  {
    title: '处理动作',
    key: 'action',
    width: 100,
    render: (row) => {
      const act = actionOptions.find((o) => o.value === row.action)
      return act ? act.label : row.action
    }
  },
  {
    title: '正则',
    key: 'is_regex',
    width: 80,
    render: (row) => (row.is_regex ? '是' : '否')
  },
  {
    title: '状态',
    key: 'is_active',
    width: 80,
    render: (row) => {
      return h(
        NTag,
        {
          type: row.is_active ? 'success' : 'default'
        },
        { default: () => (row.is_active ? '启用' : '停用') }
      )
    }
  },
  {
    title: '描述',
    key: 'description',
    ellipsis: {
      tooltip: true
    }
  },
  {
    title: '操作',
    key: 'actions',
    width: 150,
    render: (row) => {
      return h('div', { style: 'display: flex; gap: 8px;' }, [
        h(
          NButton,
          {
            size: 'small',
            onClick: () => handleEditWord(row)
          },
          { default: () => '编辑' }
        ),
        h(
          NButton,
          {
            size: 'small',
            type: 'error',
            onClick: () => handleDeleteWord(row.id)
          },
          { default: () => '删除' }
        )
      ])
    }
  }
]

const wordFormRules = {
  word: {
    required: true,
    message: '请输入敏感词',
    trigger: 'blur'
  },
  category: {
    required: true,
    message: '请选择分类',
    trigger: 'change'
  },
  severity: {
    required: true,
    message: '请选择严重程度',
    trigger: 'change'
  },
  action: {
    required: true,
    message: '请选择处理动作',
    trigger: 'change'
  }
}

// ==================== Dashboard Functions ====================

// 载入统计数据
const loadStats = async () => {
  try {
    const response = await apiClient.get('/admin/stats')
    stats.value = response.data
  } catch (error) {
    logger.error('载入统计数据失败:', error)
    message.error('载入统计数据失败')
  }
}

// ==================== Moderation Functions ====================

// 载入审核统计
const loadModerationStats = async () => {
  try {
    const response = await apiClient.get('/moderation/stats')
    moderationStats.value = response.data
  } catch (error) {
    logger.error('载入审核统计失败:', error)
    message.error('载入审核统计失败')
  }
}

// 载入敏感词列表
const loadSensitiveWords = async (resetPage = false) => {
  if (resetPage) {
    wordPagination.value.page = 1
  }

  loadingWords.value = true
  try {
    const params = {
      page: wordPagination.value.page,
      page_size: wordPagination.value.pageSize
    }
    if (wordFilters.value.category) {
      params.category = wordFilters.value.category
    }
    if (wordFilters.value.is_active !== null) {
      params.is_active = wordFilters.value.is_active
    }

    const response = await apiClient.get('/moderation/sensitive-words', { params })
    sensitiveWords.value = response.data.words
    wordPagination.value.itemCount = response.data.total
  } catch (error) {
    logger.error('载入敏感词失败:', error)
    message.error('载入敏感词失败')
  } finally {
    loadingWords.value = false
  }
}

// 新增敏感词
const handleAddWord = async () => {
  try {
    await apiClient.post('/moderation/sensitive-words', newWord.value)
    message.success('新增成功')
    showAddWordModal.value = false
    // 重置表单
    newWord.value = {
      word: '',
      category: 'OTHER',
      severity: 'MEDIUM',
      action: 'WARN',
      is_regex: false,
      description: ''
    }
    await loadSensitiveWords()
    await loadModerationStats()
  } catch (error) {
    logger.error('新增敏感词失败:', error)
    message.error(error.response?.data?.detail || '新增失败')
  }
}

// 编辑敏感词
const handleEditWord = (word) => {
  editingWord.value = { ...word }
  showEditWordModal.value = true
}

// 更新敏感词
const handleUpdateWord = async () => {
  try {
    const { id, ...updateData } = editingWord.value
    await apiClient.patch(`/moderation/sensitive-words/${id}`, updateData)
    message.success('更新成功')
    showEditWordModal.value = false
    await loadSensitiveWords()
    await loadModerationStats()
  } catch (error) {
    logger.error('更新敏感词失败:', error)
    message.error(error.response?.data?.detail || '更新失败')
  }
}

// 删除敏感词（软删除）
const handleDeleteWord = (wordId) => {
  dialog.warning({
    title: '确认删除',
    content: '确定要删除此敏感词吗？此操作为软删除，可以稍后重新启用。',
    positiveText: '确认',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await apiClient.delete(`/moderation/sensitive-words/${wordId}`)
        message.success('删除成功')
        await loadSensitiveWords()
        await loadModerationStats()
      } catch (error) {
        logger.error('删除敏感词失败:', error)
        message.error('删除失败')
      }
    }
  })
}

// 分页改变
const handleWordPageChange = (page) => {
  wordPagination.value.page = page
  loadSensitiveWords()
}

// 载入申诉列表
const loadAppeals = async () => {
  loadingAppeals.value = true
  try {
    const response = await apiClient.get('/moderation/appeals', {
      params: { status_filter: 'PENDING', page_size: 50 }
    })
    appeals.value = response.data.appeals

    // 释放旧的预览 objectURL 后重新载入照片申诉的隔离区预览
    Object.values(appealPhotoUrls.value).forEach((url) => {
      if (url !== 'error') URL.revokeObjectURL(url)
    })
    appealPhotoUrls.value = {}
    appeals.value.filter((a) => a.appeal_type === 'PHOTO').forEach(loadAppealPhoto)
  } catch (error) {
    logger.error('载入申诉失败:', error)
    message.error('载入申诉失败')
  } finally {
    loadingAppeals.value = false
  }
}

// 隔离照片不在 /uploads 静态目录（驳回即下架），需经管理员授权端点以 blob 取回
const loadAppealPhoto = async (appeal) => {
  const match = appeal.rejected_content?.match(/^\/uploads\/photos\/([^/]+)\/([^/]+)$/)
  if (!match) {
    appealPhotoUrls.value[appeal.id] = 'error'
    return
  }

  try {
    const response = await apiClient.get(`/admin/photos/quarantine/${match[1]}/${match[2]}`, {
      responseType: 'blob'
    })
    appealPhotoUrls.value[appeal.id] = URL.createObjectURL(response.data)
  } catch {
    appealPhotoUrls.value[appeal.id] = 'error'
  }
}

// 审核申诉
const reviewAppeal = async (appealId, status) => {
  const adminResponse = appealResponses.value[appealId]
  // 与后端 ContentAppealReview 的 min_length=10 对齐
  if (!adminResponse || adminResponse.trim().length < 10) {
    message.error('管理员回覆至少需要 10 字')
    return
  }

  try {
    await apiClient.post(`/moderation/appeals/${appealId}/review`, {
      status,
      admin_response: adminResponse
    })
    message.success('处理成功')
    delete appealResponses.value[appealId]
    await loadAppeals()
    await loadModerationStats()
  } catch (error) {
    logger.error('处理申诉失败:', error)
    // 422 验证错误的 detail 是阵列，直接显示会变成 [object Object]
    const detail = error.response?.data?.detail
    message.error(typeof detail === 'string' ? detail : '处理失败')
  }
}

// ==================== User Management Functions ====================

// 载入用户列表
const loadUsers = async (resetPage = false) => {
  if (resetPage) {
    userPagination.value.page = 1
  }

  loadingUsers.value = true
  try {
    const params = {
      page: userPagination.value.page,
      page_size: userPagination.value.pageSize
    }
    if (userFilters.value.search) {
      params.search = userFilters.value.search
    }
    if (userFilters.value.is_active !== null) {
      params.is_active = userFilters.value.is_active
    }

    const response = await apiClient.get('/admin/users', { params })
    users.value = response.data
    // 假设后端返回的是完整列表，这里简单处理分页
    userPagination.value.itemCount = response.data.length
  } catch (error) {
    logger.error('载入用户列表失败:', error)
    message.error('载入用户列表失败')
  } finally {
    loadingUsers.value = false
  }
}

// 显示封禁 Modal
const showBanModal = (user) => {
  banningUser.value = user
  banReason.value = ''
  banDurationDays.value = null
  showBanUserModal.value = true
}

// 显示信任分数历史 Modal
const showTrustLogs = async (user) => {
  trustLogsUser.value = user
  trustLogs.value = []
  showTrustLogsModal.value = true
  loadingTrustLogs.value = true
  try {
    const response = await apiClient.get(`/admin/users/${user.id}/trust-logs`)
    trustLogs.value = response.data
  } catch (error) {
    logger.error('载入信任分数历史失败:', error)
    message.error('载入信任分数历史失败')
  } finally {
    loadingTrustLogs.value = false
  }
}

// 确认封禁用户
const confirmBanUser = async () => {
  if (!banReason.value.trim()) {
    message.error('请输入封禁原因')
    return
  }

  try {
    await apiClient.post('/admin/users/ban', {
      user_id: banningUser.value.id,
      reason: banReason.value.trim(),
      duration_days: banDurationDays.value || null
    })
    message.success('用户已被封禁')
    showBanUserModal.value = false
    banningUser.value = null
    await loadUsers()
    await loadStats()
  } catch (error) {
    logger.error('封禁用户失败:', error)
    message.error(error.response?.data?.detail || '封禁失败')
  }
}

// 解封用户
const handleUnbanUser = (user) => {
  dialog.warning({
    title: '确认解封',
    content: `确定要解封用户 ${user.email} 吗？`,
    positiveText: '确认解封',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await apiClient.post('/admin/users/unban', {
          user_id: user.id
        })
        message.success('用户已解封')
        await loadUsers()
        await loadStats()
      } catch (error) {
        logger.error('解封用户失败:', error)
        message.error(error.response?.data?.detail || '解封失败')
      }
    }
  })
}

// 用户分页改变
const handleUserPageChange = (page) => {
  userPagination.value.page = page
  loadUsers()
}

// ==================== Photo Moderation Functions ====================

// 载入照片审核统计
const loadPhotoStats = async () => {
  try {
    const response = await apiClient.get('/admin/photos/stats')
    photoStats.value = response.data
  } catch (error) {
    logger.error('载入照片统计失败:', error)
    message.error('载入照片统计失败')
  }
}

// 载入待审核照片
const loadPendingPhotos = async () => {
  loadingPhotos.value = true
  try {
    const response = await apiClient.get('/admin/photos/pending', {
      params: {
        page: photoPage.value,
        page_size: photoPageSize.value,
        status: 'PENDING'
      }
    })
    pendingPhotos.value = response.data.photos
    photoTotal.value = response.data.total
  } catch (error) {
    logger.error('载入待审核照片失败:', error)
    message.error('载入待审核照片失败')
  } finally {
    loadingPhotos.value = false
  }
}

// 审核照片
const reviewPhoto = async (photoId, status, rejectionReason = null) => {
  try {
    await apiClient.post(`/admin/photos/${photoId}/review`, {
      status,
      rejection_reason: rejectionReason
    })
    message.success(status === 'APPROVED' ? '照片已通过' : '照片已拒绝')
    await loadPendingPhotos()
    await loadPhotoStats()
  } catch (error) {
    logger.error('审核照片失败:', error)
    message.error(error.response?.data?.detail || '审核失败')
  }
}

// 照片详情 Modal - 通过并关闭
const approveAndCloseDetail = (photoId) => {
  reviewPhoto(photoId, 'APPROVED')
  showPhotoDetailModal.value = false
}

// 照片详情 Modal - 拒绝并关闭
const rejectAndCloseDetail = (photo) => {
  showRejectModal(photo)
  showPhotoDetailModal.value = false
}

// 显示拒绝 Modal
const showRejectModal = (photo) => {
  rejectingPhoto.value = photo
  rejectReason.value = null
  customRejectReason.value = ''
  showRejectReasonModal.value = true
}

// 确认拒绝照片
const confirmRejectPhoto = async () => {
  if (!rejectReason.value) {
    message.error('请选择拒绝理由')
    return
  }

  let reason =
    rejectReasonOptions.find((o) => o.value === rejectReason.value)?.label || rejectReason.value
  if (rejectReason.value === 'OTHER') {
    if (!customRejectReason.value.trim()) {
      message.error('请输入拒绝原因')
      return
    }
    reason = customRejectReason.value.trim()
  }

  await reviewPhoto(rejectingPhoto.value.id, 'REJECTED', reason)
  showRejectReasonModal.value = false
  rejectingPhoto.value = null
}

// 显示照片详情
const showPhotoDetail = (photo) => {
  selectedPhoto.value = photo
  showPhotoDetailModal.value = true
}

// 格式化档案大小
const formatFileSize = (bytes) => {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

// 照片分页改变
const handlePhotoPageChange = (page) => {
  photoPage.value = page
  loadPendingPhotos()
}

// 载入举报列表
const loadReports = async () => {
  loading.value = true
  try {
    const response = await apiClient.get('/admin/reports', {
      params: { status_filter: 'PENDING', page_size: 20 }
    })
    reports.value = response.data
  } catch (error) {
    logger.error('载入举报列表失败:', error)
    message.error('载入举报列表失败')
  } finally {
    loading.value = false
  }
}

// 处理举报
const reviewReport = async (reportId, status, action) => {
  try {
    await apiClient.post(`/admin/reports/${reportId}/review`, {
      status,
      action,
      admin_notes: `系统自动处理: ${action}`
    })

    message.success('处理成功')
    await loadReports()
    await loadStats()
  } catch (error) {
    logger.error('处理举报失败:', error)
    message.error('处理失败')
  }
}

// 格式化函数
const formatReportType = (type) => {
  const types = {
    INAPPROPRIATE: '不当内容',
    HARASSMENT: '骚扰',
    FAKE: '假帐号',
    SCAM: '诈骗',
    OTHER: '其他'
  }
  return types[type] || type
}

const formatStatus = (status) => {
  const statuses = {
    PENDING: '待处理',
    APPROVED: '已批准',
    REJECTED: '已拒绝',
    UNDER_REVIEW: '审查中'
  }
  return statuses[status] || status
}

const getReportTypeColor = (type) => {
  const colors = {
    INAPPROPRIATE: 'warning',
    HARASSMENT: 'error',
    FAKE: 'info',
    SCAM: 'error',
    OTHER: 'default'
  }
  return colors[type] || 'default'
}

const getStatusColor = (status) => {
  const colors = {
    PENDING: 'warning',
    APPROVED: 'success',
    REJECTED: 'default',
    UNDER_REVIEW: 'info'
  }
  return colors[status] || 'default'
}

const formatDate = (dateString) => {
  return new Date(dateString).toLocaleString('zh-TW')
}

// Appeal formatting functions
const formatAppealType = (type) => {
  const types = {
    MESSAGE: '讯息',
    PROFILE: '个人档案',
    PHOTO: '照片'
  }
  return types[type] || type
}

const formatAppealStatus = (status) => {
  const statuses = {
    PENDING: '待处理',
    APPROVED: '已批准',
    REJECTED: '已拒绝'
  }
  return statuses[status] || status
}

const getAppealTypeColor = (type) => {
  const colors = {
    MESSAGE: 'info',
    PROFILE: 'warning',
    PHOTO: 'success'
  }
  return colors[type] || 'default'
}

const getAppealStatusColor = (status) => {
  const colors = {
    PENDING: 'warning',
    APPROVED: 'success',
    REJECTED: 'error'
  }
  return colors[status] || 'default'
}

// 登出
const handleLogout = () => {
  userStore.logout()
  router.push('/admin/login')
}

// Watch tab changes to load data
const handleTabChange = (value) => {
  if (value === 'moderation') {
    loadModerationStats()
    loadSensitiveWords()
  } else if (value === 'appeals') {
    // 统计一并刷新，让分页徽章的待处理数量保持准确
    loadModerationStats()
    loadAppeals()
  } else if (value === 'users') {
    loadUsers()
  } else if (value === 'photo-moderation') {
    loadPhotoStats()
    loadPendingPhotos()
  }
}

onMounted(() => {
  loadStats()
  loadReports()
  // 申诉分页徽章需要 pending_appeals，进入后台即载入
  loadModerationStats()
})
</script>

<style scoped>
.admin-dashboard {
  min-height: 100vh;
  background-color: var(--color-background-light);
}

.admin-header {
  background: white;
  padding: 20px 40px;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.08);
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.admin-header h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 16px;
}

.admin-email {
  color: var(--color-text-muted);
  font-size: 14px;
}

.admin-content {
  padding: 40px;
  max-width: 1400px;
  margin: 0 auto;
}

.stats-section {
  margin-bottom: 40px;
}

.stats-section h2 {
  margin-bottom: 24px;
  font-size: 20px;
  font-weight: 600;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 20px;
}

.stat-card {
  background: white;
  border-radius: 16px;
  padding: 24px;
  display: flex;
  align-items: center;
  gap: 16px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  border: 1px solid rgba(0, 0, 0, 0.05);
  transition:
    transform 0.2s,
    box-shadow 0.2s;
}

.stat-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.stat-icon {
  width: 56px;
  height: 56px;
  border-radius: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #e8f4fd 0%, #d4e9f7 100%);
  color: #3498db;
}

/* 预设卡片图示颜色 */
.stat-card .stat-icon {
  background: linear-gradient(135deg, #e8f4fd 0%, #d4e9f7 100%);
  color: #3498db;
}

/* 警告状态 */
.stat-card.warning .stat-icon {
  background: linear-gradient(135deg, #fef9e7 0%, #fdeaa8 100%);
  color: #f39c12;
}

/* 危险状态 */
.stat-card.danger .stat-icon {
  background: linear-gradient(135deg, #fdedec 0%, #f9d5d3 100%);
  color: var(--color-error-500);
}

.stat-info {
  flex: 1;
}

.stat-value {
  font-size: 32px;
  font-weight: 700;
  color: var(--color-text-dark);
}

.stat-label {
  font-size: 14px;
  color: var(--color-text-light);
  margin-top: 4px;
}

.reports-section h2 {
  margin-bottom: 24px;
  font-size: 20px;
  font-weight: 600;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}

.empty-state {
  text-align: center;
  padding: 60px 20px;
  color: var(--color-text-light);
}

.reports-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.report-item {
  background: white;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.report-header {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.report-body {
  margin-bottom: 16px;
}

.report-body p {
  margin: 8px 0;
  color: var(--color-text-primary);
}

.report-time {
  font-size: 12px;
  color: var(--color-text-light);
  margin-top: 8px;
}

.report-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

/* Tab styles */
.admin-tabs {
  background: white;
  padding: 0 40px;
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.tab-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  background: var(--color-primary-500, #e11d48);
  color: white;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
}

.tab-content {
  padding: 40px;
  max-width: 1400px;
  margin: 0 auto;
}

/* Moderation section styles */
.moderation-stats {
  margin-bottom: 40px;
}

.moderation-stats h2 {
  margin-bottom: 24px;
  font-size: 20px;
  font-weight: 600;
}

.sensitive-words-section,
.appeals-section {
  margin-top: 40px;
}

.sensitive-words-section h2,
.appeals-section h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

.filter-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 20px;
}

.appeals-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.appeal-item {
  background: white;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.appeal-header {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.appeal-body {
  margin-bottom: 16px;
}

.appeal-body p {
  margin: 8px 0;
  color: var(--color-text-primary);
}

.appeal-time {
  font-size: 12px;
  color: var(--color-text-light);
  margin-top: 8px;
}

.appeal-photo {
  margin: 8px 0;
}

.appeal-photo img {
  max-width: 200px;
  max-height: 200px;
  border-radius: 8px;
  border: 1px solid var(--color-border, #eee);
  object-fit: cover;
}

.appeal-photo-missing {
  padding: 12px;
  background: rgba(0, 0, 0, 0.04);
  border-radius: 8px;
  color: var(--color-text-light);
  font-size: 13px;
}

.appeal-actions {
  margin-top: 12px;
}

.action-buttons {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.admin-response {
  background: var(--color-background-light);
  padding: 12px;
  border-radius: 8px;
  margin-top: 12px;
}

.admin-response p {
  margin: 4px 0;
  color: var(--color-text-muted);
}

.response-time {
  font-size: 12px;
  color: var(--color-text-light);
}

/* User management styles */
.users-stats-section,
.users-management-section {
  margin-bottom: 40px;
}

.users-stats-section h2,
.users-management-section h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

/* Photo moderation styles */
.photo-stats-section,
.pending-photos-section {
  margin-bottom: 40px;
}

.photo-stats-section h2,
.pending-photos-section h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

.photos-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 20px;
}

.photo-card {
  background: white;
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
  transition:
    transform 0.2s,
    box-shadow 0.2s;
}

.photo-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
}

.photo-image {
  width: 100%;
  height: 200px;
  overflow: hidden;
  cursor: pointer;
  background-color: var(--color-background-light);
}

.photo-image img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.2s;
}

.photo-image:hover img {
  transform: scale(1.05);
}

.photo-info {
  padding: 12px 16px;
  border-bottom: 1px solid var(--color-border-light);
}

.photo-info p {
  margin: 4px 0;
}

.photo-name {
  font-size: 14px;
  color: var(--color-text-dark);
}

.photo-email {
  font-size: 12px;
  color: var(--color-text-light);
}

.photo-time {
  font-size: 11px;
  color: var(--color-text-light);
}

.photo-actions {
  padding: 12px 16px;
  display: flex;
  gap: 8px;
  justify-content: center;
}

.photo-detail {
  text-align: center;
}

.detail-info {
  text-align: left;
  margin-top: 16px;
  padding: 16px;
  background: var(--color-background-light);
  border-radius: 8px;
}

.detail-info p {
  margin: 8px 0;
  color: var(--color-text-muted);
}
</style>
