"""Validated plans, three-level knowledge trees, error patterns, and append-only event streams."""
import hashlib
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

STATES = dict(
    not_started="未开始",
    learning="学习中",
    practiced="已练习",
    mastered="已掌握",
    needs_review="需要复习",
)
STUDY_STATES = dict(
    not_started="未开始",
    in_progress="学习中",
    completed="已学完",
)
MASTERY_STATES = dict(
    unassessed="待测",
    weak="薄弱",
    needs_review="需复习",
    mastered="已掌握",
)
ERROR_CATEGORIES = (
    "概念混淆",
    "符号/计算粗心",
    "参数/边界分类遗漏",
    "步骤跳步/格式不规范",
    "前置知识断层",
    "看懂不会独立写",
)
ERROR_STATUSES = dict(
    active="活跃易错",
    improving="改善中",
    resolved="已复测脱敏",
)
CAPTURE_MODES = dict(
    auto_agent="学完自动存档",
    nightly_sync="每晚定时同步",
    clipboard="剪贴板导入",
    manual="手动记录",
)
PLATFORMS = dict(
    chatgpt="ChatGPT",
    codex="Codex",
    antigravity="Antigravity",
    gemini="Gemini",
    claude="Claude Code",
    cursor="Cursor",
    windsurf="Windsurf",
    deepseek="DeepSeek",
    kimi="Kimi",
    doubao="豆包",
    clipboard="剪贴板",
    local="本地记录",
    manual="手动",
)
ACTIONS = dict(
    create="建项",
    replan="重排路线",
    goal="调整目标",
    pause="暂停",
    resume="恢复",
    read="阅读",
    practice="练习",
    claim="自评",
    review="标记复习",
    quiz="测验",
    verify="独立验证",
    checkpoint="续学存档",
    finish="学完知识点",
    progress="课程进度",
    error="记录易错点",
    error_update="更新易错点状态",
)
ASSESS = {"quiz", "verify"}
ADMIN = {"create", "replan", "goal", "pause", "resume", "checkpoint", "progress"}
NODE_OPTIONAL_ACTIONS = ADMIN | {"error_update"}

_CATEGORY_HINTS = (
    ("参数/边界分类遗漏", ("参数", "特殊值", "分类", "边界", "分母为零", "临界", "讨论", "漏情况", "空列表", "阈值")),
    ("步骤跳步/格式不规范", ("步骤", "格式", "跳步", "下标", "消元过程", "证明", "逐行输出", "写法", "规范", "过程")),
    ("符号/计算粗心", ("符号", "正负", "粗心", "算错", "计算错", "交换", "方向", "负号", "转置", "位置")),
    ("看懂不会独立写", ("独立写", "独立完成", "提示", "辅助", "看懂", "不会写", "照着", "脱离提示")),
    ("前置知识断层", ("前置", "基础不牢", "断层", "回顾", "未通过前置")),
    ("概念混淆", ("混淆", "概念", "定义", "大小写", "引号", "变量", "字符串", "性质", "区别")),
)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def ident(value):
    check(
        isinstance(value, str)
        and re.fullmatch(r"[a-z][a-z0-9_-]{0,62}", value)
        and not re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", value),
        "ID 无效或为保留名称",
    )
    return value


def required(obj, *keys):
    check(isinstance(obj, dict), "记录必须是对象")
    for key in keys:
        check(isinstance(obj.get(key), str) and obj[key].strip(), f"缺少非空文本 {key}")


def classify_error_category(text):
    """Best-effort deterministic classifier into the 6 standard error categories."""
    sample = (text or "").strip()
    if not sample:
        return "概念混淆"
    best_cat, best_hits = "概念混淆", 0
    for cat, keywords in _CATEGORY_HINTS:
        hits = sum(1 for kw in keywords if kw in sample)
        if hits > best_hits:
            best_cat, best_hits = cat, hits
    return best_cat


def stable_error_id(node_id, category, symptom):
    norm = re.sub(r"\s+", " ", f"{node_id}|{category.strip()}|{symptom.strip().casefold()}")
    return "ep-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:10]


