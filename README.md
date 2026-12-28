# Learning Journey · 学习旅程

用一个 Agent Skill 管理数学、编程、外语等课程。打开离线看板就能看到学到哪一章、哪些内容还没测、上次做了什么，以及下一步可以练什么。

**先看效果**　下载并解压后，双击 [examples/demo.html](examples/demo.html)。这是虚构的线性代数项目，查看时无需安装 Python 或浏览器扩展。要看自己的进度，请打开数据目录里的 `dashboard.html`。

![虚构线性代数课程的本地仪表盘](references/demo.png)

## 三种常用入口

| 想做的事 | Windows 入口 | 会发生什么 |
| --- | --- | --- |
| 看最新进度 | `Open-Dashboard.cmd` | 读取已保存的项目，重新生成并打开离线看板 |
| 记录网页端学习 | `导入学习小结.bat` | 读取当前剪贴板，解析小结、查重并打开看板 |
| 现在检查已配置来源 | `立即同步学习记录.bat` | 从上次位置检查本地笔记或已接入的导出文件 |

看板是自包含的 HTML 文件，可以离线打开或传到手机。源数据更新后，电脑上刷新已打开的页面。手机上需要重新传送最新文件。看板包含个人记录，请只分享虚构示例。

## 安装与建档

写入数据和重新生成看板需要 Python 3.12，脚本仅使用标准库。解压后保留整个 `learning-journey` 目录。已有项目请先备份整个数据目录，更新程序时保留原数据目录。

- **Codex**　将包含 `SKILL.md` 的文件夹放入本机的 Skills 目录。已有同名技能时，先核对路径和版本。打开学习会话后输入 `$learning-journey 显示我所有的学习项目`。
- **其他本地 Agent**　参考 [接入说明](adapters/README.md)。使用同一个数据目录即可共享记录。只有实际加载规则、能运行本地命令的会话才能自动保存。
- **纯网页或手机**　可用 [学习小结模板](templates/review.md)，把一条小结复制回电脑。无需交出账号或导出全部聊天。

仅给出“帮我建一个线性代数项目”时，助手会先确认课程依据、学习目标、范围和当前进度。没有固定教材也可以用暂定路线。已经学过一部分时，指定可读取的笔记、对话、截图，或直接说明已学完的章节。助手会核对已有记录和缺口。见 [建档与旧记录导入](references/onboarding.md)。

### 可以直接这样问

- “我按老师的目录学线代，共五章，已学完前四章，现在学第五章。先登记学习进度，未测的知识点保留待测。”
- “上次停在哪里？给我看本周新增练习和未解决的易错点。”
- “用一道新题检验我是否会做矩阵乘法。等我作答后再批改。”
- “本月和上月有什么变化？顺便导出能粘贴给网页助手的简报。”

## 读懂看板

| 位置 | 怎么看 |
| --- | --- |
| 学习总览 | 蓝条按计划中的章、课或知识点统计已学进度。绿条只计已验证掌握的知识点。两种分母可能不同。 |
| 下一步 | 当前建议、最近记录和章节进度。点击章节直达对应知识树，顶部可以随时换课。 |
| 学习报告 | 默认近 7 天，也可查看本周、本月和全部。对照期为前 7 天、完整上周或完整上月。进度补录和范围变更会在报告中提示。 |
| 知识地图 | 按状态筛选或搜索章节、知识点、公式名。选择节点可查看前置、成绩、考点、公式及易错点。 |
| 学习记录 | 按日期、题号或关键词搜索，也能按来源和活动筛选。整理错题、改路线不会增加练习次数。 |
| 快照状态 | 点击日期查看最近导入统计。等待文件、未完整检查和没有新记录是不同情况。 |

完成一章不会自动通过本章测验。阅读、主观自评和有提示的练习都不能证明掌握。前置满足后，同一知识点两道不同题号的独立测评各达 80 分才记为掌握。未测显示“待测”，已有测评但尚无达标节点时可以显示 0%。允许暂停与重排，不因中断天数扣减进度。

