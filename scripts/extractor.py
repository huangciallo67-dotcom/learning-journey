"""Smart dual-mode learning extractor (marked summary + natural dialogue) with strict fingerprinting."""
import hashlib
import re
from datetime import date, datetime
from pathlib import Path

from ledger import (
    atomic,
    classify_error_category,
    encode,
    read,
)

MARKER = "【学习小结】"

_CHINESE_NUMS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    "十一": 11, "十二": 12, "两": 2,
}

_FINISH_RE = re.compile(r"学完|复习完|完成学习|已完成(?:本节|本课|这[一节课章]|学习)|通过验收")
_NEGATIVE_FINISH = re.compile(r"(?:没(?:有)?|未(?:能)?|不曾|并非|不算|不代表)\s*(?:全部|完全|真正|独立|能)?(?:学完|完成|复习完|通过验收)")
_PROGRESS_RE = re.compile(
    r"(?:学完|完成|复习完)(?:了)?\s*前\s*([一二两三四五六七八九十\d]+)\s*章"
    r"|前\s*([一二两三四五六七八九十\d]+)\s*章\s*(?:内容)?(?:都|已经|已|全部|也|均|就|\s)*(?:学完|复习完|完成学习|已完成)"
)
_PRACTICE_RE = re.compile(
    r"(练习|习题|例题|手算|刷题|写了?\d+道题?|批改|订正|课后作业|演练|独立重写|独立写代码|自测题|完整打卡|已打卡|提交了?作业)"
)
_QUIZ_RE = re.compile(r"测验|小测|自测|复测|独立验证|闭卷|考了|得分|答对|随堂测")
_PLAN_RE = re.compile(r"下一步|下次|明天|计划|准备(?:学|做|复习|完成)|我想|想要|目标是|争取|打算|将要|等待作答|待完成|待打卡|待练习")
_REQUEST_RE = re.compile(r"^(?:请|能否|帮我|给我|假设|如果|例如|举例|示例|接下来请)|[?？]\s*$")
_LEARNING_CONTEXT_RE = re.compile(
    r"(学完|学习|复习|预习|讲完|习题|例题|练习|刷题|闭卷|自测|复测|测验|批改|订正|错题|易错|薄弱|课件|教材|打卡|微课|复盘|选词|汉译英|词汇|小抄|巩固|阶段[一二三四五\d]|Day\s*\d+|第[一二三四五六七八九十\d]+[章课节组讲]|新手村|L00-\d+)"
)
_DEV_NOISE_RE = re.compile(
    r"(?:git\s+(?:status|diff|commit|push|pull)|unittest|pytest|\bnpm\b|\bpnpm\b|\bcargo\b|\bdocker\b|"
    r"审计报告|回归测试|架构重构|外科式|红队|控件树|跨进程|沙盒|AGENTS\.md|SKILL\.md|<USER_REQUEST>|"
    r"system\s*prompt|traceback|stack\s*trace|MCP\s*server|pull\s*request|CI/CD|endpoint|COM\s*查询|"
    r"[A-Za-z]:\\[^\s\"']+\.(?:py|ts|tsx|js|json|md|ps1|bat))"
)
_INDEPENDENT_RE = re.compile(r"闭卷|独立(?:测验|完成|作答|验算|写出|验证|复测)|脱离提示|无提示")
_ASSISTED_RE = re.compile(
    r"提示下|(?<!没)有提示|提示练习|AI\s*辅助|辅助完成|看(?:了|过)?(?:提示|答案|解析)|参考(?:了)?(?:示范|答案)|需要提示|仍需提示|照着写"
    r"|(?:未|不|没|无法|不能|非|并非)(?:能|有|算|完全)?(?:独立|闭卷)|(?:使用|用了|依赖|借助|给了|提供了)(?:.{0,6})提示"
)
_ERROR_TRIGGER_RE = re.compile(
    r"错因[：:]|错误原因[：:]|错题[：:]|踩坑|错了|答错|写错|失分|漏掉|漏了|遗漏|漏讨论|未单独讨论|混淆|粗心|跳步|格式不规范|缺少.*过程|不会独立写|薄弱点[：:]|仍需提示|扣分"
)
_SCORE_RE = re.compile(
    r"(?:得分|分数|成绩(?:与题号)?|考了|拿到|评分|正确率|答对|做对|测验|复测|小测|验证)"
    r"[ \t]*[：:=]?[ \t]*(\d{1,3}(?:\.\d+)?)"
    r"(?:\s*/\s*(\d{1,3})(?![\d章课节页组项])|\s*(?:分(?!钟)|[%％]))"
)
_TASK_RE = re.compile(r"(?:(?<!与)题号|任务号|task[_\s-]?id)(?:[ \t]*[：:][ \t]*|[ \t]+)([A-Za-z0-9][A-Za-z0-9_.:-]*)", re.I)
_DATE_ISO_RE = re.compile(r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)")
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
    data = read(path)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise ValueError("去重记录损坏，请先核对备份，未覆盖原文件")
    return data


