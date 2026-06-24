<template>
  <div class="image-review page-container">
    <div class="page-toolbar">
      <div>
        <h2>图片审核</h2>
        <p>{{ documentTitle }} · 第 {{ currentPage }} 页</p>
      </div>
      <div class="toolbar-actions">
        <el-button @click="router.back()">返回</el-button>
        <el-button type="primary" :loading="extracting" @click="runExtraction">重新提取</el-button>
      </div>
    </div>

    <div class="review-layout">
      <section class="preview-panel">
        <div class="page-nav">
          <el-button :disabled="currentPage <= 1" @click="goPage(currentPage - 1)">上一页</el-button>
          <el-input-number v-model="currentPage" :min="1" :max="maxPage" controls-position="right" @change="loadPage" />
          <el-button :disabled="currentPage >= maxPage" @click="goPage(currentPage + 1)">下一页</el-button>
        </div>
        <div
          class="page-canvas"
          v-loading="previewLoading"
          @mousedown="startManualSelection"
          @mousemove="moveManualSelection"
          @mouseup="finishManualSelection"
          @mouseleave="finishManualSelection"
        >
          <img v-if="pagePreview.url" ref="previewImage" :src="pagePreview.url" alt="PDF 页面预览" @load="previewLoaded = true" />
          <div
            v-for="asset in currentPageAssets"
            :key="asset.id"
            class="asset-box"
            :class="{ active: selectedAsset?.id === asset.id, approved: asset.review_status === 'APPROVED', rejected: asset.review_status === 'REJECTED' }"
            :style="boxStyle(asset)"
            @mousedown.stop
            @click="selectAsset(asset)"
          >
            <span>{{ asset.image_index }}</span>
          </div>
          <div v-if="activeTab === 'manual'" class="manual-box" :style="manualBoxStyle"></div>
          <el-empty v-if="!pagePreview.url && !previewLoading" description="暂无页面预览" />
        </div>
      </section>

      <aside class="asset-panel">
        <el-tabs v-model="activeTab">
          <el-tab-pane label="候选图片" name="assets">
            <el-scrollbar height="280px">
              <div
                v-for="asset in currentPageAssets"
                :key="asset.id"
                class="asset-item"
                :class="{ active: selectedAsset?.id === asset.id }"
                @click="selectAsset(asset)"
              >
                <img :src="asset.thumbnail_url" alt="缩略图" />
                <div>
                  <strong>{{ asset.section_title || '未命名图片' }}</strong>
                  <p>{{ methodLabel(asset.extraction_method) }} · {{ reviewLabel(asset.review_status) }}</p>
                </div>
              </div>
              <el-empty v-if="!currentPageAssets.length" description="当前页暂无候选图片" />
            </el-scrollbar>
          </el-tab-pane>
          <el-tab-pane label="手工裁剪" name="manual">
            <el-form label-width="86px">
              <el-form-item label="x"><el-input-number v-model="manualCrop.x" :min="0" :max="1" :step="0.01" /></el-form-item>
              <el-form-item label="y"><el-input-number v-model="manualCrop.y" :min="0" :max="1" :step="0.01" /></el-form-item>
              <el-form-item label="宽度"><el-input-number v-model="manualCrop.width" :min="0.01" :max="1" :step="0.01" /></el-form-item>
              <el-form-item label="高度"><el-input-number v-model="manualCrop.height" :min="0.01" :max="1" :step="0.01" /></el-form-item>
              <el-form-item label="标题"><el-input v-model="manualCrop.section_title" /></el-form-item>
              <el-form-item label="说明"><el-input v-model="manualCrop.nearby_text" type="textarea" :rows="3" /></el-form-item>
              <el-button type="primary" :loading="manualSubmitting" @click="submitManualCrop">生成裁剪图片</el-button>
            </el-form>
          </el-tab-pane>
        </el-tabs>

        <el-divider />

        <div v-if="selectedAsset" class="asset-detail">
          <div class="image-switch">
            <el-radio-group v-model="imageMode" size="small">
              <el-radio-button label="context">上下文图</el-radio-button>
              <el-radio-button label="raw">原图</el-radio-button>
            </el-radio-group>
          </div>
          <img class="detail-image" :src="imageMode === 'raw' ? selectedAsset.raw_url : selectedAsset.context_url" alt="图片详情" />
          <el-form label-width="86px" class="metadata-form">
            <el-form-item label="标题"><el-input v-model="metadata.section_title" /></el-form-item>
            <el-form-item label="说明"><el-input v-model="metadata.nearby_text" type="textarea" :rows="4" /></el-form-item>
          </el-form>
          <div class="detail-actions">
            <el-button type="primary" @click="saveMetadata">保存</el-button>
            <el-button type="success" @click="approveSelected">通过</el-button>
            <el-button type="warning" @click="rejectSelected">驳回</el-button>
            <el-button @click="rebuildSelected">重建图片</el-button>
            <el-button type="danger" @click="deleteSelected">删除</el-button>
          </div>
          <el-divider />
          <div class="image-question-box">
            <h3>图片单选题</h3>
            <el-form label-width="86px">
              <el-form-item label="难度">
                <el-select v-model="imageQuestionForm.difficulty">
                  <el-option label="简单" value="easy" />
                  <el-option label="中等" value="medium" />
                  <el-option label="困难" value="hard" />
                </el-select>
              </el-form-item>
              <el-form-item label="分值">
                <el-input-number v-model="imageQuestionForm.score" :min="1" :max="100" />
              </el-form-item>
              <el-form-item label="要求">
                <el-input v-model="imageQuestionForm.instruction" type="textarea" :rows="2" />
              </el-form-item>
              <el-button
                type="primary"
                :disabled="selectedAsset.review_status !== 'APPROVED'"
                :loading="imageQuestionLoading"
                @click="generateQuestionFromAsset"
              >
                生成图片题
              </el-button>
            </el-form>
            <div v-if="draftQuestion.id" class="draft-question">
              <el-form label-width="86px">
                <el-form-item label="题干">
                  <el-input v-model="draftQuestion.stem" type="textarea" :rows="3" />
                </el-form-item>
                <el-form-item
                  v-for="option in draftQuestion.options"
                  :key="option.key"
                  :label="`选项${option.key}`"
                >
                  <el-input v-model="option.content" />
                </el-form-item>
                <el-form-item label="答案">
                  <el-select v-model="draftQuestion.answerKey">
                    <el-option
                      v-for="option in draftQuestion.options"
                      :key="option.key"
                      :label="option.key"
                      :value="option.key"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="解析">
                  <el-input v-model="draftQuestion.analysis" type="textarea" :rows="3" />
                </el-form-item>
                <el-form-item label="依据">
                  <el-input v-model="draftQuestion.source_quote" type="textarea" :rows="2" disabled />
                </el-form-item>
              </el-form>
              <div class="detail-actions">
                <el-button :loading="imageQuestionSaving" @click="saveDraftQuestion">保存题目</el-button>
                <el-button type="success" :loading="imageQuestionPublishing" @click="publishDraftQuestion">发布到题库</el-button>
              </div>
            </div>
          </div>
          <p class="updated-at">更新时间：{{ selectedAsset.updated_at || '-' }}</p>
        </div>
        <el-empty v-else description="请选择候选图片" />
      </aside>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  approveDocumentImageAsset,
  createManualCropAsset,
  deleteDocumentImageAsset,
  extractDocumentImages,
  generateImageQuestion,
  getDocumentImageExtraction,
  getDocumentPagePreview,
  listTrainingDocuments,
  publishImageQuestion,
  rebuildDocumentImageAsset,
  rejectDocumentImageAsset,
  updateQuestion,
  updateDocumentImageAsset,
} from '@/api'

