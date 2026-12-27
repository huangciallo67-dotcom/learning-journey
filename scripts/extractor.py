"""Smart dual-mode learning extractor (marked summary + natural dialogue) with strict fingerprinting."""
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

from ledger import (
    ERROR_CATEGORIES,
    atomic,
    classify_error_category,
    encode,
    load,
    projects,
    read,
)

MARKER = "【学习小结】"

_CHINESE_NUMS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    "十一": 11, "十二": 12,
}

_FINISH_RE = re.compile(
    r"(学完了?|已完成|已学完|讲完了?|复习完了?|过完了?|掌握了这节|通过验收|完成学习)"
)
_PROGRESS_RE = re.compile(
    r"(?:前|完成|学完|已学完|复习完)\s*([一二三四五六七八九十\d]+)\s*(章|课|节|讲|单元)"
)
_PRACTICE_RE = re.compile(
    r"(练习|习题|例题|手算|刷题|写了?\d+道题?|批改|订正|实操练习|课后作业|演练|独立重写|独立写代码|自测题)"
)
_QUIZ_RE = re.compile(r"(测验|小测|自测|复测|独立验证|闭卷|考了|得分|满分|答对|随堂测)")
_LEARNING_CONTEXT_RE = re.compile(
    r"(学完|学习|复习|预习|讲完|习题|例题|练习|刷题|闭卷|自测|复测|测验|批改|订正|错题|易错|薄弱|课件|教材|第[一二三四五六七八九十\d]+[章课节组讲]|新手村|L00-\d+)"
)
_DEV_NOISE_RE = re.compile(
    r"(?:git\s+(?:status|diff|commit|push|pull)|unittest|pytest|\bnpm\b|\bpnpm\b|\bcargo\b|\bdocker\b|"
    r"审计报告|回归测试|架构重构|外科式|红队|控件树|跨进程|沙盒|AGENTS\.md|SKILL\.md|<USER_REQUEST>|"
    r"system\s*prompt|traceback|stack\s*trace|MCP\s*server|pull\s*request|CI/CD|endpoint|COM\s*查询|"
    r"[A-Za-z]:\\[^\s\"']+\.(?:py|ts|tsx|js|json|md|ps1|bat))"
)
_INDEPENDENT_RE = re.compile(r"(闭卷|独立完成|独立作答|独立验算|独立写出|脱离提示|无提示|独立验证|独立复测)")
_ASSISTED_RE = re.compile(r"(提示下|AI\s*辅助|辅助完成|看答案|参考示范|需要提示|仍需提示|照着写)")
_ERROR_TRIGGER_RE = re.compile(
    r"(易错|错因|踩坑|错了|答错|失分|漏掉|漏了|遗漏|未单独讨论|混淆|粗心|符号|跳步|格式不规范|缺少.*过程|不会独立写|薄弱|仍需提示|复测|需要注意|问题在于|扣分)"
)
_SCORE_RATIO_RE = re.compile(r"(?:答对|得分|成绩|首轮|补测|正确率|做对|通过)?\s*(\d{1,3})\s*/\s*(\d{1,3})")
_SCORE_PCT_RE = re.compile(r"(?:得分|分数|成绩|考了|拿到|评为|评分)?\s*(\d{1,3}(?:\.\d+)?)\s*(?:分|%|％)")
_DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")
_DATE_CN_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")

_ERROR_RULE_TIPS = {
    "参数/边界分类遗漏": "先找使分母、主元或边界取临界值的特殊情况逐一讨论，再处理一般情形。",
    "步骤跳步/格式不规范": "按『条件→依据→关键变形→结论』逐行写清，补全下标与变换说明。",
    "符号/计算粗心": "每次交换、移项、去括号或取余子式后单独复核正负号与数值。",
    "概念混淆": "先口述定义与反例边界，区分易混概念后再代入计算或编码。",
    "前置知识断层": "先回查前置知识点做 1 道最小基础题，再回到当前综合题。",
    "看懂不会独立写": "合上参考与提示，先写步骤骨架，再隔日独立重写一遍验证。",
}