def is_duplicate(root, project, text, external_id=None, source_id=None):
    """The event log is authoritative even if an auxiliary fingerprint write failed."""
    pid = project["id"]
    digests = {e["source_digest"] for e in project.get("history", []) if e.get("source_digest")}
    candidates = {content_hash(pid, text), content_fingerprint(pid, text, external_id)}
    for sid in (source_id, external_id, "fp:" + content_fingerprint(pid, text)):
        if sid:
            candidates.add(hashlib.sha256(str(sid).strip().encode("utf-8")).hexdigest())
    store = load_fingerprints(root)["items"]
    return bool(candidates & digests) or any(store.get(k, {}).get("project") == pid for k in candidates)


def remember_fingerprint(root, project_id, text, external_id=None, seq=None):
    store = load_fingerprints(root)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    keys = [content_hash(project_id, text), content_fingerprint(project_id, text, external_id)]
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
        elif score == best_score:
            best = None
    return best if best_score >= 4 else None


def match_node(text, project, explicit_node=None):
    if explicit_node:
        for n in project["nodes"]:
            if n["id"] == explicit_node or n["title"] == explicit_node:
                return n
        return None
    low = (text or "").casefold()
    # A supplied topic field takes precedence over incidental mentions in notes.
    m = re.search(r"(?:知识点|小节|节点|考点)(?:\s*ID)?[ \t]*[：:][ \t]*([^\n。，,；;]+)", text or "", re.I)
    focus_zone = m.group(1).casefold() if m else ""
    best, best_score = None, 0
    for n in project["nodes"]:
        score = 0
        nid = n["id"].casefold()
        title = n["title"].casefold()
        if focus_zone:
            if re.search(rf"(?<![a-z0-9_-]){re.escape(nid)}(?![a-z0-9_-])", focus_zone) or title in focus_zone:
                score += 20
            else:
                continue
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
        elif score == best_score:
            best = None
    if best and best_score >= 3:
        return best
    # A chapter name does not tell us which topic was completed.
    return None