const route = useRoute()
const router = useRouter()
const documentId = computed(() => route.params.id)
const documentInfo = ref(null)
const summary = ref({ pages: [], assets: [] })
const pagePreview = ref({})
const previewImage = ref(null)
const currentPage = ref(1)
const previewLoading = ref(false)
const previewLoaded = ref(false)
const extracting = ref(false)
const selectedAsset = ref(null)
const activeTab = ref('assets')
const imageMode = ref('context')
const manualSubmitting = ref(false)
const selecting = ref(false)
const selectionStart = ref(null)
const imageQuestionLoading = ref(false)
const imageQuestionSaving = ref(false)
const imageQuestionPublishing = ref(false)
const metadata = reactive({ section_title: '', nearby_text: '' })
const manualCrop = reactive({ x: 0.12, y: 0.14, width: 0.36, height: 0.26, section_title: '', nearby_text: '' })
const imageQuestionForm = reactive({ difficulty: 'medium', score: 1, instruction: '' })
const draftQuestion = reactive({ id: '', stem: '', options: [], answerKey: 'A', analysis: '', source_quote: '' })

const documentTitle = computed(() => documentInfo.value?.title || '培训资料')
const maxPage = computed(() => Math.max(1, documentInfo.value?.page_count || summary.value.page_count || 1))
const currentPageAssets = computed(() => (summary.value.assets || []).filter(asset => asset.page_number === currentPage.value))
const manualBoxStyle = computed(() => ({
  left: `${manualCrop.x * 100}%`,
  top: `${manualCrop.y * 100}%`,
  width: `${manualCrop.width * 100}%`,
  height: `${manualCrop.height * 100}%`,
}))