def normalize_text(text):
    cleaned = re.sub(r"[\s\u3000]+", " ", (text or "").strip())
    cleaned = re.sub(r"[，。！？、；：,.!?;:（）()\[\]【】\"'“”‘’]+", "", cleaned)
    return cleaned.casefold()


def content_fingerprint(project_id, text, external_id=None):
    """Deterministic SHA-256 fingerprint for deduplication across sync channels."""
    core = normalize_text(text)
    if external_id:
        ext_norm = str(external_id).strip()
        raw = f"ext|{project_id}|{ext_norm}"
    else:
        raw = f"txt|{project_id}|{core[:500]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def content_hash(project_id, text):
    core = normalize_text(text)
    return hashlib.sha256(f"body|{project_id}|{core[:500]}".encode("utf-8")).hexdigest()


def _fp_path(root):
    return Path(root) / "sync" / "fingerprints.json"


def load_fingerprints(root):
    path = _fp_path(root)
    if not path.is_file():
        return {"version": 1, "items": {}}
    try:
        data = read(path)
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "items": {}}


def is_duplicate(root, project, text, external_id=None):
    """Check both immutable project source_digests and global sync fingerprint store."""
    existing_digests = {e.get("source_digest") for e in project.get("history", []) if e.get("source_digest")}
    fp_store = load_fingerprints(root)["items"]
    candidates = [content_hash(project["id"], text)]
    if external_id:
        ext_sha = hashlib.sha256(str(external_id).strip().encode("utf-8")).hexdigest()
        candidates.extend([ext_sha, content_fingerprint(project["id"], text, external_id)])
    else:
        candidates.append(content_fingerprint(project["id"], text))
    return any(c in existing_digests or c in fp_store for c in candidates)


def remember_fingerprint(root, project_id, text, external_id=None, seq=None):
    store = load_fingerprints(root)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    keys = [content_hash(project_id, text), content_fingerprint(project_id, text, external_id)]
    if external_id:
        keys.append(hashlib.sha256(str(external_id).strip().encode("utf-8")).hexdigest())
    for k in keys:
        store["items"][k] = {"project": project_id, "seq": seq, "recorded": now}
    atomic(_fp_path(root), encode(store), replace=True)


def extract_date(text, fallback=None):
    m = _DATE_ISO_RE.search(text or "")
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d <= date.today():
                return d.isoformat()
        except ValueError:
            pass
    m = _DATE_CN_RE.search(text or "")
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d <= date.today():
                return d.isoformat()
        except ValueError:
            pass
    return fallback or date.today().isoformat()


def _parse_int_cn(token):
    if token.isdigit():
        return int(token)
    return _CHINESE_NUMS.get(token)


def match_project(text, all_projects, explicit_project=None):
    if explicit_project:
        for p in all_projects:
            if p["id"] == explicit_project or p["name"] == explicit_project:
                return p
        return None
    if not all_projects:
        return None
    low = (text or "").casefold()
    # Explicit "项目 ID" or "项目：" field first
    m = re.search(r"(?:项目\s*ID|项目|学科|课程)\s*[：:]\s*([^\n，,。/]+)", text or "")
    if m:
        hint = m.group(1).strip().casefold()
        for p in all_projects:
            if p["id"].casefold() in hint or p["name"].casefold() in hint or hint in p["name"].casefold():
                return p
    best, best_score = None, 0
    for p in all_projects:
        score = 0
        if p["id"].casefold() in low:
            score += 6
        for part in re.split(r"[·\s\-_/]+", p["name"]):
            part = part.strip()
            if len(part) >= 2 and part.casefold() in low:
                score += 5
        for ch in p.get("chapters", []):
            if len(ch["title"]) >= 2 and ch["title"].casefold() in low:
                score += 2
        for n in p["nodes"]:
            if n["id"].casefold() in low:
                score += 5
            if len(n["title"]) >= 2 and n["title"].casefold() in low:
                score += 4
        if score > best_score:
            best, best_score = p, score
    return best if best_score >= 4 else None


