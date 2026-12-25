/* Trang DQ Rule & KPI (NBINH): hộp "Tạo rule" và "Tạo KPI".
   Chỉ có giao diện, chưa lưu vào DB: đồ án không yêu cầu, để phát triển sau.
   Hộp KPI xem trước giá trị thật từ các tổng của mart.agg_trip_daily (DQ.S.kpi_sums, chỉ đọc). */

// ---------- Tạo rule ----------
// Cột rule có thể kiểm tra: [nhóm, tên, đơn vị, loại]
const NEW_FIELDS = {
  trip_distance: ["distance", "Quãng đường", "dặm", "num"],
  avg_speed_mph: ["distance", "Tốc độ trung bình", "dặm/giờ", "num"],
  trip_duration_seconds: ["time", "Thời gian chuyến", "giây", "num"],
  pickup_datetime: ["time", "Giờ đón", "", "date"],
  total_amount: ["amount", "Tổng tiền", "USD", "num"], fare_amount: ["amount", "Tiền cước", "USD", "num"],
  tip_amount: ["amount", "Tiền tip", "USD", "num"], tolls_amount: ["amount", "Phí cầu đường", "USD", "num"],
  airport_fee: ["amount", "Phí sân bay", "USD", "num"],
  passenger_count: ["attribute", "Số hành khách", "khách", "num"],
  pu_location_id: ["attribute", "Khu vực đón", "", "code"],
  payment_type: ["attribute", "Hình thức thanh toán", "", "code"],
};
const NEW_OPS = {
  num: { "<": "nhỏ hơn", "<=": "nhỏ hơn hoặc bằng", ">": "lớn hơn", ">=": "lớn hơn hoặc bằng", null: "bị trống" },
  date: { before: "trước ngày", after: "sau ngày", null: "bị trống" },
  code: { in: "thuộc danh sách", notin: "không thuộc danh sách", null: "bị trống" },
};
const options = (obj, label = v => v) =>
  Object.entries(obj).map(([k, v]) => `<option value="${k}">${esc(label(v))}</option>`).join("");
const toCode = t => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toUpperCase()
  .replace(/[^A-Z0-9]+/g, "_").replace(/^[_0-9]+|_+$/g, "");
const fieldErr = id => `<div class="err" id="${id}Err" role="alert"></div>`;
const showErr = (id, msg) => {
  $(id + "Err").textContent = msg || "";
  $(id).classList.toggle("invalid", !!msg);
};
const createFoot = label => `<div class="actions"><button class="btn-ghost" data-close type="button">Hủy</button>
  <button class="btn-primary" id="cdSave" type="button">${label}</button></div>`;

function openNewRule() {
  $("createDlg").innerHTML = `<div class="dhead"><h3 id="cdTitle">Tạo rule mới</h3>${closeBtn()}</div>
    <div class="field"><label for="nrCode">Mã rule</label>
      <input id="nrCode" maxlength="64" autocomplete="off" placeholder="VD: TRIP_TOO_SHORT">${fieldErr("nrCode")}</div>
    <div class="field"><label for="nrDesc">Mô tả</label>
      <input id="nrDesc" maxlength="200" autocomplete="off" placeholder="VD: Quãng đường quá ngắn">
      ${fieldErr("nrDesc")}</div>
    <div class="field"><label for="nrField">Vi phạm khi</label><div class="ncond">
      <select id="nrField">${options(NEW_FIELDS, f => f[1])}</select>
      <select id="nrOp" aria-label="Điều kiện"></select>
      <input id="nrVal" class="nval" placeholder="nhập số" aria-label="Giá trị"><span id="nrUnit"></span></div>
      ${fieldErr("nrVal")}</div>
    <div class="nsum" id="nrSum" aria-live="polite"></div>
    <p class="muted nnote">Rule mới được lưu ở trạng thái <strong>chờ kích hoạt</strong>: chưa kiểm tra chuyến nào
      cho đến khi pipeline có phần xử lý cho rule này.</p>${createFoot("Tạo rule")}`;
  fillRuleOps();
  $("createDlg").showModal();
  $("nrCode").focus();
}

function fillRuleOps() {
  const f = NEW_FIELDS[$("nrField").value];
  $("nrOp").innerHTML = options(NEW_OPS[f[3]]);
  $("nrVal").type = f[3] === "date" ? "date" : f[3] === "num" ? "number" : "text";
  $("nrVal").placeholder = f[3] === "code" ? "VD: 1, 2" : "nhập số";
  $("nrVal").value = "";
  ruleSummary();
}

