<template>
  <div class="page-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>题库管理</span>
          <div>
            <el-button type="primary" :icon="Plus" @click="$router.push('/question/create')">新建题目</el-button>
            <el-button type="success" :icon="MagicStick" @click="aiDialogVisible = true">AI 出题</el-button>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <el-form :inline="true" :model="search">
          <el-form-item label="题型">
            <el-select v-model="search.question_type" placeholder="全部" clearable style="width: 120px">
              <el-option label="单选题" value="single_choice" />
              <el-option label="多选题" value="multiple_choice" />
              <el-option label="判断题" value="true_false" />
              <el-option label="填空题" value="fill_blank" />
              <el-option label="简答题" value="short_answer" />
              <el-option label="论述题" value="essay" />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="search.status" placeholder="全部" clearable style="width: 120px">
              <el-option label="草稿" value="draft" />
              <el-option label="待审核" value="pending_review" />
              <el-option label="已发布" value="published" />
            </el-select>
          </el-form-item>
          <el-form-item label="关键词">
            <el-input v-model="search.keyword" placeholder="搜索题干" clearable style="width: 200px" @keyup.enter="loadData" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :icon="Search" @click="loadData">查询</el-button>
            <el-button :icon="Refresh" @click="resetSearch">重置</el-button>
          </el-form-item>
        </el-form>
      </div>

      <el-table v-loading="loading" :data="tableData" stripe>
        <el-table-column prop="stem" label="题干" min-width="300" show-overflow-tooltip />
        <el-table-column prop="question_type" label="题型" width="100">
          <template #default="{ row }">
            <el-tag>{{ typeMap[row.question_type] || row.question_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="difficulty" label="难度" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden">
          <template #default="{ row }">
            <el-rate v-model="row.difficulty" disabled :max="3" />
          </template>
        </el-table-column>
        <el-table-column prop="score" label="分值" width="70" class-name="mobile-hidden" label-class-name="mobile-hidden" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)">{{ statusMap[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden">
          <template #default="{ row }">
            <el-tag :type="row.source === 'ai' ? 'success' : 'info'" size="small">
              {{ row.source === 'ai' ? 'AI' : '人工' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="$router.push(`/question/edit/${row.id}`)">编辑</el-button>
            <el-button v-if="row.status === 'draft'" size="small" type="warning" @click="handleSubmitReview(row)">提交审核</el-button>
            <el-button v-if="row.status === 'pending_review'" size="small" type="success" @click="handleApprove(row)">通过</el-button>
            <el-button v-if="row.status === 'pending_review'" size="small" type="danger" @click="handleReject(row)">驳回</el-button>
            <el-button v-if="row.status !== 'published'" size="small" type="primary" @click="handlePublish(row)">发布</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-bar">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.page_size"
          :total="pagination.total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          @size-change="loadData"
          @current-change="loadData"
        />
      </div>
    </el-card>

    <!-- AI 出题对话框 -->
    <el-dialog v-model="aiDialogVisible" title="AI 智能出题" width="600px">
      <el-form :model="aiForm" label-width="100px">
        <el-form-item label="题型">
          <el-select v-model="aiForm.question_type" style="width: 100%">
            <el-option label="单选题" value="single_choice" />
            <el-option label="多选题" value="multiple_choice" />
            <el-option label="判断题" value="true_false" />
            <el-option label="填空题" value="fill_blank" />
            <el-option label="简答题" value="short_answer" />
          </el-select>
        </el-form-item>
        <el-form-item label="知识点">
          <el-input v-model="aiForm.knowledge_points" type="textarea" :rows="2" placeholder="请输入知识点，逗号分隔" />
        </el-form-item>
        <el-form-item label="难度">
          <el-slider v-model="aiForm.difficulty" :min="0" :max="1" :step="0.1" show-input />
        </el-form-item>
        <el-form-item label="数量">
          <el-input-number v-model="aiForm.count" :min="1" :max="20" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="aiDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="aiLoading" @click="handleAiGenerate">开始生成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { Plus, Search, Refresh, MagicStick } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listQuestions, submitReview, approveQuestion, rejectQuestion, aiGenerateQuestions } from '@/api'

const loading = ref(false)
const tableData = ref([])
const aiDialogVisible = ref(false)
const aiLoading = ref(false)

const typeMap = {
  single_choice: '单选题',
  multiple_choice: '多选题',
  true_false: '判断题',
  fill_blank: '填空题',
  ordering: '排序题',
  scenario_choice: '情境选择题',
  short_answer: '简答题',
  essay: '论述题',
}

const statusMap = {
  draft: '草稿',
  pending_review: '待审核',
  published: '已发布',
  changes_requested: '需修改',
}

function statusType(status) {
  const map = { draft: 'info', pending_review: 'warning', published: 'success', changes_requested: 'danger' }
  return map[status] || 'info'
}

const search = reactive({
  question_type: '',
  status: '',
  keyword: '',
})

const pagination = reactive({
  page: 1,
  page_size: 10,
  total: 0,
})

const aiForm = reactive({
  question_type: 'single_choice',
  knowledge_points: '',
  difficulty: 0.5,
  count: 5,
})

async function loadData() {
  loading.value = true
  try {
    const res = await listQuestions({
      page: pagination.page,
      page_size: pagination.page_size,
      question_type: search.question_type || undefined,
      status: search.status || undefined,
      keyword: search.keyword || undefined,
    })
    tableData.value = res.data.items || []
    pagination.total = res.data.total || 0
  } catch (e) {
    tableData.value = []
  } finally {
    loading.value = false
  }
}

function resetSearch() {
  search.question_type = ''
  search.status = ''
  search.keyword = ''
  pagination.page = 1
  loadData()
}

async function handleSubmitReview(row) {
  await ElMessageBox.confirm('确定提交审核？', '提示')
  await submitReview(row.id)
  ElMessage.success('已提交审核')
  loadData()
}

async function handleApprove(row) {
  await ElMessageBox.confirm('确定审核通过？', '提示')
  await approveQuestion(row.id, { decision: 'approved', comment: '审核通过' })
  ElMessage.success('已审核通过')
  loadData()
}

async function handleReject(row) {
  const { value } = await ElMessageBox.prompt('请输入驳回原因', '驳回', {
    inputType: 'textarea',
  })
  await rejectQuestion(row.id, { decision: 'rejected', comment: value })
  ElMessage.success('已驳回')
  loadData()
}

async function handlePublish(row) {
  await ElMessageBox.confirm('确定发布此题目？', '提示')
  const { publishQuestion } = await import('@/api')
  await publishQuestion(row.id)
  ElMessage.success('已发布')
  loadData()
}

async function handleAiGenerate() {
  aiLoading.value = true
  try {
    await aiGenerateQuestions({
      question_type: aiForm.question_type,
      knowledge_point_ids: [],
      difficulty_min: Math.max(0, aiForm.difficulty - 0.1),
      difficulty_max: Math.min(1, aiForm.difficulty + 0.1),
      count: aiForm.count,
    })
    ElMessage.success('AI 出题任务已提交')
    aiDialogVisible.value = false
    loadData()
  } catch (e) {
    // 错误已处理
  } finally {
    aiLoading.value = false
  }
}

onMounted(() => {
  loadData()
})
</script>
