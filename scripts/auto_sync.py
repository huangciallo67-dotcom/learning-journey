"""Nightly scheduled & on-demand incremental sync across local CLI logs and web LLM bridges."""
import argparse
import hashlib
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
    match_node,
    content_hash,
    remember_fingerprint,
)
from ledger import append, atomic, encode, load, projects, read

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
    checkpoint = read(p)
    if not isinstance(checkpoint, dict) or not isinstance(checkpoint.get("seen_files", {}), dict):
        raise ValueError("同步位置文件损坏，请核对备份，未覆盖原文件")
    positions = checkpoint.get("positions", {})
    if not isinstance(positions, dict) or not all(
        isinstance(v, list) and len(v) == 2 and type(v[0]) is int and v[0] >= 0 and isinstance(v[1], str)
        for v in positions.values()
    ):
        raise ValueError("日志起点格式异常，保留原文件")
    return checkpoint


def _save_checkpoint(root, source_name, ckpt):
    ckpt = {**ckpt, "updated": datetime.now().astimezone().isoformat(timespec="seconds")}
    atomic(_checkpoint_path(root, source_name), encode(ckpt), replace=True)


def acknowledge_markdown_sources(root, project_id, max_age_sec=600, *, note="", node_id=None):
    """Acknowledge one identifiable entry, never every recent change in a file."""
    import time

    if not note:
        return 0
    cfg = load_sources_config(root) or {}
    tag_pattern = r"\b(?:day\s*\d+|L\d+-\d+)\b|第\s*[一二三四五六七八九十\d]+\s*[课节讲]"
    tags = {s.casefold().replace(" ", "") for s in re.findall(tag_pattern, note, re.I)}
    acknowledged = 0
    for src in cfg.get("sources", []):
        if not src.get("enabled", True) or src.get("type") != "local" or src.get("project") != project_id:
            continue
        split_mode = src.get("split_mode")
        if split_mode not in ("headings", "table_rows") or not src.get("path"):
            continue
        target = _source_path(root, src["path"])
        if not target.is_file():
            continue
        if max_age_sec is not None and time.time() - target.stat().st_mtime > max_age_sec:
            continue
        name = src["name"]
        ckpt = _load_checkpoint(root, name)
        if not ckpt.get("updated"):
            continue
        seen = set(ckpt.get("seen_blocks", []))
        matches = []
        project = load(root, project_id)
        target_node = node_id or (match_node(note, project) or {}).get("id")
        for block in _split_markdown_blocks(target.read_text(encoding="utf-8-sig"), split_mode):
            bh = _block_hash(str(target), block)
            if bh in seen:
                continue
            block_tags = {s.casefold().replace(" ", "") for s in re.findall(tag_pattern, block, re.I)}
            node = match_node(block, project)
            if note.strip() in block or (tags & block_tags and node and node["id"] == target_node):
                matches.append(bh)
        if len(matches) == 1:
            # Leave the file timestamp unchanged: another row may still need importing.
            _save_checkpoint(root, name, {**ckpt, "seen_blocks": sorted(seen | set(matches))})
            acknowledged += 1
    return acknowledged


def _log_message(obj, key):
    """Only visible text, never tool output, reasoning or temporary progress."""
    if not isinstance(obj, dict):
        return None
    payload = obj.get("payload") or obj.get("message") or obj
    if not isinstance(payload, dict):
        return None
    role = str(payload.get("role") or obj.get("role") or "").lower()
    if role not in ("user", "assistant"):
        return None
    if payload.get("type") not in (None, "user", "assistant", "message", "text"):
        return None
    if payload.get("phase") not in (None, "final_answer", "final"):
        return None
    content = payload.get("content") or payload.get("text")
    if isinstance(content, list):
        content = "\n".join(
            part if isinstance(part, str) else part["text"]
            for part in content if isinstance(part, str) or (
                isinstance(part, dict) and part.get("type") in ("input_text", "output_text", "text")
                and isinstance(part.get("text"), str)
            )
        )
    if not isinstance(content, str) or not content.strip():
        return None
    return dict(id=str(obj.get("id") or obj.get("uuid") or payload.get("id") or key), role=role,
                timestamp=str(obj.get("timestamp") or obj.get("created_at") or ""), text=content.strip())


def _position(file, offset):
    """Identify a byte boundary even after the log was truncated or replaced."""
    file.seek(max(0, offset - 128))
    tail = file.read(min(offset, 128))
    return [offset, hashlib.sha256(tail).hexdigest()[:24]]


