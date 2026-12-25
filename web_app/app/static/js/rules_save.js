/* Trang DQ Rule & KPI (NBINH): hộp xác nhận lưu, khôi phục phiên bản.
   Dùng biến DQ và các hàm tiện ích trong rules.js. */
const BY_KEY = "dqChangedBy";
// Rule mới luôn áp dụng từ lần nạp tiếp theo; máy chủ tự tính lại tháng này khi lưu.
function monthText() {
  const R = DQ.S.rules;
  return `<strong>Áp dụng từ lần nạp tiếp theo:</strong> file <strong>${R.next_month}</strong> trở đi`
    + (R.last_loaded_month ? ` (file mới nhất đã nạp: ${R.last_loaded_month})` : "")
    + ". Dữ liệu đã nạp giữ nguyên.";
}

function ruleDiffText(r) {
  const c = curRule(r), out = [];
  if (c.on !== r.on) out.push(c.on ? "Bật lại" : "Tắt");
  r.editable.forEach(k => {
    if (!sameNum(c.params[k], r.params[k])) out.push(`${k}: ${r.params[k]} → ${c.params[k]}`);
  });
  return out.join(", ");
}

function kpiDiffText(k) {
  const c = curKpi(k), out = [];
  if (c.on !== k.on) out.push(c.on ? "Bật lại" : "Tắt");
  if (!sameOpt(c.op || null, k.op || null) || !sameOpt(c.thr, k.thr)) {
    const unit = k.unit === "%" ? "%" : "";
    out.push(c.op && c.thr != null ? `cảnh báo khi ${c.op} ${fmt(c.thr, 2)}${unit}` : "bỏ ngưỡng cảnh báo");
  }
  return out.join(", ");
}

function versionCheck() {
  const R = DQ.S.rules, month = R.next_month;
  if (!R.open_used && month === R.open_from) {
    return `Phiên bản ${R.open_version} chưa có file nào dùng: sửa thẳng phiên bản này, không tạo phiên bản mới.`;
  }
  return `Đóng ${R.open_version} trước tháng ${month}, tạo phiên bản mới cho cả bộ ${R.rules.length} rule.`;
}

const lockedCodes = () => DQ.S.rules.rules.filter(r => r.lock).map(r => r.code).join(", ") || "Rule bắt buộc";

function saveChecks(p) {
  const R = DQ.S.rules;
  if (!p.rules.length) return [];
  const items = [
    ["ok", versionCheck()],
    ["ok", `Dữ liệu đã nạp (đến file ${R.last_loaded_month || "—"}) giữ nguyên, không nạp lại.`],
    ["ok", `${lockedCodes()} vẫn bật; dbt test assert_dq_rule_config_ready sẽ qua.`],
  ];
  const milesChanged = p.rules.some(r => r.params.max_miles !== undefined
    && !sameNum(curRule(r).params.max_miles, r.params.max_miles));
  if (milesChanged) {
    items.push(["note", "Nhóm cự ly trong FactTaxiTrip.sql vẫn chia mốc 100 dặm cố định, "
      + "đổi ngưỡng không làm đổi nhóm cự ly."]);
  }
  return items;
}

function ruleImpact(r) {
  const c = curRule(r), s = DQ.S.stats && DQ.S.stats.rules[r.code], C = DQ.S.catalog;
  if (!s) return "";
  if (r.on && !c.on) {
    return r.group === "attribute" ? `${fmt(s.only_group)} chuyến hết cảnh báo thuộc tính`
      : `khoảng ${fmt(s.only_group)} chuyến được tính lại vào KPI nhóm ${C.group_vn[r.group].toLowerCase()}`;
  }
  return c.on && paramsMoved(r) ? `số chuyến vi phạm ${previewText(r)}` : "";
}

function impactItems(p) {
  const C = DQ.S.catalog, items = [];
  p.rules.forEach(r => {
    const t = ruleImpact(r);
    if (t) items.push(`<code>${r.code}</code>: ${esc(t)}`);
  });
  const kpis = new Set(p.rules.filter(r => r.group !== "attribute").flatMap(r => C.group_kpis[r.group]));
  if (kpis.size) items.push(`KPI có thể đổi giá trị: ${[...kpis].map(k => `<code>${k}</code>`).join(", ")}`);
  p.kpis.forEach(k => {
    const c = curKpi(k), n = hitYears(k, c).length;
    if (c.on && c.op && c.thr != null) {
      items.push(`KPI <code>${k.code}</code>: ${n ? `${n} năm vượt ngưỡng` : "không năm nào vượt ngưỡng"}`
        + `${hitOf(c, k.value) ? ", toàn kho vượt ngưỡng" : ""}`);
    }
  });
  if (p.rules.length) {
    items.push(`Số trên ước tính theo dữ liệu ${yearRange()} đã nạp; rule mới chỉ áp dụng cho file nạp sau.`);
  }
  return items;
}

