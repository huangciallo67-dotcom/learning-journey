# Learning Journey v2 · 学习旅程

A local-first, zero-dependency Agent Skill for deep cross-subject learning. Three-level knowledge tree, personal error-pattern diagnostics, frictionless 3-layer auto-archiving, native inline SVG offline dashboard, and universal adapters for all mainstream LLMs. Python 3.12 standard library only · MIT · Chinese interface.

同一份离线学习档案可以长期陪伴你学习数学、编程、生物信息或外语。v2 全面升级为 **“三层细粒度知识树 + 个人易错点精细诊断 + 三层无感自动存档 + 原生 SVG 可视化报告 + 全主流大模型通用接入”**，让你学完即可在本地看板直观看到真实掌握度与反复踩坑点，彻底告别每次手动提醒存档。

## 首次使用流程

- 本工具不会自动翻阅你的全部聊天，也不会擅自创建系统定时任务。
- 首次使用请先投喂：**学科、教材版本、学习范围/目标**（例如：线性代数、同济第七版、前五章期末复习），再按需启用可选的定时同步。
- Windows 解压后双击根目录启动器即可，无需 Chrome 扩展。
- 本地平台（Codex / Claude Code / Antigravity / Gemini / Cursor / Windsurf）按 `adapters/` 说明调用脚本；网页平台（ChatGPT / DeepSeek / Claude / Kimi / 豆包）复制学习小结后双击 `导入学习小结.bat` 一键入库。

## 示例看板（虚构数据）

![Dashboard](assets/screenshots/dashboard_top.png)
![Dashboard](assets/screenshots/dashboard_mid.png)
![Dashboard](assets/screenshots/dashboard_low.png)

**离线公式渲染**

![Formulas](assets/screenshots/formulas.png)

**知识图谱（前置依赖）**

![Knowledge graph](assets/screenshots/graph.png)

## 核心特性（v2）

- **100% 离线、零第三方依赖**：全部脚本仅用 Python 3.12 标准库；`dashboard.html` 为单文件自包含快照，全部图表与依赖图采用纯原生内联 SVG（严禁外网 CDN，严禁运行时 `fetch` 本地文件），直接双击即可在 Windows 桌面与手机浏览器流畅打开。
- **三层细粒度知识树**：`学科 → 章节 (chapter) → 具体知识点 (topic)`，每个知识点独立记录学习状态（未开始 / 学习中 / 已学完）与真实掌握状态（待测 / 薄弱 / 需复习 / 已掌握），由知识点自动向上汇总，未测验节点始终保持“待测”绝不虚报。
- **个人易错点精细诊断舱**：统一 6 大跨学科错因类别（`概念混淆`、`符号/计算粗心`、`参数/边界分类遗漏`、`步骤跳步/格式不规范`、`前置知识断层`、`看懂不会独立写`，支持自定义扩展），记录踩坑频次、避坑口诀与 `活跃易错 → 改善中 → 已复测脱敏` 完整流转，每条自带 **一键复制靶向纠错提示词**。
- **三层联动“无感自动存档”**：
  1. **本地 Agent 学完即静默存档**：通过 `SKILL.md` 及 `adapters/` 规则钩子，讲完小节、批改练习或暴露错因时自动调用 `journey.py auto-record` 落盘并刷新看板。
  2. **每晚定时增量同步（智能双模式）**：`scripts/auto_sync.py` + `scripts/setup_schedule.ps1` 支持来源 A（本地 CLI 日志/目录）与来源 B（网页大模型对话桥接/收件箱），无需强迫打暗号即可从自然学习对话中提炼知识点与错因，按内容指纹严格去重，失败保留上次游标绝不破坏历史。
  3. **跨端剪贴板兜底**：双击 `导入学习小结.bat` 读取剪贴板，无论是否带 `【学习小结】` 口令均可一键解析入库并刷新看板。
- **原生 SVG 可视化学习报告**：支持 **本周 / 本月 / 全部** 切换，含近 30 天学习节奏图（不做惩罚性打卡）、各章节“学了 vs 真会了”双柱对比图（揪出假性熟练）、周期成长对比卡、可下钻章节知识树与结构化学习时间线。

## 快速开始

### 1. 一分钟试用演示看板

```sh
python -B examples/demo.py ../learning-demo
```

打开新建的 `../learning-demo/dashboard.html`，即可体验完整的三层知识树、高频易错预警、原生 SVG 报告与靶向提示词复制。

### 2. 打开个人仪表盘 / 手动同步 / 剪贴板导入（Windows）

