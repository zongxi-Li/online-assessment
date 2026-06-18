<template>
  <div class="page-container">
    <el-row :gutter="20">
      <el-col :xs="24" :md="12">
        <el-card>
          <template #header><span>错题统计</span></template>
          <v-chart class="chart" :option="wrongOption" autoresize />
        </el-card>
      </el-col>
      <el-col :xs="24" :md="12">
        <el-card>
          <template #header><span>知识点掌握度</span></template>
          <v-chart class="chart" :option="radarOption" autoresize />
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top: 20px">
      <template #header><span>学习报告列表</span></template>
      <el-table v-loading="loading" :data="reports" stripe>
        <el-table-column prop="title" label="报告名称" min-width="200" />
        <el-table-column prop="period_start" label="开始日期" width="120" />
        <el-table-column prop="period_end" label="结束日期" width="120" />
        <el-table-column prop="total_questions" label="做题数" width="80" />
        <el-table-column prop="correct_rate" label="正确率" width="80">
          <template #default="{ row }">
            {{ (row.correct_rate * 100).toFixed(1) }}%
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default>
            <el-button size="small" @click="ElMessage.info('报告详情开发中')">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card style="margin-top: 20px">
      <template #header><span>推荐练习</span></template>
      <el-table v-loading="recLoading" :data="recommendations" stripe>
        <el-table-column prop="question_type" label="题型" width="100" />
        <el-table-column prop="stem" label="题干" min-width="300" show-overflow-tooltip />
        <el-table-column prop="difficulty" label="难度" width="80" />
        <el-table-column prop="reason" label="推荐原因" min-width="200" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart, RadarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, RadarComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { ElMessage } from 'element-plus'
import { getLearningReport, listRecommendations } from '@/api'

use([CanvasRenderer, BarChart, RadarChart, GridComponent, TooltipComponent, LegendComponent, RadarComponent])

const loading = ref(false)
const recLoading = ref(false)
const reports = ref([])
const recommendations = ref([])

const wrongOption = ref({
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: ['单选', '多选', '判断', '填空', '简答', '论述'] },
  yAxis: { type: 'value' },
  series: [{ type: 'bar', data: [12, 8, 5, 6, 3, 2], itemStyle: { color: '#F56C6C' } }],
})

const radarOption = ref({
  tooltip: {},
  radar: {
    indicator: [
      { name: '基础知识', max: 100 },
      { name: '应用能力', max: 100 },
      { name: '分析能力', max: 100 },
      { name: '综合评价', max: 100 },
      { name: '创新能力', max: 100 },
    ],
  },
  series: [{
    type: 'radar',
    data: [{ value: [85, 72, 68, 75, 60], name: '掌握度' }],
  }],
})

async function loadData() {
  loading.value = true
  try {
    const res = await getLearningReport()
    const report = res.data || {}
    reports.value = [{
      title: '个人学习报告',
      period_start: '-',
      period_end: '-',
      total_questions: report.total_practice || 0,
      correct_rate: report.practice_correct_rate || 0,
      summary: report.summary,
    }]
  } catch (e) {
    reports.value = []
  } finally {
    loading.value = false
  }

  recLoading.value = true
  try {
    const res = await listRecommendations({ page: 1, page_size: 10 })
    recommendations.value = res.data.items || res.data || []
  } catch (e) {
    recommendations.value = []
  } finally {
    recLoading.value = false
  }
}

onMounted(() => {
  loadData()
})
</script>

<style scoped>
.chart {
  height: 300px;
}

@media (max-width: 768px) {
  .chart {
    height: 260px;
  }
}
</style>
