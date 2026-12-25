/* Trang DQ Rule & KPI (NBINH): hộp chi tiết rule (sửa ngưỡng, xu hướng), tab phiên bản và nhật ký.
   Dùng biến DQ và các hàm tiện ích trong rules.js, biểu đồ trong rules_chart.js. */
const thCell = c => `<th${c.num ? ' class="num"' : ""}>${c.t ?? c}</th>`;
const th = cells => `<thead><tr>${cells.map(thCell).join("")}</tr></thead>`;

const kpiNames = codes => codes.filter(c => c !== "DQ_ISSUE_RATE").map(c => (kpiOf(c) || { name: c }).name).join(", ");

function ruleImpactText(r) {
  if (r.group === "attribute") {
    return "Mã rule được ghi vào <code>AttributeQualityFlags</code>. Chuyến không bị loại khỏi KPI nào.";
  }
  const C = DQ.S.catalog;
  return `<code>${C.group_flag[r.group]}</code> thành false. Chuyến vẫn ở trong kho và vẫn tính vào Tổng chuyến,
    Doanh thu gộp, nhưng bị loại khỏi: ${kpiNames(C.group_kpis[r.group])}.`;
}

function ruleOffText(r, s) {
  const total = sum(s.flagged);
  if (r.group === "attribute") return `${fmt(s.only_group)} chuyến sẽ hết cảnh báo thuộc tính.`;
  return s.only_all
    ? `<strong>${fmt(s.only_all)}</strong> trong ${fmt(total)} chuyến vi phạm sẽ dùng được cho mọi KPI.
       Số còn lại vẫn bị rule khác bắt.`
    : `Không chuyến nào dùng được thêm: cả ${fmt(total)} chuyến đều đã bị rule khác bắt.`;
}

function previewYear(p, i) {
  if (!p) return "";
  const lo = p.lo[i], hi = p.hi ? p.hi[i] : null;
  return hi === lo ? fmt(lo) : hi === null ? `≥ ${fmt(lo)}` : lo === 0 ? `≤ ${fmt(hi)}` : `${fmt(lo)}–${fmt(hi)}`;
}

function ruleYearTable(r, s) { // năm mới nhất ở trên, như v3
  const st = DQ.S.stats, p = previewText(r) ? previewRule(r) : null;
  const rows = st.years.map((y, i) => `<tr><td>${y}</td><td class="num">${fmt(s.flagged[i])}</td>
    <td class="num">${smallPct(100 * s.flagged[i] / st.rows[i])}</td>
    ${p ? `<td class="num preview">${previewYear(p, i)}</td>` : ""}</tr>`).reverse().join("");
  const cells = ["Năm", { t: "Số chuyến", num: true }, { t: "Tỷ lệ", num: true }];
  if (p) cells.push({ t: "Theo ngưỡng mới", num: true });
  return `<table class="data-table">${th(cells)}<tbody>${rows}</tbody></table>`;
}

function ruleTrend(s) { // năm mới nhất so với năm liền trước
  const st = DQ.S.stats, n = st.years.length;
  if (n < 2) return "";
  const rate = i => 100 * s.flagged[i] / st.rows[i], a = rate(n - 2), b = rate(n - 1);
  const sub = `<div class="muted small">${smallPct(a)} → ${smallPct(b)}</div>`;
  let head;
  if (!sum(s.flagged)) head = '<span class="same">Chưa có vi phạm</span>';
  else if (!a) head = '<strong class="up">▲ Mới xuất hiện</strong>';
  else {
    const x = b / a;
    head = Math.abs(x - 1) < 0.1 ? '<span class="same">Gần như không đổi</span>'
      : x >= 2 ? `<strong class="up">▲ Gấp ${fmt(x, 1)} lần</strong>`
        : x > 1 ? `<strong class="up">▲ Tăng ${fmt(100 * (x - 1))}%</strong>`
          : `<strong class="down">▼ Giảm ${fmt(100 * (1 - x))}%</strong>`;
  }
  return `<h4>${st.years[n - 1]} so với ${st.years[n - 2]}</h4><div class="trendline">${head}${sub}</div>`;
}

const onLabel = on => (on ? "Đang bật" : "Đã tắt");
function dialogTop(value, unit, attr, code, on, lock = "") {
  return `<div class="dtop"><div class="kval">${value}<small>${unit}</small></div><span class="grow"></span>
    <span class="dkon" id="${attr}On">${onLabel(on)}</span>${switchHtml(attr, code, on, !!lock, lock)}</div>`;
}

function dialogFoot(id, undo, save) {
  return `<div class="dfoot" id="${id}" hidden><strong>Chưa lưu</strong><span class="grow"></span>
    <button class="btn-ghost" ${undo} type="button">Hủy</button>
    <button class="btn-primary" ${save} type="button">Lưu</button></div>`;
}

