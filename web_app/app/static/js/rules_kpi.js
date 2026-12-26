/* Trang DQ Rule & KPI (NBINH): tab KPI (lọc, ngưỡng cảnh báo) và hộp chi tiết KPI.
   Dùng biến DQ và các hàm tiện ích trong rules.js, biểu đồ trong rules_chart.js. */
// Các năm có file đã nạp, lấy từ máy chủ (không ghi cứng).
const kpiYears = () => Object.keys(DQ.S.kpi_sums.years).map(Number).sort((a, b) => a - b);
function yearRange() {
  const y = kpiYears();
  return y.length > 1 ? `${y[0]}–${y[y.length - 1]}` : `${y[0] || ""}`;
}

function kfmt(k, v) {
  if (v == null) return "—";
  if (k.unit === "%") return fmt(v, 2) + "%";
  if (k.unit === "USD") return "$" + fmt(v, Math.abs(v) >= 1e6 ? 0 : 2);
  return fmt(v, Math.abs(v) >= 1000 ? 0 : 2);
}

function hitOf(c, v) {
  if (!c.op || c.thr == null || v == null) return false;
  return { ">": v > c.thr, ">=": v >= c.thr, "<": v < c.thr, "<=": v <= c.thr }[c.op];
}

const hitYears = (k, c) => kpiYears().filter(y => hitOf(c, k.years[y]));

function kpiState(k, c) { // off | unset | hit | ok
  if (!c.on) return "off";
  if (!c.op || c.thr == null) return "unset";
  return hitOf(c, k.value) || hitYears(k, c).length ? "hit" : "ok";
}

function kpiStatus(k, c) {
  const s = kpiState(k, c);
  if (s === "off") return pill("neutral", "Đã tắt");
  if (s === "unset") return pill("neutral", "Chưa đặt ngưỡng");
  if (hitOf(c, k.value)) return pill("bad", "⚠ Vượt ngưỡng (toàn kho)");
  const n = hitYears(k, c).length;
  return n ? pill("bad", `⚠ ${n} năm vượt ngưỡng`) : pill("good", "✓ Bình thường");
}

function kcompact(k, v) { // số gọn cho bảng: 108,9 triệu; 2,56 tỷ; 22,83%
  if (v == null) return "—";
  if (k.unit === "%") return fmt(v, 2) + "%";
  if (Math.abs(v) >= 1e9) return fmt(v / 1e9, 2) + " tỷ";
  if (Math.abs(v) >= 1e6) return fmt(v / 1e6, 1) + " triệu";
  return fmt(v, 2);
}

function yearDelta(k) { // năm mới nhất so với năm trước: % thay đổi, KPI dạng % thì chênh điểm %
  const [y0, y1] = kpiYears().slice(-2), a = k.years[y0], b = k.years[y1];
  if (a == null || b == null) return "";
  return k.unit === "%" ? `${signed(b - a, 2)} điểm %` : a ? `${signed(100 * (b - a) / Math.abs(a), 1)}%` : "";
}

function kpiThrCell(k, c) {
  const text = c.op && c.thr != null ? `${c.op} ${kfmt(k, c.thr)}` : "Chưa đặt";
  const cls = sameOpt(c.op || null, k.op || null) && sameOpt(c.thr, k.thr) ? "thr" : "thr changed";
  const st = kpiState(k, c), status = st === "hit" || st === "ok" ? `<div>${kpiStatus(k, c)}</div>` : "";
  return `<div class="kset"><span class="${cls}${c.op ? "" : " muted"}">${text}</span>
    <button class="penbtn" data-kopen="${k.code}" type="button" aria-label="Sửa ngưỡng ${k.code}"
      title="Sửa ngưỡng">${PEN}</button></div>${status}`;
}

