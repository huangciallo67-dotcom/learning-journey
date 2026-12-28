"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
$("template-note")?.remove();

const NODE_COLORS = {
  not_started: "#7b8d89",
  learning: "#2b6ca3",
  practiced: "#6b52a3",
  mastered: "#136456",
  needs_review: "#c9462d"
};
const MASTERY_STYLE = {
  unassessed: ["待测", "pill-slate"],
  weak: ["薄弱", "pill-coral"],
  needs_review: ["需复习", "pill-amber"],
  mastered: ["已掌握", "pill-green"]
};
const STUDY_STYLE = {
  not_started: ["未开始", "pill-slate"],
  in_progress: ["学习中", "pill-blue"],
  completed: ["已学完", "pill-green"]
};
const ERR_STATUS_STYLE = {
  active: ["活跃易错", "pill-coral"],
  improving: ["改善中", "pill-amber"],
  resolved: ["已解决", "pill-green"]
};

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};
function svgEl(tag, attrs, parent, text) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) s.setAttribute(k, String(v));
  if (text != null) s.textContent = text;
  if (parent) parent.append(s);
  return s;
}
function pill(text, cls) { return el("span", text, "pill " + cls); }
function dot(status) {
  const d = el("i", null, "dot");
  d.style.background = NODE_COLORS[status] || "#7b8d89";
  return d;
}

let toastTimer;
function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 2400);
}
async function copyText(text, title = "复制提示词") {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      showToast("已复制到剪贴板 ✓");
      return;
    }
  } catch (_) {}
  const dlg = $("copy-dialog");
  $("dialog-title").textContent = title;
  const ta = dlg.querySelector("textarea");
  ta.value = text;
  dlg.showModal();
  ta.focus();
  ta.select();
}

function daysBetween(dateStr, todayStr) {
  if (!dateStr || !todayStr) return 0;
  const a = new Date(dateStr + "T00:00:00");
  const b = new Date(todayStr + "T00:00:00");
  return Math.max(0, Math.round((b - a) / 86400000));
}

function summaryRequest(project, nodeId) {
  const topic = nodeId ? "知识点：" + nodeId + "。" : "写明知识点。";
  return "批改回复请以【学习小结】开头，分行写明日期和下列信息。\n项目：" + project + "\n" + topic +
    "\n说明是否独立，列出作答摘要、评分依据和第一处错因。仅对实际测验填写题号与得分，没有证据的字段留空。最后写下一步。";
}

function buildErrorPrompt(projName, ep) {
  const wrongText = ep.wrong_example || "待下次练习补充具体错例";
  return [
    `我正在复习「${projName}」的【${ep.chapter} · ${ep.topic_title}】，需要针对我的个人易错点进行靶向纠错训练：`,
    `- 错因类别：${ep.category}`,
    ep.trigger_case ? `- 具体题型/场景：${ep.trigger_case}` : "",
    `- 我的具体踩坑表现：${ep.symptom}`,
    `- 当时错法/典型错例：${wrongText}`,
    ep.correct_approach ? `- 正确步骤/判断标准：${ep.correct_approach}` : "",
    ep.tip ? `- 避坑口诀：${ep.tip}` : "",
    ep.formula_latex ? `- 相关公式（LaTeX）：${ep.formula_latex}` : "",
    `- 历史踩坑次数：${ep.repeat_count} 次（当前状态：${data.error_statuses[ep.status] || ep.status}）`,
    "",
    "请按以下要求出题与批改：",
    "1. 针对上述具体题型与易错步骤设计 2～3 道由浅入深的变式题（专门埋入我容易栽跟头的边界/符号/参数陷阱）。",
    "2. 一次只出 1 道题，不要提前给答案或解析，等我独立作答后再逐行批改。",
    "3. " + summaryRequest(ep.project_id || projName, ep.node)
  ].filter(Boolean).join("\n");
}

// =========================================================================
// 100% Offline Pure-DOM LaTeX Math & Matrix Renderer (Zero External CDN)
// =========================================================================
const MATH_SYMS = {
  alpha:"α",beta:"β",gamma:"γ",delta:"δ",epsilon:"ε",varepsilon:"ε",zeta:"ζ",eta:"η",theta:"θ",
  iota:"ι",kappa:"κ",lambda:"λ",mu:"μ",nu:"ν",xi:"ξ",pi:"π",rho:"ρ",sigma:"σ",tau:"τ",
  upsilon:"υ",phi:"φ",varphi:"φ",chi:"χ",psi:"ψ",omega:"ω",
  Gamma:"Γ",Delta:"Δ",Theta:"Θ",Lambda:"Λ",Xi:"Ξ",Pi:"Π",Sigma:"Σ",Phi:"Φ",Psi:"Ψ",Omega:"Ω",
  times:"×",cdot:"·",pm:"±",mp:"∓",div:"÷",ast:"∗",star:"⋆",circ:"∘",oplus:"⊕",otimes:"⊗",
  le:"≤",leq:"≤",ge:"≥",geq:"≥",neq:"≠",ne:"≠",approx:"≈",equiv:"≡",sim:"∼",simeq:"≃",propto:"∝",
  to:"→",rightarrow:"→",leftarrow:"←",leftrightarrow:"↔",Rightarrow:"⇒",implies:"⇒",
  Leftarrow:"⇐",Leftrightarrow:"⇔",iff:"⇔",mapsto:"↦",
  in:"∈",notin:"∉",subset:"⊂",subseteq:"⊆",supset:"⊃",supseteq:"⊇",cup:"∪",cap:"∩",
  forall:"∀",exists:"∃",infty:"∞",partial:"∂",nabla:"∇",perp:"⊥",parallel:"∥",
  dots:"…",ldots:"…",cdots:"⋯",vdots:"⋮",ddots:"⋱",langle:"⟨",rangle:"⟩",emptyset:"∅",
  "{":"{","}":"}","|":"‖",",":" ",";":" ",":":" ",quad:"  ",qquad:"    "
};
const MATH_FUNCS = new Set(["det","rank","tr","dim","ker","lim","sin","cos","tan","log","ln","exp","max","min","deg","sgn","adj"]);
const MATH_BIGOPS = { sum:"∑", prod:"∏", int:"∫", iint:"∬", lim:"lim" };
const BLACKBOARD = { R:"ℝ", C:"ℂ", N:"ℕ", Z:"ℤ", Q:"ℚ", F:"𝔽" };

function parseMath(src) {
  let i = 0;
  const n = src.length;
  function skipWs() { while (i < n && /\s/.test(src[i])) i++; }
  function readGroup() {
    skipWs();
    if (i >= n) return [];
    if (src[i] === "{") {
      i++;
      const inner = parseSeq("}");
      if (i < n && src[i] === "}") i++;
      return inner;
    }
    const atom = readAtom();
    return atom ? [atom] : [];
  }
  function readOptionalBracket() {
    skipWs();
    if (src[i] !== "[") return null;
    i++;
    const inner = parseSeq("]");
    if (i < n && src[i] === "]") i++;
    return inner;
  }
  function readCommandName() {
    i++; // skip backslash
    if (i >= n) return "";
    if (!/[A-Za-z]/.test(src[i])) return src[i++];
    const start = i;
    while (i < n && /[A-Za-z]/.test(src[i])) i++;
    return src.slice(start, i);
  }
  function parseEnvironment(env) {
    const endTag = `\\end{${env}}`;
    const endIdx = src.indexOf(endTag, i);
    const body = endIdx >= 0 ? src.slice(i, endIdx) : src.slice(i);
    i = endIdx >= 0 ? endIdx + endTag.length : n;
    const rows = body.split(/\\\\/).map(r => r.trim()).filter(Boolean).map(row =>
      row.split("&").map(cell => parseMath(cell.trim()))
    );
    return { t: "env", env, rows };
  }
  function readAtom() {
    skipWs();
    if (i >= n) return null;
    const ch = src[i];
    if (ch === "{") {
      i++;
      const nodes = parseSeq("}");
      if (i < n && src[i] === "}") i++;
      return { t: "group", nodes };
    }
    if (ch === "\\") {
      const cmd = readCommandName();
      if (cmd === "begin") {
        skipWs();
        if (src[i] === "{") {
          const endB = src.indexOf("}", i);
          const env = endB >= 0 ? src.slice(i + 1, endB).trim() : "";
          i = endB >= 0 ? endB + 1 : n;
          return parseEnvironment(env);
        }
      }
      if (cmd === "left" || cmd === "right") {
        skipWs();
        if (i < n) {
          if (src[i] === "\\") {
            const d = readCommandName();
            return { t: "sym", v: MATH_SYMS[d] || d };
          }
          const d = src[i++];
          return d === "." ? { t: "sym", v: "" } : { t: "sym", v: d };
        }
        return { t: "sym", v: "" };
      }
      if (cmd === "frac" || cmd === "dfrac" || cmd === "tfrac") {
        return { t: "frac", num: readGroup(), den: readGroup() };
      }
      if (cmd === "sqrt") {
        const idx = readOptionalBracket();
        return { t: "sqrt", idx, body: readGroup() };
      }
      if (cmd === "text" || cmd === "mathrm" || cmd === "operatorname") {
        return { t: "text", nodes: readGroup() };
      }
      if (cmd === "mathbf" || cmd === "boldsymbol" || cmd === "bm") {
        return { t: "bold", nodes: readGroup() };
      }
      if (cmd === "mathbb") {
        const g = readGroup();
        const ch0 = g[0]?.v || "";
        return { t: "sym", v: BLACKBOARD[ch0] || ch0 };
      }
      if (cmd === "overline" || cmd === "bar") {
        return { t: "over", nodes: readGroup() };
      }
      if (cmd === "xrightarrow" || cmd === "xleftarrow") {
        const below = readOptionalBracket();
        const above = readGroup();
        return { t: "xarrow", dir: cmd === "xleftarrow" ? "left" : "right", above, below };
      }
      if (cmd === "vec" || cmd === "hat" || cmd === "tilde") {
        const g = readGroup();
        const comb = cmd === "vec" ? "\u20D7" : cmd === "hat" ? "\u0302" : "\u0303";
        return { t: "accent", nodes: g, comb };
      }
      if (MATH_BIGOPS[cmd]) {
        return { t: "bigop", v: MATH_BIGOPS[cmd] };
      }
      if (MATH_FUNCS.has(cmd)) {
        return { t: "fn", v: cmd };
      }
      if (MATH_SYMS[cmd] !== undefined) {
        return { t: "sym", v: MATH_SYMS[cmd] };
      }
      return { t: "sym", v: cmd };
    }
    i++;
    if (/[A-Za-z]/.test(ch)) return { t: "var", v: ch };
    if (/[=+\-<>≤≥≠≈]/.test(ch)) return { t: "op", v: ch === "-" ? "−" : ch };
    return { t: "sym", v: ch };
  }
  function parseSeq(stopChar) {
    const out = [];
    while (i < n) {
      skipWs();
      if (i >= n || (stopChar && src[i] === stopChar)) break;
      const atom = readAtom();
      if (!atom) break;
      let sub = null, sup = null;
      while (i < n) {
        skipWs();
        if (src[i] === "_" && !sub) { i++; sub = readGroup(); }
        else if (src[i] === "^" && !sup) { i++; sup = readGroup(); }
        else break;
      }
      if (sub || sup) out.push({ t: "script", base: atom, sub, sup });
      else out.push(atom);
    }
    return out;
  }
  return parseSeq(null);
}

