"""Human-readable exports, analytics, period comparisons, and offline SVG dashboard assembly."""
import json
from datetime import date, timedelta
from pathlib import Path

from auto_sync import read_sync_status
from ledger import (
    ASSESS,
    CAPTURE_MODES,
    ERROR_CATEGORIES,
    ERROR_STATUSES,
    MASTERY_STATES,
    PLATFORMS,
    STATES,
    STUDY_STATES,
    atomic,
)

ASSETS = Path(__file__).resolve().parents[1] / "assets"


# Study activity is separate from course setup, self-ratings and editing a mistake.
_ACTIVITY = {
    "read": "learn", "finish": "learn", "practice": "practice",
    "quiz": "quiz", "verify": "quiz", "review": "review", "error": "review",
}


def _recent_events(history):
    """Keep a course position when no individual activities have been imported yet."""
    activities = [e for e in history if _ACTIVITY.get(e["kind"]) in {"learn", "practice", "quiz"}]
    positions = [e for e in history if e["kind"] in {"progress", "checkpoint"}]
    if not activities:
        return positions[-1:]
    if positions and positions[-1]["date"] > activities[-1]["date"]:
        activities.append(positions[-1])
    return activities


def entry(e):
    score = f" · {e['score']} 分" if "score" in e else ""
    warning = "（前置未通过）" if e.get("blocked") else ""
    return f"{e['date']} {e['label']} {e.get('title','')}{score}{warning} · {e['note']}"


def markdown(p, brief=False):
    node = next((n for n in p["nodes"] if n["id"] == p["focus"]), None)
    c = p["learning"]
    mastery = f"{p['percent']}%" if p["assessed"] else "待测"
    lines = [
        f"# {p['name']} · {'续学简报' if brief else '学习档案'}",
        "",
        f"- 项目 ID：{p['id']}，目标：{p['goal']}",
        f"- 当前阶段：{p['stage']}（{'暂停' if p['paused'] else '启用'}）",
        f"- 学习进度：已学完 {c['done']}/{c['total']}{c['unit']}（{c['percent']}%）"
        f" · 知识点覆盖 {p['topic_learning']['done']}/{p['topic_learning']['total']}（{p['topic_learning']['percent']}%）",
        f"- 已验证掌握：{p['done']}/{p['total']}（{mastery}），已测 {p['assessed']} 个知识点，最近学习：{p['last'] or '尚无确切日期'}",
        f"- 下一步：{p['next']}",
    ]
    if "course" in p:
        course = p["course"]
        lines.append(
            f"- 课程依据：{course['basis']} · {course['scope']}"
            + ("（暂定）" if c["provisional"] else "")
        )
    if node:
        lines.append(
            f"- 当前知识点：{node['chapter']} / {node['title']}（{node['id']}），"
            f"有效通过 {min(2, len(node['passes']))}/2"
        )
    lines.extend(["", "## 待复习与活跃易错点", ""])
    active_eps = [ep for ep in p.get("error_patterns", []) if ep["status"] != "resolved"]
    if active_eps:
        for ep in active_eps:
            parts = [
                f"- [{ERROR_STATUSES[ep['status']]} ×{ep['repeat_count']}] "
                f"{ep['chapter']}·{ep['topic_title']}（{ep['category']}）：{ep['symptom']}"
            ]
            if ep.get("trigger_case"):
                parts.append(f"场景：{ep['trigger_case']}")
            if ep.get("wrong_example"):
                parts.append(f"错法：{ep['wrong_example']}")
            if ep.get("correct_approach"):
                parts.append(f"正解：{ep['correct_approach']}")
            if ep.get("tip"):
                parts.append(f"口诀：{ep['tip']}")
            lines.append(" ｜ ".join(parts))
    else:
        lines.extend([f"- {n['title']}：{n['weak']}" for n in p["nodes"] if n["weak"]] or ["- 暂无明确错因"])
    if not brief:
        lines.extend(["", "## 三层知识树路线", ""])
        for ch in p.get("chapters", []):
            lines.append(
                f"### {ch['title']}（已学 {ch['studied_count']}/{ch['total_topics']} · "
                f"掌握 {ch['mastered_count']}/{ch['total_topics']}）"
            )
            for nid in ch["topics"]:
                n = next(x for x in p["nodes"] if x["id"] == nid)
                lines.append(
                    f"- {n['title']}（{n['id']}） · 学习：{STUDY_STATES[n['study_status']]} / "
                    f"掌握：{MASTERY_STATES[n['mastery_status']]} · 前置 {', '.join(n['requires']) or '无'}"
                    f" · {n['task']}"
                )
    lines.extend(["", "## 最近记录" if brief else "## 全部记录", ""])
    events = _recent_events(p["history"])[-6:] if brief else p["history"]
    lines.extend("- " + entry(e) for e in events)
    if brief:
        lines += [
            "",
            "请按我的进度用中文辅导。先问我是否继续，再一次出一道新题，不提前给答案。"
            "等我作答后，批改回复请以【学习小结】开头，写明日期、项目、知识点、是否独立、作答摘要和第一处错因。"
            "仅在实际测评时附题号、得分和评分依据。不要把阅读、辅助练习或自评当成掌握。",
        ]
    return "\n".join(lines) + "\n"


