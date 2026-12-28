# 操作与数据约定

以下以 J 代指从技能根目录运行的 `python -B scripts/journey.py`。全局参数放在子命令之前，如 J --data ../trial-data list。优先顺序为 --data、LEARNING_JOURNEY_DATA 环境变量、用户主目录下 .learning-journey/data-dir.txt 中的一行绝对路径、默认 ~/learning-data。数据目录和 Skill 目录不能相互包含。首次 list 为空也正常。路径含空格时加双引号。

成功执行 create、replan、log、auto-record 和错题增改命令后会重建仪表盘。若提示“记录已保存，仪表盘未更新”，请核对项目后单独运行 J dashboard。报告默认展示近 7 天及前 7 天，切到本周或本月时会对照完整的上周或上月。阶段进度补录影响已学数量，调整路线可能改变分母。仅编辑易错点说明不会增加练习次数或推迟最近学习日期。

## 常用操作

~~~text
J list
J create templates/plan.json
J show algebra
J log algebra read vector --note "阅读向量加法"
J log algebra finish vector --note "已完成向量加法单元，待测"
J log algebra progress --by stage --unit 章 --completed 1 --current 矩阵 --note "本人确认进入矩阵一章"
J log algebra practice vector --note "参考示范画了平行四边形"
J log algebra claim vector --note "自评已会，尚未检测"
J log algebra quiz vector --task-id v1 --score 85 --note "独立画图，漏标单位"
J log algebra verify vector --task-id v2 --score 100 --note "独立解释逆向位移并验算"
J log algebra review vector --note "混淆向量与长度"
J log algebra checkpoint --note "已拿到下一份材料，尚未作答"
J log algebra goal --note "能独立解读二维变换"
J log algebra pause --note "暂停到我主动恢复"
J log algebra resume --note "从订正题继续"
J replan revised.json --note "补充基础，保留旧题记录"
J error list algebra
J weak algebra
J next algebra
J validate
J dashboard
J brief algebra
J export algebra md
J export algebra json
J export algebra mermaid
J report week --id algebra
J report months
~~~

- 创建或调整计划用模板格式。id 为小写英文字母开头、至多 63 个小写字母、数字、连字符或下划线，避开 Windows 设备名。title 是可验收能力，task 是具体练习。stage 为阶段，module 为模块。按阶段连续排列，requires 引用已列出的前置 ID，允许分支和汇合。无前置填空数组。
- 重排时可从导出 JSON 的 events 中最后一份 plan 提取路线，并同步 project 中最新 goal。重排提交完整计划。保留相同 ID、标题及前置列表时继承证据。变动前置会重新验证。移除节点只改变当前范围，历史仍在，重新加入不自动恢复成绩。换知识点使用新 ID。
- create、replan、log 可附 --date YYYY-MM-DD，默认本地今天。记录不可倒序或预填未来。补记早期事件可用 checkpoint 注明来源、原日期和可信边界；checkpoint 仅归档，不更新最近学习日期。无可靠时间时不编学习时长。
- 跨端导入时可为 log 附加 --source-id 和稳定的来源消息标识。只存标识的 SHA-256 摘要；同项目重复标识在锁内拒绝写入。摘要不对备注脱敏，备注请只写学习事实。不同消息复述相同成绩时仍须核对历史。工具自身不会连接或轮询聊天服务。
- 五档为 not_started 未开始、learning 学习中、practiced 已练习、mastered 已掌握、needs_review 需要复习。read 和 claim 只让未开始进入学习中，practice 最多进入已练习。quiz 或 verify 必须附实际独立表现摘要、题号和 0～100 分。按原始比例换算，保留原分数在备注。分数不足 80 或 review 清空有效通过，进入复习。达到 80 且前置已掌握才算一次。失误后须重新通过两道不同题号的测评才恢复掌握。补测一次不消除旧错因。未通过前置时高分仅留证据，前置失效时已通过的下游需复核。脚本校验记录，独立性、答案正误和不同题目的实质差异由辅导者核实。
- 学习进度见 project.learning 的 done、total、unit、percent。默认按知识点计数。finish 标记单点学完。progress 用 --by stage 按阶段或 --by node 按知识点，--completed N 表示从路线开头连续完成的数量，--unit 给单位，选填 --current 指定紧接着的阶段名或节点 ID。只累计已学内容，不用较小数字清空旧记录。重排沿用 ID 会保留已学状态。通过掌握验证也算学完，之后复习不回退学习进度。单纯 read、claim 或 practice 不代表学完。明确当前章节时，续学任务指向该章并提示未验证前置。
- 已验证掌握率仍用原有 done、total、percent，只算已掌握数除以当前节点总数，百分比向下取整。下一步先选前置满足的复习点，再按计划顺序选其余可学点。暂停不清退状态，也不计连续打卡。周一到今天为本周，月报比较上个自然月与本月至今，展示期初、期末和记录数。分母变化时参考计划调整记录。
- 每个项目的 projects/ID/00000001.json 起为不可变事件，包含 version、seq、date、recorded、kind、note。建项与重排保存完整 plan，学习记录附 node，测评附 score 和 task_id。重放日志生成项目视图，含 stage、next、percent、last、weak、nodes、history。exports 每次生成带时间戳的新文件；dashboard.html 是可重建快照。
- 追加时先取得项目独占目录锁，完整校验旧流及候选事件，在同目录写临时文件，同步落盘，再用 os.replace 发布新编号。锁冲突请先检查写入进程，确认没有进程后才能移走残留 .lock 目录。缺号、非法数据应从备份恢复，切勿修改历史来凑数。校验不防人为篡改或最后几条被整段删除。重要更新前后备份整个数据目录，停止写入后再复制。恢复到空目录，先 validate 再 dashboard。若只有导出 JSON，events 数组保留全部原始事件，可逐条用 ledger.atomic 在新目录恢复并验证。