def match_node(text, project, explicit_node=None):
    if explicit_node:
        for n in project["nodes"]:
            if n["id"] == explicit_node or n["title"] == explicit_node:
                return n
        return None
    low = (text or "").casefold()
    # Explicit "知识点" line
    m = re.search(r"(?:知识点|小节|节点|考点)\s*[：:]\s*([^\n。]+)", text or "")
    focus_zone = m.group(1).casefold() if m else ""
    best, best_score = None, 0
    for n in project["nodes"]:
        score = 0
        nid = n["id"].casefold()
        title = n["title"].casefold()
        if focus_zone:
            if nid in focus_zone or title in focus_zone:
                score += 12
        if re.search(rf"(?<![a-z0-9_-]){re.escape(nid)}(?![a-z0-9_-])", low):
            score += 8
        if len(title) >= 2 and title in low:
            score += 7
        else:
            # Partial token overlap for Chinese titles (2-char bigrams / segments)
            parts = [w for w in re.split(r"[与和及、·\s/（）()]+", title) if len(w) >= 2]
            hits = sum(1 for w in parts if w in low)
            if hits:
                score += hits * 3
        if n["chapter"].casefold() in low:
            score += 1
        if score > best_score:
            best, best_score = n, score
    if best and best_score >= 3:
        return best
    # Fallback to chapter match if chapter explicitly mentioned
    for ch in project.get("chapters", []):
        if len(ch["title"]) >= 2 and ch["title"].casefold() in low:
            # Prefer unmastered/focus topic in that chapter
            ch_nodes = [n for n in project["nodes"] if n["chapter"] == ch["title"]]
            return next((n for n in ch_nodes if n["id"] == project.get("focus")), ch_nodes[0])
    return None


def extract_score(text):
    """Extract normalized 0-100 score and raw score string if present."""
    # Prefer explicit percentage / 分 first when unambiguous
    m_pct = _SCORE_PCT_RE.search(text or "")
    m_ratio = _SCORE_RATIO_RE.search(text or "")
    if m_ratio:
        a, b = int(m_ratio.group(1)), int(m_ratio.group(2))
        if 0 <= a <= b and 1 <= b <= 100 and b != 10:
            # Avoid misreading "1/10课" or "4/5章" as a quiz score
            span_end = m_ratio.end()
            tail = (text or "")[span_end : span_end + 3]
            if not re.match(r"\s*[章课节个题页组次项]", tail):
                return round(a * 100.0 / b, 2), f"{a}/{b}"
        elif 0 <= a <= b and 1 <= b <= 100:
            span_end = m_ratio.end()
            tail = (text or "")[span_end : span_end + 3]
            if not re.match(r"\s*[章课节个页组次项]", tail):
                return round(a * 100.0 / b, 2), f"{a}/{b}"
    if m_pct:
        val = float(m_pct.group(1))
        if 0 <= val <= 100:
            return val, m_pct.group(0).strip()
    return None, None


_FORMULA_DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", re.DOTALL)
_FORMULA_INLINE_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]{3,220}?)(?<!\\)\$|\\\((.+?)\\\)")
_MATH_TOKEN_RE = re.compile(
    r"(\\[A-Za-z]+|[=<>≤≥≠≈±×·∑∫√]|[_^]\{?[\w+-]+\}?|\b(?:det|rank|tr|lim|sin|cos|log|ln)\b|\|[A-Za-zλ\-\s]+\|)"
)
_PLAIN_EQ_RE = re.compile(
    r"(?:^|[，。；;\n\s])((?:[\u4e00-\u9fa5A-Za-z0-9()（）]{2,16}[：:])?\s*"
    r"(?:det\s*\([^)\n]{1,30}\)|\|[^|\n]{2,24}\||[A-Za-zλ]\s*(?:\^\{?-?1\}?|\*|T)?(?:\s*[A-Za-zλ]\s*(?:\^\{?-?1\}?|\*|T)?){0,3})\s*"
    r"(?:=|<=|>=|≤|≥|≠)\s*[^\n，。；;]{1,50})"
)