function methodLabel(method) {
  return method === 'MANUAL_CROP' ? '手工裁剪' : '自动提取'
}

function reviewLabel(status) {
  return { PENDING: '待审核', APPROVED: '已通过', REJECTED: '已驳回', DELETED: '已删除' }[status] || status
}

function boxStyle(asset) {
  if (!pagePreview.value.pdf_width || !pagePreview.value.pdf_height || !asset.bbox_pdf?.length) return {}
  const [x0, y0, x1, y1] = asset.bbox_pdf
  return {
    left: `${(x0 / pagePreview.value.pdf_width) * 100}%`,
    top: `${(y0 / pagePreview.value.pdf_height) * 100}%`,
    width: `${((x1 - x0) / pagePreview.value.pdf_width) * 100}%`,
    height: `${((y1 - y0) / pagePreview.value.pdf_height) * 100}%`,
  }
}

function selectAsset(asset) {
  selectedAsset.value = asset
  metadata.section_title = asset.section_title || ''
  metadata.nearby_text = asset.nearby_text || ''
  imageMode.value = 'context'
  draftQuestion.id = ''
  draftQuestion.stem = ''
  draftQuestion.options = []
  draftQuestion.answerKey = 'A'
  draftQuestion.analysis = ''
  draftQuestion.source_quote = ''
}

function pointerToNormalized(event) {
  const image = previewImage.value
  if (!image) return null
  const rect = image.getBoundingClientRect()
  const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
  const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height))
  return { x, y }
}

function startManualSelection(event) {
  if (activeTab.value !== 'manual' || !pagePreview.value.url) return
  const point = pointerToNormalized(event)
  if (!point) return
  selecting.value = true
  selectionStart.value = point
  manualCrop.x = point.x
  manualCrop.y = point.y
  manualCrop.width = 0.01
  manualCrop.height = 0.01
}

function moveManualSelection(event) {
  if (!selecting.value || !selectionStart.value) return
  const point = pointerToNormalized(event)
  if (!point) return
  const x0 = Math.min(selectionStart.value.x, point.x)
  const y0 = Math.min(selectionStart.value.y, point.y)
  const x1 = Math.max(selectionStart.value.x, point.x)
  const y1 = Math.max(selectionStart.value.y, point.y)
  manualCrop.x = Number(x0.toFixed(4))
  manualCrop.y = Number(y0.toFixed(4))
  manualCrop.width = Number(Math.max(0.01, x1 - x0).toFixed(4))
  manualCrop.height = Number(Math.max(0.01, y1 - y0).toFixed(4))
}

function finishManualSelection() {
  selecting.value = false
  selectionStart.value = null
}

async function loadDocument() {
  const docs = await listTrainingDocuments()
  documentInfo.value = (docs.data || []).find(item => item.id === documentId.value) || null
}

async function loadSummary() {
  const res = await getDocumentImageExtraction(documentId.value)
  summary.value = res.data.summary || { pages: [], assets: [] }
  if (!selectedAsset.value && summary.value.assets?.length) {
    selectAsset(summary.value.assets[0])
    currentPage.value = summary.value.assets[0].page_number
  }
}