function renderAstNodes(nodes) {
  const frag = document.createDocumentFragment();
  for (const node of nodes || []) {
    if (node.t === "var") frag.append(el("span", node.v, "m-var"));
    else if (node.t === "op") frag.append(el("span", node.v, "m-op"));
    else if (node.t === "fn") frag.append(el("span", node.v, "m-fn"));
    else if (node.t === "sym") frag.append(document.createTextNode(node.v));
    else if (node.t === "group") {
      const s = el("span", null, "m-seq");
      s.append(renderAstNodes(node.nodes));
      frag.append(s);
    } else if (node.t === "text") {
      const s = el("span", null, "m-text");
      s.append(renderAstNodes(node.nodes));
      frag.append(s);
    } else if (node.t === "bold") {
      const s = el("span", null, "m-bold");
      s.append(renderAstNodes(node.nodes));
      frag.append(s);
    } else if (node.t === "over") {
      const s = el("span", null, "m-over");
      s.append(renderAstNodes(node.nodes));
      frag.append(s);
    } else if (node.t === "xarrow") {
      const box = el("span", null, "m-xarrow");
      if (node.above && node.above.length) {
        const top = el("span", null, "m-xarrow-top");
        top.append(renderAstNodes(node.above));
        box.append(top);
      }
      box.append(el("span", null, "m-xarrow-shaft " + node.dir));
      if (node.below && node.below.length) {
        const bot = el("span", null, "m-xarrow-bot");
        bot.append(renderAstNodes(node.below));
        box.append(bot);
      }
      frag.append(box);
    } else if (node.t === "accent") {
      const s = el("span");
      s.append(renderAstNodes(node.nodes));
      s.append(document.createTextNode(node.comb));
      frag.append(s);
    } else if (node.t === "bigop") {
      frag.append(el("span", node.v, "m-bigop-sym"));
    } else if (node.t === "frac") {
      const f = el("span", null, "m-frac");
      const num = el("span", null, "m-num");
      const den = el("span", null, "m-den");
      num.append(renderAstNodes(node.num));
      den.append(renderAstNodes(node.den));
      f.append(num, den);
      frag.append(f);
    } else if (node.t === "sqrt") {
      const w = el("span", null, "m-sqrt");
      if (node.idx) {
        const ix = el("sup", null, "m-sup");
        ix.append(renderAstNodes(node.idx));
        w.append(ix);
      }
      w.append(el("span", "√", "m-rad"));
      const b = el("span", null, "m-rad-body");
      b.append(renderAstNodes(node.body));
      w.append(b);
      frag.append(w);
    } else if (node.t === "script") {
      if (node.base.t === "bigop") {
        const bo = el("span", null, "m-bigop");
        if (node.sup) {
          const u = el("span", null, "m-bigop-lim");
          u.append(renderAstNodes(node.sup));
          bo.append(u);
        }
        bo.append(el("span", node.base.v, "m-bigop-sym"));
        if (node.sub) {
          const l = el("span", null, "m-bigop-lim");
          l.append(renderAstNodes(node.sub));
          bo.append(l);
        }
        frag.append(bo);
      } else {
        frag.append(renderAstNodes([node.base]));
        if (node.sub && node.sup) {
          const st = el("span", null, "m-subsup");
          const hi = el("span"); hi.append(renderAstNodes(node.sup));
          const lo = el("span"); lo.append(renderAstNodes(node.sub));
          st.append(hi, lo);
          frag.append(st);
        } else if (node.sup) {
          const hi = el("sup", null, "m-sup");
          hi.append(renderAstNodes(node.sup));
          frag.append(hi);
        } else if (node.sub) {
          const lo = el("sub", null, "m-sub");
          lo.append(renderAstNodes(node.sub));
          frag.append(lo);
        }
      }
    } else if (node.t === "env") {
      const wrap = el("span", null, "m-mat-wrap");
      const cols = Math.max(1, ...node.rows.map(r => r.length));
      const grid = el("span", null, "m-mat-grid" + (node.env === "cases" ? " cases" : ""));
      grid.style.gridTemplateColumns = `repeat(${cols}, auto)`;
      for (const row of node.rows) {
        for (let c = 0; c < cols; c++) {
          const cell = el("span", null, "m-seq");
          if (row[c]) cell.append(renderAstNodes(row[c]));
          grid.append(cell);
        }
      }
      if (node.env === "pmatrix") {
        wrap.append(el("span", null, "m-delim m-delim-p-l"), grid, el("span", null, "m-delim m-delim-p-r"));
      } else if (node.env === "bmatrix") {
        wrap.append(el("span", null, "m-delim m-delim-b-l"), grid, el("span", null, "m-delim m-delim-b-r"));
      } else if (node.env === "vmatrix" || node.env === "Vmatrix") {
        wrap.append(el("span", null, "m-delim m-delim-v"), grid, el("span", null, "m-delim m-delim-v"));
      } else if (node.env === "cases") {
        wrap.append(el("span", "{", "m-delim-cases"), grid);
      } else {
        wrap.append(grid);
      }
      frag.append(wrap);
    }
  }
  return frag;
}

// Unified safe inline math/superscript/subscript renderer for plain-text lists & anatomy cards
// Preserves Python snake_case identifiers (e.g. q_score, total_len) untouched.
const INLINE_MATH_RE = /(\$([^$\n]{2,120})\$)|([A-Za-z0-9α-ωΑ-ΩλΛηξαβγδτΣΠ|)\]])\^(?:\{([^}]+)\}|\(([^)]+)\)|(-?\d+|[A-Za-z*]))|([A-Za-zα-ωΑ-ΩλΛηξαβγδτΣΠ])_(?:\{([^}]+)\}|([0-9]+|[ijkmnstpq])(?![A-Za-z0-9_]))/g;

function renderRichText(text) {
  const frag = document.createDocumentFragment();
  if (!text) return frag;
  const src = String(text);
  let last = 0;
  INLINE_MATH_RE.lastIndex = 0;
  let m;
  while ((m = INLINE_MATH_RE.exec(src)) !== null) {
    if (m.index > last) frag.append(document.createTextNode(src.slice(last, m.index)));
    if (m[1]) {
      const span = el("span", null, "m-seq");
      span.append(renderAstNodes(parseMath(m[2])));
      frag.append(span);
    } else if (m[3]) {
      const base = m[3] === "R" && (m[4] || m[5] || m[6]) === "n" ? "ℝ" : m[3];
      const exp = (m[4] || m[5] || m[6] || "").replace(/-/g, "−");
      frag.append(document.createTextNode(base), el("sup", exp, "m-sup"));
    } else if (m[7]) {
      const sub = (m[8] || m[9] || "").replace(/-/g, "−");
      frag.append(document.createTextNode(m[7]), el("sub", sub, "m-sub"));
    }
    last = m.index + m[0].length;
  }
  if (last < src.length) frag.append(document.createTextNode(src.slice(last)));
  return frag;
}

function richEl(tag, text, cls) {
  const node = el(tag, null, cls);
  node.append(renderRichText(text));
  return node;
}

function renderFormulaCard(f) {
  const card = el("div", null, "formula-card");
  const isCode = typeof f.latex === "string" && f.latex.startsWith("code:");
  const rawCopy = isCode ? f.latex.slice(5).trim() : (f.latex || "");

  const head = el("div", null, "formula-card-head");
  const title = el("span", null, "formula-name");
  title.append(pill(isCode ? "语法模板" : "公式", isCode ? "pill-blue" : "pill-green"), document.createTextNode(" " + f.name));
  const btn = el("button", isCode ? "复制模板" : "复制 LaTeX", "btn-xs btn-ghost");
  btn.type = "button";
  btn.onclick = ev => {
    ev.stopPropagation();
    copyText(rawCopy, `${f.name} · ${isCode ? "代码模板" : "LaTeX 源码"}`);
  };
  head.append(title, btn);
  card.append(head);

  if (isCode) {
    card.append(el("pre", rawCopy, "formula-code"));
  } else {
    const expr = el("div", null, "formula-expr");
    const seq = el("span", null, "m-seq");
    seq.append(renderAstNodes(parseMath(rawCopy)));
    expr.append(seq);
    card.append(expr);
  }

  if (f.readable || f.usage) {
    const meta = el("div", null, "formula-meta");
    if (f.readable) {
      const s = el("span");
      s.append(el("b", "符号/说明："), renderRichText(f.readable));
      meta.append(s);
    }
    if (f.usage) {
      const s = el("span");
      s.append(el("b", "适用/易错："), renderRichText(f.usage));
      meta.append(s);
    }
    card.append(meta);
  }
  return card;
}