def extract_formulas_from_text(text):
    """Automatically capture LaTeX ($...$, $$...$$, \\(...\\), \\[...\\]) and key math equations, deduplicated."""
    if not text:
        return []
    found = []
    seen = set()

    def add_formula(raw_latex, match_start, explicit_name=""):
        latex = re.sub(r"\s+", " ", (raw_latex or "").strip())
        if len(latex) < 3 or len(latex) > 480:
            return
        # Reject plain currency like "$100" or "$3.5"
        if re.fullmatch(r"[\d.,\s]+", latex):
            return
        if not _MATH_TOKEN_RE.search(latex):
            return
        key = re.sub(r"\s+", "", latex)
        if key in seen:
            return
        seen.add(key)

        name = explicit_name.strip()
        if not name:
            # Look backwards up to 36 chars on the same line for a Chinese/English formula title
            prefix = text[max(0, match_start - 36) : match_start]
            last_line = prefix.splitlines()[-1] if prefix else ""
            m_lbl = re.search(r"([\u4e00-\u9fa5A-Za-z0-9·\-（）()]{2,24})\s*[：:为是]\s*$", last_line.strip())
            if m_lbl:
                name = m_lbl.group(1).strip()
        if not name:
            name = f"关键公式 #{len(found) + 1}"

        # Look slightly ahead for symbol/usage explanation in parentheses or after "其中"/"适用于"
        tail = text[match_start : min(len(text), match_start + len(raw_latex) + 120)]
        readable, usage = "", ""
        m_rd = re.search(r"(?:其中|符号说明[：:]?)\s*([^。\n；;]{4,120})", tail)
        if m_rd:
            readable = m_rd.group(1).strip()
        m_us = re.search(r"(?:仅?适用[于]?|前提[：:]?|注意[：:]?)\s*([^。\n；;]{4,120})", tail)
        if m_us:
            usage = m_us.group(1).strip()

        found.append(dict(name=name[:80], latex=latex, readable=readable[:280], usage=usage[:280]))

    for m in _FORMULA_DISPLAY_RE.finditer(text):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        add_formula(body, m.start())

    # Remove display blocks before scanning inline $...$ so we don't double-capture
    masked = _FORMULA_DISPLAY_RE.sub(lambda m: " " * (m.end() - m.start()), text)
    for m in _FORMULA_INLINE_RE.finditer(masked):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        add_formula(body, m.start())

    # Fallback: plain-text key equations when no LaTeX delimiters were used
    if len(found) < 4:
        for m in _PLAIN_EQ_RE.finditer(masked):
            chunk = m.group(1).strip()
            exp_name = ""
            if "：" in chunk or ":" in chunk:
                parts = re.split(r"[：:]", chunk, maxsplit=1)
                if len(parts[0].strip()) <= 20 and not _MATH_TOKEN_RE.search(parts[0]):
                    exp_name, chunk = parts[0].strip(), parts[1].strip()
            # Avoid matching simple field labels like "score=90" or "seq=1"
            if re.match(r"^(?:score|seq|id|version|status|date|count|node)\s*=", chunk, re.IGNORECASE):
                continue
            add_formula(chunk, m.start(), explicit_name=exp_name)
            if len(found) >= 6:
                break

    return found[:8]


