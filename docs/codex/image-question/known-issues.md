# AI 图片题系统已知问题

## 使用规则

同一问题最多进行两次实质性修复。

两次修复仍失败时：

- 状态设为 `BLOCKED_KNOWN_ISSUE`。
- 保留失败测试和日志。
- 只跳过直接受阻任务。
- 继续推进其他不依赖工作。
- 不得伪造通过。

## 问题表

| 编号 | 阶段 | 状态 | 问题 | 错误摘要 | 根因判断 | 第一次修复 | 第一次结果 | 第二次修复 | 第二次结果 | 影响范围 | 临时规避 | 后续建议 |
|---|---:|---|---|---|---|---|---|---|---|---|---|---|
| IQ-0001 | 0 | OPEN | 旧学习/阅卷接口仍引用已清理旧表 | `learning.py`、`grading.py`、旧 `paper.py` 仍引用 `wrong_questions`、`favorite_questions`、`grading_tasks`、`submissions`、`paper_items` 等表；这些表已在 `0014` 后不存在 | 旧教育/练习链路代码未随废表清理同步删除或下线；当前自动化测试和主前端菜单未覆盖这些接口 | 未执行，阶段 0 只做基线审计 | NOT_RUN | 未执行 | NOT_RUN | 调用旧学习/阅卷接口可能 500；当前图片题阶段 1 不依赖 | 图片题接入当前 `questions`、`paper_versions`、`exam_tasks` 主链路，避免复用旧学习/阅卷接口 | 后续应删除旧路由或补迁移恢复所需表，并补充覆盖测试 |

状态可使用：

- OPEN
- FIX_ATTEMPT_1
- FIX_ATTEMPT_2
- RESOLVED
- BLOCKED_KNOWN_ISSUE
- NOT_REPRODUCIBLE

## 日志引用规范

不要把超长日志全部复制到本文档。

建议保存到：

```text
artifacts/image-question/issues/{issue-id}/
├── error-summary.md
├── attempt-1.log
├── attempt-2.log
├── environment.txt
└── reproduction.md
```

在问题表中引用对应路径。

## 阶段更新

- 2026-06-24 阶段 2：未新增已知阻塞问题。`IQ-0001` 仍与旧学习/阅卷接口有关，图片审核工作台不依赖该链路。
- 2026-06-24 阶段 3：未新增已知阻塞问题。阶段内发现 `0016` 迁移外键约束名超过 PostgreSQL 63 字符限制，第一次修复后已通过迁移与全量回归，未登记为开放问题。
