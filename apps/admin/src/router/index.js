import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true },
  },
  {
    path: '/invitation-register',
    name: 'InvitationRegister',
    component: () => import('@/views/InvitationRegister.vue'),
    meta: { public: true },
  },
  {
    path: '/change-password',
    name: 'ChangePassword',
    component: () => import('@/views/ChangePassword.vue'),
    meta: { title: '修改密码' },
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/Index.vue'),
        meta: { title: '工作台', icon: 'Odometer' },
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/Profile.vue'),
        meta: { title: '个人信息', hidden: true, roles: ['ADMIN', 'WORKSHOP_MANAGER'] },
      },
      {
        path: 'organization',
        name: 'Organization',
        component: () => import('@/views/organization/Index.vue'),
        meta: { title: '组织人员', icon: 'OfficeBuilding', permission: 'workshop.manage' },
      },
      {
        path: 'invitations',
        name: 'Invitations',
        component: () => import('@/views/invitation/Index.vue'),
        meta: { title: '邀请管理', icon: 'Key', roles: ['ADMIN', 'WORKSHOP_MANAGER'] },
      },
      {
        path: 'training',
        name: 'TrainingDocuments',
        component: () => import('@/views/training/Index.vue'),
        meta: { title: '培训资料', icon: 'FolderOpened', permissions: ['content.create', 'content.parse'] },
      },
      {
        path: 'generation',
        name: 'QuestionGeneration',
        component: () => import('@/views/generation/TaskEntry.vue'),
        meta: { title: 'AI 出题', icon: 'MagicStick', permission: 'question.generate' },
      },
      {
        path: 'generation-review',
        name: 'GenerationReviewWorkbench',
        component: () => import('@/views/generation/ReviewWorkbench.vue'),
        meta: { title: 'V2 审核工作台', icon: 'Finished', permission: 'question.generate' },
      },
      {
        path: 'question',
        name: 'QuestionList',
        component: () => import('@/views/question/List.vue'),
        meta: { title: '题库', icon: 'Document', roles: ['ADMIN'] },
      },
      {
        path: 'question/create',
        name: 'QuestionCreate',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '创建题目', hidden: true, roles: ['ADMIN'], permission: 'question.create' },
      },
      {
        path: 'question/edit/:id',
        name: 'QuestionEdit',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '编辑题目', hidden: true, roles: ['ADMIN'], permission: 'question.edit' },
      },
      {
        path: 'paper-versions',
        name: 'PaperVersionList',
        component: () => import('@/views/paperVersion/List.vue'),
        meta: { title: '试卷管理', icon: 'Files', permissions: ['paper.create', 'paper.publish'] },
      },
      {
        path: 'paper-versions/:id/edit',
        name: 'PaperVersionEditor',
        component: () => import('@/views/paperVersion/Editor.vue'),
        meta: { title: '题目编辑器', hidden: true, permissions: ['paper.create', 'paper.publish'] },
      },
      {
        path: 'exam-tasks',
        name: 'ExamTaskList',
        component: () => import('@/views/examTask/List.vue'),
        meta: { title: '考试下发', icon: 'Calendar', permissions: ['exam.create', 'exam.publish'] },
      },
      {
        path: 'statistics',
        name: 'Statistics',
        component: () => import('@/views/statistics/Index.vue'),
        meta: { title: '成绩统计', icon: 'TrendCharts', permission: 'result.read' },
      },
      {
        path: 'system',
        name: 'System',
        component: () => import('@/views/system/Index.vue'),
        meta: { title: '系统管理', icon: 'Setting', roles: ['ADMIN'] },
      },
    ],
  },
  {
    path: '/worker',
    component: () => import('@/layouts/WorkerLayout.vue'),
    redirect: '/worker/exams',
    meta: { roles: ['WORKER'] },
    children: [
      {
        path: 'exams',
        name: 'WorkerExams',
        component: () => import('@/views/worker/ExamList.vue'),
        meta: { title: '我的考试', roles: ['WORKER'], permission: 'exam.participate' },
      },
      {
        path: 'profile',
        name: 'WorkerProfile',
        component: () => import('@/views/Profile.vue'),
        meta: { title: '个人信息', roles: ['WORKER'], hidden: true },
      },
      {
        path: 'exams/:id',
        name: 'WorkerExamAnswer',
        component: () => import('@/views/worker/ExamAnswer.vue'),
        meta: { title: '在线答题', roles: ['WORKER'], permission: 'exam.participate' },
      },
      {
        path: 'results/:attemptId',
        name: 'WorkerExamResult',
        component: () => import('@/views/worker/ExamResult.vue'),
        meta: { title: '考试结果', roles: ['WORKER'], permission: 'exam.result.read' },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard',
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

const CHUNK_RELOAD_KEY = 'admin-route-chunk-reload'

function isStaleChunkError(error) {
  const message = String(error?.message || error || '')
  return /dynamically imported module|failed to fetch dynamically imported module|loading chunk|module script failed|importing a module script|chunk load failed|css chunk load failed/i.test(message)
}

router.onError((error, to) => {
  if (!isStaleChunkError(error)) return
  const target = to?.fullPath || window.location.pathname + window.location.search
  if (sessionStorage.getItem(CHUNK_RELOAD_KEY) === target) return
  sessionStorage.setItem(CHUNK_RELOAD_KEY, target)
  window.location.assign(target)
})

router.afterEach(() => {
  sessionStorage.removeItem(CHUNK_RELOAD_KEY)
})

router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()
  if (to.meta.public) {
    if (userStore.isLoggedIn && ['Login', 'InvitationRegister'].includes(to.name)) {
      next(userStore.mustChangePassword ? '/change-password' : userStore.normalizedRole === 'WORKER' ? '/worker/exams' : '/dashboard')
    } else {
      next()
    }
    return
  }

  if (!userStore.isLoggedIn) {
    next('/login')
    return
  }
  if (!userStore.profileLoaded) {
    try { await userStore.fetchUserInfo() } catch { userStore.logout(); next('/login'); return }
  }
  if (userStore.mustChangePassword && to.name !== 'ChangePassword') {
    next('/change-password')
    return
  }
  const workerRoute = to.path.startsWith('/worker')
  if (userStore.normalizedRole === 'WORKER' && !workerRoute) { next('/worker/exams'); return }
  if (userStore.isManagementRole && workerRoute) { next('/dashboard'); return }
  if (!userStore.canAccess(to.meta)) {
    next(userStore.normalizedRole === 'WORKER' ? '/worker/exams' : '/dashboard')
    return
  }
  next()
})

export default router