## 从命令行使用

以下命令在解压后的技能根目录运行。先用虚构项目试用时，传入一个尚不存在的目录。

```sh
python -B examples/demo.py ../my-learning-demo
python -B scripts/journey.py --data ../my-learning-demo validate
```

建立自己的项目时，参照 [计划模板](templates/plan.json) 在技能目录外准备 JSON。下面的示例使用模板的项目和知识点 ID，操作时替换为你的实际名称和事实。

```sh
python -B scripts/journey.py list
python -B scripts/journey.py create ../my-plan.json
python -B scripts/journey.py auto-record --project algebra --node vector --kind practice --note "练习向量相加，仍需看提示"
python -B scripts/journey.py error list algebra
python -B scripts/journey.py report week --id algebra
python -B scripts/journey.py report months --id algebra
python -B scripts/journey.py brief algebra
python -B scripts/journey.py export algebra md
python -B scripts/journey.py export algebra json
python -B scripts/journey.py export algebra mermaid
python -B scripts/journey.py dashboard --open
```

`brief`、`report` 和 `export` 输出带时间戳的文件。更多命令、测评和数据字段见 [操作与数据约定](references/guide.md)。

## 可选同步

**不用每次写【学习小结】。** 新建宿主对话绑定默认使用 `smart`。可以说“每天晚上检查这条已授权的课程对话，自动记录学习和作答，忽略闲聊”。已有 `marked` 绑定仍只接收标记小结。规则识别和宿主判断都有可能遗漏，重要测验请核对原始作答。

长对话支持按消息位置续读和重叠分页。只有部分导出时需让来源提供更早的页。详见[绑定、升级和长对话补查](references/sync.md)。

安装技能不会开启后台扫描。只需查看进度时，使用本地记录即可。网页对话需要已授权的宿主工具、导出文件或桥接，单独安装技能无法读取账号。按 [同步说明](references/sync.md) 选择一种方式，避免同一来源被多套规则重复处理。

```sh
python -B scripts/auto_sync.py --init-config
python -B scripts/auto_sync.py --dry-run
python -B scripts/auto_sync.py --status
```

首次初始化只配置私有收件箱。可参考 [来源模板](templates/sync-sources.example.json) 修改数据目录下的 `sync/sources.json`。确认路径和识别范围后，按需运行 `python -B scripts/auto_sync.py`。在 Windows 上可以使用随附的 `scripts/setup_schedule.ps1` 查看或配置本机任务，详细步骤见同步说明。

## 目录与维护

- `SKILL.md` 和 `agents/` 提供技能入口。
- `scripts/` 负责命令、事件校验、进度计算、导入与展示。
- `assets/` 保存 HTML 模板、样式和浏览器脚本。此处的模板没有个人数据。
- `templates/`、`references/`、`adapters/`、`examples/` 分别提供模板、指南、平台规则和虚构示例。
- `tests/` 是标准库自动化测试。在根目录运行 `python -B -S -m unittest discover -s tests -v`。

数据目录按 `--data`、环境变量 `LEARNING_JOURNEY_DATA`、`~/.learning-journey/data-dir.txt` 中的单行绝对路径、`~/learning-data` 的顺序选择。代码和数据目录不能相互包含。

`projects/<项目ID>/` 保存连续编号的原始事件。写入使用临时文件和原子替换，历史按新编号追加。`sync/` 是私人配置和同步位置，`exports/` 保存导出，`dashboard.html` 可以重建。定期在停止写入后备份整个数据目录。恢复到空目录，先运行 `validate`，通过后再运行 `dashboard`。请勿把个人快照、对话、凭据或备份提交到仓库。

[MIT 许可证](LICENSE)

> v2.1.0 · Supports English study content & LaTeX; UI is currently in Chinese (EN UI coming next). 新用户不默认自动建定时任务，需手动启用。