def extract_errors_from_text(text, node_id):
    """Extract structured personal error patterns from marked or natural learning text."""
    errors = []
    if not text or not node_id:
        return errors

    # Check explicit marked fields first
    cat_m = re.search(r"(?:错因类别|错因标签|错误类型)\s*[：:]\s*([^\n]+)", text)
    sym_m = re.search(r"(?:错因|第一处错因|踩坑表现|薄弱点|错误原因|错题)\s*[：:]\s*([^\n]+)", text)
    tip_m = re.search(r"(?:避坑口诀|正确思路|订正|改进方法|注意点)\s*[：:]\s*([^\n]+)", text)

    if sym_m:
        symptom = sym_m.group(1).strip().rstrip("。")
        if symptom and symptom not in ("无", "暂无", "无明显错因", "-"):
            raw_cats = [c.strip() for c in re.split(r"[、,，;；]+", cat_m.group(1))] if cat_m else []
            cat = next((c for c in raw_cats if c), None) or classify_error_category(symptom)
            tip = tip_m.group(1).strip() if tip_m else _ERROR_RULE_TIPS.get(cat, "")
            errors.append(
                dict(
                    node=node_id,
                    category=cat[:32],
                    symptom=symptom[:280],
                    tip=tip[:280],
                    status="active",
                )
            )
            return errors

    # Natural dialogue scan: split into sentences and pick concrete mistake descriptions
    if not _ERROR_TRIGGER_RE.search(text):
        return errors
    sentences = [s.strip() for s in re.split(r"[\n。！？；;]+", text) if len(s.strip()) >= 4]
    seen_cats = set()
    for sent in sentences:
        if not _ERROR_TRIGGER_RE.search(sent):
            continue
        # Ignore pure negation ("没有错误", "无错因")
        if re.search(r"(没有错|无错因|全对无误|零失误|暂无薄弱)", sent):
            continue
        cat = classify_error_category(sent)
        if cat in seen_cats:
            continue
        seen_cats.add(cat)
        cleaned = re.sub(r"^[-*•\d.\s]+", "", sent).strip()
        errors.append(
            dict(
                node=node_id,
                category=cat,
                symptom=cleaned[:280],
                tip=_ERROR_RULE_TIPS.get(cat, ""),
                status="active",
            )
        )
        if len(errors) >= 3:
            break
    return errors


