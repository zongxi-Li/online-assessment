<template>
  <div class="page-container">
    <el-row :gutter="20" class="stat-cards">
      <el-col :xs="24" :sm="12" :md="6" v-for="card in statCards" :key="card.title">
        <el-card shadow="hover">
          <div class="stat-card">
            <el-icon :size="40" :color="card.color">
              <component :is="card.icon" />
            </el-icon>
            <div class="stat-info">
              <div class="stat-value">{{ card.value }}</div>
              <div class="stat-title">{{ card.title }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="20" style="margin-top: 20px">
      <el-col :xs="24" :lg="16">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>近 7 天出题与考试趋势</span>
            </div>
          </template>
          <v-chart class="chart" :option="trendOption" autoresize />
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>题目类型分布</span>
            </div>
          </template>
          <v-chart class="chart" :option="pieOption" autoresize />
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="20" style="margin-top: 20px">
      <el-col :xs="24" :md="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>待办事项</span>
            </div>
          </template>
          <div v-for="todo in todos" :key="todo.title" class="todo-item">
            <el-tag :type="todo.type">{{ todo.count }}</el-tag>
            <div style="margin-left: 12px">
              <div style="font-weight: 500">{{ todo.title }}</div>
              <div style="font-size: 13px; color: #909399">{{ todo.desc }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :md="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>最近活动</span>
            </div>
          </template>
          <el-timeline>
            <el-timeline-item
              v-for="(activity, index) in activities"
              :key="index"
              :timestamp="activity.time"
              :type="activity.type"
            >
              {{ activity.content }}
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart, PieChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { getDashboard } from '@/api'

use([CanvasRenderer, LineChart, PieChart, GridComponent, TooltipComponent, LegendComponent])

const statCards = ref([
  { title: '题目总数', value: 0, icon: 'Document', color: '#409EFF' },
  { title: '试卷总数', value: 0, icon: 'Files', color: '#67C23A' },
  { title: '进行中考试', value: 0, icon: 'Calendar', color: '#E6A23C' },
  { title: '今日活跃用户', value: 0, icon: 'User', color: '#F56C6C' },
])

const todos = ref([
  { title: '待审核题目', desc: '需要人工审核', count: 0, type: 'warning' },
  { title: '待复核阅卷', desc: 'AI 阅卷待人工复核', count: 0, type: 'danger' },
  { title: '待发布考试', desc: '草稿状态考试', count: 0, type: 'info' },
])

const activities = ref([
  { content: '系统初始化完成', time: '刚刚', type: 'primary' },
  { content: '管理员登录', time: '1 分钟前', type: 'success' },
])

const trendOption = ref({
  tooltip: { trigger: 'axis' },
  legend: { data: ['新增题目', '考试次数'] },
  xAxis: {
    type: 'category',
    data: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'],
  },
  yAxis: { type: 'value' },
  series: [
    { name: '新增题目', type: 'line', smooth: true, data: [5, 12, 8, 15, 10, 6, 3] },
    { name: '考试次数', type: 'line', smooth: true, data: [2, 5, 3, 8, 6, 4, 1] },
  ],
})

const pieOption = ref({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0 },
  series: [
    {
      type: 'pie',
      radius: ['40%', '70%'],
      data: [
        { value: 40, name: '单选题' },
        { value: 20, name: '多选题' },
        { value: 15, name: '判断题' },
        { value: 15, name: '填空题' },
        { value: 10, name: '主观题' },
      ],
    },
  ],
})

onMounted(async () => {
  try {
    const res = await getDashboard()
    const d = res.data
    statCards.value[0].value = d.question_count || 0
    statCards.value[1].value = d.paper_count || 0
    statCards.value[2].value = d.active_exam_count || 0
    statCards.value[3].value = d.today_active_users || 0
    if (d.pending_review_count) todos.value[0].count = d.pending_review_count
    if (d.pending_grading_count) todos.value[1].count = d.pending_grading_count
  } catch (e) {
    // 演示模式 - 使用默认数据
    statCards.value[0].value = 156
    statCards.value[1].value = 23
    statCards.value[2].value = 5
    statCards.value[3].value = 48
    todos.value[0].count = 8
    todos.value[1].count = 3
    todos.value[2].count = 2
  }
})
</script>

<style scoped>
.stat-cards {
  margin-bottom: 0;
}
.stat-card {
  display: flex;
  align-items: center;
  gap: 16px;
}
.stat-info {
  flex: 1;
}
.stat-value {
  font-size: 28px;
  font-weight: bold;
  color: #303133;
}
.stat-title {
  font-size: 14px;
  color: #909399;
  margin-top: 4px;
}
.chart {
  height: 320px;
}
.todo-item {
  display: flex;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid #ebeef5;
}
.todo-item:last-child {
  border-bottom: none;
}

@media (max-width: 768px) {
  .stat-cards {
    row-gap: 12px;
  }

  .stat-card {
    gap: 12px;
  }

  .stat-value {
    font-size: 24px;
  }

  .chart {
    height: 260px;
  }
}
</style>
