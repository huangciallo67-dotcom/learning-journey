# 全主流大模型通用接入指南（Adapters）

`learning-journey` v2 不绑定单一厂商，支持所有本地编码 Agent 与纯网页端大模型协同维护**同一份私有离线学习档案**。

## 接入能力总览

| 平台 | 存档方式 | 需要扩展/登录？ | 配置文件 / 指南 |
| :--- | :--- | :--- | :--- |
| **OpenAI Codex**（CLI / App） | 本地学完自动静默存档 + 可选本地会话补漏 | 无需浏览器 | [codex.md](codex.md) |
| **Claude Code** | `CLAUDE.md` 强制钩子，学完静默自动存档 | 无需浏览器 | [CLAUDE.md](CLAUDE.md) |
| **Antigravity / Gemini CLI** | `GEMINI.md` 强制钩子 + 浏览器桥接同步 | 本地无需；网页同步可选 | [GEMINI.md](GEMINI.md) |
| **Cursor / Windsurf** | `.cursor/rules` / `.windsurfrules` 静默自动存档 | 无需浏览器 | [cursor-windsurf.md](cursor-windsurf.md) |
| **纯网页端（ChatGPT / DeepSeek / Gemini / Kimi / 豆包）** | 每晚增量同步（浏览器桥接/收件箱）+ 剪贴板一键导入兜底 | 剪贴板零依赖；网页同步按需 | [web-llms.md](web-llms.md) |

## 三层无感自动存档如何协同

1. **第一层（本地 Agent 学完即存）**：在 Codex / Claude Code / Antigravity / Cursor 中学习时，每次确认学完一节、做完练习或批改出薄弱点，Agent 自动在回复末尾静默执行 `journey.py auto-record`，直接落盘、提取错因并重建 `dashboard.html`，最后只附一行极简确认。
2. **第二层（每晚定时增量收割）**：通过 Windows 计划任务运行 `scripts/auto_sync.py`，按上次游标（checkpoint）增量扫描本地笔记/日志与已配置的网页桥接来源，支持「有口令 `【学习小结】` + 无口令自然对话」智能双模式提取，按内容指纹严格去重。
3. **第三层（跨端剪贴板兜底）**：在手机或未装桥接的网页端学完后，直接复制对话片段或小结，回到电脑双击 `导入学习小结.bat` 即可秒级入库并打开最新仪表盘。

平台规则需要在当前学习会话中加载，并具备执行本地命令的权限。用户要求暂停或不保存时停止写入。只讲解或阅读用 `read`，明确学完才使用 `finish`。没有独立测验、题号或成绩不得直接增加掌握次数。带标记的来源以整条消息开头为准，详见 [同步说明](../references/sync.md)。

## 通用前置（所有本地平台只需一次）

1. 确认已安装 Python 3.12。
2. 将私有数据目录路径写入 `~/.learning-journey/data-dir.txt`（单行绝对路径，例如 `C:\Users\你的用户名\learning-data`，严禁放在 `learning-journey` 仓库内部）。
3. 复制对应平台的规则模板，把 `<SKILL_DIR>` 替换为你的 `learning-journey` 本地绝对路径即可生效。
