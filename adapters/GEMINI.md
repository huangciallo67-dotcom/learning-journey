# Learning Journey v2 · Antigravity / Gemini CLI 接入规则（`GEMINI.md` 模板）

将以下规则放入 Antigravity 全局规则目录、工作区 `GEMINI.md` 或技能配置中，将 `<SKILL_DIR>` 替换为本机 `learning-journey` 绝对路径。

---

## 学习旅程 v2 无感自动存档钩子（强制执行）

使用 `python -B "<SKILL_DIR>/scripts/journey.py"`（纯 Python 3.12 标准库，离线运行）同步用户的三层知识树与个人易错点档案。

### 1. 学完即自动静默存档（不得等用户提醒）

在任意学科教学、习题批改、测验复测或错题复盘对话中，只要出现以下任一事件，必须在当前回复结束前静默执行 `auto-record` 并自动重建 `dashboard.html`：

- 确认用户学完一个小节或具体知识点时记 `--kind finish`，仅讲解时记 `--kind read`。
- 完成练习或带提示实操（`--kind practice`）；
- 完成独立闭卷测验或变式验证（`--kind quiz` / `verify`，必须附 `--score` 与唯一 `--task-id`）；
- 批改暴露出个人薄弱点或错因（附 `--error-category`、`--error-symptom`、`--error-tip`，或 `--kind review` / `error`）。

```powershell
python -B "<SKILL_DIR>\scripts\journey.py" auto-record `
  --project "<项目ID>" `
  --node "<知识点ID>" `
  --kind "<finish|practice|quiz|verify|review|error>" `
  --note "<简洁学习事实>" `
  --platform antigravity `
  --capture-mode auto_agent `
  --error-category "<概念混淆|符号/计算粗心|参数/边界分类遗漏|步骤跳步/格式不规范|前置知识断层|看懂不会独立写>" `
  --error-symptom "<具体踩坑表现>" `
  --error-tip "<避坑口诀/正确思路>"
```

回复最末尾仅保留一行极简确认：
`✓ 已自动存档：<学科>·<知识点>（新增 N 条易错点）`

### 2. 配合浏览器桥接做增量同步（可选）

当用户在 Antigravity 中要求“同步我的 ChatGPT / Gemini / DeepSeek 网页学习对话”时：
1. 仅读取用户在私有数据目录 `<learning-data>/sync/sources.json` 中明确授权的对话，绝不将链接写入开源仓库；
2. 将增量拉取的消息列表写入私有 `<learning-data>/sync/inbox/` JSON 文件或通过只读桥接命令传给 `scripts/auto_sync.py`；
3. `auto_sync.py` 会以智能双模式提取学习事实与错因、按内容指纹严格去重、刷新 `dashboard.html`，并在全部成功后原子推进游标；任何读取失败都保留原游标绝不覆盖历史。