def mermaid(p):
    lines = ["flowchart LR"]
    for n in p["nodes"]:
        title = "".join(c if c.isalnum() or c == " " else f"#{ord(c)};" for c in n["title"])
        lines.append(f'  k_{n["id"]}["{title} · {STATES[n["status"]]}"]')
        lines.extend(f'  k_{x} --> k_{n["id"]}' for x in n["requires"])
    return "\n".join(lines) + "\n"


def periods(p, today):
    month = today.replace(day=1)
    prev = month - timedelta(days=1)

    def segment(start, end):
        before = [e for e in p["history"] if e["date"] < start.isoformat()]
        rows = [e for e in p["history"] if start.isoformat() <= e["date"] <= end.isoformat()]
        a = before[-1] if before else None
        b = rows[-1] if rows else a

        def fraction(x):
            return f"{x['done']}/{x['total']}" if x else "未建项"

        def progress(x):
            if not x:
                return "未建项"
            c = x["learning"]
            return ("暂定 " if c["provisional"] else "") + f"{c['done']}/{c['total']}{c['unit']}"

        tests = [e for e in rows if e["kind"] in ASSESS]
        practice = sum(e["kind"] == "practice" for e in rows)
        change = b["done"] - (a["done"] if a else 0) if b else 0
        replan = " · 路线有调整，净变化含范围变动" if any(e["kind"] == "replan" for e in rows) else ""
        scores = "、".join(str(x["score"]) for x in tests)
        return (
            f"{start} 至 {end} ｜ 已学完 {progress(a)} → {progress(b)} · 已验证掌握 {fraction(a)} → {fraction(b)}"
            f"（净变化 {change:+d}） · 练习 {practice} 次 · 测评 {len(tests)} 次"
            + (f"（{scores} 分）" if scores else "")
            + replan
            + ("" if rows else " · 无新记录")
        )

    return {
        "本周": segment(today - timedelta(days=today.weekday()), today),
        "上月": segment(prev.replace(day=1), prev),
        "本月": segment(month, today),
    }


