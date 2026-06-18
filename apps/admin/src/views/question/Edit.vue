<template>
  <div class="page-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>{{ isEdit ? '编辑题目' : '新建题目' }}</span>
          <el-button @click="$router.back()">返回</el-button>
        </div>
      </template>

      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px" style="max-width: 800px">
        <el-form-item label="题型" prop="question_type">
          <el-select v-model="form.question_type" @change="onTypeChange">
            <el-option label="单选题" value="single_choice" />
            <el-option label="多选题" value="multiple_choice" />
            <el-option label="判断题" value="true_false" />
            <el-option label="填空题" value="fill_blank" />
            <el-option label="简答题" value="short_answer" />
            <el-option label="论述题" value="essay" />
          </el-select>
        </el-form-item>

        <el-form-item label="题干" prop="stem">
          <el-input v-model="form.stem" type="textarea" :rows="4" placeholder="请输入题干" />
        </el-form-item>

        <!-- 选择题选项 -->
        <template v-if="['single_choice', 'multiple_choice'].includes(form.question_type)">
          <el-form-item label="选项">
            <div v-for="(opt, i) in options" :key="i" class="option-row">
              <el-input v-model="opt.key" style="width: 60px" placeholder="A" />
              <el-input v-model="opt.text" style="flex: 1; margin: 0 8px" placeholder="选项内容" />
              <el-button :icon="Delete" circle @click="options.splice(i, 1)" />
            </div>
            <el-button :icon="Plus" @click="options.push({ key: String.fromCharCode(65 + options.length), text: '' })">添加选项</el-button>
          </el-form-item>
          <el-form-item label="正确答案">
            <el-select v-if="form.question_type === 'single_choice'" v-model="correctKeys" placeholder="选择正确答案">
              <el-option v-for="opt in options" :key="opt.key" :label="`${opt.key}. ${opt.text}`" :value="opt.key" />
            </el-select>
            <el-select v-else v-model="correctKeys" multiple placeholder="选择正确答案（可多选）">
              <el-option v-for="opt in options" :key="opt.key" :label="`${opt.key}. ${opt.text}`" :value="opt.key" />
            </el-select>
          </el-form-item>
        </template>

        <!-- 判断题 -->
        <template v-if="form.question_type === 'true_false'">
          <el-form-item label="正确答案">
            <el-radio-group v-model="trueFalseValue">
              <el-radio :label="true">正确</el-radio>
              <el-radio :label="false">错误</el-radio>
            </el-radio-group>
          </el-form-item>
        </template>

        <!-- 填空题 -->
        <template v-if="form.question_type === 'fill_blank'">
          <el-form-item label="填空答案">
            <div v-for="(blank, i) in blanks" :key="i" class="option-row">
              <el-tag>空 {{ i + 1 }}</el-tag>
              <el-input v-model="blanks[i]" style="flex: 1; margin-left: 8px" placeholder="正确答案" />
              <el-button :icon="Delete" circle @click="blanks.splice(i, 1)" />
            </div>
            <el-button :icon="Plus" @click="blanks.push('')">添加空</el-button>
          </el-form-item>
        </template>

        <!-- 主观题 -->
        <template v-if="['short_answer', 'essay'].includes(form.question_type)">
          <el-form-item label="参考答案" prop="answer">
            <el-input v-model="form.answer" type="textarea" :rows="4" placeholder="参考答案" />
          </el-form-item>
        </template>

        <el-form-item label="解析">
          <el-input v-model="form.analysis" type="textarea" :rows="3" placeholder="答案解析" />
        </el-form-item>

        <el-form-item label="难度">
          <el-slider v-model="form.difficulty" :min="0" :max="1" :step="0.1" show-input />
        </el-form-item>

        <el-form-item label="认知层次">
          <el-select v-model="form.cognitive_level" clearable>
            <el-option label="记忆" value="remember" />
            <el-option label="理解" value="understand" />
            <el-option label="应用" value="apply" />
            <el-option label="分析" value="analyze" />
            <el-option label="评价" value="evaluate" />
            <el-option label="创造" value="create" />
          </el-select>
        </el-form-item>

        <el-form-item label="分值">
          <el-input-number v-model="form.score" :min="0.5" :max="100" :step="0.5" />
        </el-form-item>

        <el-form-item label="标签">
          <el-input v-model="tagsInput" placeholder="多个标签用逗号分隔" />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
          <el-button @click="$router.back()">取消</el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus, Delete } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createQuestion, updateQuestion, getQuestion } from '@/api'