function renderOutlineBlock(outline) {
  const wrap = el("div", null, "outline-body");
  if (!outline) return wrap;
  const sections = [
    ["definitions", "核心定义"],
    ["theorems", "必背公式与定理"],
    ["steps", "常用解题步骤"],
    ["exam_types", "常考题型"]
  ].filter(([k]) => Array.isArray(outline[k]) && outline[k].length > 0);

  if (sections.length) {
    const cols = el("div", null, "outline-cols");
    for (const [k, label] of sections) {
      const box = el("div", null, "outline-sec");
      box.append(el("h4", label));
      const ul = el("ul");
      outline[k].forEach(item => ul.append(richEl("li", item)));
      box.append(ul);
      cols.append(box);
    }
    wrap.append(cols);
  }
  if (Array.isArray(outline.formulas) && outline.formulas.length) {
    const fl = el("div", null, "formula-list");
    outline.formulas.forEach(f => fl.append(renderFormulaCard(f)));
    wrap.append(fl);
  }
  return wrap;
}

function buildTopicPrompt(proj, node) {
  const relatedErrs = (proj.error_patterns || []).filter(e => e.node === node.id && e.status !== "resolved");
  const reqTitles = node.requires.map(k => (proj.nodes.find(x => x.id === k)?.title || k));
  return [
    `# ${proj.name} · 知识点续学与独立测验`,
    `- 章节 / 知识点：${node.chapter} / ${node.title}（${node.id}）`,
    `- 当前进度：学习 ${STUDY_STYLE[node.study_status][0]} ｜ 掌握 ${MASTERY_STYLE[node.mastery_status][0]}（独立通过 ${node.passes.length}/2 次）`,
    reqTitles.length ? `- 前置知识：${reqTitles.join("、")}` : "",
    `- 建议任务：${node.task}`,
    relatedErrs.length ? `- 重点防踩坑：${relatedErrs.map(e => `[${e.category}] ${e.symptom}`).join("；")}` : "",
    "",
    "请用中文辅导。若我已学完该点，请出一道独立测验题，不提前给答案。若我还在学习中，先讲核心直觉再出一道小练习。",
    summaryRequest(proj.id, node.id)
  ].filter(Boolean).join("\n");
}

let p = null;
let selectedProjectIdx = 0;
let selectedNodeId = null;
let top3Scope = "project";
let diagScope = "project";
let diagStatus = "all";
let diagCategory = "all";
let reportPeriod = "recent";
let treeFilter = "all";
let openChapters = new Set();
let histScope = "project";
let histLimit = 8;

const getNode = (proj, id) => proj.nodes.find(n => n.id === id);

function renderSyncHeader() {
  const st = data.sync_status;
  const meta = $("sync-meta");
  const today = new Date();
  const localDay = [today.getFullYear(), String(today.getMonth() + 1).padStart(2, "0"), String(today.getDate()).padStart(2, "0")].join("-");
  const old = localDay > data.today;
  const pending = (st?.waiting || 0) > 0;
  const issue = st && !["ok", "waiting", "duplicate"].includes(st.status);
  const flag = issue ? "同步异常" : old ? "旧快照" : pending ? "有来源待导入" : "离线快照";
  $("stamp").textContent = flag + " · " + data.today;
  $("sync-dot").className = "sync-dot" + (issue || pending ? " warn" : old || !st ? " idle" : "");
  meta.replaceChildren();
  if (st?.timestamp) {
    meta.append(el("strong", st.mode_label + " · " + st.timestamp.replace("T", " ").slice(0, 16)));
    meta.append(el("p", "新增 " + st.added + " 条记录、" + st.errors_added + " 个易错点，跳过 " + st.skipped + " 条。"));
    if (pending) {
      const names = st.waiting_platforms.join("、");
      meta.append(el("p", "有 " + st.waiting + " 个来源还在等待数据" + (names ? "（" + names + "）" : "") +
        "。这里只显示本机导入情况，无法确认网页对话是否有更新。", "sync-warning"));
    }
    if (issue) meta.append(el("p", "部分记录可能未同步。请检查本机同步日志。", "sync-warning"));
  } else {
    meta.append(el("p", "暂无同步记录。"));
  }
  meta.append(el("p", "数据截至 " + data.today + "。本页不会联网，更新后请重新生成并打开最新的 HTML 文件。", "muted"));
}

function progressBar(label, amount, value, percent, cls) {
  const box = el("div");
  const row = el("div", null, "metric-row");
  row.append(el("span", label), el("small", amount), el("b", value));
  const track = el("div", null, "track");
  const fill = el("div", null, cls);
  fill.style.width = percent + "%";
  track.append(fill);
  box.append(row, track);
  return box;
}

function renderProjectCards() {
  const wrap = $("cards");
  const chooser = $("project-switch");
  const demo = data.projects.every(proj => proj.history[0]?.note.startsWith("虚构示例"));
  $("count").textContent = demo ? "虚构示例" : data.projects.length + " 门";
  if (demo) document.title = "学习旅程 · 虚构示例";
  data.projects.forEach((item, idx) => {
    const option = el("option", item.name);
    option.value = String(idx);
    chooser.append(option);
    const theme = [["#136456", "#dff2e9"], ["#3f589c", "#eaeefe"], ["#99511d", "#fcebd9"], ["#2b6ca3", "#e6f2ff"]][idx % 4];
    const b = el("button", null, "card");
    b.type = "button";
    b.style.setProperty("--tone", theme[0]);
    b.style.setProperty("--tint", theme[1]);
    b.setAttribute("aria-controls", "workspace");
    const icon = /python/i.test(item.name) ? "</>" : /代数|数学/.test(item.name) ? "∑" : /英|语/.test(item.name) ? "Aa" : "✦";
    const top = el("div", null, "card-top");
    const titleBox = el("div", null, "card-title");
    const stage = (item.paused ? "已暂停 · " : "") + item.stage;
    const title = el("strong");
    item.name.split(" · ").forEach((part, i) => {
      if (i) title.append(el("span", " · ", "title-divider"));
      title.append(el("span", part));
    });
    titleBox.append(title, el("small", stage));
    const glyph = el("span", icon, "icon");
    glyph.setAttribute("aria-hidden", "true");
    top.append(glyph, titleBox);
    b.append(top);

    const bars = el("div", null, "dual-bars");
    const c = item.learning;
    const unit = c.unit === "个知识点" ? "点" : c.unit;
    const mastered = item.done + "/" + item.total;
    bars.append(
      progressBar(c.provisional ? "暂定已学" : "已学", c.done + "/" + c.total + " " + unit, c.percent + "%", c.percent, "fill-study"),
      progressBar("掌握", mastered + " 点", item.assessed ? item.percent + "%" : "待测", item.percent, "fill-mastery")
    );
    b.append(bars);

    const foot = el("div", null, "card-foot");
    if (item.active_errors_count) foot.append(pill("易错 " + item.active_errors_count, "pill-coral"));
    else foot.append(pill("暂无易错", "pill-green"));
    const assessed = "已测 " + item.assessed + "/" + item.total + " 点";
    foot.append(el("small", assessed));
    b.append(foot);
    b.title = item.name + " · " + stage + " · " + assessed + "，其中已掌握 " + item.done + " 点";
    b.onclick = () => {
      selectProject(idx);
      if ($("resume").getBoundingClientRect().top > window.innerHeight - 140) $("resume").scrollIntoView();
    };
    wrap.append(b);
  });
  chooser.onchange = () => {
    const section = document.querySelector("nav a.active")?.hash.slice(1) || "home";
    selectProject(Number(chooser.value));
    $(section).scrollIntoView({ behavior: "instant" });
  };
}

// Exclude administrative edits and error annotations from the resume preview.
function recentActivity(proj) {
  return proj.history.filter(e => proj.recent_seqs.includes(e.seq));
}

function showChapter(ch) {
  $("topic-search").value = "";
  treeFilter = "all";
  openChapters.add(ch.id);
  renderChapterTree();
  const target = Array.from($("chapter-tree").children).find(box => box.dataset.chapter === ch.id);
  if (!target) return;
  target.querySelector(".chapter-head").focus({ preventScroll: true });
  target.scrollIntoView({ block: "start" });
}

function renderRoute() {
  const wrap = $("route");
  wrap.replaceChildren();
  const heading = el("div", null, "route-title");
  heading.append(el("strong", "章节进度"), el("span", "已学 " + p.topic_learning.done + "/" + p.total + " 个知识点"));
  const steps = el("div", null, "route-steps");
  for (const ch of p.chapters) {
    const button = el("button", null, "route-step");
    button.type = "button";
    const amount = ch.studied_count + "/" + ch.total_topics;
    const hint = ch.topics.includes(p.focus);
    const label = ch.title + "，已学 " + amount + "，已验证掌握 " + ch.mastered_count + "/" + ch.total_topics;
    button.title = label;
    button.setAttribute("aria-label", label);
    if (hint) button.setAttribute("aria-current", "step");
    const track = el("div", null, "track");
    const fill = el("div", null, "fill-study");
    fill.style.width = ch.study_percent + "%";
    track.append(fill);
    button.append(track, el("span", ch.title), el("small", amount));
    button.onclick = () => showChapter(ch);
    steps.append(button);
  }
  wrap.append(heading, steps);
  const active = steps.querySelector("[aria-current]");
  if (active) steps.scrollLeft = active.offsetLeft - (steps.clientWidth - active.offsetWidth) / 2;
}

function renderHero() {
  $("eyebrow").textContent = (p.paused ? "已暂停" : p.focus ? "下一步" : "已完成路线") + "　/　" + p.name;
  const focusNode = p.focus ? getNode(p, p.focus) : null;
  $("focus").textContent = focusNode ? focusNode.chapter + " · " + focusNode.title : "当前路线已全部验证掌握";
  $("task").textContent = p.next;
  renderRoute();
  const recent = $("recent");
  const latest = recentActivity(p).at(-1);
  recent.replaceChildren();
  recent.hidden = !latest;
  if (latest) {
    recent.append(el("small", "最近记录 · " + latest.date + " · " + latest.label), el("p", latest.note));
    const line = recent.lastChild;
    if (latest.note.length > 86) {
      const full = el("details", null, "recent-more");
      full.append(el("summary", latest.note.slice(0, 80) + "…"), line);
      recent.append(full);
    }
  }
  $("goal-info").open = false;
  $("goal").textContent = [
    p.goal, p.course?.basis, p.course?.scope, p.learning.provisional ? "暂定路线" : ""
  ].filter(Boolean).join(" · ");
}