- **Open-Dashboard.cmd**：刷新并打开个人离线仪表盘。
- **立即同步学习记录.bat**：立刻执行一次本地与已配置来源的增量同步并刷新看板。
- **导入学习小结.bat**：手机端或纯网页聊完后复制文本，双击自动解析去重并打开最新看板。

### 3. 配置每晚定时自动同步（Windows 计划任务）

```powershell
# 默认每晚 22:30 自动增量同步并刷新 dashboard.html
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Time "22:30"

# 查看状态 / 卸载任务（不影响历史学习数据）
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Status
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Uninstall
```

私有同步配置保存在 `<learning-data>/sync/sources.json`（通用模板见 [templates/sync-sources.example.json](templates/sync-sources.example.json)），绝不写入开源仓库。

## 全主流大模型开箱即用接入

详见 [adapters/README.md](adapters/README.md)：

- **OpenAI Codex**：[adapters/codex.md](adapters/codex.md)
- **Claude Code**：[adapters/CLAUDE.md](adapters/CLAUDE.md)
- **Antigravity / Gemini CLI**：[adapters/GEMINI.md](adapters/GEMINI.md)
- **Cursor / Windsurf**：[adapters/cursor-windsurf.md](adapters/cursor-windsurf.md)
- **纯网页端（ChatGPT / DeepSeek / Gemini / Kimi / 豆包）**：[adapters/web-llms.md](adapters/web-llms.md)

## 常用 CLI 命令

```sh
python -B scripts/journey.py list
python -B scripts/journey.py auto-record --project algebra --node matrix --kind practice --note "独立写出 2x2 矩阵乘法，符号需复核" --error-category "符号/计算粗心" --error-symptom "行列下标乘加时正负号写反" --error-tip "按行点乘列后单独复查每一项符号"
python -B scripts/journey.py error algebra list
python -B scripts/journey.py error algebra status <error_id> resolved --note "独立复测两题全对"
python -B scripts/journey.py dashboard --open
python -B scripts/auto_sync.py --dry-run
python -B scripts/import_clipboard.py --file summary.txt
```

更多命令细节见 [references/guide.md](references/guide.md) 与 [references/sync.md](references/sync.md)。

## 数据安全与源码分离

数据目录解析优先级：`--data` > `LEARNING_JOURNEY_DATA` > `~/.learning-journey/data-dir.txt` > `~/learning-data`。脚本强制拒绝将数据目录放入源码仓库内部，`.gitignore` 采用严格白名单机制，避免误提交个人数据或私有对话链接。

## 自动化测试

```sh
python -B -S -m unittest discover -s tests -v
```

采用 [MIT License](LICENSE)。


## 每晚 22:30 自动同步（可选，默认不启用）

是的，这个功能真实存在：`scripts/setup_schedule.ps1` 创建 Windows 计划任务 `LearningJourneyNightlySync`，默认每天 **22:30** 运行 `scripts/auto_sync.py` 做增量同步并刷新 dashboard。

- 增量去重：按内容指纹去重，重复运行不会重复入库。
- 失败安全：同步失败保留上次游标，不破坏历史记录。
- 双来源：本地 CLI 日志/目录 + 网页大模型对话收件箱（配置在个人 `learning-data/sync/sources.json`，不入开源仓库）。
- 随时可查/可卸：`-Status` 查看状态，`-Uninstall` 移除任务，历史数据不受影响。
- 不会擅自启用：新用户需先告知学科/教材/范围，再手动运行一次 setup 脚本启用。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Time "22:30"
```

## 功能总览

| 功能 | 说明 |
|---|---|
| 三层知识树 | 学科 → 章节 → 知识点，已学进度与真实掌握度分开统计，未测不虚报 |
| 考点清单与公式 | content_outline / formulas 自动抓取，离线公式排版，可复制 LaTeX，无 CDN |
| 错题解剖舱 | 6 大错因分类、避坑口诀、活跃→改善中→已脱敏流转、一键纠错提示词 |
| 可视化报告 | 近 30 天节奏图、「学了 vs 真会了」双柱对比、周期成长卡、原生 SVG |
| 多平台接入 | Codex / Claude Code / Antigravity / Gemini / Cursor / Windsurf 本地脚本；ChatGPT / DeepSeek / Claude / Kimi / 豆包剪贴板一键入库 |
| 无感存档 | 本地学完自动存档 + 每晚 22:30 可选定时同步 + 剪贴板兜底 |
| 隐私分离 | 个人数据只在本地 learning-data，开源仓库只有虚构示例；零第三方依赖、离线单文件 dashboard |

