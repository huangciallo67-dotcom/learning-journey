"""Nightly scheduled & on-demand incremental sync across local CLI logs and web LLM bridges."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from extractor import (
    extract_from_messages,
    extract_record,
    is_duplicate,
    remember_fingerprint,
)
from ledger import append, atomic, encode, load, projects, read

SKILL_DIR = Path(__file__).resolve().parents[1]


def sync_state_path(root):
    return Path(root) / "sync" / "last-sync.json"


def record_sync_status(root, mode, status, added=0, skipped=0, errors_added=0, sources=None, message="", platform=None):
    """Persist latest auto-archive / sync telemetry inside private data dir (never in repo)."""
    payload = dict(
        version=1,
        timestamp=datetime.now().astimezone().isoformat(timespec="seconds"),
        mode=mode,
        platform=platform or "",
        status=status,
        added=added,
        skipped=skipped,
        errors_added=errors_added,
        message=message,
        sources=sources or [],
    )
    atomic(sync_state_path(root), encode(payload), replace=True)
    return payload


def read_sync_status(root):
    path = sync_state_path(root)
    if not path.is_file():
        return None
    try:
        return read(path)
    except (OSError, ValueError):
        return None


def _checkpoint_path(root, source_name):
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", source_name)[:60]
    return Path(root) / "sync" / "checkpoints" / f"{safe}.json"


def _load_checkpoint(root, source_name):
    p = _checkpoint_path(root, source_name)
    if not p.is_file():
        return {"cursor": "", "last_mtime": 0.0, "seen_files": {}, "updated": ""}
    try:
        return read(p)
    except (OSError, ValueError):
        return {"cursor": "", "last_mtime": 0.0, "seen_files": {}, "updated": ""}


def _save_checkpoint(root, source_name, ckpt):
    ckpt = {**ckpt, "updated": datetime.now().astimezone().isoformat(timespec="seconds")}
    atomic(_checkpoint_path(root, source_name), encode(ckpt), replace=True)


def _read_jsonl_messages(path):
    """Extract user/assistant text messages from standard JSONL agent logs."""
    msgs = []
    text = ""
    if path.suffix == ".zst":
        # Optional stdlib-only check for zstd binary on PATH; skip gracefully if absent
        zstd_bin = shutil.which("zstd")
        if not zstd_bin:
            return []
        proc = subprocess.run([zstd_bin, "-dc", str(path)], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=15)
        if proc.returncode != 0:
            return []
        text = proc.stdout
    else:
        text = path.read_text(encoding="utf-8-sig", errors="ignore")

    for idx, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        # Support common Codex / Claude / generic JSONL shapes — strictly user/assistant messages only
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        role = obj.get("role") or payload.get("role") or ""
        if role and str(role).lower() not in ("user", "assistant"):
            continue
        ev_type = str(obj.get("type") or "").lower()
        if ev_type in ("function_call", "function_call_output", "tool_use", "tool_result", "reasoning", "system", "session_meta", "turn_context"):
            continue
        ts = obj.get("timestamp") or obj.get("created_at") or ""
        mid = obj.get("id") or obj.get("uuid") or f"{path.name}:{idx}"
        content = obj.get("text") or obj.get("content") or payload.get("content")
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict):
                    btype = str(block.get("type") or "").lower()
                    if btype in ("input_text", "output_text", "text", "") and isinstance(block.get("text"), str):
                        parts.append(block["text"])
                elif isinstance(block, str):
                    parts.append(block)
            content = "\n".join(parts)
        if isinstance(content, str) and content.strip():
            msgs.append(dict(id=str(mid), timestamp=str(ts), role=str(role or "user"), text=content.strip()))
    return msgs


def _scan_local_source(root, src, all_projects, ckpt):
    """Source A: scan local CLI agent session logs or learning notes directories."""
    raw_dir = src.get("path")
    if not raw_dir:
        raise ValueError("本地来源缺少 path 配置")
    folder = Path(os.path.expandvars(raw_dir)).expanduser().resolve()
    if not folder.exists():
        return [], ckpt, f"目录不存在（已跳过）：{folder}"

    patterns = src.get("glob") or ["*.md", "*.txt", "*.jsonl", "*.json"]
    if isinstance(patterns, str):
        patterns = [patterns]
    max_files = int(src.get("max_files", 50))
    seen_files = dict(ckpt.get("seen_files", {}))
    files = []
    for pat in patterns:
        files.extend(folder.rglob(pat) if src.get("recursive", True) else folder.glob(pat))
    files = sorted({f for f in files if f.is_file()}, key=lambda f: f.stat().st_mtime)
    if len(files) > max_files:
        files = files[-max_files:]

    candidates = []
    new_seen = dict(seen_files)
    latest_mtime = float(ckpt.get("last_mtime", 0.0))
    mode = src.get("mode", "smart")
    platform = src.get("platform", "local")
    explicit_proj = src.get("project")
    include_keywords = [k.casefold() for k in (src.get("include_keywords") or []) if isinstance(k, str) and k.strip()]

    # If start_from_now is enabled and this source has never run before, seed cursor to existing files without bulk-importing history
    if src.get("start_from_now") and not ckpt.get("updated"):
        for f in files:
            mt = f.stat().st_mtime
            new_seen[str(f)] = mt
            if mt > latest_mtime:
                latest_mtime = mt
        return [], {**ckpt, "last_mtime": latest_mtime, "seen_files": new_seen}, f"已初始化增量起点（基准 {len(files)} 个历史文件，后续仅增量收割新学习会话）"

    for f in files:
        st = f.stat()
        key = str(f)
        prev_mtime = float(seen_files.get(key, 0.0))
        if st.st_mtime <= prev_mtime:
            continue
        if f.suffix in (".jsonl", ".zst"):
            msgs = _read_jsonl_messages(f)
            if include_keywords:
                joined = "\n".join(m["text"] for m in msgs[:40]).casefold()
                if not any(kw in joined for kw in include_keywords):
                    new_seen[key] = st.st_mtime
                    continue
            recs = extract_from_messages(
                msgs,
                all_projects,
                explicit_project=explicit_proj,
                mode=mode,
                platform=platform,
                capture_mode="nightly_sync",
            )
            candidates.extend(recs)
        elif f.suffix == ".json":
            try:
                obj = read(f)
            except (OSError, ValueError):
                continue
            msgs = obj if isinstance(obj, list) else obj.get("messages", []) if isinstance(obj, dict) else []
            recs = extract_from_messages(
                msgs,
                all_projects,
                explicit_project=explicit_proj,
                mode=mode,
                platform=platform,
                capture_mode="nightly_sync",
            )
            candidates.extend(recs)
        else:
            raw_text = f.read_text(encoding="utf-8-sig", errors="ignore")
            if include_keywords and not any(kw in raw_text.casefold() for kw in include_keywords):
                new_seen[key] = st.st_mtime
                continue
            # Split markdown/text by 【学习小结】 or horizontal rules if multiple blocks exist
            blocks = re.split(r"(?=【学习小结】)|(?:\r?\n-{3,}\r?\n)", raw_text)
            for b_idx, block in enumerate(blocks, 1):
                rec = extract_record(
                    block,
                    all_projects,
                    explicit_project=explicit_proj,
                    mode=mode,
                    platform=platform,
                    capture_mode="nightly_sync",
                    external_id=f"{f.name}#{b_idx}:{int(st.st_mtime)}",
                )
                if rec:
                    rec["raw_text"] = block
                    candidates.append(rec)
        new_seen[key] = st.st_mtime
        if st.st_mtime > latest_mtime:
            latest_mtime = st.st_mtime

    new_ckpt = {**ckpt, "last_mtime": latest_mtime, "seen_files": new_seen}
    return candidates, new_ckpt, f"已扫描 {len(files)} 个文件"


def _scan_web_source(root, src, all_projects, ckpt):
    """
    Source B: incremental fetch from configured web LLM bridge (ChatGPT / Gemini / DeepSeek / etc.).
    Supports:
      - bridge_type='command': runs local read-only bridge command outputting JSON [{id, timestamp, role, text}]
      - bridge_type='inbox_file': reads JSON message dump saved by browser extension/bridge
      - bridge_type='cdp_check': checks local Chrome remote debugging endpoint (127.0.0.1:port/json)
    Never guesses or fabricates data; on failure, raises so cursor stays untouched.
    """
    bridge = src.get("bridge_type", "inbox_file")
    cursor = ckpt.get("cursor") or src.get("after") or ""
    mode = src.get("mode", "smart")
    platform = src.get("platform", "chatgpt")
    explicit_proj = src.get("project")
    msgs = []

    if bridge == "inbox_file":
        path_str = src.get("inbox_file")
        if not path_str:
            return [], ckpt, "未配置 inbox_file，跳过"
        p = Path(os.path.expandvars(path_str)).expanduser()
        if not p.is_absolute():
            p = (Path(root) / p).resolve()
        if not p.is_file():
            return [], ckpt, f"待导入文件尚未生成：{p.name}"
        obj = read(p)
        msgs = obj if isinstance(obj, list) else obj.get("messages", [])
    elif bridge == "command":
        cmd = src.get("command")
        if not isinstance(cmd, list) or not cmd:
            raise ValueError("command 桥接需要参数列表")
        env = dict(os.environ, LJ_SYNC_AFTER=str(cursor), LJ_SYNC_THREAD=str(src.get("thread", "")))
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=30, env=env)
        if proc.returncode != 0:
            raise RuntimeError(f"浏览器桥接命令返回非零状态：{proc.stderr.strip()[:160]}")
        data = json.loads(proc.stdout or "[]")
        msgs = data if isinstance(data, list) else data.get("messages", [])
    elif bridge == "cdp_check":
        port = int(src.get("cdp_port", 9222))
        url = f"http://127.0.0.1:{port}/json"
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                tabs = json.loads(resp.read().decode("utf-8", errors="ignore"))
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise RuntimeError(f"本机浏览器调试端口 127.0.0.1:{port} 未开启，保留原游标等待下次检查") from exc
        thread = src.get("thread", "")
        matched = [t for t in tabs if thread and thread in str(t.get("url", ""))]
        if not matched:
            raise RuntimeError("未找到目标对话标签页，保留原游标等待下次检查")
        # CDP websocket handshake isn't forced without browser bridge; report ready & preserve cursor
        return [], ckpt, f"检测到目标标签页（请配合浏览器桥接脚本导出增量 JSON）"
    else:
        raise ValueError(f"不支持的 bridge_type：{bridge}")

    # Filter messages strictly AFTER cursor (if cursor present in stream)
    if cursor and msgs:
        ids = [str(m.get("id", "")) for m in msgs if isinstance(m, dict)]
        if cursor in ids:
            pos = ids.index(cursor)
            msgs = msgs[pos + 1 :]
        elif src.get("strict_cursor", False):
            raise RuntimeError("未在返回消息中找到上次游标，保留原游标防止漏读")

    candidates = extract_from_messages(
        msgs,
        all_projects,
        explicit_project=explicit_proj,
        mode=mode,
        platform=platform,
        capture_mode="nightly_sync",
    )
    new_cursor = cursor
    if msgs:
        last_id = msgs[-1].get("id")
        if last_id:
            new_cursor = str(last_id)
    return candidates, {**ckpt, "cursor": new_cursor}, f"检查 {len(msgs)} 条新增消息"


def load_sources_config(root):
    cfg_path = Path(root) / "sync" / "sources.json"
    if not cfg_path.is_file():
        return None
    data = read(cfg_path)
    if not isinstance(data, dict) or not isinstance(data.get("sources"), list):
        raise ValueError("sync/sources.json 格式无效，需要包含 sources 数组")
    return data


def init_default_config(root):
    cfg_path = Path(root) / "sync" / "sources.json"
    inbox_dir = Path(root) / "sync" / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    if cfg_path.exists():
        return cfg_path
    default_cfg = {
        "version": 1,
        "schedule_time": "22:30",
        "sources": [
            {
                "name": "local-inbox",
                "type": "local",
                "enabled": True,
                "platform": "local",
                "mode": "smart",
                "path": str(inbox_dir),
                "glob": ["*.md", "*.txt", "*.json", "*.jsonl"],
                "note": "把任意学习小结、Markdown 笔记或导出的对话 JSON 放入此目录，每晚自动增量收割",
            }
        ],
    }
    atomic(cfg_path, encode(default_cfg), replace=False)
    return cfg_path


def run_sync(root, source_filter=None, dry_run=False):
    """Execute incremental sync across all enabled sources with strict deduplication & safe cursors."""
    from views import dashboard

    root = Path(root).resolve()
    cfg = load_sources_config(root)
    if cfg is None:
        init_default_config(root)
        cfg = load_sources_config(root)

    all_projects = projects(root)
    proj_by_id = {p["id"]: p for p in all_projects}

    total_added = 0
    total_skipped = 0
    total_errors_added = 0
    source_reports = []
    any_failed = False

    for src in cfg.get("sources", []):
        name = src.get("name") or "unnamed"
        if not src.get("enabled", True):
            continue
        if source_filter and name != source_filter:
            continue
        ckpt = _load_checkpoint(root, name)
        try:
            if src.get("type") == "local":
                candidates, new_ckpt, detail = _scan_local_source(root, src, all_projects, ckpt)
            elif src.get("type") == "web":
                candidates, new_ckpt, detail = _scan_web_source(root, src, all_projects, ckpt)
            else:
                raise ValueError(f"未知来源类型：{src.get('type')}")

            src_added, src_skipped, src_errs = 0, 0, 0
            for rec in candidates:
                proj = proj_by_id.get(rec["project_id"])
                if not proj:
                    continue
                raw_text = rec.get("raw_text") or rec["note"]
                if is_duplicate(root, proj, raw_text, external_id=rec.get("external_id")):
                    src_skipped += 1
                    continue
                if not dry_run:
                    updated = append(
                        root,
                        rec["project_id"],
                        rec["kind"],
                        rec["note"],
                        day=rec["date"],
                        source_id=rec["source_id"],
                        **rec["fields"],
                    )
                    proj_by_id[rec["project_id"]] = updated
                    remember_fingerprint(
                        root,
                        rec["project_id"],
                        raw_text,
                        external_id=rec.get("external_id"),
                        seq=len(updated["history"]),
                    )
                src_added += 1
                src_errs += rec.get("errors_count", 0)

            # Rebuild dashboard BEFORE advancing checkpoint so a failure preserves cursor!
            if not dry_run:
                if src_added > 0:
                    all_projects = projects(root)
                    dashboard(root, all_projects)
                _save_checkpoint(root, name, new_ckpt)

            total_added += src_added
            total_skipped += src_skipped
            total_errors_added += src_errs
            source_reports.append(
                dict(
                    name=name,
                    type=src.get("type"),
                    platform=src.get("platform", ""),
                    status="ok",
                    added=src_added,
                    skipped=src_skipped,
                    errors_added=src_errs,
                    detail=detail,
                )
            )
        except Exception as exc:
            any_failed = True
            # Cursor intentionally NOT saved on failure!
            source_reports.append(
                dict(
                    name=name,
                    type=src.get("type"),
                    platform=src.get("platform", ""),
                    status="deferred",
                    added=0,
                    skipped=0,
                    errors_added=0,
                    detail=str(exc),
                )
            )

    overall_status = "partial" if (any_failed and any(r["status"] == "ok" for r in source_reports)) else ("deferred" if any_failed else "ok")
    summary_msg = f"新增 {total_added} 条记录、{total_errors_added} 条易错点，去重跳过 {total_skipped} 条"
    if not dry_run:
        record_sync_status(
            root,
            mode="nightly_sync",
            status=overall_status,
            added=total_added,
            skipped=total_skipped,
            errors_added=total_errors_added,
            sources=source_reports,
            message=summary_msg,
        )
        dashboard(root, projects(root))

    return dict(
        status=overall_status,
        added=total_added,
        skipped=total_skipped,
        errors_added=total_errors_added,
        message=summary_msg,
        sources=source_reports,
        dry_run=dry_run,
    )


def main(argv=None):
    from journey import data_root

    cli = argparse.ArgumentParser(description="学习旅程 · 每晚定时增量同步与补漏收割")
    cli.add_argument("--data", type=Path, help="独立学习数据目录")
    cli.add_argument("--source", help="仅同步指定名称的来源")
    cli.add_argument("--dry-run", action="store_true", help="试运行，仅预览提取结果不写入")
    cli.add_argument("--init-config", action="store_true", help="初始化私有 sync/sources.json 模板")
    cli.add_argument("--status", action="store_true", help="查看最近一次同步状态")
    args = cli.parse_args(argv)
    root = data_root(args.data)

    if args.init_config:
        path = init_default_config(root)
        print(f"同步配置文件就绪：{path}")
        return
    if args.status:
        st = read_sync_status(root)
        print(encode(st) if st else "尚无自动同步记录。")
        return

    res = run_sync(root, source_filter=args.source, dry_run=args.dry_run)
    prefix = "[试运行] " if args.dry_run else ""
    print(f"{prefix}同步完成（{res['status']}）：{res['message']}")
    for s in res["sources"]:
        print(f"  - {s['name']} [{s['status']}]：新增 {s['added']}，跳过 {s['skipped']} · {s['detail']}")


if __name__ == "__main__":
    for ch in (sys.stdout, sys.stderr):
        ch.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"同步未完成：{exc}")