function renderTop3() {
  const list = $("top3-list");
  list.replaceChildren();
  const tasks = top3Scope === "all" ? (data.top_tasks_global || []) : (p.top_tasks || []);
  if (!tasks.length) {
    list.append(el("p", p.paused && top3Scope === "project" ? "这门课已暂停，准备好时再继续。" : "当前暂无待复习项。", "muted"));
    return;
  }
  tasks.forEach((t, idx) => {
    const card = el("div", null, "top3-item" + (t.priority === "P1" ? " p1" : ""));
    const head = el("div", null, "top3-head");
    head.append(
      pill(`第 ${idx + 1} 项`, t.priority === "P1" ? "pill-coral" : t.priority === "P2" ? "pill-amber" : "pill-blue"),
      pill(t.tag, t.priority === "P1" ? "pill-coral" : "pill-slate"),
      el("strong", `${t.chapter} · ${t.topic_title}`)
    );
    if (top3Scope === "all") head.append(el("small", t.project_name));
    card.append(head, el("div", t.reason, "top3-reason"));

    const acts = el("div", null, "top3-actions");
    const btnLocate = el("button", "查看知识点", "btn-xs btn-ghost");
    btnLocate.type = "button";
    btnLocate.onclick = () => jumpToProjectNode(t.project_id, t.node_id);

    const btnPrompt = el("button", "复制出题提示词", "btn-xs " + (t.priority === "P1" ? "btn-coral" : ""));
    btnPrompt.type = "button";
    btnPrompt.onclick = () => {
      const targetProj = data.projects.find(x => x.id === t.project_id) || p;
      const ep = t.error_id ? (targetProj.error_patterns || []).find(e => e.id === t.error_id) : null;
      const node = getNode(targetProj, t.node_id);
      if (ep) copyText(buildErrorPrompt(targetProj.name, ep), "靶向纠错提示词");
      else if (node) copyText(buildTopicPrompt(targetProj, node), "知识点复习提示词");
    };
    acts.append(btnLocate, btnPrompt);
    card.append(acts);
    list.append(card);
  });
}

function scopedErrors() {
  if (diagScope === "all") {
    return data.projects.flatMap(proj =>
      (proj.error_patterns || []).map(ep => ({ ...ep, project_id: proj.id, project_name: proj.name }))
    );
  }
  return (p.error_patterns || []).map(ep => ({ ...ep, project_id: p.id, project_name: p.name }));
}

function renderErrorBarSvg(allErrs) {
  const box = $("error-bar-wrap");
  box.replaceChildren();
  const map = new Map();
  for (const ep of allErrs) {
    const cur = map.get(ep.category) || { category: ep.category, total: 0, active: 0, resolved: 0 };
    cur.total += ep.repeat_count;
    if (ep.status === "resolved") cur.resolved += ep.repeat_count;
    else cur.active += ep.repeat_count;
    map.set(ep.category, cur);
  }
  const rows = [...map.values()].sort((a, b) => b.total - a.total || b.active - a.active);
  if (!rows.length) {
    box.append(el("p", "暂无已记录的个人易错点。批改出错或暴露薄弱环节时会自动归纳于此。", "muted"));
    return;
  }
  const maxVal = Math.max(1, ...rows.map(r => r.total));
  const labelW = 148, barMaxW = 240, rowH = 34, padTop = 10;
  const W = labelW + barMaxW + 86;
  const H = padTop + rows.length * rowH + 10;
  const s = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": "个人错因分布排行图" }, box);

  rows.forEach((r, i) => {
    const y = padTop + i * rowH;
    const g = svgEl("g", { style: "cursor:pointer" }, s);
    svgEl("title", {}, g, `${r.category}：累计 ${r.total} 次（待处理 ${r.active}，已解决 ${r.resolved}）`);
    const selected = diagCategory === r.category;
    if (selected) {
      svgEl("rect", { x: 2, y: y - 3, width: W - 4, height: 28, rx: 7, fill: "#e6f3ec" }, g);
    }
    svgEl("text", { x: labelW - 10, y: y + 15, "text-anchor": "end", fill: selected ? "#136456" : "#223c38", "font-size": 12.5, "font-weight": selected ? 700 : 600 }, g, r.category);
    svgEl("rect", { x: labelW, y: y + 4, width: barMaxW, height: 15, rx: 7, fill: "#e8efeb" }, g);
    const activeW = Math.max(r.active ? 10 : 0, Math.round((r.active / maxVal) * barMaxW));
    const totalW = Math.max(10, Math.round((r.total / maxVal) * barMaxW));
    if (r.resolved > 0) {
      svgEl("rect", { x: labelW, y: y + 4, width: totalW, height: 15, rx: 7, fill: "#69b59e" }, g);
    }
    if (r.active > 0) {
      svgEl("rect", { x: labelW, y: y + 4, width: activeW, height: 15, rx: 7, fill: r.active >= 2 ? "#c9462d" : "#d48a28" }, g);
    }
    svgEl("text", { x: labelW + barMaxW + 10, y: y + 15, fill: "#3d5853", "font-size": 12, "font-weight": 700 }, g, `${r.total} 次`);
    g.onclick = () => {
      diagCategory = diagCategory === r.category ? "all" : r.category;
      renderDiagnostics();
    };
  });
}

function renderErrorDonutSvg(allErrs) {
  const box = $("error-donut-wrap");
  box.replaceChildren();
  const counts = {
    active: allErrs.filter(e => e.status === "active").length,
    improving: allErrs.filter(e => e.status === "improving").length,
    resolved: allErrs.filter(e => e.status === "resolved").length
  };
  const total = counts.active + counts.improving + counts.resolved;
  const W = 320, H = 148;
  const s = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": "易错点处理进度环形图" }, box);
  const cx = 74, cy = 74, r = 46, circ = 2 * Math.PI * r;
  svgEl("circle", { cx, cy, r, fill: "none", stroke: "#e5ede8", "stroke-width": 15 }, s);

  if (total > 0) {
    const segs = [
      { key: "active", val: counts.active, color: "#c9462d" },
      { key: "improving", val: counts.improving, color: "#d48a28" },
      { key: "resolved", val: counts.resolved, color: "#136456" }
    ];
    let offset = 0;
    for (const seg of segs) {
      if (!seg.val) continue;
      const len = (seg.val / total) * circ;
      svgEl("circle", {
        cx, cy, r, fill: "none", stroke: seg.color, "stroke-width": 15,
        "stroke-dasharray": `${len} ${circ - len}`,
        "stroke-dashoffset": -offset,
        transform: `rotate(-90 ${cx} ${cy})`
      }, s);
      offset += len;
    }
  }
  const pct = total ? Math.round((counts.resolved * 100) / total) + "%" : "—";
  svgEl("text", { x: cx, y: cy + 2, "text-anchor": "middle", fill: "#162d2b", "font-size": 21, "font-weight": 750 }, s, pct);
  svgEl("text", { x: cx, y: cy + 20, "text-anchor": "middle", fill: "#5c746f", "font-size": 11 }, s, total ? "已解决比例" : "暂无记录");

  const legend = [
    ["活跃易错", counts.active, "#c9462d"],
    ["改善中", counts.improving, "#d48a28"],
    ["已解决", counts.resolved, "#136456"]
  ];
  legend.forEach(([label, val, col], i) => {
    const y = 38 + i * 32;
    svgEl("circle", { cx: 158, cy: y, r: 5.5, fill: col }, s);
    svgEl("text", { x: 171, y: y + 4, fill: "#2e4944", "font-size": 13, "font-weight": 600 }, s, label);
    svgEl("text", { x: 296, y: y + 4, "text-anchor": "end", fill: "#162d2b", "font-size": 14, "font-weight": 750 }, s, `${val} 条`);
  });
}