def extract_score(text):
    """Take one actual score. Do not add together fractions, times or chapter counts."""
    scores = list(_SCORE_RE.finditer(text or ""))
    if len(scores) != 1:
        return None, None
    match = scores[0]
    value = float(match[1])
    maximum = int(match[2]) if match[2] is not None else 100
    if not 0 <= value <= maximum or not maximum:
        return None, None
    return round(value * 100 / maximum, 2), match[0].strip()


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

    # Only attach a concrete mistake. A blank or "无" must not consume the next field.
    def field(names, limit):
        found = re.search(rf"(?:{names})[ \t]*[：:][ \t]*([^\n；;]*)", text)
        value = found[1].strip().rstrip("。") if found else ""
        return "" if value in {"无", "暂无", "无明显错因", "无错误", "-", "无误", "没有"} else value[:limit]

    symptom = field("错因|第一处错因|踩坑表现|薄弱点|错误原因|错题", 280)
    if symptom:
        raw_cat = field("错因类别|错因标签|错误类型", 32)
        cat = re.split(r"[、,，]", raw_cat)[0].strip() or classify_error_category(symptom)
        return [dict(
            node=node_id, category=cat, symptom=symptom, status="active",
            tip=field("避坑口诀|改进方法|注意点", 280) or _ERROR_RULE_TIPS.get(cat, ""),
            trigger_case=field("场景|具体题型|触发场景", 240),
            wrong_example=field("具体错法|错例|错误步骤", 400),
            correct_approach=field("正确步骤|正确思路|订正|正解", 400),
            formula_latex=field("相关公式|错题公式", 500),
        )]
    if re.search(r"(?:错因|踩坑表现|薄弱点|错误原因|错题)[ \t]*[：:]", text):
        return []

    # Natural dialogue scan: split into sentences and pick concrete mistake descriptions
    if not _ERROR_TRIGGER_RE.search(text):
        return errors
    sentences = [s.strip() for s in re.split(r"[\n。！？；;]+", text) if len(s.strip()) >= 4]
    seen_cats = set()
    for sent in sentences:
        if not _ERROR_TRIGGER_RE.search(sent):
            continue
        # Ignore pure negation ("没有错误", "无错因")
        if re.search(r"(没有错|没有混淆|无错因|全对无误|全部正确|零失误|暂无薄弱|不要|避免|注意别|容易犯)", sent):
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
    allow_code_paths=False,
):
    """
    Parse either a 【学习小结】 block or natural learning text into a candidate ledger event.
    Returns None if the text is not actionable learning evidence (e.g. casual chat or unmatched in marked mode).
    """
    raw = (text or "").strip()
    is_marked = raw.startswith(MARKER)
    if not raw or (mode == "marked" and not is_marked):
        return None
    if (MARKER in raw and not is_marked) or "YYYY-MM-DD" in raw or "<学科名" in raw:
        return None
    # Keep plans in the note, but never use them as evidence of a completed activity.
    evidence = _PLAN_RE.split(raw.removeprefix(MARKER), maxsplit=1)[0].strip()
    if not evidence or _REQUEST_RE.search(evidence) or re.search(r"已推送|尚未作答|未提交|待提交", evidence):
        return None
    reading = bool(re.search(r"已讲解|读完了?|已阅读|看完了?|预习了|学到了?|学习了|复习了", evidence))
    if not is_marked:
        if len(raw) > 2500 or any(t in raw for t in ("<USER_REQUEST>", "AGENTS.md", "SKILL.md", "unittest")):
            return None
        if not allow_code_paths and len(_DEV_NOISE_RE.findall(raw)) >= 2:
            return None
        if not (reading or _LEARNING_CONTEXT_RE.search(evidence)):
            return None

    project = match_project(evidence, all_projects, explicit_project=explicit_project)
    if not project:
        return None
    node = match_node(evidence, project, explicit_node=explicit_node)
    if explicit_node and not node:
        return None

    event_date = extract_date(evidence, fallback=default_date)
    fields = {}
    if platform:
        fields["platform"] = platform
    if capture_mode:
        fields["capture_mode"] = capture_mode

    # Explicit course coverage is not a statement about the next chapter's first topic.
    progress = _PROGRESS_RE.search(evidence)
    assisted = bool(_ASSISTED_RE.search(evidence))
    complete = bool(_FINISH_RE.search(evidence)) and not _NEGATIVE_FINISH.search(evidence)
    practice = bool(_PRACTICE_RE.search(evidence))
    assessment = bool(_QUIZ_RE.search(evidence))
    score, raw_score = extract_score(evidence)
    tasks = _TASK_RE.findall(evidence)
    independent = bool(_INDEPENDENT_RE.search(evidence)) and not assisted
    if capture_mode == "nightly_sync":
        # Bound conversations require evidence, not a bare grade in a response.
        independent = independent and bool(re.search(r"(?:作答摘要|我的答案|答题过程|解题步骤|作答)[：:][ \t]*(?!无\s*$)\S", evidence)
                                           and re.search(r"(?:评分依据|批改依据|得分依据|扣分原因)[：:][ \t]*(?!无\s*$)\S", evidence))
    target_node = node["id"] if node and not progress else None
    extracted_errors = extract_errors_from_text(evidence, target_node)
    if not is_marked and not (complete or practice or score is not None or extracted_errors or progress or (reading and node)):
        return None

    kind = "checkpoint"
    if progress and not assisted and not _NEGATIVE_FINISH.search(evidence):
        count = _parse_int_cn(progress[1] or progress[2])
        stages = list(dict.fromkeys(n["stage"] for n in project["nodes"]))
        chapters = [ch["title"] for ch in project["chapters"]]
        if stages == chapters and count and 1 <= count <= len(stages):
            kind = "progress"
            fields.update(by="stage", unit="章", completed=count,
                          current=stages[count] if count < len(stages) else None)
    elif target_node:
        fields["node"] = target_node
        if independent and score is not None and len(tasks) == 1:
            kind = "verify" if "验证" in evidence or "复测" in evidence else "quiz"
            fields.update(score=score, task_id=tasks[0].rstrip(".:"))
        elif complete and not assisted:
            kind = "finish"
        elif practice or (assessment and score is not None):
            kind = "practice"
        elif extracted_errors:
            kind = "review"
        else:
            kind = "read"
    if extracted_errors:
        fields["errors"] = extracted_errors

    # Auto-capture formulas (LaTeX $...$, $$...$$, \(...\), \[...\], key equations) into matched topic
    extracted_formulas = extract_formulas_from_text(evidence) if target_node else []
    if extracted_formulas and kind not in {"create", "replan", "pause", "resume", "goal"}:
        fields["formulas"] = extracted_formulas

    note = _summarize_note(raw, fallback=f"{project['name']} 学习记录")
    if raw_score and raw_score not in note:
        note = f"{note}（原始成绩 {raw_score}）"

    # Enforce monotonic date rule cleanly without dropping historical records
    latest_date = project["history"][-1]["date"] if project.get("history") else None
    if latest_date and event_date < latest_date:
        # A late note is useful context but cannot change a newer test result.
        note = f"[原日期 {event_date}] {note}"
        kind = "checkpoint"
        fields = {k: v for k, v in fields.items() if k in {"platform", "capture_mode"}}
        target_node = None
        extracted_errors, extracted_formulas = [], []
        event_date = date.today().isoformat()

    source_id = external_id or f"fp:{content_fingerprint(project['id'], raw)}"
    return dict(
        project_id=project["id"],
        project_name=project["name"],
        node_id=target_node,
        node_title=node["title"] if target_node else None,
        chapter=node["chapter"] if target_node else None,
        kind=kind,
        date=event_date,
        note=note,
        source_id=source_id,
        fields=fields,
        errors_count=len(extracted_errors),
        formulas_count=len(extracted_formulas),
        is_marked=is_marked,
    )