def _window_stats(p, start_day, end_day):
    start_s = start_day.isoformat() if start_day else ""
    end_s = end_day.isoformat() if end_day else "9999-12-31"
    history = p.get("history", [])
    before = [e for e in history if start_s and e["date"] < start_s]
    rows = [e for e in history if (not start_s or e["date"] >= start_s) and e["date"] <= end_s]
    a = before[-1] if before else None
    b = rows[-1] if rows else a

    studied_delta = (b.get("studied_topics", 0) if b else 0) - (a.get("studied_topics", 0) if a else 0)
    mastered_delta = (b["done"] if b else 0) - (a["done"] if a else 0)
    resolved = sum(e.get("errors_resolved", 0) for e in rows)

    # Count newly exposed / recurring error events in this window
    exposed_count = 0
    for e in rows:
        if e["kind"] == "error":
            exposed_count += len(e.get("errors", [])) if "errors" in e else 1
        elif e.get("errors"):
            exposed_count += len(e["errors"])
        elif e["kind"] == "review" or (e["kind"] in ASSESS and e.get("score", 100) < 80):
            exposed_count += 1

    tests = [e for e in rows if e["kind"] in ASSESS]
    practice = sum(1 for e in rows if e["kind"] == "practice")
    learn = sum(_ACTIVITY.get(e["kind"]) == "learn" for e in rows)
    reviews = sum(_ACTIVITY.get(e["kind"]) == "review" for e in rows)
    return dict(
        studied_delta=studied_delta,
        mastered_delta=mastered_delta,
        resolved_delta=resolved,
        replanned=any(e["kind"] == "replan" for e in rows),
        progress_updates=sum(e["kind"] == "progress" for e in rows),
        activity_count=learn + practice + len(tests) + reviews,
        exposed_count=exposed_count,
        practice=practice,
        tests=len(tests),
        learn=learn,
        reviews=reviews,
        scores=[x["score"] for x in tests],
        event_count=len(rows),
    )


def analytics(p, today):
    """Structured analytics for the v2 native SVG dashboard charts & growth comparison cards."""
    week_start = today - timedelta(days=today.weekday())
    prev_week_start = week_start - timedelta(days=7)
    prev_week_end = week_start - timedelta(days=1)

    month_start = today.replace(day=1)
    prev_month_end = month_start - timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)

    w_cur = _window_stats(p, week_start, today)
    w_prev = _window_stats(p, prev_week_start, prev_week_end)
    m_cur = _window_stats(p, month_start, today)
    m_prev = _window_stats(p, prev_month_start, prev_month_end)
    all_cur = _window_stats(p, None, today)
    start_7d = today - timedelta(days=6)
    last_7d = _window_stats(p, start_7d, today)
    prev_7d = _window_stats(p, start_7d - timedelta(days=7), start_7d - timedelta(days=1))

    # Last 30 days daily activity breakdown (no punitive streaks)
    buckets = {}
    for offset in range(29, -1, -1):
        d = today - timedelta(days=offset)
        ds = d.isoformat()
        buckets[ds] = dict(
            date=ds,
            short=d.strftime("%m/%d"),
            weekday=d.weekday(),
            learn=0,
            practice=0,
            quiz=0,
            review=0,
            total=0,
        )
    for e in p.get("history", []):
        if e["date"] in buckets:
            b = buckets[e["date"]]
            key = _ACTIVITY.get(e["kind"])
            if not key:
                continue
            b[key] += 1
            b["total"] += 1

    # Error category distribution
    cat_map = {}
    for ep in p.get("error_patterns", []):
        c = ep["category"]
        slot = cat_map.setdefault(
            c,
            dict(category=c, occurrences=0, item_count=0, active_count=0, improving_count=0, resolved_count=0),
        )
        slot["occurrences"] += ep["repeat_count"]
        slot["item_count"] += 1
        slot[ep["status"] + "_count"] += 1
    error_dist = sorted(cat_map.values(), key=lambda x: (-x["occurrences"], -x["active_count"], x["category"]))

    def build_period_card(key, label, start_d, end_d, cur, prev_data=None):
        rng = f"{start_d} 至 {end_d}" if start_d else f"建档至今（截至 {end_d}）"
        return dict(
            key=key,
            label=label,
            range=rng,
            current=cur,
            previous=prev_data,
        )

    return dict(
        activity_30d=list(buckets.values()),
        recent=build_period_card("recent", "近 7 天", start_7d, today, last_7d, prev_7d),
        error_distribution=error_dist,
        periods={
            "week": build_period_card("week", "本周", week_start, today, w_cur, w_prev),
            "month": build_period_card("month", "本月", month_start, today, m_cur, m_prev),
            "all": build_period_card("all", "全部", None, today, all_cur, None),
        },
    )