function openRule(code) {
  const r = ruleOf(code), C = DQ.S.catalog, s = DQ.S.stats && DQ.S.stats.rules[code];
  DQ.openRule = code;
  const thr = r.editable.length ? `<h4>Ngưỡng</h4><div class="dkbox"><div class="params">
      ${r.editable.map(k => paramInput(r, curRule(r), k)).join("")}<span id="rdHours"></span></div>
      <div class="muted small" id="rdPreview"></div></div>` : "";
  const range = code === "DATE_OUT_OF_DOMAIN"
    ? "<h4>Khoảng ngày cho phép</h4><p class=\"tight\">Theo tháng của file đang nạp.</p>" : "";
  const stats = s ? `${s.flagged.some(Boolean) ? `<h4>Nếu tắt riêng rule này</h4>
      <p class="tight">${ruleOffText(r, s)}</p>` : ""}
    <h4>Vi phạm theo năm của file</h4><div id="rdYears"></div>${ruleTrend(s)}`
    : '<p class="muted small">Chưa có số liệu vi phạm. Bấm “Tính lại số liệu”.</p>';
  $("ruleDlg").innerHTML = `<div class="dhead"><div><h3 id="rdTitle"><code>${code}</code></h3>
      <div class="dsub">${esc(r.desc)}</div></div>${closeBtn()}</div>
    ${dialogTop(s ? fmt(sum(s.flagged)) : "—", "chuyến vi phạm · toàn kho", "data-rule", code, curRule(r).on, r.lock)}
    ${r.lock ? `<div class="muted small">${esc(r.lock)}</div>` : ""}${range}${thr}
    <h4>Khi có vi phạm</h4><p class="tight">${ruleImpactText(r)}</p>${stats}
    <p class="muted small">Chiều chất lượng: ${C.dim_vn[C.rule_dim[code]] || "—"}
      (phân loại của giao diện, chưa có cột trong DB).</p>
    ${dialogFoot("rdFoot", `data-rundo="${code}"`, "data-rsave")}`;
  refreshRuleDlg();
  if (!$("ruleDlg").open) $("ruleDlg").showModal();
}

function refreshRuleDlg() { // chỉ cập nhật phần phụ thuộc giá trị đang sửa, không vẽ lại ô đang gõ
  const r = DQ.openRule && ruleOf(DQ.openRule);
  if (!r || !$("rdFoot")) return;
  const c = curRule(r), dlg = $("ruleDlg"), s = DQ.S.stats && DQ.S.stats.rules[r.code];
  dlg.querySelector(`[data-rule="${r.code}"]`).checked = c.on;
  $("data-ruleOn").textContent = onLabel(c.on);
  dlg.querySelectorAll(".param").forEach(i => {
    i.disabled = !c.on;
    i.classList.toggle("changed", !sameNum(c.params[i.dataset.k], r.params[i.dataset.k]));
  });
  if ($("rdHours")) $("rdHours").innerHTML = hoursText(r);
  const pv = previewText(r);
  if ($("rdPreview")) {
    $("rdPreview").textContent = pv ? `Theo dữ liệu đã nạp: ${pv}. Ngưỡng mới chỉ áp dụng cho file nạp sau.`
      : `Đang dùng: ${thrText(r).toLowerCase()}.`;
  }
  if (s && $("rdYears")) $("rdYears").innerHTML = ruleYearTable(r, s);
  $("rdFoot").hidden = !ruleChanged(r);
}

$("ruleDlg").addEventListener("close", () => { DQ.openRule = null; });
document.addEventListener("click", e => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.rundo) {
    delete DQ.edits.rules[t.dataset.rundo];
    openRule(t.dataset.rundo);
    renderRules();
    updateSavebar();
  } else if (t.hasAttribute("data-rsave")) {
    $("ruleDlg").close();
    openSave();
  }
});

/* ---------- Phiên bản & nhật ký ---------- */
function kpiLogValue(l, n) {
  if (!n.op) return "bỏ ngưỡng cảnh báo";
  const pct = (kpiOf(l.object_code) || {}).unit === "%";
  return `cảnh báo khi ${n.op} ${pct ? fmt(n.value * 100, 2) + "%" : fmt(n.value, 2)}`;
}

function logText(l) {
  const o = l.old_value, n = l.new_value, out = [];
  if (o.on !== n.on) out.push(n.on ? "Tắt → Bật" : "Bật → Tắt");
  if (l.object_type === "rule") {
    Object.keys(n.params || {}).forEach(k => {
      const before = o.params?.[k];
      if (JSON.stringify(before) !== JSON.stringify(n.params[k])) out.push(`${k}: ${before} → ${n.params[k]}`);
    });
  }
  if (l.object_type === "kpi" && (o.op !== n.op || o.value !== n.value)) out.push(kpiLogValue(l, n));
  if (l.version_from && l.version_to && l.version_from !== l.version_to) {
    out.push(`${l.version_from} → ${l.version_to}`);
  }
  return out.join(" · ");
}

function diffCell(v) {
  if (v.first) return muted("Bản đầu");
  return v.changed.length ? v.changed.map(c => `<code>${c}</code>`).join(", ") : muted("Giống bản trước");
}

function versionRow(v) {
  const R = DQ.S.rules;
  const off = v.off.length ? v.off.map(c => `<code>${c}</code>`).join(", ") : "—";
  const status = v.used ? pill("good", "Đã có file dùng") : pill("neutral", "Chờ kích hoạt");
  const canRestore = v.version !== R.open_version && DQ.S.schema_ready;
  const btn = canRestore
    ? `<button class="btn-ghost" data-restore="${esc(v.version)}" type="button">Khôi phục</button>` : "";
  return `<tr><td><strong>${esc(v.version)}</strong></td><td>${v.from} → ${v.to || "nay"}</td>
    <td>${diffCell(v)}</td><td>${off}</td><td>${status}</td><td>${btn}</td></tr>`;
}

function logRow(l) {
  return `<tr><td class="nowrap">${new Date(l.changed_at).toLocaleString("vi-VN")}</td>
    <td>${esc(l.changed_by)}</td><td><code>${esc(l.object_code)}</code></td><td>${esc(logText(l))}</td>
    <td>${l.effective_from || "ngay"}</td><td>${esc(l.reason)}</td></tr>`;
}

function renderHistory() {
  $("verBody").innerHTML = DQ.S.rules.versions.slice().reverse().map(versionRow).join("");
  $("logBody").innerHTML = DQ.S.log.map(logRow).join("")
    || '<tr><td colspan="6" class="muted">Chưa có thay đổi nào.</td></tr>';
}