function ruleSummary() {
  const f = NEW_FIELDS[$("nrField").value], op = $("nrOp").value, v = $("nrVal").value.trim(), C = DQ.S.catalog;
  $("nrVal").hidden = $("nrUnit").hidden = op === "null";
  $("nrUnit").textContent = f[2];
  const ask = { num: "Nhập số", date: "Chọn ngày", code: "Nhập mã" }[f[3]];
  const val = f[3] === "num" && v !== "" ? fmt(Number(v), v.includes(".") ? v.split(".")[1].length : 0) : v;
  const cond = op === "null" ? `${f[1].toLowerCase()} bị trống`
    : `${f[1].toLowerCase()} ${NEW_OPS[f[3]][op]} ${val}${f[2] ? " " + f[2] : ""}`;
  const effect = f[0] === "attribute" ? "chuyến vi phạm chỉ bị cảnh báo, không bị loại khỏi KPI"
    : `chuyến vi phạm sẽ bị loại khỏi ${kpiNames(C.group_kpis[f[0]])}`;
  $("nrSum").innerHTML = (op !== "null" && !v ? `<div>${ask} để xem câu tóm tắt.</div>`
    : `<div><strong>Vi phạm khi ${esc(cond)}.</strong></div>`)
    + `<div class="muted small">Nhóm ${C.group_vn[f[0]]}: ${effect}.</div>`;
}

function checkNewRule() {
  const code = $("nrCode").value.trim(), taken = DQ.S.rules.rules.some(r => r.code === code);
  showErr("nrCode", !code ? "Nhập mã rule." : !/^[A-Z][A-Z0-9_]*$/.test(code)
    ? "Mã chỉ gồm chữ in hoa, số và dấu _, bắt đầu bằng chữ." : taken ? "Đã có rule mã này." : "");
  showErr("nrDesc", $("nrDesc").value.trim() ? "" : "Nhập mô tả.");
  showErr("nrVal", $("nrOp").value === "null" || $("nrVal").value.trim() ? "" : "Nhập giá trị.");
  return !["nrCode", "nrDesc", "nrVal"].some(id => $(id + "Err").textContent);
}

// ---------- Tạo KPI ----------
// Số liệu: [tên, đơn vị, nhóm hợp lệ, tổng trong kpi_sums, chia cho, tên gọi khi đặt tên KPI]
const MEAS = {
  n: ["Số chuyến", "chuyến", "", "n", 1], total: ["Tổng tiền", "USD", "amount", "rev", 1, "Doanh thu"],
  gross: ["Tổng tiền gộp", "USD", "", "gross", 1, "Doanh thu gộp"], fare: ["Tiền cước", "USD", "amount", "fare", 1],
  tip: ["Tiền tip", "USD", "amount", "tipn", 1], tolls: ["Phí cầu đường", "USD", "amount", "tolls", 1],
  extra: ["Phụ phí", "USD", "amount", "extra", 1], mta: ["Thuế MTA", "USD", "amount", "mta", 1],
  impr: ["Phí cải thiện", "USD", "amount", "impr", 1], cong: ["Phí kẹt xe", "USD", "amount", "cong", 1],
  airp: ["Phí sân bay", "USD", "amount", "airp", 1], dist: ["Quãng đường", "dặm", "distance", "dist", 1],
  hour: ["Số giờ chạy", "giờ", "time", "dur", 3600], minute: ["Số phút chạy", "phút", "time", "dur", 60],
  pax: ["Số khách", "khách", "pax", "pax", 1], bad: ["Số chuyến bị loại", "chuyến", "", "bad", 1],
};
const COUNT_OF = { "": "n", amount: "na", distance: "nd", time: "nt", pax: "npax" };
const VALID_VN = { amount: "số tiền hợp lệ", distance: "cự ly hợp lệ", time: "thời gian hợp lệ",
  pax: "số khách đã biết", td: "cự ly và thời gian hợp lệ" };
const MART_COL = { n: "trip_count", rev: "revenue_net", gross: "revenue_gross", na: "trip_count_amount_ok",
  fare: "fare_net", tipn: "tip_net", tolls: "tolls_net", extra: "extra_net", mta: "mta_tax_net",
  impr: "improvement_net", cong: "congestion_net", airp: "airport_net", nd: "trip_count_dist_ok",
  dist: "distance_sum_dist_ok", nt: "trip_count_time_ok", dur: "duration_sum_time_ok", dtd: "distance_sum_td_ok",
  utd: "duration_sum_td_ok", pax: "passenger_sum_valid", npax: "trip_count_passenger_valid",
  bad: "trip_count_dq_issue" };