function renderDiagnostics() {
  const allErrs = scopedErrors();
  // High-frequency or stale active pitfalls
  const highRisks = allErrs.filter(ep =>
    ep.status !== "resolved" && (ep.repeat_count >= 2 || (ep.status === "active" && daysBetween(ep.last_seen, data.today) >= 5))
  );
  const banner = $("high-risk-banner");
  if (highRisks.length) {
    banner.hidden = false;
    banner.replaceChildren(el("h3", `反复出现或较久未解决的易错点（${highRisks.length} 项）`));
    const list = el("div", null, "risk-items");
    highRisks.slice(0, 4).forEach(ep => {
      const row = el("div", null, "risk-row");
      const info = el("div");
      info.append(
        pill(`踩坑 ×${ep.repeat_count}`, "pill-coral"),
        document.createTextNode(` ${ep.project_name} · ${ep.chapter}·${ep.topic_title}（${ep.category}）：${ep.symptom}`)
      );
      const btn = el("button", "复制靶向纠错提示词", "btn-xs btn-coral");
      btn.type = "button";
      btn.onclick = () => copyText(buildErrorPrompt(ep.project_name, ep), "靶向纠错提示词");
      row.append(info, btn);
      list.append(row);
    });
    banner.append(list);
  } else {
    banner.hidden = true;
  }

  renderErrorBarSvg(allErrs);
  renderErrorDonutSvg(allErrs);

  // Status chips
  const stWrap = $("diag-status-chips");
  stWrap.replaceChildren();
  const statusItems = [
    ["all", `全部 (${allErrs.length})`, ""],
    ["active", `活跃易错 (${allErrs.filter(e => e.status === "active").length})`, "chip-coral"],
    ["improving", `改善中 (${allErrs.filter(e => e.status === "improving").length})`, "chip-amber"],
    ["resolved", `已解决 (${allErrs.filter(e => e.status === "resolved").length})`, ""]
  ];
  for (const [val, lbl, cls] of statusItems) {
    const b = el("button", lbl, "chip " + cls);
    b.type = "button";
    b.setAttribute("aria-pressed", String(diagStatus === val));
    b.onclick = () => { diagStatus = val; renderDiagnostics(); };
    stWrap.append(b);
  }

  // Category chips
  const catWrap = $("diag-cat-chips");
  catWrap.replaceChildren();
  const presentCats = [...new Set([...data.error_categories, ...allErrs.map(e => e.category)])];
  const allCatBtn = el("button", "全部错因类别", "chip");
  allCatBtn.type = "button";
  allCatBtn.setAttribute("aria-pressed", String(diagCategory === "all"));
  allCatBtn.onclick = () => { diagCategory = "all"; renderDiagnostics(); };
  catWrap.append(allCatBtn);
  for (const cat of presentCats) {
    const cnt = allErrs.filter(e => e.category === cat).length;
    if (!cnt && diagCategory !== cat) continue;
    const b = el("button", `${cat} (${cnt})`, "chip");
    b.type = "button";
    b.setAttribute("aria-pressed", String(diagCategory === cat));
    b.onclick = () => { diagCategory = cat; renderDiagnostics(); };
    catWrap.append(b);
  }

  // Cards
  const cards = $("error-cards");
  cards.replaceChildren();
  const filtered = allErrs.filter(ep =>
    (diagStatus === "all" || ep.status === diagStatus) &&
    (diagCategory === "all" || ep.category === diagCategory)
  );
  if (!filtered.length) {
    cards.append(el("p", "当前筛选条件下暂无易错点记录。", "muted"));
    return;
  }
  for (const ep of filtered) {
    const isHigh = ep.status !== "resolved" && ep.repeat_count >= 2;
    const card = el("article", null, "err-card" + (isHigh ? " high-freq" : "") + (ep.status === "resolved" ? " resolved" : ""));
    const top = el("div", null, "err-top");
    const meta = el("div", null, "err-meta");
    const [stLbl, stCls] = ERR_STATUS_STYLE[ep.status] || [ep.status, "pill-slate"];
    meta.append(
      pill(ep.category, "pill-purple"),
      pill(stLbl, stCls),
      pill(`踩坑 ×${ep.repeat_count}`, isHigh ? "pill-coral" : "pill-slate")
    );
    top.append(meta);
    if (diagScope === "all") top.append(el("small", ep.project_name));

    const loc = el("button", `${ep.chapter} · ${ep.topic_title} ↗`, "err-loc");
    loc.type = "button";
    loc.onclick = () => jumpToProjectNode(ep.project_id, ep.node);

    const symptom = richEl("p", ep.symptom, "err-symptom");
    card.append(top, loc, symptom);

    // 避坑口诀 DEFAULT VISIBLE (never hidden behind collapsed details)
    if (ep.tip) {
      const tipBox = el("div", null, "err-tip-visible");
      tipBox.append(el("strong", "避坑口诀："), renderRichText(ep.tip));
      card.append(tipBox);
    }

    // Structured Mistake Anatomy block
    const anatomy = el("div", null, "anatomy-grid");
    const addAnaRow = (label, text, cls) => {
      const row = el("div", null, "anatomy-row");
      row.append(el("span", label, "anatomy-lbl"), richEl("div", text, "anatomy-val " + cls));
      anatomy.append(row);
    };
    addAnaRow("具体题型/场景", ep.trigger_case || "通用考点练习与综合题", "");
    if (ep.wrong_example) {
      addAnaRow("当时错法/踩坑", ep.wrong_example, "wrong");
    } else {
      addAnaRow("当时错法/踩坑", "待下次练习补充具体错例", "pending");
    }
    addAnaRow("正确步骤/标准", ep.correct_approach || ep.tip || "按核心定义逐步推导并核对边界条件", "correct");
    card.append(anatomy);

    // Optional offline-rendered formula card attached to this mistake
    if (ep.formula_latex) {
      card.append(renderFormulaCard({
        name: "易错关联公式",
        latex: ep.formula_latex,
        readable: "",
        usage: ""
      }));
    }

    const foot = el("div", null, "err-foot");
    const copyBtn = el("button", "一键复制靶向纠错提示词", "btn-xs " + (ep.status === "active" ? "solid" : "btn-ghost"));
    copyBtn.type = "button";
    copyBtn.onclick = () => copyText(buildErrorPrompt(ep.project_name, ep), "靶向纠错提示词");
    foot.append(el("small", `首次 ${ep.first_seen || "-"} · 最近 ${ep.last_seen || "-"}`), copyBtn);

    card.append(foot);
    cards.append(card);
  }
}

function renderRhythmSvg(days) {
  const box = $("rhythm-wrap");
  box.replaceChildren();
  const W = 540, H = 176, padL = 26, padR = 12, padT = 30, padB = 26;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const maxY = Math.max(3, ...days.map(d => d.total));
  const step = plotW / days.length;
  const barW = Math.max(7, step - 4);
  const s = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": "近30天学习节奏柱状图与热力条" }, box);

  // Top 30-day gentle heatmap strip
  days.forEach((d, i) => {
    const x = padL + i * step + (step - barW) / 2;
    const intensity = d.total === 0 ? "#e9efec" : d.total === 1 ? "#a7dac2" : d.total === 2 ? "#4da68c" : "#136456";
    const cell = svgEl("rect", { x, y: 6, width: barW, height: 10, rx: 3, fill: intensity }, s);
    svgEl("title", {}, cell, `${d.date}：共 ${d.total} 项（阅读与学完 ${d.learn} · 练习 ${d.practice} · 测验 ${d.quiz} · 错因标记 ${d.review}）`);
  });

  // Subtle horizontal grid lines
  [0, Math.ceil(maxY / 2), maxY].forEach(val => {
    const y = padT + plotH - (val / maxY) * plotH;
    svgEl("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: "#e2ebe6", "stroke-width": 1 }, s);
    svgEl("text", { x: padL - 6, y: y + 4, "text-anchor": "end", fill: "#6f8681", "font-size": 10.5 }, s, String(val));
  });

  // Stacked bars
  const stackColors = [
    ["learn", "#2c8c78"],
    ["practice", "#4f6bb3"],
    ["quiz", "#d48a28"],
    ["review", "#c9462d"]
  ];
  days.forEach((d, i) => {
    const x = padL + i * step + (step - barW) / 2;
    let curY = padT + plotH;
    const g = svgEl("g", {}, s);
    svgEl("title", {}, g, `${d.date}：阅读与学完 ${d.learn} · 练习 ${d.practice} · 测验 ${d.quiz} · 错因标记 ${d.review}`);
    for (const [key, col] of stackColors) {
      if (!d[key]) continue;
      const h = (d[key] / maxY) * plotH;
      curY -= h;
      svgEl("rect", { x, y: curY, width: barW, height: Math.max(2, h), rx: 2, fill: col }, g);
    }
    if (i === 0 || i === 9 || i === 19 || i === 29) {
      svgEl("text", { x: x + barW / 2, y: H - 7, "text-anchor": "middle", fill: "#5c746f", "font-size": 10.5 }, s, d.short);
    }
  });
}

function renderChapterCompareSvg(chapters) {
  const box = $("chapter-chart-wrap");
  box.replaceChildren();
  if (!chapters.length) {
    box.append(el("p", "暂无章节数据", "muted"));
    return;
  }
  const W = Math.max(430, chapters.length * 92 + 48), padL = 34, padR = 14, padT = 28, padB = 46;
  const H = 176, plotW = W - padL - padR, plotH = H - padT - padB;
  const groupW = plotW / chapters.length;
  const barW = Math.min(22, Math.max(10, groupW * 0.28));
  const s = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": "各章节学完率与已验证掌握比例" }, box);

  [0, 50, 100].forEach(v => {
    const y = padT + plotH - (v / 100) * plotH;
    svgEl("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: "#e2ebe6", "stroke-width": 1 }, s);
    svgEl("text", { x: padL - 6, y: y + 4, "text-anchor": "end", fill: "#6f8681", "font-size": 10.5 }, s, `${v}%`);
  });

  chapters.forEach((ch, i) => {
    const cx = padL + i * groupW + groupW / 2;
    const hStudy = (ch.study_percent / 100) * plotH;
    const hMast = (ch.mastery_percent / 100) * plotH;
    const tested = ch.assessed_count ? ch.mastery_percent + "%" : "待测";
    const g = svgEl("g", { style: "cursor:pointer", role: "button", tabindex: 0, "aria-label": "查看 " + ch.title }, s);
    svgEl("title", {}, g, `${ch.title}：已学完 ${ch.studied_count}/${ch.total_topics} (${ch.study_percent}%) ｜ 真实掌握 ${ch.mastered_count}/${ch.total_topics} （${tested}）`);

    svgEl("rect", {
      x: cx - barW - 2, y: padT + plotH - hStudy, width: barW, height: hStudy, rx: 4, fill: "#2b6ca3"
    }, g);
    svgEl("rect", {
      x: cx + 2, y: padT + plotH - hMast, width: barW, height: hMast, rx: 4, fill: "#136456"
    }, g);

    if (ch.pseudo_mastery) {
      svgEl("rect", { x: cx - 26, y: 5, width: 52, height: 17, rx: 8, fill: "#fef0eb", stroke: "#f2c6bc" }, g);
      svgEl("text", { x: cx, y: 16.5, "text-anchor": "middle", fill: "#c9462d", "font-size": 9.5, "font-weight": 700 }, g, "待验证");
    }

    const shortName = ch.title.length > 6 ? ch.title.slice(0, 6) + "…" : ch.title;
    svgEl("text", { x: cx, y: H - 22, "text-anchor": "middle", fill: "#203b37", "font-size": 11.5, "font-weight": 600 }, g, shortName);
    svgEl("text", { x: cx, y: H - 7, "text-anchor": "middle", fill: "#6b827d", "font-size": 10 }, g, `${ch.study_percent}% / ${tested}`);
    g.onkeydown = ev => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); g.onclick(); }
    };
    g.onclick = () => showChapter(ch);
  });
}

