/* Trang DQ Rule & KPI (NBINH): nạp trạng thái, đầu trang, bảng rule, xem trước khi đổi ngưỡng.
   Tab KPI ở rules_kpi.js, biểu đồ ở rules_chart.js, hộp chi tiết rule và nhật ký ở rules_detail.js,
   hộp xác nhận lưu ở rules_save.js. */
const DQ = { S: null, edits: { rules: {}, kpis: {} }, grp: "all", kgrp: "all" };
const $ = id => document.getElementById(id);
const esc = t => window.BIHub.escapeHtml(t);
const fmt = (n, d = 0) => (n == null || Number.isNaN(n)) ? "—"
  : Number(n).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
const pctTxt = p => p == null ? "—" : p === 0 ? "0%" : p < 0.01 ? "<0,01%" : fmt(p, 2) + "%";
const smallPct = p => (p > 0 && p < 0.01 ? fmt(p, 4) + "%" : pctTxt(p)); // tỷ lệ rất nhỏ vẫn so được
const signed = (v, d) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), d);
const PEN = '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" '
  + 'stroke-linejoin="round" aria-hidden="true"><path d="M2.5 13.5l.7-3L10.8 2.9a1.2 1.2 0 0 1 1.7 0l.6.6a1.2 1.2 '
  + '0 0 1 0 1.7L5.5 12.8zM9.5 4.2l2.3 2.3"/></svg>';
const sum = a => a.reduce((x, y) => x + y, 0);
const pill = (cls, text) => `<span class="mode-pill ${cls}">${text}</span>`;
const muted = text => `<span class="muted">${text}</span>`;
const barHtml = (pct, cls = "mini-bar") =>
  `<div class="${cls}"><span style="width:${Math.min(100, pct)}%"></span></div>`;
const X_ICON = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" '
  + 'stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
const closeBtn = () =>
  `<button class="xbtn" data-close type="button" aria-label="Đóng" title="Đóng">${X_ICON}</button>`;

function switchHtml(attr, code, on, disabled = false, title = "") {
  return `<label class="switch" title="${esc(title)}"><input type="checkbox" ${attr}="${code}"
    ${on ? "checked" : ""} ${disabled ? "disabled" : ""} aria-label="Bật ${code}"><span class="slider"></span></label>`;
}

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { t.hidden = true; }, 3500);
}

