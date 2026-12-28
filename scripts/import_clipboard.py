"""Clipboard / text fallback importer for mobile or extension-free web LLM workflows."""
import argparse
import subprocess
import sys
from pathlib import Path

from auto_sync import record_sync_status
from extractor import extract_record, is_duplicate, remember_fingerprint
from journey import data_root
from ledger import append, projects
from views import dashboard


def read_clipboard():
    """Read UTF-8 text from OS clipboard using standard tools (zero pip packages)."""
    if sys.platform == "win32":
        cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        if proc.returncode != 0:
            raise RuntimeError("读取剪贴板失败，请确认已复制学习小结或对话片段")
        return proc.stdout or ""
    if sys.platform == "darwin":
        proc = subprocess.run(["pbpaste"], capture_output=True, text=True, encoding="utf-8", timeout=10)
        return proc.stdout or ""
    raise RuntimeError("请使用 --file 或 --stdin 传入文本")


def import_text(root, text, project_id=None, node_id=None, platform="clipboard", open_dashboard=False):
    all_projects = projects(root)
    if not all_projects:
        raise ValueError("当前数据目录下尚无学习项目，请先建项后再导入")
    rec = extract_record(
        text,
        all_projects,
        explicit_project=project_id,
        explicit_node=node_id,
        mode="smart",
        platform=platform,
        capture_mode="clipboard",
    )
    if not rec:
        raise ValueError("未能从文本中识别出明确的学习项目或有效学习记录，请附上学科名/知识点或使用【学习小结】格式")

    target_proj = next(p for p in all_projects if p["id"] == rec["project_id"])
    if is_duplicate(root, target_proj, text):
        dash_path = dashboard(root, all_projects)
        if open_dashboard:
            import webbrowser
            webbrowser.open(dash_path.as_uri())
        return dict(status="duplicate", message=f"已跳过重复内容（{rec['project_name']} 内容指纹已存在）",
                    record=rec, dashboard=str(dash_path))

    updated = append(
        root,
        rec["project_id"],
        rec["kind"],
        rec["note"],
        day=rec["date"],
        source_id=rec["source_id"],
        **rec["fields"],
    )
    remember_fingerprint(root, rec["project_id"], text, seq=len(updated["history"]))
    record_sync_status(
        root,
        mode="clipboard",
        platform=platform,
        status="ok",
        added=1,
        skipped=0,
        errors_added=rec["errors_count"],
        message=f"剪贴板导入：{rec['project_name']}·{rec['node_title'] or rec['kind']}",
    )
    dash_path = dashboard(root, projects(root))
    if open_dashboard:
        import webbrowser
        webbrowser.open(dash_path.as_uri())

    err_suffix = f"（新增 {rec['errors_count']} 条易错点）" if rec["errors_count"] else ""
    target_label = f"{rec['project_name']}·{rec['node_title']}" if rec["node_title"] else rec["project_name"]
    return dict(
        status="ok",
        message=f"✓ 已导入并刷新看板：{target_label}{err_suffix}",
        dashboard=str(dash_path),
        record=rec,
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description="学习旅程 · 剪贴板一键导入学习小结或自然对话")
    cli.add_argument("--data", type=Path, help="独立学习数据目录")
    cli.add_argument("--project", help="可选，显式指定项目 ID")
    cli.add_argument("--node", help="可选，显式指定知识点 ID")
    cli.add_argument("--platform", default="clipboard", help="来源平台标签，如 chatgpt/deepseek/gemini")
    cli.add_argument("--file", type=Path, help="从 UTF-8 文本文件读取而非剪贴板")
    cli.add_argument("--stdin", action="store_true", help="从标准输入读取文本")
    cli.add_argument("--open", action="store_true", help="导入后在浏览器打开仪表盘")
    args = cli.parse_args(argv)

    root = data_root(args.data)
    if args.file:
        text = args.file.read_text(encoding="utf-8-sig")
    elif args.stdin:
        text = sys.stdin.read()
    else:
        text = read_clipboard()

    if not text.strip():
        sys.exit("剪贴板为空，请先复制学习小结或对话后再运行。")

    res = import_text(
        root,
        text,
        project_id=args.project,
        node_id=args.node,
        platform=args.platform,
        open_dashboard=args.open,
    )
    print(res["message"])
    if res.get("dashboard"):
        print(f"看板路径：{res['dashboard']}")


if __name__ == "__main__":
    for ch in (sys.stdout, sys.stderr):
        ch.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"导入未完成：{exc}")