def _read_jsonl_messages(path, position=None, *, baseline=False, cutoff=0):
    """Read only appended records. Save the byte boundary after a complete message."""
    if path.suffix == ".zst":
        import io
        zstd = shutil.which("zstd")
        if not zstd:
            raise ValueError("无法读取压缩日志，请改用未压缩的 JSONL 文件")
        result = subprocess.run([zstd, "-dc", str(path)], capture_output=True, check=True, timeout=15)
        stream = io.BytesIO(result.stdout)
    else:
        stream = path.open("rb")
    messages = []
    with stream:
        size = stream.seek(0, os.SEEK_END)
        if baseline:
            return [], _position(stream, size)
        start = 0
        if position and position[0] <= size and _position(stream, position[0]) == position:
            start = position[0]
            cutoff = 0
        stream.seek(start)
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                item = json.loads(line.decode("utf-8-sig"))
            except (UnicodeError, ValueError) as exc:
                if not line.endswith(b"\n"):
                    break  # A writer has not finished the last line yet.
                raise ValueError(f"日志在字节 {offset} 处格式异常，保留原读取位置") from exc
            msg = _log_message(item, f"{path.name}:{offset}")
            if not msg:
                continue
            # Old v2 checkpoints only stored a file mtime. Do not replay their history.
            if cutoff:
                try:
                    if datetime.fromisoformat(msg["timestamp"]).timestamp() <= cutoff:
                        continue
                except (ValueError, OverflowError):
                    continue
            messages.append(msg)
        return messages, _position(stream, offset)


def _split_markdown_blocks(raw_text, split_mode="default"):
    """Split a Markdown study log into incremental units by default markers, ## headings, or table rows."""
    if split_mode == "headings":
        parts = re.split(r"(?m)(?=^##\s+)", raw_text or "")
        return [p.strip() for p in parts if p.strip().startswith("## ")]
    if split_mode == "table_rows":
        rows = []
        in_table = False
        for line in (raw_text or "").splitlines():
            s = line.strip()
            if s.startswith("|") and s.endswith("|"):
                cells = [c.strip() for c in s.strip("|").split("|")]
                if all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells):
                    in_table = True
                    continue
                if in_table and any(cells):
                    rows.append(" | ".join(c for c in cells if c))
            else:
                in_table = False
        return rows
    return [b.strip() for b in re.split(r"(?m)(?=^【学习小结】)|(?:\r?\n-{3,}\r?\n)", raw_text or "") if b.strip()]


def _block_hash(file_key, block_text):
    norm = re.sub(r"\s+", " ", (block_text or "").strip())
    return hashlib.sha256(f"{file_key}|{norm}".encode("utf-8")).hexdigest()[:24]


def _source_path(root, raw):
    path = Path(os.path.expandvars(raw)).expanduser()
    return (path if path.is_absolute() else Path(root) / path).resolve()


def _message_list(obj):
    rows = obj.get("messages") if isinstance(obj, dict) else obj
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        raise ValueError("对话文件应包含消息数组，保留上次读取位置")
    return rows