async function api(url, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Lỗi ${res.status}`);
  return data;
}

/* ---------- Trạng thái đang sửa ---------- */
const ruleOf = code => DQ.S.rules.rules.find(r => r.code === code);
const kpiOf = code => DQ.S.kpis.find(k => k.code === code);
const sameNum = (a, b) => Number(a) === Number(b);
const sameOpt = (a, b) => (a ?? null) === (b ?? null);

function curRule(r) {
  const e = DQ.edits.rules[r.code] || {};
  return { on: e.on ?? r.on, params: { ...r.params, ...(e.params || {}) } };
}
const paramsMoved = r => r.editable.some(k => !sameNum(curRule(r).params[k], r.params[k]));
const ruleChanged = r => curRule(r).on !== r.on || paramsMoved(r);
function curKpi(k) {
  const e = DQ.edits.kpis[k.code] || {};
  return {
    on: e.on ?? k.on,
    op: e.op !== undefined ? e.op : k.op,
    thr: e.thr !== undefined ? e.thr : k.thr,
  };
}
function kpiChanged(k) {
  const c = curKpi(k);
  return c.on !== k.on || !sameOpt(c.op || null, k.op || null) || !sameOpt(c.thr, k.thr);
}
function pending() {
  return { rules: DQ.S.rules.rules.filter(ruleChanged), kpis: DQ.S.kpis.filter(kpiChanged) };
}

/* ---------- Xem trước số chuyến vi phạm khi đổi ngưỡng ----------
   stats.levels[tham số] = số chuyến vượt từng mức, theo năm của file. Giá trị nằm giữa hai mức thì
   chỉ biết khoảng; dưới mức nhỏ nhất hoặc trên mức lớn nhất thì chỉ biết một phía (hi = null: không chặn trên). */
const LOWER_BOUND = ["min_count"]; // vi phạm khi giá trị < ngưỡng; các tham số khác: > ngưỡng

function levelCount(k, v) {
  const st = DQ.S.stats, L = st && st.levels && st.levels[k];
  if (!L) return null;
  const at = i => st.years.map(y => (L.years[y] || [])[i] || 0);
  const zero = st.years.map(() => 0), lv = L.levels, last = lv.length - 1;
  const i = lv.findIndex(x => sameNum(x, v));
  if (i >= 0) return { lo: at(i), hi: at(i) };
  const j = lv.findIndex(x => x > v); // mức đầu tiên lớn hơn v; -1 nếu v lớn hơn mọi mức
  if (LOWER_BOUND.includes(k)) {
    if (j === 0) return { lo: zero, hi: at(0) };
    return j < 0 ? { lo: at(last), hi: null } : { lo: at(j - 1), hi: at(j) };
  }
  if (j === 0) return { lo: at(0), hi: null };
  return j < 0 ? { lo: zero, hi: at(last) } : { lo: at(j), hi: at(j - 1) };
}

function previewRule(r) { // cộng các tham số của rule (số khách: dưới "Từ" + trên "Đến")
  const c = curRule(r), parts = r.editable.map(k => levelCount(k, c.params[k]));
  if (!parts.length || parts.some(p => !p)) return null;
  const add = key => parts.some(p => p[key] === null) ? null
    : parts[0][key].map((_, i) => sum(parts.map(p => p[key][i])));
  return { lo: add("lo"), hi: add("hi") };
}

function rangeTxt(p) {
  const lo = sum(p.lo), hi = p.hi ? sum(p.hi) : null;
  if (hi === lo) return fmt(lo);
  if (hi === null) return `≥ ${fmt(lo)}`;
  return lo === 0 ? `≤ ${fmt(hi)}` : `${fmt(lo)}–${fmt(hi)}`;
}

function previewText(r) {
  const s = DQ.S.stats && DQ.S.stats.rules[r.code];
  if (!s || !paramsMoved(r) || !curRule(r).on) return "";
  const p = previewRule(r);
  if (!p) return "Chưa có số theo mức ngưỡng: bấm “Tính lại số liệu”.";
  return `${fmt(sum(s.flagged))} → ${rangeTxt(p)} chuyến`;
}

/* ---------- Đầu trang ---------- */
function statsText() {
  const st = DQ.S.stats, job = DQ.S.stats_job;
  if (job.running) return "Đang tính lại số liệu (khoảng 5 phút)…";
  if (job.error) return `Lỗi khi tính: ${job.error}`;
  return st ? `Số liệu tính lúc ${new Date(st.computed_at).toLocaleString("vi-VN")}` : "Chưa có số liệu";
}

function renderHead() {
  const R = DQ.S.rules, on = R.rules.filter(r => curRule(r).on).length;
  $("verPill").textContent = `Bộ rule ${R.open_version || "?"} · ${on}/${R.rules.length} đang bật`
    + (R.open_used ? "" : ` · áp dụng từ file ${R.open_from}`);
  $("lastPill").textContent = R.last_loaded_month
    ? `File mới nhất đã đăng ký: ${R.last_loaded_month}` : "Chưa có file nào";
  $("cntRules").textContent = R.rules.length;
  $("cntKpis").textContent = DQ.S.kpis.length;
  const note = $("migrationNote");
  note.hidden = DQ.S.schema_ready;
  if (!DQ.S.schema_ready) note.innerHTML = `<strong>Chưa lưu được:</strong> ${esc(DQ.S.migration_hint)}`;
  $("statsAt").textContent = statsText();
  $("btnStats").disabled = DQ.S.stats_job.running || !DQ.S.schema_ready;
}

function groupBar(label, n, rows, max, word, attr = false) {
  return `<div class="gbar"><div class="gline"><span>${label}</span><span class="grow"></span>
      <span class="muted">${fmt(n)} chuyến ${word}</span><strong class="num">${pctTxt(100 * n / rows)}</strong></div>
    ${barHtml(100 * n / max, attr ? "track attr" : "track")}</div>`;
}

function heroTrend(st) {
  const pts = st.years.map((y, i) => ({ x: String(y), v: 100 * (1 - st.bad_any[i] / st.rows[i]) }));
  const chart = trendHtml("hero", pts, { name: "Tỷ lệ chuyến dùng được theo năm", text: pctTxt, thr: null, all: true });
  const vs = pts.map(p => p.v), last = pts[pts.length - 1], prev = pts[pts.length - 2];
  const top = pts[vs.indexOf(Math.max(...vs))].x, low = pts[vs.indexOf(Math.min(...vs))].x;
  const delta = prev ? `, ${signed(last.v - prev.v, 2)} điểm % so với ${prev.x}` : "";
  return `${chart}<div class="hero-foot">${last.x}: <strong>${pctTxt(last.v)}</strong>${delta}
    <span class="gap">Cao nhất ${top} · Thấp nhất ${low}</span></div>`;
}

function renderScore() {
  const st = DQ.S.stats;
  if (!st) {
    $("heroVal").textContent = "—";
    $("heroSub").textContent = "Bấm “Tính lại số liệu” để đếm số chuyến vi phạm trên bảng Fact.";
    $("heroYears").innerHTML = "";
    $("groupBars").innerHTML = "";
    return;
  }
  const rows = sum(st.rows), bad = sum(st.bad_any), G = DQ.S.catalog.group_vn;
  $("heroVal").textContent = pctTxt(100 * (1 - bad / rows));
  $("heroSub").textContent = `${fmt(bad)} trong ${fmt(rows)} chuyến bị loại khỏi ít nhất một KPI`;
  $("heroYears").innerHTML = heroTrend(st);
  const n = { ...Object.fromEntries(["distance", "amount", "time"].map(g => [g, sum(st.bad[g])])),
    attribute: sum(st.attr_warn) };
  const max = Math.max(...Object.values(n));
  $("groupBars").innerHTML = ["distance", "amount", "time"]
    .map(g => groupBar(G[g], n[g], rows, max, "bị loại")).join("")
    + groupBar(G.attribute, n.attribute, rows, max, "cảnh báo", true);
}

/* ---------- Bảng rule ---------- */
function paramInput(r, c, k) {
  const [label, unit, isInt] = DQ.S.catalog.params[k];
  const cls = sameNum(c.params[k], r.params[k]) ? "param" : "param changed";
  return `<label class="nowrap"><span class="plabel">${label}</span>
    <input class="${cls}" type="number" step="${isInt ? 1 : "any"}" min="0" value="${esc(c.params[k])}"
      data-code="${r.code}" data-k="${k}" aria-label="${r.code} ${k}" ${c.on ? "" : "disabled"}>
    <span class="plabel">${unit}</span></label>`;
}

function hoursText(r) {
  const s = curRule(r).params.max_seconds;
  return s > 0 ? `<div class="muted small">${fmt(s / 3600, 2).replace(/,?0+$/, "")} giờ</div>` : "";
}

function thrText(r) { // ngưỡng đang dùng (hoặc đang sửa) dạng chữ, như "Tối đa 86.400 giây"
  const p = curRule(r).params, P = DQ.S.catalog.params;
  if (p.min_count !== undefined) return `Từ ${fmt(p.min_count)} đến ${fmt(p.max_count)} khách`;
  return r.editable.map(k => `${P[k][0]} ${fmt(p[k], P[k][2] ? 0 : 2).replace(/,00$/, "")} ${P[k][1]}`).join(", ");
}

function paramCell(r) {
  if (r.code === "DATE_OUT_OF_DOMAIN") return muted("Theo tháng của file");
  if (!r.editable.length) return muted("Không có");
  const cls = paramsMoved(r) ? "thr changed" : "thr";
  return `<div class="kset"><span class="${cls}">${thrText(r)}</span>
    <button class="penbtn" data-open="${r.code}" type="button" aria-label="Sửa ngưỡng ${r.code}"
      title="Sửa ngưỡng">${PEN}</button></div>${hoursText(r)}`;
}

function onlyCell(r, s) {
  if (!s) return "—";
  if (!curRule(r).on) return muted("Đang tắt");
  return fmt(s.only_all);
}

function flaggedCell(r, s, rows) {
  if (!s) return "—";
  const total = sum(s.flagged), pv = previewText(r);
  const pct = total ? `<div class="muted small">${smallPct(100 * total / rows)}</div>` : "";
  return `${fmt(total)}${pct}${pv ? `<div class="preview">${pv}</div>` : ""}`;
}

function ruleTags(r) {
  const C = DQ.S.catalog;
  const impact = r.group === "attribute" ? pill("neutral", "Chỉ cảnh báo") : pill("bad", "Loại khỏi KPI");
  const wait = r.waiting ? pill("neutral", "Chờ kích hoạt") : "";
  return `<div class="tags">${impact}<span class="dim">${C.dim_vn[C.rule_dim[r.code]] || ""}</span>${wait}</div>`;
}

function sinceCell(r) {
  return `${r.since || "—"}<div class="muted small">${esc(r.version)}${r.waiting ? " · chờ kích hoạt" : ""}</div>`;
}

function ruleRow(r) {
  const st = DQ.S.stats, c = curRule(r), s = st && st.rules[r.code];
  const lock = r.lock ? `<div class="rdesc">${esc(r.lock)}</div>` : "";
  return `<tr class="${ruleChanged(r) ? "pending" : ""} ${c.on ? "" : "off"}">
    <td>${switchHtml("data-rule", r.code, c.on, !!r.lock, r.lock || "")}</td>
    <td><button class="rcode" data-open="${r.code}" type="button">${r.code}</button>
      <div class="rdesc">${esc(r.desc)}</div>${lock}</td>
    <td data-l="Ngưỡng">${paramCell(r)}</td><td data-l="Hiệu lực từ">${sinceCell(r)}</td>
    <td class="num" data-l="Chuyến vi phạm">${flaggedCell(r, s, st ? sum(st.rows) : 0)}</td>
    <td class="num" data-l="Chỉ rule này bắt được">${onlyCell(r, s)}</td></tr>`;
}

function ruleMatches(r) {
  const q = $("q").value.trim().toLowerCase(), show = $("fShow").value, dim = $("fDim").value, st = DQ.S.stats;
  if (DQ.grp !== "all" && r.group !== DQ.grp) return false;
  if (dim && DQ.S.catalog.rule_dim[r.code] !== dim) return false;
  if (q && !r.code.toLowerCase().includes(q) && !r.desc.toLowerCase().includes(q)) return false;
  if (show === "hit") return !!st && sum(st.rules[r.code].flagged) > 0;
  if (show === "param") return r.editable.length > 0;
  if (show === "wait") return r.waiting;
  if (show === "off") return !curRule(r).on;
  if (show === "changed") return ruleChanged(r);
  return true;
}

function renderRules() {
  const C = DQ.S.catalog;
  const html = C.group_order.map(g => {
    const st = DQ.S.stats, hits = r => (st ? sum(st.rules[r.code].flagged) : 0);
    const rows = DQ.S.rules.rules.filter(r => r.group === g && ruleMatches(r)).sort((a, b) => hits(b) - hits(a));
    if (!rows.length) return "";
    const note = g === "attribute" ? "chỉ ghi cờ cảnh báo, chuyến vẫn tính vào mọi KPI"
      : "vi phạm thì chuyến bị loại khỏi KPI liên quan";
    const head = `<tr class="grp-row"><td colspan="6"><strong>${C.group_vn[g]}</strong> · ${rows.length} rule
      · ${note}</td></tr>`;
    return head + rows.map(ruleRow).join("");
  }).join("");
  document.querySelector("#ruleTable tbody").innerHTML = html
    || '<tr><td colspan="6" class="muted">Không có rule nào khớp bộ lọc.</td></tr>';
}

/* ---------- Chung ---------- */
function impactLine(p) {
  const moved = p.rules.filter(r => paramsMoved(r) && curRule(r).on).map(r => `${r.code}: ${previewText(r)}`);
  const off = p.rules.filter(r => r.on && !curRule(r).on).map(r => `tắt ${r.code}`);
  const parts = [...moved, ...off];
  return parts.length ? `Ước tính theo dữ liệu đã nạp: ${parts.join(" · ")}` : "";
}

function updateSavebar() {
  const p = pending(), n = p.rules.length + p.kpis.length;
  const detail = p.rules.length && p.kpis.length ? ` (${p.rules.length} rule, ${p.kpis.length} KPI)` : "";
  $("savebar").hidden = n === 0;
  $("pendingText").textContent = `${n} thay đổi chưa lưu${detail}`;
  $("pendingImpact").textContent = impactLine(p);
  renderHead();
}

function renderAll() {
  renderHead();
  renderScore();
  renderRules();
  renderKpiChips();
  renderKpis();
  renderHistory();
  updateSavebar();
}

async function load() {
  DQ.S = await api("/api/dq/state");
  DQ.edits = { rules: {}, kpis: {} };
  renderAll();
  if (DQ.S.stats_job.running) pollStats();
}

function setRuleEdit(code, patch) {
  const old = DQ.edits.rules[code] || {};
  DQ.edits.rules[code] = { ...old, ...patch, params: { ...(old.params || {}), ...(patch.params || {}) } };
  if (!ruleChanged(ruleOf(code))) delete DQ.edits.rules[code];
  renderRules();
  updateSavebar();
  refreshRuleDlg();
}

function setKpiEdit(code, patch) {
  DQ.edits.kpis[code] = { ...(DQ.edits.kpis[code] || {}), ...patch };
  if (!kpiChanged(kpiOf(code))) delete DQ.edits.kpis[code];
  renderKpis();
  updateSavebar();
  refreshKpiDlg();
}

async function pollStats() {
  DQ.S.stats_job = await api("/api/dq/stats/status");
  renderHead();
  if (DQ.S.stats_job.running) return setTimeout(pollStats, 3000);
  const keep = DQ.edits;
  await load();
  DQ.edits = keep;
  renderAll();
  toast(DQ.S.stats_job.error ? "Tính lại số liệu bị lỗi." : "Đã tính lại số liệu vi phạm.");
}

function selectTab(btn) {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x === btn));
  document.querySelectorAll(".panel").forEach(p => { p.hidden = p.id !== "tab-" + btn.dataset.tab; });
}

function selectGroup(btn) {
  DQ.grp = btn.dataset.grp;
  document.querySelectorAll("[data-grp]").forEach(c => c.classList.toggle("on", c === btn));
  renderRules();
}

document.addEventListener("change", e => {
  const t = e.target, d = t.dataset;
  const inTable = !t.closest("dialog"); // công tắc ở bảng: hỏi xác nhận ngay bằng hộp giữa màn hình
  if (d.rule) inTable ? quickToggle("rules", d.rule, t.checked) : setRuleEdit(d.rule, { on: t.checked });
  else if (d.code && d.k) {
    if (t.value === "") return renderRules();
    setRuleEdit(d.code, { params: { [d.k]: Number(t.value) } });
  } else if (d.kpi) inTable ? quickToggle("kpis", d.kpi, t.checked) : setKpiEdit(d.kpi, { on: t.checked });
  else if (d.op !== undefined && t.matches("select")) setKpiEdit(d.op, { op: t.value || null });
  else if (d.thr) setKpiEdit(d.thr, { thr: t.value === "" ? null : Number(t.value) });
  else if (["fShow", "fDim"].includes(t.id)) renderRules();
  else if (t.id === "kShow") renderKpis();
});

document.addEventListener("click", e => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.open) openRule(t.dataset.open);
  else if (t.dataset.kopen) openKpi(t.dataset.kopen);
  else if (t.hasAttribute("data-close")) t.closest("dialog").close();
  else if (t.dataset.grp) selectGroup(t);
  else if (t.dataset.kgrp) selectKpiGroup(t);
  else if (t.dataset.tab) selectTab(t);
});

$("q").addEventListener("input", renderRules);
$("kq").addEventListener("input", () => renderKpis()); // renderKpis nằm ở rules_kpi.js, nạp sau
$("btnReset").addEventListener("click", () => {
  DQ.edits = { rules: {}, kpis: {} };
  renderAll();
  refreshRuleDlg();
  refreshKpiDlg();
});
$("btnStats").addEventListener("click", async () => {
  try {
    DQ.S.stats_job = await api("/api/dq/stats/refresh", {});
    renderHead();
    pollStats();
  } catch (err) {
    toast(err.message);
  }
});
window.addEventListener("beforeunload", e => {
  if (DQ.S && pending().rules.length + pending().kpis.length) e.preventDefault();
});

document.addEventListener("DOMContentLoaded", () => {
  $("grpChips").innerHTML = '<button class="chip on" data-grp="all" type="button">Tất cả</button>';
  load().then(() => {
    const C = DQ.S.catalog;
    $("grpChips").innerHTML += C.group_order
      .map(g => `<button class="chip" data-grp="${g}" type="button">${C.group_vn[g]}</button>`).join("");
    $("fDim").innerHTML += Object.entries(C.dim_vn).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  }).catch(err => {
    $("migrationNote").hidden = false;
    $("migrationNote").textContent = "Không tải được dữ liệu: " + err.message;
  });
});