const route = useRoute()
const router = useRouter()
const formRef = ref()
const saving = ref(false)

const isEdit = computed(() => !!route.params.id)

const form = reactive({
  question_type: 'single_choice',
  stem: '',
  answer: '',
  analysis: '',
  difficulty: 0.5,
  cognitive_level: 'understand',
  score: 2.0,
  knowledge_point_ids: [],
  tags: [],
})

const options = ref([
  { key: 'A', text: '' },
  { key: 'B', text: '' },
  { key: 'C', text: '' },
  { key: 'D', text: '' },
])
const correctKeys = ref([])
const trueFalseValue = ref(true)
const blanks = ref([''])
const tagsInput = ref('')

const rules = {
  question_type: [{ required: true, message: '请选择题型', trigger: 'change' }],
  stem: [{ required: true, message: '请输入题干', trigger: 'blur' }],
}

function onTypeChange() {
  correctKeys.value = []
}

function buildAnswer() {
  if (['single_choice', 'multiple_choice'].includes(form.question_type)) {
    return JSON.stringify({ selected_keys: Array.isArray(correctKeys.value) ? correctKeys.value : [correctKeys.value] })
  } else if (form.question_type === 'true_false') {
    return JSON.stringify({ value: trueFalseValue.value })
  } else if (form.question_type === 'fill_blank') {
    return JSON.stringify({ blanks: blanks.value })
  }
  return form.answer
}

async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      const payload = {
        ...form,
        options: ['single_choice', 'multiple_choice'].includes(form.question_type) ? options.value : [],
        answer: buildAnswer(),
        tags: tagsInput.value.split(',').map(s => s.trim()).filter(Boolean),
      }
      if (isEdit.value) {
        await updateQuestion(route.params.id, payload)
        ElMessage.success('更新成功')
      } else {
        await createQuestion(payload)
        ElMessage.success('创建成功')
      }
      router.push('/question')
    } catch (e) {
      // 错误已处理
    } finally {
      saving.value = false
    }
  })
}

onMounted(async () => {
  if (isEdit.value) {
    try {
      const res = await getQuestion(route.params.id)
      const q = res.data
      form.question_type = q.question_type
      form.stem = q.stem
      form.analysis = q.analysis
      form.difficulty = q.difficulty
      form.cognitive_level = q.cognitive_level
      form.score = q.score
      if (q.options && q.options.length > 0) {
        options.value = q.options
      }
      tagsInput.value = (q.tags || []).join(', ')

      // 解析答案
      try {
        const ans = JSON.parse(q.answer)
        if (ans.selected_keys) {
          correctKeys.value = ans.selected_keys
        } else if (ans.value !== undefined) {
          trueFalseValue.value = ans.value
        } else if (ans.blanks) {
          blanks.value = ans.blanks
        } else {
          form.answer = q.answer
        }
      } catch {
        form.answer = q.answer
      }
    } catch (e) {
      // 新建模式
    }
  }
})
</script>

<style scoped>
.option-row {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}

@media (max-width: 768px) {
  .option-row {
    align-items: stretch;
    flex-wrap: wrap;
    gap: 8px;
  }

  .option-row :deep(.el-input:first-of-type) {
    width: 64px !important;
  }

  .option-row :deep(.el-input:nth-of-type(2)) {
    flex: 1 1 calc(100% - 112px) !important;
    margin: 0 !important;
  }
}
</style>