function kpiRow(k) {
  const c = curKpi(k), last = kpiYears()[kpiYears().length - 1], vLast = k.years[last];
  return `<tr class="${kpiChanged(k) ? "pending" : ""} ${c.on ? "" : "off"}">
    <td>${switchHtml("data-kpi", k.code, c.on)}</td>
    <td><button class="rcode kname" data-kopen="${k.code}" type="button">${esc(k.name)}</button>
      <div class="rdesc"><code>${k.code}</code></div></td>
    <td data-l="Ngưỡng cảnh báo">${kpiThrCell(k, c)}</td><td data-l="Đơn vị">${esc(k.unit)}</td>
    <td class="num ${hitOf(c, k.value) ? "hit" : ""}" data-l="Toàn kho"><strong>${kcompact(k, k.value)}</strong></td>
    <td class="num ${hitOf(c, vLast) ? "hit" : ""}" data-l="Năm ${last} so với ${last - 1}">${kcompact(k, vLast)}
      <div class="muted small">${yearDelta(k)}</div></td></tr>`;
}

function kpiMatches(k) {
  const q = $("kq").value.trim().toLowerCase(), show = $("kShow").value, c = curKpi(k);
  if (DQ.kgrp !== "all" && DQ.S.catalog.kpi_group[k.code] !== DQ.kgrp) return false;
  if (q && !k.name.toLowerCase().includes(q) && !k.code.toLowerCase().includes(q)) return false;
  if (show === "changed") return kpiChanged(k);
  if (show === "set") return c.on && !!c.op && c.thr != null;
  return !show || kpiState(k, c) === show;
}

function renderKpiChips() {
  const C = DQ.S.catalog, used = new Set(DQ.S.kpis.map(k => C.kpi_group[k.code]).filter(Boolean));
  const groups = ["all", ...Object.keys(C.kpi_group_vn).filter(g => used.has(g))];
  $("kChips").innerHTML = groups.map(g => `<button class="chip ${g === DQ.kgrp ? "on" : ""}" data-kgrp="${g}"
    type="button">${g === "all" ? "Tất cả" : C.kpi_group_vn[g]}</button>`).join("");
}

function selectKpiGroup(btn) {
  DQ.kgrp = btn.dataset.kgrp;
  document.querySelectorAll("[data-kgrp]").forEach(c => c.classList.toggle("on", c === btn));
  renderKpis();
}

function outsideNote() {
  const n = DQ.S.kpi_sums.outside_trips;
  return n > 0 ? ` ${fmt(n)} chuyến có ngày đón ngoài ${yearRange()} chỉ nằm trong số toàn kho.` : "";
}

function renderKpis() {
  const ys = kpiYears();
  $("kpiYearHead").innerHTML = ys.length > 1
    ? `Năm ${ys[ys.length - 1]}<div class="th-sub">so với ${ys[ys.length - 2]}</div>` : `Năm ${ys[0] || ""}`;
  const C = DQ.S.catalog, order = Object.keys(C.kpi_group);
  const html = Object.keys(C.kpi_group_vn).map(g => {
    const rows = DQ.S.kpis.filter(k => C.kpi_group[k.code] === g && kpiMatches(k))
      .sort((a, b) => order.indexOf(a.code) - order.indexOf(b.code));
    if (!rows.length) return "";
    return `<tr class="grp-row"><td colspan="6"><strong>${C.kpi_group_vn[g]}</strong> · ${rows.length} KPI</td></tr>`
      + rows.map(kpiRow).join("");
  }).join("");
  document.querySelector("#kpiTable tbody").innerHTML = html
    || '<tr><td colspan="6" class="muted">Không có KPI nào khớp bộ lọc.</td></tr>';
}

/* ---------- Hộp chi tiết KPI ---------- */
function kpiDeps(code) {
  const C = DQ.S.catalog;
  const groups = Object.keys(C.group_kpis).filter(g => C.group_kpis[g].includes(code));
  if (!groups.length) return "Không phụ thuộc rule: tính trên mọi chuyến trong kho.";
  const names = groups.map(g => `<strong>${C.group_vn[g]}</strong>`).join(", ");
  return `Chuyến bị rule nhóm ${names} gắn cờ bị loại khỏi KPI này. Tắt hoặc đổi ngưỡng các rule đó làm đổi giá trị
    của KPI cho các file nạp sau.`;
}

