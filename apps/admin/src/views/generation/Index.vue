<template>
  <div class="page-container generation-page">
    <div class="page-toolbar">
      <div>
        <h2>AI 出题配置</h2>
        <p>文本题从已解析资料生成，图片题从已发布图片题中抽取</p>
      </div>
    </div>

    <el-form :model="form" label-width="110px" class="generation-form">
      <el-form-item label="所属车间">
        <el-select v-model="form.workshop_id" @change="syncDocuments">
          <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="培训资料">
        <el-select v-model="form.document_ids" multiple filterable>
          <el-option v-for="item in availableDocuments" :key="item.id" :label="`${item.title} · ${item.file_version}`" :value="item.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="试卷名称">
        <el-input v-model="form.paper_name" />
      </el-form-item>
      <el-form-item label="题型配置">
        <el-table :data="form.question_types" border class="type-table">
          <el-table-column label="题型" min-width="180">
            <template #default="{ row }">
              <el-select v-model="row.question_type">
                <el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="数量" width="130">
            <template #default="{ row }">
              <el-input-number v-model="row.count" :min="1" :max="100" />
            </template>
          </el-table-column>
          <el-table-column label="每题分值" width="150">
            <template #default="{ row }">
              <el-input-number v-model="row.score" :min="0.5" :step="0.5" />
            </template>
          </el-table-column>
          <el-table-column label="难度" width="140">
            <template #default="{ row }">
              <el-select v-model="row.difficulty" :disabled="row.question_type === 'image_single_choice'">
                <el-option label="简单" value="easy" />
                <el-option label="中等" value="medium" />
                <el-option label="困难" value="hard" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column width="70">
            <template #default="{ $index }">
              <el-button :icon="Delete" circle text type="danger" @click="form.question_types.splice($index, 1)" />
            </template>
          </el-table-column>
        </el-table>
        <el-button class="add-type" :icon="Plus" @click="addType">添加题型</el-button>
      </el-form-item>
      <el-form-item label="合格分数">
        <el-input-number v-model="form.passing_score" :min="0" :max="totalScore" />
        <span class="total-score">试卷总分 {{ totalScore }}</span>
      </el-form-item>
      <el-form-item label="生成设置">
        <el-checkbox v-model="form.generate_explanation">生成解析</el-checkbox>
        <el-checkbox v-model="form.shuffle_questions">打乱题目</el-checkbox>
        <el-checkbox v-model="form.shuffle_options">打乱选项</el-checkbox>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" size="large" :loading="generating" :disabled="!canGenerate" @click="generate">
          <el-icon><MagicStick /></el-icon>
          <span>生成草稿试卷</span>
        </el-button>
      </el-form-item>
    </el-form>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Delete, MagicStick, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { generateFromDocuments, listTrainingDocuments, listWorkshops } from '@/api'

const router = useRouter()
const workshops = ref([])
const documents = ref([])
const generating = ref(false)

const typeOptions = [
  { label: '单项选择题', value: 'single_choice' },
  { label: '图片单选题', value: 'image_single_choice' },
  { label: '多项选择题', value: 'multiple_choice' },
  { label: '判断题', value: 'true_false' },
  { label: '填空题', value: 'fill_blank' },
  { label: '排序题', value: 'ordering' },
  { label: '情境选择题', value: 'scenario_choice' },
]

const form = reactive({
  workshop_id: '',
  document_ids: [],
  paper_name: '',
  question_types: [
    { question_type: 'single_choice', count: 5, score: 4, difficulty: 'medium' },
    { question_type: 'true_false', count: 5, score: 2, difficulty: 'easy' },
  ],
  passing_score: 18,
  generate_explanation: true,
  shuffle_questions: false,
  shuffle_options: false,
})

const availableDocuments = computed(() => documents.value.filter(item => item.workshop_id === form.workshop_id && item.status === 'PARSED'))
const totalScore = computed(() => form.question_types.reduce((sum, item) => sum + item.count * item.score, 0))
const canGenerate = computed(() => form.workshop_id && form.document_ids.length && form.paper_name && form.question_types.length && form.passing_score <= totalScore.value)

function syncDocuments() {
  form.document_ids = form.document_ids.filter(id => availableDocuments.value.some(item => item.id === id))
}

function addType() {
  form.question_types.push({ question_type: 'single_choice', count: 1, score: 2, difficulty: 'medium' })
}

function buildPayload() {
  return {
    ...form,
    question_types: form.question_types.map(item => {
      if (item.question_type === 'image_single_choice') {
        return { ...item, question_type: 'single_choice', source: 'image', difficulty: 'medium' }
      }
      return { ...item, source: 'text' }
    }),
  }
}

async function generate() {
  generating.value = true
  try {
    const res = await generateFromDocuments(buildPayload())
    ElMessage.success('草稿试卷生成完成')
    router.push(`/paper-versions/${res.data.paper_version_id}/edit`)
  } finally {
    generating.value = false
  }
}

onMounted(async () => {
  const [workshopRes, documentRes] = await Promise.all([listWorkshops(), listTrainingDocuments()])
  workshops.value = workshopRes.data || []
  documents.value = documentRes.data || []
  form.workshop_id = workshops.value[0]?.id || ''
})
</script>

<style scoped>
.page-toolbar{margin-bottom:24px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.generation-form{max-width:980px}.generation-form :deep(.el-select){width:100%}.type-table{width:100%}.add-type{margin-top:10px}.total-score{margin-left:16px;color:#606266}@media(max-width:768px){.generation-form{padding:0 12px}.generation-form :deep(.el-form-item){display:block}.generation-form :deep(.el-form-item__content){margin-left:0!important}.type-table{overflow-x:auto}}
</style>
