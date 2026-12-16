/* Global UI behaviour: loader, theme, sidebar, toasts, confirmations, count-up, rings, particles */
(function () {
  "use strict";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.GYM = window.GYM || {};
  GYM.reduceMotion = reduceMotion;

  // ---------- theme (saved in localStorage) ----------
  function safeGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function safeSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  const THEME_KEY = document.documentElement.dataset.themeKey || "gym-theme"; // public site has its own
  const saved = safeGet(THEME_KEY);
  if (saved) document.documentElement.setAttribute("data-theme", saved);

  document.addEventListener("DOMContentLoaded", function () {
    // loader
    const loader = document.getElementById("pageLoader");
    if (loader) setTimeout(() => loader.classList.add("hide"), reduceMotion ? 0 : 350);

    // theme toggle
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      const sync = () => {
        const light = document.documentElement.getAttribute("data-theme") === "light";
        btn.innerHTML = light ? '<i class="bi bi-moon-stars"></i>' : '<i class="bi bi-sun"></i>';
      };
      sync();
      btn.addEventListener("click", () => {
        const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", next);
        safeSet(THEME_KEY, next);
        sync();
        document.dispatchEvent(new CustomEvent("themechange"));
      });
    });

    // sidebar
    if (safeGet("gym-sidebar") === "collapsed" && window.innerWidth >= 992) document.body.classList.add("sidebar-collapsed");
    const toggle = document.getElementById("sidebarToggle");
    if (toggle) toggle.addEventListener("click", () => {
      if (window.innerWidth < 992) { document.body.classList.toggle("sidebar-open"); return; }
      document.body.classList.toggle("sidebar-collapsed");
      safeSet("gym-sidebar", document.body.classList.contains("sidebar-collapsed") ? "collapsed" : "open");
    });
    document.addEventListener("click", (e) => {
      if (window.innerWidth < 992 && document.body.classList.contains("sidebar-open") &&
          !e.target.closest(".app-sidebar") && !e.target.closest("#sidebarToggle")) {
        document.body.classList.remove("sidebar-open");
      }
    });

    // Django messages -> SweetAlert2 toasts
    if (window.Swal) {
      GYM.toast = Swal.mixin({ toast: true, position: "top-end", showConfirmButton: false, timer: 4000,
        timerProgressBar: true, showClass: { popup: "animate__animated animate__fadeInRight" },
        hideClass: { popup: "animate__animated animate__fadeOutRight" } });
      document.querySelectorAll("#django-messages [data-msg]").forEach((el, i) => {
        const tag = el.dataset.level || "info";
        const icon = { error: "error", success: "success", warning: "warning" }[tag] || "info";
        const longText = el.dataset.msg.length > 90;
        setTimeout(() => {
          if (longText) Swal.fire({ icon, text: el.dataset.msg, confirmButtonColor: getVar("--primary") });
          else GYM.toast.fire({ icon, title: el.dataset.msg });
        }, i * 300);
      });
    }

    // confirm dialogs: <form data-confirm="Are you sure?">
    document.querySelectorAll("form[data-confirm]").forEach((form) => {
      form.addEventListener("submit", (e) => {
        if (form.dataset.confirmed) return;
        e.preventDefault();
        const go = () => { form.dataset.confirmed = "1"; form.submit(); };
        if (!window.Swal) { if (confirm(form.dataset.confirm)) go(); return; }
        Swal.fire({ title: form.dataset.confirm, icon: "warning", showCancelButton: true,
          confirmButtonText: "Yes, continue", confirmButtonColor: getVar("--primary"),
          background: getVar("--bg-2"), color: getVar("--text") }).then((r) => { if (r.isConfirmed) go(); });
      });
    });

    // AOS
    if (window.AOS) AOS.init({ duration: 700, once: true, offset: 40, disable: reduceMotion });

    // tilt
    if (window.VanillaTilt && !reduceMotion) VanillaTilt.init(document.querySelectorAll("[data-tilt]"), { max: 8, speed: 400, glare: true, "max-glare": 0.12 });

    initCounters(document);
    initRings(document);
    initLottie(document);
    document.querySelectorAll("canvas.particles").forEach(particles);

    // live "in gym" counter
    const live = document.querySelector("[data-live-count]");
    if (live) setInterval(() => fetch(live.dataset.liveCount).then((r) => r.json()).then((d) => { live.textContent = d.inside; }).catch(() => {}), 30000);
  });

  function getVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  GYM.getVar = getVar;

  // ---------- Lottie animations: <div data-lottie="success|dumbbell|empty"> ----------
  function initLottie(root) {
    root.querySelectorAll("[data-lottie]").forEach((el) => {
      if (el.dataset.lottieDone) return;
      el.dataset.lottieDone = "1";
      const name = el.dataset.lottie;
      if (!window.lottie) { el.innerHTML = name === "success" ? '<i class="bi bi-check-circle-fill text-success display-3"></i>' : '<i class="bi bi-inbox display-5 text-muted"></i>'; return; }
      lottie.loadAnimation({ container: el, renderer: "svg", loop: el.dataset.loop ? el.dataset.loop === "1" : name !== "success",
        autoplay: !reduceMotion, path: (window.GYM_STATIC || "/static/") + "lottie/" + name + ".json" });
    });
  }
  GYM.initLottie = initLottie;

  // ---------- Skeleton rows while a table reloads ----------
  GYM.skeletonRows = function (tbody, cols, rows) {
    let html = "";
    for (let r = 0; r < (rows || 6); r++) {
      html += "<tr>" + Array.from({ length: cols }, (_, i) =>
        `<td><div class="skeleton" style="width:${i === 0 ? 70 : 40 + ((r * 7 + i * 13) % 45)}%;height:${i === 0 ? 30 : 14}px"></div></td>`).join("") + "</tr>";
    }
    tbody.innerHTML = html;
  };

  // ---------- PWA: register service worker ----------
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    window.addEventListener("load", () => navigator.serviceWorker.register((window.APP_ROOT || "/") + "sw.js").catch(() => {}));
  }

  // ---------- CountUp ----------
  function initCounters(root) {
    root.querySelectorAll("[data-count]").forEach((el) => {
      const end = parseFloat(el.dataset.count) || 0;
      const opts = { duration: 2, separator: ",", prefix: el.dataset.prefix || "", decimalPlaces: 0 };
      if (window.countUp && !reduceMotion) {
        const c = new countUp.CountUp(el, end, opts);
        if (!c.error) { c.start(); return; }
      }
      el.textContent = (opts.prefix) + end.toLocaleString("en-IN");
    });
  }
  GYM.initCounters = initCounters;

  // ---------- progress rings: <div class="ring" data-ring="23" data-total="30"> ----------
  function initRings(root) {
    root.querySelectorAll("[data-ring]").forEach((el) => {
      const size = parseInt(el.dataset.size || "140", 10), stroke = 10, r = (size - stroke) / 2, c = 2 * Math.PI * r;
      const value = Math.max(0, parseFloat(el.dataset.ring) || 0), total = Math.max(1, parseFloat(el.dataset.total) || 1);
      const pct = Math.min(1, value / total);
      const color = pct < 0.15 ? getVar("--danger") || "#ef4444" : pct < 0.35 ? "#f59e0b" : getVar("--accent");
      el.style.setProperty("--ring-color", color);
      el.innerHTML = `<svg width="${size}" height="${size}"><circle class="ring-bg" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${stroke}" fill="none"/>
        <circle class="ring-fg" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${stroke}" fill="none" stroke-dasharray="${c}" stroke-dashoffset="${c}"/></svg>
        <div class="ring-text"><b>${el.dataset.label || value}</b><small>${el.dataset.caption || "days left"}</small></div>`;
      requestAnimationFrame(() => setTimeout(() => { el.querySelector(".ring-fg").style.strokeDashoffset = c * (1 - pct); }, 150));
    });
  }
  GYM.initRings = initRings;

  // ---------- light-weight particle background (no extra library) ----------
  function particles(canvas) {
    if (reduceMotion) return;
    const ctx = canvas.getContext("2d");
    let w, h, pts;
    const N = Math.min(70, Math.floor(window.innerWidth / 18));
    function resize() {
      w = canvas.width = canvas.offsetWidth; h = canvas.height = canvas.offsetHeight;
      pts = Array.from({ length: N }, () => ({ x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - 0.5) * 0.5, vy: (Math.random() - 0.5) * 0.5 }));
    }
    resize();
    window.addEventListener("resize", resize);
    function frame() {
      const pc = getVar("--primary") || "#ff3c00", sc = getVar("--secondary") || "#00e5ff";
      ctx.clearRect(0, 0, w, h);
      for (const p of pts) {
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0 || p.x > w) p.vx *= -1;
        if (p.y < 0 || p.y > h) p.vy *= -1;
        ctx.fillStyle = pc; ctx.globalAlpha = 0.7;
        ctx.beginPath(); ctx.arc(p.x, p.y, 1.8, 0, Math.PI * 2); ctx.fill();
      }
      ctx.strokeStyle = sc;
      for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
        const dx = pts[i].x - pts[j].x, dy = pts[i].y - pts[j].y, d = dx * dx + dy * dy;
        if (d < 12000) { ctx.globalAlpha = 0.18 * (1 - d / 12000); ctx.beginPath(); ctx.moveTo(pts[i].x, pts[i].y); ctx.lineTo(pts[j].x, pts[j].y); ctx.stroke(); }
      }
      ctx.globalAlpha = 1;
      requestAnimationFrame(frame);
    }
    frame();
  }

  // ---------- Chart.js defaults that follow the theme ----------
  GYM.chartDefaults = function () {
    if (!window.Chart) return;
    Chart.defaults.color = getVar("--muted");
    Chart.defaults.borderColor = getVar("--border");
    Chart.defaults.font.family = "Poppins, sans-serif";
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    if (reduceMotion) Chart.defaults.animation = false;
  };

  // ---------- BMI / BMR calculator (used on website + portal) ----------
  GYM.bmi = function (weightKg, heightCm) {
    const m = heightCm / 100;
    if (!weightKg || !m) return null;
    const bmi = weightKg / (m * m);
    const cat = bmi < 18.5 ? ["Underweight", "#00e5ff"] : bmi < 25 ? ["Normal", "#22c55e"] : bmi < 30 ? ["Overweight", "#f59e0b"] : ["Obese", "#ef4444"];
    return { bmi: bmi.toFixed(1), label: cat[0], color: cat[1] };
  };
  GYM.bmr = function (w, h, age, gender) { // Mifflin-St Jeor
    if (!w || !h || !age) return null;
    return Math.round(10 * w + 6.25 * h - 5 * age + (gender === "F" ? -161 : 5));
  };
})();

/* Share buttons (gallery albums): native share sheet on phones, else copy the link */
document.addEventListener("click", async function (e) {
  const b = e.target.closest("[data-share]");
  if (!b) return;
  const d = b.closest("[data-share-url]").dataset;
  if (navigator.share) { try { await navigator.share({ title: d.shareTitle, url: d.shareUrl }); return; } catch (err) { /* cancelled */ } }
  try { await navigator.clipboard.writeText(d.shareUrl); b.innerHTML = '<i class="bi bi-check2"></i> Link copied'; }
  catch (err) { prompt("Copy this link:", d.shareUrl); }
});
