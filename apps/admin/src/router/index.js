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
        path: 'question',
        name: 'QuestionList',
        component: () => import('@/views/question/List.vue'),
        meta: { title: '题库管理', icon: 'Document' },
      },
      {
        path: 'question/create',
        name: 'QuestionCreate',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '创建题目', hidden: true },
      },
      {
        path: 'question/edit/:id',
        name: 'QuestionEdit',
        component: () => import('@/views/question/Edit.vue'),
        meta: { title: '编辑题目', hidden: true },
      },
      {
        path: 'paper',
        name: 'PaperList',
        component: () => import('@/views/paper/List.vue'),
        meta: { title: '试卷管理', icon: 'Files' },
      },
      {
        path: 'exam',
        name: 'ExamList',
        component: () => import('@/views/exam/List.vue'),
        meta: { title: '考试管理', icon: 'Calendar' },
      },
      {
        path: 'learning',
        name: 'LearningAnalysis',
        component: () => import('@/views/learning/Index.vue'),
        meta: { title: '学习分析', icon: 'TrendCharts' },
      },
      {
        path: 'system',
        name: 'System',
        component: () => import('@/views/system/Index.vue'),
        meta: { title: '系统管理', icon: 'Setting' },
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

// 路由守卫
router.beforeEach((to, from, next) => {
  const userStore = useUserStore()
  if (to.meta.public) {
    if (userStore.isLoggedIn && to.name === 'Login') {
      next('/dashboard')
    } else {
      next()
    }
  } else {
    if (!userStore.isLoggedIn) {
      next('/login')
    } else {
      next()
    }
  }
})

export default router
