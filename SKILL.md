---
name: learning-journey
description: 管理跨学科长期学习项目（v2：三层细粒度知识树 + 个人易错点精细诊断 + 无感自动存档 + 离线原生 SVG 仪表盘 + 全主流大模型通用接入）。当用户规划学习路线、讲完/学完小节、提交练习或测验、暴露错因与薄弱点、续学、查看可视化学习报告或配置每晚增量同步时使用。单次与学习无关的普通答疑无需建档。
---

# 学习旅程 v2（Learning Journey）

使用技能目录中的 `scripts/journey.py`（下文简称 `J`，即 `python -B "<技能目录>/scripts/journey.py"`）。纯 Python 3.12 标准库，100% 离线，零第三方依赖。首次操作先运行 `J list` 确认私有数据目录与现有项目。详细命令见 [命令与数据](references/guide.md)，多平台接入规则见 [adapters/README.md](adapters/README.md)。

## 【强制执行钩子】本地 Agent 学完即自动静默存档（零手动提醒）

凡在当前学习对话中出现以下任一事件，**不得等待用户开口要求“保存/记录/更新看板”**，必须在回复末尾自动静默执行本地 CLI 落盘并刷新 `dashboard.html`：

1. **讲完 / 学完一个小节或知识点**（用户明确学完、过完例题或确认结束本节）；
2. **提交练习、作业或独立测验**（无论对错与分数高低）；
3. **批改出错误、暴露薄弱点或踩坑表现**（如参数特殊值漏讨论、符号粗心、步骤跳步、概念混淆、看懂不会独立写等）；
4. **旧易错点复测通过**（推进 `active → improving → resolved` 脱敏状态）。

### 静默存档标准命令

```sh
python -B "<技能目录>/scripts/journey.py" auto-record \
  --project "<项目ID>" \
  --node "<知识点ID>" \
  --kind "<finish|practice|quiz|verify|review|error>" \
  --note "<简洁事实摘要>" \
  --platform "<codex|claude|antigravity|gemini|cursor|windsurf>" \
  --capture-mode auto_agent \
  [--score 85 --task-id "t1"] \
  [--error-category "参数/边界分类遗漏" --error-symptom "具体踩坑表现" --error-tip "避坑口诀" \
   --trigger-case "具体题型/场景" --wrong-example "当时错法/踩坑步" --correct-approach "正确步骤/判断标准"] \
  [--formula-name "特征方程" --formula-latex "\det(\lambda E - A) = 0" --formula-readable "符号说明" --formula-usage "适用/易错条件"]
```

- 也可直接传 `--text "<自然学习复盘摘要>"`，由智能双模式引擎自动匹配学科、知识点、动作、错因以及消息中的 LaTeX 公式（`$...$`、`$$...$$`、`\(...\)`、`\[...\]` 与关键等式/矩阵表达），自动去重并归入对应知识点的 `content_outline.formulas`。
- 仅在回复结尾附 **1 行极简确认提示**（不要倾倒冗长 CLI 日志），例如：
  `✓ 已自动存档：线性代数·参数分类与证明格式（新增 1 条易错点）`
- 若当前环境没有本地文件/命令行访问权限（如纯网页端对话），则在回复末尾输出标准 `【学习小结】` 块，提示用户一键复制并双击 `导入学习小结.bat` 或等待每晚定时同步收割，**绝不宣称已写入本地文件**。

## 三层细粒度知识树与易错点纪律

1. **三层结构**：`学科 (project) -> 章节 (chapter/stage) -> 具体知识点 (topic/node)`。每个知识点独立维护：
   - `study_status`（`未开始` / `学习中` / `已学完`）
   - `mastery_status`（`待测` / `薄弱` / `需复习` / `已掌握`）
   - 进度与掌握度严格分离，由下属知识点自动向上汇总。**未测验节点必须保持“待测”，绝不把阅读、听讲或 AI 辅助练习虚报为已掌握。**
2. **个人易错点错题解剖档案（`error_patterns`）**：
   - 标准跨学科错因类别（支持自定义扩展）：`概念混淆`、`符号/计算粗心`、`参数/边界分类遗漏`、`步骤跳步/格式不规范`、`前置知识断层`、`看懂不会独立写`。
   - 用 `J error add` / `J error status` 或 `J auto-record --error-*` 精准挂接到所属章节与知识点，完整记录 `trigger_case`（具体题型/场景）、`wrong_example`（当时错在哪一步，若无原题记录须诚实留空，切勿编造）、`correct_approach`（正确步骤/判断标准）、`tip`（避坑口诀，看板默认展开）与可选 `formula_latex`。
3. **跨学科通用公式库（`content_outline.formulas`）**：
   - 任何学科（线性代数、高数、物理、生信、统计、编程）均可在知识点 `content_outline` 下维护核心定义、必背定理、常用解题步骤、常考题型及 `formulas`（`name` / `latex` / `readable` / `usage`）；离线看板原生渲染上下标、分式、矩阵与希腊字母并提供一键复制 LaTeX。

## 首次建档、续学与测验规范

1. **首次建档与历史迁移**：仅报学科名时不猜测教材或进度，先读 [首次建档与历史迁移](references/onboarding.md)。严禁将个人数据、对话链接或同步配置写入开源仓库。
2. **严格独立测验**：用户请求测验时，一次只出 1 道新题，不提前剧透答案；独立作答达 80 分且前置已掌握计 1 次有效通过，**两次不同题号的独立验证通过**才进入 `已掌握`。
3. **续学导向**：先说明上次停留的章节/知识点、活跃易错点及今日 Top 3 优先复习任务，不因中断天数做任何惩罚性扣分。
4. **每晚增量同步与兜底**：
   - 定时增量收割使用 `scripts/auto_sync.py` 与 `scripts/setup_schedule.ps1`（私有配置放在 `<learning-data>/sync/sources.json`，见 [同步流程](references/sync.md)）。
   - 手机端或无浏览器桥接时，复制任意聊天片段或小结后双击 `导入学习小结.bat` 一键解析去重并刷新看板。
