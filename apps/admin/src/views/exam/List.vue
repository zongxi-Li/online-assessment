<template>
  <div class="page-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>考试管理</span>
          <el-button type="primary" :icon="Plus" @click="dialogVisible = true">新建考试</el-button>
        </div>
      </template>

      <el-table v-loading="loading" :data="tableData" stripe>
        <el-table-column prop="name" label="考试名称" min-width="200" />
        <el-table-column prop="exam_type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag>{{ typeMap[row.exam_type] || row.exam_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)">{{ statusMap[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration_minutes" label="时长(分)" width="100" />
        <el-table-column prop="max_attempts" label="最大次数" width="100" />
        <el-table-column prop="submitted_count" label="已提交" width="80" />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status === 'draft'" size="small" type="success" @click="handlePublish(row)">发布</el-button>
            <el-button size="small" @click="handleView(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-bar">
        <el-pagination
          v-model:current-page="pagination.page"
          :total="pagination.total"
          :page-size="pagination.page_size"
          layout="total, prev, pager, next"
          @current-change="loadData"
        />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" title="新建考试" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="考试名称">
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="试卷ID">
          <el-input v-model="form.paper_id" placeholder="请输入试卷ID" />
        </el-form-item>
        <el-form-item label="考试类型">
          <el-select v-model="form.exam_type">
            <el-option label="正式考试" value="formal" />
            <el-option label="练习" value="practice" />
            <el-option label="模拟" value="mock" />
          </el-select>
        </el-form-item>
        <el-form-item label="时长(分钟)">
          <el-input-number v-model="form.duration_minutes" :min="1" />
        </el-form-item>
        <el-form-item label="最大次数">
          <el-input-number v-model="form.max_attempts" :min="1" />
        </el-form-item>
        <el-form-item label="及格分">
          <el-input-number v-model="form.passing_score" :min="0" />
        </el-form-item>
        <el-form-item label="开始时间">
          <el-date-picker v-model="form.start_time" type="datetime" placeholder="选择开始时间" />
        </el-form-item>
        <el-form-item label="结束时间">
          <el-date-picker v-model="form.end_time" type="datetime" placeholder="选择结束时间" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { listExams, createExam, publishExam } from '@/api'

const loading = ref(false)
const saving = ref(false)
const tableData = ref([])
const dialogVisible = ref(false)

const pagination = reactive({ page: 1, page_size: 10, total: 0 })

const typeMap = { formal: '正式', practice: '练习', mock: '模拟' }
const statusMap = { draft: '草稿', published: '已发布', in_progress: '进行中', completed: '已结束' }

function statusType(s) {
  return { draft: 'info', published: 'success', in_progress: 'warning', completed: 'danger' }[s] || 'info'
}

const form = reactive({
  name: '',
  paper_id: '',
  exam_type: 'formal',
  duration_minutes: 120,
  max_attempts: 1,
  passing_score: 60,
  start_time: null,
  end_time: null,
})

async function loadData() {
  loading.value = true
  try {
    const res = await listExams({ page: pagination.page, page_size: pagination.page_size })
    tableData.value = res.data.items || []
    pagination.total = res.data.total || 0
  } catch (e) {
    tableData.value = []
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  saving.value = true
  try {
    await createExam(form)
    ElMessage.success('创建成功')
    dialogVisible.value = false
    loadData()
  } catch (e) {
    // 错误已处理
  } finally {
    saving.value = false
  }
}

async function handlePublish(row) {
  try {
    await publishExam(row.id)
    ElMessage.success('已发布')
    loadData()
  } catch (e) {
    // 错误已处理
  }
}

function handleView(row) {
  ElMessage.info('考试详情功能开发中')
}

onMounted(() => {
  loadData()
})
</script>