const FILTER_VN = {
  IsAmountUsable: "số tiền hợp lệ", IsDistanceUsable: "quãng đường hợp lệ", IsTimeUsable: "thời gian hợp lệ",
  IsElectronicTipObservable: "thanh toán bằng thẻ", PassengerGroupKey: "biết số khách", FareAmount: "cước lớn hơn 0",
};
function filterText(f) {
  const keys = Object.keys(f || {});
  return keys.length ? `Chuyến có ${keys.map(k => FILTER_VN[k] || k).join(", ")}.` : "Tất cả chuyến.";
}

const OP_VN = { "<": "nhỏ hơn (<)", "<=": "nhỏ hơn hoặc bằng (≤)", ">": "lớn hơn (>)", ">=": "lớn hơn hoặc bằng (≥)" };
const kunit = k => (k.unit === "%" ? "%" : k.unit.split("/")[0]);
const thrLabel = (k, c) => `${c.op.replace("<=", "≤").replace(">=", "≥")} ${fmt(c.thr, 2).replace(/,00$/, "")}`
  + (k.unit === "%" ? "%" : ` ${kunit(k)}`);

function kpiMiles(k) { // dòng tóm tắt dưới biểu đồ, như v3
  const [y0, y1] = kpiYears().slice(-2), pts = kpiYears().filter(y => k.years[y] != null);
  if (!pts.length) return "";
  const pick = better => pts.reduce((a, y) => (better(k.years[y], k.years[a]) ? y : a));
  const top = pick((x, y) => x > y), low = pick((x, y) => x < y);
  const delta = yearDelta(k);
  return `<div class="miles"><div>Mới nhất ${y1}: <strong>${kcompact(k, k.years[y1])}</strong>${delta
    ? `, ${delta} so với ${y0}` : ""}</div><div>Cao nhất ${kcompact(k, k.years[top])} (${top}) · Thấp nhất
    ${kcompact(k, k.years[low])} (${low})</div></div>`;
}

function kpiChart(k, c) {
  const thr = c.on && c.op && c.thr != null;
  const pts = kpiYears().map(y => ({ x: String(y), v: k.years[y], hit: hitOf(c, k.years[y]) }));
  return trendHtml("kpi", pts, {
    name: `${k.name} theo năm`, text: v => kcompact(k, v), all: true,
    thr: thr ? c.thr : null, thrText: thr ? `Ngưỡng ${thrLabel(k, c)}` : "",
  }) + kpiMiles(k);
}

function kpiYearTable(k, c) {
  const head = k.unit === "%" ? "Giá trị" : k.unit[0].toUpperCase() + k.unit.slice(1);
  const rows = kpiYears().slice().reverse().map(y => `<tr><td>${y}</td><td class="num">${kfmt(k, k.years[y])}</td>
    <td>${hitOf(c, k.years[y]) ? '<span class="kstate hit">Vượt ngưỡng</span>' : ""}</td></tr>`).join("");
  return `<table class="data-table">${th(["Năm", { t: head, num: true }, ""])}<tbody>${rows}</tbody></table>`;
}

function kpiThrBox(k) {
  const name = k.name[0].toLowerCase() + k.name.slice(1);
  return `<div class="dkbox"><div class="dkrow" id="kdEmpty"><span class="muted" id="kdNone"></span>
      <span class="grow"></span><button class="btn-ghost" data-kset="${k.code}" type="button">Đặt ngưỡng</button></div>
    <div class="dkform" id="kdForm"><span>Báo khi ${esc(name)}</span>
      <select class="kpi-op" data-op="${k.code}" aria-label="Phép so sánh">${Object.entries(OP_VN)
        .map(([o, t]) => `<option value="${o}">${t}</option>`).join("")}</select>
      <input class="param" type="number" step="any" placeholder="nhập số" data-thr="${k.code}"
        aria-label="Giá trị ngưỡng"> ${esc(kunit(k))}</div>
    <div class="kstate" id="kdState" role="status"></div>
    <div class="dkrow" id="kdActs"><span class="muted small" id="kdDiff"></span><span class="grow"></span>
      <button class="btn-ghost" data-kdrop="${k.code}" type="button">Bỏ ngưỡng</button></div></div>`;
}