const PER = { n: "mỗi chuyến", hour: "mỗi giờ", minute: "mỗi phút", dist: "mỗi dặm", pax: "mỗi khách" };
let nkNameTyped = false, nkUnitTyped = false;

// Nhóm chung của hai số liệu; null nếu mart chưa cộng sẵn tổ hợp này.
function nkGroup(a, b) {
  const g = [...new Set([a, b].filter(k => k).map(k => MEAS[k][2]).filter(Boolean))];
  if (g.length < 2) return g[0] || "";
  return g.sort().join() === "distance,time" ? "td" : null;
}
function nkKey(k, g) {
  if (k === "n") return COUNT_OF[g] || "n";
  if (g === "td") return MEAS[k][2] === "distance" ? "dtd" : "utd";
  return MEAS[k][3];
}

function kpiCalc() {
  const a = $("nkA").value, op = $("nkOp").value, b = op ? $("nkB").value : null;
  const A = MEAS[a], B = b && MEAS[b], g = nkGroup(a, b);
  const sign = { "/": "÷", "+": "+", "-": "−" }[op];
  const pct = op === "/" && A[1] === B[1];
  const unit = !op || op !== "/" ? A[1] : pct ? "%" : `${A[1]}/${B[1]}`;
  let name = A[0];
  if (op === "/" && PER[b] && !pct) name = `${A[5] || A[0]} ${PER[b]}`;
  else if (pct) name = `Tỷ lệ ${A[0].toLowerCase()} trên ${B[0].toLowerCase()}`;
  else if (op) name = `${A[0]} ${sign} ${B[0].toLowerCase()}`;
  const calc = { unit, name, g };
  if (g === null) return { ...calc, error: "Kho chưa cộng sẵn số cho tổ hợp này, chưa xem trước được." };
  if (op && op !== "/" && A[1] !== B[1]) {
    return { ...calc, error: "Chỉ cộng hoặc trừ được hai số liệu cùng đơn vị." };
  }
  const part = (k, s) => s[nkKey(k, g)] / MEAS[k][4];
  calc.get = s => {
    if (!s) return null;
    const x = part(a, s), y = b ? part(b, s) : null;
    if (op === "/") return y ? x / y * (pct ? 100 : 1) : null;
    return op === "+" ? x + y : op === "-" ? x - y : x;
  };
  const col = k => `SUM(${MART_COL[nkKey(k, g)]})${MEAS[k][4] > 1 ? ` / ${MEAS[k][4]}` : ""}`;
  calc.sql = op ? `${col(a)} ${op} ${op === "/" && MEAS[b][4] > 1 ? `(${col(b)})` : col(b)}${pct ? " * 100" : ""}`
    : col(a);
  calc.count = (a === "n" || b === "n") && g;
  return calc;
}

function nkVal(v, unit) {
  if (v == null || !isFinite(v)) return "—";
  if (Math.abs(v) >= 1e9) return `${fmt(v / 1e9, 2)} tỷ`;
  if (Math.abs(v) >= 1e6) return `${fmt(v / 1e6, 1)} triệu`;
  return unit === "%" ? `${fmt(v, 2)}%` : fmt(v, Math.abs(v) < 100 ? 2 : 0);
}

function kpiSummary() {
  const c = kpiCalc(), S = DQ.S.kpi_sums, years = Object.keys(S.years).sort(), y = years[years.length - 1];
  $("nkB").hidden = !$("nkOp").value;
  if (!nkNameTyped) $("nkName").value = c.name;
  if (!nkUnitTyped) $("nkUnit").value = c.unit;
  $("nkCode").textContent = toCode($("nkName").value) || "…";
  const op = $("nkWarnOp").value;
  $("nkWarn").hidden = $("nkWarnUnit").hidden = !op;
  $("nkWarnUnit").textContent = $("nkUnit").value;
  $("nkSql").textContent = c.sql || "—";
  if (c.error) {
    $("nkSum").innerHTML = `<div class="err">${esc(c.error)}</div>`;
    return c;
  }
  const note = c.count ? `<div class="fxnote">“Số chuyến” ở đây chỉ đếm <strong>${fmt(S.all[COUNT_OF[c.g]])}</strong>
      trong ${fmt(S.all.n)} chuyến, là các chuyến có ${VALID_VN[c.g]}.</div>`
    : `<div class="muted small">Tính trên: ${c.g ? `chuyến có ${VALID_VN[c.g]}` : "tất cả chuyến"}.</div>`;
  const thr = Number($("nkWarn").value), hits = op && $("nkWarn").value.trim() !== "" ? years.filter(x => {
    const v = c.get(S.years[x]);
    return v != null && ({ ">": v > thr, ">=": v >= thr, "<": v < thr, "<=": v <= thr })[op];
  }) : null;
  $("nkSum").innerHTML = `<div class="nkval">Toàn kho <strong>${nkVal(c.get(S.all), c.unit)}</strong>
      · Năm ${y} <strong>${nkVal(c.get(S.years[y]), c.unit)}</strong>
      <span class="muted">${c.unit === "%" ? "" : esc(c.unit)}</span></div>${note}`
    + (hits ? `<div class="kstate ${hits.length ? "hit" : "ok"}">${hits.length ? `Sẽ cảnh báo: ${hits.join(", ")}.`
      : "Chưa năm nào vượt ngưỡng."}</div>` : "");
  return c;
}

