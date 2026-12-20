import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useProfileStore } from '@/stores/profile'
import { refreshAuthToken } from '@/api/client'
import { discreteMessage } from '@/utils/discreteApi'
import Home from '@/views/Home.vue'
import Login from '@/views/Login.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: Home,
      meta: { requiresAuth: false }
    },
    {
      path: '/login',
      name: 'login',
      component: Login,
      meta: { requiresAuth: false }
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/views/Register.vue'),
      meta: { requiresAuth: false }
    },
    {
      path: '/forgot-password',
      name: 'forgot-password',
      component: () => import('@/views/ForgotPassword.vue'),
      meta: { requiresAuth: false }
    },
    {
      path: '/reset-password',
      name: 'reset-password',
      component: () => import('@/views/ResetPassword.vue'),
      meta: { requiresAuth: false }
    },
    {
      path: '/verify-email',
      name: 'verify-email',
      component: () => import('@/views/VerifyEmail.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/profile',
      name: 'profile',
      component: () => import('@/views/Profile.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('@/views/Settings.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/notifications',
      name: 'notifications',
      component: () => import('@/views/Notifications.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/my-reports',
      name: 'my-reports',
      component: () => import('@/views/MyReports.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/discovery',
      name: 'discovery',
      component: () => import('@/views/Discovery.vue'),
      meta: { requiresAuth: true, requiresCompleteProfile: true }
    },
    {
      path: '/likes-you',
      name: 'likes-you',
      component: () => import('@/views/LikesYou.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/matches',
      name: 'matches',
      component: () => import('@/views/Matches.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/blocked',
      name: 'blocked',
      component: () => import('@/views/Blocked.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/messages',
      name: 'messages',
      component: () => import('@/views/ChatList.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/messages/:matchId',
      name: 'chat',
      component: () => import('@/views/Chat.vue'),
      meta: { requiresAuth: true }
    },
    {
      path: '/admin/login',
      name: 'admin-login',
      component: () => import('@/views/admin/AdminLogin.vue'),
      meta: { requiresAuth: false, requiresAdmin: false }
    },
    {
      path: '/admin',
      name: 'admin-dashboard',
      component: () => import('@/views/admin/AdminDashboard.vue'),
      meta: { requiresAuth: true, requiresAdmin: true }
    }
  ]
})

// 路由守卫：检查认证状态、Profile 完整性和管理员权限
router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()

  // 曾登入过（localStorage 留有 access token）但已过期 → 先以 refresh cookie 静默续期。
  // 不限 requiresAuth 路由：首页等公开页重整时也要恢复登入状态，否则会看起来像被登出
  if (!userStore.isAuthenticated && localStorage.getItem('access_token')) {
    try {
      // 成功时 'token-refreshed' 事件会同步更新 Pinia Store
      await refreshAuthToken()
    } catch (error) {
      // 只有后端明确拒绝（401：refresh cookie 过期、失效或未带上）才清除残留 token。
      // 网路错误或 5xx（例如电脑唤醒瞬间、后端重启中）保留 token，下次导航再试，
      // 否则一次瞬断就会永久登出，即使 refresh cookie 还有效
      if (error.response?.status === 401) {
        userStore.clearTokens()
      }
    }
  }

  // 检查是否需要认证
  if (to.meta.requiresAuth && !userStore.isAuthenticated) {
    // 需要认证但未登入，导向登入页
    next('/login')
    return
  }

  // 检查是否需要 Email 验证（已登入但未验证）
  if (
    to.meta.requiresAuth &&
    userStore.isAuthenticated &&
    !userStore.user?.email_verified &&
    to.path !== '/verify-email'
  ) {
    // 已登入但未验证 Email，导向验证页面
    next('/verify-email')
    return
  }

  // 检查是否需要完整 Profile
  if (to.meta.requiresCompleteProfile && userStore.isAuthenticated) {
    const profileStore = useProfileStore()

    // 确保 Profile 数据已载入
    if (!profileStore.hasProfile) {
      try {
        await profileStore.fetchProfile()
      } catch (error) {
        console.warn('Failed to fetch profile for route guard:', error)
      }
    }

    // 检查 Profile 是否完整
    if (!profileStore.isProfileComplete) {
      discreteMessage.warning('请先完成个人档案设定（需要至少一张照片）', {
        duration: 4000,
        closable: true
      })
      next('/profile')
      return
    }
  }

  // 检查是否需要管理员权限
  if (to.meta.requiresAdmin && !userStore.isAdmin) {
    // 需要管理员权限但不是管理员，导向管理员登入页
    next('/admin/login')
    return
  }

  // 已登入但访问登入/注册页，导向首页
  if ((to.path === '/login' || to.path === '/register') && userStore.isAuthenticated) {
    next('/')
    return
  }

  // 已是管理员但访问管理员登入页，导向管理后台
  if (to.path === '/admin/login' && userStore.isAdmin) {
    next('/admin')
    return
  }

  next()
})

export default router