def _scan_local_source(root, src, all_projects, ckpt, reserved=()):
    """Read appended log lines or previously unseen note blocks, once per source."""
    if not src.get("path"):
        raise ValueError("本地来源缺少 path 配置")
    folder = _source_path(root, src["path"])
    if not folder.exists():
        return [], ckpt, "等待本地文件或目录"
    patterns = src.get("glob") or ["*.md", "*.txt", "*.jsonl", "*.json"]
    if isinstance(patterns, str):
        patterns = [patterns]
    limit = max(1, int(src.get("max_files", 50)))
    seen = dict(ckpt.get("seen_files", {}))
    blocks = set(ckpt.get("seen_blocks") or [])
    positions = dict(ckpt.get("positions", {}))
    split_mode = src.get("split_mode", "default")
    if folder.is_file():
        files = [folder]
    else:
        glob = folder.rglob if src.get("recursive", True) else folder.glob
        files = {f for pat in patterns for f in glob(pat)
                 if f.is_file() and f.resolve().is_relative_to(folder) and f.resolve() not in reserved}
        files = sorted(files, key=lambda f: (f.stat().st_mtime, str(f)))
    baseline = bool(src.get("start_from_now") and not ckpt.get("updated"))
    if baseline:
        files = files[-limit:]
    else:
        # Apply the file limit to changes, so busy files cannot starve the queue.
        files = [f for f in files if (str(f) not in seen or f.stat().st_mtime != seen[str(f)]
                 or (str(f) in positions and f.suffix == ".jsonl" and f.stat().st_size != positions[str(f)][0]))][:limit]

    mode = src.get("mode", "smart")
    platform = src.get("platform", "local")
    explicit_proj = src.get("project")
    keywords = [k.casefold() for k in (src.get("include_keywords") or []) if isinstance(k, str) and k.strip()]
    since = ckpt.get("since") or (ckpt.get("updated") if src.get("start_from_now") else "")
    if baseline:
        since = datetime.now().astimezone().isoformat()
    candidates = []
    for f in files:
        key = str(f)
        modified = f.stat().st_mtime
        previous = seen.get(key)
        if previous is None and since and modified < datetime.fromisoformat(since).timestamp() and not baseline:
            seen[key] = modified
            continue
        if f.suffix in (".jsonl", ".zst"):
            cutoff = previous or 0
            messages, positions[key] = _read_jsonl_messages(
                f, positions.get(key), baseline=baseline, cutoff=cutoff if src.get("start_from_now") else 0)
        elif f.suffix == ".json":
            messages = []
            for message in _message_list(read(f)):
                bh = _block_hash(key, json.dumps(message, ensure_ascii=False, sort_keys=True))
                if bh not in blocks:
                    messages.append(message)
                    blocks.add(bh)
        else:
            raw = f.read_text(encoding="utf-8-sig")
            for block in _split_markdown_blocks(raw, split_mode):
                bh = _block_hash(key, block)
                if bh in blocks:
                    continue
                blocks.add(bh)
                if baseline or (keywords and not any(k in block.casefold() for k in keywords)):
                    continue
                record = extract_record(
                    block, all_projects, explicit_project=explicit_proj, mode=mode, platform=platform,
                    capture_mode="nightly_sync", external_id=f"note:{bh}",
                    allow_code_paths=split_mode in ("headings", "table_rows") and bool(explicit_proj),
                )
                if record:
                    record.update(raw_text=block, external_id=record["source_id"])
                    candidates.append(record)
            seen[key] = modified
            continue
        if not baseline:
            if keywords:
                messages = [m for m in messages if any(k in str(m.get("text") or m.get("content") or "").casefold()
                                                       for k in keywords)]
            candidates.extend(extract_from_messages(
                messages, all_projects, explicit_project=explicit_proj, mode=mode,
                platform=platform, capture_mode="nightly_sync",
            ))
        seen[key] = modified

    new_ckpt = {**ckpt, "last_mtime": max(seen.values(), default=0.0), "seen_files": seen,
                "positions": positions, "seen_blocks": sorted(blocks), "since": since or ""}
    action = "已初始化增量起点" if baseline else "已检查变动"
    return candidates, new_ckpt, f"{action} {len(files)} 个文件"


