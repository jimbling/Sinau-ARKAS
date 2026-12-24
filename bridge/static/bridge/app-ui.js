(function () {
  "use strict";

  var root = document.documentElement;
  var THEME_KEY = "arkas-bridge-theme";
  var SIDEBAR_KEY = "arkas-bridge-sidebar";
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function simpan(kunci, nilai) {
    try { localStorage.setItem(kunci, nilai); } catch (e) { /* abaikan mode privat */ }
  }
  function baca(kunci) {
    try { return localStorage.getItem(kunci); } catch (e) { return null; }
  }

  // ---------- Tema terang / gelap ----------
  function temaSekarang() {
    return root.dataset.theme === "dark" ? "dark" : "light";
  }
  function terapkanTema(tema, simpanKeStorage) {
    var t = tema === "dark" ? "dark" : "light";
    root.dataset.theme = t;
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-checked", t === "dark" ? "true" : "false");
      btn.setAttribute("title", t === "dark" ? "Ganti ke mode terang" : "Ganti ke mode gelap");
    });
    if (simpanKeStorage) simpan(THEME_KEY, t);
  }
  terapkanTema(temaSekarang(), false);
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      terapkanTema(temaSekarang() === "dark" ? "light" : "dark", true);
    });
  });
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var ikutSistem = function (ev) {
      if (!baca(THEME_KEY)) terapkanTema(ev.matches ? "dark" : "light", false);
    };
    if (mq.addEventListener) mq.addEventListener("change", ikutSistem);
  }

  // ---------- Sidebar mini (desktop) ----------
  function terapkanSidebar(mini, simpanKeStorage) {
    root.classList.toggle("sidebar-mini", !!mini);
    var btn = document.querySelector("[data-sidebar-collapse]");
    if (btn) {
      btn.setAttribute("aria-label", mini ? "Perbesar sidebar" : "Perkecil sidebar");
      btn.setAttribute("title", mini ? "Perbesar sidebar" : "Perkecil sidebar");
      btn.setAttribute("aria-pressed", mini ? "true" : "false");
    }
    if (simpanKeStorage) simpan(SIDEBAR_KEY, mini ? "mini" : "full");
  }
  terapkanSidebar(root.classList.contains("sidebar-mini"), false);
  var collapseBtn = document.querySelector("[data-sidebar-collapse]");
  if (collapseBtn) {
    collapseBtn.addEventListener("click", function () {
      terapkanSidebar(!root.classList.contains("sidebar-mini"), true);
    });
  }

  // ---------- Drawer navigasi (mobile) ----------
  var menuBtn = document.querySelector("[data-open-nav]");
  function aturNav(open) {
    root.classList.toggle("nav-open", !!open);
    if (menuBtn) menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }
  if (menuBtn) {
    menuBtn.addEventListener("click", function () { aturNav(!root.classList.contains("nav-open")); });
  }
  document.querySelectorAll("[data-close-nav]").forEach(function (el) {
    el.addEventListener("click", function () { aturNav(false); });
  });
  document.querySelectorAll("#sidebar .nav a").forEach(function (a) {
    a.addEventListener("click", function () { aturNav(false); });
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && root.classList.contains("nav-open")) aturNav(false);
  });
  if (window.matchMedia) {
    var mqNarrow = window.matchMedia("(min-width: 901px)");
    var tutupJikaLebar = function (ev) { if (ev.matches) aturNav(false); };
    if (mqNarrow.addEventListener) mqNarrow.addEventListener("change", tutupJikaLebar);
  }

  // ---------- Scroll modern: progress bar, topbar blur, tombol ke atas ----------
  var progress = document.querySelector("[data-scroll-progress]");
  var topbar = document.querySelector(".topbar");
  var backTop = document.querySelector("[data-back-to-top]");
  var ticking = false;

  function perbaruiScroll() {
    ticking = false;
    var doc = document.documentElement;
    var y = window.scrollY || doc.scrollTop || 0;
    var max = Math.max(doc.scrollHeight - window.innerHeight, 1);
    var rasio = Math.min(Math.max(y / max, 0), 1);
    if (progress) progress.style.transform = "scaleX(" + rasio.toFixed(4) + ")";
    if (topbar) topbar.classList.toggle("is-scrolled", y > 6);
    if (backTop) backTop.classList.toggle("show", y > 360);
    if (menuBtn && y > 6) { /* tidak mengubah state drawer */ }
  }
  function mintaScroll() {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(perbaruiScroll);
  }
  window.addEventListener("scroll", mintaScroll, { passive: true });
  window.addEventListener("resize", mintaScroll, { passive: true });
  perbaruiScroll();

  if (backTop) {
    backTop.addEventListener("click", function () {
      try {
        window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
      } catch (e) {
        window.scrollTo(0, 0);
      }
    });
  }
})();