function openNewKpi() {
  nkNameTyped = nkUnitTyped = false;
  $("createDlg").innerHTML = `<div class="dhead"><h3 id="cdTitle">Tạo KPI mới</h3>${closeBtn()}</div>
    <div class="field"><label for="nkA">KPI này tính gì?</label><div class="ncond">
      <select id="nkA">${options(MEAS, m => m[0])}</select>
      <select id="nkOp" aria-label="Phép tính"><option value="/">chia cho</option><option value="+">cộng với</option>
        <option value="-">trừ đi</option><option value="">để nguyên</option></select>
      <select id="nkB" aria-label="Số liệu thứ hai">${options(MEAS, m => m[0])}</select></div></div>
    <div class="nsum" id="nkSum" aria-live="polite"></div>
    <div class="field"><label for="nkName">Tên KPI</label>
      <input id="nkName" maxlength="80" autocomplete="off" placeholder="Tự đặt theo công thức, sửa lại được">
      ${fieldErr("nkName")}<div class="muted small">Mã KPI: <code id="nkCode"></code></div></div>
    <div class="field"><label for="nkWarnOp">Cảnh báo khi (không bắt buộc)</label><div class="ncond">
      <select id="nkWarnOp"><option value="">Không đặt</option>${options(OP_VN)}</select>
      <input id="nkWarn" class="nval" type="number" step="any" placeholder="nhập số" aria-label="Ngưỡng cảnh báo">
      <span id="nkWarnUnit"></span></div>${fieldErr("nkWarn")}</div>
    <details class="kcmore"><summary>Tùy chọn thêm</summary>
      <div class="field"><label for="nkUnit">Đơn vị</label><input id="nkUnit" maxlength="30" autocomplete="off"></div>
      <div class="field"><span class="lbl">Công thức trên mart.agg_trip_daily</span>
        <pre class="formula" id="nkSql"></pre></div></details>${createFoot("Tạo KPI")}`;
  $("nkA").value = "total";
  $("nkB").value = "n";
  kpiSummary();
  $("createDlg").showModal();
  $("nkA").focus();
}

function checkNewKpi() {
  const c = kpiSummary(), name = $("nkName").value.trim();
  const dup = DQ.S.kpis.some(k => k.name.toLowerCase() === name.toLowerCase());
  showErr("nkName", !name ? "Nhập tên KPI." : dup ? "Đã có KPI tên này, chọn tên khác." : "");
  showErr("nkWarn", $("nkWarnOp").value && $("nkWarn").value.trim() === ""
    ? "Nhập giá trị ngưỡng, hoặc chọn “Không đặt”." : "");
  return !c.error && !$("nkNameErr").textContent && !$("nkWarnErr").textContent;
}

// ---------- Sự kiện ----------
document.addEventListener("input", e => {
  const id = e.target.id;
  if (!e.target.closest("#createDlg")) return;
  if (id === "nrCode") e.target.value = e.target.value.toUpperCase().replace(/[\s-]+/g, "_");
  if (id === "nrField") fillRuleOps();
  else if (id.startsWith("nr")) ruleSummary();
  if (id === "nkName") nkNameTyped = true;
  if (id === "nkUnit") nkUnitTyped = true;
  if (id.startsWith("nk")) kpiSummary();
});
document.addEventListener("click", e => {
  if (e.target.id !== "cdSave") return;
  const isRule = !!$("nrCode");
  if (!(isRule ? checkNewRule() : checkNewKpi())) return;
  $("createDlg").close();
  toast(`Giao diện mẫu: chức năng tạo ${isRule ? "rule" : "KPI"} sẽ phát triển sau, chưa lưu vào DB.`);
});
$("btnNewRule").addEventListener("click", openNewRule);
$("btnNewKpi").addEventListener("click", openNewKpi);