def _web_window(data, cursor, *, fetch=None, strict=True, limit=100):
    """Start with the newest window. Each older page repeats the join message."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("max_pages 需为 1 到 1000 的整数")
    if isinstance(data, dict) and data.get("complete") is False:
        raise ValueError("导出尚未完成")
    pages = data["pages"] if isinstance(data, dict) and "pages" in data else [data]
    if not isinstance(pages, list) or not pages:
        raise ValueError("缺少消息分页")
    pages = list(pages)
    chunks, seen = [], {}
    for index in range(limit):
        page = pages[index]
        rows = _message_list(page)
        more = isinstance(page, dict) and page.get("has_more", False)
        if not isinstance(more, bool):
            raise ValueError("has_more 应为布尔值")
        if isinstance(page, dict) and page.get("complete") is False:
            raise ValueError("消息未加载完整")
        ids = []
        for row in rows:
            mid = row.get("id", row.get("message_id"))
            if type(mid) not in (str, int) or not str(mid).strip():
                raise ValueError("网页消息缺少稳定 ID")
            ids.append(str(mid))
        if len(set(ids)) != len(ids):
            raise ValueError("同页存在重复消息 ID")
        if index:
            # Find the previous left boundary; only a matching suffix may overlap.
            if boundary not in ids:
                raise ValueError("分页缺少重叠消息，请补齐中间页")
            split = ids.index(boundary)
            if not split or ids[split:] != previous[:len(ids)-split]:
                raise ValueError("分页顺序异常或没有前进")
            for mid, msg in zip(ids[split:], rows[split:]):
                if seen[mid] != msg:
                    raise ValueError("跨页消息发生变化，请重新导出")
            previous = ids
            rows, ids = rows[:split], ids[:split]
        else:
            previous = ids
        if any(mid in seen for mid in ids):
            raise ValueError("消息分支或顺序冲突")
        seen.update(zip(ids, rows))
        found = cursor in ids
        chunks.append(rows[ids.index(cursor)+1:] if found else rows)
        if found:
            break
        if not ids and (more or len(pages) > 1):
            raise ValueError("分页内容为空，无法确认衔接")
        if ids:
            boundary = ids[0]
        if index + 1 < len(pages):
            continue
        if not more:
            if cursor and strict:
                raise ValueError("未找到上次游标，请提供包含该消息的连续分页或完整导出")
            break
        if not fetch or index + 1 >= limit:
            raise ValueError("仍有更早消息，需补齐分页或提高 max_pages")
        pages.append(fetch(boundary))
    else:
        raise ValueError("超过 max_pages，保留原游标")
    return [row for chunk in reversed(chunks) for row in chunk]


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
    fetch_page = None

    if bridge == "inbox_file":
        path_str = src.get("inbox_file")
        if not path_str:
            raise ValueError("网页来源缺少 inbox_file")
        p = _source_path(root, path_str)
        if not p.is_file():
            return [], ckpt, f"待导入文件尚未生成：{p.name}"
        data = read(p)
    elif bridge == "command":
        cmd = src.get("command")
        if not isinstance(cmd, list) or not cmd:
            raise ValueError("command 桥接需要参数列表")
        def fetch_page(before):
            env = dict(os.environ, LJ_SYNC_AFTER=str(cursor), LJ_SYNC_THREAD=str(src.get("thread", "")),
                       LJ_SYNC_BEFORE=before)
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=30, env=env)
            if proc.returncode != 0:
                raise RuntimeError("只读桥接执行失败，请在本机检查桥接日志")
            return json.loads(proc.stdout)

        data = fetch_page("")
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

    # Legacy command bridges return only the delta after LJ_SYNC_AFTER.
    paged = isinstance(data, dict) and ("has_more" in data or "pages" in data)
    strict = paged or src.get("strict_cursor", bridge == "inbox_file")
    msgs = _web_window(data, str(cursor), fetch=fetch_page, strict=strict, limit=src.get("max_pages", 100))
    for msg in msgs:
        if msg.get("role") not in ("user", "assistant", "tool", "system", "developer"):
            raise ValueError("网页消息缺少可识别的角色，保留原位置")
        if msg["role"] in ("user", "assistant"):
            text = msg.get("text") or msg.get("content")
            if not isinstance(text, str) or not text.strip() or msg.get("complete") is False:
                raise ValueError("消息正文未加载完整，请核实后重试")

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
        new_cursor = str(msgs[-1].get("id", msgs[-1].get("message_id")))
    return candidates, {**ckpt, "cursor": new_cursor}, f"检查 {len(msgs)} 条新增消息"


def load_sources_config(root):
    cfg_path = Path(root) / "sync" / "sources.json"
    if not cfg_path.is_file():
        return None
    data = read(cfg_path)
    if (not isinstance(data, dict) or not isinstance(data.get("sources"), list)
            or not all(isinstance(s, dict) and isinstance(s.get("name"), str) for s in data["sources"])):
        raise ValueError("sync/sources.json 格式无效，需要包含 sources 数组")
    return data


def _default_config(root):
    inbox_dir = Path(root) / "sync" / "inbox"
    return {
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


def init_default_config(root):
    cfg_path = Path(root) / "sync" / "sources.json"
    (cfg_path.parent / "inbox").mkdir(parents=True, exist_ok=True)
    if cfg_path.exists():
        return cfg_path
    atomic(cfg_path, encode(_default_config(root)), replace=False)
    return cfg_path


def run_sync(root, source_filter=None, dry_run=False):
    """Scan the configured sources. Never move a cursor past a failed import."""
    from views import dashboard

    root = Path(root).resolve()
    cfg = load_sources_config(root)
    if cfg is None:
        if dry_run:
            cfg = _default_config(root)
        else:
            init_default_config(root)
            cfg = load_sources_config(root)

    # A file bound to a web project must not also run through the generic inbox.
    reserved = {_source_path(root, s["inbox_file"]) for s in cfg["sources"]
                if s.get("type") == "web" and s.get("inbox_file")}
    active = [s for s in cfg["sources"] if s.get("enabled", True)]
    paths = [_checkpoint_path(root, s.get("name", "")) for s in active]
    if any(not s.get("name") for s in active) or len(set(paths)) != len(paths):
        raise ValueError("同步来源名称为空或重名，请为每个来源指定唯一名称")
    if source_filter and not any(s["name"] == source_filter for s in active):
        raise ValueError("没有找到该名称的已启用来源")
    by_id = {p["id"]: p for p in projects(root)}
    reports = []
    batch = set()
    pending = []
    for src in active:
        name = src["name"]
        if source_filter and name != source_filter:
            continue
        result = dict(name=name, type=src.get("type"), platform=src.get("platform", ""),
                      status="ok", added=0, skipped=0, errors_added=0, detail="")
        reports.append(result)
        try:
            if src.get("mode", "smart") not in {"smart", "marked"}:
                raise ValueError("未知识别方式，需选择 smart 或 marked")
            if src.get("project") and src["project"] not in by_id:
                raise ValueError("找不到来源绑定的项目，未移动读取位置")
            ckpt = _load_checkpoint(root, name)
            all_projects = list(by_id.values())
            if src.get("type") == "local":
                candidates, new_ckpt, detail = _scan_local_source(root, src, all_projects, ckpt, reserved)
            elif src.get("type") == "web":
                if dry_run and src.get("bridge_type") in {"command", "cdp_check"}:
                    result.update(status="waiting", detail="试运行不启动外部桥接")
                    continue
                candidates, new_ckpt, detail = _scan_web_source(root, src, all_projects, ckpt)
            else:
                raise ValueError(f"未知来源类型：{src.get('type')}")
            result["detail"] = detail
            if new_ckpt is ckpt:
                # A missing file or a connectivity check is not a completed read.
                result["status"] = "waiting"
                continue

            # Sources may export messages newest-first.
            for rec in sorted(candidates, key=lambda item: item["date"]):
                pid = rec["project_id"]
                proj = by_id[pid]
                raw = rec.get("raw_text") or rec["note"]
                key = content_hash(pid, raw)
                sid = rec.get("source_id")
                if key in batch or (pid, sid) in batch or is_duplicate(
                    root, proj, raw, external_id=rec.get("external_id"), source_id=sid
                ):
                    result["skipped"] += 1
                    continue
                if proj["paused"]:
                    raise ValueError("学习项目已暂停，恢复后可从原位置继续")
                if not dry_run:
                    updated = append(root, pid, rec["kind"], rec["note"], day=rec["date"],
                                     source_id=sid, **rec["fields"])
                    by_id[pid] = updated
                result["added"] += 1
                result["errors_added"] += rec.get("errors_count", 0)
                batch.update((key, (pid, sid)))
                if not dry_run:
                    remember_fingerprint(root, pid, raw, external_id=rec.get("external_id"),
                                         seq=len(updated["history"]))
            pending.append((result, new_ckpt))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, TypeError, KeyError) as exc:
            # Already appended records stay visible and idempotent when the source retries.
            result.update(status="deferred", detail=str(exc))

    def summarize():
        failed = sum(r["status"] == "deferred" for r in reports)
        waiting = sum(r["status"] == "waiting" for r in reports)
        status = "partial" if failed else "waiting" if waiting else "ok"
        if failed and failed == len(reports):
            status = "deferred"
        counts = {k: sum(r[k] for r in reports) for k in ("added", "skipped", "errors_added")}
        message = f"新增 {counts['added']} 条记录、{counts['errors_added']} 个易错点，跳过 {counts['skipped']} 条"
        if waiting or failed:
            message += f"，等待 {waiting} 个来源，未完成 {failed} 个来源"
        return dict(status=status, **counts, message=message, sources=reports)

    if dry_run:
        return dict(**summarize(), dry_run=True)

    record_sync_status(root, mode="nightly_sync", **summarize())
    try:
        # One complete snapshot per run. A failed refresh must never advance any cursor.
        dashboard(root, projects(root))
    except (OSError, ValueError) as exc:
        if not pending:
            raise
        for result, _ in pending:
            result.update(status="deferred", detail=f"仪表盘未刷新，保留读取位置：{exc}")
        record_sync_status(root, mode="nightly_sync", **summarize())
    else:
        checkpoint_error = False
        for result, checkpoint in pending:
            try:
                _save_checkpoint(root, result["name"], checkpoint)
            except (OSError, ValueError) as exc:
                checkpoint_error = True
                result.update(status="deferred", detail=f"无法保存读取位置：{exc}")
        if checkpoint_error:
            record_sync_status(root, mode="nightly_sync", **summarize())
            dashboard(root, projects(root))
    return dict(**summarize(), dry_run=False)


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
    print(f"{prefix}同步结果（{res['status']}）：{res['message']}")
    for s in res["sources"]:
        print(f"  - {s['name']} [{s['status']}]：新增 {s['added']}，跳过 {s['skipped']} · {s['detail']}")
    if res["status"] in {"deferred", "partial"}:
        sys.exit(1)


if __name__ == "__main__":
    for ch in (sys.stdout, sys.stderr):
        ch.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"同步未完成：{exc}")
