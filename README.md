# Learning Journey · 学习旅程

A local-first Agent Skill for learning across subjects. Plan a route, record practice and independent assessments, and explore an offline dashboard. Python 3.12 standard library · MIT · Chinese interface.

同一份学习档案可以跟着你学数学、编程或外语。每次续学，先看上一次遇到的困难、还有哪些前置没通过，再决定要练什么。阅读、练习和独立测验分开记录，暂停多久都不会扣分。

![虚构线性代数课程的离线仪表盘，展示阶段路线与五种知识点状态](references/demo.png)

## 一分钟试用

在安装了 Python 3.12 的电脑上运行以下命令。若系统用 `python3` 启动 Python，请替换命令中的 `python`。

~~~sh
git clone https://github.com/huangciallo67-dotcom/learning-journey.git
cd learning-journey
python -B examples/demo.py ../learning-demo
~~~

双击新建的 `../learning-demo/dashboard.html`。这是虚构示例，两个知识点通过了独立验证，六个知识点中已掌握 2 个，进度为 33%。点开“有向面积”查看失分原因，切换到“行列式”看前置条件。若试用目录已经存在，请换一个空闲路径。

## 用 Agent 学习

把仓库目录以 `learning-journey` 为名放到支持 [Agent Skills](https://agentskills.io/specification) 的客户端技能目录。在 Codex 中可将 Skill 放到 `~/.codex/skills/learning-journey`，自定义 CODEX_HOME 时使用其下的 skills。已有副本先核对版本。新开对话后可以这样使用。

- “用 $learning-journey 为我规划 Python 入门路线，目标是独立分析表格。”
- “今天读了字符串一节，在提示下完成两个例子，请帮我登记。”
- “我觉得自己掌握了，换个情境测试我。等我交答案再解释。”
- “展示所有项目，列出薄弱点，帮我重排下一阶段。”
- “生成本周报告，对比上个月和这个月的进度。”

在其他聊天工具中，可以点“复制续学简报”，把 Markdown 粘贴给辅导助手，答完题后用 [复盘模板](templates/review.md) 带回结果。公开版没有后台服务，不会自行登录、抓取或上传对话。经授权的外部导入工具可传入稳定的来源 ID 去重。

## 命令行

无需 Agent 也能直接运行。以下命令会用 [示例计划](templates/plan.json) 建立一个名为 algebra 的项目。正式使用前可将模板复制到仓库外，修改项目、阶段、前置和任务。

~~~sh
python -B scripts/journey.py list
python -B scripts/journey.py create templates/plan.json
python -B scripts/journey.py log algebra practice vector --note "参考示范画了平行四边形"
python -B scripts/journey.py next algebra
python -B scripts/journey.py dashboard
python -B scripts/journey.py brief algebra
python -B scripts/journey.py report week
python -B scripts/journey.py report months
python -B scripts/journey.py export algebra mermaid
~~~

[完整命令和数据约定](references/guide.md) 涵盖测验、验证、改目标、暂停、重规划、导出 JSON 与 Markdown、备份和恢复。

## 进度怎么算

| 状态 | 进入条件 |
| --- | --- |
| 未开始 | 没有学习证据 |
| 学习中 | 阅读或自评 |
| 已练习 | 做过练习，或已有部分验证 |
| 已掌握 | 前置全部通过，且两个不同题号的独立测评各达到 80 分 |
| 需要复习 | 测评失误、明确标记薄弱点，或此前通过的前置失效 |

进度仅计算已掌握数占当前路线知识点总数的比例，百分比向下取整。更改路线会影响分母。评分和独立作答情况需要学习者或辅导者核实，程序根据记录执行判定。没有打卡要求。

## 数据与隐私

代码与学习目录必须相互独立。按以下优先顺序选用数据目录。

1. 命令行参数，如 `python -B scripts/journey.py --data ../my-study list`。
2. 环境变量 `LEARNING_JOURNEY_DATA`。
3. 用户主目录下 `.learning-journey/data-dir.txt` 中的一行绝对路径。
4. 默认位置 `~/learning-data`。

~~~text
learning-journey/          可公开的技能
  SKILL.md                 入口与工作流
  agents/                  显示信息
  scripts/                 命令行、事件存储和视图
  assets/                  网页模板、内联 SVG、CSS 和 JavaScript
  templates/               建项与复盘模板
  examples/                虚构演示
  references/              维护说明与示例截图
  tests/                   标准库自动化测试

learning-data/             私有数据，放在仓库外
  projects/<id>/           逐次追加的 JSON 事件
  exports/                 Markdown、JSON 和 Mermaid 导出
  dashboard.html           包含学习历史的单文件快照
~~~

每个事件在同目录写入临时文件后原子发布，更新只追加新编号。定期停止写入并备份整个数据目录。恢复时先运行 `validate`，再运行 `dashboard`。HTML 只读且包含全部项目记录，更新后需要重新生成。手机仅需传输该 HTML 并在支持 JavaScript 的浏览器中打开。分享单科进度时更适合用简报。

仓库按文件白名单跟踪源码和演示材料。提交前仍要检查 `git diff --cached`，尤其不要把带有真实数据的仪表盘覆盖到网页模板，或把个人计划覆盖到示例。

## 测试与许可

~~~sh
python -B -m unittest discover -s tests -v
~~~

测试在临时目录里运行，覆盖掌握判定、前置失效、原子写、去重、路线调整、跨月统计、离线仪表盘及端到端演示。采用 [MIT License](LICENSE)。