function openKpi(code) {
  const k = kpiOf(code), c = curKpi(k);
  DQ.openKpi = code;
  const unit = (k.unit === "%" ? "" : `${k.unit} · `) + "toàn kho";
  $("kpiDlg").innerHTML = `<div class="dhead"><div><h3 id="kdTitle">${esc(k.name)}</h3>
      <div class="dsub"><code>${k.code}</code> · ${esc(k.version)}</div></div>${closeBtn()}</div>
    ${dialogTop(kcompact(k, k.value), unit, "data-kpi", code, c.on)}
    <div id="kdChart"></div>
    <h4>Ngưỡng cảnh báo</h4>${kpiThrBox(k)}
    <h4>Tính trên</h4><p class="tight">${filterText(k.filter)}</p>
    <h4>Công thức</h4><pre class="formula">${esc(k.formula)}</pre>
    <h4>Theo năm đón khách</h4><div id="kdYears"></div>
    <p class="muted small">${kpiDeps(code)}${outsideNote()}</p>
    ${dialogFoot("kdFoot", `data-kundo="${code}"`, "data-ksave")}`;
  refreshKpiDlg();
  if (!$("kpiDlg").open) $("kpiDlg").showModal();
}

function kpiStateText(k, c) {
  if (c.thr == null) return ["", "Nhập số để xem năm nào sẽ bị cảnh báo."];
  const ys = hitYears(k, c), all = hitOf(c, k.value), saved = sameOpt(c.op, k.op) && sameOpt(c.thr, k.thr);
  if (!ys.length && !all) return ["ok", "Chưa năm nào vượt ngưỡng."];
  const what = [...ys, ...(all ? ["toàn kho"] : [])].join(", ");
  return ["hit", `${saved ? "Đang cảnh báo" : "Sẽ cảnh báo"}: ${what}.`];
}

function refreshKpiDlg() { // chỉ cập nhật phần phụ thuộc giá trị đang sửa, không vẽ lại ô đang gõ
  const k = DQ.openKpi && kpiOf(DQ.openKpi);
  if (!k || !$("kdChart")) return;
  const c = curKpi(k), dlg = $("kpiDlg"), had = !!k.op, changed = !sameOpt(c.op, k.op) || !sameOpt(c.thr, k.thr);
  dlg.querySelector(`[data-kpi="${k.code}"]`).checked = c.on;
  $("data-kpiOn").textContent = onLabel(c.on);
  $("kdChart").innerHTML = kpiChart(k, c);
  $("kdYears").innerHTML = kpiYearTable(k, c);
  $("kdEmpty").hidden = !!c.op;
  $("kdForm").hidden = $("kdState").hidden = !c.op;
  $("kdNone").textContent = had ? `Sẽ bỏ ngưỡng ${thrLabel(k, k)}.` : "KPI này chưa có ngưỡng nên không cảnh báo.";
  if (c.op) {
    dlg.querySelector(`[data-op="${k.code}"]`).value = c.op;
    const inp = dlg.querySelector(`[data-thr="${k.code}"]`);
    if (document.activeElement !== inp) inp.value = c.thr ?? "";
    const [cls, txt] = kpiStateText(k, c);
    $("kdState").className = "kstate " + cls;
    $("kdState").textContent = txt;
  }
  $("kdDiff").textContent = changed && c.op && had ? `Đang dùng: ${thrLabel(k, k)}` : "";
  $("kdActs").hidden = !c.op || (changed && !had);
  dlg.querySelector("[data-kdrop]").hidden = changed;
  $("kdFoot").hidden = !kpiChanged(k);
}

$("kpiDlg").addEventListener("close", () => { DQ.openKpi = null; });
document.addEventListener("click", e => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.kundo) {
    delete DQ.edits.kpis[t.dataset.kundo];
    openKpi(t.dataset.kundo);
    renderKpis();
    updateSavebar();
  } else if (t.hasAttribute("data-ksave")) {
    $("kpiDlg").close();
    openSave();
  } else if (t.dataset.kset) {
    const k = kpiOf(t.dataset.kset);
    setKpiEdit(k.code, { op: k.op || (k.code === "DQ_ISSUE_RATE" ? ">" : "<"), thr: k.thr ?? null });
    $("kpiDlg").querySelector("[data-thr]").focus();
  } else if (t.dataset.kdrop) {
    setKpiEdit(t.dataset.kdrop, { op: null, thr: null });
  }
});
