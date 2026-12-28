"""learning-journey command line, Python 3.12+."""
import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path

from auto_sync import acknowledge_markdown_sources, record_sync_status
from extractor import content_fingerprint, extract_record, is_duplicate, remember_fingerprint
from ledger import (
    ACTIONS,
    ADMIN,
    ASSESS,
    CAPTURE_MODES,
    ERROR_CATEGORIES,
    ERROR_STATUSES,
    append,
    atomic,
    classify_error_category,
    encode,
    load,
    projects,
    read,
    stream,
)
import sync as sync_sources
from views import dashboard, markdown, mermaid, report

SKILL_DIR = Path(__file__).resolve().parents[1]


def data_root(explicit=None):
    value = explicit or os.getenv("LEARNING_JOURNEY_DATA")
    if not value:
        config = Path.home() / ".learning-journey" / "data-dir.txt"
        if config.is_file():
            value = Path(config.read_text(encoding="utf-8-sig").strip()).expanduser()
            if not value.is_absolute():
                raise ValueError("data-dir.txt 需要一个绝对路径")
    root = Path(value or Path.home() / "learning-data").expanduser().resolve()
    if root.is_relative_to(SKILL_DIR) or SKILL_DIR.is_relative_to(root):
        raise ValueError("请把学习数据和 Skill 代码放在彼此独立的目录")
    for child in ("projects", "exports", "sync", "dashboard.html"):
        if not (root / child).resolve().is_relative_to(root):
            raise ValueError(f"数据路径超出学习目录：{child}")
    return root


def parser():
    cli = argparse.ArgumentParser(description="学习旅程 · 本地学习档案")
    cli.add_argument("--data", type=Path, help="独立学习数据目录")
    sub = cli.add_subparsers(dest="cmd", required=True)
    sync_sources.register(sub)
    for key in ("list", "validate", "dashboard"):
        cmd = sub.add_parser(key)
        if key == "dashboard":
            cmd.add_argument("--open", action="store_true", help="在默认浏览器中打开")
    for key in ("create", "replan"):
        p = sub.add_parser(key)
        p.add_argument("plan", type=Path)
        p.add_argument("--note", default="建立学习路线" if key == "create" else None, required=key == "replan")
        p.add_argument("--date")
    for key in ("show", "weak", "next", "brief", "export", "log"):
        p = sub.add_parser(key)
        p.add_argument("id")
        if key == "export":
            p.add_argument("format", choices=("json", "md", "mermaid"))
        if key == "log":
            p.add_argument("kind", choices=sorted(set(ACTIONS) - {"create", "replan", "error", "error_update"}))
            p.add_argument("node", nargs="?")
            p.add_argument("--note", required=True)
            p.add_argument("--score", type=float)
            p.add_argument("--task-id")
            p.add_argument("--by", choices=("stage", "node"))
            p.add_argument("--unit")
            p.add_argument("--completed", type=int)
            p.add_argument("--current")
            p.add_argument("--source-id", help="可选的稳定来源 ID，同项目重复导入会被拒绝")
            p.add_argument("--platform", help="来源平台标签，如 chatgpt / codex / antigravity / gemini / deepseek")
            p.add_argument("--capture-mode", choices=sorted(CAPTURE_MODES), help="存档方式标签")
            p.add_argument("--error-category", help="附加易错点错因类别")
            p.add_argument("--error-symptom", help="附加易错点具体踩坑表现")
            p.add_argument("--error-tip", default="", help="附加易错点避坑口诀/正确思路")
            p.add_argument("--date")

    # Dedicated error-pattern management command
    err_cmd = sub.add_parser("error", help="管理个人易错点与薄弱点档案")
    err_sub = err_cmd.add_subparsers(dest="error_action", required=True)
    err_add = err_sub.add_parser("add", help="记录或累加一条个人易错点")
    err_add.add_argument("id", help="项目 ID")
    err_add.add_argument("node", help="所属知识点 ID")
    err_add.add_argument("--category", required=True, help=f"错因类别（标准分类：{', '.join(ERROR_CATEGORIES)}，支持自定义）")
    err_add.add_argument("--symptom", required=True, help="具体踩坑表现")
    err_add.add_argument("--tip", default="", help="避坑口诀/正确思路")
    err_add.add_argument("--trigger-case", default="", help="具体题型/触发场景")
    err_add.add_argument("--wrong-example", default="", help="当时具体错法/典型错例")
    err_add.add_argument("--correct-approach", default="", help="正确步骤/判断标准")
    err_add.add_argument("--formula-latex", default="", help="相关公式 LaTeX 源码")
    err_add.add_argument("--status", choices=sorted(ERROR_STATUSES), default="active")
    err_add.add_argument("--error-id", help="可选稳定易错点 ID")
    err_add.add_argument("--note", help="可选事件备注")
    err_add.add_argument("--platform")
    err_add.add_argument("--capture-mode", choices=sorted(CAPTURE_MODES))
    err_add.add_argument("--date")

    err_st = err_sub.add_parser("status", help="更新易错点脱敏状态或补充错题解剖字段")
    err_st.add_argument("id", help="项目 ID")
    err_st.add_argument("error_id", help="易错点 ID")
    err_st.add_argument("status", choices=sorted(ERROR_STATUSES))
    err_st.add_argument("--note", required=True)
    err_st.add_argument("--tip", default="")
    err_st.add_argument("--trigger-case", default="")
    err_st.add_argument("--wrong-example", default="")
    err_st.add_argument("--correct-approach", default="")
    err_st.add_argument("--formula-latex", default="")
    err_st.add_argument("--platform")
    err_st.add_argument("--capture-mode", choices=sorted(CAPTURE_MODES))
    err_st.add_argument("--date")

    err_ls = err_sub.add_parser("list", help="列出项目个人易错点")
    err_ls.add_argument("id", help="项目 ID")

    # Local Agent zero-friction silent auto-record command
    ar = sub.add_parser("auto-record", help="本地 Agent 学完即静默自动存档、提炼错因并重建看板")
    ar.add_argument("--project", help="项目 ID（省略时自动从文本匹配）")
    ar.add_argument("--node", help="知识点 ID（省略时自动匹配）")
    ar.add_argument("--kind", choices=sorted(set(ACTIONS) - {"create", "replan", "error_update"}))
    ar.add_argument("--note", help="学习摘要（若只传 --text 则自动提炼）")
    ar.add_argument("--text", help="自然学习对话或【学习小结】原文，自动提炼动作、知识点与易错点")
    ar.add_argument("--file", type=Path, help="从 UTF-8 文本文件读取 --text")
    ar.add_argument("--score", type=float)
    ar.add_argument("--task-id")
    ar.add_argument("--error-category")
    ar.add_argument("--error-symptom")
    ar.add_argument("--error-tip", default="")
    ar.add_argument("--trigger-case", default="")
    ar.add_argument("--wrong-example", default="")
    ar.add_argument("--correct-approach", default="")
    ar.add_argument("--formula-name")
    ar.add_argument("--formula-latex")
    ar.add_argument("--formula-readable", default="")
    ar.add_argument("--formula-usage", default="")
    ar.add_argument("--platform", default="codex")
    ar.add_argument("--capture-mode", choices=sorted(CAPTURE_MODES), default="auto_agent")
    ar.add_argument("--source-id", help="稳定来源 ID，省略时自动生成内容指纹去重")
    ar.add_argument("--date")
    ar.add_argument("--no-dashboard", action="store_true", help="跳过重建 dashboard.html")

    r = sub.add_parser("report")
    r.add_argument("mode", choices=("week", "months"))
    r.add_argument("--id")
    return cli


