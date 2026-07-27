<template>
  <div class="page-container review-workbench">
    <header class="workbench-header">
      <div class="workbench-heading">
        <span class="page-eyebrow">AI 出题审核流程</span>
        <h2>V2 审核工作台</h2>
        <p>从资料解析到试卷预览，按步骤完成人工确认、题目审核与正式入库。</p>
      </div>
      <div class="header-actions" aria-label="任务选择与刷新">
        <div class="task-selector">
          <span>当前任务</span>
          <el-select v-model="selectedTaskId" filterable placeholder="选择 AI 出题任务" @change="selectTaskById">
            <el-option
              v-for="item in tasks"
              :key="item.id"
              :label="`${shortId(item.id)} · ${formatDate(item.created_at)}`"
              :value="item.id"
            />
          </el-select>
        </div>
        <el-button class="refresh-button" :icon="Refresh" :loading="loading" @click="loadWorkbench">刷新</el-button>
      </div>
    </header>

    <el-alert
      class="human-alert"
      type="info"
      :closable="false"
      show-icon
      title="机器只负责提出结构化结果和候选题；确认、编辑、批准、入库和试卷发布必须由人工完成。"
    />

    <el-alert
      v-if="taskLoadError"
      class="human-alert"
      type="warning"
      :closable="false"
      show-icon
      :title="taskLoadError"
    />

    <el-empty v-if="!selectedTask" description="请选择一个 AI 出题任务进入审核">
      <el-button type="primary" @click="router.push('/generation')">返回任务入口</el-button>
    </el-empty>

    <template v-else>
      <section class="overview-band" aria-label="任务审核概览">
        <div class="next-action-block">
          <span class="overview-label">建议下一步</span>
          <strong>{{ nextAction.title }}</strong>
          <small>{{ nextAction.detail }}</small>
        </div>
        <div class="overview-metrics">
          <div class="overview-metric">
            <span>任务资料</span>
            <strong>{{ taskDocuments.length }}</strong>
            <small>{{ parsedDocumentCount }} 份已解析</small>
          </div>
          <div class="overview-metric">
            <span>知识块</span>
            <strong>{{ confirmedBlockCount }}<i>/ {{ knowledgeBlocks.length }}</i></strong>
            <small>已确认 / 总数</small>
          </div>
          <div class="overview-metric">
            <span>候选题</span>
            <strong>{{ effectiveCandidateRows.length }}</strong>
            <small>{{ approvedCount }} 已批准 · {{ publishedCount }} 已入库</small>
          </div>
        </div>
      </section>

      <section class="handoff-strip" aria-label="审核流程导航">
        <button type="button" :aria-current="activeStage === 'parse' ? 'step' : undefined" :class="['handoff-step', { active: activeStage === 'parse', done: knowledgeBlocks.length }]" @click="activeStage = 'parse'">
          <span class="step-index">01</span>
          <span class="step-copy"><b>机器解析</b><small>识别资料与视觉块</small></span>
          <span class="step-metric"><strong>{{ visualBlocks.length }}</strong><small>视觉块</small></span>
        </button>
        <button type="button" :aria-current="activeStage === 'knowledge' ? 'step' : undefined" :class="['handoff-step', { active: activeStage === 'knowledge', done: confirmedBlockCount }]" @click="activeStage = 'knowledge'">
          <span class="step-index">02</span>
          <span class="step-copy"><b>人工确认</b><small>审核知识块与图片</small></span>
          <span class="step-metric"><strong>{{ confirmedBlockCount }}</strong><small>已确认</small></span>
        </button>
        <button type="button" :aria-current="activeStage === 'candidates' ? 'step' : undefined" :class="['handoff-step', { active: activeStage === 'candidates', done: approvedCount || publishedCount }]" @click="activeStage = 'candidates'">
          <span class="step-index">03</span>
          <span class="step-copy"><b>题目审核</b><small>生成、校验与入库</small></span>
          <span class="step-metric"><strong>{{ approvedCount + publishedCount }}</strong><small>可用题</small></span>
        </button>
        <button type="button" :aria-current="activeStage === 'dispatch' ? 'step' : undefined" :class="['handoff-step', { active: activeStage === 'dispatch', done: publishedCandidateRows.length }]" @click="activeStage = 'dispatch'">
          <span class="step-index">04</span>
          <span class="step-copy"><b>试卷预览</b><small>配置并生成草稿</small></span>
          <span class="step-metric"><strong>{{ publishedCandidateRows.length }}</strong><small>可组卷</small></span>
        </button>
      </section>

      <div :class="['machine-human-grid', { 'resource-collapsed': resourcePanelCollapsed }]">
        <aside class="left-panel" aria-label="任务资料与原图资产">
          <div class="resource-panel-head">
            <div v-show="!resourcePanelCollapsed">
              <span class="panel-eyebrow">当前任务</span>
              <strong>资料与原图</strong>
            </div>
            <el-button
              text
              circle
              :icon="resourcePanelCollapsed ? Expand : Fold"
              :title="resourcePanelCollapsed ? '展开资料栏' : '收起资料栏'"
              @click="resourcePanelCollapsed = !resourcePanelCollapsed"
            />
          </div>
          <div v-show="!resourcePanelCollapsed" class="resource-panel-content">
          <div class="panel-title">
            <span>任务资料</span>
            <el-tag effect="plain">{{ selectedTask.status }}</el-tag>
          </div>
          <div class="document-actions">
            <el-upload :auto-upload="false" :show-file-list="false" :on-change="uploadTaskDocument">
              <el-button size="small" type="primary" :icon="Upload" :loading="uploadingDocument">上传资料</el-button>
            </el-upload>
            <el-button size="small" :icon="Plus" :loading="attachingDocument" @click="openAttachDocumentDialog">
              关联已有
            </el-button>
          </div>
          <el-table v-loading="loadingDocuments" :data="taskDocuments" border size="small" @row-click="selectDocument">
            <el-table-column prop="original_filename" label="资料" min-width="160" show-overflow-tooltip />
            <el-table-column prop="status" label="状态" width="92">
              <template #default="{ row }"><el-tag :type="documentStatusTag(row.status)" effect="plain">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="page_count" label="页" width="56" />
          </el-table>
          <el-empty v-if="!loadingDocuments && !taskDocuments.length" description="当前任务暂无资料" />

          <template v-if="selectedDocument && (selectedDocument.document_type || selectedDocument.documentType) !== 'EXCEL'">
            <div class="panel-title with-gap">
              <span>PDF 原图资产</span>
              <el-button size="small" :icon="Picture" :disabled="!selectedDocument" :loading="extractingImageAssets" @click="extractImageAssets">提取</el-button>
            </div>
            <div class="asset-scroll-region">
              <div v-loading="loadingImageAssets" class="asset-strip">
                <div v-for="asset in visibleImageAssets" :key="asset.id" class="asset-card">
                  <img v-if="asset.image_url" :src="asset.image_url" alt="PDF 原图" />
                  <div v-else class="asset-placeholder">暂无预览</div>
                  <span>第 {{ (asset.page_numbers || asset.pageNumbers || []).join('、') || '-' }} 页</span>
                  <small>{{ asset.width || '-' }} x {{ asset.height || '-' }} · {{ formatSize(asset.file_size || asset.fileSize) }}</small>
                </div>
                <el-empty v-if="selectedDocument && !visibleImageAssets.length && !loadingImageAssets" description="暂无原图资产" />
              </div>
            </div>
          </template>
          </div>
        </aside>

        <main class="main-panel">
          <el-tabs v-model="activeStage">
            <el-tab-pane label="1. 机器解析" name="parse">
              <div class="stage-heading">
                <div>
                  <span class="stage-kicker">步骤 01 · 机器处理</span>
                  <h3>机器解析</h3>
                  <p>选择资料和页码，运行视觉解析并核对机器识别结果。</p>
                </div>
                <el-tag type="info" effect="plain">{{ visualBlocks.length }} 个视觉块</el-tag>
              </div>
              <div class="stage-toolbar">
                <el-select v-model="selectedDocumentId" placeholder="选择资料" @change="onDocumentIdChange">
                  <el-option v-for="item in taskDocuments" :key="item.id" :label="item.original_filename" :value="item.id" />
                </el-select>
                <template v-if="selectedDocument && (selectedDocument.document_type || selectedDocument.documentType) === 'EXCEL'">
                  <el-button type="primary" :icon="Upload" :disabled="!selectedDocument" :loading="importingExcelBlocks" @click="importExcelBlocks">导入 Excel 知识块</el-button>
                </template>
                <template v-else>
                  <el-select v-model="selectedVisualPageNumber" clearable placeholder="页码" @change="onVisualPageChange">
                    <el-option v-for="page in visualPages" :key="page.id" :label="`第 ${page.page_number} 页`" :value="page.page_number" />
                  </el-select>
                  <el-button type="primary" :icon="DataAnalysis" :disabled="!selectedDocument" :loading="parsingDocumentId === selectedDocument?.id" @click="parseSelectedDocument">视觉解析 V2</el-button>
                  <el-button :icon="Refresh" :disabled="!selectedDocument" @click="loadVisualResults">刷新解析结果</el-button>
                  <el-button
                    v-if="isParseTaskRunning"
                    type="danger"
                    plain
                    :icon="CircleClose"
                    :loading="cancellingParseTask"
                    @click="cancelVisualParseTask"
                  >
                    停止解析
                  </el-button>
                </template>
              </div>
              <div v-if="visualParseTask" class="parse-progress-card">
                <div class="parse-progress-head">
                  <strong>{{ parseTaskStageLabel }}</strong>
                  <el-tag :type="parseTaskStatusTag(visualParseTask.status)" effect="plain">{{ visualParseTask.status }}</el-tag>
                </div>
                <el-progress :percentage="parseTaskProgressPercent" :status="parseProgressStatus" />
                <div class="parse-progress-meta">
                  <span>当前页 {{ parseTaskCurrentPage }} / {{ parseTaskTotalPages }}</span>
                  <span>当前尝试 {{ parseTaskCurrentAttempt }} / {{ parseTaskMaxAttempts }}</span>
                  <span>成功 {{ parseTaskSucceededPages }} 页，失败 {{ parseTaskFailedPages }} 页</span>
                  <span>{{ parseTaskStatusMessage }}</span>
                </div>
                <el-alert
                  v-if="['FAILED', 'PARTIAL_SUCCEEDED'].includes(visualParseTask.status)"
                  class="parse-error"
                  :type="visualParseTask.status === 'FAILED' ? 'error' : 'warning'"
                  :closable="false"
                  show-icon
                  :title="visualParseTask.errorMessage || visualParseTask.error_message || '部分页面解析失败，知识块可能不完整'"
                />
                <el-alert
                  v-if="isParseTaskCancelRequested"
                  class="parse-error"
                  type="warning"
                  :closable="false"
                  show-icon
                  title="已请求停止视觉解析；如果当前正在等待模型响应，会在当前请求结束后退出。"
                />
              </div>
              <el-row :gutter="12">
                <el-col :span="10">
                  <div class="preview-box">
                    <div v-if="currentVisualPage?.rendered_image_url" class="preview-stage">
                      <img :src="currentVisualPage.rendered_image_url" alt="PDF 页面预览" />
                      <div v-if="selectedVisualBlockStyle" class="preview-bbox" :style="selectedVisualBlockStyle" />
                    </div>
                    <el-empty v-else description="暂无页面预览" />
                  </div>
                </el-col>
                <el-col :span="14">
                  <el-table :data="currentPageVisualBlocks" border height="360" @row-click="selectVisualBlock">
                    <el-table-column prop="page_number" label="页" width="58" />
                    <el-table-column prop="block_type" label="类型" width="110" />
                    <el-table-column prop="status" label="状态" width="96" />
                    <el-table-column prop="text" label="机器识别文本" min-width="220" show-overflow-tooltip />
                  </el-table>
                </el-col>
              </el-row>
            </el-tab-pane>

            <el-tab-pane label="2. 知识块闸门" name="knowledge">
              <div class="stage-heading">
                <div>
                  <span class="stage-kicker">步骤 02 · 人工决策</span>
                  <h3>知识块确认</h3>
                  <p>检查对象、动作和标准要求，确认可用于出题的可靠知识。</p>
                </div>
                <el-tag type="success" effect="plain">{{ confirmedBlockCount }} 个已确认</el-tag>
              </div>
              <div class="stage-toolbar">
                <el-select v-model="knowledgeStatusFilter" clearable placeholder="状态" @change="loadKnowledgeBlocks">
                  <el-option label="待审核" value="PENDING_REVIEW" />
                  <el-option label="已确认" value="CONFIRMED" />
                  <el-option label="已禁用" value="DISABLED" />
                </el-select>
                <el-select v-model="knowledgeQualityFilter" clearable placeholder="质量" @change="loadKnowledgeBlocks">
                  <el-option label="通过" value="PASS" />
                  <el-option label="警告" value="WARNING" />
                  <el-option label="失败" value="FAILED" />
                </el-select>
                <el-button :icon="MagicStick" :disabled="!selectedDocument" :loading="cleaningKnowledge" @click="cleanKnowledge">清洗知识块</el-button>
                <el-button type="success" :disabled="!selectedReviewableKnowledgeRows.length" @click="confirmSelectedBlocks">确认选中 {{ selectedReviewableKnowledgeRows.length || '' }}</el-button>
                <el-button type="warning" :disabled="!selectedKnowledgeRows.length" @click="disableSelectedBlocks">禁用选中 {{ selectedKnowledgeRows.length || '' }}</el-button>
              </div>
              <el-table v-loading="loadingKnowledgeBlocks" :data="knowledgeBlocks" border height="430" @selection-change="rows => selectedKnowledgeRows = rows">
                <el-table-column type="selection" width="42" />
                <el-table-column type="expand">
                  <template #default="{ row }">
                    <div class="evidence-detail">
                      <el-descriptions :column="2" border>
                        <el-descriptions-item label="来源页">第 {{ row.page_number || '-' }} 页</el-descriptions-item>
                        <el-descriptions-item label="来源视觉块">{{ (row.source_block_ids || []).join('、') || '-' }}</el-descriptions-item>
                        <el-descriptions-item label="原文片段" :span="2">{{ row.source_text || '-' }}</el-descriptions-item>
                        <el-descriptions-item label="视觉描述" :span="2">{{ row.visual_description || '-' }}</el-descriptions-item>
                        <el-descriptions-item label="bbox" :span="2">{{ formatJson(row.bbox) }}</el-descriptions-item>
                      </el-descriptions>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column prop="page_number" label="页" width="58" />
                <el-table-column prop="status" label="人工状态" width="110">
                  <template #default="{ row }"><el-tag :type="knowledgeStatusTag(row.status)" effect="plain">{{ knowledgeStatusText(row.status) }}</el-tag></template>
                </el-table-column>
                <el-table-column prop="quality_status" label="质量" width="96">
                  <template #default="{ row }"><el-tag :type="qualityTag(row.quality_status)" effect="plain">{{ qualityText(row.quality_status) }}</el-tag></template>
                </el-table-column>
                <el-table-column prop="inspection_object" label="对象" min-width="130" show-overflow-tooltip />
                <el-table-column prop="inspection_action" label="动作" min-width="130" show-overflow-tooltip />
                <el-table-column prop="standard" label="标准要求" min-width="260" show-overflow-tooltip />
                <el-table-column label="绑定图片" min-width="230">
                  <template #default="{ row }">
                    <div v-if="relatedImages(row).length" class="related-image-list">
                      <div v-for="image in relatedImages(row)" :key="image.referenceId || image.reference_id" class="related-image-item">
                        <el-image
                          class="related-image-thumb"
                          :src="image.imageUrl || image.image_url"
                          :preview-src-list="[image.imageUrl || image.image_url]"
                          fit="cover"
                          preview-teleported
                        />
                        <div class="related-image-meta">
                          <el-tag size="small" :type="bindingStatusTag(image.reviewStatus || image.review_status)">
                            {{ bindingStatusText(image.reviewStatus || image.review_status) }}
                          </el-tag>
                          <span class="binding-confidence">{{ formatConfidence(image.confidence) }}</span>
                          <div class="related-image-actions">
                            <el-button
                              link
                              type="success"
                              :disabled="(image.reviewStatus || image.review_status) === 'CONFIRMED'"
                              @click.stop="confirmImageBinding(image)"
                            >确认</el-button>
                            <el-button
                              link
                              type="danger"
                              :disabled="(image.reviewStatus || image.review_status) === 'REJECTED'"
                              @click.stop="rejectImageBinding(image)"
                            >驳回</el-button>
                          </div>
                        </div>
                      </div>
                    </div>
                    <span v-else class="muted-text">未绑定</span>
                  </template>
                </el-table-column>
                <el-table-column label="问题" min-width="180" show-overflow-tooltip>
                  <template #default="{ row }">{{ issueText(row) }}</template>
                </el-table-column>
                <el-table-column label="证据" width="82" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" @click="showKnowledgeSource(row)">看来源</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane label="3. 候选题闸门" name="candidates">
              <div class="stage-heading">
                <div>
                  <span class="stage-kicker">步骤 03 · 人工审核</span>
                  <h3>候选题审核</h3>
                  <p>按题型生成候选题，完成校验、编辑、批准和正式入库。</p>
                </div>
                <el-tag type="primary" effect="plain">{{ effectiveCandidateRows.length }} 道候选题</el-tag>
              </div>
              <div class="candidate-gate">
                <section class="candidate-prepare-grid">
                  <article class="candidate-prepare-card">
                    <div class="prepare-card-head">
                      <div>
                        <span class="prepare-eyebrow">文本候选题</span>
                        <strong>从已确认知识块生成</strong>
                      </div>
                      <el-tag type="primary" effect="plain">预计 {{ candidateSourceQuestionCount }} 题</el-tag>
                    </div>
                    <div class="prepare-metrics">
                      <span>已确认知识块 <b>{{ confirmedBlockCount }}</b></span>
                      <span>已有文本题 <b>{{ textCandidateCount }}</b></span>
                      <span>当前文本候选 <b>{{ textCandidateCount }}</b></span>
                    </div>
                    <div class="text-generation-controls">
                      <el-radio-group v-model="textGenerationForm.generationMode" size="small">
                        <el-radio-button v-for="mode in textGenerationModes" :key="mode.value" :value="mode.value">
                          {{ mode.label }}
                        </el-radio-button>
                      </el-radio-group>
                      <span class="mode-description">{{ selectedTextGenerationSpec.description }}</span>
                      <span class="question-count-label">出题难度</span>
                      <el-radio-group v-model="textGenerationForm.difficulty" size="small">
                        <el-radio-button value="STANDARD">标准</el-radio-button>
                        <el-radio-button v-if="textGenerationForm.generationMode === 'TEXT_BINARY_SINGLE'" value="EASY">简单</el-radio-button>
                      </el-radio-group>
                      <span v-if="textGenerationForm.generationMode !== 'TEXT_BINARY_SINGLE'" class="mode-description">简单模式当前仅支持文本二选一</span>
                      <span class="question-count-label">生成题数</span>
                      <el-input-number
                        v-model="textGenerationForm.maxCandidates"
                        size="small"
                        :min="minimumTextGenerationCount"
                        :max="maximumTextGenerationCount"
                        controls-position="right"
                      />
                    </div>
                    <div v-if="lastTextGenerationSummary" class="generation-summary">
                      <el-tag size="small" effect="plain">{{ textGenerationModeLabel(lastTextGenerationSummary.generationMode) }}</el-tag>
                      <el-tag size="small" effect="plain">{{ questionGenerationDifficultyLabel(lastTextGenerationSummary.difficulty) }}</el-tag>
                      <span>生成 {{ lastTextGenerationSummary.generatedCount }} 题</span>
                      <span>跳过 {{ lastTextGenerationSummary.skippedCount }} 题</span>
                      <span>失败 {{ lastTextGenerationSummary.failedCount }} 题</span>
                      <span>目标{{ lastTextGenerationSummary.targetReached ? '已达到' : '未达到' }}</span>
                      <span v-if="lastTextGenerationSummary.skipReasonText">原因：{{ lastTextGenerationSummary.skipReasonText }}</span>
                    </div>
                    <el-button
                      type="primary"
                      :disabled="!candidateSourceBlocks.length || candidateGenerationBusy"
                      :loading="generatingTextCandidates"
                      @click="generateCandidatesFromBlocks"
                    >
                      生成文本候选题
                    </el-button>
                  </article>

                  <article :class="['candidate-prepare-card', { warning: pendingImageReferences.length }]">
                    <div class="prepare-card-head">
                      <div>
                        <span class="prepare-eyebrow">图片候选题</span>
                        <strong>先确认图片绑定，再生成图片题</strong>
                      </div>
                      <el-tag :type="imageCandidateStageTagType" effect="plain">
                        {{ imageCandidateStageTagText }}
                      </el-tag>
                    </div>
                    <div class="prepare-metrics">
                      <span>待确认绑定 <b>{{ pendingImageReferences.length }}</b></span>
                      <span>可生成单元 <b>{{ imageCandidateScopeCount }}</b></span>
                      <span>当前图片题 <b>{{ imageCandidateCount }}</b></span>
                    </div>
                    <div class="text-generation-controls">
                      <el-radio-group v-model="imageGenerationForm.generationMode" size="small">
                        <el-radio-button v-for="mode in imageGenerationModes" :key="mode.value" :value="mode.value">
                          {{ mode.label }}
                        </el-radio-button>
                      </el-radio-group>
                      <span class="mode-description">{{ selectedImageGenerationSpec.description }}</span>
                      <span class="question-count-label">出题难度</span>
                      <el-radio-group v-model="imageGenerationForm.difficulty" size="small">
                        <el-radio-button value="STANDARD">标准</el-radio-button>
                        <el-radio-button v-if="imageGenerationForm.generationMode === 'IMAGE_BINARY_SINGLE'" value="EASY">简单</el-radio-button>
                      </el-radio-group>
                      <span v-if="imageGenerationForm.generationMode !== 'IMAGE_BINARY_SINGLE'" class="mode-description">简单模式当前仅支持图片二选一</span>
                      <span class="question-count-label">生成题数</span>
                      <el-input-number
                        v-model="imageGenerationForm.maxCandidates"
                        size="small"
                        :min="minimumImageGenerationCount"
                        :max="maximumImageGenerationCount"
                        controls-position="right"
                      />
                    </div>
                    <el-button
                      type="success"
                      :icon="Picture"
                      :disabled="candidateGenerationBusy || (!imageCandidateGenerationReferences.length && !pendingImageReferences.length && !imageCandidateCount)"
                      :loading="generatingImageCandidates || reviewingImageBindings"
                      @click="handleImageCandidatePrimaryAction"
                    >
                      {{ imageCandidateButtonText }}
                    </el-button>
                  </article>
                </section>

                <div class="candidate-filter-row">
                  <el-radio-group v-model="candidateKindFilter" size="small">
                    <el-radio-button value="all">全部题目</el-radio-button>
                    <el-radio-button value="text">文本题 {{ textCandidateCount }}</el-radio-button>
                    <el-radio-button value="image">图片题 {{ imageCandidateCount }}</el-radio-button>
                  </el-radio-group>
                  <el-radio-group v-model="candidateStatusFilter" size="small">
                    <el-radio-button value="all">全部状态</el-radio-button>
                    <el-radio-button value="pending">待审核 {{ pendingCandidateCount }}</el-radio-button>
                    <el-radio-button value="failed">校验失败 {{ failedCandidateCount }}</el-radio-button>
                    <el-radio-button value="approved">已批准 {{ approvedCount }}</el-radio-button>
                    <el-radio-button value="published">已入库 {{ publishedCount }}</el-radio-button>
                  </el-radio-group>
                  <el-button
                    v-if="metaStemCandidateRows.length"
                    :icon="MagicStick"
                    :loading="normalizingQuestionStems"
                    @click="normalizeExistingQuestionStems"
                  >
                    规范题干表述 {{ metaStemCandidateRows.length }}
                  </el-button>
                  <el-button size="small" type="danger" plain :disabled="!deletableFilteredCandidateRows.length" @click="deleteAllFilteredCandidates">
                    全部删除 {{ deletableFilteredCandidateRows.length || '' }}
                  </el-button>
                </div>

                <div v-if="selectedCandidateRows.length" class="candidate-selection-bar">
                  <span>已选 {{ selectedCandidateRows.length }} 题</span>
                  <el-button size="small" type="success" :disabled="!selectedApprovableCandidates.length" @click="approveSelectedCandidates">
                    批准 {{ selectedApprovableCandidates.length || '' }}
                  </el-button>
                  <el-button size="small" type="primary" :disabled="!selectedPublishableCandidates.length" @click="publishSelectedCandidates">
                    正式入库 {{ selectedPublishableCandidates.length || '' }}
                  </el-button>
                  <el-button size="small" type="warning" :disabled="!selectedRejectableCandidates.length" @click="openRejectDialog">
                    驳回 {{ selectedRejectableCandidates.length || '' }}
                  </el-button>
                  <el-button size="small" type="danger" :disabled="!selectedDeletableCandidates.length" @click="deleteSelectedCandidates">
                    删除所选 {{ selectedDeletableCandidates.length || '' }}
                  </el-button>
                </div>
              </div>

              <el-table
                v-loading="loadingCandidates"
                :data="filteredCandidateRows"
                border
                height="430"
                :empty-text="candidateEmptyText"
                @selection-change="rows => selectedCandidateRows = rows"
              >
                <el-table-column type="selection" width="42" />
                <el-table-column type="expand">
                  <template #default="{ row }">
                    <div class="evidence-detail candidate-evidence">
                      <div v-if="isImageToTextCandidate(row)" class="candidate-image-block">
                        <div class="section-title">
                          题干图片
                          <el-tag size="small" type="success" effect="plain">图片单选题 / IMAGE_TO_TEXT</el-tag>
                        </div>
                        <el-image
                          v-if="candidateImageUrl(row)"
                          class="candidate-image-preview"
                          :src="candidateImageUrl(row)"
                          :preview-src-list="[candidateImageUrl(row)]"
                          fit="contain"
                        />
                        <el-alert
                          v-else-if="imageEvidenceValue(row, 'imageStorageKey')"
                          type="warning"
                          :closable="false"
                          show-icon
                          title="图片证据已绑定，但当前预览 URL 未返回"
                        />
                        <el-alert
                          v-else
                          type="warning"
                          :closable="false"
                          show-icon
                          title="当前候选题未返回图片预览 URL"
                        />
                      </div>
                      <div class="section-title">选项与答案</div>
                      <el-tag v-for="option in row.options || []" :key="option.key" class="option-tag" :type="option.correct ? 'success' : 'info'">
                        {{ option.key }}. {{ option.content || option.text }}{{ option.correct ? '（正确）' : '' }}
                      </el-tag>
                      <div class="section-title">来源依据</div>
                      <el-descriptions :column="1" border>
                        <el-descriptions-item v-for="item in sourceEvidenceItems(row)" :key="evidenceKey(item)" :label="evidenceLabel(item)">
                          {{ item.sourceText || item.source_text || item.standard || '-' }}
                        </el-descriptions-item>
                      </el-descriptions>
                      <template v-if="isImageToTextCandidate(row)">
                        <div class="section-title">图片题来源证据</div>
                        <el-descriptions :column="2" border>
                          <el-descriptions-item label="知识块" :span="2">{{ imageEvidenceValue(row, 'sourceKnowledgeBlockId') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="图片绑定" :span="2">{{ imageEvidenceValue(row, 'sourceImageReferenceId') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="图片资产" :span="2">{{ imageEvidenceValue(row, 'sourceImageAssetId') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="图片位置" :span="2">{{ imageEvidenceValue(row, 'sourceImageOccurrenceId') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="页码">{{ imageEvidenceValue(row, 'pageNumber') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="置信度">{{ formatConfidence(imageEvidenceValue(row, 'bindingConfidence')) }}</el-descriptions-item>
                          <el-descriptions-item label="bbox" :span="2">{{ formatList(imageEvidenceValue(row, 'bboxNorm')) }}</el-descriptions-item>
                          <el-descriptions-item label="检验对象">{{ imageEvidenceValue(row, 'inspectionObject') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="标准">{{ imageEvidenceValue(row, 'standard') || '-' }}</el-descriptions-item>
                          <el-descriptions-item label="图片 Key" :span="2">{{ imageEvidenceValue(row, 'imageStorageKey') || '-' }}</el-descriptions-item>
                        </el-descriptions>
                      </template>
                      <div class="section-title">校验结果</div>
                      <div class="validation-groups">
                        <div v-for="group in validationGroups(row)" :key="group.title" class="validation-group">
                          <strong>{{ group.title }}：</strong>
                          <el-tag :type="group.passed ? 'success' : 'danger'" size="small">{{ group.passed ? '通过' : '失败' }}</el-tag>
                          <div v-for="issue in group.issues" :key="`${issue.code}-${issue.field}-${issue.message || issue.reason}`" class="issue-line">
                            {{ issue.field || '-' }} / {{ issue.code || '-' }}：{{ issue.message || issue.reason || '-' }}
                          </div>
                        </div>
                      </div>
                      <div class="section-title">模型与追溯</div>
                      <el-descriptions :column="2" border>
                        <el-descriptions-item label="Provider">{{ candidateMetadata(row).provider || '-' }}</el-descriptions-item>
                        <el-descriptions-item label="Prompt">{{ row.generation_prompt_version || '-' }}</el-descriptions-item>
                        <el-descriptions-item label="出题难度">{{ questionGenerationDifficultyLabel(candidateGenerationDifficulty(row)) }}</el-descriptions-item>
                        <el-descriptions-item label="知识块" :span="2">{{ formatList(candidateMetadata(row).knowledgeBlockIds || candidateMetadata(row).knowledge_block_ids) }}</el-descriptions-item>
                      </el-descriptions>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="候选题" min-width="260" show-overflow-tooltip>
                  <template #default="{ row }">
                    <div class="candidate-title-cell">
                      <div class="candidate-title-tags" v-if="isImageToTextCandidate(row)">
                        <el-tag size="small" type="success" effect="plain">图片单选题</el-tag>
                        <el-tag size="small" type="info" effect="plain">看图选标准</el-tag>
                        <el-tag size="small" :type="candidateGenerationDifficulty(row) === 'EASY' ? 'warning' : 'info'" effect="plain">
                          {{ questionGenerationDifficultyLabel(candidateGenerationDifficulty(row)) }}
                        </el-tag>
                      </div>
                      <div class="candidate-title-tags" v-else>
                        <el-tag size="small" type="primary" effect="plain">{{ candidateQuestionTypeText(row) }}</el-tag>
                        <el-tag size="small" :type="candidateGenerationDifficulty(row) === 'EASY' ? 'warning' : 'info'" effect="plain">
                          {{ questionGenerationDifficultyLabel(candidateGenerationDifficulty(row)) }}
                        </el-tag>
                        <el-tag v-if="candidateRequiredSelectionText(row)" size="small" type="info" effect="plain">
                          {{ candidateRequiredSelectionText(row) }}
                        </el-tag>
                      </div>
                      <span>{{ row.stem || '-' }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="选项" min-width="260" show-overflow-tooltip>
                  <template #default="{ row }">
                    <div class="candidate-option-summary">
                      <strong>{{ candidateOptionRuleText(row) }}</strong>
                      <span>{{ optionSummary(row) }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column prop="status" label="人工状态" width="110">
                  <template #default="{ row }"><el-tag :type="candidateStatusTag(row.status)" effect="plain">{{ candidateStatusText(row.status) }}</el-tag></template>
                </el-table-column>
                <el-table-column prop="validation_status" label="校验" width="92">
                  <template #default="{ row }"><el-tag :type="validationStatusTag(row.validation_status)" effect="plain">{{ validationStatusText(row.validation_status) }}</el-tag></template>
                </el-table-column>
                <el-table-column label="操作" width="260" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" :disabled="row.status === 'PUBLISHED'" @click="openEditCandidate(row)">编辑</el-button>
                    <el-button link type="primary" :disabled="row.validation_status !== 'FAILED'" @click="repairCandidate(row)">修复</el-button>
                    <el-button link type="success" :disabled="row.status !== 'PENDING_REVIEW' || row.validation_status !== 'PASSED'" @click="approveCandidate(row)">批准</el-button>
                    <el-button link type="primary" :disabled="row.status !== 'APPROVED'" @click="publishCandidate(row)">入库</el-button>
                    <el-button
                      link
                      type="danger"
                      :disabled="!isDeletableCandidate(row)"
                      :title="isDeletableCandidate(row) ? '删除候选题；已入库但未组卷的题会同步移出题库' : '当前候选题不能删除'"
                      @click="deleteCandidate(row)"
                    >删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane label="4. 试卷预览" name="dispatch">
              <div class="stage-heading">
                <div>
                  <span class="stage-kicker">步骤 04 · 组卷准备</span>
                  <h3>试卷预览</h3>
                  <p>从已入库题目中配置试卷内容、分值和作答顺序。</p>
                </div>
                <el-tag type="success" effect="plain">{{ publishedCandidateRows.length }} 道可组卷</el-tag>
              </div>
              <div class="dispatch-panel">
                <el-alert type="success" :closable="false" show-icon title="这里只生成试卷草稿并进入预览/编辑；考试下发继续在试卷管理和考试下发页面完成。" />
                <el-descriptions :column="5" border>
                  <el-descriptions-item label="组卷内容">{{ paperQuestionScopeText }}</el-descriptions-item>
                  <el-descriptions-item label="可组卷题目">{{ availablePaperQuestionCount }}</el-descriptions-item>
                  <el-descriptions-item label="当前题量">{{ paperQuestionRows.length }}</el-descriptions-item>
                  <el-descriptions-item label="总分">{{ dispatchTotalScore }}</el-descriptions-item>
                  <el-descriptions-item label="已入库题">{{ publishedCount }}</el-descriptions-item>
                </el-descriptions>
                <el-table :data="paperQuestionRows" border height="220" empty-text="暂无符合题型的已入库题目">
                  <el-table-column label="将进入试卷的题目" min-width="300">
                    <template #default="{ row }">
                      <div class="dispatch-question-cell">
                        <div v-if="isImageToTextCandidate(row)" class="dispatch-question-tags">
                          <el-tag size="small" type="success" effect="plain">图片单选题</el-tag>
                          <el-tag size="small" type="info" effect="plain">看图选标准</el-tag>
                        </div>
                        <el-image
                          v-if="candidateImageUrl(row)"
                          class="dispatch-question-image"
                          :src="candidateImageUrl(row)"
                          :preview-src-list="[candidateImageUrl(row)]"
                          fit="contain"
                          preview-teleported
                        >
                          <template #error>
                            <div class="dispatch-image-error">图片加载失败</div>
                          </template>
                        </el-image>
                        <el-alert
                          v-else-if="isImageToTextCandidate(row) && imageEvidenceValue(row, 'imageStorageKey')"
                          type="warning"
                          :closable="false"
                          show-icon
                          title="图片证据已绑定，但当前预览 URL 未返回"
                        />
                        <div v-else class="dispatch-question-tags">
                          <el-tag size="small" type="primary" effect="plain">{{ candidateQuestionTypeText(row) }}</el-tag>
                          <el-tag v-if="candidateRequiredSelectionText(row)" size="small" type="info" effect="plain">
                            {{ candidateRequiredSelectionText(row) }}
                          </el-tag>
                        </div>
                        <div class="dispatch-question-stem">{{ row.stem || '-' }}</div>
                      </div>
                    </template>
                  </el-table-column>
                  <el-table-column label="答案" width="100">
                    <template #default="{ row }">{{ (row.correct_answers || []).join('、') || '-' }}</template>
                  </el-table-column>
                  <el-table-column label="题型" width="120">
                    <template #default="{ row }">{{ candidateQuestionTypeText(row) }}</template>
                  </el-table-column>
                  <el-table-column label="正式题 ID" min-width="180" show-overflow-tooltip>
                    <template #default="{ row }">{{ row.published_question_id || row.publishedQuestionId }}</template>
                  </el-table-column>
                </el-table>
                <el-form :model="dispatchForm" label-width="100px" class="dispatch-form">
                  <el-form-item label="试卷名称"><el-input v-model="dispatchForm.paperName" /></el-form-item>
                  <el-form-item label="所属车间">
                    <el-select v-model="dispatchForm.workshopId" :disabled="Boolean(selectedTask?.workshop_id)">
                      <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="组卷内容" class="dispatch-mode-field">
                    <el-radio-group v-model="dispatchForm.questionMode">
                      <el-radio-button value="all">混合题目（{{ publishedCount }}）</el-radio-button>
                      <el-radio-button value="image">图片单选题（{{ publishedImageCount }}）</el-radio-button>
                      <el-radio-button value="text">文本题（{{ publishedTextCount }}）</el-radio-button>
                    </el-radio-group>
                    <div class="dispatch-mode-help">文本题可包含二选一、四选二和历史四选一；四选二会保留“选 2 项”的快照规则。</div>
                  </el-form-item>
                  <div class="form-grid">
                    <el-form-item v-if="dispatchForm.questionMode !== 'image'" label="文本题数量">
                      <el-input-number v-model="dispatchForm.textQuestionCount" :min="0" :max="publishedTextCount" />
                    </el-form-item>
                    <el-form-item v-if="dispatchForm.questionMode !== 'text'" label="图片题数量">
                      <el-input-number v-model="dispatchForm.imageQuestionCount" :min="0" :max="publishedImageCount" />
                    </el-form-item>
                    <el-form-item label="每题分值"><el-input-number v-model="dispatchForm.scorePerQuestion" :min="0.5" :step="0.5" /></el-form-item>
                    <el-form-item label="合格分"><el-input-number v-model="dispatchForm.passingScore" :min="0" :max="dispatchTotalScore || 10000" /></el-form-item>
                  </div>
                  <el-form-item label="试卷设置">
                    <el-checkbox v-model="dispatchForm.shuffleQuestions">打乱题目</el-checkbox>
                    <el-checkbox v-model="dispatchForm.shuffleOptions">打乱选项</el-checkbox>
                  </el-form-item>
                  <el-form-item>
                    <el-button type="primary" :disabled="!canCreatePaperDraft" :loading="creatingPaperDraft" @click="createPaperDraft">
                      生成试卷草稿并预览
                    </el-button>
                  </el-form-item>
                </el-form>
              </div>
            </el-tab-pane>
          </el-tabs>
        </main>
      </div>
    </template>

    <el-dialog v-model="rejectVisible" title="驳回候选题" width="520px">
      <el-form :model="rejectForm" label-width="90px">
        <el-form-item label="原因类型">
          <el-select v-model="rejectForm.rejectionCode">
            <el-option label="题干不清晰" value="STEM_UNCLEAR" />
            <el-option label="正确答案不准确" value="ANSWER_INACCURATE" />
            <el-option label="错误选项不合适" value="DISTRACTOR_BAD" />
            <el-option label="来源依据不足" value="EVIDENCE_INSUFFICIENT" />
            <el-option label="其他" value="OTHER" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明"><el-input v-model="rejectForm.rejectionReason" type="textarea" :rows="4" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectVisible = false">取消</el-button>
        <el-button type="warning" @click="rejectSelectedCandidates">确认驳回</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="editCandidateVisible" title="编辑候选题" width="760px">
      <el-form :model="editCandidateForm" label-width="90px" class="candidate-edit-form">
        <el-form-item label="题型模式">
          <div class="candidate-edit-mode">
            <el-tag type="primary" effect="plain">{{ candidateQuestionTypeText(editingCandidate || {}) }}</el-tag>
            <span>{{ candidateOptionRuleText(editingCandidate || {}) }}</span>
          </div>
        </el-form-item>
        <el-form-item label="题干">
          <el-input v-model="editCandidateForm.stem" type="textarea" :rows="3" maxlength="500" show-word-limit />
        </el-form-item>
        <el-form-item label="选项">
          <div class="candidate-edit-options">
            <div v-for="option in editCandidateForm.options" :key="option.key" class="candidate-edit-option">
              <span class="candidate-edit-option-key">{{ option.key }}</span>
              <el-input v-model="option.content" maxlength="240" show-word-limit />
            </div>
          </div>
        </el-form-item>
        <el-form-item label="正确答案">
          <el-radio-group
            v-if="editingCandidateSpec?.correctAnswerCount === 1"
            v-model="editCandidateCorrectSingle"
            class="candidate-answer-group"
          >
            <el-radio v-for="option in editCandidateForm.options" :key="option.key" :value="option.key">
              {{ option.key }}
            </el-radio>
          </el-radio-group>
          <div v-else class="candidate-answer-group">
            <el-checkbox-group v-model="editCandidateForm.correctKeys" :max="editingCandidateSpec?.correctAnswerCount || undefined">
              <el-checkbox v-for="option in editCandidateForm.options" :key="option.key" :value="option.key">
                {{ option.key }}
              </el-checkbox>
            </el-checkbox-group>
            <span class="candidate-answer-count">
              已选 {{ editCandidateForm.correctKeys.length }} / {{ editingCandidateSpec?.correctAnswerCount || '-' }}
            </span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editCandidateVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingCandidateEdit" @click="saveCandidateEdit">保存并校验</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="attachDocumentVisible" title="关联已有培训资料" width="720px">
      <el-table :data="attachableDocuments" border height="360" empty-text="暂无可关联资料">
        <el-table-column prop="title" label="资料名称" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">{{ row.title || row.original_filename || '-' }}</template>
        </el-table-column>
        <el-table-column prop="file_type" label="类型" width="90" />
        <el-table-column prop="file_version" label="版本" width="120">
          <template #default="{ row }">{{ row.file_version || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button size="small" type="primary" :loading="attachingDocumentId === row.id" @click="attachExistingDocument(row)">
              关联
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleClose, DataAnalysis, Expand, Fold, MagicStick, Picture, Plus, Refresh, Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  approveQuestionGenerationTaskCandidate,
  attachExistingQuestionGenerationTaskDocument,
  batchApproveQuestionGenerationTaskCandidates,
  batchConfirmKnowledgeBlocks,
  batchDeleteQuestionGenerationTaskCandidates,
  batchDisableKnowledgeBlocks,
  batchPublishQuestionGenerationTaskCandidates,
  batchRejectQuestionGenerationTaskCandidates,
  cancelSourceDocumentParseTask,
  cleanKnowledgeBlocks,
  confirmSourceDocumentImageKnowledgeBinding,
  createPaperVersion,
  deleteQuestionGenerationTaskCandidate,
  editQuestionGenerationTaskCandidate,
  extractSourceDocumentImageAssets,
  generateImageCandidatesFromAssets,
  generateFromKnowledgeBlocks,
  getQuestionGenerationTask,
  importExcelKnowledgeBlocks,
  getSourceDocumentParseTask,
  listPositions,
  listQuestionGenerationTaskCandidates,
  listQuestionGenerationTaskDocuments,
  listQuestionGenerationTasks,
  listSourceDocumentImageAssets,
  listSourceDocumentKnowledgeBlocks,
  listSourceDocumentVisualBlocks,
  listTeams,
  listTrainingDocuments,
  listWorkers,
  listWorkshops,
  normalizeQuestionGenerationTaskStems,
  parseSourceDocumentV2,
  publishQuestionGenerationTaskCandidate,
  repairQuestionGenerationTaskCandidate,
  rejectSourceDocumentImageKnowledgeBinding,
  uploadQuestionGenerationTaskDocument,
  validateQuestionGenerationTaskCandidate,
} from '@/api'
import {
  candidateGenerationModeSpecs,
  formatDateTime,
  imageGenerationModeSpecs,
  questionGenerationDifficultyLabel,
  questionDisplayTypeLabel,
  questionRequiredSelectionText,
  skipReasonLabel,
  textGenerationModeLabel,
  textGenerationModeSpecs,
} from '@/utils/display'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const loadingDocuments = ref(false)
const loadingKnowledgeBlocks = ref(false)
const loadingCandidates = ref(false)
const loadingImageAssets = ref(false)
const extractingImageAssets = ref(false)
const cleaningKnowledge = ref(false)
const generatingTextCandidates = ref(false)
const generatingImageCandidates = ref(false)
const reviewingImageBindings = ref(false)
const normalizingQuestionStems = ref(false)
const cancellingParseTask = ref(false)
const parsingDocumentId = ref('')
const uploadingDocument = ref(false)
const importingExcelBlocks = ref(false)
const attachingDocument = ref(false)
const attachingDocumentId = ref('')
const attachDocumentVisible = ref(false)
const creatingPaperDraft = ref(false)
const tasks = ref([])
const documents = ref([])
const workshops = ref([])
const teams = ref([])
const positions = ref([])
const workers = ref([])
const selectedTaskId = ref('')
const selectedTask = ref(null)
const taskLoadError = ref('')
const taskDocuments = ref([])
const selectedDocumentId = ref('')
const selectedVisualPageNumber = ref(null)
const selectedVisualBlock = ref(null)
const visualPages = ref([])
const visualBlocks = ref([])
const visualParseTask = ref(null)
const knowledgeBlocks = ref([])
const candidates = ref([])
const imageAssets = ref([])
const selectedKnowledgeRows = ref([])
const selectedCandidateRows = ref([])
const knowledgeStatusFilter = ref('')
const knowledgeQualityFilter = ref('')
const candidateKindFilter = ref('all')
const candidateStatusFilter = ref('all')
const activeStage = ref('parse')
const resourcePanelCollapsed = ref(false)
const rejectVisible = ref(false)
const rejectForm = reactive({ rejectionCode: 'OTHER', rejectionReason: '' })
const textGenerationModes = [
  textGenerationModeSpecs.TEXT_BINARY_SINGLE,
  textGenerationModeSpecs.TEXT_FOUR_CHOOSE_TWO,
]
const textGenerationForm = reactive({
  generationMode: 'TEXT_BINARY_SINGLE',
  difficulty: 'STANDARD',
  maxCandidates: 10,
})
const imageGenerationModes = [
  imageGenerationModeSpecs.IMAGE_BINARY_SINGLE,
  imageGenerationModeSpecs.IMAGE_FOUR_CHOOSE_TWO,
]
const imageGenerationForm = reactive({
  generationMode: 'IMAGE_BINARY_SINGLE',
  difficulty: 'STANDARD',
  maxCandidates: 10,
})
const lastTextGenerationSummary = ref(null)
const editCandidateVisible = ref(false)
const editingCandidate = ref(null)
const savingCandidateEdit = ref(false)
const editCandidateForm = reactive({
  stem: '',
  options: [],
  correctKeys: [],
})
const dispatchForm = reactive({
  paperName: '',
  workshopId: '',
  questionType: 'mixed',
  questionMode: 'all',
  textQuestionCount: 0,
  imageQuestionCount: 0,
  scorePerQuestion: 5,
  passingScore: 60,
  shuffleQuestions: true,
  shuffleOptions: true,
})

const selectedDocument = computed(() => taskDocuments.value.find(item => item.id === selectedDocumentId.value) || null)
const attachedTrainingDocumentIds = computed(() => new Set(
  taskDocuments.value
    .map(item => item.metadata?.attachedFromTrainingDocumentId || item.metadata_json?.attachedFromTrainingDocumentId)
    .filter(Boolean),
))
const attachableDocuments = computed(() =>
  documents.value.filter(item => {
    if (item.v2_compatible === false || String(item.file_type || '').toLowerCase() !== 'pdf') return false
    if (attachedTrainingDocumentIds.value.has(item.id)) return false
    if (!selectedTask.value?.workshop_id || !item.workshop_id) return true
    return item.workshop_id === selectedTask.value.workshop_id
  }),
)
const parsedDocumentCount = computed(() => taskDocuments.value.filter(item => ['PARSED', 'V2_PARSED'].includes(item.status)).length)
const currentVisualPage = computed(() => {
  if (selectedVisualPageNumber.value) {
    return visualPages.value.find(item => item.page_number === selectedVisualPageNumber.value) || visualPages.value[0] || null
  }
  return visualPages.value[0] || null
})
const currentPageVisualBlocks = computed(() => {
  if (!selectedVisualPageNumber.value) return visualBlocks.value
  return visualBlocks.value.filter(item => item.page_number === selectedVisualPageNumber.value)
})
const visibleImageAssets = computed(() => {
  if (!selectedVisualPageNumber.value) return imageAssets.value
  return imageAssets.value.filter(item => (item.page_numbers || item.pageNumbers || []).includes(selectedVisualPageNumber.value))
})
const confirmedBlockRows = computed(() => knowledgeBlocks.value.filter(item => item.status === 'CONFIRMED'))
const confirmedBlockCount = computed(() => confirmedBlockRows.value.length)
const selectedReviewableKnowledgeRows = computed(() =>
  selectedKnowledgeRows.value.filter(item => item.status === 'PENDING_REVIEW' && item.quality_status !== 'FAILED'),
)
const effectiveCandidateRows = computed(() => {
  const rowsBySource = new Map()
  const priority = { PUBLISHED: 5, APPROVED: 4, PENDING_REVIEW: 3, VALIDATING: 2, FAILED: 1, REJECTED: 0 }
  for (const row of candidates.value) {
    const key = candidateIdentityKey(row)
    const current = rowsBySource.get(key)
    const rowPriority = priority[row.status] ?? 0
    const currentPriority = priority[current?.status] ?? -1
    if (!current || rowPriority > currentPriority || (rowPriority === currentPriority && String(row.created_at || '') > String(current.created_at || ''))) {
      rowsBySource.set(key, row)
    }
  }
  return [...rowsBySource.values()]
})
const metaStemCandidateRows = computed(() => candidates.value.filter(item => hasMetaStemWording(item.stem)))
function textQuestionTargetForBlock(block) {
  const source = String(block.standard || block.acceptance_criteria || block.source_text || '')
  const clauses = new Set(source.split(/[；;。，,\n]+/).map(item => item.replace(/[\s,，。；;:：\-—_()（）[\]【】]/g, '').toLowerCase()).filter(item => item.length >= 2))
  return Math.max(1, Math.min(3, clauses.size))
}

const coveredTextCandidateCounts = computed(() => {
  const counts = new Map()
  const generationMode = String(textGenerationForm.generationMode || '')
  const difficulty = String(textGenerationForm.difficulty || 'STANDARD')
  for (const row of candidates.value) {
    if (!isImageToTextCandidate(row) && isUsableCandidate(row)) {
      if (generationMode && row.generation_mode !== generationMode) continue
      if (candidateGenerationDifficulty(row) !== difficulty) continue
      candidateKnowledgeBlockIds(row).forEach(id => counts.set(id, (counts.get(id) || 0) + 1))
    }
  }
  return counts
})
watch(
  () => textGenerationForm.generationMode,
  generationMode => {
    if (generationMode !== 'TEXT_BINARY_SINGLE') textGenerationForm.difficulty = 'STANDARD'
  },
)
watch(
  () => imageGenerationForm.generationMode,
  generationMode => {
    if (generationMode !== 'IMAGE_BINARY_SINGLE') imageGenerationForm.difficulty = 'STANDARD'
  },
)
const coveredTextCandidateBlockIds = computed(() => {
  const ids = new Set()
  for (const block of confirmedBlockRows.value) {
    if ((coveredTextCandidateCounts.value.get(String(block.id)) || 0) >= 1) ids.add(String(block.id))
  }
  return ids
})
const candidateSourceBlocks = computed(() => {
  const selectedConfirmed = selectedKnowledgeRows.value.filter(item => item.status === 'CONFIRMED')
  return selectedConfirmed.length ? selectedConfirmed : confirmedBlockRows.value
})
const candidateSourceQuestionCount = computed(() => candidateSourceBlocks.value.reduce((total, block) => (
  total + Math.max(0, textQuestionTargetForBlock(block) - (coveredTextCandidateCounts.value.get(String(block.id)) || 0))
), 0))
const candidateSourceBlockCount = computed(() => candidateSourceBlocks.value.length)
const uncoveredTextSourceBlockCount = computed(() => candidateSourceBlocks.value.filter(item => (
  !coveredTextCandidateBlockIds.value.has(String(item.id))
)).length)
const selectedTextGenerationSpec = computed(() =>
  textGenerationModeSpecs[textGenerationForm.generationMode] || textGenerationModeSpecs.TEXT_BINARY_SINGLE,
)
const selectedImageGenerationSpec = computed(() =>
  imageGenerationModeSpecs[imageGenerationForm.generationMode] || imageGenerationModeSpecs.IMAGE_BINARY_SINGLE,
)
const textGenerationTargetCount = computed(() => {
  const count = Number(textGenerationForm.maxCandidates) || minimumTextGenerationCount.value
  return Math.max(minimumTextGenerationCount.value, Math.min(maximumTextGenerationCount.value, count))
})
const minimumTextGenerationCount = computed(() => Math.max(1, Math.min(100, uncoveredTextSourceBlockCount.value || 1)))
const maximumTextGenerationCount = computed(() => Math.max(minimumTextGenerationCount.value, 100))
watch(
  () => [minimumTextGenerationCount.value, maximumTextGenerationCount.value],
  ([minimumCount, maximumCount]) => {
    const current = Number(textGenerationForm.maxCandidates)
    if (!Number.isFinite(current) || current < minimumCount) {
      textGenerationForm.maxCandidates = minimumCount
    } else if (current > maximumCount) {
      textGenerationForm.maxCandidates = maximumCount
    }
  },
  { immediate: true },
)
const editingCandidateSpec = computed(() => {
  const modeSpec = candidateModeSpec(editingCandidate.value)
  if (modeSpec) return modeSpec
  const type = normalizeQuestionType(editingCandidate.value?.question_type)
  const requiredSelectionCount = editingCandidate.value?.required_selection_count
    ?? editingCandidate.value?.requiredSelectionCount
    ?? (type === 'single_choice' ? 1 : undefined)
  return {
    value: editingCandidate.value?.generation_mode || '',
    label: questionDisplayTypeLabel(editingCandidate.value || {}),
    questionType: type || 'single_choice',
    optionCount: editCandidateForm.options.length,
    correctAnswerCount: type === 'single_choice' ? 1 : (requiredSelectionCount || editCandidateForm.correctKeys.length || 1),
    requiredSelectionCount,
  }
})
const editCandidateCorrectSingle = computed({
  get: () => editCandidateForm.correctKeys[0] || '',
  set: value => {
    editCandidateForm.correctKeys = value ? [value] : []
  },
})
const allImageReferences = computed(() => {
  const references = new Map()
  for (const block of knowledgeBlocks.value) {
    for (const image of relatedImages(block)) {
      const referenceId = String(image.referenceId || image.reference_id || '')
      if (referenceId) references.set(referenceId, image)
    }
  }
  return [...references.values()]
})
const pendingImageReferences = computed(() => allImageReferences.value.filter(
  image => (image.reviewStatus || image.review_status) === 'PENDING_REVIEW',
))
const imageCandidateReferences = computed(() => {
  const selectedConfirmed = selectedKnowledgeRows.value.filter(item => item.status === 'CONFIRMED')
  const blocks = selectedConfirmed.length ? selectedConfirmed : confirmedBlockRows.value
  const references = new Map()
  for (const block of blocks) {
    for (const image of block.relatedImages || block.related_images || []) {
      const reviewStatus = image.reviewStatus || image.review_status
      const referenceId = String(image.referenceId || image.reference_id || '')
      if (reviewStatus === 'CONFIRMED' && referenceId) {
        references.set(referenceId, { ...image, referenceId, knowledgeBlockId: String(block.id) })
      }
    }
  }
  return [...references.values()]
})
const imageCandidateGenerationReferences = computed(() => imageCandidateReferences.value)
const imageCandidateScopeCount = computed(() => new Set(
  imageCandidateGenerationReferences.value.map(item => String(
    item.imageOccurrenceId || item.image_occurrence_id || item.imageAssetId || item.image_asset_id || item.referenceId,
  )),
).size)
const imageGenerationTargetCount = computed(() => {
  const count = Number(imageGenerationForm.maxCandidates) || minimumImageGenerationCount.value
  return Math.max(minimumImageGenerationCount.value, Math.min(maximumImageGenerationCount.value, count))
})
const minimumImageGenerationCount = computed(() => Math.max(1, Math.min(100, imageCandidateScopeCount.value || 1)))
const maximumImageGenerationCount = computed(() => Math.max(
  minimumImageGenerationCount.value,
  Math.min(100, (imageCandidateScopeCount.value || 1) * 3),
))
watch(
  () => [minimumImageGenerationCount.value, maximumImageGenerationCount.value],
  ([minimumCount, maximumCount]) => {
    const current = Number(imageGenerationForm.maxCandidates)
    if (!Number.isFinite(current) || current < minimumCount) {
      imageGenerationForm.maxCandidates = minimumCount
    } else if (current > maximumCount) {
      imageGenerationForm.maxCandidates = maximumCount
    }
  },
  { immediate: true },
)
const approvedCount = computed(() => effectiveCandidateRows.value.filter(item => item.status === 'APPROVED').length)
const imageCandidateCount = computed(() => effectiveCandidateRows.value.filter(isImageToTextCandidate).length)
const textCandidateCount = computed(() => effectiveCandidateRows.value.filter(item => !isImageToTextCandidate(item)).length)
const pendingCandidateCount = computed(() => effectiveCandidateRows.value.filter(item => item.status === 'PENDING_REVIEW').length)
const failedCandidateCount = computed(() => effectiveCandidateRows.value.filter(item => item.validation_status === 'FAILED').length)
const publishedCandidateRows = computed(() => {
  const seenQuestions = new Set()
  const seenSources = new Set()
  return candidates.value.filter(item => {
    const questionId = item.published_question_id || item.publishedQuestionId
    const sourceKey = candidateIdentityKey(item)
    if (item.status !== 'PUBLISHED' || !questionId || seenQuestions.has(questionId) || seenSources.has(sourceKey)) return false
    seenQuestions.add(questionId)
    seenSources.add(sourceKey)
    return true
  })
})
const publishedCount = computed(() => publishedCandidateRows.value.length)
const paperTypeCandidateRows = computed(() => publishedCandidateRows.value)
const publishedImageRows = computed(() => paperTypeCandidateRows.value.filter(isImageToTextCandidate))
const publishedTextRows = computed(() => paperTypeCandidateRows.value.filter(item => !isImageToTextCandidate(item)))
const publishedImageCount = computed(() => publishedImageRows.value.length)
const publishedTextCount = computed(() => publishedTextRows.value.length)
const selectedApprovableCandidates = computed(() =>
  selectedCandidateRows.value.filter(item => item.status === 'PENDING_REVIEW' && item.validation_status === 'PASSED'),
)
const selectedPublishableCandidates = computed(() => selectedCandidateRows.value.filter(item => item.status === 'APPROVED'))
const selectedRejectableCandidates = computed(() => selectedCandidateRows.value.filter(item => item.status !== 'PUBLISHED'))
const selectedDeletableCandidates = computed(() => selectedCandidateRows.value.filter(isDeletableCandidate))
const candidateGenerationBusy = computed(() =>
  generatingTextCandidates.value || generatingImageCandidates.value || reviewingImageBindings.value,
)
const filteredCandidateRows = computed(() => effectiveCandidateRows.value.filter(row => {
  if (candidateKindFilter.value === 'image' && !isImageToTextCandidate(row)) return false
  if (candidateKindFilter.value === 'text' && isImageToTextCandidate(row)) return false
  if (candidateStatusFilter.value === 'pending' && row.status !== 'PENDING_REVIEW') return false
  if (candidateStatusFilter.value === 'failed' && row.validation_status !== 'FAILED') return false
  if (candidateStatusFilter.value === 'approved' && row.status !== 'APPROVED') return false
  if (candidateStatusFilter.value === 'published' && row.status !== 'PUBLISHED') return false
  return true
}))
const deletableFilteredCandidateRows = computed(() => filteredCandidateRows.value.filter(isDeletableCandidate))
const imageCandidateButtonText = computed(() => {
  if (pendingImageReferences.value.length) return '去确认图片绑定并生成'
  if (imageCandidateGenerationReferences.value.length) return '生成图片候选题'
  if (imageCandidateCount.value) return '查看图片候选题'
  return '暂无可生成图片题'
})
const imageCandidateStageTagType = computed(() => {
  if (pendingImageReferences.value.length) return 'warning'
  if (imageCandidateGenerationReferences.value.length) return 'success'
  if (imageCandidateCount.value) return 'info'
  return 'info'
})
const imageCandidateStageTagText = computed(() => {
  if (pendingImageReferences.value.length) return `${pendingImageReferences.value.length} 条待确认`
  if (imageCandidateGenerationReferences.value.length) return `${imageCandidateScopeCount.value} 个单元可生成`
  if (imageCandidateCount.value) return '已有候选题'
  return '暂无可生成'
})
const candidateEmptyText = computed(() => {
  if (!effectiveCandidateRows.value.length) {
    if (pendingImageReferences.value.length) return '当前没有候选题，请先确认图片绑定，或生成文本候选题'
    if (candidateSourceBlocks.value.length || imageCandidateGenerationReferences.value.length) return '当前没有候选题，可从上方生成文本或图片候选题'
    return '暂无候选题'
  }
  if (candidateKindFilter.value === 'image' && imageCandidateCount.value && candidateStatusFilter.value !== 'all') {
    return '当前图片题在所选状态下为空，请切换到“全部状态”查看现有图片题'
  }
  return '当前筛选条件下暂无候选题'
})
const paperScopeCandidateRows = computed(() => {
  if (dispatchForm.questionMode === 'image') return publishedImageRows.value
  if (dispatchForm.questionMode === 'text') return publishedTextRows.value
  return paperTypeCandidateRows.value
})
const availablePaperQuestionCount = computed(() => paperScopeCandidateRows.value.length)
const paperQuestionRows = computed(() => {
  const textRows = publishedTextRows.value.slice(0, Number(dispatchForm.textQuestionCount) || 0)
  const imageRows = publishedImageRows.value.slice(0, Number(dispatchForm.imageQuestionCount) || 0)
  if (dispatchForm.questionMode === 'image') return imageRows
  if (dispatchForm.questionMode === 'text') return textRows
  return [...textRows, ...imageRows]
})
const paperQuestionScopeText = computed(() => ({ all: '混合题目', image: '图片单选题', text: '文本题' }[dispatchForm.questionMode] || '混合题目'))
const dispatchTotalScore = computed(() =>
  Number((paperQuestionRows.value.length * (Number(dispatchForm.scorePerQuestion) || 0)).toFixed(2)),
)
const canCreatePaperDraft = computed(() =>
  Boolean(paperQuestionRows.value.length && dispatchForm.paperName && dispatchForm.workshopId && dispatchForm.passingScore <= dispatchTotalScore.value),
)
const nextAction = computed(() => {
  if (!taskDocuments.value.length) return { title: '补充资料', detail: '在左侧上传资料或关联已有资料' }
  if (!knowledgeBlocks.value.length) return { title: '解析资料', detail: '运行视觉解析 V2，得到机器结构化结果' }
  if (!confirmedBlockCount.value) return { title: '确认知识块', detail: '人工选择可信知识块，确认后才允许出题' }
  if (pendingImageReferences.value.length) return { title: '确认图片绑定', detail: `${pendingImageReferences.value.length} 条图片绑定待人工确认` }
  if (!effectiveCandidateRows.value.length || candidateSourceBlocks.value.length || imageCandidateGenerationReferences.value.length) {
    return { title: '生成候选题', detail: '从已确认知识块和图片绑定生成待审题目' }
  }
  if (!publishedCount.value) return { title: '审核入库', detail: '批准候选题并发布到正式题库' }
  return { title: '生成试卷草稿', detail: '选择题型与题量，进入试卷预览后再发布下发' }
})
const parseTaskProgressPercent = computed(() => Number(visualParseTask.value?.progressPercent ?? visualParseTask.value?.progress_percent ?? 0))
const parseTaskTotalPages = computed(() => Number(visualParseTask.value?.totalPages ?? visualParseTask.value?.total_pages ?? 0))
const parseTaskProcessedPages = computed(() => Number(visualParseTask.value?.processedPages ?? visualParseTask.value?.processed_pages ?? 0))
const parseTaskMetadata = computed(() => visualParseTask.value?.metadata || {})
const isParseTaskRunning = computed(() => ['PENDING', 'RUNNING'].includes(visualParseTask.value?.status))
const isParseTaskCancelRequested = computed(() =>
  Boolean(parseTaskMetadata.value.cancel_requested || parseTaskMetadata.value.cancelRequested || visualParseTask.value?.status === 'CANCELLED'),
)
const parseTaskCurrentPage = computed(() => Number(parseTaskMetadata.value.current_page ?? parseTaskProcessedPages.value))
const parseTaskCurrentAttempt = computed(() => Number(parseTaskMetadata.value.current_attempt ?? 1))
const parseTaskMaxAttempts = computed(() => Number(parseTaskMetadata.value.max_attempts ?? 1))
const parseTaskSucceededPages = computed(() => Number(parseTaskMetadata.value.succeeded_pages ?? parseTaskMetadata.value.success_page_count ?? 0))
const parseTaskFailedPages = computed(() => Number(parseTaskMetadata.value.failed_pages ?? parseTaskMetadata.value.failed_page_count ?? 0))
const parseTaskStatusMessage = computed(() => parseTaskMetadata.value.status_message || visualParseTask.value?.message || '-')
const parseTaskStageLabel = computed(() =>
  visualParseTask.value?.currentStageLabel || visualParseTask.value?.current_stage_label || visualParseTask.value?.currentStage || visualParseTask.value?.current_stage || '等待解析',
)
const parseProgressStatus = computed(() => {
  if (visualParseTask.value?.status === 'FAILED') return 'exception'
  if (visualParseTask.value?.status === 'SUCCEEDED') return 'success'
  if (visualParseTask.value?.status === 'PARTIAL_SUCCEEDED') return 'warning'
  if (visualParseTask.value?.status === 'CANCELLED') return 'warning'
  return undefined
})
const selectedVisualBlockStyle = computed(() => {
  const page = currentVisualPage.value
  const block = selectedVisualBlock.value
  if (!page || block?.page_number !== page.page_number) return null
  const bbox = selectedVisualBlock.value?.bbox
  if (!Array.isArray(bbox) || bbox.length < 4) return null
  const [x1, y1, x2, y2] = bbox.map(Number)
  if ([x1, y1, x2, y2].some(Number.isNaN)) return null
  const looksNormalized = Math.max(Math.abs(x1), Math.abs(y1), Math.abs(x2), Math.abs(y2)) <= 1
  if (!looksNormalized) {
    const pageWidth = Number(page.width) || Math.max(Math.abs(x1), Math.abs(x2), 1)
    const pageHeight = Number(page.height) || Math.max(Math.abs(y1), Math.abs(y2), 1)
    const left = Math.min(x1, x2) / pageWidth
    const top = Math.min(y1, y2) / pageHeight
    const width = Math.abs(x2 - x1) / pageWidth
    const height = Math.abs(y2 - y1) / pageHeight
    return {
      left: `${Math.max(0, Math.min(1, left)) * 100}%`,
      top: `${Math.max(0, Math.min(1, top)) * 100}%`,
      width: `${Math.max(0, Math.min(1, width)) * 100}%`,
      height: `${Math.max(0, Math.min(1, height)) * 100}%`,
    }
  }
  return {
    left: `${Math.max(0, Math.min(1, x1)) * 100}%`,
    top: `${Math.max(0, Math.min(1, y1)) * 100}%`,
    width: `${Math.max(0, Math.min(1, x2 - x1)) * 100}%`,
    height: `${Math.max(0, Math.min(1, y2 - y1)) * 100}%`,
  }
})

function shortId(value) {
  return value ? String(value).slice(0, 8) : '-'
}

function formatDate(value) {
  return formatDateTime(value)
}

function formatSize(value) {
  const size = Number(value)
  if (!size) return '-'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(2)} MB`
}

function formatJson(value) {
  if (!value || (Array.isArray(value) && !value.length)) return '-'
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function documentStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (['PARSED', 'V2_PARSED'].includes(status)) return 'success'
  if (status === 'PARSING') return 'warning'
  return 'info'
}

function knowledgeStatusText(status) {
  return { PENDING_REVIEW: '待审核', CONFIRMED: '已确认', DISABLED: '已禁用', FAILED: '失败' }[status] || status || '-'
}

function knowledgeStatusTag(status) {
  if (status === 'CONFIRMED') return 'success'
  if (status === 'DISABLED') return 'info'
  if (status === 'FAILED') return 'danger'
  return 'warning'
}

function qualityText(status) {
  return { PASS: '通过', WARNING: '警告', FAILED: '失败' }[status] || '未清洗'
}

function qualityTag(status) {
  if (status === 'PASS') return 'success'
  if (status === 'FAILED') return 'danger'
  if (status === 'WARNING') return 'warning'
  return 'info'
}

function issueText(row) {
  const issues = row.quality_issues || []
  return issues.length ? issues.map(item => item.message || item.code).join('；') : '-'
}

function hasMetaStemWording(stem) {
  return /^\s*(?:请)?(?:根据|基于)\s*(?:上述|以上|所给|给定|以下)?\s*(?:知识块|资料|材料|信息|内容)/i.test(String(stem || ''))
}

function relatedImages(row) {
  return row.relatedImages || row.related_images || []
}

function bindingStatusText(status) {
  return { CONFIRMED: '已确认', REJECTED: '已驳回', PENDING_REVIEW: '待审核' }[status] || status || '-'
}

function bindingStatusTag(status) {
  if (status === 'CONFIRMED') return 'success'
  if (status === 'REJECTED') return 'danger'
  if (status === 'PENDING_REVIEW') return 'warning'
  return 'info'
}

function optionSummary(row) {
  return (row.options || []).map(item => `${item.key}. ${item.content || item.text || ''}`).join('；') || '-'
}

function candidateMetadata(row) {
  if (!row || typeof row !== 'object') return {}
  return row.model_metadata || row.modelMetadata || {}
}

function sourceEvidenceItems(row) {
  const evidence = row.sourceEvidence || row.source_evidence
  if (Array.isArray(evidence)) return evidence
  return evidence ? [evidence] : []
}

function sourceEvidence(row) {
  return sourceEvidenceItems(row)[0] || {}
}

function candidateKnowledgeBlockIds(row) {
  const metadata = candidateMetadata(row)
  const values = [
    ...(metadata.knowledgeBlockIds || metadata.knowledge_block_ids || []),
    ...sourceEvidenceItems(row).map(item => (
      item.knowledgeBlockId || item.knowledge_block_id || item.sourceKnowledgeBlockId || item.source_knowledge_block_id
    )),
  ]
  return [...new Set(values.filter(Boolean).map(String))]
}

function isUsableCandidate(row) {
  return row.status === 'PUBLISHED' || row.status === 'APPROVED' || (row.status === 'PENDING_REVIEW' && row.validation_status === 'PASSED')
}

function imageEvidence(row) {
  return sourceEvidence(row)
}

function pickField(source, camelKey) {
  if (!source) return undefined
  const snakeKey = camelKey.replace(/[A-Z]/g, letter => `_${letter.toLowerCase()}`)
  return source[camelKey] ?? source[snakeKey]
}

function imageEvidenceValue(row, camelKey) {
  const evidence = imageEvidence(row)
  if (camelKey === 'sourceKnowledgeBlockId') {
    return pickField(evidence, camelKey) ?? pickField(evidence, 'knowledgeBlockId')
  }
  if (camelKey === 'pageNumber') {
    return pickField(evidence, camelKey) ?? pickField(evidence, 'sourcePage')
  }
  return pickField(evidence, camelKey)
}

function isImageToTextCandidate(row) {
  const metadata = candidateMetadata(row)
  return (
    metadata.imageQuestionMode === 'IMAGE_TO_TEXT' ||
    metadata.image_question_mode === 'IMAGE_TO_TEXT' ||
    imageEvidenceValue(row, 'imageQuestionMode') === 'IMAGE_TO_TEXT'
  )
}

function isDeletableCandidate(row) {
  return Boolean(row?.id)
}

function candidateIdentityKey(row) {
  const blockKey = candidateKnowledgeBlockIds(row).slice().sort().join('|')
  if (isImageToTextCandidate(row)) {
    const referenceId = imageEvidenceValue(row, 'sourceImageReferenceId')
    const metadata = row.model_metadata || {}
    const unitKey = metadata.imageQuestionUnitKey || metadata.image_question_unit_key
    const variant = metadata.imageQuestionVariant || metadata.image_question_variant
    const mode = candidateGenerationMode(row) || 'LEGACY_IMAGE_SINGLE_FOUR'
    const difficulty = candidateGenerationDifficulty(row)
    return 'image:' + mode + ':' + difficulty + ':' + (unitKey || (referenceId || 'unknown') + ':' + (variant || blockKey || row.id))
  }
  return `text:${row.id || row.content_hash || row.contentHash || blockKey}`
}

function candidateImagePreview(row) {
  return {
    snake: row.image_preview || {},
    camel: row.imagePreview || {},
  }
}

function candidateImageUrl(row) {
  const { snake, camel } = candidateImagePreview(row)
  return snake.image_url || camel.imageUrl || snake.imageUrl || camel.image_url || ''
}

function formatList(value) {
  if (!value) return '-'
  if (Array.isArray(value)) {
    const values = value.map(item => (typeof item === 'number' ? Number(item.toFixed(4)) : item))
    return `[${values.join(', ')}]`
  }
  return String(value)
}

function evidenceKey(item) {
  return (
    item.sourceKnowledgeBlockId ||
    item.source_knowledge_block_id ||
    item.knowledgeBlockId ||
    item.knowledge_block_id ||
    item.knowledgePointId ||
    item.knowledge_point_id ||
    item.sourceText ||
    item.source_text ||
    item.standard ||
    JSON.stringify(item)
  )
}

function evidenceLabel(item) {
  return (
    item.sourceKnowledgeBlockId ||
    item.source_knowledge_block_id ||
    item.knowledgeBlockId ||
    item.knowledge_block_id ||
    item.knowledgePointId ||
    item.knowledge_point_id ||
    '来源'
  )
}

function formatConfidence(value) {
  if (value === undefined || value === null || value === '') return '-'
  const numeric = Number(value)
  if (Number.isNaN(numeric)) return String(value)
  return `${Math.round(numeric * 100)}%`
}

function normalizeQuestionType(type) {
  const value = String(type || '').toLowerCase()
  if (value === 'single_choice' || value === 'single-choice') return 'single_choice'
  if (value === 'multiple_choice' || value === 'multiple-choice') return 'multiple_choice'
  return value
}

function questionTypeText(type) {
  return { single_choice: '四选单选题', multiple_choice: '多项选择题' }[normalizeQuestionType(type)] || type || '-'
}

function candidateGenerationMode(row) {
  return row?.generation_mode || row?.generationMode || candidateMetadata(row).generationMode || candidateMetadata(row).generation_mode || ''
}

function candidateGenerationDifficulty(row) {
  return String(candidateMetadata(row).difficulty || 'STANDARD').trim().toUpperCase() === 'EASY' ? 'EASY' : 'STANDARD'
}

function candidateModeSpec(row) {
  const mode = String(candidateGenerationMode(row) || '').toUpperCase()
  return candidateGenerationModeSpecs[mode] || null
}

function candidateRequiredSelectionText(row) {
  return questionRequiredSelectionText(row)
}

function candidateOptionRuleText(row) {
  const spec = candidateModeSpec(row)
  if (spec) return `${spec.optionCount} 个选项，选 ${spec.requiredSelectionCount} 项`
  const optionCount = row?.option_count ?? row?.optionCount ?? (row?.options || []).length
  const required = row?.required_selection_count ?? row?.requiredSelectionCount
  if (optionCount && required) return `${optionCount} 个选项，选 ${required} 项`
  if (optionCount) return `${optionCount} 个选项`
  return '-'
}

function candidateQuestionTypeText(row) {
  const spec = candidateModeSpec(row)
  if (spec) return spec.label
  if (isImageToTextCandidate(row)) return '图片单选题'
  return spec ? spec.label : questionDisplayTypeLabel(row)
}

function candidateStatusText(status) {
  return { PENDING_REVIEW: '待审核', APPROVED: '已批准', REJECTED: '已驳回', FAILED: '失败', PUBLISHED: '已入库', VALIDATING: '校验中' }[status] || status || '-'
}

function candidateStatusTag(status) {
  if (status === 'FAILED' || status === 'REJECTED') return 'danger'
  if (status === 'PUBLISHED') return 'success'
  if (status === 'APPROVED' || status === 'VALIDATING') return 'warning'
  return 'info'
}

function validationStatusText(status) {
  return { PENDING: '待校验', PASSED: '通过', FAILED: '失败' }[status] || status || '-'
}

function validationStatusTag(status) {
  if (status === 'PASSED') return 'success'
  if (status === 'FAILED') return 'danger'
  return 'warning'
}

function parseTaskStatusTag(status) {
  if (status === 'SUCCEEDED') return 'success'
  if (status === 'FAILED') return 'danger'
  if (status === 'PARTIAL_SUCCEEDED' || status === 'CANCELLED') return 'warning'
  if (status === 'RUNNING') return 'primary'
  return 'info'
}

function validationGroups(row) {
  const result = row.validation_result || {}
  const groups = []
  if (result.knowledgeBlockValidation) {
    groups.push({
      title: '知识块出题校验',
      passed: Boolean(result.knowledgeBlockValidation.passed),
      issues: result.knowledgeBlockValidation.issues || [],
    })
  }
  if (result.imageKnowledgeCandidateValidation) {
    groups.push({
      title: '图片题校验',
      passed: Boolean(result.imageKnowledgeCandidateValidation.passed),
      issues: result.imageKnowledgeCandidateValidation.issues || [],
    })
  }
  if (result.hardValidation) {
    groups.push({
      title: '硬规则校验',
      passed: Boolean(result.hardValidation.passed),
      issues: result.hardValidation.issues || [],
    })
  }
  if (result.semanticReview) {
    groups.push({
      title: '语义审核',
      passed: Boolean(result.semanticReview.passed),
      issues: result.semanticReview.issues || [],
    })
  }
  return groups.length ? groups : [{ title: '校验结果', passed: row.validation_status === 'PASSED', issues: [] }]
}

function initDispatchDefaults() {
  const name = taskDocuments.value[0]?.original_filename?.replace(/\.[^.]+$/, '') || 'V2 审核试卷'
  dispatchForm.paperName = `${name}试卷`
  dispatchForm.workshopId = selectedTask.value?.workshop_id || workshops.value[0]?.id || ''
  dispatchForm.questionType = 'mixed'
  dispatchForm.questionMode = 'all'
  dispatchForm.textQuestionCount = Math.min(20, publishedTextCount.value)
  dispatchForm.imageQuestionCount = Math.min(20, publishedImageCount.value)
  dispatchForm.passingScore = Math.ceil(dispatchTotalScore.value * 0.6)
}

async function loadBaseData() {
  const [taskRes, workshopRes, teamRes, positionRes, workerRes] = await Promise.all([
    listQuestionGenerationTasks({ page: 1, page_size: 100 }),
    listWorkshops(),
    listTeams(),
    listPositions(),
    listWorkers({ page_size: 200 }),
  ])
  tasks.value = taskRes.data.items || []
  workshops.value = workshopRes.data || []
  teams.value = teamRes.data || []
  positions.value = positionRes.data || []
  workers.value = workerRes.data?.items || []
}

function resetTaskState() {
  selectedTask.value = null
  taskDocuments.value = []
  selectedDocumentId.value = ''
  selectedVisualPageNumber.value = null
  selectedVisualBlock.value = null
  visualPages.value = []
  visualBlocks.value = []
  visualParseTask.value = null
  knowledgeBlocks.value = []
  candidates.value = []
  imageAssets.value = []
  selectedKnowledgeRows.value = []
  selectedCandidateRows.value = []
  taskLoadError.value = ''
}

async function selectTaskById() {
  if (!selectedTaskId.value) return
  await router.replace({ path: '/generation-review', query: { taskId: selectedTaskId.value } })
  await loadSelectedTask()
}

async function loadSelectedTask() {
  if (!selectedTaskId.value) return
  resetTaskState()
  const taskId = selectedTaskId.value
  try {
    const res = await getQuestionGenerationTask(taskId)
    selectedTask.value = res.data
    if (!tasks.value.some(item => item.id === res.data.id)) {
      tasks.value = [res.data, ...tasks.value]
    }
    await Promise.all([loadDocuments(), loadCandidates()])
    if (!taskDocuments.value.some(item => item.id === selectedDocumentId.value)) {
      selectedDocumentId.value = taskDocuments.value[0]?.id || ''
    }
    if (selectedDocument.value) await loadVisualResults()
    initDispatchDefaults()
  } catch (error) {
    resetTaskState()
    selectedTaskId.value = ''
    if (error?.response?.status === 404) {
      taskLoadError.value = `任务 ${taskId} 不存在或已删除，请回到任务入口重新选择。`
      await router.replace({ path: '/generation-review' })
      return
    }
    taskLoadError.value = error?.response?.data?.detail || '任务加载失败，请刷新后重试。'
  }
}

async function loadDocuments() {
  if (!selectedTask.value) return
  loadingDocuments.value = true
  try {
    const res = await listQuestionGenerationTaskDocuments(selectedTask.value.id)
    taskDocuments.value = res.data || []
    syncVisualParseTaskFromSelectedDocument()
  } finally {
    loadingDocuments.value = false
  }
}

function syncVisualParseTaskFromSelectedDocument() {
  if (!selectedDocument.value) {
    visualParseTask.value = null
    return
  }
  const activeTask = selectedDocument.value.activeParseTask || selectedDocument.value.active_parse_task
  if (activeTask) {
    visualParseTask.value = activeTask
    return
  }
  const taskDocumentId = visualParseTask.value?.documentId || visualParseTask.value?.document_id
  if (taskDocumentId && taskDocumentId !== selectedDocument.value.id) {
    visualParseTask.value = null
  }
}

async function uploadTaskDocument(file) {
  if (!selectedTask.value || !file?.raw) return
  uploadingDocument.value = true
  try {
    const formData = new FormData()
    formData.append('file', file.raw)
    const res = await uploadQuestionGenerationTaskDocument(selectedTask.value.id, formData)
    ElMessage.success('资料已上传，请继续执行视觉解析 V2')
    await loadDocuments()
    selectedDocumentId.value = res.data.id
    activeStage.value = 'parse'
    await loadVisualResults()
  } catch {
    // The shared request interceptor has already displayed the upload error.
    return
  } finally {
    uploadingDocument.value = false
  }
}

async function openAttachDocumentDialog() {
  if (!selectedTask.value) return
  attachingDocument.value = true
  try {
    const res = await listTrainingDocuments()
    documents.value = res.data || []
    attachDocumentVisible.value = true
  } finally {
    attachingDocument.value = false
  }
}

async function attachExistingDocument(row) {
  if (!selectedTask.value) return
  attachingDocumentId.value = row.id
  try {
    const res = await attachExistingQuestionGenerationTaskDocument(selectedTask.value.id, { document_id: row.id })
    ElMessage.success('已关联资料，请继续执行视觉解析 V2')
    attachDocumentVisible.value = false
    await loadDocuments()
    selectedDocumentId.value = res.data.id
    activeStage.value = 'parse'
    await loadVisualResults()
  } finally {
    attachingDocumentId.value = ''
  }
}

async function loadCandidates() {
  if (!selectedTask.value) return
  loadingCandidates.value = true
  try {
    const res = await listQuestionGenerationTaskCandidates(selectedTask.value.id, { page: 1, page_size: 100 })
    candidates.value = res.data.items || []
    selectedCandidateRows.value = []
  } finally {
    loadingCandidates.value = false
  }
}

async function loadVisualResults() {
  if (!selectedDocument.value) return
  await Promise.all([loadVisualBlocks(), loadKnowledgeBlocks(), loadImageAssets()])
}

async function loadVisualBlocks() {
  const res = await listSourceDocumentVisualBlocks(selectedDocument.value.id, { page_size: 200 })
  visualPages.value = res.data.pages || []
  visualBlocks.value = res.data.blocks?.items || []
  if (!selectedVisualPageNumber.value && visualPages.value.length) {
    selectedVisualPageNumber.value = visualPages.value[0].page_number
  }
  if (selectedVisualBlock.value && !visualBlocks.value.some(item => item.id === selectedVisualBlock.value.id)) {
    selectedVisualBlock.value = null
  }
}

async function loadKnowledgeBlocks() {
  if (!selectedDocument.value) return
  loadingKnowledgeBlocks.value = true
  try {
    const res = await listSourceDocumentKnowledgeBlocks(selectedDocument.value.id, {
      page_size: 200,
      status: knowledgeStatusFilter.value || undefined,
      quality_status: knowledgeQualityFilter.value || undefined,
    })
    knowledgeBlocks.value = res.data.items || []
    selectedKnowledgeRows.value = []
  } finally {
    loadingKnowledgeBlocks.value = false
  }
}

async function loadImageAssets() {
  if (!selectedDocument.value) return
  loadingImageAssets.value = true
  try {
    const res = await listSourceDocumentImageAssets(selectedDocument.value.id)
    imageAssets.value = res.data.items || []
  } finally {
    loadingImageAssets.value = false
  }
}

function selectDocument(row) {
  selectedDocumentId.value = row.id
  selectedVisualPageNumber.value = null
  selectedVisualBlock.value = null
  syncVisualParseTaskFromSelectedDocument()
  loadVisualResults()
}

function onDocumentIdChange() {
  selectedVisualPageNumber.value = null
  selectedVisualBlock.value = null
  syncVisualParseTaskFromSelectedDocument()
  loadVisualResults()
}

function onVisualPageChange() {
  selectedVisualBlock.value = null
  loadImageAssets()
}

function selectVisualBlock(row) {
  selectedVisualBlock.value = row
}

async function parseSelectedDocument() {
  if (!selectedDocument.value) return
  await ElMessageBox.confirm('视觉解析会重新触发机器解析流程，完成后需要人工确认知识块。确定开始？', '启动视觉解析 V2', { type: 'info' })
  parsingDocumentId.value = selectedDocument.value.id
  try {
    const res = await parseSourceDocumentV2(selectedDocument.value.id, { mode: 'auto', enable_visual: true, force_reparse: false })
    visualParseTask.value = res.data
    if (res.data.reusedActiveTask || res.data.reused_active_task) {
      ElMessage.info('该资料已有解析任务在运行，已继续跟踪原任务')
    } else {
      ElMessage.success('视觉解析 V2 已启动')
    }
    await pollParseTask(res.data.taskId || res.data.task_id)
  } finally {
    parsingDocumentId.value = ''
  }
}

async function importExcelBlocks() {
  if (!selectedDocument.value || !selectedTask.value) return
  await ElMessageBox.confirm('将从 Excel 文件导入知识块，已有 Excel 导入数据将被替换。确定开始？', '导入 Excel 知识块', { type: 'info' })
  importingExcelBlocks.value = true
  try {
    const res = await importExcelKnowledgeBlocks(selectedTask.value.id, selectedDocument.value.id)
    const data = res.data
    ElMessage.success(
      `Excel 导入完成：${data.sheets_processed} 个工作表，${data.rows_read} 行，${data.blocks_created} 个知识块` +
      (data.rows_skipped ? `，跳过 ${data.rows_skipped} 行` : '') +
      (data.duplicate_rows ? `，去重 ${data.duplicate_rows} 行` : ''),
    )
    await loadDocuments()
    await loadKnowledgeBlocks()
  } finally {
    importingExcelBlocks.value = false
  }
}

async function cancelVisualParseTask() {
  const taskId = visualParseTask.value?.taskId || visualParseTask.value?.task_id || visualParseTask.value?.id
  if (!taskId) {
    ElMessage.warning('当前没有可停止的解析任务')
    return
  }
  await ElMessageBox.confirm(
    '停止后不会继续解析后续页面；如果当前正在等待模型响应，会在当前请求结束后退出。确定停止？',
    '停止视觉解析',
    { type: 'warning' },
  )
  cancellingParseTask.value = true
  try {
    const res = await cancelSourceDocumentParseTask(taskId)
    visualParseTask.value = res.data
    parsingDocumentId.value = ''
    ElMessage.warning('已请求停止视觉解析')
    await loadDocuments()
    await loadVisualResults()
  } finally {
    cancellingParseTask.value = false
  }
}

async function pollParseTask(taskId) {
  if (!taskId) return
  const deadline = Date.now() + 21 * 60 * 1000
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 1000))
    const res = await getSourceDocumentParseTask(taskId)
    visualParseTask.value = res.data
    if (['SUCCEEDED', 'PARTIAL_SUCCEEDED'].includes(res.data.status)) {
      ElMessage.success('解析完成，已刷新审核数据')
      await loadDocuments()
      await loadVisualResults()
      return
    }
    if (res.data.status === 'CANCELLED') {
      ElMessage.warning(res.data.message || '视觉解析已停止')
      await loadDocuments()
      await loadVisualResults()
      return
    }
    if (res.data.status === 'FAILED') {
      ElMessage.error(res.data.errorMessage || res.data.error_message || '解析失败')
      return
    }
  }
  ElMessage.warning('解析任务仍未进入终态，请稍后刷新；后台任务不会因此中断')
}

async function extractImageAssets() {
  if (!selectedDocument.value) return
  await ElMessageBox.confirm('将从 PDF 内嵌原图中提取证据资产，不会生成图片题，也不会写正式题库。确定提取？', '提取 PDF 原图', { type: 'info' })
  extractingImageAssets.value = true
  try {
    const res = await extractSourceDocumentImageAssets(selectedDocument.value.id, { force: false })
    ElMessage.success(`PDF 原图提取完成：${res.data.imageAssetCount || 0} 张`)
    await loadImageAssets()
  } finally {
    extractingImageAssets.value = false
  }
}

async function cleanKnowledge() {
  if (!selectedDocument.value) return
  await ElMessageBox.confirm('清洗会更新知识块质量状态和问题提示，不会自动确认低质量知识块。确定继续？', '清洗知识块', { type: 'warning' })
  cleaningKnowledge.value = true
  try {
    await cleanKnowledgeBlocks(selectedDocument.value.id, { force: true })
    ElMessage.success('知识块已重新清洗')
    await loadKnowledgeBlocks()
  } finally {
    cleaningKnowledge.value = false
  }
}

async function confirmSelectedBlocks() {
  if (!selectedDocument.value || !selectedReviewableKnowledgeRows.value.length) return
  await ElMessageBox.confirm(`确认 ${selectedReviewableKnowledgeRows.value.length} 个知识块？确认后会同步到考点库并允许生成候选题。`, '人工确认知识块', { type: 'success' })
  await batchConfirmKnowledgeBlocks(selectedDocument.value.id, { block_ids: selectedReviewableKnowledgeRows.value.map(item => item.id) })
  ElMessage.success('知识块已确认，已同步到考点库')
  await loadKnowledgeBlocks()
}

async function disableSelectedBlocks() {
  if (!selectedDocument.value || !selectedKnowledgeRows.value.length) return
  await ElMessageBox.confirm(`禁用 ${selectedKnowledgeRows.value.length} 个知识块？禁用后不会进入出题。`, '禁用知识块', { type: 'warning' })
  await batchDisableKnowledgeBlocks(selectedDocument.value.id, { block_ids: selectedKnowledgeRows.value.map(item => item.id) })
  ElMessage.success('知识块已禁用')
  await loadKnowledgeBlocks()
}

async function confirmImageBinding(image, { silent = false } = {}) {
  if (!selectedDocument.value) return
  const referenceId = image.referenceId || image.reference_id
  if (!referenceId) return
  await confirmSourceDocumentImageKnowledgeBinding(selectedDocument.value.id, referenceId)
  if (!silent) {
    ElMessage.success('图片绑定已确认，现在可以生成图片题')
    await loadKnowledgeBlocks()
  }
}

async function rejectImageBinding(image) {
  if (!selectedDocument.value) return
  const referenceId = image.referenceId || image.reference_id
  if (!referenceId) return
  await rejectSourceDocumentImageKnowledgeBinding(selectedDocument.value.id, referenceId)
  ElMessage.success('图片绑定已驳回')
  await loadKnowledgeBlocks()
}

async function confirmPendingImageBindings() {
  if (!pendingImageReferences.value.length) return
  await ElMessageBox.confirm(
    `当前有 ${pendingImageReferences.value.length} 条图片绑定待审核。请确认图片与对应知识块匹配；继续后将批量确认这些绑定并生成图片题。`,
    '确认图片绑定并继续',
    { type: 'warning', confirmButtonText: '确认绑定并继续', cancelButtonText: '返回检查' },
  )
  const references = [...pendingImageReferences.value]
  reviewingImageBindings.value = true
  try {
    for (const image of references) await confirmImageBinding(image, { silent: true })
    ElMessage.success(`已确认图片绑定 ${references.length} 条`)
  } finally {
    await loadKnowledgeBlocks()
    reviewingImageBindings.value = false
  }
}

async function generateCandidatesFromBlocks() {
  if (candidateGenerationBusy.value) return
  if (!candidateSourceBlocks.value.length) return
  const spec = selectedTextGenerationSpec.value
  const targetCount = textGenerationTargetCount.value
  try {
    await ElMessageBox.confirm(
      `将使用 ${candidateSourceBlocks.value.length} 个已确认知识块，按 ${spec.label} 生成最多 ${targetCount} 道候选题。生成结果只进入候选题审核，不会直接入正式题库。`,
      '生成候选题',
      { type: 'info' },
    )
  } catch {
    return
  }
  if (candidateGenerationBusy.value) return
  generatingTextCandidates.value = true
  try {
    const res = await generateFromKnowledgeBlocks(selectedTask.value.id, {
      knowledge_block_ids: candidateSourceBlocks.value.map(item => item.id),
      generation_mode: spec.value,
      difficulty: textGenerationForm.difficulty,
      question_types: [spec.questionType],
      option_count: spec.optionCount,
      max_candidates: targetCount,
    })
    const data = res.data || {}
    const createdCount = data.generated_count ?? data.generatedCount ?? data.created?.length ?? 0
    const skippedCount = data.skipped_count ?? data.skippedCount ?? data.skipped?.length ?? 0
    const failedCount = data.failed_count ?? data.failedCount ?? data.failed?.length ?? 0
    const skipReasons = data.skip_reasons || data.skipReasons || {}
    const reasonItems = Array.isArray(skipReasons)
      ? skipReasons.map(item => [item.reason || item.code || item, item.count || 1])
      : Object.entries(skipReasons)
    lastTextGenerationSummary.value = {
      generationMode: spec.value,
      difficulty: textGenerationForm.difficulty,
      generatedCount: createdCount,
      skippedCount,
      failedCount,
      targetReached: Boolean(data.target_reached ?? data.targetReached ?? createdCount >= targetCount),
      skipReasonText: reasonItems
        .filter(([reason]) => reason)
        .map(([reason, count]) => `${skipReasonLabel(reason)} ${count}`)
        .join('；'),
    }
    if (createdCount) {
      ElMessage.success(`已生成${spec.label}候选题 ${createdCount} 道`)
    } else {
      ElMessage.info('所选知识块未生成新的候选题，请查看跳过原因和校验结果')
    }
    await loadCandidates()
    candidateKindFilter.value = 'text'
    candidateStatusFilter.value = 'all'
  } catch (error) {
    const detail = error?.response?.data?.detail
    const message = typeof detail === 'string'
      ? detail
      : detail ? JSON.stringify(detail) : error?.message || '生成文本候选题失败'
    if (!error?.response) ElMessage.error(message)
    lastTextGenerationSummary.value = {
      generationMode: spec.value,
      generatedCount: 0,
      skippedCount: 0,
      failedCount: 1,
      targetReached: false,
      skipReasonText: message,
    }
  } finally {
    generatingTextCandidates.value = false
  }
}

async function normalizeExistingQuestionStems() {
  if (!selectedTask.value || !metaStemCandidateRows.value.length) return
  await ElMessageBox.confirm(
    `将清理 ${metaStemCandidateRows.value.length} 道候选题中的“根据知识块/资料”等内部过程表述，并同步已入库题目、题目版本和现有试卷快照。答案、选项和来源证据不会改变。`,
    '规范题干表述',
    { type: 'warning' },
  )
  normalizingQuestionStems.value = true
  try {
    const res = await normalizeQuestionGenerationTaskStems(selectedTask.value.id)
    const data = res.data || {}
    ElMessage.success(
      `已规范候选题 ${data.normalizedCandidateCount || 0} 道、正式题 ${data.normalizedQuestionCount || 0} 道、试卷快照 ${data.normalizedPaperSnapshotCount || 0} 条。`,
    )
    await loadCandidates()
  } finally {
    normalizingQuestionStems.value = false
  }
}

async function generateImageCandidatesFromBindings() {
  if (candidateGenerationBusy.value) return
  const spec = selectedImageGenerationSpec.value
  if (!imageCandidateGenerationReferences.value.length && pendingImageReferences.value.length) {
    await confirmPendingImageBindings()
  }
  if (!imageCandidateGenerationReferences.value.length) {
    if (imageCandidateCount.value) {
      candidateKindFilter.value = 'image'
      candidateStatusFilter.value = 'all'
      ElMessage.info('图片题方向已经有候选题，请直接审核现有图片题。')
    } else {
      ElMessage.warning('没有可生成的已确认图片绑定，请先在知识块闸门检查图片绑定状态')
    }
    return
  }
  await ElMessageBox.confirm(
    `将基于 ${imageCandidateScopeCount.value} 张图片及其已确认知识块生成最多 ${imageGenerationTargetCount.value} 道${spec.label}候选题。每张图片按有效内容生成 1–3 道，每道题只使用对应图片和当前知识块。生成结果只进入候选题审核，不会直接入正式题库。`,
    `生成${spec.label}候选题`,
    { type: 'info' },
  )
  if (candidateGenerationBusy.value) return
  generatingImageCandidates.value = true
  try {
    const res = await generateImageCandidatesFromAssets(selectedTask.value.id, {
      document_id: selectedDocumentId.value || undefined,
      knowledge_block_ids: [...new Set(imageCandidateGenerationReferences.value.map(item => item.knowledgeBlockId))],
      image_reference_ids: imageCandidateGenerationReferences.value.map(item => item.referenceId),
      generation_mode: spec.value,
      difficulty: imageGenerationForm.difficulty,
      option_count: spec.optionCount,
      max_candidates: imageGenerationTargetCount.value,
    })
    const data = res.data || {}
    const generatedCount = data.generatedCount ?? data.generated_count ?? 0
    const skippedCount = data.skippedCount ?? data.skipped_count ?? 0
    const skippedDuplicate = data.skippedDuplicate ?? data.skipped_duplicate ?? 0
    const skippedInsufficientDistractors = data.skippedInsufficientDistractors ?? data.skipped_insufficient_distractors ?? 0
    if (generatedCount > 0) {
      ElMessage.success(`已生成${spec.label}候选题 ${generatedCount} 道；跳过 ${skippedCount} 道；干扰项不足 ${skippedInsufficientDistractors} 道。`)
    } else if (skippedDuplicate > 0 && skippedDuplicate === skippedCount) {
      ElMessage.info(`${skippedDuplicate} 个图片题方向已经有候选题，本次未重复生成。请直接审核现有图片题。`)
    } else {
      ElMessage.warning(`未生成${spec.label}候选题。请检查已确认图片绑定、已确认知识块和干扰项。跳过 ${skippedCount} 道，其中重复 ${skippedDuplicate} 道、干扰项不足 ${skippedInsufficientDistractors} 道。`)
    }
    await loadCandidates()
    candidateKindFilter.value = 'image'
    candidateStatusFilter.value = 'all'
  } finally {
    generatingImageCandidates.value = false
  }
}

function handleImageCandidatePrimaryAction() {
  if (pendingImageReferences.value.length || imageCandidateGenerationReferences.value.length) {
    return generateImageCandidatesFromBindings()
  }
  candidateKindFilter.value = 'image'
  candidateStatusFilter.value = 'all'
  return undefined
}

function candidateOptionKey(option, index) {
  return String(option?.key || String.fromCharCode(65 + index)).toUpperCase()
}

function editableOptionsForCandidate(row) {
  const spec = candidateModeSpec(row)
  const sourceOptions = row?.options || []
  const optionCount = spec?.optionCount || sourceOptions.length || 4
  return Array.from({ length: optionCount }, (_, index) => {
    const key = String.fromCharCode(65 + index)
    const source = sourceOptions.find(item => candidateOptionKey(item, index) === key) || sourceOptions[index] || {}
    return {
      key,
      content: source.content || source.text || '',
    }
  })
}

function openEditCandidate(row) {
  editingCandidate.value = row
  const spec = candidateModeSpec(row)
  editCandidateForm.stem = row.stem || ''
  editCandidateForm.options = editableOptionsForCandidate(row)
  editCandidateForm.correctKeys = (row.correct_answers || row.correctAnswers || [])
    .map(item => String(item).toUpperCase())
    .filter(key => editCandidateForm.options.some(option => option.key === key))
  if (!editCandidateForm.correctKeys.length) {
    editCandidateForm.correctKeys = (row.options || [])
      .map((option, index) => (option.correct ? candidateOptionKey(option, index) : ''))
      .filter(Boolean)
  }
  if (spec?.correctAnswerCount === 1 && editCandidateForm.correctKeys.length > 1) {
    editCandidateForm.correctKeys = editCandidateForm.correctKeys.slice(0, 1)
  }
  editCandidateVisible.value = true
}

function validateEditingCandidate() {
  const spec = editingCandidateSpec.value
  if (!editCandidateForm.stem.trim()) return '题干不能为空'
  if (editCandidateForm.options.length !== spec.optionCount) return `必须保留 ${spec.optionCount} 个选项`
  if (editCandidateForm.options.some(option => !String(option.content || '').trim())) return '选项内容不能为空'
  if (editCandidateForm.correctKeys.length !== spec.correctAnswerCount) return `必须选择 ${spec.correctAnswerCount} 个正确答案`
  return ''
}

function assertCandidateModeShape(row) {
  const spec = candidateModeSpec(row)
  if (!spec) return true
  const optionCount = row?.option_count ?? row?.optionCount ?? (row?.options || []).length
  const correctCount = (row?.correct_answers || row?.correctAnswers || []).length
  const requiredSelectionCount = row?.required_selection_count ?? row?.requiredSelectionCount
  if (
    normalizeQuestionType(row?.question_type) !== spec.questionType
    || optionCount !== spec.optionCount
    || correctCount !== spec.correctAnswerCount
    || requiredSelectionCount !== spec.requiredSelectionCount
  ) {
    ElMessage.warning(`${spec.label} 必须是 ${spec.optionCount} 个选项、${spec.correctAnswerCount} 个正确答案、选择 ${spec.requiredSelectionCount} 项`)
    return false
  }
  return true
}

async function saveCandidateEdit() {
  if (!selectedTask.value || !editingCandidate.value) return
  const validationMessage = validateEditingCandidate()
  if (validationMessage) {
    ElMessage.warning(validationMessage)
    return
  }
  const spec = editingCandidateSpec.value
  const correctKeys = editCandidateForm.correctKeys.map(item => String(item).toUpperCase())
  const options = editCandidateForm.options.map(option => ({
    key: option.key,
    content: String(option.content || '').trim(),
    correct: correctKeys.includes(option.key),
  }))
  savingCandidateEdit.value = true
  try {
    await editQuestionGenerationTaskCandidate(selectedTask.value.id, editingCandidate.value.id, {
      stem: editCandidateForm.stem.trim(),
      question_type: spec.questionType,
      options,
      correct_answers: correctKeys,
      generation_mode: candidateGenerationMode(editingCandidate.value) || undefined,
      required_selection_count: spec.requiredSelectionCount,
    })
    await validateQuestionGenerationTaskCandidate(selectedTask.value.id, editingCandidate.value.id)
    ElMessage.success('候选题已保存并通过后端校验')
    editCandidateVisible.value = false
    await loadCandidates()
  } finally {
    savingCandidateEdit.value = false
  }
}

async function repairCandidate(row) {
  await ElMessageBox.confirm('修复会基于当前候选题重新执行校验/修复，不会绕过人工审核。确定修复？', '修复候选题', { type: 'warning' })
  await repairQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
  ElMessage.success('候选题已提交修复')
  await loadCandidates()
}

async function approveCandidate(row) {
  if (!assertCandidateModeShape(row)) return
  await ElMessageBox.confirm('请确认已核对题干、选项、答案和来源依据。批准后仍需正式入库才会进入题库。', '批准候选题', { type: 'success' })
  await approveQuestionGenerationTaskCandidate(selectedTask.value.id, row.id, { comment: 'V2 审核工作台人工批准' })
  ElMessage.success('候选题已批准')
  await loadCandidates()
}

async function publishCandidate(row) {
  if (!assertCandidateModeShape(row)) return
  await ElMessageBox.confirm('确认将这道已批准候选题写入正式题库？发布后会生成正式题和来源追溯。', '正式入库', { type: 'warning' })
  await publishQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
  ElMessage.success('候选题已正式入库')
  await loadCandidates()
}

async function deleteCandidate(row) {
  if (!isDeletableCandidate(row)) return
  await ElMessageBox.confirm('确认删除这道候选题？如果已入库但尚未组卷，会同步移出正式题库；已经组卷或已有作答结果的题目不能删除。', '删除候选题', { type: 'warning' })
  await deleteQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
  ElMessage.success('候选题已删除')
  await loadCandidates()
}

function showBatchResult(action, data = {}) {
  const successCount = Number(data.successCount ?? data.success_count ?? 0)
  const failedCount = Number(data.failedCount ?? data.failed_count ?? 0)
  const reasons = [...new Set((data.items || []).filter(item => !item.success && item.reason).map(item => item.reason))]
  const reasonText = reasons.length ? `；原因：${reasons.join('；')}` : ''
  const message = `${action}完成：成功 ${successCount}，失败 ${failedCount}${reasonText}`
  if (failedCount && !successCount) ElMessage.error(message)
  else if (failedCount) ElMessage.warning(message)
  else ElMessage.success(message)
}

async function approveSelectedCandidates() {
  await ElMessageBox.confirm(`确认批准 ${selectedApprovableCandidates.value.length} 道候选题？请确保已抽查来源证据与答案。`, '批量批准候选题', { type: 'success' })
  const res = await batchApproveQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: selectedApprovableCandidates.value.map(item => item.id),
    comment: 'V2 审核工作台批量批准',
  })
  showBatchResult('批量批准', res.data)
  await loadCandidates()
}

async function publishSelectedCandidates() {
  await ElMessageBox.confirm(`确认将 ${selectedPublishableCandidates.value.length} 道候选题写入正式题库？`, '正式入库', { type: 'warning' })
  const res = await batchPublishQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: selectedPublishableCandidates.value.map(item => item.id),
  })
  showBatchResult('正式入库', res.data)
  await loadCandidates()
}

async function deleteSelectedCandidates() {
  await ElMessageBox.confirm(`确认删除 ${selectedDeletableCandidates.value.length} 道所选候选题？已入库但尚未组卷的题会同步移出题库；已经组卷或已有作答结果的题目不能删除。`, '删除所选候选题', { type: 'warning' })
  const res = await batchDeleteQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: selectedDeletableCandidates.value.map(item => item.id),
  })
  showBatchResult('批量删除', res.data)
  await loadCandidates()
}

async function deleteAllFilteredCandidates() {
  await ElMessageBox.confirm(
    `确认删除当前筛选下 ${deletableFilteredCandidateRows.value.length} 道候选题？建议先用题型/状态筛选限定范围；已入库但尚未组卷的题会同步移出题库，已组卷或已有作答结果的题会被后端拒绝。`,
    '全部删除当前筛选候选题',
    { type: 'warning' },
  )
  const res = await batchDeleteQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: deletableFilteredCandidateRows.value.map(item => item.id),
  })
  showBatchResult('全部删除', res.data)
  await loadCandidates()
}

function openRejectDialog() {
  rejectForm.rejectionCode = 'OTHER'
  rejectForm.rejectionReason = ''
  rejectVisible.value = true
}

async function rejectSelectedCandidates() {
  const res = await batchRejectQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: selectedRejectableCandidates.value.map(item => item.id),
    rejectionCode: rejectForm.rejectionCode,
    rejectionReason: rejectForm.rejectionReason,
  })
  rejectVisible.value = false
  showBatchResult('批量驳回', res.data)
  await loadCandidates()
}

async function createPaperDraft() {
  if (!canCreatePaperDraft.value) return
  await ElMessageBox.confirm(
    `将使用 ${paperQuestionRows.value.length} 道${paperQuestionScopeText.value}生成试卷草稿。生成后会进入试卷预览/编辑页面，考试下发仍在试卷管理流程完成。确定继续？`,
    '生成试卷草稿',
    { type: 'info' },
  )
  creatingPaperDraft.value = true
  try {
    const paperRes = await createPaperVersion({
      name: dispatchForm.paperName,
      workshop_id: dispatchForm.workshopId,
      description: `由 V2 审核工作台基于任务 ${selectedTask.value.id} 组卷`,
      passing_score: dispatchForm.passingScore,
      config: {
        source: 'v2-review-workbench',
        generation_task_id: selectedTask.value.id,
        question_type: dispatchForm.questionMode === 'image' ? 'single_choice' : dispatchForm.questionType,
        question_mode: dispatchForm.questionMode,
        text_question_count: dispatchForm.textQuestionCount,
        image_question_count: dispatchForm.imageQuestionCount,
        shuffle_questions: dispatchForm.shuffleQuestions,
        shuffle_options: dispatchForm.shuffleOptions,
      },
      questions: paperQuestionRows.value.map((row, index) => ({
        question_id: row.published_question_id || row.publishedQuestionId,
        section_name: candidateQuestionTypeText(row),
        sort_order: index + 1,
        score: dispatchForm.scorePerQuestion,
      })),
    })
    ElMessage.success('试卷草稿已创建，请在试卷预览页继续审核和下发')
    await router.push(`/paper-versions/${paperRes.data.id}/edit`)
  } finally {
    creatingPaperDraft.value = false
  }
}

async function showKnowledgeSource(row) {
  activeStage.value = 'parse'
  selectedVisualPageNumber.value = row.page_number || null
  await loadVisualResults()
  const sourceIds = row.source_block_ids || []
  selectedVisualBlock.value = visualBlocks.value.find(item => sourceIds.includes(item.id)) || null
}

async function loadWorkbench() {
  loading.value = true
  try {
    await loadBaseData()
    const routeTaskId = route.query.taskId ? String(route.query.taskId) : ''
    selectedTaskId.value = routeTaskId || selectedTaskId.value || ''
    if (selectedTaskId.value) await loadSelectedTask()
  } finally {
    loading.value = false
  }
}

watch(() => route.query.taskId, value => {
  if (value && value !== selectedTaskId.value) {
    selectedTaskId.value = String(value)
    loadSelectedTask()
  }
})

watch([publishedTextCount, publishedImageCount], ([textCount, imageCount], [previousText, previousImage]) => {
  if (!previousText || dispatchForm.textQuestionCount > textCount) dispatchForm.textQuestionCount = Math.min(20, textCount)
  if (!previousImage || dispatchForm.imageQuestionCount > imageCount) dispatchForm.imageQuestionCount = Math.min(20, imageCount)
})

watch([() => dispatchForm.questionMode, () => paperQuestionRows.value.length], () => {
  dispatchForm.passingScore = Math.min(dispatchForm.passingScore, dispatchTotalScore.value)
})

onMounted(loadWorkbench)
</script>

<style scoped>
.review-workbench {
  --workbench-line: #dfe6ee;
  --workbench-line-strong: #cbd7e4;
  --workbench-muted: #6f7f92;
  --workbench-ink: #17283c;
  --workbench-blue: #237fd1;
  --workbench-blue-soft: #edf6ff;
  --workbench-green: #268354;
  width: min(100%, 1760px);
  min-height: 100%;
  padding: 28px 32px 40px;
  color: var(--workbench-ink);
}

.workbench-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 32px;
  margin-bottom: 20px;
}

.workbench-heading { min-width: 0; }
.page-eyebrow,
.panel-eyebrow,
.stage-kicker,
.overview-label {
  display: block;
  color: var(--workbench-blue);
  font-size: 12px;
  font-weight: 700;
  line-height: 1.4;
}
.workbench-header h2 {
  margin: 4px 0 0;
  color: var(--workbench-ink);
  font-size: 26px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: 0;
}
.workbench-header p {
  max-width: 760px;
  margin: 7px 0 0;
  color: var(--workbench-muted);
  font-size: 14px;
  line-height: 1.6;
  text-wrap: pretty;
}
.header-actions {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-shrink: 0;
}
.task-selector { display: grid; gap: 7px; }
.task-selector > span {
  color: var(--workbench-muted);
  font-size: 12px;
  font-weight: 600;
}
.header-actions .el-select { width: 340px; }
.refresh-button { min-width: 88px; }
.human-alert { margin-bottom: 16px; }
.human-alert :deep(.el-alert) { border-radius: 6px; }

.overview-band {
  display: grid;
  grid-template-columns: minmax(280px, 1.15fr) minmax(540px, 2fr);
  margin-bottom: 16px;
  overflow: hidden;
  border: 1px solid var(--workbench-line);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 4px 16px rgba(28, 54, 82, .04);
}
.next-action-block {
  min-width: 0;
  padding: 20px 24px;
  border-right: 1px solid #cfe1f3;
  background: var(--workbench-blue-soft);
}
.next-action-block strong,
.next-action-block small { display: block; }
.next-action-block strong {
  margin: 5px 0 4px;
  color: #126bb9;
  font-size: 20px;
  line-height: 1.35;
}
.next-action-block small {
  color: #58728d;
  font-size: 13px;
  line-height: 1.5;
  text-wrap: pretty;
}
.overview-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: center;
}
.overview-metric {
  min-width: 0;
  padding: 10px 24px;
  border-right: 1px solid var(--workbench-line);
}
.overview-metric:last-child { border-right: 0; }
.overview-metric span,
.overview-metric small { display: block; }
.overview-metric span {
  color: var(--workbench-muted);
  font-size: 12px;
  font-weight: 600;
}
.overview-metric strong {
  display: block;
  margin: 5px 0 3px;
  color: var(--workbench-ink);
  font-size: 22px;
  line-height: 1.25;
}
.overview-metric strong i {
  color: #8a98a8;
  font-size: 14px;
  font-style: normal;
  font-weight: 500;
}
.overview-metric small {
  overflow: hidden;
  color: var(--workbench-muted);
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.handoff-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-bottom: 20px;
  overflow: hidden;
  border: 1px solid var(--workbench-line);
  border-radius: 8px;
  background: #fff;
}
.handoff-step {
  position: relative;
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-width: 0;
  min-height: 82px;
  padding: 14px 18px;
  border: 0;
  border-right: 1px solid var(--workbench-line);
  background: #fff;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color .18s ease, box-shadow .18s ease;
}
.handoff-step:last-child { border-right: 0; }
.handoff-step:hover { z-index: 1; background: #f8fbfe; }
.handoff-step:active { background: #f1f7fd; }
.handoff-step:focus-visible {
  z-index: 2;
  outline: 2px solid var(--workbench-blue);
  outline-offset: -2px;
}
.handoff-step.active {
  z-index: 1;
  background: var(--workbench-blue-soft);
  box-shadow: inset 0 -3px 0 var(--workbench-blue);
}
.step-index {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border: 1px solid var(--workbench-line-strong);
  border-radius: 50%;
  background: #f7f9fb;
  color: #718196;
  font-size: 12px;
  font-weight: 700;
}
.handoff-step.done .step-index {
  border-color: #a8d3b8;
  background: #edf8f1;
  color: var(--workbench-green);
}
.handoff-step.active .step-index {
  border-color: var(--workbench-blue);
  background: var(--workbench-blue);
  color: #fff;
}
.step-copy,
.step-metric { min-width: 0; }
.step-copy b,
.step-copy small,
.step-metric strong,
.step-metric small { display: block; }
.step-copy b {
  color: var(--workbench-ink);
  font-size: 15px;
  line-height: 1.35;
}
.step-copy small,
.step-metric small {
  margin-top: 4px;
  overflow: hidden;
  color: var(--workbench-muted);
  font-size: 12px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-metric { text-align: right; }
.step-metric strong {
  color: var(--workbench-ink);
  font-size: 19px;
  line-height: 1.2;
}
.handoff-step.done .step-metric strong { color: var(--workbench-green); }
.handoff-step.active .step-copy b,
.handoff-step.active .step-metric strong { color: #126bb9; }

.machine-human-grid {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  align-items: start;
  gap: 20px;
  transition: grid-template-columns .2s ease;
}
.machine-human-grid.resource-collapsed { grid-template-columns: 58px minmax(0, 1fr); }
.left-panel,
.main-panel {
  min-width: 0;
  border: 1px solid var(--workbench-line);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 5px 20px rgba(27, 50, 74, .045);
}
.left-panel {
  display: flex;
  min-height: 0;
  flex-direction: column;
  padding: 20px;
  transition: padding .2s ease;
}
.resource-collapsed .left-panel { padding: 10px 8px; }
.resource-panel-head {
  display: flex;
  min-height: 36px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;
}
.resource-collapsed .resource-panel-head { justify-content: center; margin-bottom: 0; }
.resource-panel-head strong {
  display: block;
  margin-top: 3px;
  color: var(--workbench-ink);
  font-size: 17px;
  line-height: 1.35;
}
.resource-panel-content {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.main-panel { padding: 24px; }
.main-panel :deep(.el-tabs__header) { display: none; }
.main-panel :deep(.el-tabs__content) { overflow: visible; }
.stage-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 20px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--workbench-line);
}
.stage-heading > div { min-width: 0; }
.stage-heading h3 {
  margin: 4px 0 0;
  color: var(--workbench-ink);
  font-size: 21px;
  line-height: 1.35;
  letter-spacing: 0;
}
.stage-heading p {
  margin: 6px 0 0;
  color: var(--workbench-muted);
  font-size: 14px;
  line-height: 1.55;
  text-wrap: pretty;
}
.stage-heading > .el-tag { margin-top: 5px; flex-shrink: 0; }
.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  color: var(--workbench-ink);
  font-size: 14px;
  font-weight: 650;
}
.panel-title.with-gap { margin-top: 24px; }
.document-actions { display: flex; gap: 8px; margin-bottom: 14px; }
.document-actions :deep(.el-upload) { display: inline-flex; }
.resource-panel-content > .el-table { flex: 0 0 auto; }
.asset-scroll-region {
  min-height: 260px;
  max-height: 580px;
  flex: 1 1 auto;
  overflow: auto;
  overscroll-behavior: contain;
  padding-right: 4px;
  scrollbar-gutter: stable;
}
.asset-strip {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-content: start;
  gap: 12px;
  min-height: 100%;
}
.asset-card {
  min-width: 0;
  height: max-content;
  padding: 9px;
  border: 1px solid #e3e9f0;
  border-radius: 6px;
  background: #f9fbfd;
  transition: border-color .18s ease, background-color .18s ease, box-shadow .18s ease;
}
.asset-card:hover {
  border-color: #9dc5eb;
  background: #fff;
  box-shadow: 0 5px 14px rgba(31, 74, 113, .08);
}
.asset-card img,
.asset-placeholder {
  width: 100%;
  aspect-ratio: 4 / 3;
  border: 1px solid #e1e7ed;
  border-radius: 4px;
  background: #fff;
  object-fit: contain;
}
.asset-placeholder { display: grid; place-items: center; color: #a1adba; font-size: 12px; }
.asset-card span,
.asset-card small {
  display: block;
  margin-top: 7px;
  overflow: hidden;
  color: #566578;
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.asset-card small { margin-top: 3px; color: #8491a0; }

.stage-toolbar {
  display: flex;
  min-height: 64px;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 18px;
  padding: 13px 14px;
  border: 1px solid #e4eaf1;
  border-radius: 6px;
  background: #f8fafc;
}
.stage-toolbar .el-select { width: 188px; }
.stage-toolbar :deep(.el-button) { min-height: 36px; }
.candidate-gate { display: grid; gap: 16px; margin-bottom: 18px; }
.candidate-prepare-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.candidate-prepare-card {
  min-width: 0;
  padding: 20px;
  border: 1px solid #dfe6ee;
  border-radius: 8px;
  background: #fff;
}
.candidate-prepare-card.warning { border-color: #ebca92; background: #fffbf4; }
.prepare-card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.prepare-card-head strong { display: block; margin-top: 5px; color: var(--workbench-ink); font-size: 17px; line-height: 1.4; }
.prepare-eyebrow { display: block; color: var(--workbench-muted); font-size: 12px; font-weight: 600; line-height: 1.3; }
.prepare-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }
.prepare-metrics span {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid #e6ebf1;
  border-radius: 6px;
  background: #f8fafc;
  color: #667589;
  font-size: 12px;
  line-height: 1.35;
}
.prepare-metrics b { display: block; margin-top: 5px; color: var(--workbench-ink); font-size: 18px; line-height: 1.2; }
.text-generation-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
.mode-description,
.question-count-label { color: #657487; font-size: 13px; line-height: 1.5; }
.generation-summary { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; margin-bottom: 14px; color: #657487; font-size: 13px; line-height: 1.5; }
.candidate-filter-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 4px 0; }
.candidate-selection-bar {
  display: flex;
  min-height: 48px;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border: 1px solid #cce3f8;
  border-radius: 6px;
  background: var(--workbench-blue-soft);
}
.candidate-selection-bar span { margin-right: 4px; color: var(--workbench-ink); font-weight: 650; }
.parse-progress-card { margin-bottom: 18px; padding: 16px 18px; border: 1px solid #dfe6ee; border-radius: 6px; background: #fbfcfe; }
.parse-progress-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.parse-progress-head strong { min-width: 0; color: var(--workbench-ink); font-size: 14px; }
.parse-progress-meta { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 10px; color: #657487; font-size: 12px; line-height: 1.45; }
.parse-error { margin-top: 12px; }
.preview-box { display: flex; height: 430px; align-items: center; justify-content: center; overflow: hidden; border: 1px solid #dfe6ee; border-radius: 6px; background: #f4f7fa; }
.preview-stage { position: relative; display: flex; width: 100%; height: 100%; align-items: center; justify-content: center; }
.preview-stage img { width: 100%; height: 100%; object-fit: contain; }
.preview-bbox { position: absolute; border: 2px solid #dc5a5a; background: rgba(220, 90, 90, .13); box-shadow: 0 0 0 1px rgba(255, 255, 255, .85) inset; pointer-events: none; }
.evidence-detail { padding: 12px 8px 16px; }
.candidate-evidence { display: grid; gap: 10px; }
.candidate-image-block { padding: 12px; border: 1px solid #e1e7ed; border-radius: 6px; background: #f8fafc; }
.candidate-image-preview { display: block; width: 100%; max-width: 360px; max-height: 240px; border: 1px solid #e1e7ed; border-radius: 6px; background: #f4f7fa; }
.candidate-image-preview :deep(img) { max-width: 360px; max-height: 240px; object-fit: contain; }
.candidate-title-cell { display: grid; min-width: 0; gap: 8px; line-height: 1.55; }
.candidate-title-tags { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.candidate-option-summary { display: grid; min-width: 0; gap: 6px; line-height: 1.5; }
.candidate-option-summary strong { color: var(--workbench-ink); font-size: 12px; line-height: 1.35; }
.candidate-option-summary span { display: -webkit-box; min-width: 0; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.candidate-edit-form { padding-right: 8px; }
.candidate-edit-mode { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: #657487; }
.candidate-edit-options { display: grid; width: 100%; gap: 10px; }
.candidate-edit-option { display: grid; grid-template-columns: 38px minmax(0, 1fr); align-items: center; gap: 10px; }
.candidate-edit-option-key { display: grid; height: 34px; place-items: center; border: 1px solid #d8e0e8; border-radius: 4px; background: #f8fafc; color: var(--workbench-ink); font-weight: 600; }
.candidate-answer-group { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.candidate-answer-count { color: #657487; font-size: 12px; }
.section-title { margin: 12px 0 9px; color: var(--workbench-ink); font-weight: 650; }
.option-tag { margin: 0 8px 8px 0; }
.validation-groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.validation-group { padding: 10px; border: 1px solid #e3e8ee; border-radius: 6px; background: #f8fafc; }
.issue-line { margin-top: 7px; color: #b84d4d; font-size: 12px; line-height: 1.45; }
.related-image-list { display: flex; flex-direction: column; gap: 10px; }
.related-image-item { display: flex; align-items: flex-start; gap: 10px; }
.related-image-thumb { width: 58px; height: 58px; flex: 0 0 auto; border: 1px solid #dfe6ed; border-radius: 4px; background: #f4f7fa; }
.related-image-meta { min-width: 0; line-height: 1.45; }
.binding-confidence { margin-left: 6px; color: #657487; font-size: 12px; }
.related-image-actions { display: flex; gap: 8px; }
.muted-text { color: #8a97a6; font-size: 13px; }
.dispatch-panel { display: grid; gap: 18px; }
.dispatch-mode-field :deep(.el-form-item__content) { display: block; }
.dispatch-mode-help { margin-top: 8px; color: #718094; font-size: 13px; line-height: 1.5; }
.dispatch-question-cell { display: grid; min-width: 0; align-items: start; gap: 8px; padding: 6px 0; }
.dispatch-question-tags { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.dispatch-question-image { display: block; width: 100%; max-width: 180px; max-height: 108px; border: 1px solid #dfe6ed; border-radius: 6px; background: #f4f7fa; }
.dispatch-question-image :deep(img) { max-width: 180px; max-height: 108px; object-fit: contain; }
.dispatch-image-error { display: grid; width: 180px; height: 108px; place-items: center; background: #f4f7fa; color: #8a97a6; font-size: 12px; }
.dispatch-question-stem { color: var(--workbench-ink); line-height: 1.55; word-break: break-word; }
.dispatch-form { max-width: 880px; padding-top: 4px; }
.dispatch-form :deep(.el-select),
.dispatch-form :deep(.el-date-editor) { width: 100%; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 20px; }
.main-panel :deep(.el-table th.el-table__cell) { height: 50px; }
.main-panel :deep(.el-table td.el-table__cell) { height: 62px; }
.main-panel :deep(.el-table .cell) { font-size: 14px; line-height: 1.5; }

@media (max-width: 1400px) {
  .review-workbench { padding: 24px; }
  .handoff-step { grid-template-columns: 36px minmax(0, 1fr); padding: 13px 14px; }
  .step-metric { display: none; }
  .machine-human-grid { grid-template-columns: 310px minmax(0, 1fr); gap: 16px; }
  .candidate-prepare-card { padding: 16px; }
}

@media (max-width: 1120px) {
  .overview-band { grid-template-columns: 1fr; }
  .next-action-block { border-right: 0; border-bottom: 1px solid #cfe1f3; }
  .machine-human-grid { grid-template-columns: 280px minmax(0, 1fr); }
  .candidate-prepare-grid { grid-template-columns: 1fr; }
  .prepare-metrics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 980px) {
  .workbench-header { align-items: flex-start; }
  .header-actions { display: grid; grid-template-columns: minmax(0, 1fr) auto; }
  .machine-human-grid,
  .machine-human-grid.resource-collapsed { grid-template-columns: 1fr; }
  .left-panel { order: 2; }
  .asset-scroll-region { max-height: 480px; }
  .asset-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .parse-progress-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 760px) {
  .review-workbench { padding: 18px 12px 28px; }
  .workbench-header { display: block; margin-bottom: 16px; }
  .workbench-header h2 { font-size: 23px; }
  .header-actions { margin-top: 16px; }
  .task-selector,
  .header-actions .el-select { width: 100%; }
  .overview-metrics { grid-template-columns: 1fr; }
  .overview-metric { padding: 14px 18px; border-right: 0; border-bottom: 1px solid var(--workbench-line); }
  .overview-metric:last-child { border-bottom: 0; }
  .handoff-strip { display: flex; overflow-x: auto; scroll-snap-type: x mandatory; }
  .handoff-step { min-width: 220px; min-height: 76px; flex: 1 0 220px; scroll-snap-align: start; }
  .main-panel { padding: 18px 14px; }
  .stage-heading { display: block; margin-bottom: 16px; }
  .stage-heading > .el-tag { margin-top: 12px; }
  .stage-toolbar { display: block; padding: 12px; }
  .stage-toolbar .el-select,
  .stage-toolbar .el-button { width: 100%; margin: 0 0 8px; }
  .prepare-metrics,
  .form-grid { grid-template-columns: 1fr; }
  .candidate-filter-row,
  .candidate-selection-bar { display: block; }
  .candidate-filter-row .el-radio-group,
  .candidate-filter-row .el-button,
  .candidate-selection-bar .el-button { width: 100%; margin: 0 0 8px; }
  .asset-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .parse-progress-meta { grid-template-columns: 1fr; }
  .preview-box { height: 340px; }
  .main-panel :deep(.el-row) { display: block; margin-right: 0 !important; margin-left: 0 !important; }
  .main-panel :deep(.el-col) { width: 100%; max-width: 100%; margin-bottom: 12px; padding-right: 0 !important; padding-left: 0 !important; flex: 0 0 100%; }
}

@media (prefers-reduced-motion: reduce) {
  .machine-human-grid,
  .handoff-step,
  .asset-card { transition: none; }
}
</style>