function refreshCheckList() {
  $("checkList").innerHTML = saveChecks(pending())
    .map(([cls, t]) => `<li class="${cls}">${esc(t)}</li>`).join("");
}

function kpiInputError() {
  const bad = pending().kpis.find(k => {
    const c = curKpi(k);
    return !c.op !== (c.thr == null);
  });
  return bad ? `KPI ${bad.code}: cần chọn cả điều kiện và ngưỡng, hoặc bỏ cả hai.` : "";
}

// Người đổi và lý do là bắt buộc: thiếu thì tô đỏ ô (sau khi đã gõ hoặc rời ô) và khóa nút lưu.
function requiredError(byId, reasonId) {
  const by = $(byId).value.trim(), reason = $(reasonId).value.trim();
  $(byId).classList.toggle("invalid", !by && $(byId).dataset.touched === "1");
  $(reasonId).classList.toggle("invalid", reason.length < 5 && $(reasonId).dataset.touched === "1");
  if (!by) return "Cần nhập người đổi.";
  if (reason.length < 5) return "Cần nhập lý do thay đổi (ít nhất 5 ký tự).";
  return "";
}
["changedBy", "reason", "rsBy", "rsReason"].forEach(id => {
  ["input", "blur"].forEach(ev => $(id).addEventListener(ev, () => { $(id).dataset.touched = "1"; }));
});

function validateSave() {
  const err = !DQ.S.schema_ready ? DQ.S.migration_hint : kpiInputError();
  const missing = requiredError("changedBy", "reason");
  $("btnConfirm").disabled = !!missing || !!err;
  const touched = ["changedBy", "reason"].some(id => $(id).dataset.touched === "1");
  $("saveErr").textContent = err || (touched ? missing : "");
}

function openSave(title) {
  const p = pending();
  if (!p.rules.length && !p.kpis.length) return;
  $("sdTitle").textContent = title || "Xác nhận lưu thay đổi";
  $("diffList").innerHTML = p.rules.map(r => `<li><code>${r.code}</code>: ${esc(ruleDiffText(r))}</li>`).join("")
    + p.kpis.map(k => `<li>KPI <code>${k.code}</code>: ${esc(kpiDiffText(k))}</li>`).join("");
  const impact = impactItems(p);
  $("impactWrap").hidden = !impact.length;
  $("impactList").innerHTML = impact.map(t => `<li>${t}</li>`).join("");
  $("monthWrap").hidden = !p.rules.length;
  $("monthWrap").innerHTML = monthText();
  $("changedBy").value = localStorage.getItem(BY_KEY) || "";
  ["changedBy", "reason"].forEach(id => delete $(id).dataset.touched);
  refreshCheckList();
  validateSave();
  $("saveDlg").showModal();
  ($("changedBy").value ? $("reason") : $("changedBy")).focus();
}

async function saveRules(p, reason, by) {
  const res = await api("/api/dq/rules", {
    changes: p.rules.map(r => ({ code: r.code, ...curRule(r) })),
    reason, changed_by: by,
  });
  DQ.edits.rules = {};
  return `Bộ rule ${res.version} áp dụng từ ${res.effective_from} (${res.changed.length} rule đổi)`;
}

async function saveKpis(p, reason, by) {
  const changes = p.kpis.map(k => ({ code: k.code, ...curKpi(k) }));
  const res = await api("/api/dq/kpis", { changes, reason, changed_by: by });
  return `${res.changed.length} KPI đã lưu`;
}

async function confirmSave() {
  const p = pending(), reason = $("reason").value.trim(), by = $("changedBy").value.trim();
  $("btnConfirm").disabled = true;
  $("saveErr").textContent = "";
  localStorage.setItem(BY_KEY, by);
  const done = [];
  try {
    if (p.rules.length) done.push(await saveRules(p, reason, by));
    if (p.kpis.length) done.push(await saveKpis(p, reason, by));
    if (quick) quick.done = true;
    $("saveDlg").close();
    $("reason").value = "";
    await load();
    toast("Đã ghi vào DB: " + done.join(" · "));
  } catch (err) {
    $("saveErr").textContent = (done.length ? `Đã lưu: ${done.join(" · ")}. ` : "") + err.message;
    if (done.length) {
      const keep = DQ.edits.kpis;
      await load();
      DQ.edits.kpis = keep;
      renderAll();
    }
    $("btnConfirm").disabled = false;
  }
}

