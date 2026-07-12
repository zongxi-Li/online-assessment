<template>
  <div class="page-container generation-page">
    <div class="page-toolbar">
      <div>
        <h2>AI 出题</h2>
        <p>按资料解析、考点确认、候选题生成、人工审核和正式入库完成文档出题闭环。</p>
      </div>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="AI 出题任务" name="tasks">
        <div class="task-actions">
          <el-select v-model="taskWorkshopId" placeholder="全部车间" clearable @change="onTaskWorkshopChange">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
          <el-button type="primary" :icon="Plus" :loading="creatingTask" @click="createEmptyTask">创建空任务</el-button>
        </div>

        <el-alert
          class="task-alert"
          type="info"
          :closable="false"
          show-icon
          title="任务已创建，尚未开始资料解析和题目生成。"
        />

        <el-table v-loading="loadingTasks" :data="tasks" border>
          <el-table-column prop="status" label="状态" width="150">
            <template #default="{ row }">
              <el-tag :type="statusTag(row.status)">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" min-width="180">
            <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
          </el-table-column>
          <el-table-column prop="created_by" label="创建人" min-width="180" />
          <el-table-column prop="total_candidate_count" label="候选题" width="100" />
          <el-table-column prop="passed_candidate_count" label="通过" width="90" />
          <el-table-column prop="failed_candidate_count" label="失败" width="90" />
          <el-table-column label="操作" width="190" align="center">
            <template #default="{ row }">
              <el-button :icon="View" text @click="openTask(row)">查看详情</el-button>
              <el-button :icon="Check" text type="primary" @click="openReviewWorkbench(row)">审核</el-button>
              <el-button :icon="Delete" text type="danger" :loading="deletingTaskId === row.id" @click="deleteTask(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-row">
          <el-pagination
            layout="prev, pager, next, total"
            :total="taskTotal"
            :page-size="taskPager.page_size"
            :current-page="taskPager.page"
            @current-change="page => { taskPager.page = page; loadTasks() }"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="旧版生成" name="legacy">
        <el-form :model="form" label-width="110px" class="generation-form">
          <el-form-item label="所属车间">
            <el-select v-model="form.workshop_id" placeholder="请选择车间" @change="syncDocuments">
              <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>

          <el-form-item label="培训资料">
            <el-select v-model="form.document_ids" multiple filterable placeholder="请选择已解析资料">
              <el-option
                v-for="item in availableDocuments"
                :key="item.id"
                :label="`${item.title} · ${item.file_version || '默认版本'}`"
                :value="item.id"
              />
            </el-select>
          </el-form-item>

          <el-form-item label="试卷名称">
            <el-input v-model="form.paper_name" placeholder="例如：A28 生产线检验培训试卷" />
          </el-form-item>

          <el-form-item label="题型配置">
            <el-table :data="form.question_types" border class="type-table">
              <el-table-column label="题型" min-width="180">
                <template #default="{ row }">
                  <el-select v-model="row.question_type" @change="onQuestionTypeChange(row)">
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
                  <el-select v-model="row.difficulty">
                    <el-option label="简单" value="easy" />
                    <el-option label="中等" value="medium" />
                    <el-option label="困难" value="hard" />
                  </el-select>
                </template>
              </el-table-column>
              <el-table-column width="70" align="center">
                <template #default="{ $index }">
                  <el-button
                    :icon="Delete"
                    circle
                    text
                    type="danger"
                    title="删除题型"
                    @click="form.question_types.splice($index, 1)"
                  />
                </template>
              </el-table-column>
            </el-table>
            <el-button class="add-type" :icon="Plus" @click="addType">添加题型</el-button>
            <p class="hint">这是原系统已有资料出题入口，生成草稿试卷并复用既有审核发布流程。</p>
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
      </el-tab-pane>
    </el-tabs>

    <el-dialog
      v-model="detailVisible"
      class="task-detail-dialog"
      width="min(1180px, calc(100vw - 48px))"
      top="4vh"
      :close-on-click-modal="false"
    >
      <template #header>
        <div class="detail-dialog-title">
          <div>
            <h3>AI 出题任务</h3>
            <span>{{ selectedTask?.id || '-' }}</span>
          </div>
          <el-tag v-if="selectedTask" :type="statusTag(selectedTask.status)" size="large">{{ selectedTask.status }}</el-tag>
        </div>
      </template>
      <template v-if="selectedTask">
        <div class="task-detail-shell">
          <div class="task-summary">
            <div class="task-summary-main">
              <span class="summary-label">创建信息</span>
              <strong>{{ formatDate(selectedTask.created_at) }}</strong>
              <p>{{ selectedTask.created_by || '-' }}</p>
            </div>
            <div class="summary-metrics">
              <div class="metric-item">
                <span>资料</span>
                <strong>{{ taskDocuments.length }}</strong>
              </div>
              <div class="metric-item">
                <span>考点</span>
                <strong>{{ confirmedKnowledgePoints.length }} / {{ knowledgePoints.length }}</strong>
              </div>
              <div class="metric-item">
                <span>候选题</span>
                <strong>{{ selectedTask.total_candidate_count }}</strong>
              </div>
              <div class="metric-item">
                <span>通过 / 失败</span>
                <strong>{{ selectedTask.passed_candidate_count }} / {{ selectedTask.failed_candidate_count }}</strong>
              </div>
            </div>
          </div>

          <div class="workflow-steps" aria-label="AI 出题流程">
            <button
              v-for="step in detailSteps"
              :key="step.name"
              type="button"
              :class="['workflow-step', { active: detailTab === step.name, ready: step.ready }]"
              @click="detailTab = step.name"
            >
              <span>{{ step.index }}</span>
              <strong>{{ step.label }}</strong>
              <em>{{ step.value }}</em>
            </button>
          </div>

          <el-alert
            class="task-alert"
            :type="taskHint.type"
            :closable="false"
            show-icon
            :title="taskHint.title"
          />

        <el-tabs v-model="detailTab" class="detail-tabs">
          <el-tab-pane label="资料" name="documents">
            <div class="inline-actions">
              <el-button :icon="Plus" :loading="attachingDocument" @click="openAttachDocumentDialog">选择已有资料</el-button>
              <el-upload :auto-upload="false" :show-file-list="false" :on-change="uploadTaskDocument">
                <el-button type="primary" :icon="Upload" :loading="uploadingDocument">上传资料</el-button>
              </el-upload>
              <el-button :icon="Refresh" :loading="loadingDocuments" @click="loadTaskDocuments">刷新</el-button>
            </div>
            <el-table v-loading="loadingDocuments" :data="taskDocuments" border>
              <el-table-column prop="original_filename" label="文件名" min-width="180" show-overflow-tooltip />
              <el-table-column prop="document_type" label="类型" width="90" />
              <el-table-column prop="file_size" label="大小" width="110">
                <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
              </el-table-column>
              <el-table-column prop="status" label="状态" width="130">
                <template #default="{ row }">
                  <el-tag :type="documentStatusTag(row.status)">{{ row.status }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="page_count" label="页数" width="80" />
              <el-table-column prop="error_message" label="失败原因" min-width="160" show-overflow-tooltip />
              <el-table-column label="操作" width="250" align="center">
                <template #default="{ row }">
                  <el-button size="small" type="primary" :icon="DataAnalysis" :loading="parsingDocumentV2Id === row.id || (visualParseTask?.documentId === row.id && isVisualParseTaskRunning(visualParseTask))" @click="parseTaskDocumentV2(row)">视觉解析 V2</el-button>
                  <el-button size="small" :icon="View" @click="openDocumentPages(row)">结果</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="解析结果" name="pages">
            <div v-if="!selectedDocument" class="document-picker-empty">
              <el-empty description="选择一份资料查看解析结果" />
              <div v-if="taskDocuments.length" class="document-picker-list">
                <button
                  v-for="item in taskDocuments"
                  :key="item.id"
                  type="button"
                  class="document-picker-item"
                  @click="openDocumentPages(item)"
                >
                  <strong>{{ item.original_filename }}</strong>
                  <span>{{ item.status }} · {{ item.page_count || 0 }} 页</span>
                </button>
              </div>
            </div>
            <template v-else>
              <div class="section-title">{{ selectedDocument.original_filename }}</div>
              <el-table v-loading="loadingPages" :data="documentPages" border>
                <el-table-column prop="page_number" label="页码" width="90" />
                <el-table-column prop="parse_channel" label="通道" width="120" />
                <el-table-column prop="parse_status" label="状态" width="120" />
                <el-table-column prop="normalized_text" label="文字" min-width="220" show-overflow-tooltip />
                <el-table-column label="操作" width="110" align="center">
                  <template #default="{ row }">
                    <el-button size="small" :icon="View" @click="openPageDetail(row)">查看</el-button>
                  </template>
                </el-table-column>
              </el-table>
              <div v-if="selectedPage" class="page-preview">
                <img v-if="selectedPage.rendered_image_url" :src="selectedPage.rendered_image_url" alt="页面预览" />
                <div class="region-list">
                  <div class="section-title">来源区域</div>
                  <el-tag v-for="region in selectedPage.regions" :key="region.id" class="region-tag">
                    {{ region.region_type }} · {{ region.coordinate_system }}
                  </el-tag>
                  <el-input v-model="selectedPage.normalized_text" type="textarea" :rows="5" readonly />
                </div>
              </div>
            </template>
          </el-tab-pane>

          <el-tab-pane label="视觉解析 V2" name="visualV2">
            <div v-if="!selectedDocument" class="document-picker-empty">
              <el-empty description="选择一份资料查看视觉解析 V2" />
            </div>
            <template v-else>
              <div class="inline-actions">
                <el-button type="primary" :icon="DataAnalysis" :loading="parsingDocumentV2Id === selectedDocument.id || isVisualParseTaskRunning(visualParseTask)" @click="parseTaskDocumentV2(selectedDocument)">视觉解析 V2</el-button>
                <el-button :icon="Refresh" :disabled="isVisualParseTaskRunning(visualParseTask)" @click="parseTaskDocumentV2(selectedDocument)">重新解析失败页</el-button>
                <el-button type="warning" :disabled="isVisualParseTaskRunning(visualParseTask)" @click="parseTaskDocumentV2(selectedDocument, true)">强制重跑 V2</el-button>
                <el-select v-model="selectedVisualPageNumber" clearable placeholder="页码" @change="loadVisualParseV2Results">
                  <el-option v-for="page in visualPages" :key="page.id" :label="`第 ${page.page_number} 页`" :value="page.page_number" />
                </el-select>
                <el-select v-model="visualQualityFilter" clearable placeholder="质量状态" @change="loadVisualParseV2Results">
                  <el-option label="通过" value="PASS" />
                  <el-option label="警告" value="WARNING" />
                  <el-option label="失败" value="FAILED" />
                </el-select>
                <el-button :icon="Refresh" :loading="loadingVisualBlocks || loadingKnowledgeBlocks" @click="loadVisualParseV2Results">刷新</el-button>
                <el-button :icon="Picture" :loading="extractingImageAssets" @click="extractSelectedDocumentImageAssets(false)">提取 PDF 原图</el-button>
                <el-button :icon="MagicStick" :loading="bindingImageKnowledge" @click="runSelectedDocumentImageBinding(false)">自动绑定知识块</el-button>
                <el-button :icon="MagicStick" :loading="cleaningKnowledgeBlocks" @click="cleanSelectedDocumentKnowledgeBlocks">清洗知识块</el-button>
                <el-button type="success" :disabled="!selectedSyncableKnowledgeBlocks.length" @click="confirmSelectedKnowledgeBlocks">确认/同步选中知识块</el-button>
                <el-button type="success" plain :disabled="!allConfirmedKnowledgeBlocks.length" @click="syncAllConfirmedKnowledgeBlocks">同步全部已确认知识块</el-button>
                <el-button type="success" plain :disabled="!pendingKnowledgeBlocks.length" @click="confirmAllPendingKnowledgeBlocks">确认全部待审核知识块</el-button>
                <el-button type="warning" :disabled="!selectedKnowledgeBlockRows.length" @click="disableSelectedKnowledgeBlocks">批量禁用</el-button>
                <el-button type="primary" :disabled="!candidateSourceKnowledgeBlocks.length" @click="generateCandidatesFromConfirmedBlocks">生成四选候选题</el-button>
              </div>
              <div v-if="visualParseTask" class="visual-parse-progress">
                <div class="visual-parse-progress-head">
                  <strong>{{ visualParseStageLabel }}</strong>
                  <el-tag :type="parseTaskStatusTag(visualParseTask.status)">{{ visualParseTask.status }}</el-tag>
                </div>
                <el-progress :percentage="visualParsePercent" :status="visualParseProgressStatus" />
                <div class="visual-parse-progress-meta">
                  <span>当前页 {{ visualParseCurrentPage }} / {{ visualParseTotalPages }}</span>
                  <span>当前尝试 {{ visualParseCurrentAttempt }} / {{ visualParseMaxAttempts }}</span>
                  <span>成功 {{ visualParseSucceededPages }} 页，失败 {{ visualParseFailedPages }} 页</span>
                  <span class="visual-parse-status-message">{{ visualParseStatusMessage }}</span>
                </div>
                <el-alert
                  v-if="['FAILED', 'PARTIAL_SUCCEEDED'].includes(visualParseTask.status)"
                  :type="visualParseTask.status === 'FAILED' ? 'error' : 'warning'"
                  show-icon
                  :closable="false"
                  :title="visualParseTask.errorMessage || visualParseTask.error_message || (visualParseTask.status === 'PARTIAL_SUCCEEDED' ? '部分页面解析失败，知识块可能不完整' : '视觉解析 V2 失败')"
                >
                  <template #default>
                    <div>失败阶段：{{ visualParseStageLabel }}</div>
                    <div v-if="visualParseTask.status === 'PARTIAL_SUCCEEDED'">解析完成：成功 {{ visualParseSucceededPages }} 页，失败 {{ visualParseFailedPages }} 页；可继续使用成功页面生成的知识块。</div>
                    <pre v-if="visualParseTask.metadata" class="visual-parse-error-meta">{{ JSON.stringify(visualParseTask.metadata, null, 2) }}</pre>
                  </template>
                </el-alert>
              </div>
              <div class="visual-v2-layout">
                <div class="visual-v2-preview">
                  <div v-if="currentVisualPage?.rendered_image_url" class="visual-v2-page-stage" :style="currentVisualPageStyle">
                    <img :src="currentVisualPage.rendered_image_url" alt="PDF 页面预览" />
                    <div v-if="selectedVisualBlockStyle" class="visual-v2-bbox" :style="selectedVisualBlockStyle" />
                  </div>
                  <el-empty v-else description="暂无页面预览" />
                </div>
                <div class="visual-v2-side">
                  <div class="section-title">PDF 原图资产</div>
                  <el-table v-loading="loadingImageAssets" :data="currentPageImageAssets" border height="220">
                    <el-table-column label="预览" width="92">
                      <template #default="{ row }">
                        <el-image
                          class="source-image-thumb"
                          :src="row.imageUrl || row.image_url"
                          fit="cover"
                          :preview-src-list="[row.imageUrl || row.image_url]"
                          preview-teleported
                        />
                      </template>
                    </el-table-column>
                    <el-table-column label="页码" width="90">
                      <template #default="{ row }">{{ (row.pageNumbers || row.page_numbers || []).join(', ') || '-' }}</template>
                    </el-table-column>
                    <el-table-column label="尺寸" width="110">
                      <template #default="{ row }">{{ row.width || '-' }} × {{ row.height || '-' }}</template>
                    </el-table-column>
                    <el-table-column label="大小" width="100">
                      <template #default="{ row }">{{ formatSize(row.fileSize || row.file_size) }}</template>
                    </el-table-column>
                    <el-table-column label="状态" width="120">
                      <template #default="{ row }"><el-tag>{{ row.reviewStatus || row.review_status }}</el-tag></template>
                    </el-table-column>
                  </el-table>
                  <div class="section-title">Visual Blocks</div>
                  <el-table v-loading="loadingVisualBlocks" :data="visualBlocks" border height="260" @row-click="row => selectedVisualBlock = row">
                    <el-table-column prop="page_number" label="页" width="60" />
                    <el-table-column prop="block_type" label="类型" width="110" />
                    <el-table-column prop="confidence" label="置信度" width="90" />
                    <el-table-column label="内容" min-width="180" show-overflow-tooltip>
                      <template #default="{ row }">{{ row.text || row.summary }}</template>
                    </el-table-column>
                  </el-table>
                  <div class="section-title">知识块</div>
                  <el-table v-loading="loadingKnowledgeBlocks" :data="knowledgeBlocks" border height="320" @selection-change="onKnowledgeBlockSelectionChange">
                    <el-table-column type="selection" width="45" />
                    <el-table-column prop="page_number" label="页" width="60" />
                    <el-table-column prop="knowledge_type" label="类型" width="160" show-overflow-tooltip />
                    <el-table-column prop="inspection_object" label="检查对象" min-width="150" show-overflow-tooltip />
                    <el-table-column prop="inspection_action" label="检查动作" min-width="130" show-overflow-tooltip />
                    <el-table-column prop="standard" label="标准要求" min-width="180" show-overflow-tooltip />
                    <el-table-column prop="quality_status" label="质量" width="100">
                      <template #default="{ row }"><el-tag :type="knowledgeBlockQualityTag(row.quality_status)">{{ knowledgeBlockQualityText(row.quality_status) }}</el-tag></template>
                    </el-table-column>
                    <el-table-column label="质量问题" min-width="160" show-overflow-tooltip>
                      <template #default="{ row }">{{ knowledgeBlockIssueText(row) }}</template>
                    </el-table-column>
                    <el-table-column label="绑定图片" min-width="220">
                      <template #default="{ row }">
                        <div v-if="relatedImages(row).length" class="related-image-list">
                          <div v-for="image in relatedImages(row)" :key="image.referenceId || image.reference_id" class="related-image-item">
                            <el-image
                              class="related-image-thumb"
                              :src="image.imageUrl || image.image_url"
                              fit="cover"
                              :preview-src-list="[image.imageUrl || image.image_url]"
                              preview-teleported
                            />
                            <div class="related-image-meta">
                              <div>
                                <el-tag size="small" :type="bindingStatusTag(image.reviewStatus || image.review_status)">
                                  {{ bindingStatusText(image.reviewStatus || image.review_status) }}
                                </el-tag>
                                <span class="binding-confidence">{{ formatConfidence(image.confidence) }}</span>
                              </div>
                              <div class="binding-method">{{ image.bindingMethod || image.binding_method }}</div>
                              <div class="related-image-actions">
                                <el-button
                                  size="small"
                                  text
                                  type="success"
                                  :disabled="(image.reviewStatus || image.review_status) === 'CONFIRMED'"
                                  @click.stop="confirmImageBinding(image)"
                                >
                                  确认
                                </el-button>
                                <el-button
                                  size="small"
                                  text
                                  type="danger"
                                  :disabled="(image.reviewStatus || image.review_status) === 'REJECTED'"
                                  @click.stop="rejectImageBinding(image)"
                                >
                                  驳回
                                </el-button>
                              </div>
                            </div>
                          </div>
                        </div>
                        <span v-else class="muted-text">未绑定</span>
                      </template>
                    </el-table-column>
                    <el-table-column prop="status" label="状态" width="120">
                      <template #default="{ row }"><el-tag :type="knowledgeBlockStatusTag(row.status)">{{ knowledgeBlockStatusText(row.status) }}</el-tag></template>
                    </el-table-column>
                    <el-table-column label="操作" width="180" align="center">
                      <template #default="{ row }">
                        <el-button :icon="Check" circle text title="确认" :disabled="row.status === 'CONFIRMED'" @click="confirmKnowledgeBlock(row)" />
                        <el-button :icon="View" circle text title="来源页" @click="showKnowledgeBlockSource(row)" />
                        <el-button :icon="Edit" circle text title="编辑" @click="openKnowledgeBlockEdit(row)" />
                      </template>
                    </el-table-column>
                  </el-table>
                </div>
              </div>
            </template>
          </el-tab-pane>

          <el-tab-pane label="考点库" name="knowledge">
            <div class="inline-actions">
              <el-select v-model="knowledgeFilters.document_id" clearable placeholder="按资料筛选" @change="loadKnowledgePoints">
                <el-option v-for="item in taskDocuments" :key="item.id" :label="item.original_filename" :value="item.id" />
              </el-select>
              <el-select v-model="knowledgeFilters.status" clearable placeholder="状态" @change="loadKnowledgePoints">
                <el-option label="自动提取" value="AUTO_EXTRACTED" />
                <el-option label="已确认" value="CONFIRMED" />
                <el-option label="已禁用" value="DISABLED" />
              </el-select>
              <el-input v-model="knowledgeFilters.keyword" clearable placeholder="搜索考点" @change="loadKnowledgePoints" />
              <el-button type="primary" :icon="MagicStick" :loading="extractingKnowledge" @click="extractKnowledge">提取考点</el-button>
            </div>
            <div class="inline-actions">
              <el-button
                type="success"
                :icon="Check"
                :disabled="!selectedKnowledgeRows.some(isPendingKnowledgePoint)"
                :loading="confirmingKnowledge"
                @click="confirmSelectedKnowledge"
              >
                确认选中考点
              </el-button>
              <el-button
                :disabled="!autoExtractedKnowledgePoints.length"
                :loading="confirmingKnowledge"
                @click="confirmAllAutoKnowledge"
              >
                一键确认全部自动提取
              </el-button>
              <span class="knowledge-summary-text">
                已确认 {{ confirmedKnowledgePoints.length }} / {{ allKnowledgePoints.length }}，当前列表 {{ knowledgePoints.length }} 条
              </span>
            </div>
            <el-table v-loading="loadingKnowledge" :data="knowledgePoints" border @selection-change="onKnowledgeSelectionChange">
              <el-table-column type="selection" width="45" />
              <el-table-column prop="knowledge_text" label="考点" min-width="220" show-overflow-tooltip />
              <el-table-column prop="category" label="分类" width="140" show-overflow-tooltip />
              <el-table-column prop="inspection_object" label="对象" width="110" show-overflow-tooltip />
              <el-table-column prop="standard" label="标准" width="120" show-overflow-tooltip />
              <el-table-column prop="status" label="状态" width="130">
                <template #default="{ row }">
                  <el-tag :type="knowledgeStatusTag(row.status)" effect="plain">{{ knowledgeStatusText(row.status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="210" align="center">
                <template #default="{ row }">
                  <el-button :icon="Edit" circle text title="编辑" @click="openKnowledgeEdit(row)" />
                  <el-button :icon="Check" circle text title="确认" :disabled="row.status === 'CONFIRMED'" @click="confirmKnowledge(row)" />
                  <el-button :icon="CircleClose" circle text title="禁用" @click="disableKnowledge(row)" />
                  <el-button :icon="Delete" circle text type="danger" title="删除" @click="deleteKnowledge(row)" />
                </template>
              </el-table-column>
            </el-table>
            <div class="inline-actions bottom-actions">
              <el-button :disabled="selectedKnowledgeRows.length !== 1" @click="openSplitDialog">拆分</el-button>
              <el-button :disabled="selectedKnowledgeRows.length < 2" @click="openMergeDialog">合并</el-button>
            </div>
          </el-tab-pane>

          <el-tab-pane label="候选题" name="candidates">
            <el-alert
              class="task-alert"
              type="warning"
              :closable="false"
              show-icon
              title="当前题目仅为候选题，尚未进入正式题库。"
            />
            <div class="inline-actions">
              <el-select v-model="candidateKnowledgePointIds" multiple collapse-tags clearable placeholder="选择已确认考点">
                <el-option
                  v-for="item in confirmedKnowledgePoints"
                  :key="item.id"
                  :label="item.knowledge_text"
                  :value="item.id"
                />
              </el-select>
              <el-button
                type="primary"
                :icon="MagicStick"
                :loading="generatingCandidates"
                :disabled="!confirmedKnowledgePoints.length"
                @click="generateCandidates"
              >
                {{ candidateGenerationButtonText }}
              </el-button>
              <el-button :icon="Refresh" :loading="loadingCandidates" @click="refreshCandidatePanel">刷新</el-button>
              <span class="knowledge-summary-text">{{ candidateGenerationHint }}</span>
              <el-tag v-if="candidatePollingActive" type="warning" effect="plain">正在等待生成/校验完成，完成后自动刷新</el-tag>
            </div>
            <el-descriptions v-if="selectedTask" :column="3" border class="candidate-counts">
              <el-descriptions-item label="候选题总数">{{ selectedTask.total_candidate_count }}</el-descriptions-item>
              <el-descriptions-item label="通过">{{ selectedTask.passed_candidate_count }}</el-descriptions-item>
              <el-descriptions-item label="失败">{{ selectedTask.failed_candidate_count }}</el-descriptions-item>
            </el-descriptions>
            <el-table v-loading="loadingCandidates" :data="candidates" border @selection-change="onCandidateSelectionChange">
              <el-table-column type="selection" width="45" />
              <el-table-column type="expand">
                <template #default="{ row }">
                  <div class="candidate-detail">
                    <div class="section-title">选项</div>
                    <el-tag
                      v-for="option in row.options"
                      :key="option.key"
                      class="option-tag"
                      :type="option.correct ? 'success' : 'info'"
                    >
                      {{ option.key }}. {{ option.content || option.text }}{{ option.correct ? '（正确）' : '' }}
                    </el-tag>
                    <div class="section-title">来源依据</div>
                    <el-descriptions :column="1" border>
                      <el-descriptions-item v-for="item in row.source_evidence" :key="item.knowledgePointId" :label="item.knowledgePointId">
                        {{ item.sourceText || item.source_text }}
                      </el-descriptions-item>
                    </el-descriptions>
                    <div class="section-title">校验结果</div>
                    <div class="validation-groups">
                      <div v-for="group in validationGroups(row)" :key="group.title" class="validation-group">
                        <strong>{{ group.title }}：</strong>
                        <el-tag :type="group.passed ? 'success' : 'danger'" size="small">{{ group.passed ? '通过' : '失败' }}</el-tag>
                        <div v-for="issue in group.issues" :key="`${issue.code}-${issue.field}`" class="issue-line">
                          {{ issue.field }} / {{ issue.code }}：{{ displayIssueReason(issue) }}
                        </div>
                      </div>
                    </div>
                    <div v-if="repairHistory(row).length" class="section-title">修复记录</div>
                    <div v-for="record in repairHistory(row)" :key="record.attempt" class="repair-line">
                      第{{ record.attempt }}次修复：
                      <span v-for="change in record.changes" :key="change.field">
                        {{ change.field }}：{{ change.before }} → {{ change.after }}
                      </span>
                    </div>
                    <div class="section-title">重复检测</div>
                    <el-tag :type="duplicateTag(row.duplicate_check_result?.maxLevel)">
                      {{ row.duplicate_check_result?.maxLevel || '未发现阻塞重复' }}
                    </el-tag>
                    <div v-for="item in row.duplicate_check_result?.matches || []" :key="`${item.targetType}-${item.targetId}`" class="issue-line">
                      {{ item.level }} · {{ item.targetType }} · {{ item.reason }}
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="question_type" label="题型" width="140" />
              <el-table-column prop="stem" label="题干" min-width="220" show-overflow-tooltip />
              <el-table-column prop="status" label="状态" width="140">
                <template #default="{ row }">
                  <el-tag :type="candidateStatusTag(row.status)" effect="plain">{{ candidateStatusText(row.status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="validation_status" label="校验" width="120">
                <template #default="{ row }">
                  <el-tag :type="validationStatusTag(row.validation_status)" effect="plain">{{ validationStatusText(row.validation_status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="generation_attempts" label="尝试" width="90" />
              <el-table-column label="操作" width="190" align="center">
                <template #default="{ row }">
                  <el-button
                    :icon="Refresh"
                    circle
                    text
                    title="重新校验"
                    :loading="validatingCandidateId === row.id"
                    @click="validateCandidate(row)"
                  />
                  <el-button
                    :icon="MagicStick"
                    circle
                    text
                    title="定向修复"
                    :disabled="row.validation_status !== 'FAILED' || row.generation_attempts >= 3"
                    :loading="repairingCandidateId === row.id"
                    @click="repairCandidate(row)"
                  />
                  <el-button
                    :icon="DataAnalysis"
                    circle
                    text
                    title="历史对比"
                    :disabled="!repairHistory(row).length"
                    @click="openCandidateCompare(row)"
                  />
                  <el-button :icon="Edit" circle text title="编辑候选题" :disabled="row.status === 'PUBLISHED'" @click="openCandidateEdit(row)" />
                  <el-button :icon="Check" circle text title="批准" :disabled="row.status !== 'PENDING_REVIEW' || row.validation_status !== 'PASSED'" @click="approveCandidate(row)" />
                  <el-button :icon="CircleClose" circle text title="驳回" :disabled="row.status === 'PUBLISHED'" @click="openRejectDialog(row)" />
                  <el-button :icon="MagicStick" circle text title="重新生成" @click="regenerateCandidate(row)" />
                  <el-button :icon="Upload" circle text title="正式入库" :disabled="row.status !== 'APPROVED'" @click="publishCandidate(row)" />
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="覆盖情况" name="coverage">
            <div class="coverage-grid" v-if="coverageSummary">
              <div class="coverage-card">
                <strong>确认考点</strong>
                <span>{{ coverageSummary.confirmedKnowledgePointCount }}</span>
              </div>
              <div class="coverage-card">
                <strong>自动校验覆盖</strong>
                <span>{{ coverageSummary.validatedCoveredCount }} / {{ coverageSummary.confirmedKnowledgePointCount }}</span>
                <el-progress :percentage="ratePercent(coverageSummary.validatedCoverageRate)" />
              </div>
              <div class="coverage-card">
                <strong>人工审核覆盖</strong>
                <span>{{ coverageSummary.approvedCoveredCount }} / {{ coverageSummary.confirmedKnowledgePointCount }}</span>
                <el-progress :percentage="ratePercent(coverageSummary.approvedCoverageRate)" />
              </div>
              <div class="coverage-card">
                <strong>正式入库覆盖</strong>
                <span>{{ coverageSummary.publishedCoveredCount }} / {{ coverageSummary.confirmedKnowledgePointCount }}</span>
                <el-progress :percentage="ratePercent(coverageSummary.publishedCoverageRate)" />
              </div>
            </div>
            <div class="inline-actions">
              <el-select v-model="coverageFilters.coverage_status" clearable placeholder="覆盖状态" @change="loadCoveragePoints">
                <el-option label="未覆盖" value="UNCOVERED" />
                <el-option label="已生成" value="CANDIDATE_GENERATED" />
                <el-option label="校验失败" value="VALIDATION_FAILED" />
                <el-option label="待审核" value="PENDING_REVIEW" />
                <el-option label="已批准" value="APPROVED" />
                <el-option label="已入库" value="PUBLISHED" />
              </el-select>
              <el-input v-model="coverageFilters.keyword" clearable placeholder="搜索来源或考点" @change="loadCoveragePoints" />
              <el-button :icon="Refresh" :loading="loadingCoverage" @click="loadCoverage">刷新覆盖</el-button>
              <el-button
                type="primary"
                :icon="MagicStick"
                :loading="generatingMissing"
                :disabled="!coverageMissingButtonEnabled"
                @click="generateMissingCandidates"
              >
                {{ coverageMissingButtonText }}
              </el-button>
            </div>
            <el-table v-loading="loadingCoverage" :data="coveragePoints" border @selection-change="onCoverageSelectionChange">
              <el-table-column type="selection" width="45" />
              <el-table-column prop="coverageStatus" label="覆盖状态" width="140">
                <template #default="{ row }">
                  <el-tag :type="coverageStatusTag(row.coverageStatus)" effect="plain">{{ coverageStatusText(row.coverageStatus) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="考点" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">{{ row.knowledgePoint.knowledge_text }}</template>
              </el-table-column>
              <el-table-column label="来源" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">{{ row.knowledgePoint.source_text }}</template>
              </el-table-column>
              <el-table-column label="候选题" width="120">
                <template #default="{ row }">{{ row.candidateIds.length }}</template>
              </el-table-column>
              <el-table-column label="正式题" width="120">
                <template #default="{ row }">{{ row.publishedQuestionIds.length }}</template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="审核与入库" name="review">
            <el-alert
              class="task-alert"
              type="info"
              :closable="false"
              show-icon
              title="发布后题目将进入原有题库，并可被组卷和考试功能使用。"
            />
            <div class="inline-actions">
              <el-button type="success" :disabled="!selectedApprovableCandidates.length" @click="batchApproveCandidates">
                批量批准 {{ selectedApprovableCandidates.length || '' }}
              </el-button>
              <el-button type="warning" :disabled="!selectedRejectableCandidates.length" @click="openBatchRejectDialog">
                批量驳回 {{ selectedRejectableCandidates.length || '' }}
              </el-button>
              <el-button type="primary" :disabled="!selectedPublishableCandidates.length" @click="confirmBatchPublish">
                批量正式入库 {{ selectedPublishableCandidates.length || '' }}
              </el-button>
              <el-button type="success" plain :disabled="!publishedCandidateRows.length" :loading="dispatchingPaper" @click="openDispatchDialog">
                组卷并下发 {{ publishedCandidateRows.length || '' }}
              </el-button>
              <span class="knowledge-summary-text">仅会处理所选题目中状态合规的候选题。</span>
            </div>
            <el-descriptions :column="4" border class="candidate-counts">
              <el-descriptions-item label="候选题">{{ selectedTask?.total_candidate_count || 0 }}</el-descriptions-item>
              <el-descriptions-item label="校验通过">{{ selectedTask?.passed_candidate_count || 0 }}</el-descriptions-item>
              <el-descriptions-item label="正式入库">{{ coverageSummary?.publishedCoveredCount || 0 }}</el-descriptions-item>
              <el-descriptions-item label="任务状态">{{ selectedTask?.status || '-' }}</el-descriptions-item>
              <el-descriptions-item label="可组卷">{{ publishedCandidateRows.length }}</el-descriptions-item>
            </el-descriptions>
            <el-table :data="candidates" border @selection-change="onCandidateSelectionChange">
              <el-table-column type="selection" width="45" />
              <el-table-column prop="stem" label="题干" min-width="260" show-overflow-tooltip />
              <el-table-column prop="status" label="状态" width="130">
                <template #default="{ row }">
                  <el-tag :type="candidateStatusTag(row.status)" effect="plain">{{ candidateStatusText(row.status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="validation_status" label="校验" width="110">
                <template #default="{ row }">
                  <el-tag :type="validationStatusTag(row.validation_status)" effect="plain">{{ validationStatusText(row.validation_status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="content_version" label="版本" width="80" />
              <el-table-column prop="published_question_id" label="正式题ID" min-width="180" show-overflow-tooltip />
              <el-table-column label="操作" width="230" align="center">
                <template #default="{ row }">
                  <el-button size="small" @click="openCandidateEdit(row)">编辑</el-button>
                  <el-button size="small" type="success" :disabled="row.status !== 'PENDING_REVIEW'" @click="approveCandidate(row)">批准</el-button>
                  <el-button size="small" type="primary" :disabled="row.status !== 'APPROVED'" @click="publishCandidate(row)">入库</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="knowledgeEditVisible" title="编辑考点" width="620px">
      <el-form :model="knowledgeForm" label-width="100px">
        <el-form-item label="分类"><el-input v-model="knowledgeForm.category" /></el-form-item>
        <el-form-item label="检查对象"><el-input v-model="knowledgeForm.inspection_object" /></el-form-item>
        <el-form-item label="检查动作"><el-input v-model="knowledgeForm.inspection_action" /></el-form-item>
        <el-form-item label="标准"><el-input v-model="knowledgeForm.standard" /></el-form-item>
        <el-form-item label="考点文本"><el-input v-model="knowledgeForm.knowledge_text" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="来源文本"><el-input v-model="knowledgeForm.source_text" type="textarea" :rows="3" readonly /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="knowledgeEditVisible = false">取消</el-button>
        <el-button type="primary" @click="saveKnowledge">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="knowledgeBlockEditVisible" title="编辑知识块" width="680px">
      <el-form :model="knowledgeBlockForm" label-width="110px">
        <el-form-item label="状态">
          <el-select v-model="knowledgeBlockForm.status">
            <el-option label="待审核" value="PENDING_REVIEW" />
            <el-option label="已确认" value="CONFIRMED" />
            <el-option label="已禁用" value="DISABLED" />
          </el-select>
        </el-form-item>
        <el-form-item label="类型"><el-input v-model="knowledgeBlockForm.knowledge_type" /></el-form-item>
        <el-form-item label="检查对象"><el-input v-model="knowledgeBlockForm.inspection_object" /></el-form-item>
        <el-form-item label="检查动作"><el-input v-model="knowledgeBlockForm.inspection_action" /></el-form-item>
        <el-form-item label="标准要求"><el-input v-model="knowledgeBlockForm.standard" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="验收条件"><el-input v-model="knowledgeBlockForm.acceptance_criteria" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="视觉说明"><el-input v-model="knowledgeBlockForm.visual_description" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="knowledgeBlockEditVisible = false">取消</el-button>
        <el-button type="primary" @click="saveKnowledgeBlock">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="splitVisible" title="拆分考点" width="680px">
      <el-input v-model="splitText" type="textarea" :rows="6" placeholder="每行一个新考点" />
      <template #footer>
        <el-button @click="splitVisible = false">取消</el-button>
        <el-button type="primary" @click="splitKnowledge">拆分</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="mergeVisible" title="合并考点" width="680px">
      <el-input v-model="mergeText" type="textarea" :rows="4" placeholder="合并后的考点文本" />
      <template #footer>
        <el-button @click="mergeVisible = false">取消</el-button>
        <el-button type="primary" @click="mergeKnowledge">合并</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="candidateCompareVisible" title="历史对比" width="820px">
      <template v-if="candidateCompareRow">
        <el-alert
          class="task-alert"
          type="info"
          :closable="false"
          show-icon
          title="历史对比仅展示候选题修复前后的变化，题目尚未进入正式题库。"
        />
        <el-empty v-if="!repairHistory(candidateCompareRow).length" description="暂无历史对比记录" />
        <template v-else>
          <div v-for="record in repairHistory(candidateCompareRow)" :key="record.attempt" class="compare-record">
            <div class="section-title">第{{ record.attempt }}次修复 · {{ formatDate(record.repairedAt) }}</div>
            <el-table :data="record.changes || []" border size="small">
              <el-table-column prop="field" label="字段" width="150" />
              <el-table-column label="修复前" min-width="220">
                <template #default="{ row: change }">{{ formatCompareValue(change.before) }}</template>
              </el-table-column>
              <el-table-column label="修复后" min-width="220">
                <template #default="{ row: change }">{{ formatCompareValue(change.after) }}</template>
              </el-table-column>
            </el-table>
            <div v-if="record.beforeCandidate || record.afterCandidate" class="compare-snapshots">
              <div class="compare-snapshot">
                <strong>修复前题干</strong>
                <p>{{ record.beforeCandidate?.stem || '-' }}</p>
                <strong>修复前选项</strong>
                <p>{{ optionSummary(record.beforeCandidate) }}</p>
              </div>
              <div class="compare-snapshot">
                <strong>修复后题干</strong>
                <p>{{ record.afterCandidate?.stem || '-' }}</p>
                <strong>修复后选项</strong>
                <p>{{ optionSummary(record.afterCandidate) }}</p>
              </div>
            </div>
          </div>
        </template>
      </template>
    </el-dialog>

    <el-dialog v-model="candidateEditVisible" title="编辑候选题" width="760px">
      <el-form :model="candidateForm" label-width="90px">
        <el-form-item label="题型">
          <el-select v-model="candidateForm.question_type">
            <el-option label="单项选择" value="single_choice" />
            <el-option label="四选二多选" value="multiple_choice" />
          </el-select>
        </el-form-item>
        <el-form-item label="题干"><el-input v-model="candidateForm.stem" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="选项">
          <div class="candidate-option-editor">
            <div v-for="(option, index) in candidateForm.options" :key="option.key || index" class="candidate-option-row">
              <el-input v-model="option.key" class="option-key-input" />
              <el-input v-model="option.content" />
              <el-checkbox v-model="option.correct" @change="syncCandidateAnswers">正确</el-checkbox>
            </div>
          </div>
        </el-form-item>
        <el-form-item label="关联考点">
          <el-select v-model="candidateForm.knowledge_point_ids" multiple filterable collapse-tags>
            <el-option v-for="item in confirmedKnowledgePoints" :key="item.id" :label="item.knowledge_text" :value="item.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="candidateEditVisible = false">取消</el-button>
        <el-button type="primary" @click="saveCandidateEdit">保存并使校验失效</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="rejectVisible" title="驳回候选题" width="560px">
      <el-form :model="rejectForm" label-width="90px">
        <el-form-item label="原因类型">
          <el-select v-model="rejectForm.rejectionCode">
            <el-option label="题干不清晰" value="STEM_UNCLEAR" />
            <el-option label="正确答案不准确" value="ANSWER_INACCURATE" />
            <el-option label="错误选项不合适" value="DISTRACTOR_BAD" />
            <el-option label="来源依据不足" value="EVIDENCE_INSUFFICIENT" />
            <el-option label="与现有题目重复" value="DUPLICATE" />
            <el-option label="其他" value="OTHER" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明"><el-input v-model="rejectForm.rejectionReason" type="textarea" :rows="4" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectVisible = false">取消</el-button>
        <el-button type="warning" @click="submitReject">确认驳回</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchResultVisible" title="批量操作结果" width="760px">
      <el-descriptions v-if="batchResult" :column="2" border>
        <el-descriptions-item label="成功">{{ batchResult.successCount }}</el-descriptions-item>
        <el-descriptions-item label="失败">{{ batchResult.failedCount }}</el-descriptions-item>
      </el-descriptions>
      <el-table :data="batchResult?.items || []" border>
        <el-table-column prop="candidateId" label="候选题ID" min-width="220" show-overflow-tooltip />
        <el-table-column prop="success" label="结果" width="90">
          <template #default="{ row }"><el-tag :type="row.success ? 'success' : 'danger'">{{ row.success ? '成功' : '失败' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" min-width="220" show-overflow-tooltip />
      </el-table>
    </el-dialog>

    <el-dialog v-model="dispatchVisible" title="组卷并下发考试" width="760px" class="dispatch-dialog">
      <el-alert
        class="task-alert"
        type="info"
        :closable="false"
        show-icon
        title="系统会使用当前任务中已正式入库的题目创建试卷版本，提交审核并发布后，再创建考试任务下发。"
      />
      <el-descriptions :column="3" border class="candidate-counts">
        <el-descriptions-item label="正式题">{{ publishedCandidateRows.length }}</el-descriptions-item>
        <el-descriptions-item label="总分">{{ dispatchTotalScore }}</el-descriptions-item>
        <el-descriptions-item label="车间">{{ selectedDispatchWorkshopName }}</el-descriptions-item>
      </el-descriptions>
      <el-form :model="dispatchForm" label-width="110px">
        <el-form-item label="试卷名称">
          <el-input v-model="dispatchForm.paperName" maxlength="200" placeholder="例如：A28 生产线标准检验考试" />
        </el-form-item>
        <el-form-item label="考试名称">
          <el-input v-model="dispatchForm.examName" maxlength="200" placeholder="例如：A28 生产线标准检验考试" />
        </el-form-item>
        <el-form-item label="下发车间">
          <el-select v-model="dispatchForm.workshopId" style="width: 100%" :disabled="Boolean(selectedTask?.workshop_id)" @change="onDispatchWorkshopChange">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <div class="dispatch-form-grid">
          <el-form-item label="每题分值">
            <el-input-number v-model="dispatchForm.scorePerQuestion" :min="0.5" :step="0.5" />
          </el-form-item>
          <el-form-item label="合格分">
            <el-input-number v-model="dispatchForm.passingScore" :min="0" :max="dispatchTotalScore || 10000" />
          </el-form-item>
          <el-form-item label="时长(分钟)">
            <el-input-number v-model="dispatchForm.durationMinutes" :min="1" :max="1440" />
          </el-form-item>
          <el-form-item label="考试次数">
            <el-input-number v-model="dispatchForm.maxAttempts" :min="1" :max="10" />
          </el-form-item>
        </div>
        <div class="dispatch-form-grid">
          <el-form-item label="目标类型">
            <el-select v-model="dispatchForm.targetType" @change="onDispatchTargetTypeChange">
              <el-option v-for="item in dispatchTargetOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="下发目标">
            <el-select v-model="dispatchForm.targetId" filterable placeholder="请选择下发目标">
              <el-option v-for="item in dispatchTargetItems" :key="item.id" :label="targetName(item)" :value="item.id" />
              <template #empty><div class="empty-hint">当前车间没有可用目标</div></template>
            </el-select>
          </el-form-item>
        </div>
        <div class="dispatch-form-grid">
          <el-form-item label="开始时间">
            <el-date-picker v-model="dispatchForm.startTime" type="datetime" placeholder="不填则立即可考" style="width: 100%" />
          </el-form-item>
          <el-form-item label="截止时间">
            <el-date-picker v-model="dispatchForm.endTime" type="datetime" placeholder="不填则不限制截止" style="width: 100%" />
          </el-form-item>
        </div>
        <el-form-item label="考试设置">
          <div class="dispatch-options">
            <el-checkbox v-model="dispatchForm.shuffleQuestions">打乱题目</el-checkbox>
            <el-checkbox v-model="dispatchForm.shuffleOptions">打乱选项</el-checkbox>
            <el-checkbox v-model="dispatchForm.showResultImmediately">立即显示成绩</el-checkbox>
            <el-checkbox v-model="dispatchForm.showAnswers">显示答案解析</el-checkbox>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dispatchVisible = false">取消</el-button>
        <el-button type="primary" :loading="dispatchingPaper" :disabled="!canSubmitDispatch" @click="submitDispatch">
          创建试卷并下发
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="attachDocumentVisible" title="选择已有培训资料" width="680px">
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="选择资料后会关联到当前 AI 出题任务，无需重复上传文件。关联后仍需点击视觉解析 V2。"
      />
      <el-table class="attach-document-table" :data="attachableDocuments" border>
        <el-table-column prop="title" label="资料名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="original_filename" label="文件名" min-width="180" show-overflow-tooltip />
        <el-table-column prop="file_type" label="类型" width="80" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'PARSED' ? 'success' : 'info'">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button size="small" type="primary" :loading="attachingDocumentId === row.id" @click="attachExistingDocument(row)">选择</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { Check, CircleClose, DataAnalysis, Delete, Edit, MagicStick, Picture, Plus, Refresh, Upload, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import {
  attachExistingQuestionGenerationTaskDocument,
  confirmSourceDocumentImageKnowledgeBinding,
  createQuestionGenerationTask,
  createExamTask,
  createPaperVersion,
  approveQuestionGenerationTaskCandidate,
  batchDisableKnowledgeBlocks,
  batchApproveQuestionGenerationTaskCandidates,
  batchConfirmKnowledgeBlocks,
  batchPublishQuestionGenerationTaskCandidates,
  batchRejectQuestionGenerationTaskCandidates,
  confirmQuestionGenerationTaskKnowledgePoint,
  deleteQuestionGenerationTask,
  deleteQuestionGenerationTaskKnowledgePoint,
  disableQuestionGenerationTaskKnowledgePoint,
  editQuestionGenerationTaskCandidate,
  extractSourceDocumentImageAssets,
  extractQuestionGenerationTaskKnowledgePoints,
  cleanKnowledgeBlocks,
  generateFromKnowledgeBlocks,
  generateMissingQuestionGenerationTaskCandidates,
  generateQuestionGenerationTaskCandidates,
  generateFromDocuments,
  getSourceDocumentParseTask,
  getQuestionGenerationTaskCoverage,
  getQuestionGenerationTask,
  getQuestionGenerationTaskDocumentPage,
  listQuestionGenerationTaskDocumentPages,
  listQuestionGenerationTaskDocuments,
  listQuestionGenerationTaskCandidates,
  listQuestionGenerationTaskCoveragePoints,
  listQuestionGenerationTaskKnowledgePoints,
  listQuestionGenerationTasks,
  listSourceDocumentImageAssets,
  listSourceDocumentImageKnowledgeBindings,
  listSourceDocumentKnowledgeBlocks,
  listSourceDocumentVisualBlocks,
  listTeams,
  listTrainingDocuments,
  listPositions,
  listWorkers,
  listWorkshops,
  mergeQuestionGenerationTaskKnowledgePoints,
  parseSourceDocumentV2,
  publishPaperVersion,
  publishQuestionGenerationTaskCandidate,
  regenerateQuestionGenerationTaskCandidate,
  repairQuestionGenerationTaskCandidate,
  rejectQuestionGenerationTaskCandidateReview,
  rejectSourceDocumentImageKnowledgeBinding,
  runSourceDocumentImageKnowledgeBinding,
  splitQuestionGenerationTaskKnowledgePoint,
  submitPaperReview,
  updateQuestionGenerationTaskKnowledgePoint,
  updateKnowledgeBlock,
  uploadQuestionGenerationTaskDocument,
  validateQuestionGenerationTaskCandidate,
} from '@/api'

const router = useRouter()
const activeTab = ref('tasks')
const workshops = ref([])
const teams = ref([])
const positions = ref([])
const workers = ref([])
const documents = ref([])
const generating = ref(false)
const creatingTask = ref(false)
const deletingTaskId = ref('')
const loadingTasks = ref(false)
const loadingCandidates = ref(false)
const loadingDocuments = ref(false)
const loadingPages = ref(false)
const loadingKnowledge = ref(false)
const loadingVisualBlocks = ref(false)
const loadingKnowledgeBlocks = ref(false)
const loadingImageAssets = ref(false)
const extractingImageAssets = ref(false)
const cleaningKnowledgeBlocks = ref(false)
const bindingImageKnowledge = ref(false)
const loadingCoverage = ref(false)
const generatingCandidates = ref(false)
const generatingMissing = ref(false)
const dispatchingPaper = ref(false)
const validatingCandidateId = ref('')
const repairingCandidateId = ref('')
const candidatePollingActive = ref(false)
const candidatePollingTimer = ref(null)
const taskWorkshopId = ref('')
const tasks = ref([])
const candidates = ref([])
const coverageSummary = ref(null)
const coveragePoints = ref([])
const taskDocuments = ref([])
const documentPages = ref([])
const knowledgePoints = ref([])
const allKnowledgePoints = ref([])
const selectedTask = ref(null)
const selectedDocument = ref(null)
const selectedPage = ref(null)
const selectedKnowledge = ref(null)
const selectedKnowledgeRows = ref([])
const selectedCandidateRows = ref([])
const selectedCoverageRows = ref([])
const detailVisible = ref(false)
const detailTab = ref('documents')
const uploadingDocument = ref(false)
const attachingDocument = ref(false)
const attachingDocumentId = ref('')
const attachDocumentVisible = ref(false)
const extractingKnowledge = ref(false)
const confirmingKnowledge = ref(false)
const parsingDocumentV2Id = ref('')
const visualParseTask = ref(null)
const visualParsePollingTimer = ref(null)
const knowledgeEditVisible = ref(false)
const knowledgeBlockEditVisible = ref(false)
const splitVisible = ref(false)
const mergeVisible = ref(false)
const candidateCompareVisible = ref(false)
const candidateEditVisible = ref(false)
const rejectVisible = ref(false)
const batchResultVisible = ref(false)
const dispatchVisible = ref(false)
const candidateCompareRow = ref(null)
const candidateEditRow = ref(null)
const rejectRow = ref(null)
const batchRejectMode = ref(false)
const batchResult = ref(null)
const splitText = ref('')
const mergeText = ref('')
const candidateKnowledgePointIds = ref([])
const visualPages = ref([])
const visualBlocks = ref([])
const knowledgeBlocks = ref([])
const sourceDocumentImageAssets = ref([])
const imageKnowledgeBindings = ref([])
const selectedVisualPageNumber = ref(null)
const selectedVisualBlock = ref(null)
const selectedKnowledgeBlockRows = ref([])
const visualQualityFilter = ref('')
const knowledgeBlockEditRow = ref(null)
const taskTotal = ref(0)
const taskPager = reactive({ page: 1, page_size: 20 })
const knowledgeFilters = reactive({ document_id: '', status: '', keyword: '' })
const coverageFilters = reactive({ coverage_status: '', keyword: '' })
const knowledgeForm = reactive({
  category: '',
  inspection_object: '',
  inspection_action: '',
  standard: '',
  knowledge_text: '',
  source_text: '',
})
const knowledgeBlockForm = reactive({
  status: 'PENDING_REVIEW',
  knowledge_type: 'INSPECTION_STANDARD',
  inspection_object: '',
  inspection_action: '',
  standard: '',
  acceptance_criteria: '',
  visual_description: '',
})
const candidateForm = reactive({
  question_type: 'single_choice',
  stem: '',
  options: [],
  correct_answers: [],
  knowledge_point_ids: [],
  source_evidence: [],
})
const rejectForm = reactive({
  rejectionCode: 'OTHER',
  rejectionReason: '',
})
const dispatchForm = reactive({
  paperName: '',
  examName: '',
  workshopId: '',
  scorePerQuestion: 5,
  passingScore: 60,
  durationMinutes: 60,
  maxAttempts: 1,
  targetType: 'WORKSHOP',
  targetId: '',
  startTime: null,
  endTime: null,
  shuffleQuestions: false,
  shuffleOptions: false,
  showResultImmediately: true,
  showAnswers: false,
})
const dispatchTargetOptions = [
  { label: '整个车间', value: 'WORKSHOP' },
  { label: '班组', value: 'TEAM' },
  { label: '岗位', value: 'POSITION' },
  { label: '指定工人', value: 'WORKER' },
]
const typeOptions = [
  { label: '单项选择题', value: 'single_choice' },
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

const availableDocuments = computed(() =>
  documents.value.filter(item => item.workshop_id === form.workshop_id && item.status === 'PARSED'),
)
const attachableDocuments = computed(() =>
  documents.value.filter(item =>
    String(item.file_type || '').toLowerCase() === 'pdf'
    && (!selectedTask.value?.workshop_id || item.workshop_id === selectedTask.value.workshop_id),
  ),
)
const totalScore = computed(() => form.question_types.reduce((sum, item) => sum + item.count * item.score, 0))
const confirmedKnowledgePoints = computed(() => allKnowledgePoints.value.filter(item => item.status === 'CONFIRMED'))
const pendingKnowledgeStatuses = ['AUTO_EXTRACTED', 'PENDING', 'PENDING_REVIEW']
const autoExtractedKnowledgePoints = computed(() => allKnowledgePoints.value.filter(item => pendingKnowledgeStatuses.includes(item.status)))
const parsedDocumentCount = computed(() => taskDocuments.value.filter(item => item.status === 'PARSED').length)
const currentVisualPage = computed(() => {
  if (!visualPages.value.length) return null
  if (!selectedVisualPageNumber.value) return visualPages.value[0]
  return visualPages.value.find(item => item.page_number === selectedVisualPageNumber.value) || visualPages.value[0]
})
const currentVisualPageStyle = computed(() => {
  const page = currentVisualPage.value
  if (!page?.width || !page?.height) return {}
  return { aspectRatio: `${page.width} / ${page.height}` }
})
const visualParsePercent = computed(() => Number(visualParseTask.value?.progressPercent ?? visualParseTask.value?.progress_percent ?? 0))
const visualParseStageLabel = computed(() =>
  visualParseTask.value?.currentStageLabel
  || visualParseTask.value?.current_stage_label
  || visualParseTask.value?.currentStage
  || visualParseTask.value?.current_stage
  || '-',
)
const visualParseProcessedPages = computed(() => Number(visualParseTask.value?.processedPages ?? visualParseTask.value?.processed_pages ?? 0))
const visualParseTotalPages = computed(() => Number(visualParseTask.value?.totalPages ?? visualParseTask.value?.total_pages ?? 0))
const visualParseMetadata = computed(() => visualParseTask.value?.metadata || {})
const visualParseCurrentPage = computed(() => Number(visualParseMetadata.value.current_page ?? visualParseProcessedPages.value))
const visualParseCurrentAttempt = computed(() => Number(visualParseMetadata.value.current_attempt ?? 1))
const visualParseMaxAttempts = computed(() => Number(visualParseMetadata.value.max_attempts ?? 1))
const visualParseSucceededPages = computed(() => Number(visualParseMetadata.value.succeeded_pages ?? visualParseMetadata.value.success_page_count ?? 0))
const visualParseFailedPages = computed(() => Number(visualParseMetadata.value.failed_pages ?? visualParseMetadata.value.failed_page_count ?? 0))
const visualParseStatusMessage = computed(() => visualParseMetadata.value.status_message || visualParseTask.value?.message || '-')
const visualParseProgressStatus = computed(() => {
  if (visualParseTask.value?.status === 'SUCCEEDED') return 'success'
  if (visualParseTask.value?.status === 'PARTIAL_SUCCEEDED') return 'warning'
  if (visualParseTask.value?.status === 'FAILED') return 'exception'
  return undefined
})
const selectedVisualBlockStyle = computed(() => {
  const page = currentVisualPage.value
  const block = selectedVisualBlock.value
  const bbox = block?.bbox || []
  if (!page || block?.page_number !== page.page_number || bbox.length !== 4) return null
  const pageWidth = Number(page.width) || Math.max(Number(bbox[2]) || 1, 1)
  const pageHeight = Number(page.height) || Math.max(Number(bbox[3]) || 1, 1)
  const [x1, y1, x2, y2] = bbox.map(item => Number(item) || 0)
  const clamp = value => Math.max(0, Math.min(100, value))
  return {
    left: `${clamp((Math.min(x1, x2) / pageWidth) * 100)}%`,
    top: `${clamp((Math.min(y1, y2) / pageHeight) * 100)}%`,
    width: `${clamp((Math.abs(x2 - x1) / pageWidth) * 100)}%`,
    height: `${clamp((Math.abs(y2 - y1) / pageHeight) * 100)}%`,
  }
})
const pendingKnowledgeBlocks = computed(() => knowledgeBlocks.value.filter(item => item.status === 'PENDING_REVIEW'))
const allConfirmedKnowledgeBlocks = computed(() => knowledgeBlocks.value.filter(item => item.status === 'CONFIRMED'))
const selectedSyncableKnowledgeBlocks = computed(() =>
  selectedKnowledgeBlockRows.value.filter(item => ['PENDING_REVIEW', 'CONFIRMED'].includes(item.status)),
)
const confirmedKnowledgeBlocks = computed(() => selectedKnowledgeBlockRows.value.filter(item => item.status === 'CONFIRMED'))
const candidateSourceKnowledgeBlocks = computed(() =>
  confirmedKnowledgeBlocks.value.length ? confirmedKnowledgeBlocks.value : allConfirmedKnowledgeBlocks.value,
)
const currentPageImageAssets = computed(() => {
  if (!selectedVisualPageNumber.value) return sourceDocumentImageAssets.value
  return sourceDocumentImageAssets.value.filter(item => {
    const pages = item.pageNumbers || item.page_numbers || []
    return pages.includes(selectedVisualPageNumber.value)
  })
})
const currentPageImageKnowledgeBindings = computed(() => {
  if (!selectedVisualPageNumber.value) return imageKnowledgeBindings.value
  return imageKnowledgeBindings.value.filter(item => Number(item.pageNumber || item.page_number) === Number(selectedVisualPageNumber.value))
})
const publishedCandidateRows = computed(() => {
  const seen = new Set()
  return candidates.value.filter(row => {
    const questionId = row.published_question_id || row.publishedQuestionId
    if (row.status !== 'PUBLISHED' || !questionId || seen.has(questionId)) return false
    seen.add(questionId)
    return true
  })
})
const dispatchTotalScore = computed(() =>
  Number((publishedCandidateRows.value.length * (Number(dispatchForm.scorePerQuestion) || 0)).toFixed(2)),
)
const selectedDispatchWorkshopName = computed(() =>
  workshops.value.find(item => item.id === dispatchForm.workshopId)?.name || '-',
)
const dispatchTargetItems = computed(() => {
  if (!dispatchForm.workshopId) return []
  if (dispatchForm.targetType === 'WORKSHOP') return workshops.value.filter(item => item.id === dispatchForm.workshopId)
  if (dispatchForm.targetType === 'TEAM') return teams.value.filter(item => item.workshop_id === dispatchForm.workshopId)
  if (dispatchForm.targetType === 'POSITION') return positions.value
  return workers.value.filter(item => item.workshop_id === dispatchForm.workshopId)
})
const canSubmitDispatch = computed(() =>
  Boolean(
    publishedCandidateRows.value.length
    && dispatchForm.paperName
    && dispatchForm.examName
    && dispatchForm.workshopId
    && dispatchForm.targetId
    && dispatchForm.scorePerQuestion > 0
    && dispatchForm.durationMinutes >= 1
    && dispatchForm.maxAttempts >= 1
    && dispatchForm.passingScore >= 0
    && dispatchForm.passingScore <= dispatchTotalScore.value,
  ),
)
const publishedCoveragePercent = computed(() => coverageSummary.value ? ratePercent(coverageSummary.value.publishedCoverageRate) : 0)
const selectedApprovableCandidates = computed(() =>
  selectedCandidateRows.value.filter(row => row.status === 'PENDING_REVIEW' && row.validation_status === 'PASSED'),
)
const selectedRejectableCandidates = computed(() =>
  selectedCandidateRows.value.filter(row => row.status !== 'PUBLISHED'),
)
const selectedPublishableCandidates = computed(() =>
  selectedCandidateRows.value.filter(row => row.status === 'APPROVED'),
)
const selectedUncoveredCoverageRows = computed(() =>
  selectedCoverageRows.value.filter(row => row.coverageStatus === 'UNCOVERED'),
)
const uncoveredCoverageRows = computed(() =>
  coveragePoints.value.filter(row => row.coverageStatus === 'UNCOVERED'),
)
const candidateGenerationButtonText = computed(() =>
  candidateKnowledgePointIds.value.length ? '生成选中考点候选题' : '生成全部确认考点候选题',
)
const candidateGenerationHint = computed(() =>
  candidateKnowledgePointIds.value.length
    ? `已选择 ${candidateKnowledgePointIds.value.length} 个考点`
    : `未选择时会为 ${confirmedKnowledgePoints.value.length} 个已确认考点生成`,
)
const coverageMissingButtonEnabled = computed(() =>
  Boolean(selectedUncoveredCoverageRows.value.length || uncoveredCoverageRows.value.length),
)
const coverageMissingButtonText = computed(() =>
  selectedUncoveredCoverageRows.value.length
    ? `为选中未覆盖考点补题 ${selectedUncoveredCoverageRows.value.length}`
    : `为全部未覆盖考点补题 ${uncoveredCoverageRows.value.length}`,
)
const detailSteps = computed(() => [
  {
    index: '01',
    label: '资料',
    name: 'documents',
    value: `${taskDocuments.value.length} 份`,
    ready: taskDocuments.value.length > 0,
  },
  {
    index: '02',
    label: '解析结果',
    name: 'pages',
    value: parsedDocumentCount.value ? `${parsedDocumentCount.value} 份已解析` : '待解析',
    ready: parsedDocumentCount.value > 0,
  },
  {
    index: '03',
    label: '考点库',
    name: 'knowledge',
    value: `${confirmedKnowledgePoints.value.length} 个已确认`,
    ready: confirmedKnowledgePoints.value.length > 0,
  },
  {
    index: '04',
    label: '候选题',
    name: 'candidates',
    value: `${selectedTask.value?.total_candidate_count || 0} 道`,
    ready: Boolean(selectedTask.value?.total_candidate_count),
  },
  {
    index: '05',
    label: '覆盖情况',
    name: 'coverage',
    value: `${publishedCoveragePercent.value}% 入库`,
    ready: Boolean(coverageSummary.value?.confirmedKnowledgePointCount),
  },
  {
    index: '06',
    label: '审核与入库',
    name: 'review',
    value: `${coverageSummary.value?.publishedCoveredCount || 0} 个考点`,
    ready: Boolean(coverageSummary.value?.approvedCoveredCount || coverageSummary.value?.publishedCoveredCount),
  },
])
const taskHint = computed(() => {
  if (!taskDocuments.value.length) {
    return { type: 'info', title: '先上传资料。上传后点击资料行右侧的视觉解析 V2，解析完成后会自动刷新视觉块和知识块。' }
  }
  if (!parsedDocumentCount.value) {
    return { type: 'warning', title: '资料已上传，尚未完成视觉解析。请在资料页点击视觉解析 V2。' }
  }
  if (!confirmedKnowledgePoints.value.length) {
    return { type: 'warning', title: '资料已解析。下一步进入考点库提取并确认可用于出题的原子考点。' }
  }
  if (!selectedTask.value?.total_candidate_count) {
    return { type: 'info', title: '考点已确认。下一步选择考点和题型，生成候选题。' }
  }
  if ((coverageSummary.value?.publishedCoveredCount || 0) === 0) {
    return { type: 'warning', title: '候选题仍未进入正式题库。请完成校验、批准和正式入库。' }
  }
  return { type: 'success', title: '已有候选题正式入库，可继续补齐覆盖或进入题库、组卷和考试验收。' }
})
const canGenerate = computed(() =>
  form.workshop_id
  && form.document_ids.length
  && form.paper_name
  && form.question_types.length
  && form.passing_score <= totalScore.value,
)

function isCandidateTaskRunning(status) {
  return ['PROCESSING', 'VALIDATING'].includes(status)
}

function clearCandidatePolling() {
  if (candidatePollingTimer.value) {
    clearTimeout(candidatePollingTimer.value)
    candidatePollingTimer.value = null
  }
  candidatePollingActive.value = false
}

function clearVisualParsePolling() {
  if (visualParsePollingTimer.value) {
    clearTimeout(visualParsePollingTimer.value)
    visualParsePollingTimer.value = null
  }
}

function startCandidatePolling() {
  clearCandidatePolling()
  candidatePollingActive.value = true
  let remaining = 45

  const tick = async () => {
    if (!selectedTask.value) {
      clearCandidatePolling()
      return
    }
    try {
      await refreshCandidatePanel()
      remaining -= 1
      if (!isCandidateTaskRunning(selectedTask.value.status) || remaining <= 0) {
        clearCandidatePolling()
        return
      }
      candidatePollingTimer.value = setTimeout(tick, 2000)
    } catch (error) {
      clearCandidatePolling()
    }
  }

  candidatePollingTimer.value = setTimeout(tick, 1200)
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

function statusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'COMPLETED') return 'success'
  if (['PROCESSING', 'VALIDATING', 'PARSING', 'EXTRACTING_KNOWLEDGE', 'PENDING_REVIEW'].includes(status)) return 'warning'
  return 'info'
}

function documentStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'PARSED') return 'success'
  if (status === 'PARSING') return 'warning'
  return 'info'
}

function parseTaskStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'SUCCEEDED') return 'success'
  if (status === 'PARTIAL_SUCCEEDED') return 'warning'
  if (['PENDING', 'RUNNING'].includes(status)) return 'warning'
  return 'info'
}

function formatSize(value) {
  if (!value) return '0 B'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

function formatConfidence(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '-'
  return `${Math.round(number * 100)}%`
}

function bindingStatusText(status) {
  if (status === 'CONFIRMED') return '已确认'
  if (status === 'REJECTED') return '已驳回'
  if (status === 'PENDING_REVIEW') return '待审核'
  return status || '-'
}

function bindingStatusTag(status) {
  if (status === 'CONFIRMED') return 'success'
  if (status === 'REJECTED') return 'danger'
  if (status === 'PENDING_REVIEW') return 'warning'
  return 'info'
}

function relatedImages(row) {
  const inline = row.relatedImages || row.related_images || []
  if (inline.length) return inline
  return currentPageImageKnowledgeBindings.value.filter(item => (item.knowledgeBlockId || item.knowledge_block_id) === row.id)
}

function syncDocuments() {
  form.document_ids = form.document_ids.filter(id => availableDocuments.value.some(item => item.id === id))
}

function isPendingKnowledgePoint(row) {
  return pendingKnowledgeStatuses.includes(row?.status)
}

function removeTaskFromView(taskId) {
  tasks.value = tasks.value.filter(item => item.id !== taskId)
  if (taskTotal.value > 0) taskTotal.value -= 1
  if (selectedTask.value?.id === taskId) {
    detailVisible.value = false
    selectedTask.value = null
    selectedDocument.value = null
    selectedPage.value = null
    candidates.value = []
    taskDocuments.value = []
    knowledgePoints.value = []
    coverageSummary.value = null
    coveragePoints.value = []
    clearCandidatePolling()
  }
}

function resetTaskScopedState() {
  clearCandidatePolling()
  clearVisualParsePolling()
  candidates.value = []
  coverageSummary.value = null
  coveragePoints.value = []
  taskDocuments.value = []
  documentPages.value = []
  knowledgePoints.value = []
  allKnowledgePoints.value = []
  selectedDocument.value = null
  selectedPage.value = null
  selectedKnowledge.value = null
  selectedKnowledgeRows.value = []
  selectedCandidateRows.value = []
  selectedCoverageRows.value = []
  candidateKnowledgePointIds.value = []
  visualParseTask.value = null
  knowledgeFilters.document_id = ''
  knowledgeFilters.status = ''
  knowledgeFilters.keyword = ''
}

function isCurrentTaskKnowledgePoint(row) {
  return Boolean(selectedTask.value?.id && row?.generation_task_id === selectedTask.value.id)
}

function addType() {
  form.question_types.push({ question_type: 'single_choice', count: 1, score: 2, difficulty: 'medium' })
}

function onQuestionTypeChange() {}

function openReviewWorkbench(row) {
  router.push({ path: '/generation-review', query: { taskId: row.id } })
}

function buildPayload() {
  return {
    ...form,
    question_types: form.question_types.map(item => ({
      question_type: item.question_type,
      source: 'text',
      count: item.count,
      score: item.score,
      difficulty: item.difficulty,
    })),
  }
}

async function loadTasks() {
  loadingTasks.value = true
  try {
    const res = await listQuestionGenerationTasks({
      page: taskPager.page,
      page_size: taskPager.page_size,
      workshop_id: taskWorkshopId.value || undefined,
    })
    tasks.value = res.data.items || []
    taskTotal.value = res.data.total || 0
  } finally {
    loadingTasks.value = false
  }
}

function onTaskWorkshopChange() {
  taskPager.page = 1
  loadTasks()
}

async function createEmptyTask() {
  if (!taskWorkshopId.value) {
    ElMessage.warning('请先选择车间再创建任务')
    return
  }
  creatingTask.value = true
  try {
    const res = await createQuestionGenerationTask({
      workshop_id: taskWorkshopId.value || undefined,
      metadata: { entry: 'admin-web-document-ai' },
    })
    ElMessage.success('任务已创建，尚未开始资料解析和题目生成。')
    taskPager.page = 1
    await loadTasks()
    await openTask(res.data)
  } finally {
    creatingTask.value = false
  }
}

async function deleteTask(row) {
  await ElMessageBox.confirm(
    '删除后该 AI 出题任务将从列表中移除；已正式入库的题目会保留在题库中。确定继续吗？',
    '删除 AI 出题任务',
    { type: 'warning' },
  )
  deletingTaskId.value = row.id
  try {
    await deleteQuestionGenerationTask(row.id)
    ElMessage.success('任务已删除')
    removeTaskFromView(row.id)
    await loadTasks()
  } finally {
    deletingTaskId.value = ''
  }
}

async function openTask(task) {
  resetTaskScopedState()
  selectedTask.value = task
  detailVisible.value = true
  detailTab.value = 'documents'
  loadingCandidates.value = true
  try {
    await Promise.all([loadTaskDocuments(), loadCandidates(), loadKnowledgeOverview(), loadKnowledgePoints(), loadCoverage()])
    if (isCandidateTaskRunning(selectedTask.value?.status)) {
      startCandidatePolling()
    }
  } finally {
    loadingCandidates.value = false
  }
}

async function loadCandidates() {
  if (!selectedTask.value) return
  const res = await listQuestionGenerationTaskCandidates(selectedTask.value.id, { page: 1, page_size: 100 })
  candidates.value = res.data.items || []
}

async function refreshSelectedTask() {
  if (!selectedTask.value) return
  const taskId = selectedTask.value.id
  try {
    const res = await getQuestionGenerationTask(taskId)
    selectedTask.value = res.data
    const index = tasks.value.findIndex(item => item.id === res.data.id)
    if (index >= 0) tasks.value[index] = res.data
  } catch (error) {
    if (error?.response?.status === 404) {
      removeTaskFromView(taskId)
      await loadTasks()
      return
    }
    throw error
  }
}

async function refreshCandidatePanel() {
  await Promise.all([refreshSelectedTask(), loadCandidates(), loadCoverage()])
}

async function generateCandidates() {
  if (!selectedTask.value) return
  generatingCandidates.value = true
  try {
    await generateQuestionGenerationTaskCandidates(selectedTask.value.id, {
      knowledgePointIds: candidateKnowledgePointIds.value,
      optionCount: 4,
    })
    ElMessage.success('候选题生成和校验已启动')
    await Promise.all([refreshCandidatePanel(), loadKnowledgeOverview(), loadKnowledgePoints()])
    startCandidatePolling()
  } finally {
    generatingCandidates.value = false
  }
}

async function validateCandidate(row) {
  validatingCandidateId.value = row.id
  try {
    await validateQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
    await refreshSelectedTask()
    await loadCandidates()
  } finally {
    validatingCandidateId.value = ''
  }
}

async function repairCandidate(row) {
  repairingCandidateId.value = row.id
  try {
    await repairQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
    await refreshSelectedTask()
    await loadCandidates()
  } finally {
    repairingCandidateId.value = ''
  }
}

function onCandidateSelectionChange(rows) {
  selectedCandidateRows.value = rows
}

function onCoverageSelectionChange(rows) {
  selectedCoverageRows.value = rows
}

function ratePercent(value) {
  return Math.round((Number(value) || 0) * 100)
}

function targetName(item) {
  return item.name || item.real_name || item.display_name || item.employee_no || item.username || item.id
}

function resetDispatchTarget() {
  dispatchForm.targetId = dispatchForm.targetType === 'WORKSHOP' ? dispatchForm.workshopId : ''
}

function onDispatchWorkshopChange() {
  resetDispatchTarget()
}

function onDispatchTargetTypeChange() {
  resetDispatchTarget()
}

function defaultDispatchName() {
  const documentName = taskDocuments.value[0]?.original_filename || taskDocuments.value[0]?.title || ''
  const base = documentName ? documentName.replace(/\.[^.]+$/, '') : 'AI 出题任务'
  return `${base} 考试`
}

function openDispatchDialog() {
  if (!publishedCandidateRows.value.length) {
    ElMessage.warning('请先将候选题正式入库，再进行组卷下发')
    return
  }
  const workshopId = selectedTask.value?.workshop_id || taskWorkshopId.value || workshops.value[0]?.id || ''
  const name = defaultDispatchName()
  Object.assign(dispatchForm, {
    paperName: `${name}试卷`,
    examName: name,
    workshopId,
    scorePerQuestion: 5,
    durationMinutes: 60,
    maxAttempts: 1,
    targetType: 'WORKSHOP',
    targetId: workshopId,
    startTime: null,
    endTime: null,
    shuffleQuestions: false,
    shuffleOptions: false,
    showResultImmediately: true,
    showAnswers: false,
  })
  dispatchForm.passingScore = Math.ceil(dispatchTotalScore.value * 0.6)
  dispatchVisible.value = true
}

function normalizeDateTime(value) {
  return value ? new Date(value).toISOString() : null
}

async function submitDispatch() {
  if (!canSubmitDispatch.value) {
    ElMessage.warning('请补全试卷、考试和下发目标信息')
    return
  }
  if (dispatchForm.startTime && dispatchForm.endTime && dispatchForm.endTime <= dispatchForm.startTime) {
    ElMessage.warning('截止时间必须晚于开始时间')
    return
  }
  dispatchingPaper.value = true
  try {
    const questions = publishedCandidateRows.value.map((row, index) => ({
      question_id: row.published_question_id || row.publishedQuestionId,
      section_name: row.question_type || 'single_choice',
      sort_order: index + 1,
      score: dispatchForm.scorePerQuestion,
    }))
    const paperRes = await createPaperVersion({
      name: dispatchForm.paperName,
      workshop_id: dispatchForm.workshopId,
      description: `由 AI 出题任务 ${selectedTask.value?.id || ''} 的已入库题目自动组卷`,
      duration_minutes: dispatchForm.durationMinutes,
      passing_score: dispatchForm.passingScore,
      config: {
        source: 'ai-generation-task',
        generation_task_id: selectedTask.value?.id,
        candidate_count: publishedCandidateRows.value.length,
      },
      questions,
    })
    const paperVersionId = paperRes.data.id
    await submitPaperReview(paperVersionId)
    await publishPaperVersion(paperVersionId)
    const examRes = await createExamTask({
      paper_version_id: paperVersionId,
      workshop_id: dispatchForm.workshopId,
      name: dispatchForm.examName,
      description: `由 AI 出题任务 ${selectedTask.value?.id || ''} 组卷下发`,
      targets: [{ target_type: dispatchForm.targetType, target_id: dispatchForm.targetId }],
      start_time: normalizeDateTime(dispatchForm.startTime),
      end_time: normalizeDateTime(dispatchForm.endTime),
      duration_minutes: dispatchForm.durationMinutes,
      passing_score: dispatchForm.passingScore,
      max_attempts: dispatchForm.maxAttempts,
      allow_retake: dispatchForm.maxAttempts > 1,
      show_result_immediately: dispatchForm.showResultImmediately,
      show_answers: dispatchForm.showAnswers,
      shuffle_questions: dispatchForm.shuffleQuestions,
      shuffle_options: dispatchForm.shuffleOptions,
      multiple_choice_scoring: 'ALL_OR_NOTHING',
      ordering_scoring: 'EXACT',
    })
    dispatchVisible.value = false
    ElMessage.success(`已创建并下发考试，覆盖 ${examRes.data.participant_count || 0} 名工人`)
  } finally {
    dispatchingPaper.value = false
  }
}

function duplicateTag(level) {
  if (['EXACT_DUPLICATE', 'NEAR_DUPLICATE'].includes(level)) return 'danger'
  if (level === 'POSSIBLE_DUPLICATE') return 'warning'
  return 'success'
}

async function loadCoverage() {
  if (!selectedTask.value) return
  loadingCoverage.value = true
  try {
    const [summary] = await Promise.all([
      getQuestionGenerationTaskCoverage(selectedTask.value.id),
      loadCoveragePoints(),
    ])
    coverageSummary.value = summary.data
  } finally {
    loadingCoverage.value = false
  }
}

async function loadCoveragePoints() {
  if (!selectedTask.value) return
  const res = await listQuestionGenerationTaskCoveragePoints(selectedTask.value.id, {
    page: 1,
    page_size: 100,
    coverage_status: coverageFilters.coverage_status || undefined,
    keyword: coverageFilters.keyword || undefined,
  })
  coveragePoints.value = res.data.items || []
}

async function generateMissingCandidates() {
  if (!selectedTask.value) return
  const rows = selectedUncoveredCoverageRows.value.length ? selectedUncoveredCoverageRows.value : uncoveredCoverageRows.value
  if (!rows.length) return
  generatingMissing.value = true
  try {
    await generateMissingQuestionGenerationTaskCandidates(selectedTask.value.id, {
      knowledgePointIds: rows.map(row => row.knowledgePoint.id),
      optionCount: 4,
      force: false,
    })
    ElMessage.success('已为未覆盖考点发起补题')
    await refreshCandidatePanel()
  } finally {
    generatingMissing.value = false
  }
}

function openCandidateEdit(row) {
  candidateEditRow.value = row
  candidateForm.question_type = row.question_type
  candidateForm.stem = row.stem
  candidateForm.options = (row.options || []).map(option => ({
    key: option.key,
    content: option.content || option.text || '',
    correct: Boolean(option.correct),
    knowledgePointId: option.knowledgePointId || option.knowledge_point_id || null,
  }))
  candidateForm.correct_answers = [...(row.correct_answers || [])]
  candidateForm.knowledge_point_ids = [...(row.knowledge_point_ids || [])]
  candidateForm.source_evidence = [...(row.source_evidence || [])]
  candidateEditVisible.value = true
}

function syncCandidateAnswers() {
  candidateForm.correct_answers = candidateForm.options.filter(option => option.correct).map(option => option.key)
}

async function saveCandidateEdit() {
  if (!selectedTask.value || !candidateEditRow.value) return
  syncCandidateAnswers()
  await editQuestionGenerationTaskCandidate(selectedTask.value.id, candidateEditRow.value.id, {
    question_type: candidateForm.question_type,
    stem: candidateForm.stem,
    options: candidateForm.options,
    correct_answers: candidateForm.correct_answers,
    knowledge_point_ids: candidateForm.knowledge_point_ids,
    source_evidence: candidateForm.source_evidence,
  })
  candidateEditVisible.value = false
  ElMessage.success('候选题已保存，需重新校验后才能批准')
  await refreshCandidatePanel()
}

async function approveCandidate(row) {
  await approveQuestionGenerationTaskCandidate(selectedTask.value.id, row.id, { comment: '人工审核通过' })
  ElMessage.success('候选题已批准')
  await refreshCandidatePanel()
}

function openRejectDialog(row) {
  rejectRow.value = row
  batchRejectMode.value = false
  rejectForm.rejectionCode = 'OTHER'
  rejectForm.rejectionReason = ''
  rejectVisible.value = true
}

function openBatchRejectDialog() {
  batchRejectMode.value = true
  rejectRow.value = null
  rejectForm.rejectionCode = 'OTHER'
  rejectForm.rejectionReason = ''
  rejectVisible.value = true
}

async function submitReject() {
  if (!selectedTask.value) return
  if (batchRejectMode.value) {
    const rows = selectedRejectableCandidates.value
    if (!rows.length) return
    const res = await batchRejectQuestionGenerationTaskCandidates(selectedTask.value.id, {
      candidateIds: rows.map(row => row.id),
      rejectionCode: rejectForm.rejectionCode,
      rejectionReason: rejectForm.rejectionReason,
    })
    showBatchResult(res.data)
  } else if (rejectRow.value) {
    await rejectQuestionGenerationTaskCandidateReview(selectedTask.value.id, rejectRow.value.id, {
      rejectionCode: rejectForm.rejectionCode,
      rejectionReason: rejectForm.rejectionReason,
    })
    ElMessage.success('候选题已驳回')
  }
  rejectVisible.value = false
  await refreshCandidatePanel()
}

async function publishCandidate(row) {
  await publishQuestionGenerationTaskCandidate(selectedTask.value.id, row.id)
  ElMessage.success('候选题已写入正式题库')
  await refreshCandidatePanel()
}

async function regenerateCandidate(row) {
  await regenerateQuestionGenerationTaskCandidate(selectedTask.value.id, row.id, { reason: '人工审核重新生成' })
  ElMessage.success('已基于原考点重新生成候选题')
  await refreshCandidatePanel()
}

async function batchApproveCandidates() {
  const rows = selectedApprovableCandidates.value
  if (!rows.length) return
  const res = await batchApproveQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: rows.map(row => row.id),
    comment: '批量人工审核通过',
  })
  showBatchResult(res.data)
  await refreshCandidatePanel()
}

async function confirmBatchPublish() {
  const rows = selectedPublishableCandidates.value
  if (!rows.length) return
  const single = rows.filter(row => row.question_type === 'single_choice').length
  const multiple = rows.filter(row => row.question_type === 'multiple_choice').length
  const covered = new Set(rows.flatMap(row => row.knowledge_point_ids || [])).size
  const message = `即将写入正式题库：题目数量 ${rows.length}，单选题 ${single}，多选题 ${multiple}，覆盖考点 ${covered}。发布后题目将进入原有题库，并可被组卷和考试功能使用。`
  if (!window.confirm(message)) return
  const res = await batchPublishQuestionGenerationTaskCandidates(selectedTask.value.id, {
    candidateIds: rows.map(row => row.id),
  })
  showBatchResult(res.data)
  await refreshCandidatePanel()
}

function showBatchResult(data) {
  batchResult.value = data
  batchResultVisible.value = true
}

function validationGroups(row) {
  const result = row.validation_result || {}
  if (result.knowledgeBlockValidation) {
    const validation = result.knowledgeBlockValidation
    const issues = validation.issues || []
    const byCode = codes => issues.filter(item => codes.includes(item.code))
    return [
      {
        title: '知识块候选题校验',
        passed: validation.passed,
        issues,
      },
      {
        title: '来源与结构',
        passed: !byCode([
          'OPTION_COUNT_INVALID',
          'QUESTION_TEXT_EMPTY',
          'SOURCE_KNOWLEDGE_BLOCK_NOT_FOUND',
          'SOURCE_KNOWLEDGE_BLOCK_NOT_CONFIRMED',
          'SOURCE_GROUNDING_MISSING',
          'CORRECT_ANSWER_SOURCE_MISSING',
          'SOURCE_KNOWLEDGE_BLOCK_IDS_MISSING',
        ]).length,
        issues: byCode([
          'OPTION_COUNT_INVALID',
          'QUESTION_TEXT_EMPTY',
          'SOURCE_KNOWLEDGE_BLOCK_NOT_FOUND',
          'SOURCE_KNOWLEDGE_BLOCK_NOT_CONFIRMED',
          'SOURCE_GROUNDING_MISSING',
          'CORRECT_ANSWER_SOURCE_MISSING',
          'SOURCE_KNOWLEDGE_BLOCK_IDS_MISSING',
        ]),
      },
      {
        title: '选项质量',
        passed: !byCode([
          'OPTION_TOO_SHORT',
          'OPTION_TOO_LONG',
          'OPTION_DUPLICATE',
          'OPTION_COPIES_STEM',
          'OPTION_COPIES_SOURCE_TEXT',
          'OPTION_TYPE_MISMATCH',
          'CORRECT_OPTION_LENGTH_BIAS',
        ]).length,
        issues: byCode([
          'OPTION_TOO_SHORT',
          'OPTION_TOO_LONG',
          'OPTION_DUPLICATE',
          'OPTION_COPIES_STEM',
          'OPTION_COPIES_SOURCE_TEXT',
          'OPTION_TYPE_MISMATCH',
          'CORRECT_OPTION_LENGTH_BIAS',
        ]),
      },
      {
        title: '干扰项质量',
        passed: !byCode(['WEAK_DISTRACTOR', 'NO_DISCRIMINATION_VALUE']).length,
        issues: byCode(['WEAK_DISTRACTOR', 'NO_DISCRIMINATION_VALUE']),
      },
      {
        title: '答案依据',
        passed: !byCode([
          'ANSWER_COUNT_INVALID',
          'KNOWLEDGE_BLOCK_NOT_CONFIRMED',
          'ANSWER_NOT_GROUNDED',
          'STEM_REVEALS_ANSWER',
        ]).length,
        issues: byCode([
          'ANSWER_COUNT_INVALID',
          'KNOWLEDGE_BLOCK_NOT_CONFIRMED',
          'ANSWER_NOT_GROUNDED',
          'STEM_REVEALS_ANSWER',
        ]),
      },
    ]
  }
  const hard = result.hardValidation || { passed: false, issues: [] }
  const semantic = result.semanticValidation || { passed: false, issues: [] }
  const semanticIssues = semantic.issues || []
  return [
    { title: '结构校验', passed: hard.passed, issues: hard.issues || [] },
    {
      title: '来源校验',
      passed: ![...(hard.issues || []), ...semanticIssues].some(item => ['SOURCE_EVIDENCE_MISSING', 'KNOWLEDGE_POINT_BINDING_INVALID', 'CORRECT_OPTION_UNGROUNDED'].includes(item.code)),
      issues: [...(hard.issues || []), ...semanticIssues].filter(item => ['SOURCE_EVIDENCE_MISSING', 'KNOWLEDGE_POINT_BINDING_INVALID', 'CORRECT_OPTION_UNGROUNDED'].includes(item.code)),
    },
    {
      title: '错误选项相似性',
      passed: ![...(hard.issues || []), ...semanticIssues].some(item => item.code === 'DISTRACTOR_TOO_SIMILAR'),
      issues: [...(hard.issues || []), ...semanticIssues].filter(item => item.code === 'DISTRACTOR_TOO_SIMILAR'),
    },
    {
      title: '错误选项歧义',
      passed: !semanticIssues.some(item => item.code === 'DISTRACTOR_AMBIGUOUS'),
      issues: semanticIssues.filter(item => item.code === 'DISTRACTOR_AMBIGUOUS'),
    },
    {
      title: '错误选项合理性',
      passed: !semanticIssues.some(item => ['DISTRACTOR_DIRECT_OPPOSITE', 'DISTRACTOR_TOO_CHILDISH'].includes(item.code)),
      issues: semanticIssues.filter(item => ['DISTRACTOR_DIRECT_OPPOSITE', 'DISTRACTOR_TOO_CHILDISH'].includes(item.code)),
    },
    {
      title: '题干简洁性',
      passed: !semanticIssues.some(item => item.code === 'STEM_NOT_CONCISE'),
      issues: semanticIssues.filter(item => item.code === 'STEM_NOT_CONCISE'),
    },
  ]
}

function displayIssueReason(issue) {
  const map = {
    WEAK_DISTRACTOR: '干扰项包含“允许、无要求、可忽略”等粗暴反向表述，容易被一眼排除。',
    CORRECT_OPTION_LENGTH_BIAS: '正确选项明显比错误选项更长，存在通过长度猜答案的风险。',
    OPTION_TYPE_MISMATCH: '选项类型不一致，例如把动作、状态、数值、对象混在一起比较。',
    ANSWER_NOT_GROUNDED: '正确答案与来源知识块的标准依据匹配度不足。',
    NO_DISCRIMINATION_VALUE: '选项缺少实际辨析价值。',
    OPTION_COPIES_SOURCE_TEXT: '选项整句复制了来源标准文本。',
    OPTION_COPIES_STEM: '选项复制了题干内容。',
    SOURCE_GROUNDING_MISSING: '缺少来源知识块的标准依据或原文证据。',
  }
  if (map[issue?.code]) return map[issue.code]
  if (['DISTRACTOR_DIRECT_OPPOSITE', 'DISTRACTOR_TOO_CHILDISH'].includes(issue?.code)) {
    return '错误项过于直接或幼稚，建议改为同业务语境下的非当前考点要求。'
  }
  return issue?.reason || '-'
}

function repairHistory(row) {
  return row.validation_result?.repairHistory || []
}

function openCandidateCompare(row) {
  candidateCompareRow.value = row
  candidateCompareVisible.value = true
}

function formatCompareValue(value) {
  if (value === undefined || value === null || value === '') return '-'
  if (typeof value === 'object') return JSON.stringify(value)
  return value
}

function optionSummary(candidate) {
  const options = candidate?.options || []
  if (!options.length) return '-'
  return options.map(option => `${option.key}. ${option.content || option.text || ''}${option.correct ? '（正确）' : ''}`).join('；')
}

function candidateStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'PENDING_REVIEW') return 'success'
  if (status === 'VALIDATING') return 'warning'
  return 'info'
}

function validationStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'PASSED') return 'success'
  if (status === 'PENDING') return 'warning'
  return 'info'
}

function candidateStatusText(status) {
  const map = {
    DRAFT: '草稿',
    VALIDATING: '校验中',
    PENDING_REVIEW: '待审核',
    APPROVED: '已批准',
    REJECTED: '已驳回',
    FAILED: '失败',
    PUBLISHED: '已入库',
  }
  return map[status] || status || '-'
}

function validationStatusText(status) {
  const map = {
    PENDING: '待校验',
    PASSED: '通过',
    FAILED: '失败',
  }
  return map[status] || status || '-'
}

function coverageStatusText(status) {
  const map = {
    UNCOVERED: '未覆盖',
    CANDIDATE_GENERATED: '已生成',
    VALIDATION_FAILED: '校验失败',
    PENDING_REVIEW: '待审核',
    APPROVED: '已批准',
    PUBLISHED: '已入库',
  }
  return map[status] || status || '-'
}

function coverageStatusTag(status) {
  if (status === 'PUBLISHED') return 'success'
  if (status === 'APPROVED' || status === 'PENDING_REVIEW') return 'warning'
  if (status === 'VALIDATION_FAILED') return 'danger'
  if (status === 'UNCOVERED') return 'info'
  return 'primary'
}

function knowledgeStatusText(status) {
  if (status === 'CONFIRMED') return '已确认'
  if (status === 'DISABLED') return '已禁用'
  if (pendingKnowledgeStatuses.includes(status)) return '待确认'
  return status || '-'
}

function knowledgeStatusTag(status) {
  if (status === 'CONFIRMED') return 'success'
  if (status === 'DISABLED') return 'info'
  return 'warning'
}

function knowledgeBlockStatusText(status) {
  const map = {
    DRAFT: '草稿',
    PENDING_REVIEW: '待审核',
    CONFIRMED: '已确认',
    DISABLED: '已禁用',
    FAILED: '失败',
  }
  return map[status] || status || '-'
}

function knowledgeBlockStatusTag(status) {
  if (status === 'CONFIRMED') return 'success'
  if (status === 'DISABLED') return 'info'
  if (status === 'FAILED') return 'danger'
  return 'warning'
}

function knowledgeBlockQualityText(status) {
  const map = { PASS: '通过', WARNING: '警告', FAILED: '失败' }
  return map[status] || '未清洗'
}

function knowledgeBlockQualityTag(status) {
  if (status === 'PASS') return 'success'
  if (status === 'FAILED') return 'danger'
  if (status === 'WARNING') return 'warning'
  return 'info'
}

function knowledgeBlockIssueText(row) {
  const issues = row.quality_issues || []
  if (!issues.length) return '-'
  return issues.map(item => item.message || item.code).join('；')
}

async function loadTaskDocuments() {
  if (!selectedTask.value) return
  loadingDocuments.value = true
  try {
    const res = await listQuestionGenerationTaskDocuments(selectedTask.value.id)
    taskDocuments.value = res.data || []
  } finally {
    loadingDocuments.value = false
  }
}

async function uploadTaskDocument(file) {
  if (!selectedTask.value || !file?.raw) return
  uploadingDocument.value = true
  try {
    const formData = new FormData()
    formData.append('file', file.raw)
    await uploadQuestionGenerationTaskDocument(selectedTask.value.id, formData)
    ElMessage.success('资料已上传')
    await loadTaskDocuments()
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
    await attachExistingQuestionGenerationTaskDocument(selectedTask.value.id, { document_id: row.id })
    ElMessage.success('已关联已有培训资料')
    attachDocumentVisible.value = false
    await loadTaskDocuments()
    await refreshSelectedTask()
  } finally {
    attachingDocumentId.value = ''
  }
}

async function parseTaskDocumentV2(row, forceReparse = false) {
  clearVisualParsePolling()
  parsingDocumentV2Id.value = row.id
  try {
    const res = await parseSourceDocumentV2(row.id, { mode: 'auto', enable_visual: true, force_reparse: forceReparse })
    selectedDocument.value = row
    detailTab.value = 'visualV2'
    visualParseTask.value = res.data
    ElMessage.success('视觉解析 V2 已启动')
    startVisualParsePolling(res.data.taskId || res.data.task_id)
  } finally {
    parsingDocumentV2Id.value = ''
  }
}

function isVisualParseTaskRunning(task) {
  return ['PENDING', 'RUNNING'].includes(task?.status)
}

function startVisualParsePolling(taskId) {
  if (!taskId) return
  clearVisualParsePolling()

  const tick = async () => {
    try {
      const res = await getSourceDocumentParseTask(taskId)
      visualParseTask.value = res.data
      if (res.data.status === 'SUCCEEDED') {
        clearVisualParsePolling()
        ElMessage.success('视觉解析 V2 完成')
        await loadTaskDocuments()
        await loadVisualParseV2Results()
        return
      }
      if (res.data.status === 'PARTIAL_SUCCEEDED') {
        clearVisualParsePolling()
        ElMessage.warning(res.data.errorMessage || res.data.error_message || '部分页面解析失败，已刷新可用知识块')
        await loadTaskDocuments()
        await loadVisualParseV2Results()
        return
      }
      if (['FAILED', 'CANCELLED'].includes(res.data.status)) {
        clearVisualParsePolling()
        ElMessage.error(res.data.errorMessage || res.data.error_message || '视觉解析 V2 失败')
        return
      }
      if (isVisualParseTaskRunning(res.data)) {
        visualParsePollingTimer.value = setTimeout(tick, 1000)
      }
    } catch (error) {
      clearVisualParsePolling()
    }
  }

  visualParsePollingTimer.value = setTimeout(tick, 1000)
}

async function openDocumentPages(row) {
  selectedDocument.value = row
  selectedPage.value = null
  detailTab.value = 'pages'
  loadingPages.value = true
  try {
    const res = await listQuestionGenerationTaskDocumentPages(selectedTask.value.id, row.id)
    documentPages.value = res.data || []
  } finally {
    loadingPages.value = false
  }
}

async function loadVisualParseV2Results() {
  if (!selectedDocument.value) return
  loadingVisualBlocks.value = true
  loadingKnowledgeBlocks.value = true
  loadingImageAssets.value = true
  try {
    const params = { page_size: 200 }
    if (selectedVisualPageNumber.value) params.page_number = selectedVisualPageNumber.value
    if (visualQualityFilter.value) params.quality_status = visualQualityFilter.value
    const imageParams = {}
    if (selectedVisualPageNumber.value) imageParams.page_number = selectedVisualPageNumber.value
    const [visual, knowledge, imageAssets, bindings] = await Promise.all([
      listSourceDocumentVisualBlocks(selectedDocument.value.id, params),
      listSourceDocumentKnowledgeBlocks(selectedDocument.value.id, params),
      listSourceDocumentImageAssets(selectedDocument.value.id, imageParams),
      listSourceDocumentImageKnowledgeBindings(selectedDocument.value.id, imageParams),
    ])
    visualPages.value = visual.data.pages || []
    visualBlocks.value = visual.data.blocks?.items || []
    knowledgeBlocks.value = knowledge.data.items || []
    sourceDocumentImageAssets.value = imageAssets.data.items || []
    imageKnowledgeBindings.value = bindings.data.items || []
    if (!selectedVisualPageNumber.value && visualPages.value.length) {
      selectedVisualPageNumber.value = visualPages.value[0].page_number
    }
    selectedKnowledgeBlockRows.value = []
  } finally {
    loadingVisualBlocks.value = false
    loadingKnowledgeBlocks.value = false
    loadingImageAssets.value = false
  }
}

async function extractSelectedDocumentImageAssets(force = false) {
  if (!selectedDocument.value) return
  extractingImageAssets.value = true
  try {
    const res = await extractSourceDocumentImageAssets(selectedDocument.value.id, { force })
    ElMessage.success(`PDF 原图提取完成：图片 ${res.data.imageAssetCount || 0} 张，位置 ${res.data.imageOccurrenceCount || 0} 处`)
    await loadVisualParseV2Results()
  } finally {
    extractingImageAssets.value = false
  }
}

async function runSelectedDocumentImageBinding(force = false) {
  if (!selectedDocument.value) return
  bindingImageKnowledge.value = true
  try {
    const res = await runSourceDocumentImageKnowledgeBinding(selectedDocument.value.id, {
      force,
      mode: 'VISUAL_MODEL_ANNOTATED_PAGE',
    })
    ElMessage.success(`图片知识块绑定完成：候选 ${res.data.candidatePairCount || 0} 对，待审绑定 ${res.data.referenceCount || 0} 条`)
    await loadVisualParseV2Results()
  } finally {
    bindingImageKnowledge.value = false
  }
}

async function confirmImageBinding(image) {
  if (!selectedDocument.value) return
  const referenceId = image.referenceId || image.reference_id
  if (!referenceId) return
  await confirmSourceDocumentImageKnowledgeBinding(selectedDocument.value.id, referenceId)
  ElMessage.success('图片绑定已确认')
  await loadVisualParseV2Results()
}

async function rejectImageBinding(image) {
  if (!selectedDocument.value) return
  const referenceId = image.referenceId || image.reference_id
  if (!referenceId) return
  await rejectSourceDocumentImageKnowledgeBinding(selectedDocument.value.id, referenceId)
  ElMessage.success('图片绑定已驳回')
  await loadVisualParseV2Results()
}

function onKnowledgeBlockSelectionChange(rows) {
  selectedKnowledgeBlockRows.value = rows
}

async function cleanSelectedDocumentKnowledgeBlocks() {
  if (!selectedDocument.value) return
  cleaningKnowledgeBlocks.value = true
  try {
    const res = await cleanKnowledgeBlocks(selectedDocument.value.id, { force: true })
    ElMessage.success(`知识块清洗完成，通过 ${res.data.passed || 0} 条，警告 ${res.data.warning || 0} 条，失败 ${res.data.failed || 0} 条`)
    await loadVisualParseV2Results()
  } finally {
    cleaningKnowledgeBlocks.value = false
  }
}

async function confirmKnowledgeBlock(row) {
  await updateKnowledgeBlock(row.id, { status: 'CONFIRMED' })
  ElMessage.success('知识块已确认')
  await loadVisualParseV2Results()
  await refreshKnowledgeState()
}

async function confirmSelectedKnowledgeBlocks() {
  if (!selectedDocument.value || !selectedSyncableKnowledgeBlocks.value.length) return
  const syncCount = selectedSyncableKnowledgeBlocks.value.length
  await batchConfirmKnowledgeBlocks(selectedDocument.value.id, {
    block_ids: selectedSyncableKnowledgeBlocks.value.map(item => item.id),
  })
  ElMessage.success(`已确认/同步 ${syncCount} 个知识块`)
  await loadVisualParseV2Results()
  await refreshKnowledgeState()
}

async function confirmAllPendingKnowledgeBlocks() {
  if (!selectedDocument.value || !pendingKnowledgeBlocks.value.length) return
  await batchConfirmKnowledgeBlocks(selectedDocument.value.id, { block_ids: pendingKnowledgeBlocks.value.map(item => item.id) })
  ElMessage.success('待审核知识块已确认')
  await loadVisualParseV2Results()
  await refreshKnowledgeState()
}

async function syncAllConfirmedKnowledgeBlocks() {
  if (!selectedDocument.value || !allConfirmedKnowledgeBlocks.value.length) return
  const syncCount = allConfirmedKnowledgeBlocks.value.length
  await batchConfirmKnowledgeBlocks(selectedDocument.value.id, {
    block_ids: allConfirmedKnowledgeBlocks.value.map(item => item.id),
  })
  ElMessage.success(`已同步 ${syncCount} 个已确认知识块`)
  await loadVisualParseV2Results()
  await refreshKnowledgeState()
}

async function disableSelectedKnowledgeBlocks() {
  if (!selectedDocument.value || !selectedKnowledgeBlockRows.value.length) return
  await batchDisableKnowledgeBlocks(selectedDocument.value.id, { block_ids: selectedKnowledgeBlockRows.value.map(item => item.id) })
  ElMessage.success('已禁用选中知识块')
  await loadVisualParseV2Results()
  await refreshKnowledgeState()
}

async function generateCandidatesFromConfirmedBlocks() {
  if (!selectedTask.value || !candidateSourceKnowledgeBlocks.value.length) return
  const sourceBlocks = candidateSourceKnowledgeBlocks.value
  const res = await generateFromKnowledgeBlocks(selectedTask.value.id, {
    knowledge_block_ids: sourceBlocks.map(item => item.id),
    question_types: ['single_choice'],
    option_count: 4,
    max_candidates: sourceBlocks.length,
  })
  ElMessage.success(`已生成四选候选题 ${res.data.created?.length || 0} 道`)
  await loadCandidates()
  await refreshKnowledgeState()
}

async function showKnowledgeBlockSource(row) {
  selectedVisualPageNumber.value = row.page_number
  const sourceIds = row.source_block_ids || []
  await loadVisualParseV2Results()
  selectedVisualBlock.value = visualBlocks.value.find(item => sourceIds.includes(item.id)) || null
}

function openKnowledgeBlockEdit(row) {
  knowledgeBlockEditRow.value = row
  Object.assign(knowledgeBlockForm, {
    status: row.status || 'PENDING_REVIEW',
    knowledge_type: row.knowledge_type || 'INSPECTION_STANDARD',
    inspection_object: row.inspection_object || '',
    inspection_action: row.inspection_action || '',
    standard: row.standard || '',
    acceptance_criteria: row.acceptance_criteria || '',
    visual_description: row.visual_description || '',
  })
  knowledgeBlockEditVisible.value = true
}

async function saveKnowledgeBlock() {
  if (!knowledgeBlockEditRow.value) return
  await updateKnowledgeBlock(knowledgeBlockEditRow.value.id, { ...knowledgeBlockForm })
  knowledgeBlockEditVisible.value = false
  ElMessage.success('知识块已保存')
  await loadVisualParseV2Results()
}

async function openPageDetail(row) {
  if (!selectedDocument.value) return
  const res = await getQuestionGenerationTaskDocumentPage(selectedTask.value.id, selectedDocument.value.id, row.id)
  selectedPage.value = res.data
}

async function extractKnowledge() {
  if (!selectedTask.value) return
  extractingKnowledge.value = true
  try {
    const res = await extractQuestionGenerationTaskKnowledgePoints(selectedTask.value.id)
    ElMessage.success(`已提取 ${res.data.created || 0} 个考点`)
    await Promise.all([loadKnowledgeOverview(), loadKnowledgePoints()])
  } finally {
    extractingKnowledge.value = false
  }
}

async function loadKnowledgeOverview() {
  if (!selectedTask.value) return
  const res = await listQuestionGenerationTaskKnowledgePoints(selectedTask.value.id, {
    page: 1,
    page_size: 100,
  })
  allKnowledgePoints.value = res.data.items || []
}

async function loadKnowledgePoints() {
  if (!selectedTask.value) return
  loadingKnowledge.value = true
  try {
    const res = await listQuestionGenerationTaskKnowledgePoints(selectedTask.value.id, {
      page: 1,
      page_size: 100,
      document_id: knowledgeFilters.document_id || undefined,
      status: knowledgeFilters.status || undefined,
      keyword: knowledgeFilters.keyword || undefined,
    })
    knowledgePoints.value = res.data.items || []
  } finally {
    loadingKnowledge.value = false
  }
}

async function refreshKnowledgeState() {
  await Promise.all([loadKnowledgeOverview(), loadKnowledgePoints(), loadCoverage()])
}

function openKnowledgeEdit(row) {
  selectedKnowledge.value = row
  Object.assign(knowledgeForm, {
    category: row.category || '',
    inspection_object: row.inspection_object || '',
    inspection_action: row.inspection_action || '',
    standard: row.standard || '',
    knowledge_text: row.knowledge_text || '',
    source_text: row.source_text || '',
  })
  knowledgeEditVisible.value = true
}

function onKnowledgeSelectionChange(rows) {
  selectedKnowledgeRows.value = rows
}

async function saveKnowledge() {
  await updateQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, selectedKnowledge.value.id, {
    category: knowledgeForm.category || null,
    inspection_object: knowledgeForm.inspection_object || null,
    inspection_action: knowledgeForm.inspection_action || null,
    standard: knowledgeForm.standard || null,
    knowledge_text: knowledgeForm.knowledge_text,
  })
  knowledgeEditVisible.value = false
  ElMessage.success('考点已更新')
  await refreshKnowledgeState()
}

async function confirmKnowledge(row) {
  if (row.status === 'CONFIRMED') return
  if (!isCurrentTaskKnowledgePoint(row)) {
    ElMessage.warning('考点数据已过期，已刷新当前任务考点列表')
    await refreshKnowledgeState()
    return
  }
  await confirmQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  ElMessage.success('考点已确认')
  knowledgeFilters.status = 'CONFIRMED'
  selectedKnowledgeRows.value = []
  await refreshKnowledgeState()
}

async function confirmKnowledgeRows(rows) {
  const pendingRows = rows.filter(row => isPendingKnowledgePoint(row) && isCurrentTaskKnowledgePoint(row))
  if (!pendingRows.length) {
    ElMessage.warning('当前没有可确认的考点，请先刷新或重新提取考点')
    await refreshKnowledgeState()
    return
  }
  confirmingKnowledge.value = true
  try {
    await Promise.all(pendingRows.map(row => confirmQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)))
    ElMessage.success(`已确认 ${pendingRows.length} 个考点`)
    knowledgeFilters.status = 'CONFIRMED'
    selectedKnowledgeRows.value = []
    await refreshKnowledgeState()
  } finally {
    confirmingKnowledge.value = false
  }
}

async function confirmSelectedKnowledge() {
  await confirmKnowledgeRows(selectedKnowledgeRows.value)
}

async function confirmAllAutoKnowledge() {
  await confirmKnowledgeRows(autoExtractedKnowledgePoints.value)
}

async function disableKnowledge(row) {
  await disableQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  await refreshKnowledgeState()
}

async function deleteKnowledge(row) {
  await deleteQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  await refreshKnowledgeState()
}

function openSplitDialog() {
  splitText.value = selectedKnowledgeRows.value[0]?.knowledge_text || ''
  splitVisible.value = true
}

async function splitKnowledge() {
  const source = selectedKnowledgeRows.value[0]
  const points = splitText.value.split('\n').map(item => item.trim()).filter(Boolean).map(text => ({ knowledge_text: text }))
  await splitQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, source.id, { points })
  splitVisible.value = false
  await refreshKnowledgeState()
}

function openMergeDialog() {
  mergeText.value = selectedKnowledgeRows.value.map(item => item.knowledge_text).join('；')
  mergeVisible.value = true
}

async function mergeKnowledge() {
  await mergeQuestionGenerationTaskKnowledgePoints(selectedTask.value.id, {
    point_ids: selectedKnowledgeRows.value.map(item => item.id),
    knowledge_text: mergeText.value,
  })
  mergeVisible.value = false
  await refreshKnowledgeState()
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
  const [workshopRes, documentRes, teamRes, positionRes, workerRes] = await Promise.all([
    listWorkshops(),
    listTrainingDocuments(),
    listTeams(),
    listPositions(),
    listWorkers({ page_size: 200 }),
  ])
  workshops.value = workshopRes.data || []
  documents.value = documentRes.data || []
  teams.value = teamRes.data || []
  positions.value = positionRes.data || []
  workers.value = workerRes.data?.items || []
  form.workshop_id = workshops.value[0]?.id || ''
  await loadTasks()
})

onBeforeUnmount(() => {
  clearCandidatePolling()
  clearVisualParsePolling()
})
</script>

<style scoped>
.page-toolbar{margin-bottom:24px}
h2{margin:0;font-size:22px}
h3{margin:24px 0 12px;font-size:16px}
p{margin:6px 0 0;color:#606266}
.task-actions{display:flex;gap:12px;align-items:center;margin-bottom:12px}
.task-actions .el-select{width:260px}
.task-alert{margin:12px 0 16px}
.pagination-row{display:flex;justify-content:flex-end;margin-top:16px}
.task-detail-dialog :deep(.el-dialog){
  max-width:1180px;
  border-radius:6px;
}
.task-detail-dialog :deep(.el-dialog__header){
  margin-right:0;
  padding:20px 24px 14px;
  border-bottom:1px solid #ebeef5;
}
.task-detail-dialog :deep(.el-dialog__body){
  padding:0;
}
.task-detail-dialog :deep(.el-dialog__headerbtn){
  top:18px;
}
.detail-dialog-title{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:16px;
  padding-right:36px;
}
.detail-dialog-title h3{
  margin:0 0 6px;
  font-size:18px;
  line-height:1.25;
}
.detail-dialog-title span{
  font-size:13px;
  color:#909399;
}
.task-detail-shell{
  max-height:calc(92vh - 74px);
  overflow:auto;
  padding:18px 24px 24px;
}
.task-summary{
  display:grid;
  grid-template-columns:minmax(220px,300px) 1fr;
  gap:16px;
  align-items:stretch;
  margin-bottom:14px;
}
.task-summary-main,
.metric-item{
  border:1px solid #e4e7ed;
  border-radius:6px;
  background:#fff;
}
.task-summary-main{
  padding:14px 16px;
}
.summary-label,
.metric-item span{
  display:block;
  color:#909399;
  font-size:12px;
  line-height:1.2;
}
.task-summary-main strong{
  display:block;
  margin-top:8px;
  color:#303133;
  font-size:16px;
}
.task-summary-main p{
  max-width:100%;
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap;
}
.summary-metrics{
  display:grid;
  grid-template-columns:repeat(4,minmax(0,1fr));
  gap:10px;
}
.metric-item{
  min-width:0;
  padding:12px 14px;
}
.metric-item strong{
  display:block;
  margin-top:8px;
  color:#303133;
  font-size:18px;
  line-height:1.2;
}
.workflow-steps{
  display:grid;
  grid-template-columns:repeat(6,minmax(0,1fr));
  gap:8px;
  margin-bottom:14px;
}
.workflow-step{
  min-width:0;
  min-height:74px;
  padding:10px 12px;
  border:1px solid #e4e7ed;
  border-radius:6px;
  background:#fff;
  text-align:left;
  cursor:pointer;
  transition:background-color .16s ease,border-color .16s ease,box-shadow .16s ease;
}
.workflow-step:hover{
  border-color:#a0cfff;
  box-shadow:0 2px 8px rgba(64,158,255,.12);
}
.workflow-step.active{
  border-color:#409eff;
  background:#ecf5ff;
}
.workflow-step.ready span{
  color:#409eff;
}
.workflow-step span{
  display:block;
  color:#c0c4cc;
  font-size:12px;
}
.workflow-step strong{
  display:block;
  margin-top:6px;
  color:#303133;
  font-size:14px;
  line-height:1.2;
}
.workflow-step em{
  display:block;
  margin-top:7px;
  overflow:hidden;
  color:#909399;
  font-size:12px;
  font-style:normal;
  text-overflow:ellipsis;
  white-space:nowrap;
}
.detail-tabs{margin-top:6px}
.detail-tabs :deep(.el-tabs__header){margin-bottom:16px}
.inline-actions{display:flex;gap:10px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.inline-actions .el-select{width:180px}
.inline-actions .el-input{width:220px}
.dispatch-form-grid{
  display:grid;
  grid-template-columns:repeat(2,minmax(0,1fr));
  column-gap:16px;
}
.dispatch-form-grid :deep(.el-select),
.dispatch-form-grid :deep(.el-date-editor){
  width:100%;
}
.dispatch-options{
  display:flex;
  flex-wrap:wrap;
  gap:8px 18px;
  line-height:32px;
}
.empty-hint{
  padding:8px 12px;
  color:#909399;
  text-align:center;
}
.knowledge-summary-text{
  color:#606266;
  font-size:13px;
  line-height:32px;
}
.bottom-actions{margin-top:12px}
.candidate-counts{margin:10px 0 12px}
.candidate-detail{padding:8px 4px 12px}
.option-tag{margin:0 8px 8px 0}
.visual-parse-progress{
  margin:0 0 14px;
  padding:12px 14px;
  border:1px solid #e4e7ed;
  border-radius:6px;
  background:#fff;
}
.visual-parse-progress-head{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:12px;
  margin-bottom:10px;
}
.visual-parse-progress-head strong{
  min-width:0;
  color:#303133;
  font-size:14px;
}
.visual-parse-progress-meta{
  display:flex;
  justify-content:space-between;
  gap:12px;
  margin-top:8px;
  color:#606266;
  font-size:12px;
}
.visual-parse-error-meta{
  max-height:120px;
  overflow:auto;
  margin:8px 0 0;
  white-space:pre-wrap;
  word-break:break-word;
}
.visual-v2-layout{display:grid;grid-template-columns:minmax(260px,420px) 1fr;gap:16px;align-items:start}
.visual-v2-preview{min-height:320px;border:1px solid #dcdfe6;border-radius:4px;background:#f5f7fa;display:flex;align-items:center;justify-content:center;overflow:hidden;padding:8px}
.visual-v2-page-stage{position:relative;width:100%;max-height:640px;background:#fff}
.visual-v2-page-stage img{display:block;width:100%;height:100%;object-fit:contain}
.visual-v2-bbox{position:absolute;border:2px solid #f56c6c;background:rgba(245,108,108,.14);box-shadow:0 0 0 1px rgba(255,255,255,.8) inset;pointer-events:none}
.visual-v2-side{min-width:0;display:grid;gap:12px}
.source-image-thumb{width:58px;height:58px;border:1px solid #e4e7ed;border-radius:4px;background:#f5f7fa}
.related-image-list{display:flex;flex-direction:column;gap:8px}
.related-image-item{display:flex;gap:8px;align-items:flex-start}
.related-image-thumb{width:52px;height:52px;border:1px solid #e4e7ed;border-radius:4px;background:#f5f7fa;flex:0 0 auto}
.related-image-meta{min-width:0;line-height:1.4}
.binding-confidence{margin-left:6px;color:#606266;font-size:12px}
.binding-method{font-size:12px;color:#909399;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:130px}
.related-image-actions{display:flex;gap:4px}
.muted-text{color:#909399}
.validation-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.validation-group{border:1px solid #ebeef5;border-radius:4px;padding:8px;background:#fafafa}
.issue-line{margin-top:6px;font-size:12px;color:#c45656}
.repair-line{margin:6px 0;font-size:13px;color:#606266}
.section-title{font-weight:600;margin:6px 0 12px;color:#303133}
.document-picker-empty{
  padding:24px 0 8px;
}
.document-picker-list{
  display:grid;
  grid-template-columns:repeat(auto-fit,minmax(220px,1fr));
  gap:10px;
  max-width:760px;
  margin:0 auto;
}
.document-picker-item{
  min-width:0;
  padding:12px 14px;
  border:1px solid #e4e7ed;
  border-radius:6px;
  background:#fff;
  text-align:left;
  cursor:pointer;
  transition:border-color .16s ease,background-color .16s ease;
}
.document-picker-item:hover{
  border-color:#409eff;
  background:#f5f9ff;
}
.document-picker-item strong,
.document-picker-item span{
  display:block;
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap;
}
.document-picker-item strong{
  color:#303133;
  font-size:14px;
}
.document-picker-item span{
  margin-top:6px;
  color:#909399;
  font-size:12px;
}
.compare-record{margin-bottom:18px}
.compare-snapshots{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
.compare-snapshot{border:1px solid #ebeef5;border-radius:4px;padding:10px;background:#fafafa}
.compare-snapshot p{margin:6px 0 10px;color:#606266;word-break:break-word}
.page-preview{display:grid;grid-template-columns:minmax(220px,320px) 1fr;gap:16px;margin-top:14px;align-items:start}
.page-preview img{width:100%;border:1px solid #dcdfe6;border-radius:4px;background:#f5f7fa}
.region-list{min-width:0}
.region-tag{margin:0 6px 6px 0}
.generation-form{max-width:980px}
.generation-form :deep(.el-select){width:100%}
.type-table{width:100%}
.add-type{margin-top:10px}
.hint{margin:8px 0 0;font-size:13px;color:#909399}
.total-score{margin-left:16px;color:#606266}
@media(max-width:1100px){
  .task-summary{grid-template-columns:1fr}
  .workflow-steps{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media(max-width:768px){
  .task-actions{display:block}
  .task-actions .el-select{width:100%;margin-bottom:10px}
  .task-detail-dialog{width:calc(100vw - 20px)!important}
  .task-detail-shell{max-height:calc(96vh - 72px);padding:14px}
  .summary-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
  .workflow-steps{grid-template-columns:repeat(2,minmax(0,1fr))}
  .inline-actions{display:block}
  .inline-actions .el-select,.inline-actions .el-input{width:100%;margin-bottom:10px}
  .page-preview{display:block}
  .page-preview img{margin-bottom:12px}
  .compare-snapshots{display:block}
  .compare-snapshot{margin-bottom:10px}
  .generation-form{padding:0 12px}
  .generation-form :deep(.el-form-item){display:block}
  .generation-form :deep(.el-form-item__content){margin-left:0!important}
  .type-table{overflow-x:auto}
}
</style>
