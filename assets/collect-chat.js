// Evaluate this function in an authorized, separate ChatGPT tab at the verified end.
// Returns only the requested slice. The host verifies the endpoint again before advancing.
(async function collectConversation({thread, after, end, mode = "smart", offset = 0,
                                    count = 12, maxSteps = 100}) {
  const check = (ok, reason) => { if (!ok) throw new Error(reason); };
  const ready = () => {
    check(location.origin === "https://chatgpt.com" &&
          location.pathname.endsWith("/c/" + thread) && /^[\w-]+$/.test(thread), "对话不匹配");
    check(document.readyState === "complete" &&
          !document.querySelector("main [aria-busy=true],button[data-testid=stop-button]"), "消息仍在加载");
  };
  check(["marked", "smart", "explicit"].includes(mode) && after && end, "缺少范围或模式");
  check([offset, count, maxSteps].every(Number.isSafeInteger) && offset >= 0 &&
        count > 0 && count <= 50 && maxSteps > 0 && maxSteps <= 1000, "批次参数无效");
  const windowRows = () => {
    ready();
    const rows = [...document.querySelectorAll("main [data-chatgpt-search-message-ids]")];
    const ids = rows.map(row => {
      const parts = new Set(row.dataset.chatgptSearchMessageIds.trim().split(/\s+/));
      check(parts.size === 1, "消息分支不明确");
      return [...parts][0];
    });
    check(ids.length && ids.every(Boolean) && new Set(ids).size === ids.length, "消息 ID 缺失或重复");
    return {rows, ids};
  };
  const settle = () => new Promise(resolve => setTimeout(resolve, 950));
  let {rows, ids} = windowRows();
  check(ids.at(-1) === end, "末条消息已变化");
  if (after === end) return {after, end, total: 0, messages: []};

  // Locate by message block, not by screen height. Never read earlier message bodies.
  for (let i = 0; !ids.includes(after); i++) {
    check(i < maxSteps, "没有定位到旧位置，请补充连续导出");
    rows[0].scrollIntoView({block: "start", behavior: "instant"});
    await settle();
    ({rows, ids} = windowRows());
  }
  const seen = new Set([after]), messages = [];
  let last = after;
  for (let step = 0; step < maxSteps; step++) {
    const join = ids.indexOf(last);
    if (join < 0) {
      // Virtualized views can settle on either side of the previous boundary.
      const behind = ids.every(id => seen.has(id));
      rows[behind ? rows.length - 1 : 0].scrollIntoView({
        block: behind ? "end" : "start", behavior: "instant"
      });
    } else {
      for (let j = join + 1; j < ids.length; j++) {
        const id = ids[j], row = rows[j], index = seen.size - 1;
        check(!seen.has(id), "消息顺序冲突");
        seen.add(id);
        last = id;
        if (index >= offset && index < offset + count) {
          const bubble = row.querySelector("[data-user-message-bubble]");
          const answer = row.querySelector("[data-chatgpt-selection-message-id]");
          const user = !!bubble || row.hasAttribute("data-accepted-prompt-id");
          check(user || answer || row.hasAttribute("data-chatgpt-assistant-response"), "消息角色未知");
          const body = (bubble?.innerText || answer?.innerText || row.innerText || "").trim();
          const images = row.querySelectorAll("img").length;
          check((body || images) && !/^(ChatGPT 说|你说|ChatGPT said|You said)[:：]?$/.test(body),
                "消息尚未加载完整");
          const allowed = body.startsWith("【学习小结】") || mode === "smart" || (mode === "explicit" && user);
          const text = allowed ? body : "";
          messages.push({id, role: user ? "user" : "assistant", images, length: text.length,
            excerpt: text.length > 600 ? text.slice(0, 420) + "…" + text.slice(-180) : text});
        }
        if (id === end) return {after, end, total: seen.size - 1, messages};
      }
      const tail = rows.at(-1);
      let panel = tail.parentElement;
      while (panel && (panel.scrollHeight <= panel.clientHeight + 2 ||
             !["scroll", "auto"].includes(getComputedStyle(panel).overflowY))) panel = panel.parentElement;
      check(panel, "没有可用的滚动区域");
      const delta = tail.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom;
      panel.scrollBy({top: Math.max(650, Math.min(9500, delta + 150)), behavior: "instant"});
    }
    await settle();
    ({rows, ids} = windowRows());
  }
  throw new Error("未能连续核对到末尾，保留原位置");
})