function renderReport() {
  const an = p.analytics;
  const block = reportPeriod === "recent" ? an.recent : an.periods[reportPeriod];
  const cur = block.current;
  const prev = block.previous;
  $("report-range").textContent = p.name + " · " + block.range;

  const kpis = $("growth-kpis");
  kpis.replaceChildren();
  const prevLabel = { recent: "前 7 天", week: "上周全周", month: "上月整月" }[reportPeriod];
  const comparison = (key, fallback) => {
    if (!prev) return fallback;
    const diff = cur[key] - prev[key];
    return prevLabel + " " + prev[key] + " · " + (diff === 0 ? "持平" : "相差 " + (diff > 0 ? "+" : "") + diff);
  };
  const items = [
    ["已学知识点净变化", cur.studied_delta, comparison("studied_delta", "当前已学知识点"), ""],
    ["已掌握净变化", cur.mastered_delta, comparison("mastered_delta", "当前已验证掌握"), "kpi-good"],
    ["易错点标为已解决", cur.resolved_delta, comparison("resolved_delta", "累计解决次数"), "kpi-good"],
    ["新记与复发错因", cur.exposed_count, comparison("exposed_count", "累计记录次数"), cur.exposed_count > 0 ? "kpi-warn" : ""]
  ];
  for (const [label, val, sub, cls] of items) {
    const k = el("div", null, "kpi " + cls);
    k.append(el("small", label), el("div", String(val), "kpi-val"), el("div", sub, "kpi-delta"));
    kpis.append(k);
  }

  const scoreStr = cur.scores.length ? ` · 测验成绩：${cur.scores.join("、")} 分` : "";
  const c = p.learning;
  const strip = $("report-summary-strip");
  strip.replaceChildren(
    el("p", "本期练习 " + cur.practice + " 次 · 测验与验证 " + cur.tests + " 次" + scoreStr +
      " · 阅读与学完记录 " + cur.learn + " 条 · 易错与复习标记 " + cur.reviews + " 条"),
    el("p", "当前已学 " + c.done + "/" + c.total + c.unit + (c.provisional ? "（暂定）" : "") +
      (c.by === "stage" ? "，覆盖 " + p.topic_learning.done + "/" + p.total + " 个知识点" : "") +
      " · 已测 " + p.assessed + "/" + p.total + " 个知识点，已验证掌握 " + p.done + " 个")
  );
  if (cur.replanned || cur.progress_updates) {
    const fn = el("details", null, "report-footnote");
    fn.append(el("summary", "本期含路线调整或进度补录，净变化可能包含以前学过的内容。"));
    fn.append(el("p", "净变化按期末数量减去期初数量计算。学习节奏依据登记的学习日期，不把调整路线、补录进度或编辑错题算作练习。"));
    if (reportPeriod === "week" || reportPeriod === "month") fn.append(el("p", p.report[block.label]));
    strip.append(fn);
  }

  renderRhythmSvg(an.activity_30d);
  renderChapterCompareSvg(p.chapters);
}

function matchesTreeFilter(n) {
  const query = $("topic-search").value.trim().toLowerCase();
  if (query) {
    const words = [n.title, n.id, n.chapter, n.module, n.task, n.summary,
      ...(n.content_outline?.formulas || []).map(f => f.name + " " + f.latex)];
    if (!words.join(" ").toLowerCase().includes(query)) return false;
  }
  if (treeFilter === "all") return true;
  if (treeFilter === "weak") return n.mastery_status === "weak";
  if (treeFilter === "needs_review") return n.mastery_status === "needs_review";
  if (treeFilter === "studied_unassessed") return n.study_status === "completed" && n.mastery_status === "unassessed";
  if (treeFilter === "mastered") return n.mastery_status === "mastered";
  return true;
}

function renderChapterTree() {
  const filters = $("tree-filters");
  filters.replaceChildren();
  const defs = [
    ["all", `全部 (${p.nodes.length})`, ""],
    ["weak", `薄弱 (${p.nodes.filter(n => n.mastery_status === "weak").length})`, "chip-coral"],
    ["needs_review", `需复习 (${p.nodes.filter(n => n.mastery_status === "needs_review").length})`, "chip-amber"],
    ["studied_unassessed", `已学待测 (${p.nodes.filter(n => n.study_status === "completed" && n.mastery_status === "unassessed").length})`, ""],
    ["mastered", `已掌握 (${p.nodes.filter(n => n.mastery_status === "mastered").length})`, ""]
  ];
  for (const [val, lbl, cls] of defs) {
    const b = el("button", lbl, "chip " + cls);
    b.type = "button";
    b.setAttribute("aria-pressed", String(treeFilter === val));
    b.onclick = () => {
      treeFilter = val;
      if (val !== "all") p.chapters.forEach(ch => openChapters.add(ch.id));
      renderChapterTree();
    };
    filters.append(b);
  }

  const tree = $("chapter-tree");
  tree.replaceChildren();
  let visibleCount = 0;

  for (const ch of p.chapters) {
    const chNodes = ch.topics.map(id => getNode(p, id)).filter(Boolean);
    const matching = chNodes.filter(matchesTreeFilter);
    if (!matching.length) continue;
    visibleCount += matching.length;

    const isOpen = openChapters.has(ch.id);
    const box = el("div", null, "chapter-box" + (isOpen ? " open" : "") + (ch.pseudo_mastery ? " pseudo" : ""));

    box.dataset.chapter = ch.id;
    const head = el("button", null, "chapter-head");
    head.type = "button";
    head.setAttribute("aria-expanded", String(isOpen));
    const left = el("div", null, "ch-left");
    left.append(
      el("span", String(ch.order).padStart(2, "0"), "ch-num"),
      el("span", ch.title, "ch-name")
    );
    if (ch.pseudo_mastery) left.append(pill("已学待验证", "pill-amber"));
    if (ch.active_errors > 0) left.append(pill(`易错 ${ch.active_errors}`, "pill-coral"));

    const right = el("div", null, "ch-right");
    const bars = el("div", null, "ch-bars");
    const t1 = el("span", null, "mini-track");
    const f1 = el("i"); f1.style.width = `${ch.study_percent}%`; f1.style.background = "#2b6ca3"; t1.append(f1);
    const t2 = el("span", null, "mini-track");
    const f2 = el("i"); f2.style.width = `${ch.mastery_percent}%`; f2.style.background = "#136456"; t2.append(f2);
    bars.append(
      el("span", `学 ${ch.studied_count}/${ch.total_topics}`), t1,
      el("span", `会 ${ch.mastered_count}/${ch.total_topics}`), t2
    );
    right.append(bars, el("span", "▸", "chev"));
    head.append(left, right);
    head.onclick = () => {
      if (openChapters.has(ch.id)) openChapters.delete(ch.id);
      else openChapters.add(ch.id);
      renderChapterTree();
    };

    const list = el("div", null, "topic-list");
    for (const n of matching) {
      const row = el("div", null, "topic-row" + (n.id === selectedNodeId ? " selected" : ""));
      row.dataset.topicRow = n.id;
      const main = el("div", null, "topic-main");
      const titleLine = el("div", null, "topic-title-line");
      const [sLbl, sCls] = STUDY_STYLE[n.study_status];
      const [mLbl, mCls] = MASTERY_STYLE[n.mastery_status];
      titleLine.append(
        el("strong", n.title),
        pill(`学习:${sLbl}`, sCls),
        pill(`掌握:${mLbl}`, mCls)
      );
      if (n.active_errors_count > 0) titleLine.append(pill(`易错 ${n.active_errors_count}`, "pill-coral"));
      if (n.blocked.length) titleLine.append(pill("前置待补", "pill-amber"));

      main.append(titleLine);
      if (n.summary) main.append(richEl("div", n.summary, "topic-desc"));
      const sub = el("div", null, "topic-sub");
      sub.append(el("span", `模块：${n.module}`));
      if (n.requires.length) sub.append(el("span", `前置：${n.requires.map(k => getNode(p, k)?.title || k).join("、")}`));
      if (n.score != null) sub.append(el("span", `最近测验：${n.score} 分`));
      if (n.next_review) sub.append(el("span", `建议复习：${n.next_review}`));
      main.append(sub);

      const acts = el("div", null, "topic-actions");
      const btnCopy = el("button", "复制出题提示词", "btn-xs btn-ghost");
      btnCopy.type = "button";
      btnCopy.onclick = ev => {
        ev.stopPropagation();
        copyText(buildTopicPrompt(p, n), `${n.title} · 续学/测验提示词`);
      };
      const openDetail = el("button", "查看详情", "btn-xs");
      openDetail.type = "button";
      openDetail.onclick = ev => {
        ev.stopPropagation();
        inspectNode(n.id, true);
      };
      acts.append(openDetail, btnCopy);

      row.append(main, acts);

      const ol = n.content_outline;
      const hasOutline = ol && (
        (ol.definitions && ol.definitions.length) ||
        (ol.theorems && ol.theorems.length) ||
        (ol.steps && ol.steps.length) ||
        (ol.exam_types && ol.exam_types.length) ||
        (ol.formulas && ol.formulas.length)
      );
      if (hasOutline) {
        const fCnt = (ol.formulas || []).length;
        const det = el("details", null, "topic-outline");
        det.onclick = ev => ev.stopPropagation();
        det.append(el("summary", `展开完整考点清单${fCnt ? ` & ${fCnt} 条公式` : ""}`));
        det.append(renderOutlineBlock(ol));
        row.append(det);
      }

      row.onclick = () => inspectNode(n.id, false);
      list.append(row);
    }
    box.append(head, list);
    tree.append(box);
  }
  if (!visibleCount) {
    tree.append(el("p", "当前筛选条件下没有匹配的知识点。", "muted"));
  }
}

