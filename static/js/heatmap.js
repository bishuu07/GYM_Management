/* GitHub-style attendance heatmap. dates = ["2025-01-02", ...] */
window.renderHeatmap = function (el, dates, days) {
  if (!el) return;
  const set = new Set(dates);
  const today = new Date();
  const start = new Date(today);
  start.setDate(start.getDate() - days + 1);
  start.setDate(start.getDate() - start.getDay()); // align to Sunday
  const pad = (n) => String(n).padStart(2, "0");
  let html = "";
  for (let d = new Date(start); d <= today; d.setDate(d.getDate() + 1)) {
    const key = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    const cls = (set.has(key) ? "on" : "") + (d.toDateString() === today.toDateString() ? " today" : "");
    html += `<span class="${cls}" title="${key}${set.has(key) ? " ✓" : ""}"></span>`;
  }
  el.innerHTML = html;
};