def output(root, name, ext, text):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = root / "exports" / f"{name}-{stamp}.{ext}"
    atomic(path, text)
    print(path)


def summary(p):
    c = p["learning"]
    if c["provisional"]:
        print("暂定路线 · 比例仅针对当前计划")
    mastery = f"{p['percent']}%" if p["assessed"] else "待测"
    err_hint = f" · 待复习易错点 {p['active_errors_count']} 条" if p.get("active_errors_count") else ""
    print(
        f"{p['id']} · {p['name']} · {p['stage']} · 已学完 {c['done']}/{c['total']}{c['unit']}（{c['percent']}%）"
        f" · 已验证掌握 {p['done']}/{p['total']}（{mastery}）{err_hint} · {len(p['history'])} 条记录\n下一步：{p['next']}"
    )


def _refresh(root):
    try:
        return dashboard(root, projects(root))
    except (OSError, ValueError) as exc:
        raise ValueError(f"记录已保存，仪表盘未更新。请修复后仅运行 dashboard，勿重复记账。原因：{exc}") from exc


def _handle_auto_record(root, a):
    all_projects = projects(root)
    raw_text = a.text or ""
    if a.file:
        raw_text = a.file.read_text(encoding="utf-8-sig")

    if raw_text.strip() and not (a.project and a.kind and a.note):
        rec = extract_record(
            raw_text,
            all_projects,
            explicit_project=a.project,
            explicit_node=a.node,
            mode="smart",
            platform=a.platform,
            capture_mode=a.capture_mode,
            default_date=a.date,
            external_id=a.source_id,
        )
        if not rec:
            raise ValueError("未能从文本中识别出对应的学习项目或有效学习动作")
        pid = rec["project_id"]
        kind = a.kind or rec["kind"]
        note = a.note or rec["note"]
        day = a.date or rec["date"]
        fields = dict(rec["fields"])
        if a.node:
            fields["node"] = a.node
        if a.score is not None:
            fields["score"] = a.score
        if a.task_id:
            fields["task_id"] = a.task_id
        source_id = a.source_id or rec["source_id"]
        fp_text = raw_text
    else:
        if not a.project or not a.kind or not a.note:
            raise ValueError("auto-record 需要传入 --text，或同时提供 --project、--kind、--note")
        pid = a.project
        kind = a.kind
        note = a.note
        day = a.date or date.today().isoformat()
        fields = {"platform": a.platform, "capture_mode": a.capture_mode}
        if a.node:
            fields["node"] = a.node
        if a.score is not None:
            fields["score"] = a.score
        if a.task_id:
            fields["task_id"] = a.task_id
        source_id = a.source_id
        # Identical lesson notes may be different attempts on different days or tasks.
        fp_text = f"{pid}|{day}|{kind}|{a.node or ''}|{a.task_id or ''}|{note}|{a.error_symptom or ''}"
        source_id = source_id or "fp:" + content_fingerprint(pid, fp_text)

    if a.error_symptom:
        err_node = fields.get("node") or a.node
        if not err_node:
            raise ValueError("附加易错点时需要提供 --node 或能匹配到具体知识点")
        cat = a.error_category or classify_error_category(a.error_symptom)
        err_item = dict(
            node=err_node,
            category=cat,
            symptom=a.error_symptom,
            tip=a.error_tip or "",
            trigger_case=a.trigger_case or "",
            wrong_example=a.wrong_example or "",
            correct_approach=a.correct_approach or "",
            formula_latex=a.formula_latex or "",
            status="active",
        )
        fields.setdefault("errors", []).append(err_item)
    if a.formula_latex and a.formula_name:
        fields.setdefault("formulas", []).append(
            dict(
                name=a.formula_name,
                latex=a.formula_latex,
                readable=a.formula_readable or "",
                usage=a.formula_usage or "",
            )
        )

    proj = load(root, pid)
    if is_duplicate(root, proj, fp_text, external_id=a.source_id, source_id=source_id):
        if not a.no_dashboard:
            _refresh(root)
        print(f"✓ 已跳过重复存档：{proj['name']}（内容指纹已存在）")
        return

    updated = append(root, pid, kind, note, day=day, source_id=source_id, **fields)
    remember_fingerprint(root, pid, fp_text, external_id=a.source_id, seq=len(updated["history"]))
    if a.capture_mode == "auto_agent":
        try:
            acknowledge_markdown_sources(root, pid, note=note, node_id=fields.get("node"))
        except (OSError, ValueError) as exc:
            print(f"记录已保存，笔记同步位置未更新，请检查：{exc}", file=sys.stderr)
    errs_added = len(fields.get("errors", [])) + (1 if kind == "error" and "errors" not in fields else 0)

    node_id = fields.get("node")
    node_obj = next((n for n in updated["nodes"] if n["id"] == node_id), None)
    label = f"{updated['name']}·{node_obj['title']}" if node_obj else updated["name"]
    err_note = f"（新增 {errs_added} 条易错点）" if errs_added else ""

    record_sync_status(
        root,
        mode=a.capture_mode,
        platform=a.platform,
        status="ok",
        added=1,
        skipped=0,
        errors_added=errs_added,
        message=f"自动存档：{label}{err_note}",
    )
    if not a.no_dashboard:
        _refresh(root)
    print(f"✓ 已自动存档：{label}{err_note}")


