# Cursor / Windsurf 接入指南与自动存档规则

将下方规则模板分别放入：
- **Cursor**：`.cursor/rules/learning-journey.mdc`（或在 Cursor Settings → Rules for AI 粘贴正文）
- **Windsurf**：工作区根目录 `.windsurfrules` 或全局规则

把 `<SKILL_DIR>` 替换为本机 `learning-journey` 的绝对路径。

---

```markdown
---
description: Learning Journey v2 学习辅导与无感自动存档规则
globs:
alwaysApply: true
---

# Learning Journey v2 自动存档协议（Cursor / Windsurf）

当本会话用于学习编程、数学、生物信息或其他课程（非纯业务开发任务）时，遵守以下自动落盘规则：

1. **事件触发即静默落盘（禁止等用户开口要求保存）**：
   仅讲解时记 read。每当发生「用户确认学完一个小节」「用户提交练习或代码测验」「批改发现错误/暴露薄弱点」任一事件，在回复末尾静默执行终端命令：
   `python -B "<SKILL_DIR>/scripts/journey.py" auto-record --project <项目ID> --node <知识点ID> --kind <finish|practice|quiz|verify|review|error> --note "<事实摘要>" --platform cursor --capture-mode auto_agent [--score <分> --task-id <题号>] [--error-category "<错因类别>" --error-symptom "<踩坑表现>" --error-tip "<避坑口诀>"]`
   （Windsurf 用户将 `--platform cursor` 改为 `--platform windsurf`。）

2. **智能自由文本模式**：
   若不确定节点 ID，也可直接传 `--text "<包含学科名、知识点、作答对错和错因的简短复盘>"`，CLI 会自动匹配知识点、提炼错因、去重落盘并刷新离线 `dashboard.html`。

3. **诚实评估原则**：
   - 未独立验证的知识点始终保持“待测”，不把阅读、听懂或 AI 辅助补全代码记为已掌握。
   - 批改暴露的个人易错点归入 6 大标准类别（`概念混淆`、`符号/计算粗心`、`参数/边界分类遗漏`、`步骤跳步/格式不规范`、`前置知识断层`、`看懂不会独立写`）或自定义标签。

4. **极简回复尾注**：
   仅在回复最后附一行：
   `✓ 已自动存档：<学科>·<知识点>（新增 N 条易错点）`
```
