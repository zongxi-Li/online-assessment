<template>
  <div class="page-container">
    <div class="page-toolbar">
      <div>
        <h2>培训资料</h2>
        <p>上传后解析为带页码的内容切块，供 AI 出题引用</p>
      </div>
      <el-button v-if="userStore.hasPermission('content.create')" type="primary" :icon="Upload" @click="dialogVisible = true">上传资料</el-button>
    </div>

    <el-table v-loading="loading" :data="documents" stripe>
      <el-table-column prop="title" label="资料名称" min-width="220" />
      <el-table-column label="类型" width="120"><template #default="{ row }">{{ fileTypeLabel(row.file_type) }}</template></el-table-column>
      <el-table-column label="车间" min-width="150"><template #default="{ row }">{{ workshopName(row.workshop_id) }}</template></el-table-column>
      <el-table-column prop="file_version" label="版本" width="90" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column prop="page_count" label="页数" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column prop="status" label="解析状态" width="110"><template #default="{ row }"><el-tag :type="statusType(row.status)">{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
      <el-table-column label="操作" width="300" fixed="right">
        <template #default="{ row }">
          <el-button v-if="userStore.hasPermission('content.parse')" link type="primary" :disabled="row.status === 'PARSING'" @click="parseAgain(row)">重新解析</el-button>
          <el-button v-if="row.file_type === 'pdf' && userStore.hasPermission('content.parse')" link type="primary" @click="extractImages(row)">提取图片</el-button>
          <el-button v-if="row.file_type === 'pdf'" link type="primary" @click="openImageReview(row)">图片审核</el-button>
          <el-button link type="danger" :icon="Delete" :disabled="row.status === 'PARSING'" @click="removeDocument(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="上传培训资料" width="560px">
      <el-form label-width="92px">
        <el-form-item label="资料文件">
          <el-upload :auto-upload="false" :limit="1" :on-change="onFile"><el-button :icon="FolderOpened">选择文件</el-button></el-upload>
        </el-form-item>
        <el-form-item label="资料名称"><el-input v-model="form.title" /></el-form-item>
        <el-form-item label="所属车间"><el-select v-model="form.workshop_id"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="文件版本"><el-input v-model="form.file_version" /></el-form-item>
        <el-form-item label="产品/型号"><el-select v-model="form.product_models" multiple filterable allow-create default-first-option /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="uploading" @click="upload">上传并解析</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Delete, FolderOpened, Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  deleteTrainingDocument,
  extractDocumentImages,
  listTrainingDocuments,
  listWorkshops,
  parseTrainingDocument,
  uploadTrainingDocument,
} from '@/api'
import { useUserStore } from '@/stores/user'
import { displayLabel, fileTypeLabel } from '@/utils/display'

const userStore = useUserStore()
const router = useRouter()
const documents = ref([])
const workshops = ref([])
const loading = ref(false)
const uploading = ref(false)
const dialogVisible = ref(false)
const selectedFile = ref(null)
const form = reactive({ title: '', workshop_id: '', file_version: '1.0', product_models: [] })
const workshopName = id => workshops.value.find(item => item.id === id)?.name || '-'
const statusType = status => ({ PARSED: 'success', PARSING: 'warning', PARSE_FAILED: 'danger', UPLOADED: 'info', DISABLED: 'info' }[status] || 'info')

async function loadData() {
  loading.value = true
  try {
    const [documentRes, workshopRes] = await Promise.all([listTrainingDocuments(), listWorkshops()])
    documents.value = documentRes.data || []
    workshops.value = workshopRes.data || []
    if (!form.workshop_id) form.workshop_id = workshops.value[0]?.id || ''
  } finally {
    loading.value = false
  }
}

function onFile(file) {
  selectedFile.value = file.raw
  if (!form.title) form.title = file.name.replace(/\.[^.]+$/, '')
}

async function upload() {
  if (!selectedFile.value || !form.workshop_id) return ElMessage.warning('请选择文件和车间')
  uploading.value = true
  try {
    const data = new FormData()
    data.append('file', selectedFile.value)
    data.append('title', form.title)
    data.append('workshop_id', form.workshop_id)
    data.append('file_version', form.file_version)
    data.append('position_ids', '[]')
    data.append('product_models', JSON.stringify(form.product_models))
    data.append('parse_immediately', 'true')
    await uploadTrainingDocument(data)
    ElMessage.success('资料上传并解析完成')
    dialogVisible.value = false
    await loadData()
  } finally {
    uploading.value = false
  }
}

async function parseAgain(row) {
  await parseTrainingDocument(row.id)
  ElMessage.success('解析任务已完成')
  await loadData()
}

async function extractImages(row) {
  await extractDocumentImages(row.id, {})
  ElMessage.success('图片提取完成')
  openImageReview(row)
}

async function removeDocument(row) {
  await ElMessageBox.confirm('删除后该资料不再出现在列表中，已有题目仍保留来源记录。确定删除？', '删除资料', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消',
  })
  await deleteTrainingDocument(row.id)
  ElMessage.success('资料已删除')
  await loadData()
}

function openImageReview(row) {
  router.push(`/training/${row.id}/images`)
}

onMounted(loadData)
</script>

<style scoped>
.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}}
</style>
