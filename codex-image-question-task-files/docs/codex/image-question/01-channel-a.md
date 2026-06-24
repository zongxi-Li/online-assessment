# 阶段 1：通道 A 与图片资源基础

## 进入条件

- 阶段 0 已完成或为 `COMPLETED_WITH_KNOWN_ISSUES`。
- 基线文档存在。
- 已明确 PDF、MinIO、数据库和任务系统接入点。
- `progress.md` 当前阶段为 1。

---

## 本阶段目标

处理存在独立内嵌图片对象的标准 PDF：

```text
PDF 上传
→ 逐页检测嵌入图片
→ 提取原始图片
→ 过滤无效对象
→ 生成原图、上下文图和缩略图
→ 提取标题与附近文字
→ 保存 PostgreSQL 和 MinIO
```

本阶段不实现扫描件 OCR 和 AI 出题。

---

## 实现要求

### 1. 模块边界

在现有架构中新增或扩展文档图片模块，职责至少包括：

- PDF 适配器。
- 页面检查。
- 内嵌图片提取。
- 图片过滤。
- 上下文截图。
- 附近文字关联。
- 图片去重。
- MinIO 存储。
- 数据库持久化。
- 页面级处理状态。
- 异步任务入口。

具体目录服从仓库现有分层，不要机械创建重复层。

### 2. 通道 A 提取

每页：

1. 获取内嵌图片对象。
2. 获取图片在页面中的 PDF 坐标。
3. 直接提取 JPEG、PNG 等原始字节。
4. 禁止先整页渲染再裁剪作为通道 A 主方案。
5. 允许为了生成 context 图而局部渲染页面。

### 3. 图片过滤

过滤规则集中到配置或策略类，至少考虑：

- 原始宽高。
- 像素面积。
- 最短边。
- 长宽比。
- 在页面中的显示面积。
- 页面覆盖率。
- 是否接近整页。
- 是否为细长文字条。
- 是否为小图标或装饰对象。
- 是否重复引用。

阈值不得散落在业务代码中。

### 4. 三类资源

每个有效图片生成：

#### raw

- PDF 中直接提取的干净原图。
- 用于题目展示。
- 尽量保留原始格式。
- 不做不必要的二次压缩。

#### context

- 根据图片 PDF 坐标局部渲染。
- 包含图片附近标题、箭头和检验说明。
- 主要用于 AI 理解。
- 默认 PNG。

#### thumbnail

- 用于管理端列表。
- 保持宽高比。
- 限制最大尺寸。
- 默认 JPEG。

### 5. 文字关联

优先使用 PDF 自带文本层。

需要提取：

- `section_title`
- `nearby_text`

规则至少包括：

1. 找到图片上方最近的短文本作为候选标题。
2. 根据图片垂直范围，匹配左右文本块。
3. 排除页眉、公司名、文件编号和整页无关内容。
4. 保持文本原顺序。
5. 自动结果允许后续人工修改。

### 6. 去重

两层去重：

- SHA-256：完全相同文件。
- pHash：视觉近似。

要求：

- 同一文档重复执行幂等。
- 同一 xref 多次引用不得重复入库。
- pHash 只能标记或谨慎合并，不得误删不同角度图片。
- 保存去重原因。

### 7. 统一领域对象

至少包含：

- document_id
- page_number
- image_index
- extraction_method=`EMBEDDED`
- bbox_pdf
- width
- height
- extension
- sha256
- perceptual_hash
- detection_confidence
- section_title
- nearby_text
- raw_object_key
- context_object_key
- thumbnail_object_key
- review_status
- model_metadata
- created_at
- updated_at

### 8. 数据库

至少新增或扩展：

#### document_page_extractions

- id
- document_id
- page_number
- route
- status
- embedded_image_count
- accepted_image_count
- error_message
- created_at
- updated_at
- `document_id + page_number` 唯一约束

#### document_image_assets

- id
- document_id
- page_number
- image_index
- extraction_method
- section_title
- nearby_text
- bbox_pdf
- raw_object_key
- context_object_key
- thumbnail_object_key
- width
- height
- sha256
- perceptual_hash
- detection_confidence
- review_status
- reviewed_by
- reviewed_at
- created_at
- updated_at

遵守现有主键、时间字段、软删除和租户字段规范。

审核状态至少包括：

- PENDING
- APPROVED
- REJECTED

### 9. MinIO

推荐对象键：

```text
documents/{document_id}/source/original.pdf
documents/{document_id}/assets/{asset_id}/raw.{ext}
documents/{document_id}/assets/{asset_id}/context.png
documents/{document_id}/assets/{asset_id}/thumbnail.jpg
```

数据库只保存对象键。接口访问时生成临时签名 URL。

### 10. 异步任务

复用现有任务系统。

至少支持：

- 创建提取任务。
- 页级处理。
- 任务进度。
- 单页失败隔离。
- 失败重试。
- 同一文档避免并发重复任务。
- 重复执行幂等。

如果仓库没有独立任务系统，可以先使用现有后台任务机制，但要留下阶段 4、5 可替换接口。

---

## 本阶段明确不做

- PaddleOCR。
- PP-Structure。
- 扫描件提取。
- 版面识别。
- AI 图片题生成。
- 微信小程序图片题改造。
- 无关的题库重构。

---

## 校验要求

### 单元测试

- [ ] 最小尺寸过滤。
- [ ] 长宽比过滤。
- [ ] 页面覆盖率过滤。
- [ ] 整页扫描图过滤。
- [ ] SHA-256。
- [ ] pHash。
- [ ] 图片坐标保存。
- [ ] 标题识别。
- [ ] nearby_text 匹配。
- [ ] 页眉过滤。
- [ ] 幂等键生成。

### 集成测试

- [ ] PDF 上传。
- [ ] 创建提取任务。
- [ ] 图片提取。
- [ ] MinIO 上传。
- [ ] 数据库写入。
- [ ] 重复执行幂等。
- [ ] 单页失败不影响其他页面。
- [ ] 签名 URL 可访问。
- [ ] 删除或失败时不存在明显孤儿对象。

### 样例验收

优先使用：

`tests/fixtures/documents/A28生产线标准检验指导书_20260618164552.pdf`

---

## 阶段验收标准

- [ ] A28 前 3 页能提取主要产品照片。
- [ ] 有效结果接近 14 张，但数量未写死。
- [ ] 细长文字条不作为产品照片。
- [ ] 标题、表格和装饰对象不作为产品照片。
- [ ] 第 4 页不生成错误产品照片。
- [ ] 每张图片均具有文档、页码、坐标和原图。
- [ ] 多数图片具有章节标题和附近说明。
- [ ] 重复解析不重复入库。
- [ ] 数据库迁移可从空库执行。
- [ ] 本阶段新增测试已执行。
- [ ] 未通过项已按两次修复规则处理。
- [ ] 第一阶段交付结果已记录到 `progress.md`。

---

## 完成动作

1. 更新 `progress.md`。
2. 更新 `known-issues.md`。
3. 写明真实测试结果。
4. 创建提交：

```text
feat(document-image): implement embedded PDF image extraction
```

5. 自动进入阶段 2。
