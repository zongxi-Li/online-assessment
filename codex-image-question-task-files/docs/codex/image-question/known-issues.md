# AI 图片题系统已知问题

## 使用规则

同一问题最多进行两次实质性修复。

两次修复仍失败时：

- 状态设为 `BLOCKED_KNOWN_ISSUE`。
- 保留失败测试和日志。
- 只跳过直接受阻任务。
- 继续推进其他不依赖工作。
- 不得伪造通过。

---

## 问题表

| 编号 | 阶段 | 状态 | 问题 | 错误摘要 | 根因判断 | 第一次修复 | 第一次结果 | 第二次修复 | 第二次结果 | 影响范围 | 临时规避 | 后续建议 |
|---|---:|---|---|---|---|---|---|---|---|---|---|---|

状态可使用：

- OPEN
- FIX_ATTEMPT_1
- FIX_ATTEMPT_2
- RESOLVED
- BLOCKED_KNOWN_ISSUE
- NOT_REPRODUCIBLE

---

## 日志引用规范

不要把超长日志全部复制到本文件。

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