async function loadPage() {
  previewLoading.value = true
  previewLoaded.value = false
  try {
    const res = await getDocumentPagePreview(documentId.value, currentPage.value)
    pagePreview.value = res.data || {}
  } finally {
    previewLoading.value = false
  }
}

async function reloadAll() {
  await Promise.all([loadDocument(), loadSummary()])
  await loadPage()
}

async function goPage(page) {
  currentPage.value = page
  selectedAsset.value = currentPageAssets.value[0] || null
  if (selectedAsset.value) selectAsset(selectedAsset.value)
  await loadPage()
}

async function runExtraction() {
  extracting.value = true
  try {
    await extractDocumentImages(documentId.value, {})
    ElMessage.success('图片提取完成')
    await reloadAll()
  } finally {
    extracting.value = false
  }
}

async function saveMetadata() {
  if (!selectedAsset.value) return
  const res = await updateDocumentImageAsset(selectedAsset.value.id, metadata)
  ElMessage.success('已保存')
  replaceAsset(res.data)
  selectAsset(res.data)
}

async function approveSelected() {
  if (!selectedAsset.value) return
  const res = await approveDocumentImageAsset(selectedAsset.value.id)
  ElMessage.success('已通过')
  replaceAsset(res.data)
  selectAsset(res.data)
}

async function rejectSelected() {
  if (!selectedAsset.value) return
  const res = await rejectDocumentImageAsset(selectedAsset.value.id)
  ElMessage.success('已驳回')
  replaceAsset(res.data)
  selectAsset(res.data)
}

async function rebuildSelected() {
  if (!selectedAsset.value) return
  const res = await rebuildDocumentImageAsset(selectedAsset.value.id)
  ElMessage.success('已重建')
  replaceAsset(res.data)
  selectAsset(res.data)
}

async function deleteSelected() {
  if (!selectedAsset.value) return
  await ElMessageBox.confirm('确定删除当前图片资源吗？', '删除确认', { type: 'warning' })
  await deleteDocumentImageAsset(selectedAsset.value.id)
  ElMessage.success('已删除')
  selectedAsset.value = null
  await loadSummary()
}

async function submitManualCrop() {
  manualSubmitting.value = true
  try {
    const res = await createManualCropAsset(documentId.value, {
      page_number: currentPage.value,
      bbox: {
        x: manualCrop.x,
        y: manualCrop.y,
        width: manualCrop.width,
        height: manualCrop.height,
      },
      section_title: manualCrop.section_title,
      nearby_text: manualCrop.nearby_text,
    })
    ElMessage.success('已生成裁剪图片')
    summary.value.assets = [...(summary.value.assets || []), res.data]
    selectAsset(res.data)
    activeTab.value = 'assets'
  } finally {
    manualSubmitting.value = false
  }
}

function replaceAsset(asset) {
  summary.value.assets = (summary.value.assets || []).map(item => item.id === asset.id ? asset : item)
}

function fillDraftQuestion(question) {
  let answer = {}
  try {
    answer = typeof question.answer === 'string' ? JSON.parse(question.answer) : question.answer
  } catch {
    answer = {}
  }
  draftQuestion.id = question.id
  draftQuestion.stem = question.stem || ''
  draftQuestion.options = (question.options || []).map(option => ({
    key: option.key || option.option_key,
    content: option.content || option.text || '',
  }))
  draftQuestion.answerKey = answer?.selected_keys?.[0] || draftQuestion.options[0]?.key || 'A'
  draftQuestion.analysis = question.analysis || ''
  draftQuestion.source_quote = question.source_quote || ''
}

async function generateQuestionFromAsset() {
  if (!selectedAsset.value) return
  imageQuestionLoading.value = true
  try {
    const res = await generateImageQuestion({
      asset_id: selectedAsset.value.id,
      difficulty: imageQuestionForm.difficulty,
      score: imageQuestionForm.score,
      instruction: imageQuestionForm.instruction,
    })
    fillDraftQuestion(res.data.question)
    ElMessage.success('图片题已生成，请审核后发布')
  } finally {
    imageQuestionLoading.value = false
  }
}

