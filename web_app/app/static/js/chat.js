/* Realtime SSE Chatbox UI + SQL evidence panel */
(() => {
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const sendBtn = document.getElementById("chat-send");
  const messages = document.getElementById("chat-messages");
  const forceOffline = document.getElementById("force-offline");
  const sqlCode = document.getElementById("sql-code");
  const sqlMeta = document.getElementById("sql-meta");
  const copyBtn = document.getElementById("copy-sql-btn");
  const sqlTableWrap = document.getElementById("sql-table-wrap");

  if (!form) return;

  function renderSimpleMarkdown(text) {
    const lines = window.BIHub.escapeHtml(text).split("\n");
    const out = [];
    let inList = false;
    for (const raw of lines) {
      const codeTokens = [];
      let line = raw.replace(/`([^`]+)`/g, (_, code) => {
        codeTokens.push(`<code>${code}</code>`);
        return `\u0000CODE${codeTokens.length - 1}\u0000`;
      });
      line = line
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|\s)_([^_]+)_(\s|$|[.,;:!?])/g, "$1<em>$2</em>$3")
        .replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeTokens[Number(idx)]);
      if (line.startsWith("- ")) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${line.slice(2)}</li>`);
      } else {
        if (inList) { out.push("</ul>"); inList = false; }
        if (line.trim()) out.push(`<p>${line}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  function renderTable(labels, columns, rows) {
    if (!rows || rows.length === 0) return "";
    const head = labels.map((l) => `<th>${window.BIHub.escapeHtml(l)}</th>`).join("");
    const body = rows.map((row) => {
      const cells = columns.map((col) => {
        const val = row[col];
        let display = val ?? "—";
        if (typeof val === "number") {
          if (col.endsWith("_pct")) display = `${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
          else if (col.endsWith("_usd")) display = `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
          else display = val.toLocaleString("en-US");
        }
        return `<td>${window.BIHub.escapeHtml(display)}</td>`;
      }).join("");
      return `<tr>${cells}</tr>`;
    }).join("");
    return `<table class="data-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  }

  function appendUserMessage(question) {
    const el = document.createElement("div");
    el.className = "msg user";
    el.textContent = question;
    messages.appendChild(el);
    messages.scrollTop = messages.scrollHeight;
  }

  function createBotMessage() {
    const el = document.createElement("div");
    el.className = "msg bot";
    el.innerHTML = `<div class="msg-meta"><span class="mode-pill neutral">Đang xử lý...</span><span class="status-text"></span></div><div class="msg-body"></div><div class="table-wrap"></div>`;
    messages.appendChild(el);
    messages.scrollTop = messages.scrollHeight;
    return {
      root: el,
      badge: el.querySelector(".mode-pill"),
      status: el.querySelector(".status-text"),
      body: el.querySelector(".msg-body"),
      table: el.querySelector(".table-wrap"),
    };
  }

  async function askQuestion(question) {
    if (!question.trim()) return;
    appendUserMessage(question);
    const bot = createBotMessage();
    let streamed = "";
    sendBtn.disabled = true;
    input.value = "";

    try {
      const resp = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, force_offline: Boolean(forceOffline?.checked) }),
      });
      if (!resp.ok || !resp.body) {
        throw new Error(`HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";

        for (const block of events) {
          const lines = block.split("\n");
          let eventName = "message";
          let dataRaw = "";
          for (const line of lines) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            if (line.startsWith("data:")) dataRaw += line.slice(5).trim();
          }
          if (!dataRaw) continue;
          const data = JSON.parse(dataRaw);

          if (eventName === "status") {
            bot.status.textContent = data.message || "";
          } else if (eventName === "token") {
            streamed += data.text || "";
            bot.body.innerHTML = renderSimpleMarkdown(streamed);
            messages.scrollTop = messages.scrollHeight;
          } else if (eventName === "done") {
            const isAI = data.mode === "llm";
            bot.badge.className = `mode-pill ${isAI ? "good" : "neutral"}`;
            bot.badge.textContent = isAI ? `AI + SQL (${data.provider})` : `Fallback + SQL`;
            bot.status.textContent = `${data.query_id} · ${data.elapsed_ms} ms · ${data.row_count} dòng`;
            bot.body.innerHTML = renderSimpleMarkdown(data.answer_markdown);
            const tblHtml = renderTable(data.column_labels, data.columns, data.rows);
            bot.table.innerHTML = tblHtml;
            sqlCode.textContent = data.sql || "";
            sqlMeta.textContent = `${data.query_id} · ${data.elapsed_ms} ms · ${data.row_count} dòng`;
            sqlTableWrap.innerHTML = tblHtml;
            messages.scrollTop = messages.scrollHeight;
          } else if (eventName === "error") {
            bot.badge.className = "mode-pill bad";
            bot.badge.textContent = "Lỗi";
            bot.body.textContent = data.message || "Không thể xử lý câu hỏi.";
          }
        }
      }
    } catch (err) {
      bot.badge.className = "mode-pill bad";
      bot.badge.textContent = "Mất kết nối";
      bot.body.textContent = `Lỗi khi gọi /api/chat/stream: ${err.message}`;
    } finally {
      sendBtn.disabled = false;
      input.focus();
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    askQuestion(input.value);
  });

  document.querySelectorAll("[data-question]").forEach((btn) => {
    btn.addEventListener("click", () => askQuestion(btn.dataset.question));
  });

  copyBtn?.addEventListener("click", () => window.BIHub.copyText(sqlCode.textContent, copyBtn));
})();