function openRestore(version) {
  const v = DQ.S.rules.versions.find(x => x.version === version);
  const off = v.off.length ? v.off.join(", ") : "không có";
  $("rsTitle").textContent = `Khôi phục cấu hình ${version}`;
  $("rsText").textContent = `Tạo phiên bản mới có bật/tắt và ngưỡng giống ${version} (đang tắt: ${off}). `
    + "Phiên bản cũ giữ nguyên trong lịch sử, dữ liệu đã nạp không đổi.";
  $("rsMonth").innerHTML = monthText();
  $("rsBy").value = localStorage.getItem(BY_KEY) || "";
  $("rsReason").value = "";
  ["rsBy", "rsReason"].forEach(id => delete $(id).dataset.touched);
  validateRestore();
  $("rsErr").textContent = "";
  $("btnRestore").dataset.version = version;
  $("restoreDlg").showModal();
}

function validateRestore() {
  const missing = requiredError("rsBy", "rsReason");
  $("btnRestore").disabled = !!missing;
  const touched = ["rsBy", "rsReason"].some(id => $(id).dataset.touched === "1");
  $("rsErr").textContent = touched ? missing : "";
}

async function confirmRestore() {
  const by = $("rsBy").value.trim();
  if (requiredError("rsBy", "rsReason")) return validateRestore();
  $("btnRestore").disabled = true;
  try {
    localStorage.setItem(BY_KEY, by);
    const res = await api("/api/dq/rules/restore", {
      version: $("btnRestore").dataset.version,
      reason: $("rsReason").value.trim(), changed_by: by,
    });
    $("restoreDlg").close();
    await load();
    toast(`Đã khôi phục thành ${res.version}, áp dụng từ ${res.effective_from}.`);
  } catch (err) {
    $("rsErr").textContent = err.message;
  } finally {
    $("btnRestore").disabled = false;
  }
}

/* Bật/tắt ngay ở bảng: mở hộp xác nhận; đóng mà không lưu thì trả công tắc về như cũ. */
let quick = null;
function cancelQuick() {
  const q = quick;
  quick = null;
  if (!q || q.done) return;
  if (q.before === undefined) delete DQ.edits[q.kind][q.code];
  else DQ.edits[q.kind][q.code] = q.before;
  renderAll();
}
function quickToggle(kind, code, on) {
  cancelQuick();
  quick = { kind, code, before: DQ.edits[kind][code], done: false };
  (kind === "rules" ? setRuleEdit : setKpiEdit)(code, { on });
  const name = kind === "rules" ? `rule ${code}` : `KPI ${kpiOf(code).name}`;
  openSave(`${on ? "Bật" : "Tắt"} ${name}?`);
  if (!$("saveDlg").open) quick = null; // bật lại đúng như DB: không còn gì để lưu
  else $("savebar").hidden = true; // chỉ hỏi bằng hộp giữa màn hình, không hiện thanh dưới
}
// Hủy bằng nút Quay lại / X, phím Esc, hoặc đóng cách khác (close đến trễ thì bỏ qua nếu hộp đã mở lại).
document.addEventListener("click", e => { if (e.target.closest("#saveDlg [data-close]")) cancelQuick(); });
$("saveDlg").addEventListener("cancel", () => cancelQuick());
$("saveDlg").addEventListener("close", () => { if (!$("saveDlg").open) cancelQuick(); });

$("btnReview").addEventListener("click", () => openSave());
$("btnConfirm").addEventListener("click", confirmSave);
$("btnRestore").addEventListener("click", confirmRestore);
["reason", "changedBy"].forEach(id => ["input", "blur"].forEach(ev => $(id).addEventListener(ev, validateSave)));
["rsBy", "rsReason"].forEach(id => ["input", "blur"].forEach(ev => $(id).addEventListener(ev, validateRestore)));
document.addEventListener("click", e => {
  const t = e.target.closest("button[data-restore]");
  if (t) openRestore(t.dataset.restore);
});
