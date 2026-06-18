<template>
  <div class="page-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>试卷管理</span>
          <el-button type="primary" :icon="Plus" @click="dialogVisible = true">新建试卷蓝图</el-button>
        </div>
      </template>

      <el-table v-loading="loading" :data="tableData" stripe>
        <el-table-column prop="name" label="名称" min-width="200" />
        <el-table-column prop="total_score" label="总分" width="80" />
        <el-table-column prop="total_count" label="题目数" width="80" />
        <el-table-column prop="difficulty" label="难度" width="80" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="handleGenerate(row)">生成试卷</el-button>
            <el-button size="small" @click="handleView(row)">查看</el-button>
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

    <el-dialog v-model="dialogVisible" title="新建试卷蓝图" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="试卷名称" />
        </el-form-item>
        <el-form-item label="总分">
          <el-input-number v-model="form.total_score" :min="1" />
        </el-form-item>
        <el-form-item label="组卷策略">
          <el-select v-model="form.strategy" style="width: 100%">
            <el-option label="随机抽题" value="random" />
            <el-option label="按难度组卷" value="difficulty" />
            <el-option label="按知识点组卷" value="knowledge" />
          </el-select>
        </el-form-item>
        <el-form-item label="配置">
          <el-input v-model="form.configStr" type="textarea" :rows="6" placeholder='{"sections":[{"name":"单选题","question_type":"single_choice","count":10,"score_per":2}]}' />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { listPaperBlueprints, createPaperBlueprint, generatePaper } from '@/api'

const loading = ref(false)
const saving = ref(false)
const tableData = ref([])
const dialogVisible = ref(false)

const pagination = reactive({ page: 1, page_size: 10, total: 0 })

const form = reactive({
  name: '',
  total_score: 100,
  strategy: 'random',
  configStr: '{"sections":[{"name":"单选题","question_type":"single_choice","count":10,"score_per":2},{"name":"多选题","question_type":"multiple_choice","count":5,"score_per":4}]}',
})

async function loadData() {
  loading.value = true
  try {
    const res = await listPaperBlueprints({ page: pagination.page, page_size: pagination.page_size })
    tableData.value = res.data.items || res.data || []
    pagination.total = res.data.total || tableData.value.length
  } catch (e) {
    tableData.value = []
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  saving.value = true
  try {
    let config = {}
    try {
      config = JSON.parse(form.configStr)
    } catch {
      ElMessage.error('配置 JSON 格式错误')
      saving.value = false
      return
    }
    await createPaperBlueprint({
      name: form.name,
      total_score: form.total_score,
      strategy: form.strategy,
      config,
    })
    ElMessage.success('创建成功')
    dialogVisible.value = false
    loadData()
  } catch (e) {
    // 错误已处理
  } finally {
    saving.value = false
  }
}

async function handleGenerate(row) {
  try {
    await generatePaper({
      blueprint_id: row.id,
      name: `${row.name}试卷`,
      count: 1,
    })
    ElMessage.success('试卷已生成')
  } catch (e) {
    // 错误已处理
  }
}

function handleView(row) {
  ElMessage.info('试卷详情功能开发中')
}

onMounted(() => {
  loadData()
})
</script>