def _dialogue_evidence(messages, idx, text, projects, project_id):
    """Use immediate neighbours only. Never store a transcript as a contextual answer."""
    msg = messages[idx]
    prev = messages[idx - 1] if idx else {}
    if not isinstance(prev, dict):
        prev = {}
    prior = prev.get("text") or prev.get("content") or ""
    if not isinstance(prior, str):
        prior = ""
    if re.search(r"不要(?:记录|保存|同步)|别(?:记|存)|不用记录", text + (prior if msg.get("role") == "assistant" else "")):
        return None
    if msg.get("role") == "assistant":
        # A standalone tutor recap is a note, not proof of completion or a grade.
        if (len(text) <= 400 and re.search(r"^(今天|本次|本节|这次).{0,8}(复习|学习)", text)
                and re.search(r"已完成|完成习题|做了|已提交", text) and not _PLAN_RE.search(text)):
            project = match_project(text, projects, project_id)
            node = match_node(text, project) if project else None
            if node and node["title"] in text:
                return f"已讲解{node['title']}，助手复盘提及练习，待核实。"
        # A lesson requested by the learner can only produce a reading record.
        if (prev.get("role") != "user" or not re.search(r"讲解|讲讲|解释一下|继续学习|教我", prior)
                or len(text) < 60 or not re.search(r"定义|例如|举例|例题|步骤|原理|公式|示例", text)):
            return None
        project = match_project(prior, projects, project_id)
        node = match_node(prior, project) if project else None
        if not node or node["title"] not in text or node["title"] not in prior:
            return None
        return f"已讲解{node['title']}，未核实作答。"
    if re.fullmatch(r"(?:我选|答案是|选)?\s*([A-Ha-h]|\d{1,6})[。.!]?", text):
        if prev.get("role") != "assistant" or not re.search(r"请选择|选择题|选哪|[?？]|第.{1,5}题", prior):
            return None
        project = match_project(prior, projects, project_id)
        node = match_node(prior, project) if project else None
        if not node or node["title"] not in prior:
            return None
        return f"{node['title']}练习已作答，未核实正误。"
    if re.search(r"^(?:请|帮我|给我|能不能|可以|想要|继续|现在开始|我要|教我|讲讲|来一)"
                 r"|(?:没|未|别|不)(?:有|做|开始|完成|进行|想|能)?(?:练习|学到|看完|复习|预习|读完|学习)"
                 r"|(?:朋友|同学|别人|老师)(?:今天|刚刚|已经|说他|说她)*(?:学完|做完|练习)", text):
        return None
    return text


def extract_from_messages(messages, all_projects, explicit_project=None, mode="smart", platform=None, capture_mode="nightly_sync"):
    """Extract candidate records from a chronological list of {id, timestamp, role, text} dicts."""
    results = []
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict) or msg.get("role", "user") not in ("user", "assistant"):
            continue
        text = msg.get("text") or msg.get("content") or ""
        if not isinstance(text, str) or not text.strip():
            continue
        text = text.strip()
        original = text
        if re.search(r"不要(?:记录|保存|同步)|别(?:记|存)|不用记录", text):
            continue
        if mode == "smart" and not text.startswith(MARKER):
            text = _dialogue_evidence(messages, idx, text, all_projects, explicit_project)
            if not text:
                continue
        msg_id = str(msg["id"]) if msg.get("id") is not None else msg.get("message_id")
        ts = msg.get("timestamp") or msg.get("date") or ""
        try:
            local_date = datetime.fromisoformat(str(ts)).astimezone().date()
            default_day = min(local_date, date.today()).isoformat()
        except (ValueError, OverflowError):
            default_day = extract_date(str(ts))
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
            if text != original and "助手复盘提及练习" in text:
                rec.update(kind="checkpoint", node_id=None, node_title=None, chapter=None)
                rec["fields"].pop("node", None)
            # Distinct short answers to different questions must not collapse into one.
            if text != original:
                rec["raw_text"] = text + " " + str(msg_id or idx)
            else:
                rec["raw_text"] = text
            rec["external_id"] = msg_id
            results.append(rec)
    return results
