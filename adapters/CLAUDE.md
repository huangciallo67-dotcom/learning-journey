# Learning Journey v2 · Claude Code 接入规则（`CLAUDE.md` 模板）

将以下内容追加到用户主目录 `~/.claude/CLAUDE.md` 或学习项目根目录的 `CLAUDE.md` 中，并将 `<SKILL_DIR>` 替换为本机 `learning-journey` 绝对路径。

---

## 学习档案自动静默存档钩子（强制执行）

在本机学习辅导、习题演练、代码复习或测验批改场景下，使用 `python -B "<SKILL_DIR>/scripts/journey.py"` 维护用户的私有离线学习档案（数据位于独立目录，绝不写入仓库）。

### 触发条件（无需用户提醒，自动执行）

只要本轮对话发生以下任一情况，**必须**在给出教学/批改回复前静默运行本地 CLI 落盘并刷新 `dashboard.html`，不得等用户主动说“帮我记一下”：

1. 用户确认学完某个章节或知识点。只讲解时记 read，未作答不记练习。
2. 用户提交练习、手写推导或独立测验；
3. 批改发现错误、跳步、边界遗漏、概念混淆或“看懂不会独立写”等易错点；
4. 针对已有易错点完成变式复测，需更新 `active → improving → resolved`。

### 执行命令

先用 `python -B "<SKILL_DIR>/scripts/journey.py" list` 查看项目，再用 `show 项目ID` 核对节点 ID，随后执行：

```bash
python -B "<SKILL_DIR>/scripts/journey.py" auto-record \
  --project "<项目ID>" \
  --node "<知识点ID>" \
  --kind "<finish|practice|quiz|verify|review|error>" \
  --note "<简洁事实摘要>" \
  --platform claude \
  --capture-mode auto_agent \
  [--score <0-100> --task-id "<唯一题号>"] \
  [--error-category "<错因类别>" --error-symptom "<具体踩坑表现>" --error-tip "<避坑口诀>"]
```

若需要直接标记某条既有易错点脱敏，运行：

```bash
python -B "<SKILL_DIR>/scripts/journey.py" error status "<项目ID>" "<error_id>" "<improving|resolved>" --note "<复测依据>" --platform claude --capture-mode auto_agent
python -B "<SKILL_DIR>/scripts/journey.py" dashboard
```

### 铁律与极简反馈

- **不虚报掌握**：阅读、听懂、AI 提示下完成练习均不得记为 `已掌握`；仅独立无提示作答且两次不同题号 ≥80 分方可掌握。
- **回复结尾仅附一行确认**，格式如：
  `✓ 已自动存档：线性代数·参数分类与证明格式（新增 1 条易错点）`
- 严禁在回复中粘贴整段 JSON 或命令调试输出。
