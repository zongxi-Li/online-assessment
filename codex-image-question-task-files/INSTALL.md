# 安装任务文件

## 方法一：直接复制

将压缩包中的内容复制到项目根目录，最终结构应为：

```text
项目根目录/
├── AGENTS.md
├── START_CODEX.txt
└── docs/
    └── codex/
        └── image-question/
            ├── README.md
            ├── 00-baseline.md
            ├── 01-channel-a.md
            ├── 02-review-workbench.md
            ├── 03-ai-question.md
            ├── 04-channel-b-ocr.md
            ├── 05-production-hardening.md
            ├── acceptance-matrix.md
            ├── progress.md
            └── known-issues.md
```

如果项目已有 `AGENTS.md`：

1. 不要直接覆盖。
2. 将本包 `AGENTS.md` 中“当前长期任务入口”“两次修复规则”“状态恢复规则”合并进现有文件。
3. 保留项目原有规则。

## 方法二：Codex 中启动

复制 `START_CODEX.txt` 的内容到 Codex 对话框。

Codex 应当只读取当前阶段文件，而不是一次读取全部规格。

## A28 样例

建议把甲方样例放到：

```text
tests/fixtures/documents/A28生产线标准检验指导书_20260618164552.pdf
```

任务文件不会自动提交甲方 PDF，避免把真实生产资料误提交到公开仓库。
