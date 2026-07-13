# 微信做题系统正式业务链路冻结 V1

本文档冻结第一批实际修改后的正式主链路和禁止旁路。代码事实优先于历史设计文档；后续删除旧代码、收口 Celery、清理数据库对象时，以本文档作为回归和验收依据之一。

## 正式出题链路

```text
SourceDocument
-> PDF Visual Parse V2
-> Visual Block
-> Knowledge Block
-> 清洗与人工确认
-> 候选题生成
-> 自动校验
-> 人工审核
-> 发布正式题
-> 使用已发布正式题组卷
-> 发布试卷
-> 考试快照
-> 作答与判分
```

冻结规则：

- 文档出题必须先形成 `SourceDocument`、视觉解析结果和知识块。
- 候选题必须经过自动校验和人工审核后，才能由发布服务写入 `questions` / `question_versions`。
- 新增进入 `paper_questions` 的题目必须是 `Question.status == "published"`。
- 已发布试卷和考试继续依赖快照；本阶段不回写历史 `paper_questions`。

## 明确禁止的旁路

- 旧文档直接生成正式题和试卷。
- 从 `DocumentChunk` 直接重新生成正式题。
- 未发布题进入试卷。
- 候选题绕过人工审核发布。
- 二选一题重新进入系统。
- 旧图片候选 API 恢复注册。

当前第一批修改已经让以下旧 URL 保留但返回 410：

- `POST /api/ai/questions/generate-from-documents`
- `POST /api/paper-versions/{version_id}/questions/{paper_question_id}/regenerate`
- `POST /api/paper-versions/{version_id}/question-types/{question_type}/regenerate`
- `POST /api/paper-versions/{version_id}/regenerate`

## 身份冻结规则

- 工人档案创建时预创建 `User`。
- `User` 初始状态为 `PENDING_ACTIVATION`。
- 工人账号满足 `username == employee_no`。
- `WorkerProfile.user_id` 在档案创建时已经绑定待激活账号。
- 工人邀请注册只激活既有 `User`，设置密码并激活 `WorkerProfile`。
- 工人邀请注册过程不得新增第二个 `User`。

## 本阶段暂不处理

- 数据库旧表删除。
- learning/grading 旧 ORM。
- UNKNOWN Celery Task。
- Redis 历史消息。
- Docker Worker 收口。
- Mock Provider 收口。
- `Document` / `DocumentChunk` 数据迁移。

这些对象需要后续批次继续审计和迁移；不得在第一批删除中顺手清理。