def validate_formula_item(item):
    check(isinstance(item, dict), "公式条目必须是对象")
    allowed = {"name", "latex", "readable", "usage"}
    check(set(item) <= allowed, "公式字段仅支持 name、latex、readable、usage")
    required(item, "name", "latex")
    check(len(item["name"].strip()) <= 80, "公式名称过长")
    check(len(item["latex"].strip()) <= 500, "公式源码过长")
    readable = item.get("readable", "")
    usage = item.get("usage", "")
    check(isinstance(readable, str) and len(readable) <= 300, "readable 须为不超过 300 字的字符串")
    check(isinstance(usage, str) and len(usage) <= 300, "usage 须为不超过 300 字的字符串")
    return dict(
        name=item["name"].strip(),
        latex=item["latex"].strip(),
        readable=readable.strip(),
        usage=usage.strip(),
    )


def validate_content_outline(outline):
    check(isinstance(outline, dict), "content_outline 必须是对象")
    allowed = {"definitions", "theorems", "steps", "exam_types", "formulas"}
    check(set(outline) <= allowed, "content_outline 包含不支持的字段")
    clean = {}
    for key in ("definitions", "theorems", "steps", "exam_types"):
        if key in outline:
            val = outline[key]
            check(
                isinstance(val, list) and all(isinstance(x, str) and x.strip() and len(x) <= 300 for x in val),
                f"content_outline.{key} 须为非空字符串数组",
            )
            clean[key] = [x.strip() for x in val]
        else:
            clean[key] = []
    if "formulas" in outline:
        f_list = outline["formulas"]
        check(isinstance(f_list, list), "content_outline.formulas 必须是数组")
        clean["formulas"] = [validate_formula_item(f) for f in f_list]
    else:
        clean["formulas"] = []
    return clean


def _normalize_latex_key(latex):
    return re.sub(r"\s+", "", (latex or "").strip())


def _merge_formulas(existing, incoming):
    out = [dict(f) for f in (existing or [])]
    seen = {_normalize_latex_key(f["latex"]) for f in out}
    for raw in incoming or []:
        f = validate_formula_item(raw)
        key = _normalize_latex_key(f["latex"])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def validate_error_item(item, default_node=None, known_nodes=None):
    check(isinstance(item, dict), "易错点条目必须是对象")
    allowed = {
        "id", "node", "category", "symptom", "tip", "status",
        "trigger_case", "wrong_example", "correct_approach", "formula_latex",
    }
    check(set(item) <= allowed, "易错点字段包含不支持的键")
    node_id = item.get("node") or default_node
    check(isinstance(node_id, str) and node_id.strip(), "易错点缺少所属知识点 node")
    if known_nodes is not None:
        check(node_id in known_nodes, f"易错点指向未知知识点：{node_id}")
    required(item, "category", "symptom")
    check(len(item["category"].strip()) <= 32, "错因类别过长")
    check(len(item["symptom"].strip()) <= 300, "具体踩坑表现过长")
    tip = item.get("tip", "")
    check(isinstance(tip, str) and len(tip) <= 300, "避坑口诀必须是字符串且不超过 300 字")
    trigger_case = item.get("trigger_case", "")
    wrong_example = item.get("wrong_example", "")
    correct_approach = item.get("correct_approach", "")
    formula_latex = item.get("formula_latex", "")
    check(isinstance(trigger_case, str) and len(trigger_case) <= 240, "trigger_case 过长或类型错误")
    check(isinstance(wrong_example, str) and len(wrong_example) <= 400, "wrong_example 过长或类型错误")
    check(isinstance(correct_approach, str) and len(correct_approach) <= 400, "correct_approach 过长或类型错误")
    check(isinstance(formula_latex, str) and len(formula_latex) <= 500, "formula_latex 过长或类型错误")
    status = item.get("status", "active")
    check(status in ERROR_STATUSES, f"无效的易错点状态：{status}")
    eid = item.get("id")
    if eid is not None:
        ident(eid)
    else:
        eid = stable_error_id(node_id, item["category"], item["symptom"])
    return dict(
        id=eid,
        node=node_id,
        category=item["category"].strip(),
        symptom=item["symptom"].strip(),
        tip=tip.strip(),
        trigger_case=trigger_case.strip(),
        wrong_example=wrong_example.strip(),
        correct_approach=correct_approach.strip(),
        formula_latex=formula_latex.strip(),
        status=status,
    )