def main(argv=None):
    cli = parser()
    a = cli.parse_args(argv)
    root = data_root(a.data)
    cmd = a.cmd
    if cmd == "sync":
        sync_sources.run(root, a)
    elif cmd == "auto-record":
        _handle_auto_record(root, a)
    elif cmd == "error":
        if a.error_action == "list":
            p = load(root, a.id)
            if not p["error_patterns"]:
                print("暂无个人易错点记录")
            else:
                for ep in p["error_patterns"]:
                    print(
                        f"[{ep['id']}] {ERROR_STATUSES[ep['status']]} ×{ep['repeat_count']} · "
                        f"{ep['chapter']}/{ep['topic_title']} · {ep['category']}：{ep['symptom']}"
                    )
        elif a.error_action == "add":
            fields = dict(
                node=a.node,
                category=a.category,
                symptom=a.symptom,
                tip=a.tip,
                status=a.status,
            )
            for k, val in (
                ("trigger_case", a.trigger_case),
                ("wrong_example", a.wrong_example),
                ("correct_approach", a.correct_approach),
                ("formula_latex", a.formula_latex),
            ):
                if val:
                    fields[k] = val
            if a.error_id:
                fields["error_id"] = a.error_id
            if a.platform:
                fields["platform"] = a.platform
            if a.capture_mode:
                fields["capture_mode"] = a.capture_mode
            note = a.note or f"记录易错点（{a.category}）：{a.symptom}"
            p = append(root, a.id, "error", note, a.date, **fields)
            summary(p)
        elif a.error_action == "status":
            fields = dict(error_id=a.error_id, status=a.status)
            for k, val in (
                ("tip", a.tip),
                ("trigger_case", a.trigger_case),
                ("wrong_example", a.wrong_example),
                ("correct_approach", a.correct_approach),
                ("formula_latex", a.formula_latex),
            ):
                if val:
                    fields[k] = val
            if a.platform:
                fields["platform"] = a.platform
            if a.capture_mode:
                fields["capture_mode"] = a.capture_mode
            p = append(root, a.id, "error_update", a.note, a.date, **fields)
            summary(p)
    elif cmd in ("create", "replan"):
        plan = read(a.plan)
        if not isinstance(plan, dict):
            cli.error("计划必须是 JSON 对象")
        p = append(root, plan.get("id"), cmd, a.note, a.date, plan=plan)
        summary(p)
    elif cmd == "log":
        fields = {}
        if (a.kind in ADMIN) != (a.node is None):
            cli.error("学习记录需要知识点 ID，管理操作无需知识点")
        if a.node:
            fields["node"] = a.node
        if a.kind == "progress":
            if not a.by or not a.unit or a.completed is None:
                cli.error("progress 需要 --by、--unit、--completed")
            fields.update(
                by="id" if a.by == "node" else "stage",
                unit=a.unit,
                completed=a.completed,
                current=a.current,
            )
        elif any(value is not None for value in (a.by, a.unit, a.completed, a.current)):
            cli.error("只有 progress 支持课程范围参数")
        if a.kind in ASSESS:
            if a.score is None or not a.task_id:
                cli.error("独立测评需 --score 和 --task-id")
            fields.update(score=a.score, task_id=a.task_id)
        elif a.score is not None or a.task_id is not None:
            cli.error("仅 quiz / verify 接受分数与题号")
        if a.platform:
            fields["platform"] = a.platform
        if a.capture_mode:
            fields["capture_mode"] = a.capture_mode
        if a.error_symptom:
            if not a.node:
                cli.error("附加易错点需要提供知识点 ID")
            fields["errors"] = [
                dict(
                    node=a.node,
                    category=a.error_category or classify_error_category(a.error_symptom),
                    symptom=a.error_symptom,
                    tip=a.error_tip or "",
                    status="active",
                )
            ]
        p = append(root, a.id, a.kind, a.note, a.date, source_id=a.source_id, **fields)
        summary(p)
        if p["history"][-1].get("blocked"):
            print("前置未通过，本次不计掌握，请先补习：" + "、".join(p["history"][-1]["blocked"]))
    elif cmd in ("list", "validate", "dashboard", "report"):
        items = [load(root, a.id)] if getattr(a, "id", None) else projects(root)
        if cmd == "dashboard":
            path = dashboard(root, items)
            print(path)
            if a.open:
                import webbrowser
                if not webbrowser.open(path.as_uri()):
                    cli.error("无法启动默认浏览器，请打开上述文件")
        elif cmd == "report":
            text = report(items, a.mode, date.today())
            output(root, a.mode, "md", text)
            print(text)
        else:
            print(f"{root} · 已校验 {len(items)} 个项目")
            for p in items:
                summary(p)
    else:
        p = load(root, a.id)
        if cmd == "show":
            print(encode(p))
        elif cmd == "weak":
            lines = [f"{n['title']} · {n['weak']}" for n in p["nodes"] if n["weak"]]
            if p["error_patterns"]:
                lines.append("--- 易错点档案 ---")
                lines.extend(
                    f"[{ERROR_STATUSES[ep['status']]} ×{ep['repeat_count']}] {ep['chapter']}·{ep['topic_title']} · {ep['category']}：{ep['symptom']}"
                    for ep in p["error_patterns"]
                )
            print("\n".join(lines) or "暂无已知薄弱点")
        elif cmd == "next":
            summary(p)
        elif cmd == "brief":
            output(root, a.id + "-brief", "md", markdown(p, True))
        elif a.format == "json":
            output(root, a.id, "json", encode({"project": p, "events": stream(root, a.id)}))
        elif a.format == "md":
            output(root, a.id, "md", markdown(p))
        else:
            output(root, a.id, "mmd", mermaid(p))

    if cmd in ("create", "replan", "log") or (cmd == "error" and a.error_action != "list"):
        _refresh(root)


if __name__ == "__main__":
    for channel in (sys.stdout, sys.stderr):
        channel.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"未完成：{exc}")
