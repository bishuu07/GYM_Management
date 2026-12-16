/* Nepali (Bikram Sambat) date picker.
   Adds a "BS" button + BS text to every <input type="date">. The picker shows a BS month grid;
   choosing a day fills the normal AD value, so forms and the database stay in AD. */
(function () {
  "use strict";
  const API = (window.APP_ROOT || "/") + "setup/bs-calendar/";
  const DAYS = ["आइत", "सोम", "मंगल", "बुध", "बिहि", "शुक्र", "शनि"];
  const ND = "०१२३४५६७८९";
  const ne = (n) => String(n).replace(/\d/g, (d) => ND[d]);
  const cache = {};
  const get = (q) => cache[q] || (cache[q] = fetch(API + "?" + q).then((r) => r.json()));

  let popup, current;
  function close() { if (popup) { popup.remove(); popup = null; } }
  document.addEventListener("click", (e) => { if (popup && !popup.contains(e.target) && !e.target.closest(".bs-btn")) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });

  async function label(input, hint) {
    if (!input.value) { hint.textContent = ""; return; }
    try { const d = await get("ad=" + input.value); hint.textContent = d.text ? d.text + " BS" : ""; } catch (e) { hint.textContent = ""; }
  }

  async function render(input, year, month) {
    const d = await get(`year=${year}&month=${month}`);
    if (d.error) return;
    current = { input, year: d.year, month: d.month };
    const today = new Date().toISOString().slice(0, 10);
    let cells = "";
    for (let i = 0; i < d.first_weekday; i++) cells += "<span></span>";
    d.days.forEach((ad, i) => {
      const cls = (ad === input.value ? " sel" : "") + (ad === today ? " today" : "");
      cells += `<button type="button" class="bs-day${cls}" data-ad="${ad}" title="${ad}">${ne(i + 1)}<small>${+ad.slice(8)}</small></button>`;
    });
    popup.innerHTML = `<div class="bs-head"><button type="button" data-nav="-1">‹</button><b>${d.name} ${ne(d.year)}</b><button type="button" data-nav="1">›</button></div>
      <div class="bs-grid">${DAYS.map((x) => `<span class="bs-wd">${x}</span>`).join("")}${cells}</div>
      <div class="bs-foot"><button type="button" data-today>आज / Today</button></div>`;
  }

  async function open(input, btn) {
    close();
    popup = document.createElement("div");
    popup.className = "bs-popup glass animate__animated animate__fadeIn";
    document.body.appendChild(popup);
    const r = btn.getBoundingClientRect();
    popup.style.top = window.scrollY + r.bottom + 6 + "px";
    popup.style.left = Math.max(8, Math.min(window.scrollX + r.right - 280, window.innerWidth - 290)) + "px";
    const base = await get("ad=" + (input.value || new Date().toISOString().slice(0, 10)));
    await render(input, base.year, base.month);
    popup.addEventListener("click", async (e) => {
      const nav = e.target.closest("[data-nav]"), day = e.target.closest("[data-ad]");
      if (nav) await render(current.input, current.year, current.month + +nav.dataset.nav);
      else if (e.target.closest("[data-today]")) pick(new Date().toISOString().slice(0, 10));
      else if (day) pick(day.dataset.ad);
    });
  }

  function pick(ad) {
    current.input.value = ad;
    current.input.dispatchEvent(new Event("change", { bubbles: true }));
    current.input.dispatchEvent(new Event("input", { bubbles: true }));
    close();
  }

  function enhance(input) {
    if (input.dataset.bs) return;
    input.dataset.bs = "1";
    const wrap = document.createElement("div");
    wrap.className = "bs-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "bs-btn"; btn.textContent = "BS"; btn.title = "Nepali calendar (बि.सं.)";
    wrap.appendChild(btn);
    const hint = document.createElement("div");
    hint.className = "bs-hint";
    wrap.after(hint);
    btn.addEventListener("click", () => (popup ? close() : open(input, btn)));
    input.addEventListener("change", () => label(input, hint));
    label(input, hint);
  }

  window.initBsDatepickers = (root) => (root || document).querySelectorAll('input[type="date"]').forEach(enhance);
  document.addEventListener("DOMContentLoaded", () => window.initBsDatepickers());
})();