def _summarize_note(text, fallback):
    lines = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or s == MARKER or s.startswith("#"):
            continue
        s = re.sub(r"^[-*•]\s*", "", s)
        lines.append(s)
    joined = "；".join(lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    if not joined:
        return fallback
    return joined[:260] + ("…" if len(joined) > 260 else "")


def extract_record(
    text,
    all_projects,
    explicit_project=None,
    explicit_node=None,
    mode="smart",
    platform=None,
    capture_mode="auto_agent",
    default_date=None,
    external_id=None,
):
    """
    Parse either a 【学习小结】 block or natural learning text into a candidate ledger event.
    Returns None if the text is not actionable learning evidence (e.g. casual chat or unmatched in marked mode).
    """
    raw = (text or "").strip()
    if not raw:
        return None
    is_marked = raw.lstrip().startswith(MARKER) or (MARKER in raw[:40])
    if mode == "marked" and not is_marked:
        return None

    # Anti-noise guard for unmarked smart mode: reject dev/engineering logs, prompt dumps, and non-learning chat
    if not is_marked:
        if len(raw) > 2500:
            return None
        if "<USER_REQUEST>" in raw or "AGENTS.md" in raw or "SKILL.md" in raw or "unittest" in raw:
            return None
        if len(_DEV_NOISE_RE.findall(raw)) >= 2:
            return None
        if not _LEARNING_CONTEXT_RE.search(raw):
            return None

    project = match_project(raw, all_projects, explicit_project=explicit_project)
    if not project:
        return None

    node = match_node(raw, project, explicit_node=explicit_node)
    score, raw_score = extract_score(raw)
    has_finish = bool(_FINISH_RE.search(raw))
    has_practice = bool(_PRACTICE_RE.search(raw))
    has_quiz = bool(_QUIZ_RE.search(raw))
    is_independent = bool(_INDEPENDENT_RE.search(raw)) and not bool(_ASSISTED_RE.search(raw))
    has_error_signal = bool(_ERROR_TRIGGER_RE.search(raw))

    # Reject non-learning casual noise in smart mode when no evidence markers exist
    if not is_marked and not any((score is not None, has_finish, has_practice, has_quiz, has_error_signal)):
        return None

    # Check chapter-level progress ("前四章学完")
    prog_m = _PROGRESS_RE.search(raw)
    event_date = extract_date(raw, fallback=default_date)
    fields = {}
    if platform:
        fields["platform"] = platform
    if capture_mode:
        fields["capture_mode"] = capture_mode

    # Decide event kind honestly (never fabricate mastery without independent assessment)
    kind = None
    target_node = node["id"] if node else None
    if score is not None and target_node and (is_independent or (has_quiz and not _ASSISTED_RE.search(raw))):
        kind = "verify" if "验证" in raw or "复测" in raw else "quiz"
        task_m = re.search(r"(?:题号|任务号|task[_\s-]?id)\s*[：:]\s*([A-Za-z0-9_.:-]+)", raw, re.IGNORECASE)
        task_id = task_m.group(1) if task_m else f"auto-{event_date}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:6]}"
        fields["node"] = target_node
        fields["score"] = score
        fields["task_id"] = task_id
    elif prog_m and not target_node and project.get("chapters"):
        cnt = _parse_int_cn(prog_m.group(1))
        unit = prog_m.group(2)
        chapters = project["chapters"]
        if cnt is not None and 1 <= cnt <= len(chapters) and unit == "章":
            kind = "progress"
            fields.update(
                by="stage",
                unit="章",
                completed=cnt,
                current=chapters[cnt]["title"] if cnt < len(chapters) else None,
            )
    if kind is None:
        if has_error_signal and not has_finish and target_node and not (has_practice and not is_marked):
            kind = "review"
            fields["node"] = target_node
        elif has_finish and target_node and not _ASSISTED_RE.search(raw):
            kind = "finish"
            fields["node"] = target_node
        elif has_practice and target_node:
            kind = "practice"
            fields["node"] = target_node
        elif has_error_signal and target_node:
            kind = "review"
            fields["node"] = target_node
        elif target_node:
            kind = "read"
            fields["node"] = target_node
        else:
            kind = "checkpoint"

    # Extract concrete error patterns when errors/mistakes are mentioned
    err_node = target_node or project.get("focus") or (project["nodes"][0]["id"] if project["nodes"] else None)
    extracted_errors = extract_errors_from_text(raw, err_node) if (has_error_signal or (score is not None and score < 80)) else []
    if extracted_errors and kind not in {"create", "replan", "pause", "resume", "goal"}:
        fields["errors"] = extracted_errors

    # Auto-capture formulas (LaTeX $...$, $$...$$, \(...\), \[...\], key equations) into matched topic
    extracted_formulas = extract_formulas_from_text(raw) if target_node else []
    if extracted_formulas and kind not in {"create", "replan", "pause", "resume", "goal"}:
        fields["formulas"] = extracted_formulas

    note = _summarize_note(raw, fallback=f"{project['name']} 学习记录")
    if raw_score and raw_score not in note:
        note = f"{note}（原始成绩 {raw_score}）"

    # Enforce monotonic date rule cleanly without dropping historical records
    latest_date = project["history"][-1]["date"] if project.get("history") else None
    if latest_date and event_date < latest_date:
        note = f"[原日期 {event_date}] {note}"
        event_date = max(latest_date, date.today().isoformat())
        if event_date > date.today().isoformat():
            event_date = date.today().isoformat()

    source_id = external_id or f"fp:{content_fingerprint(project['id'], raw)}"
    return dict(
        project_id=project["id"],
        project_name=project["name"],
        node_id=target_node,
        node_title=node["title"] if node else None,
        chapter=node["chapter"] if node else None,
        kind=kind,
        date=event_date,
        note=note,
        source_id=source_id,
        fields=fields,
        errors_count=len(extracted_errors),
        formulas_count=len(extracted_formulas),
        is_marked=is_marked,
    )


def extract_from_messages(messages, all_projects, explicit_project=None, mode="smart", platform=None, capture_mode="nightly_sync"):
    """Extract candidate records from a chronological list of {id, timestamp, role, text} dicts."""
    results = []
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        text = msg.get("text") or msg.get("content") or ""
        if not isinstance(text, str) or len(text.strip()) < 6:
            continue
        msg_id = msg.get("id") or msg.get("message_id")
        ts = msg.get("timestamp") or msg.get("date") or ""
        default_day = extract_date(str(ts)) if ts else date.today().isoformat()
        rec = extract_record(
            text,
            all_projects,
            explicit_project=explicit_project,
            mode=mode,
            platform=platform or msg.get("platform"),
            capture_mode=capture_mode,
            default_date=default_day,
            external_id=f"{platform or 'msg'}:{msg_id}" if msg_id else None,
        )
        if rec:
            rec["raw_text"] = text
            rec["external_id"] = msg_id
            results.append(rec)
    return results