def priority_tasks(items, today):
    """Deterministic Top 3 priority review tasks across all projects (and per project)."""
    candidates = []
    for p in items:
        if p.get("paused"):
            continue
        node_by_id = {n["id"]: n for n in p["nodes"]}
        # 1. Active error patterns (especially repeat >= 2 or overdue)
        for ep in p.get("error_patterns", []):
            if ep["status"] == "resolved":
                continue
            node = node_by_id.get(ep["node"])
            if not node:
                continue
            days_idle = 0
            if ep.get("last_seen"):
                try:
                    days_idle = max(0, (today - date.fromisoformat(ep["last_seen"])).days)
                except ValueError:
                    pass
            high_risk = ep["repeat_count"] >= 2 or (ep["status"] == "active" and days_idle >= 5)
            score = 100 + ep["repeat_count"] * 18 + (15 if ep["status"] == "active" else 6) + min(days_idle, 14)
            candidates.append(
                dict(
                    score=score,
                    priority="P1" if high_risk or ep["status"] == "active" else "P2",
                    tag="高频易错预警" if ep["repeat_count"] >= 2 else ("活跃易错" if ep["status"] == "active" else "复测巩固"),
                    project_id=p["id"],
                    project_name=p["name"],
                    chapter=ep["chapter"],
                    node_id=ep["node"],
                    topic_title=ep["topic_title"],
                    reason=f"[{ep['category']}] {ep['symptom']}",
                    tip=ep.get("tip") or node["task"],
                    error_id=ep["id"],
                    error_category=ep["category"],
                    repeat_count=ep["repeat_count"],
                )
            )
        # 2. Weak / needs_review nodes without explicit error already listed
        listed_nodes = {(c["project_id"], c["node_id"]) for c in candidates}
        for n in p["nodes"]:
            if (p["id"], n["id"]) in listed_nodes:
                continue
            if n["mastery_status"] in ("weak", "needs_review"):
                score = 88 if n["mastery_status"] == "weak" else 76
                candidates.append(
                    dict(
                        score=score,
                        priority="P1" if n["mastery_status"] == "weak" else "P2",
                        tag="薄弱复测" if n["mastery_status"] == "weak" else "隔日复测",
                        project_id=p["id"],
                        project_name=p["name"],
                        chapter=n["chapter"],
                        node_id=n["id"],
                        topic_title=n["title"],
                        reason=n["weak"] or f"已通过 {len(n['passes'])}/2 次独立验证，待换题复测",
                        tip=n["task"],
                        error_id=None,
                        error_category=None,
                        repeat_count=0,
                    )
                )
        # 3. Studied-but-unassessed high-leverage topics (unblocked first)
        for n in p["nodes"]:
            if (p["id"], n["id"]) in listed_nodes:
                continue
            if n["study_status"] == "completed" and n["mastery_status"] == "unassessed":
                score = 62 if not n["blocked"] else 48
                candidates.append(
                    dict(
                        score=score,
                        priority="P2",
                        tag="已学待测",
                        project_id=p["id"],
                        project_name=p["name"],
                        chapter=n["chapter"],
                        node_id=n["id"],
                        topic_title=n["title"],
                        reason="已学完但尚未独立验证，建议抽 1 道独立题检验真实掌握度",
                        tip=n["task"],
                        error_id=None,
                        error_category=None,
                        repeat_count=0,
                    )
                )
        # 4. Current focus topic fallback
        if p.get("focus") and (p["id"], p["focus"]) not in {(c["project_id"], c["node_id"]) for c in candidates}:
            n = node_by_id[p["focus"]]
            candidates.append(
                dict(
                    score=40,
                    priority="P3",
                    tag="续学推进",
                    project_id=p["id"],
                    project_name=p["name"],
                    chapter=n["chapter"],
                    node_id=n["id"],
                    topic_title=n["title"],
                    reason=p["next"],
                    tip=n["task"],
                    error_id=None,
                    error_category=None,
                    repeat_count=0,
                )
            )

    candidates.sort(key=lambda x: (-x["score"], x["project_id"], x["node_id"]))
    # Deduplicate by (project_id, node_id) keeping highest priority item per topic for Top 3 diversity
    seen, top_all = set(), []
    for c in candidates:
        key = (c["project_id"], c["node_id"])
        if key in seen:
            continue
        seen.add(key)
        top_all.append({k: v for k, v in c.items() if k != "score"})
        if len(top_all) >= 3:
            break
    return top_all