function drawGraph() {
  const g = $("graph");
  g.replaceChildren();
  const layers = [], depth = new Map(), coords = new Map();
  for (const n of p.nodes) {
    const col = Math.max(0, ...n.requires.map(k => (depth.get(k) ?? -1) + 1));
    depth.set(n.id, col);
    (layers[col] ??= []).push(n);
  }
  const gap = 204, nodeW = 162, nodeH = 76;
  const rows = Math.max(1, ...layers.map(l => l.length));
  const height = rows * 98 + 38;
  const width = Math.max(300, layers.length * gap + 8);
  g.setAttribute("viewBox", `0 0 ${width} ${height}`);
  g.setAttribute("width", width);
  g.style.maxWidth = width <= 1450 && $("scroll").clientWidth >= width * 0.77 ? "100%" : "none";

  layers.forEach((layer, i) => layer.forEach((n, j) => {
    coords.set(n.id, [16 + i * gap, 18 + (rows - layer.length) * 49 + j * 98]);
  }));

  const defs = svgEl("defs", {}, g);
  const marker = svgEl("marker", { id: "arr", markerWidth: 7, markerHeight: 7, refX: 6, refY: 3.5, orient: "auto" }, defs);
  svgEl("path", { d: "M0 0 7 3.5 0 7Z", fill: "#8ca59b" }, marker);

  for (const n of p.nodes) {
    const [x, y] = coords.get(n.id);
    for (const key of n.requires) {
      const [sx, sy] = coords.get(key);
      const a = sx + nodeW, b = sy + nodeH / 2, z = y + nodeH / 2;
      const lane = 6 + (depth.get(key) % 3) * 4;
      const d = x - a > gap
        ? `M${a} ${b}h14V${lane}H${x - 16}V${z}H${x - 3}`
        : `M${a} ${b}C${a + 26} ${b} ${x - 26} ${z} ${x - 3} ${z}`;
      svgEl("path", { d, stroke: "#8ca59b", "stroke-width": 1.65, fill: "none", "marker-end": "url(#arr)" }, g);
    }
  }

  for (const n of p.nodes) {
    const [x, y] = coords.get(n.id);
    const col = NODE_COLORS[n.status] || "#7b8d89";
    const nodeG = svgEl("g", {
      class: "node" + (n.id === selectedNodeId ? " selected" : ""),
      tabindex: 0, role: "button",
      "aria-label": `${n.chapter} ${n.title} ${MASTERY_STYLE[n.mastery_status][0]}`,
      "data-key": n.id,
      transform: `translate(${x} ${y})`
    }, g);
    svgEl("title", {}, nodeG, `${n.chapter} · ${n.title}（学习：${STUDY_STYLE[n.study_status][0]} / 掌握：${MASTERY_STYLE[n.mastery_status][0]}）`);
    svgEl("rect", { width: nodeW, height: nodeH, rx: 12, fill: "#ffffff", stroke: col, "stroke-width": 1.4 }, nodeG);
    svgEl("rect", { x: 1, y: 1, width: nodeW - 2, height: 5, rx: 3, fill: col, opacity: 0.2 }, nodeG);
    svgEl("circle", { cx: 14, cy: 23, r: 4, fill: col }, nodeG);
    const stText = `${STUDY_STYLE[n.study_status][0]} · ${MASTERY_STYLE[n.mastery_status][0]}`;
    svgEl("text", { x: 23, y: 27, fill: col, "font-size": 11.2, "font-weight": 600 }, nodeG, stText);

    const title = svgEl("text", { x: 12, y: 49, fill: "#18332f", "font-size": 13.5, "font-weight": 700 }, nodeG, n.title);
    let chars = Array.from(n.title);
    while (title.getComputedTextLength() > 136 && chars.length) {
      chars.pop();
      title.textContent = chars.join("") + "…";
    }
    svgEl("text", { x: 12, y: 66, fill: "#69807b", "font-size": 10.5 }, nodeG, n.chapter);

    if (n.active_errors_count > 0) {
      svgEl("circle", { cx: nodeW - 14, cy: 20, r: 8.5, fill: "#c9462d" }, nodeG);
      svgEl("text", { x: nodeW - 14, y: 24, "text-anchor": "middle", fill: "#fff", "font-size": 10, "font-weight": 700 }, nodeG, String(n.active_errors_count));
    }

    nodeG.onclick = () => inspectNode(n.id, true);
    nodeG.onkeydown = ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); inspectNode(n.id, true); } };
  }
}

function inspectNode(id, scrollMap = false) {
  const n = getNode(p, id);
  if (!n) return;
  selectedNodeId = id;

  // Ensure chapter containing this node is expanded
  const ch = p.chapters.find(c => c.topics.includes(id));
  if (ch) openChapters.add(ch.id);
  renderChapterTree();

  for (const nodeG of $("graph").querySelectorAll(".node")) {
    const chosen = nodeG.dataset.key === id;
    nodeG.classList.toggle("selected", chosen);
    nodeG.setAttribute("aria-pressed", String(chosen));
    if (chosen) {
      const box = nodeG.getBoundingClientRect(), sc = $("scroll"), bounds = sc.getBoundingClientRect();
      if (bounds.width > 0) {
        sc.scrollLeft += box.left - bounds.left - (sc.clientWidth - box.width) / 2;
        sc.scrollTop += box.top - bounds.top - (sc.clientHeight - box.height) / 2;
      }
    }
  }

  const d = $("detail");
  d.replaceChildren();
  const head = el("div", null, "detail-head");
  const h = el("h3");
  h.append(dot(n.status), document.createTextNode(`${n.chapter} · ${n.title} `));
  h.append(pill(`学习:${STUDY_STYLE[n.study_status][0]}`, STUDY_STYLE[n.study_status][1]), document.createTextNode(" "));
  h.append(pill(`掌握:${MASTERY_STYLE[n.mastery_status][0]}`, MASTERY_STYLE[n.mastery_status][1]));
  const actGroup = el("div", null, "detail-actions");
  const jumpTreeBtn = el("button", "定位到知识树 ↑", "btn-xs btn-ghost");
  jumpTreeBtn.type = "button";
  jumpTreeBtn.onclick = () => {
    const chObj = p.chapters.find(c => c.topics.includes(n.id));
    if (chObj) openChapters.add(chObj.id);
    if (!matchesTreeFilter(n)) {
      treeFilter = "all";
      $("topic-search").value = "";
    }
    renderChapterTree();
    const targetRow = $("chapter-tree").querySelector(`[data-topic-row="${n.id}"]`);
    if (targetRow) {
      const det = targetRow.querySelector("details.topic-outline");
      if (det) det.open = true;
      targetRow.scrollIntoView({ block: "start" });
      targetRow.classList.remove("pulse");
      void targetRow.offsetWidth;
      targetRow.classList.add("pulse");
    }
  };
  const copyBtn = el("button", "复制此知识点续学 / 测验提示词", "btn-xs solid");
  copyBtn.type = "button";
  copyBtn.onclick = () => copyText(buildTopicPrompt(p, n), `${n.title} · 提示词`);
  actGroup.append(jumpTreeBtn, copyBtn);
  head.append(h, actGroup);
  d.append(head);

  d.append(el("small", `ID: ${n.id} · 模块：${n.module} · 有效独立通过 ${n.passes.length}/2 次 · 最近测验 ${n.score ?? "待测"}${n.next_review ? " · 下次建议复习 " + n.next_review : ""}`));

  const grid = el("div", null, "detail-grid");
  const leftBox = el("div", null, "detail-box");
  leftBox.append(el("strong", "核心内容与建议任务"));
  leftBox.append(richEl("p", `简述：${n.summary}`));
  leftBox.append(richEl("p", `任务：${n.task}`));
  if (n.requires.length) leftBox.append(el("p", `前置依赖：${n.requires.map(k => getNode(p, k)?.title || k).join("、")}`));
  if (n.blocked.length) leftBox.append(el("p", `待补前置：${n.blocked.join("、")}`, "warn"));
  if (n.weak) leftBox.append(richEl("p", `薄弱原因：${n.weak}`, "warn"));

  const rightBox = el("div", null, "detail-box");
  rightBox.append(el("strong", "关联测验与个人易错点"));
  if (n.assessments && n.assessments.length) {
    n.assessments.slice(-3).reverse().forEach(a => {
      rightBox.append(el("p", `测验 ${a.date} · ${a.score} 分（题号 ${a.task_id}）：${a.note}`));
    });
  } else {
    rightBox.append(el("p", "尚无独立测验记录。"));
  }
  const nodeErrs = (p.error_patterns || []).filter(e => e.node === n.id);
  if (nodeErrs.length) {
    nodeErrs.forEach(ep => {
      rightBox.append(richEl("p", `[${ep.category} · ${ERR_STATUS_STYLE[ep.status][0]} ×${ep.repeat_count}] ${ep.symptom}`, ep.status === "active" ? "warn" : ""));
    });
  }
  grid.append(leftBox, rightBox);
  d.append(grid);

  const ol = n.content_outline;
  const hasOutline = ol && (
    (ol.definitions && ol.definitions.length) ||
    (ol.theorems && ol.theorems.length) ||
    (ol.steps && ol.steps.length) ||
    (ol.exam_types && ol.exam_types.length) ||
    (ol.formulas && ol.formulas.length)
  );
  if (hasOutline) {
    // Collapsed by default inside #detail to avoid repeating the Knowledge Tree vertically
    const det = el("details", null, "topic-outline detail-outline");
    det.append(el("summary", `展开完整考点清单与核心公式（${(ol.formulas || []).length} 条）`));
    det.append(renderOutlineBlock(ol));
    d.append(det);
  }

  if (scrollMap) {
    d.scrollIntoView({ block: "start" });
    d.focus({ preventScroll: true });
  }
}

function jumpToProjectNode(projectId, nodeId) {
  const idx = data.projects.findIndex(x => x.id === projectId);
  if (idx >= 0 && idx !== selectedProjectIdx) {
    selectProject(idx);
  }
  inspectNode(nodeId, true);
}

