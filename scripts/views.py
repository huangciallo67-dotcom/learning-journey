"""Human-readable exports, period summaries and offline dashboard assembly."""
import json
from datetime import date, timedelta
from pathlib import Path
from ledger import ASSESS, STATES, atomic

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def entry(e):
    score = f" · {e['score']} 分" if "score" in e else ""
    warning = "（前置未通过）" if e.get("blocked") else ""
    return f"{e['date']} {e['label']} {e.get('title','')}{score}{warning} · {e['note']}"


def markdown(p, brief=False):
    node = next((n for n in p["nodes"] if n["id"] == p["focus"]), None)
    c = p["learning"]
    lines = [f"# {p['name']} · {'续学简报' if brief else '学习档案'}", "",
             f"- 项目 ID：{p['id']}，目标：{p['goal']}",
             f"- 当前阶段：{p['stage']}（{'暂停' if p['paused'] else '启用'}）",
             f"- 学习进度：已学完 {c['done']}/{c['total']}{c['unit']}（{c['percent']}%）",
             f"- 已验证掌握：{p['done']}/{p['total']}（{p['percent']}%），最近学习：{p['last'] or '尚无确切日期'}",
             f"- 下一步：{p['next']}"]
    if "course" in p:
        course = p["course"]
        lines.append(f"- 课程依据：{course['basis']} · {course['scope']}" + ("（暂定）" if c["provisional"] else ""))
    if node:
        lines.append(f"- 当前知识点：{node['title']}（{node['id']}），有效通过 {min(2,len(node['passes']))}/2")
    lines.extend(["", "## 待复习", ""])
    lines.extend([f"- {n['title']}：{n['weak']}" for n in p["nodes"] if n["weak"]] or ["- 暂无明确错因"])
    if not brief:
        lines.extend(["", "## 路线", ""])
        for n in p["nodes"]:
            lines.append(f"- {n['stage']} / {n['module']} / {n['title']}（{n['id']}）"
                         f" · {STATES[n['status']]} · 前置 {', '.join(n['requires']) or '无'}"
                         f" · {n['task']}")
    lines.extend(["", "## 最近记录" if brief else "## 全部记录", ""])
    events = p["history"][-6:] if brief else p["history"]
    lines.extend("- " + entry(e) for e in events)
    if brief:
        lines += ["", "请按我的进度用中文辅导。先问我是否继续，再一次出一道新题，不提前给答案。"
                  "等我独立作答后解释第一处错误，给出评分依据、题号和待回传摘要。不要把阅读、辅助练习或自评当成掌握。"]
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
        return (f"{start} 至 {end} ｜ 已学完 {progress(a)} → {progress(b)} · 已验证掌握 {fraction(a)} → {fraction(b)}"
                f"（净变化 {change:+d}） · 练习 {practice} 次 · 测评 {len(tests)} 次"
                + (f"（{scores} 分）" if scores else "") + replan + ("" if rows else " · 无新记录"))
    return {"本周": segment(today - timedelta(days=today.weekday()), today),
            "上月": segment(prev.replace(day=1), prev), "本月": segment(month, today)}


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
        lines.extend("- 当前薄弱点：" + n["title"] + " · " + n["weak"] for n in p["nodes"] if n["weak"])
        lines += ["- 下一步：" + p["next"], ""]
    return "\n".join(lines)


def dashboard(root, items):
    today = date.today()
    payload = {"today": str(today), "states": STATES,
               "projects": [{**p, "report": periods(p, today)} for p in items]}
    html = (ASSETS / "dashboard.html").read_text(encoding="utf-8")
    embedded = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    page = html.replace("/*STYLE*/", (ASSETS / "style.css").read_text(encoding="utf-8"))
    page = page.replace("/*APP*/", (ASSETS / "app.js").read_text(encoding="utf-8"))
    target = root / "dashboard.html"
    if target.exists() and not target.read_bytes().startswith(b"<!doctype html><!-- learning-journey -->"):
        raise ValueError("目标目录有其他 dashboard.html，已保留原件")
    atomic(target, page.replace("/*DATA*/", embedded), replace=True)
    return target
