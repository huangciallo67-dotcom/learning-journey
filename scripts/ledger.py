"""Validated plans and append-only, per-project event streams."""
import hashlib
import json
import os
import re
import tempfile
from datetime import date, datetime
from pathlib import Path

STATES = dict(not_started="未开始", learning="学习中", practiced="已练习",
              mastered="已掌握", needs_review="需要复习")
ACTIONS = dict(create="建项", replan="重排路线", goal="调整目标", pause="暂停", resume="恢复",
               read="阅读", practice="练习", claim="自评", review="标记复习", quiz="测验",
               verify="独立验证", checkpoint="续学存档", finish="学完知识点", progress="课程进度")
ASSESS = {"quiz", "verify"}
ADMIN = {"create", "replan", "goal", "pause", "resume", "checkpoint", "progress"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def ident(value):
    check(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,62}", value)
          and not re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", value), "ID 无效或为保留名称")
    return value


def required(obj, *keys):
    check(isinstance(obj, dict), "记录必须是对象")
    for key in keys:
        check(isinstance(obj.get(key), str) and obj[key].strip(), f"缺少非空文本 {key}")


def validate(plan):
    required(plan, "name", "goal", "id")
    ident(plan["id"])
    check(set(plan) - {"course"} == {"id", "name", "goal", "nodes"}, "计划字段应为 id、name、goal、nodes，可选 course")
    if "course" in plan:
        course = plan["course"]
        required(course, "basis", "scope")
        check(set(course) == {"basis", "scope", "confirmed"} and type(course["confirmed"]) is bool,
              "course 需要 basis、scope 和布尔值 confirmed")
    nodes = plan["nodes"]
    check(isinstance(nodes, list) and nodes, "计划至少包含一个知识点")
    known, stages = set(), []
    for n in nodes:
        required(n, "id", "title", "stage", "module", "task")
        check(set(n) == {"id", "title", "stage", "module", "task", "requires"}, "知识点字段不完整或多余")
        key, deps = ident(n["id"]), n["requires"]
        check(key not in known, f"重复知识点 {key}")
        check(isinstance(deps, list) and all(isinstance(x, str) and x in known for x in deps)
              and len(deps) == len(set(deps)), f"{key} 的前置须在它之前列出且不能重复或成环")
        if not stages or stages[-1] != n["stage"]:
            check(n["stage"] not in stages, "同阶段请连续排列")
            stages.append(n["stage"])
        known.add(key)


def coverage(states, by, unit):
    groups = {}
    for n in states.values():
        groups.setdefault(n[by], []).append(n)
    done = sum(all(n["studied"] for n in group) for group in groups.values())
    return dict(by=by, unit=unit, done=done, total=len(groups), percent=done * 100 // len(groups))


def replay(events):
    """Recompute all derived fields. Never trust a stored completion percentage."""
    check(events, "空项目")
    states, history, paused, last = {}, [], False, None
    seen_sources = set()
    by, unit, current = "id", "个知识点", None
    plan = None
    for seq, e in enumerate(events, 1):
        required(e, "kind", "date", "note", "recorded")
        datetime.fromisoformat(e["recorded"])
        kind = e["kind"]
        check(e.get("seq") == seq and e.get("version") == 1 and kind in ACTIONS, "记录编号、操作或版本异常")
        check((kind == "create") == (seq == 1), "必须先建项，创建不能重复")
        allowed = {"version", "seq", "date", "recorded", "kind", "note"}
        if kind in {"create", "replan"}:
            allowed.add("plan")
        elif kind == "progress":
            allowed.update(("completed", "by", "unit", "current"))
        elif kind not in ADMIN:
            allowed.add("node")
            if kind in ASSESS:
                allowed.update(("score", "task_id"))
        if "source_digest" in e:
            required(e, "source_digest")
            digest = e["source_digest"]
            check(re.fullmatch("[0-9a-f]{64}", digest) and digest not in seen_sources,
                  "来源标识无效或重复")
            seen_sources.add(digest)
            allowed.add("source_digest")
        check(set(e) == allowed, "记录字段与操作类型不符")
        day = date.fromisoformat(e["date"])
        check(day <= date.today() and day.isoformat() == e["date"] and (seq == 1 or e["date"] >= events[seq-2]["date"]),
              "日期须按顺序记录，补记请在备注注明原日期")
        if kind in {"create", "replan"}:
            new = e.get("plan")
            validate(new)
            check(not plan or new["id"] == plan["id"], "不能改变项目 ID")
            previous = states
            states = {}
            for item in new["nodes"]:
                key = item["id"]
                old = previous.get(key)
                if old:
                    check(old["title"] == item["title"], f"{key} 已用于其他内容，换用新 ID")
                state = dict(status="not_started", passes=[], weak="", score=None, last=None, studied=False)
                if old and old["requires"] == item["requires"]:
                    state.update(old)
                elif old and old["status"] != "not_started":
                    state.update(status="needs_review", weak="前置变更，需重新验证", studied=old["studied"])
                states[key] = {**state, **item}
            plan = new
            current = None
        elif kind == "progress":
            check(not paused, "项目暂停中")
            required(e, "by", "unit")
            by, unit, current = e["by"], e["unit"], e["current"]
            check(by in {"stage", "id"} and len(unit) <= 12, "无效进度单位")
            groups = list(dict.fromkeys(n[by] for n in states.values()))
            count = e["completed"]
            check(type(count) is int and 0 <= count <= len(groups), "完成数超出计划")
            check(current is None or (count < len(groups) and current == groups[count]),
                  "当前学习位置须为已学完范围之后的第一项")
            completed = set(groups[:count])
            for n in states.values():
                if n[by] in completed:
                    n["studied"] = True
                    if n["status"] == "not_started":
                        n["status"] = "learning"
            last = e["date"]
        elif kind == "goal":
            plan = {**plan, "goal": e["note"]}
        elif kind in {"pause", "resume"}:
            check(paused == (kind == "resume"), "项目已经处于该状态")
            paused = not paused
        elif kind != "checkpoint":
            required(e, "node")
            check(e["node"] in states, "未知知识点")
            check(not paused, "项目暂停中，可自行选择何时恢复")
            n = states[e["node"]]
            last = n["last"] = e["date"]
            if kind in ASSESS:
                score = e.get("score")
                required(e, "task_id")
                check(type(score) in (int, float) and 0 <= score <= 100, "测验分数须为 0 到 100")
                n["score"] = score
                if score < 80:
                    n.update(status="needs_review", passes=[], weak=e["note"])
                elif not n["blocked"]:
                    task = e["task_id"].strip().casefold()
                    if task not in n["passes"]:
                        n["passes"].append(task)
                    if len(n["passes"]) >= 2:
                        n.update(status="mastered", weak="")
                    elif n["status"] != "needs_review":
                        n["status"] = "practiced"
                elif n["status"] != "needs_review":
                    n["status"] = "practiced"
            elif kind == "finish":
                n["studied"] = True
                if n["status"] == "not_started":
                    n["status"] = "learning"
            elif kind == "review":
                n.update(status="needs_review", weak=e["note"], passes=[])
            elif kind == "practice" and n["status"] in ("not_started", "learning"):
                n["status"] = "practiced"
            elif kind in ("read", "claim") and n["status"] == "not_started":
                n["status"] = "learning"
        for n in states.values():
            if n["status"] == "mastered":
                n["studied"] = True
            n["blocked"] = [states[x]["title"] for x in n["requires"] if states[x]["status"] != "mastered"]
            if n["blocked"] and n["passes"]:
                n.update(status="needs_review", passes=[], weak="前置尚未通过，需再验证")
        event = {k: v for k, v in e.items() if k != "plan"}
        event["label"] = ACTIONS[kind]
        if kind not in ADMIN:
            event.update(title=states[e["node"]]["title"],
                         blocked=states[e["node"]]["blocked"])
        event.update(done=sum(x["status"] == "mastered" for x in states.values()), total=len(states))
        event["learning"] = coverage(states, by, unit)
        event["learning"]["provisional"] = plan.get("course", {}).get("confirmed") is False
        if current and all(n["studied"] for n in states.values() if n[by] == current):
            current = None
        history.append(event)

    nodes = list(states.values())
    done, total = history[-1]["done"], len(nodes)
    available = [n for n in nodes if n["status"] != "mastered" and not n["blocked"]]
    focus = min(available, key=lambda n: (n["status"] != "needs_review", n["studied"]), default=None)
    if current:
        focus = next((n for n in nodes if n[by] == current and not n["studied"]), focus)
    if paused:
        task = "已暂停，准备好时再恢复。"
    elif not focus:
        task = "当前路线已掌握，可自选一道综合迁移题。"
    else:
        task = focus["task"]
        if focus["blocked"]:
            task += " 前置待验证：" + "、".join(focus["blocked"]) + "。"
        elif focus["status"] == "needs_review":
            task = "复测 · " + task
        elif focus["passes"]:
            task = "换一道题独立验证 · " + task
    return {**plan, "nodes": nodes, "paused": paused, "last": last,
            "stage": focus["stage"] if focus else "已完成", "focus": focus and focus["id"],
            "learning": history[-1]["learning"], "current": current,
            "assessed": sum(n["score"] is not None for n in nodes),
            "next": task, "done": done, "total": total, "percent": done * 100 // total,
            "weak": [n["id"] for n in nodes if n["weak"]], "history": history}


def atomic(path, text, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".lj-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if path.exists() and not replace:
            raise FileExistsError(f"拒绝覆盖 {path}")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def stream(root, pid):
    folder = root / "projects" / ident(pid)
    files = sorted(folder.glob("*.json"))
    check(files, f"找不到项目或日志为空：{pid}")
    events = []
    for i, path in enumerate(files, 1):
        check(path.name == f"{i:08}.json", f"日志不连续：{path}")
        events.append(read(path))
    return events


def load(root, pid):
    data = replay(stream(root, pid))
    check(data["id"] == pid, "项目目录与计划不符")
    return data


def projects(root):
    return [load(root, d.name) for d in sorted((root / "projects").glob("*")) if d.is_dir()]


def append(root, pid, kind, note, day=None, source_id=None, **fields):
    folder = root / "projects" / ident(pid)
    folder.parent.mkdir(parents=True, exist_ok=True)
    lock = folder.with_suffix(".lock")
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError(f"写入锁存在，请先核实是否还有进程在写：{lock}") from None
    try:
        if kind == "create":
            check(not folder.exists(), "同名项目已存在")
            old = []
        else:
            old = stream(root, pid)
        if source_id is not None:
            check(isinstance(source_id, str) and 0 < len(source_id.strip()) <= 256, "来源 ID 无效")
            digest = hashlib.sha256(source_id.strip().encode("utf-8")).hexdigest()
            if any(e.get("source_digest") == digest for e in old):
                raise ValueError("该来源已登记，未重复写入，请核对历史")
            fields["source_digest"] = digest
        day = day or date.today().isoformat()
        check(date.fromisoformat(day) <= date.today(), "不能预填未来表现")
        event = dict(version=1, seq=len(old)+1, date=day, kind=kind, note=note,
                     recorded=datetime.now().astimezone().isoformat(timespec="seconds"), **fields)
        data = replay(old + [event])
        check(data["id"] == pid, "计划 ID 不匹配")
        atomic(folder / f"{event['seq']:08}.json", encode(event))
        return data
    finally:
        lock.rmdir()