function renderTimeline() {
  const allEvents = (histScope === "all"
    ? data.projects.flatMap(proj => proj.history.map(e => ({ ...e, project_id: proj.id, project_name: proj.name })))
    : p.history.map(e => ({ ...e, project_id: p.id, project_name: p.name }))
  ).sort((a, b) => b.date.localeCompare(a.date) ||
    (b.recorded || b.date).localeCompare(a.recorded || a.date) || b.seq - a.seq);

  // Refresh platform dropdown preserving selection
  const pfSel = $("platform-filter");
  const prevPf = pfSel.value;
  const seenPlatforms = [...new Set(allEvents.map(e => e.platform || "local"))];
  pfSel.replaceChildren(el("option", "全部来源"));
  pfSel.firstChild.value = "";
  seenPlatforms.forEach(pf => {
    const opt = el("option", data.platforms[pf] || pf);
    opt.value = pf;
    pfSel.append(opt);
  });
  pfSel.value = seenPlatforms.includes(prevPf) ? prevPf : "";

  const typeFilter = $("filter").value;
  const pfFilter = pfSel.value;
  const query = $("history-search").value.trim().toLowerCase();
  const rows = allEvents.filter(e => {
    if (query && ![e.date, e.title, e.chapter, e.label, e.note, e.task_id, e.project_name,
      ...(e.errors || []).map(err => err.symptom)].join(" ").toLowerCase().includes(query)) return false;
    if (pfFilter && (e.platform || "local") !== pfFilter) return false;
    if (!typeFilter) return true;
    if (typeFilter === "mistakes_tests") {
      return ["quiz", "verify", "review", "error", "error_update"].includes(e.kind) || (e.error_categories && e.error_categories.length > 0);
    }
    if (typeFilter === "test") return ["quiz", "verify"].includes(e.kind);
    if (typeFilter === "review") return ["review", "error", "error_update"].includes(e.kind);
    if (typeFilter === "progress") return ["progress", "finish"].includes(e.kind);
    return e.kind === typeFilter;
  });

  const wrap = $("timeline");
  wrap.replaceChildren();
  if (!rows.length) {
    wrap.append(el("p", "当前筛选条件下暂无学习记录。", "muted"));
    $("more").hidden = true;
    return;
  }

  for (const e of rows.slice(0, histLimit)) {
    const isErr = ["review", "error"].includes(e.kind) || (e.score != null && e.score < 80);
    const isQuiz = ["quiz", "verify"].includes(e.kind);
    const card = el("article", null, "tl-item" + (isErr ? " tl-error" : isQuiz ? " tl-quiz" : ""));
    const head = el("div", null, "tl-head");
    const dt = (e.recorded || e.date).replace("T", " ").slice(0, 16);
    head.append(el("small", `${e.date}（登记于 ${dt}）`));

    const badges = el("div", null, "tl-badges");
    if (histScope === "all") badges.append(pill(e.project_name, "pill-slate"));
    const pfKey = e.platform || "local";
    badges.append(pill(data.platforms[pfKey] || pfKey, "pill-blue"));
    const cmKey = e.capture_mode || "manual";
    badges.append(pill(data.capture_modes[cmKey] || cmKey, cmKey === "auto_agent" || cmKey === "nightly_sync" ? "pill-green" : "pill-slate"));
    badges.append(pill(e.label, isErr ? "pill-coral" : isQuiz ? "pill-amber" : "pill-slate"));
    if (e.score != null) {
      badges.append(pill(`${e.score} 分`, e.score >= 80 ? "pill-green" : "pill-coral"));
    }
    head.append(badges);

    const loc = e.chapter && e.title ? `${e.chapter} · ${e.title}` : (e.title || e.project_name);
    const title = el("div", loc, "tl-title");
    const note = el("p", e.note + (e.blocked?.length ? "（前置未通过，暂未计入掌握）" : ""), "tl-note");
    card.append(head, title, note);

    if (e.error_categories && e.error_categories.length) {
      const tags = el("div", null, "tl-tags");
      e.error_categories.forEach(cat => tags.append(pill(`错因：${cat}`, "pill-coral")));
      card.append(tags);
    }

    if ((e.errors && e.errors.length) || e.task_id) {
      const det = el("details", null, "tl-details");
      det.append(el("summary", "展开完整复盘细节"));
      if (e.task_id) det.append(el("p", `测验题号：${e.task_id}`));
      if (e.errors) {
        e.errors.forEach(err => {
          det.append(el("p", `[${err.category}] ${err.symptom}${err.tip ? " ｜ 避坑：" + err.tip : ""}`));
        });
      }
      card.append(det);
    }
    wrap.append(card);
  }
  $("more").hidden = rows.length <= histLimit;
  $("more").textContent = "展开更多记录（剩余 " + Math.max(0, rows.length - histLimit) + " 条）";
}

function selectProject(idx) {
  selectedProjectIdx = idx;
  p = data.projects[idx];
  selectedNodeId = p.focus || p.nodes[0]?.id || null;
  $("topic-search").value = "";
  $("history-search").value = "";
  // The current chapter is expanded; the remaining course stays easy to scan.
  openChapters = new Set(
    p.chapters
      .filter(ch => ch.topics.includes(selectedNodeId))
      .map(ch => ch.id)
  );
  if (!openChapters.size && p.chapters.length) openChapters.add(p.chapters[0].id);

  diagCategory = "all";
  treeFilter = "all";
  histLimit = 8;

  $("project-switch").value = String(idx);
  Array.from($("cards").children).forEach((b, i) => b.setAttribute("aria-pressed", String(i === idx)));
  renderHero();
  renderTop3();
  renderDiagnostics();
  renderReport();
  drawGraph();
  if (selectedNodeId) inspectNode(selectedNodeId, false);
  else renderChapterTree();
  renderTimeline();
}

// Wire controls
function bindSegmented(containerId, cb) {
  const wrap = $(containerId);
  wrap.querySelectorAll("button").forEach(btn => {
    btn.onclick = () => {
      wrap.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === btn)));
      cb(btn.dataset.scope || btn.dataset.period);
    };
  });
}
bindSegmented("top3-scope", val => { top3Scope = val; renderTop3(); });
bindSegmented("diag-scope", val => { diagScope = val; diagCategory = "all"; renderDiagnostics(); });
bindSegmented("report-tabs", val => { reportPeriod = val; renderReport(); });
bindSegmented("hist-scope", val => { histScope = val; histLimit = 8; renderTimeline(); });

$("topic-search").oninput = () => {
  p.chapters.forEach(ch => openChapters.add(ch.id));
  renderChapterTree();
};
$("history-search").oninput = () => { histLimit = 8; renderTimeline(); };
$("expand-all").onclick = () => { p.chapters.forEach(c => openChapters.add(c.id)); renderChapterTree(); };
$("collapse-all").onclick = () => { openChapters.clear(); renderChapterTree(); };
$("inspect").onclick = () => { if (selectedNodeId) inspectNode(p.focus || selectedNodeId, true); };
$("copy").onclick = () => {
  const focusNode = p.focus ? getNode(p, p.focus) : null;
  const activeErrs = (p.error_patterns || []).filter(e => e.status !== "resolved");
  const text = [
    `# ${p.name} · 续学简报`,
    `目标：${p.goal}`,
    `进度：已学完 ${p.learning.done}/${p.learning.total}${p.learning.unit}（${p.learning.percent}%） · 已验证掌握 ${p.done}/${p.total}（${p.assessed ? p.percent + "%" : "待测"}）`,
    `当前焦点：${focusNode ? focusNode.chapter + " / " + focusNode.title + " (" + focusNode.id + ")" : "已完成"}`,
    `下一步：${p.next}`,
    activeErrs.length ? "活跃易错点：" : "",
    ...activeErrs.map(e => `- [${e.category} ×${e.repeat_count}] ${e.chapter}·${e.topic_title}：${e.symptom}`),
    "最近记录：",
    ...recentActivity(p).slice(-5).map(e => `- ${e.date} ${e.label} ${e.title || ""} ${e.score != null ? e.score + "分 " : ""}${e.note}`),
    "请按我的真实进度用中文辅导，一次只出一道新题，不提前给答案。",
    summaryRequest(p.id, focusNode?.id)
  ].filter(Boolean).join("\n");
  copyText(text, `${p.name} · 续学简报`);
};
$("filter").onchange = () => { histLimit = 8; renderTimeline(); };
$("platform-filter").onchange = () => { histLimit = 8; renderTimeline(); };
$("more").onclick = () => { histLimit += 10; renderTimeline(); };

// Populate legend
for (const [status, name] of Object.entries(data.states)) {
  const span = el("span");
  span.append(dot(status), name);
  $("legend").append(span);
}

renderSyncHeader();
if (data.projects.length) {
  renderProjectCards();
  selectProject(0);
} else {
  $("project-switch").hidden = true;
  document.querySelector("nav").hidden = true;
  $("workspace").hidden = true;
  const welcome = el("section", null, "welcome");
  welcome.append(el("h2", "从第一门课开始"),
    el("p", "选择一种开始方式，把复制的内容发给本机学习助手。可以带上教材目录、学习目标和当前章节。已有笔记时，只需指定你希望导入的部分。"));
  for (const [label, prompt] of [
    ["复制建课请求", "用 $learning-journey 帮我建一个学习项目。请先确认学科、课程目录、目标和当前进度，缺少教材时先规划暂定路线。建好后打开个人看板。"],
    ["复制接续请求", "用 $learning-journey 接续我的学习进度。请先核对已有项目，只读取我指定的材料，分别列出已学内容和独立测评证据，去重后更新看板。"]
  ]) {
    const btn = el("button", label, welcome.querySelector("button") ? "" : "solid");
    btn.type = "button";
    btn.onclick = () => copyText(prompt, label);
    welcome.append(btn);
  }
  $("cards").append(welcome);
}

function updateActiveNav() {
  const sections = ["home", "diagnostics", "report", "map", "history"];
  const atBottom = window.scrollY > 0 && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  const id = atBottom ? "history" : sections.filter(k => $(k).getBoundingClientRect().top <= 120).at(-1) || "home";
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("active", a.hash === "#" + id));
}
window.addEventListener("resize", () => { if (p) { drawGraph(); if (selectedNodeId) inspectNode(selectedNodeId, false); } });
window.addEventListener("scroll", updateActiveNav, { passive: true });
updateActiveNav();