def validate(plan):
    required(plan, "name", "goal", "id")
    ident(plan["id"])
    check(
        set(plan) - {"course", "chapters"} == {"id", "name", "goal", "nodes"},
        "计划字段应为 id、name、goal、nodes，可选 course、chapters",
    )
    if "course" in plan:
        course = plan["course"]
        required(course, "basis", "scope")
        check(
            set(course) == {"basis", "scope", "confirmed"} and type(course["confirmed"]) is bool,
            "course 需要 basis、scope 和布尔值 confirmed",
        )
    if "chapters" in plan:
        chapters = plan["chapters"]
        check(isinstance(chapters, list), "chapters 必须是数组")
        seen_titles = set()
        for ch in chapters:
            required(ch, "title")
            check(set(ch) <= {"id", "title", "summary", "order"}, "章节元数据字段不支持")
            if "id" in ch:
                ident(ch["id"])
            if "summary" in ch:
                check(isinstance(ch["summary"], str), "章节简介必须是字符串")
            if "order" in ch:
                check(type(ch["order"]) is int and ch["order"] >= 1, "章节序号须为正整数")
            check(ch["title"] not in seen_titles, f"重复章节元数据：{ch['title']}")
            seen_titles.add(ch["title"])

    nodes = plan["nodes"]
    check(isinstance(nodes, list) and nodes, "计划至少包含一个知识点")
    known, stages = set(), []
    required_keys = {"id", "title", "stage", "module", "task", "requires"}
    optional_keys = {"chapter", "summary", "review_days", "content_outline"}
    for n in nodes:
        required(n, "id", "title", "stage", "module", "task")
        keys = set(n)
        check(required_keys <= keys and keys <= (required_keys | optional_keys), "知识点字段不完整或多余")
        if "chapter" in n:
            check(isinstance(n["chapter"], str) and n["chapter"].strip(), "chapter 须为非空文本")
        if "summary" in n:
            check(isinstance(n["summary"], str) and n["summary"].strip(), "summary 须为非空文本")
        if "review_days" in n:
            check(type(n["review_days"]) is int and 1 <= n["review_days"] <= 180, "review_days 须为 1~180 的整数")
        if "content_outline" in n:
            validate_content_outline(n["content_outline"])
        key, deps = ident(n["id"]), n["requires"]
        check(key not in known, f"重复知识点 {key}")
        check(
            isinstance(deps, list)
            and all(isinstance(x, str) and x in known for x in deps)
            and len(deps) == len(set(deps)),
            f"{key} 的前置须在它之前列出且不能重复或成环",
        )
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


def _suggest_next_review(node_state, mastery_status, study_status, fallback_last):
    anchor = node_state.get("last") or fallback_last
    if not anchor:
        return None
    try:
        base = date.fromisoformat(anchor)
    except ValueError:
        return None
    custom_days = node_state.get("review_days")
    if mastery_status == "weak":
        return (base + timedelta(days=1)).isoformat()
    if mastery_status == "needs_review":
        return (base + timedelta(days=2)).isoformat()
    if mastery_status == "mastered":
        return (base + timedelta(days=custom_days or 14)).isoformat()
    if study_status == "completed":
        return (base + timedelta(days=custom_days or 2)).isoformat()
    return None


