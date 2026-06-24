# 阶段 3：AI 图片题生成闭环

## 进入条件

- 阶段 2 已完成或为 `COMPLETED_WITH_KNOWN_ISSUES`。
- 已存在审核通过的图片资源。
- 已明确题库模型和 AI Provider 接入点。
- `progress.md` 当前阶段为 3。

---

## 本阶段目标

实现：

```text
选择审核通过的图片
→ 组合原图、上下文图和检验文字
→ 多模态 AI 生成单选题草稿
→ 程序校验
→ 管理员审核和修改
→ 发布到现有题库
→ 微信小程序展示、作答和判分
```

本阶段只实现单图单选题。

---

## AI 输入

至少包括：

- raw 图片。
- context 图片。
- section_title。
- nearby_text。
- 文档名称。
- 页码。
- 知识点。
- 难度。
- 管理员补充要求。
- 题目语言。
- 可选的禁用词或约束。

不得只把孤立原图提交给模型。

---

## AI 输出

必须使用严格结构化数据，等价于：

```json
{
  "stem": "题干",
  "question_type": "SINGLE_CHOICE",
  "options": [
    {"key": "A", "content": "..."},
    {"key": "B", "content": "..."},
    {"key": "C", "content": "..."},
    {"key": "D", "content": "..."}
  ],
  "correct_answer": "A",
  "analysis": "解析",
  "evidence": "对应检验标准",
  "confidence": 0.85
}
```

使用项目现有 Schema 校验方式。禁止依赖不稳定的自由文本解析。

---

## 实现要求

### 1. Provider 适配

复用现有 AI Provider 或 LLM Gateway。

至少支持：

- 真实多模态 Provider。
- Mock Provider。
- 超时。
- 重试。
- 错误映射。
- 模型名称和调用元数据记录。
- 不在日志输出密钥。

### 2. 生成状态

AI 生成结果不能直接进入正式题库。

建议状态：

- GENERATING
- GENERATION_FAILED
- PENDING_REVIEW
- APPROVED
- REJECTED
- PUBLISHED

服从现有题库状态体系。

### 3. 程序校验

至少检查：

- `question_type` 必须为 `SINGLE_CHOICE`。
- 选项键唯一。
- 选项数量符合项目规范。
- 正确答案存在。
- 只能有一个正确答案。
- 题干非空。
- 解析非空。
- evidence 非空。
- evidence 与 nearby_text 或管理员输入存在可追溯关系。
- 不包含明显未提供的设备、数值和标准。
- 图片资源状态为 APPROVED。

### 4. 二次校验

对模型结果进行第二次校验，可以使用：

- 规则校验。
- 同模型二次判定。
- 独立校验 Provider。
- Mock 测试实现。

至少输出：

- 图题相关性。
- 答案唯一性。
- 依据存在性。
- 可发布性。
- 问题列表。

二次校验失败时进入待人工修正，不直接发布。

### 5. 管理端

支持：

- 选择图片资源。
- 选择知识点和难度。
- 输入补充要求。
- 生成题目。
- 查看来源图片和检验说明。
- 编辑题干。
- 编辑选项。
- 修改答案。
- 修改解析。
- 修改 evidence。
- 重新生成整题。
- 仅重新生成选项。
- 仅重新生成解析。
- 审核通过。
- 发布题库。
- 驳回。

### 6. 来源追踪

题目至少保存：

- source_document_id
- source_page_number
- source_image_asset_id
- source_section_title
- source_evidence
- generation_provider
- generation_model
- generation_prompt_version
- generation_time

### 7. 题库接入

复用现有题库模型和发布流程。

禁止新建一套与原题库平行的考试系统。

### 8. 微信小程序

确保：

- 图片按比例展示。
- 支持点击预览大图。
- 加载失败有占位提示。
- 单选作答正常。
- 交卷正常。
- 判分正常。
- 题目回顾正常。
- 未交卷响应不包含正确答案和解析。
- 签名 URL 过期时有合理处理。
- 不影响普通文本题。

---

## 本阶段明确不做

- 热区题。
- 连线题。
- 图片排序题。
- 拖拽题。
- AI 文生图。
- 通道 B。
- 无关题库重构。

---

## 校验要求

### 单元测试

- [ ] AI JSON Schema。
- [ ] 选项唯一性。
- [ ] 正确答案存在。
- [ ] 多答案拦截。
- [ ] evidence 校验。
- [ ] 非 APPROVED 图片禁止出题。
- [ ] Provider 超时。
- [ ] Provider 异常。
- [ ] Mock Provider。
- [ ] 二次校验失败。

### 集成测试

- [ ] 图片资源生成题目草稿。
- [ ] 草稿修改。
- [ ] 草稿审核。
- [ ] 题目发布。
- [ ] 来源字段保存。
- [ ] 权限隔离。
- [ ] 审计日志。

### 小程序回归

- [ ] 图片加载。
- [ ] 大图预览。
- [ ] 单选作答。
- [ ] 交卷。
- [ ] 判分。
- [ ] 未交卷不泄露答案。
- [ ] 普通题正常。

---

## 阶段验收标准

至少真实跑通一张 A28 图片：

```text
上传 PDF
→ 提取图片
→ 管理员审核
→ AI 生成题目
→ 管理员修改或确认
→ 发布题库
→ 微信小程序作答
→ 正确判分
```

同时满足：

- [ ] AI 不能直接发布正式题目。
- [ ] 题目可追溯到原文档、页码和图片。
- [ ] evidence 有来源。
- [ ] 正确答案不在未交卷客户端响应中暴露。
- [ ] 模型不可用时 Mock 流程仍能运行自动测试。
- [ ] 原有文本题不受影响。
- [ ] 未通过项已按两次修复规则处理。

---

## 完成动作

1. 更新 `progress.md`。
2. 更新 `known-issues.md`。
3. 记录真实模型与 Mock 测试的区别。
4. 创建提交：

```text
feat(image-question): complete AI image question workflow
```

5. 自动进入阶段 4。