async function saveDraftQuestion() {
  if (!draftQuestion.id) return
  imageQuestionSaving.value = true
  try {
    const res = await updateQuestion(draftQuestion.id, {
      stem: draftQuestion.stem,
      options: draftQuestion.options,
      answer: JSON.stringify({ selected_keys: [draftQuestion.answerKey] }),
      analysis: draftQuestion.analysis,
      score: imageQuestionForm.score,
    })
    fillDraftQuestion(res.data)
    ElMessage.success('图片题已保存')
  } finally {
    imageQuestionSaving.value = false
  }
}

async function publishDraftQuestion() {
  if (!draftQuestion.id) return
  imageQuestionPublishing.value = true
  try {
    await saveDraftQuestion()
    const res = await publishImageQuestion(draftQuestion.id)
    fillDraftQuestion(res.data)
    ElMessage.success('图片题已发布到题库')
  } finally {
    imageQuestionPublishing.value = false
  }
}

watch(currentPage, () => {
  selectedAsset.value = currentPageAssets.value[0] || null
  if (selectedAsset.value) selectAsset(selectedAsset.value)
})

onMounted(reloadAll)
</script>

<style scoped>
.page-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  gap: 12px;
}

h2 {
  margin: 0;
  font-size: 22px;
}

p {
  margin: 6px 0 0;
  color: #606266;
}

.toolbar-actions {
  display: flex;
  gap: 8px;
}

.review-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 420px;
  gap: 16px;
}

.preview-panel,
.asset-panel {
  border: 1px solid #dcdfe6;
  background: #fff;
}

.preview-panel {
  padding: 16px;
}

.page-nav {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-bottom: 12px;
}

.page-canvas {
  position: relative;
  min-height: 520px;
  overflow: auto;
  border: 1px solid #ebeef5;
  background: #f5f7fa;
}

.page-canvas img {
  display: block;
  width: 100%;
  height: auto;
}

.asset-box {
  position: absolute;
  box-sizing: border-box;
  border: 2px solid #409eff;
  background: rgb(64 158 255 / 10%);
  cursor: pointer;
}

.asset-box span {
  position: absolute;
  top: 0;
  left: 0;
  min-width: 22px;
  height: 22px;
  color: #fff;
  text-align: center;
  line-height: 22px;
  background: #409eff;
}

.asset-box.active {
  border-color: #e6a23c;
  background: rgb(230 162 60 / 14%);
}

.manual-box {
  position: absolute;
  box-sizing: border-box;
  border: 2px dashed #e6a23c;
  background: rgb(230 162 60 / 12%);
  pointer-events: none;
}

.asset-box.approved {
  border-color: #67c23a;
}

.asset-box.rejected {
  border-color: #f56c6c;
}

.asset-panel {
  padding: 16px;
}

.asset-item {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  gap: 10px;
  padding: 8px;
  border: 1px solid #ebeef5;
  cursor: pointer;
}

.asset-item + .asset-item {
  margin-top: 8px;
}

.asset-item.active {
  border-color: #409eff;
  background: #ecf5ff;
}

.asset-item img {
  width: 76px;
  height: 58px;
  object-fit: cover;
  border: 1px solid #ebeef5;
}

.asset-item strong,
.asset-item p {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.image-switch {
  margin-bottom: 10px;
}

.detail-image {
  width: 100%;
  max-height: 280px;
  object-fit: contain;
  border: 1px solid #ebeef5;
  background: #f5f7fa;
}

.metadata-form {
  margin-top: 12px;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.updated-at {
  font-size: 12px;
}

.image-question-box {
  margin-top: 12px;
}

.image-question-box h3 {
  margin: 0 0 12px;
  font-size: 16px;
}

.draft-question {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid #ebeef5;
}

@media (max-width: 900px) {
  .page-toolbar,
  .toolbar-actions {
    align-items: stretch;
    flex-direction: column;
  }

  .review-layout {
    grid-template-columns: 1fr;
  }

  .asset-panel {
    order: -1;
  }

  .page-canvas {
    min-height: 320px;
  }
}
</style>