def replay(events):
    """Recompute all derived fields from the immutable event stream."""
    check(events, "空项目")
    states, history, paused, last = {}, [], False, None
    seen_sources = set()
    by, unit, current = "id", "个知识点", None
    plan = None
    error_map = {}

    def upsert_error(item, seq, event_day, event_kind, event_note):
        validated = validate_error_item(item, known_nodes=states)
        eid = validated["id"]
        node_obj = states[validated["node"]]
        ch_name = node_obj.get("chapter") or node_obj["stage"]
        if eid in error_map:
            rec = error_map[eid]
            check(rec["node"] == validated["node"], "易错点 ID 不可跨知识点复用")
            rec["repeat_count"] += 1
            rec["last_seen"] = event_day
            rec["chapter"] = ch_name
            rec["topic_title"] = node_obj["title"]
            if validated["tip"]:
                rec["tip"] = validated["tip"]
            if validated["symptom"]:
                rec["symptom"] = validated["symptom"]
            for extra_k in ("trigger_case", "wrong_example", "correct_approach", "formula_latex"):
                if validated[extra_k]:
                    rec[extra_k] = validated[extra_k]
            rec["status"] = item.get("status") or "active"
            rec["history"].append(
                dict(seq=seq, date=event_day, kind=event_kind, note=event_note, status=rec["status"])
            )
            return rec, False
        rec = dict(
            id=eid,
            node=validated["node"],
            chapter=ch_name,
            topic_title=node_obj["title"],
            category=validated["category"],
            symptom=validated["symptom"],
            tip=validated["tip"],
            trigger_case=validated["trigger_case"],
            wrong_example=validated["wrong_example"],
            correct_approach=validated["correct_approach"],
            formula_latex=validated["formula_latex"],
            status=validated["status"],
            repeat_count=1,
            first_seen=event_day,
            last_seen=event_day,
            source_seq=seq,
            inferred=False,
            history=[dict(seq=seq, date=event_day, kind=event_kind, note=event_note, status=validated["status"])],
        )
        error_map[eid] = rec
        return rec, True

    for seq, e in enumerate(events, 1):
        required(e, "kind", "date", "note", "recorded")
        datetime.fromisoformat(e["recorded"])
        kind = e["kind"]
        check(
            e.get("seq") == seq and e.get("version") in (1, 2) and kind in ACTIONS,
            "记录编号、操作或版本异常",
        )
        check((kind == "create") == (seq == 1), "必须先建项，创建不能重复")
        allowed = {"version", "seq", "date", "recorded", "kind", "note"}
        if kind in {"create", "replan"}:
            allowed.add("plan")
        elif kind == "progress":
            allowed.update(("completed", "by", "unit", "current"))
        elif kind == "error":
            for opt in (
                "node", "category", "symptom", "tip", "error_id", "status", "errors",
                "trigger_case", "wrong_example", "correct_approach", "formula_latex",
            ):
                if opt in e:
                    allowed.add(opt)
        elif kind == "error_update":
            allowed.add("error_id")
            allowed.add("status")
            for opt in ("tip", "node", "trigger_case", "wrong_example", "correct_approach", "formula_latex"):
                if opt in e:
                    allowed.add(opt)
        elif kind not in ADMIN:
            allowed.add("node")
            if kind in ASSESS:
                allowed.update(("score", "task_id"))

        if "source_digest" in e:
            required(e, "source_digest")
            digest = e["source_digest"]
            check(re.fullmatch("[0-9a-f]{64}", digest) and digest not in seen_sources, "来源标识无效或重复")
            seen_sources.add(digest)
            allowed.add("source_digest")
        if "platform" in e:
            required(e, "platform")
            check(len(e["platform"].strip()) <= 40, "平台名称过长")
            allowed.add("platform")
        if "capture_mode" in e:
            check(e["capture_mode"] in CAPTURE_MODES, "无效的存档方式 capture_mode")
            allowed.add("capture_mode")
        if "errors" in e and kind not in {"create", "replan", "pause", "resume", "goal"}:
            check(isinstance(e["errors"], list) and len(e["errors"]) > 0, "errors 必须为非空数组")
            allowed.add("errors")
        if "formulas" in e and kind not in {"create", "replan", "pause", "resume", "goal"}:
            check(isinstance(e["formulas"], list) and len(e["formulas"]) > 0, "formulas 必须为非空数组")
            allowed.add("formulas")

        check(set(e) == allowed, "记录字段与操作类型不符")
        day = date.fromisoformat(e["date"])
        check(
            day <= date.today()
            and day.isoformat() == e["date"]
            and (seq == 1 or e["date"] >= events[seq - 2]["date"]),
            "日期须按顺序记录，补记请在备注注明原日期",
        )

        event_errors_added = []
        event_errors_resolved = 0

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
                state = dict(
                    status="not_started",
                    passes=[],
                    weak="",
                    score=None,
                    last=None,
                    studied=False,
                    _touched=False,
                    _dep_invalidated=False,
                    assessments=[],
                )
                if old and old["requires"] == item["requires"]:
                    state.update(old)
                elif old and old["status"] != "not_started":
                    state.update(
                        status="needs_review",
                        weak="前置变更，需重新验证",
                        studied=old["studied"],
                        _touched=old["_touched"],
                        _dep_invalidated=True,
                        assessments=list(old.get("assessments", [])),
                    )
                states[key] = {**state, **item}
                states[key]["chapter"] = item.get("chapter") or item["stage"]
                states[key]["summary"] = item.get("summary") or item["task"]
                # Preserve auto-captured formulas across replans while upgrading outline
                prev_outline = (old or {}).get("content_outline") or {}
                new_outline = validate_content_outline(item["content_outline"]) if "content_outline" in item else {
                    "definitions": list(prev_outline.get("definitions", [])),
                    "theorems": list(prev_outline.get("theorems", [])),
                    "steps": list(prev_outline.get("steps", [])),
                    "exam_types": list(prev_outline.get("exam_types", [])),
                    "formulas": list(prev_outline.get("formulas", [])),
                }
                if prev_outline.get("formulas") and "content_outline" in item:
                    new_outline["formulas"] = _merge_formulas(new_outline["formulas"], prev_outline["formulas"])
                states[key]["content_outline"] = new_outline
            # Refresh chapter/title metadata on existing error patterns after replan
            for rec in error_map.values():
                if rec["node"] in states:
                    rec["chapter"] = states[rec["node"]]["chapter"]
                    rec["topic_title"] = states[rec["node"]]["title"]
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
            check(
                current is None or (count < len(groups) and current == groups[count]),
                "当前学习位置须为已学完范围之后的第一项",
            )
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
        elif kind == "error":
            check(not paused, "项目暂停中，可自行选择何时恢复")
            raw_list = e.get("errors")
            if raw_list is None:
                required(e, "node", "category", "symptom")
                single = dict(
                    node=e["node"],
                    category=e["category"],
                    symptom=e["symptom"],
                    tip=e.get("tip", ""),
                    trigger_case=e.get("trigger_case", ""),
                    wrong_example=e.get("wrong_example", ""),
                    correct_approach=e.get("correct_approach", ""),
                    formula_latex=e.get("formula_latex", ""),
                    status=e.get("status", "active"),
                )
                if "error_id" in e:
                    single["id"] = e["error_id"]
                raw_list = [single]
            for raw in raw_list:
                item = dict(raw)
                if "node" not in item and "node" in e:
                    item["node"] = e["node"]
                rec, _ = upsert_error(item, seq, e["date"], kind, e["note"])
                event_errors_added.append(rec["category"])
                n = states[rec["node"]]
                n["_touched"] = True
                if not n["weak"] and rec["status"] == "active":
                    n["weak"] = rec["symptom"]
            last = e["date"]
        elif kind == "error_update":
            check(not paused, "项目暂停中，可自行选择何时恢复")
            eid = e["error_id"]
            check(eid in error_map, f"找不到易错点：{eid}")
            new_status = e["status"]
            check(new_status in ERROR_STATUSES, f"无效的易错点状态：{new_status}")
            rec = error_map[eid]
            old_status = rec["status"]
            rec["status"] = new_status
            if old_status != new_status:
                rec["last_seen"] = e["date"]
            if e.get("tip"):
                rec["tip"] = e["tip"].strip()
            for extra_k in ("trigger_case", "wrong_example", "correct_approach", "formula_latex"):
                if e.get(extra_k):
                    check(isinstance(e[extra_k], str) and len(e[extra_k]) <= 500, f"{extra_k} 无效")
                    rec[extra_k] = e[extra_k].strip()
            rec["history"].append(
                dict(seq=seq, date=e["date"], kind=kind, note=e["note"], status=new_status)
            )
            if old_status != "resolved" and new_status == "resolved":
                event_errors_resolved += 1
            # Updating metadata is not a new study session.
        elif kind != "checkpoint":
            required(e, "node")
            check(e["node"] in states, "未知知识点")
            check(not paused, "项目暂停中，可自行选择何时恢复")
            n = states[e["node"]]
            n["_touched"] = True
            last = n["last"] = e["date"]
            if kind in ASSESS:
                score = e.get("score")
                required(e, "task_id")
                check(type(score) in (int, float) and 0 <= score <= 100, "测验分数须为 0 到 100")
                n["score"] = score
                n["assessments"].append(
                    dict(
                        seq=seq,
                        date=e["date"],
                        kind=kind,
                        task_id=e["task_id"],
                        score=score,
                        note=e["note"],
                        blocked=list(n.get("blocked", [])),
                    )
                )
                if score < 80:
                    n.update(status="needs_review", passes=[], weak=e["note"], _dep_invalidated=False)
                elif not n.get("blocked"):
                    task = e["task_id"].strip().casefold()
                    if task not in n["passes"]:
                        n["passes"].append(task)
                    if len(n["passes"]) >= 2:
                        n.update(status="mastered", weak="", _dep_invalidated=False)
                        for rec in error_map.values():
                            if rec["node"] == n["id"] and rec["status"] in ("active", "improving"):
                                rec["status"] = "resolved"
                                rec["last_seen"] = e["date"]
                                rec["history"].append(
                                    dict(seq=seq, date=e["date"], kind=kind, note="独立验证掌握，自动脱敏", status="resolved")
                                )
                                event_errors_resolved += 1
                    else:
                        if n["status"] != "needs_review":
                            n["status"] = "practiced"
                        for rec in error_map.values():
                            if rec["node"] == n["id"] and rec["status"] == "active":
                                rec["status"] = "improving"
                                rec["last_seen"] = e["date"]
                                rec["history"].append(
                                    dict(seq=seq, date=e["date"], kind=kind, note="首轮复测通过，进入改善中", status="improving")
                                )
                elif n["status"] != "needs_review":
                    n["status"] = "practiced"
            elif kind == "finish":
                n["studied"] = True
                if n["status"] == "not_started":
                    n["status"] = "learning"
            elif kind == "review":
                n.update(status="needs_review", weak=e["note"], passes=[], _dep_invalidated=False)
            elif kind == "practice" and n["status"] in ("not_started", "learning"):
                n["status"] = "practiced"
            elif kind in ("read", "claim") and n["status"] == "not_started":
                n["status"] = "learning"

        # Inline errors attached to any non-error event (e.g. quiz / practice / review / checkpoint)
        if kind != "error" and "errors" in e:
            for raw in e["errors"]:
                item = dict(raw)
                if "node" not in item and "node" in e:
                    item["node"] = e["node"]
                rec, _ = upsert_error(item, seq, e["date"], kind, e["note"])
                event_errors_added.append(rec["category"])
                n = states[rec["node"]]
                n["_touched"] = True
                if not n["weak"] and rec["status"] == "active":
                    n["weak"] = rec["symptom"]

        # Auto-captured formulas attached to any learning event -> deduplicated into node.content_outline.formulas
        if "formulas" in e:
            target_f_node = e.get("node")
            if target_f_node and target_f_node in states:
                outline = states[target_f_node].setdefault(
                    "content_outline",
                    {"definitions": [], "theorems": [], "steps": [], "exam_types": [], "formulas": []},
                )
                outline["formulas"] = _merge_formulas(outline.get("formulas", []), e["formulas"])

        for n in states.values():
            if n["status"] == "mastered":
                n["studied"] = True
            n["blocked"] = [states[x]["title"] for x in n["requires"] if states[x]["status"] != "mastered"]
            if n["blocked"] and n["passes"]:
                n.update(status="needs_review", passes=[], weak="前置尚未通过，需再验证", _dep_invalidated=True)

        event = {k: v for k, v in e.items() if k != "plan"}
        event["label"] = ACTIONS[kind]
        if kind not in NODE_OPTIONAL_ACTIONS and "node" in e and e["node"] in states:
            event.update(
                title=states[e["node"]]["title"],
                chapter=states[e["node"]]["chapter"],
                blocked=states[e["node"]]["blocked"],
            )
        elif kind == "error_update" and e["error_id"] in error_map:
            rec = error_map[e["error_id"]]
            event.update(title=rec["topic_title"], chapter=rec["chapter"], node=rec["node"])
        elif kind == "error" and "errors" in e and e["errors"]:
            first_node = e["errors"][0].get("node") or e.get("node")
            if first_node in states:
                event.update(title=states[first_node]["title"], chapter=states[first_node]["chapter"])
        event.update(
            done=sum(x["status"] == "mastered" for x in states.values()),
            total=len(states),
            studied_topics=sum(1 for x in states.values() if x["studied"]),
            active_errors_total=sum(1 for r in error_map.values() if r["status"] in ("active", "improving")),
            resolved_errors_total=sum(1 for r in error_map.values() if r["status"] == "resolved"),
        )
        if event_errors_added:
            event["error_categories"] = list(dict.fromkeys(event_errors_added))
        elif kind == "review" or (kind in ASSESS and e.get("score", 100) < 80):
            event["error_categories"] = [classify_error_category(e["note"])]
        if event_errors_resolved:
            event["errors_resolved"] = event_errors_resolved
        event["learning"] = coverage(states, by, unit)
        event["learning"]["provisional"] = plan.get("course", {}).get("confirmed") is False
        if current and all(n["studied"] for n in states.values() if n[by] == current):
            current = None
        history.append(event)

    # Synthesize inferred error patterns ONLY for legacy v1 weak nodes that have zero explicit error records
    nodes_with_explicit_errors = {r["node"] for r in error_map.values()}
    for n in states.values():
        if n["weak"] and not n["_dep_invalidated"] and n["id"] not in nodes_with_explicit_errors:
            cat = classify_error_category(n["weak"])
            eid = stable_error_id(n["id"], cat, n["weak"])
            ev_status = "improving" if len(n["passes"]) == 1 else "active"
            error_map[eid] = dict(
                id=eid,
                node=n["id"],
                chapter=n["chapter"],
                topic_title=n["title"],
                category=cat,
                symptom=n["weak"],
                tip=n["task"],
                trigger_case="",
                wrong_example="",
                correct_approach="",
                formula_latex="",
                status=ev_status,
                repeat_count=1,
                first_seen=n["last"] or history[-1]["date"],
                last_seen=n["last"] or history[-1]["date"],
                source_seq=None,
                inferred=True,
                history=[
                    dict(
                        seq=None,
                        date=n["last"] or history[-1]["date"],
                        kind="legacy_weak",
                        note=n["weak"],
                        status=ev_status,
                    )
                ],
            )

    # Finalize per-node study_status, mastery_status, next_review, and error counts
    errors_by_node = {}
    for rec in error_map.values():
        errors_by_node.setdefault(rec["node"], []).append(rec)

    # A current chapter can contain many topics. Only its next point is in focus.
    current_node = next((n["id"] for n in states.values()
                         if current and n[by] == current and not n["studied"]), None)
    nodes = []
    for n in states.values():
        node_errors = errors_by_node.get(n["id"], [])
        has_active_err = any(r["status"] == "active" for r in node_errors)
        has_improving_err = any(r["status"] == "improving" for r in node_errors)
        if n["studied"]:
            study_status = "completed"
        elif n["_touched"] or n["id"] == current_node or n["status"] in ("learning", "practiced", "needs_review"):
            study_status = "in_progress"
        else:
            study_status = "not_started"

        if n["status"] == "mastered":
            mastery_status = "mastered"
        elif (
            (n["score"] is not None and n["score"] < 80)
            or (n["status"] == "needs_review" and not n["passes"] and not n["_dep_invalidated"])
            or (has_active_err and not n["passes"])
        ):
            mastery_status = "weak"
        elif n["status"] == "needs_review" or len(n["passes"]) == 1 or has_improving_err:
            mastery_status = "needs_review"
        else:
            mastery_status = "unassessed"

        clean_node = {k: v for k, v in n.items() if not k.startswith("_")}
        clean_node["study_status"] = study_status
        clean_node["mastery_status"] = mastery_status
        clean_node["next_review"] = _suggest_next_review(n, mastery_status, study_status, last)
        clean_node["error_ids"] = [r["id"] for r in node_errors]
        clean_node["active_errors_count"] = sum(1 for r in node_errors if r["status"] in ("active", "improving"))
        nodes.append(clean_node)

    # Aggregate 3-level hierarchy: subject -> chapters -> topics
    chapter_meta = {ch["title"]: ch for ch in plan.get("chapters", [])}
    chapter_groups = {}
    for n in nodes:
        chapter_groups.setdefault(n["chapter"], []).append(n)
    chapters = []
    for idx, (ch_title, ch_nodes) in enumerate(chapter_groups.items(), 1):
        meta = chapter_meta.get(ch_title, {})
        tot = len(ch_nodes)
        studied_cnt = sum(1 for n in ch_nodes if n["study_status"] == "completed")
        in_prog_cnt = sum(1 for n in ch_nodes if n["study_status"] == "in_progress")
        mastered_cnt = sum(1 for n in ch_nodes if n["mastery_status"] == "mastered")
        weak_cnt = sum(1 for n in ch_nodes if n["mastery_status"] == "weak")
        review_cnt = sum(1 for n in ch_nodes if n["mastery_status"] == "needs_review")
        unassessed_cnt = sum(1 for n in ch_nodes if n["mastery_status"] == "unassessed")
        study_pct = studied_cnt * 100 // tot
        mastery_pct = mastered_cnt * 100 // tot
        active_err_cnt = sum(
            1 for r in error_map.values() if r["chapter"] == ch_title and r["status"] in ("active", "improving")
        )
        chapters.append(
            dict(
                id=meta.get("id") or f"ch-{idx:02d}",
                title=ch_title,
                order=meta.get("order") or idx,
                summary=meta.get("summary") or "",
                topics=[n["id"] for n in ch_nodes],
                total_topics=tot,
                studied_count=studied_cnt,
                in_progress_count=in_prog_cnt,
                study_percent=study_pct,
                mastered_count=mastered_cnt,
                weak_count=weak_cnt,
                needs_review_count=review_cnt,
                unassessed_count=unassessed_cnt,
                assessed_count=sum(1 for n in ch_nodes if n["score"] is not None),
                mastery_percent=mastery_pct,
                active_errors=active_err_cnt,
                pseudo_mastery=bool(study_pct >= 50 and (study_pct - mastery_pct) >= 40),
            )
        )

    status_rank = {"active": 0, "improving": 1, "resolved": 2}
    error_patterns = sorted(
        error_map.values(),
        key=lambda r: (status_rank.get(r["status"], 9), -r["repeat_count"], r["last_seen"] or ""),
    )
    # Sort descending by last_seen within same status & repeat_count
    error_patterns.sort(key=lambda r: r["last_seen"] or "", reverse=True)
    error_patterns.sort(key=lambda r: (status_rank.get(r["status"], 9), -r["repeat_count"]))

    done, total = history[-1]["done"], len(nodes)
    studied_topics_done = sum(1 for n in nodes if n["study_status"] == "completed")
    available = [n for n in nodes if n["status"] != "mastered" and not n["blocked"]]
    focus = min(available, key=lambda n: (n["status"] != "needs_review", n["studied"]), default=None)
    if current_node:
        focus = next(n for n in nodes if n["id"] == current_node)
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

    mastery_breakdown = {
        k: sum(1 for n in nodes if n["mastery_status"] == k) for k in MASTERY_STATES
    }
    return {
        **plan,
        "nodes": nodes,
        "chapters": chapters,
        "error_patterns": error_patterns,
        "active_errors_count": sum(1 for r in error_patterns if r["status"] in ("active", "improving")),
        "resolved_errors_count": sum(1 for r in error_patterns if r["status"] == "resolved"),
        "topic_learning": dict(
            done=studied_topics_done,
            total=total,
            percent=studied_topics_done * 100 // total,
        ),
        "mastery_breakdown": mastery_breakdown,
        "paused": paused,
        "last": last,
        "stage": focus["stage"] if focus else "已完成",
        "focus": focus and focus["id"],
        "learning": history[-1]["learning"],
        "current": current,
        "assessed": sum(n["score"] is not None for n in nodes),
        "next": task,
        "done": done,
        "total": total,
        "percent": done * 100 // total,
        "weak": [n["id"] for n in nodes if n["weak"]],
        "history": history,
    }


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
    proj_dir = root / "projects"
    if not proj_dir.is_dir():
        return []
    return [load(root, d.name) for d in sorted(proj_dir.glob("*")) if d.is_dir() and d.suffix != ".lock"]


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
        event = dict(
            version=1,
            seq=len(old) + 1,
            date=day,
            kind=kind,
            note=note,
            recorded=datetime.now().astimezone().isoformat(timespec="seconds"),
            **fields,
        )
        data = replay(old + [event])
        check(data["id"] == pid, "计划 ID 不匹配")
        atomic(folder / f"{event['seq']:08}.json", encode(event))
        return data
    finally:
        lock.rmdir()
