/* Shared helper utilities for NYC Yellow Taxi BI Hub */
window.BIHub = {
  escapeHtml(text) {
    return String(text ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  },

  copyText(text, btn) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(() => {
      if (!btn) return;
      const old = btn.textContent;
      btn.textContent = "Đã sao chép";
      setTimeout(() => { btn.textContent = old; }, 1400);
    });
  },
};
