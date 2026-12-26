/* Trang DQ Rule & KPI (NBINH): biểu đồ đường theo năm cho hộp chi tiết rule và KPI.
   Một chuỗi, ghi số ở điểm mới nhất (hoặc mọi điểm với o.all); rê chuột hoặc dùng phím ← → để xem từng năm.
   Bảng số theo năm luôn nằm ngay dưới biểu đồ. Màu lấy từ theme.css qua rules.css. */
const TRENDS = {};

/* pts: [{x: "2021", v: số | null, hit: bool}]
   o: {name, text(v), thr: số | null, thrText, all: ghi số ở mọi điểm} */
function trendHtml(id, pts, o) {
  const ok = pts.map((p, i) => ({ ...p, i })).filter(p => p.v != null);
  if (ok.length < 2) return '<p class="muted small">Chưa đủ số liệu để vẽ xu hướng.</p>';
  const vals = ok.map(p => p.v).concat(o.thr != null ? [o.thr] : []);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.2 || Math.abs(hi) * 0.1 || 1;
  lo -= pad;
  hi += pad;
  const n = pts.length, X = i => (n > 1 ? 8 + 84 * i / (n - 1) : 50), Y = v => 100 - 100 * (v - lo) / (hi - lo);
  TRENDS[id] = { pts, o, X };
  const line = ok.map(p => `${X(p.i)},${Y(p.v)}`).join(" ");
  const dots = ok.map(p => `<i class="dot${p.hit ? " hit" : ""}" style="left:${X(p.i)}%;top:${Y(p.v)}%"></i>`);
  const under = (p, j) => ok.length > 1 && (j === 0 || ok[j - 1].v >= p.v)
    && (j === ok.length - 1 || ok[j + 1].v >= p.v); // điểm thấp nhất cục bộ: ghi số bên dưới
  const label = ok.map((p, j) => (!o.all && j < ok.length - 1 ? ""
    : `<b class="vlabel${under(p, j) ? " under" : ""}" style="left:${X(p.i)}%;top:${Y(p.v)}%">${o.text(p.v)}</b>`))
    .join("");
  const thr = o.thr == null ? "" : `<i class="thrline" style="top:${Y(o.thr)}%"></i>
    <span class="thrtext" style="top:${Y(o.thr)}%">${esc(o.thrText)}</span>`;
  const axis = pts.map((p, i) => `<span style="left:${X(i)}%">${p.x}</span>`).join("");
  const spoken = ok.map(p => `${p.x}: ${o.text(p.v)}${p.hit ? " (vượt ngưỡng)" : ""}`).join(", ");
  return `<div class="trend${o.all ? " all" : ""}" data-trend="${id}" tabindex="0" role="img"
      aria-label="${esc(o.name)}. ${spoken}">
      <div class="plot"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <polyline points="${line}"/></svg>${thr}${dots.join("")}${label}
        <i class="cursor" hidden></i><div class="tip" hidden></div></div>
      <div class="axis" aria-hidden="true">${axis}</div></div>`;
}

function showPoint(el, i) {
  const T = TRENDS[el.dataset.trend];
  if (!T) return;
  const idx = T.pts.map((p, j) => j).filter(j => T.pts[j].v != null);
  const near = idx.reduce((a, b) => (Math.abs(b - i) < Math.abs(a - i) ? b : a), idx[0]);
  const p = T.pts[near], tip = el.querySelector(".tip"), cur = el.querySelector(".cursor");
  el.dataset.i = near;
  el.classList.add("hovering");
  tip.textContent = `${p.x}: ${T.o.text(p.v)}${p.hit ? " · vượt ngưỡng" : ""}`;
  tip.style.left = T.X(near) + "%";
  tip.style.transform = `translateX(-${T.X(near)}%)`;
  cur.style.left = T.X(near) + "%";
  tip.hidden = cur.hidden = false;
}

function hidePoint(el) {
  el.querySelector(".tip").hidden = el.querySelector(".cursor").hidden = true;
  el.classList.remove("hovering");
  delete el.dataset.i;
}

document.addEventListener("pointermove", e => {
  const el = e.target.closest && e.target.closest(".trend");
  document.querySelectorAll(".trend.hovering").forEach(t => { if (t !== el) hidePoint(t); });
  if (!el || !TRENDS[el.dataset.trend]) return;
  const box = el.querySelector(".plot").getBoundingClientRect(), n = TRENDS[el.dataset.trend].pts.length;
  const pct = 100 * (e.clientX - box.left) / box.width;
  showPoint(el, Math.round((pct - 8) / 84 * (n - 1)));
});
document.addEventListener("focusin", e => {
  if (e.target.matches && e.target.matches(".trend")) showPoint(e.target, Infinity);
});
document.addEventListener("focusout", e => {
  if (e.target.matches && e.target.matches(".trend")) hidePoint(e.target);
});
document.addEventListener("keydown", e => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step || !e.target.matches(".trend")) return;
  e.preventDefault();
  showPoint(e.target, Number(e.target.dataset.i ?? 0) + step);
});