def report(items, mode, today):
    week = mode == "week"
    lines = ["# " + ("本周学习报告" if week else "上月与本月学习对比"), ""]
    for p in items:
        summary = periods(p, today)
        lines += ["## " + p["name"], ""]
        lines.extend("- " + summary[k] for k in (["本周"] if week else ["上月", "本月"]))
        if week:
            start = (today - timedelta(days=today.weekday())).isoformat()
            lines.extend("- " + entry(e) for e in p["history"] if start <= e["date"] <= today.isoformat())
        active_eps = [ep for ep in p.get("error_patterns", []) if ep["status"] != "resolved"]
        if active_eps:
            lines.extend(
                f"- 易错点[{ERROR_STATUSES[ep['status']]} ×{ep['repeat_count']}] {ep['chapter']}·{ep['topic_title']} ({ep['category']})：{ep['symptom']}"
                for ep in active_eps
            )
        else:
            lines.extend("- 当前薄弱点：" + n["title"] + " · " + n["weak"] for n in p["nodes"] if n["weak"])
        lines += ["- 下一步：" + p["next"], ""]
    return "\n".join(lines)


def _public_sync_status(root):
    st = read_sync_status(root)
    if not isinstance(st, dict) or not st:
        return None
    mode = st.get("mode", "manual")
    # Older scans marked a missing bridge file as OK. Show its actual state.
    waiting = [
        src for src in (st.get("sources") or []) if isinstance(src, dict)
        and (src.get("status") == "waiting" or str(src.get("detail", "")).startswith("待导入文件尚未生成"))
    ]
    return dict(
        timestamp=st.get("timestamp", ""),
        mode=mode,
        mode_label=CAPTURE_MODES.get(mode, mode),
        platform=st.get("platform", ""),
        status=st.get("status", "ok"),
        added=st.get("added", 0),
        skipped=st.get("skipped", 0),
        errors_added=st.get("errors_added", 0),
        waiting=len(waiting),
        waiting_platforms=sorted({PLATFORMS[s["platform"]] for s in waiting if s.get("platform") in PLATFORMS}),
    )


def dashboard(root, items):
    today = date.today()
    enriched = []
    for p in items:
        proj_copy = {
            **p,
            # Import identifiers are internal and need not travel with an offline copy.
            "history": [{k: v for k, v in e.items() if k not in {"source_id", "source_digest"}} for e in p["history"]],
            "recent_seqs": [e["seq"] for e in _recent_events(p["history"])[-6:]],
            "report": periods(p, today),
            "analytics": analytics(p, today),
            "top_tasks": priority_tasks([p], today),
        }
        enriched.append(proj_copy)

    payload = {
        "version": 2,
        "today": str(today),
        "states": STATES,
        "study_states": STUDY_STATES,
        "mastery_states": MASTERY_STATES,
        "error_categories": list(ERROR_CATEGORIES),
        "error_statuses": ERROR_STATUSES,
        "capture_modes": CAPTURE_MODES,
        "platforms": PLATFORMS,
        "sync_status": _public_sync_status(root),
        "top_tasks_global": priority_tasks(items, today),
        "projects": enriched,
    }
    html = (ASSETS / "dashboard.html").read_text(encoding="utf-8")
    embedded = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    page = html.replace("/*STYLE*/", (ASSETS / "style.css").read_text(encoding="utf-8"))
    page = page.replace("/*APP*/", (ASSETS / "app.js").read_text(encoding="utf-8"))
    target = Path(root) / "dashboard.html"
    if target.exists() and not target.read_bytes().startswith(b"<!doctype html><!-- learning-journey -->"):
        raise ValueError("目标目录有其他 dashboard.html，已保留原件")
    atomic(target, page.replace("/*DATA*/", embedded), replace=True)
    return target
