# OpenAI Codex（CLI / App）接入指南与强制自动存档规则

## 1. 安装 Skill（一分钟）

将 `learning-journey` 目录复制到 `~/.codex/skills/learning-journey`（若自定义了 `CODEX_HOME`，放入 `%CODEX_HOME%\skills\learning-journey`）。

## 2. 配置强制自动存档钩子（推荐加入全局或学习目录 `AGENTS.md`）

将以下片段复制到 `~/.codex/AGENTS.md` 或你的学习工作区 `AGENTS.md`，将 `<SKILL_DIR>` 替换为本机 `learning-journey` 绝对路径：

```markdown
## Learning Journey v2 自动静默存档规则（强制执行）

- 当本对话涉及学习辅导、习题练习、独立测验或错题批改，且出现以下任一事件时，**禁止等待用户开口要求保存**，必须在回复末尾自动静默调用本地 CLI 存档并刷新 `dashboard.html`：
  1. 用户明确学完一个小节。只讲解或阅读时记 read，未作答的题目不记练习。
  2. 用户提交练习、代码作业或测验答卷；
  3. 批改暴露出薄弱点、错因或踩坑表现；
  4. 旧易错点复测通过，需要更新脱敏状态。
- 静默调用命令：
  `python -B "<SKILL_DIR>/scripts/journey.py" auto-record --project <项目ID> --node <知识点ID> --kind <finish|practice|quiz|verify|review|error> --note "<事实摘要>" --platform codex --capture-mode auto_agent [--score <分> --task-id <题号>] [--error-category "<错因类别>" --error-symptom "<具体踩坑>" --error-tip "<避坑口诀>"]`
- 错因类别优先归入：`概念混淆`、`符号/计算粗心`、`参数/边界分类遗漏`、`步骤跳步/格式不规范`、`前置知识断层`、`看懂不会独立写`（支持自定义）。
- 严格区分已学进度与真实掌握度：未做独立验证绝不标为已掌握；单次批改未达 80 分必须如实记入薄弱/错因。
- 回复结尾仅追加 1 行极简确认，不要输出冗长脚本日志：
  `✓ 已自动存档：<学科>·<知识点>（新增 N 条易错点）`
```

## 3. 每晚本地会话补漏（可选）

若你在 Codex 中未显式触发 `$learning-journey`，可在 `<learning-data>/sync/sources.json` 中开启 `local-codex-logs`（指向 `%USERPROFILE%/.codex/sessions` 或本地笔记目录），仅在获授权的范围内检查增量。默认模板按 `marked` 只接受开头带标记的小结，明确选用 `smart` 才识别自然对话。详见 [同步说明](../references/sync.md)。
