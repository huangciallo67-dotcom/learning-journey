"""learning-journey command line, Python 3.12+."""
import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path
from ledger import (ACTIONS, ADMIN, ASSESS, append, atomic, encode, load, projects,
                    read, stream)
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
            p.add_argument("kind", choices=sorted(set(ACTIONS) - {"create", "replan"}))
            p.add_argument("node", nargs="?")
            p.add_argument("--note", required=True)
            p.add_argument("--score", type=float)
            p.add_argument("--task-id")
            p.add_argument("--by", choices=("stage", "node"))
            p.add_argument("--unit")
            p.add_argument("--completed", type=int)
            p.add_argument("--current")
            p.add_argument("--source-id", help="可选的稳定来源 ID，同项目重复导入会被拒绝")
            p.add_argument("--date")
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
    print(f"{p['id']} · {p['name']} · {p['stage']} · 已学完 {c['done']}/{c['total']}{c['unit']}（{c['percent']}%）"
          f" · 已验证掌握 {p['done']}/{p['total']}"
          f"（{p['percent']}%） · {len(p['history'])} 条记录\n下一步：{p['next']}")


def main(argv=None):
    cli = parser()
    a = cli.parse_args(argv)
    root = data_root(a.data)
    cmd = a.cmd
    if cmd == "sync":
        sync_sources.run(root, a)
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
            fields.update(by="id" if a.by == "node" else "stage", unit=a.unit,
                          completed=a.completed, current=a.current)
        elif any(value is not None for value in (a.by, a.unit, a.completed, a.current)):
            cli.error("只有 progress 支持课程范围参数")
        if a.kind in ASSESS:
            if a.score is None or not a.task_id:
                cli.error("独立测评需 --score 和 --task-id")
            fields.update(score=a.score, task_id=a.task_id)
        elif a.score is not None or a.task_id is not None:
            cli.error("仅 quiz / verify 接受分数与题号")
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
            print("\n".join(n["title"] + " · " + n["weak"] for n in p["nodes"] if n["weak"]) or "暂无已知薄弱点")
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


if __name__ == "__main__":
    for channel in (sys.stdout, sys.stderr):
        channel.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"未完成：{exc}")
