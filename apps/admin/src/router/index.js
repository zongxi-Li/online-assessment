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
        path: 'organization',
        name: 'Organization',
        component: () => import('@/views/organization/Index.vue'),
        meta: { title: '组织人员', icon: 'OfficeBuilding', permission: 'workshop.manage' },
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
        component: () => import('@/views/generation/Index.vue'),
        meta: { title: 'AI 出题', icon: 'MagicStick', permission: 'question.generate' },
      },
      {
        path: 'question',
        name: 'QuestionList',
        component: () => import('@/views/question/List.vue'),
        meta: { title: '题库', icon: 'Document', permissions: ['question.create', 'question.edit', 'question.submit', 'question.review', 'question.publish', 'question.disable', 'question.generate'] },
      },
      {
        path: 'question/create',
        name: 'QuestionCreate',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '创建题目', hidden: true, permission: 'question.create' },
      },
      {
        path: 'question/edit/:id',
        name: 'QuestionEdit',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '编辑题目', hidden: true, permission: 'question.edit' },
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
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard',
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()
  if (to.meta.public) {
    if (userStore.isLoggedIn && to.name === 'Login') {
      next('/dashboard')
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
  if (!userStore.isManagementRole) {
    userStore.logout()
    next({ path: '/login', query: { reason: 'worker' } })
    return
  }
  if (!userStore.canAccess(to.meta)) {
    next('/dashboard')
    return
  }
  next()
})

export default router
