/* DiaCare by Shalamar Hospital - welcome screen, profile, blood sugar log and medicine reminders.
 *
 * Every record is stored by the backend (/api/...), never only in the page.
 * The device keeps one access token (localStorage) that identifies the
 * patient's profile; all /api/me/* calls send it.
 *
 * Routes (hash, so a refresh stays on the same screen):
 *   #/            welcome screen with the three features
 *   #/profile     profile (or "Set up your profile")
 *   #/profile/setup, #/profile/edit
 *   #/sugar       Track Your Blood Sugar
 *   #/medicines   Medicine Management
 *   #/guidance    Diabetes Care Guidance (the existing triage chat, index.html)
 */
(() => {
  "use strict";

  // ---------------------------------------------------------------- tiny DOM helper
  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "html") e.innerHTML = v;            // trusted static SVG only
      else if (k.startsWith("on")) e[k] = v;
      else if (k === "text") e.textContent = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      e.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return e;
  }
  const $ = (sel, root = document) => root.querySelector(sel);
  const svg = (path, vb = "0 0 24 24") => `<svg viewBox="${vb}" aria-hidden="true">${path}</svg>`;

  const I = {
    user: svg('<path d="M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zm0 2c-4.4 0-8 2.2-8 5v1.5h16V19c0-2.8-3.6-5-8-5z"/>'),
    chat: svg('<path d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zm3 5v2h10V9H7zm0 4v2h7v-2H7z"/>'),
    drop: svg('<path d="M12 2.5S5 10.3 5 15a7 7 0 0 0 14 0c0-4.7-7-12.5-7-12.5zm-3.2 12.7a1 1 0 0 1 2 .1 2.3 2.3 0 0 0 2.2 2.2 1 1 0 0 1-.1 2 4.3 4.3 0 0 1-4.1-4.3z"/>'),
    pill: svg('<path d="M19.1 4.9a5 5 0 0 0-7.1 0l-7.1 7.1a5 5 0 0 0 7.1 7.1l7.1-7.1a5 5 0 0 0 0-7.1zm-1.4 5.7-3.5 3.5-4.3-4.3 3.5-3.5a3 3 0 0 1 4.3 4.3z"/>'),
    arrow: svg('<path d="M13.2 5.3 19.9 12l-6.7 6.7-1.4-1.4 4.3-4.3H4v-2h12.1l-4.3-4.3z"/>'),
    chev: svg('<path d="m9.3 5.3 6.7 6.7-6.7 6.7-1.4-1.4 5.3-5.3-5.3-5.3z"/>'),
    back: svg('<path d="m14.7 5.3 1.4 1.4-5.3 5.3 5.3 5.3-1.4 1.4L8 12z"/>'),
    plus: svg('<path d="M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z"/>'),
    edit: svg('<path d="M4 17.2V20h2.8l8.3-8.3-2.8-2.8L4 17.2zm15.7-9.5a1 1 0 0 0 0-1.4L17.7 4.3a1 1 0 0 0-1.4 0l-1.9 1.9 2.8 2.8 2.5-1.3z"/>'),
    trash: svg('<path d="M9 3h6l1 2h4v2H4V5h4l1-2zM6 8h12l-1 13H7L6 8zm4 3v7h1.6v-7H10zm2.4 0v7H14v-7h-1.6z"/>'),
    x: svg('<path d="M6.4 5 12 10.6 17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4z"/>'),
    shield: svg('<path d="M12 2 4 5v6c0 5 3.4 9.7 8 11 4.6-1.3 8-6 8-11V5l-8-3zm-1 14-4-4 1.4-1.4 2.6 2.6 5.6-5.6L18 9l-7 7z"/>'),
    info: svg('<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/>'),
    bell: svg('<path d="M12 22a2.5 2.5 0 0 0 2.4-2h-4.8a2.5 2.5 0 0 0 2.4 2zm7-6V11a7 7 0 0 0-5.5-6.8V3a1.5 1.5 0 0 0-3 0v1.2A7 7 0 0 0 5 11v5l-2 2v1h18v-1l-2-2z"/>'),
    pause: svg('<path d="M7 5h3.5v14H7zm6.5 0H17v14h-3.5z"/>'),
    play: svg('<path d="M8 5.1v13.8c0 .8.9 1.3 1.6.8l10.3-6.9c.6-.4.6-1.2 0-1.6L9.6 4.3C8.9 3.8 8 4.3 8 5.1z"/>'),
    clock: svg('<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm.8 10.6 3.7 2.2-.8 1.4-4.5-2.7V6h1.6v6.6z"/>'),
    warn: svg('<path d="M1 21h22L12 2 1 21zm12-3h-2v-2h2v2zm0-4h-2v-4h2v4z"/>'),
    check: svg('<path d="m9.5 16.6-4.1-4.1L4 13.9l5.5 5.5L20 8.9l-1.4-1.4z"/>'),
    chart: svg('<path d="M4 19h16v2H2V3h2v16zm2-3 4-5 3 3 5-7 1.6 1.2-6.4 9-3-3-2.6 3.3z"/>'),
    idcard: svg('<path d="M3 5h18a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm5 3a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zm-4 9h8c0-1.7-1.8-3-4-3s-4 1.3-4 3zm10-8v2h6V9h-6zm0 4v2h4v-2h-4z"/>'),
    logout: svg('<path d="M10 17v-3H3v-4h7V7l5 5-5 5zm2-14h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-8v-2h8V5h-8V3z"/>'),
    home: svg('<path d="M12 3 2 11.5h3V21h5.5v-6h3v6H19v-9.5h3L12 3z"/>'),
    search: svg('<path d="M10.5 3a7.5 7.5 0 0 1 6 12l4.8 4.8-1.5 1.5-4.8-4.8A7.5 7.5 0 1 1 10.5 3zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z"/>'),
    msg: svg('<path d="M12 2a10 10 0 0 0-8.7 14.9L2 22l5.3-1.3A10 10 0 1 0 12 2zm0 2a8 8 0 1 1-4.1 14.9l-.3-.2-3 .8.8-2.9-.2-.3A8 8 0 0 1 12 4zm-3.2 3.7c-.2 0-.5 0-.7.3-.3.3-.9.9-.9 2.2s1 2.6 1.1 2.7c.1.2 1.9 3 4.7 4.1 2.3.9 2.8.7 3.3.7s1.6-.7 1.8-1.3c.2-.6.2-1.2.2-1.3-.1-.1-.3-.2-.6-.3l-1.9-.9c-.3-.1-.5-.1-.7.2l-.9 1.1c-.2.2-.3.2-.6.1-.3-.2-1.2-.5-2.3-1.4-.8-.8-1.4-1.7-1.6-2-.2-.3 0-.4.1-.6l.5-.5.3-.5c.1-.2 0-.4 0-.5l-.9-2.1c-.2-.5-.4-.5-.6-.5h-.5z"/>'),
    table: svg('<path d="M3 4h18v16H3V4zm2 2v3h14V6H5zm0 5v3h6v-3H5zm8 0v3h6v-3h-6zm-8 5v2h6v-2H5zm8 0v2h6v-2h-6z"/>'),
    grid: svg('<path d="M3 3h8v8H3V3zm2 2v4h4V5H5zm8-2h8v8h-8V3zm2 2v4h4V5h-4zM3 13h8v8H3v-8zm2 2v4h4v-4H5zm8-2h8v8h-8v-8zm2 2v4h4v-4h-4z"/>'),
    prev: svg('<path d="m14.7 5.3 1.4 1.4-5.3 5.3 5.3 5.3-1.4 1.4L8 12z"/>'),
    next: svg('<path d="m9.3 5.3 6.7 6.7-6.7 6.7-1.4-1.4 5.3-5.3-5.3-5.3z"/>'),
  };

  // ---------------------------------------------------------------- state & storage
  const S = { token: null, me: null, cfg: null, sugar: { range: "7", offset: 0, from: "", to: "", category: "", unit: "mg/dL", view: "" },
              meds: { tab: "all", q: "" } };
  const TOKEN_KEY = "diacare.token";
  function loadToken() { try { return localStorage.getItem(TOKEN_KEY); } catch (e) { return null; } }
  function setToken(t) {
    S.token = t;
    try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch (e) { /* memory only */ }
  }
  try { const u = localStorage.getItem("diacare.unit"); if (u === "mg/dL" || u === "mmol/L") S.sugar.unit = u; } catch (e) { /* */ }

  async function api(method, path, body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (S.token) headers.Authorization = "Bearer " + S.token;
    let r;
    try {
      r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (e) {
      return { ok: false, status: 0, data: { message: "We couldn't reach DiaCare. Please check your internet connection and try again." } };
    }
    let data = {};
    try { data = await r.json(); } catch (e) { /* empty body */ }
    if (r.status === 401 && path.startsWith("/api/me")) { setToken(null); S.me = null; }
    if (!r.ok && !data.message) data.message = "Something went wrong. Please try again.";
    return { ok: r.ok, status: r.status, data };
  }

  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));

  // ---------------------------------------------------------------- dates (Pakistan time)
  const TZ = () => (S.cfg && S.cfg.timezone) || "Asia/Karachi";
  function pkNow() {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: TZ(), year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date()).map(x => [x.type, x.value]));
    return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
  }
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const dparts = (d) => d.split("-").map(Number);
  const ms = (d, t) => { const [y, m, dd] = dparts(d); const [hh, mm] = (t || "00:00").split(":").map(Number); return Date.UTC(y, m - 1, dd, hh, mm); };
  const isoOf = (msv) => new Date(msv).toISOString().slice(0, 10);
  const addDays = (d, n) => isoOf(ms(d) + n * 864e5);
  const fmtShort = (d) => { const [y, m, dd] = dparts(d); return `${dd} ${MONTHS[m - 1]}`; };
  const fmtLong = (d) => { const [y, m, dd] = dparts(d); return `${DAYS[new Date(Date.UTC(y, m - 1, dd)).getUTCDay()]}, ${dd} ${MONTHS_LONG[m - 1]} ${y}`; };
  const fmtMed = (d) => { const [y, m, dd] = dparts(d); return `${dd} ${MONTHS[m - 1]} ${y}`; };
  const t12 = (t) => { const [hh, mm] = t.split(":").map(Number); return `${(hh + 11) % 12 + 1}:${String(mm).padStart(2, "0")} ${hh < 12 ? "AM" : "PM"}`; };

  // ---------------------------------------------------------------- glucose units
  const FACTOR = () => (S.cfg && S.cfg.glucose.limits.mmol_factor) || 18;
  const inUnit = (mg, unit) => unit === "mg/dL" ? Math.round(mg) : Math.round(mg / FACTOR() * 10) / 10;
  const fmtVal = (v, unit) => unit === "mmol/L" ? Number(v).toFixed(1) : String(Math.round(v));
  const catLabel = (id) => ((S.cfg && S.cfg.glucose.categories.find(c => c.id === id)) || { label: id }).label;

  // ---------------------------------------------------------------- toasts & dialogs
  function toast(msg, icon = I.check) {
    let root = $(".toasts");
    if (!root) { root = h("div", { class: "toasts", role: "status", "aria-live": "polite" }); document.body.append(root); }
    const t = h("div", { class: "toast", html: icon }); t.append(document.createTextNode(msg));
    root.append(t);
    setTimeout(() => t.remove(), 3800);
  }
  window.DiaToast = (m) => toast(m, I.info);

  function overlay(content, { center = false, persist = false, onclose } = {}) {
    const lastFocus = document.activeElement;
    const o = h("div", { class: "overlay" + (center ? " center" : "") + (persist ? " persist" : "") });
    o.append(content);
    let closed = false;
    const close = () => {
      if (closed) return; closed = true;
      o.remove(); document.removeEventListener("keydown", esc); if (onclose) onclose();
      if (lastFocus && lastFocus.isConnected && lastFocus.focus) lastFocus.focus();
    };
    const esc = (e) => { if (e.key === "Escape" && [...document.querySelectorAll(".overlay")].pop() === o) close(); };
    document.addEventListener("keydown", esc);
    o.addEventListener("mousedown", (e) => { if (e.target === o && !persist) close(); });
    document.body.append(o);
    setTimeout(() => { const f = content.querySelector("[autofocus], input, select, textarea, button.btn-primary"); if (f) f.focus(); }, 30);
    return close;
  }
  function closeOverlays() { document.querySelectorAll(".overlay:not(.persist)").forEach(o => o.remove()); }

  function sheet(title, body, footer, opts = {}) {
    let close;
    const x = h("button", { class: "x", type: "button", "aria-label": "Close", html: I.x, onclick: () => close() });
    const box = h("div", { class: "sheet2" + (opts.cls ? " " + opts.cls : ""), role: "dialog", "aria-modal": "true", "aria-label": title },
      h("header", {}, h("h2", { text: title }), x), h("div", { class: "body2" }, body), footer ? h("footer", {}, footer) : null);
    close = overlay(box, opts);
    return close;
  }

  function confirmDialog({ title, message, confirmText = "OK", cancelText = "Cancel", tone = "info" }) {
    return new Promise((resolve) => {
      let done = false, close;
      const finish = (v) => { if (done) return; done = true; close(); resolve(v); };
      const icon = tone === "danger" ? I.trash : tone === "warn" ? I.warn : I.info;
      const box = h("div", { class: "sheet2 dialog", role: "alertdialog", "aria-modal": "true", "aria-label": title },
        h("div", { class: "body2" }, h("div", { class: "dlg-ic " + tone, html: icon }), h("h3", { text: title }), h("p", { text: message })),
        h("footer", {},
          h("button", { class: "btn btn-secondary", type: "button", onclick: () => finish(false), text: cancelText }),
          h("button", { class: "btn " + (tone === "danger" ? "btn-danger" : "btn-primary"), type: "button", onclick: () => finish(true), text: confirmText })));
      close = overlay(box, { center: true, onclose: () => { if (!done) { done = true; resolve(false); } } });
    });
  }

  // ---------------------------------------------------------------- form helpers
  function field({ name, label, optional, help, input, counter }) {
    const id = "f-" + name + "-" + Math.random().toString(36).slice(2, 7);
    if (input.tagName && /INPUT|SELECT|TEXTAREA/.test(input.tagName)) { input.id = id; input.name = name; }
    const err = h("p", { class: "err-msg", id: id + "-err", "aria-live": "polite" });
    if (input.setAttribute && /INPUT|SELECT|TEXTAREA/.test(input.tagName)) input.setAttribute("aria-describedby", id + "-err");
    const lab = /INPUT|SELECT|TEXTAREA/.test(input.tagName || "")
      ? h("label", { for: id }, label, optional ? h("span", { class: "opt", text: " (optional)" }) : null, counter || null)
      : h("span", { class: "label", id: id + "-lbl" }, label, optional ? h("span", { class: "opt", text: " (optional)" }) : null);
    if (!/INPUT|SELECT|TEXTAREA/.test(input.tagName || "")) input.setAttribute("aria-labelledby", id + "-lbl");
    return h("div", { class: "field", "data-field": name }, lab, input, help ? h("p", { class: "help", text: help }) : null, err);
  }
  function setErrors(form, errors, generalMsg) {
    form.querySelectorAll(".field").forEach(f => { f.classList.remove("err"); const m = f.querySelector(".err-msg"); if (m) m.textContent = ""; });
    form.querySelectorAll(".slot").forEach(s => s.classList.remove("err"));
    const gen = form.querySelector(".form-error");
    if (gen) gen.textContent = generalMsg || "";
    let first = null;
    for (const [k, msg] of Object.entries(errors || {})) {
      const base = k.split(".")[0];
      const f = form.querySelector(`.field[data-field="${base}"]`);
      if (!f) { if (gen) gen.textContent = gen.textContent ? gen.textContent : msg; continue; }
      f.classList.add("err");
      const m = f.querySelector(".err-msg");
      if (m && !m.textContent) m.textContent = msg;
      if (k.includes(".")) { const s = f.querySelectorAll(".slot")[Number(k.split(".")[1])]; if (s) s.classList.add("err"); }
      first = first || f;
    }
    if (first) { const i = first.querySelector("input, select, textarea, button"); first.scrollIntoView({ block: "center", behavior: "smooth" }); if (i) i.focus({ preventScroll: true }); }
  }
  function choiceGroup(options, value, onchange, cls = "chips") {
    const g = h("div", { class: cls, role: "radiogroup" });
    const btns = options.map(o => {
      const b = h("button", { type: "button", role: "radio", "aria-checked": String(o.id === value), text: o.label });
      b.onclick = () => { btns.forEach(x => x.setAttribute("aria-checked", String(x === b))); onchange(o.id); };
      return b;
    });
    g.append(...btns);
    g.onkeydown = (e) => {
      if (!["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"].includes(e.key)) return;
      const i = btns.indexOf(document.activeElement); if (i < 0) return;
      e.preventDefault();
      const n = btns[(i + (e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : btns.length - 1)) % btns.length];
      n.focus(); n.click();
    };
    return g;
  }
  function busyBtn(btn, on, text) {
    if (on) { btn.dataset.label = btn.textContent; btn.disabled = true; btn.textContent = text || "Saving…"; }
    else { btn.disabled = false; if (btn.dataset.label) btn.textContent = btn.dataset.label; }
  }

  // ---------------------------------------------------------------- chrome
  function initials(name) {
    const p = (name || "").split(/\s+/).filter(Boolean);
    return ((p[0] || "")[0] || "").toUpperCase() + ((p.length > 1 ? p[p.length - 1][0] : "") || "").toUpperCase();
  }
  // the same four sections in the top bar on every screen (a second row on small screens)
  const NAV = [["", "Home", "home"], ["guidance", "Care Guidance", "chat"], ["sugar", "Blood Sugar", "drop"], ["medicines", "Medicines", "pill"]];
  function topbar(path = "") {
    const section = path.split("/")[0];
    const av = h("span", { class: "av" });
    if (S.me) av.textContent = initials(S.me.full_name); else av.innerHTML = I.user;
    const links = (cls) => h("nav", { class: cls, "aria-label": "Sections" }, ...NAV.map(([p, label, icon]) =>
      h("a", { href: "#/" + p, "aria-current": section === p ? "page" : null }, h("span", { html: I[icon] }), label)));
    return h("header", { class: "topbar" }, h("div", { class: "topbar-in" },
      h("a", { class: "brand", href: "#/", "aria-label": "DiaCare by Shalamar Hospital, home" },
        h("img", { src: "/static/shalamar-logo.png", alt: "Shalamar Hospital", width: "89", height: "38" }),
        h("span", { class: "sep" }),
        h("span", { class: "name" }, "DiaCare", h("small", { text: "by Shalamar Hospital" }))),
      links("nav"),
      h("span", { class: "spacer" }),
      h("a", { class: "pill-btn", href: "#/profile", "aria-label": "Profile", "aria-current": section === "profile" ? "page" : null }, av, "Profile")),
      links("nav-sm"));
  }
  function backLink(href = "#/", text = "Home") {
    return h("a", { class: "back", href }, h("span", { html: I.back }), text);
  }
  function page(...kids) { return h("main", { class: "page", id: "main" }, ...kids); }

  async function openDemo() {
    const r = await api("POST", "/api/demo/session");
    if (!r.ok) { toast(r.data.message || "The demo record isn't available.", I.info); return; }
    setToken(r.data.token); S.me = r.data.profile;
    toast("You're viewing the demo Shalamar patient record.", I.info);
    location.hash = "#/"; route();
  }
  function demoLink() {
    if (!S.cfg || !S.cfg.demo_enabled) return null;
    return h("p", { class: "demo-link" }, "Prototype: ",
      h("button", { class: "link", type: "button", onclick: openDemo, text: "view the demo Shalamar patient record" }));
  }
  function setupGate(what) {
    return h("div", { class: "card empty" },
      h("div", { class: "ill", html: I.idcard }),
      h("h3", { text: "Set up your profile first" }),
      h("p", { text: `Your ${what} are saved to your DiaCare profile, so they are kept safely and are there next time you open the app.` }),
      h("a", { class: "btn btn-primary", href: "#/profile/setup" }, "Set up your profile"),
      demoLink());
  }

  // ================================================================ HOME
  function viewHome() {
    const now = pkNow();
    const name = S.me ? S.me.first_name : "";
    // "{first name}, welcome to DiaCare by Shalamar Hospital." (no name until a profile is set up)
    const greeting = name
      ? h("h1", { id: "greet" }, h("span", { class: "who", text: `${name}, welcome to DiaCare by Shalamar Hospital.` }))
      : h("h1", { id: "greet" }, h("span", { class: "who", text: "Welcome to DiaCare by Shalamar Hospital." }));
    const hero = h("section", { class: "hero", "aria-labelledby": "greet" },
      h("div", {},
        h("span", { class: "date", text: fmtLong(now.date).replace(/ \d{4}$/, "") }),
        greeting,
        h("p", { text: "Your diabetes companion: guidance when you feel unwell, a simple blood sugar log and medicine reminders, in one place." })),
      h("div", { class: "cta" },
        h("a", { class: "btn btn-light", href: "#/guidance" }, h("span", { html: I.chat }), "Start a care check")));

    const setup = S.me ? null : h("div", { class: "card setup-card" },
      h("div", { class: "ic", html: I.idcard }),
      h("div", { class: "txt" }, h("b", { text: "Set up your profile" }),
        h("span", { text: "Add your details once to save your blood sugar readings and medicine reminders." })),
      h("a", { class: "btn btn-primary", href: "#/profile/setup" }, "Set up your profile"));

    const feature = (href, icon, title, text) => h("a", { class: "card feature", href },
      h("div", { class: "ic", html: icon }),
      h("div", { class: "body" }, h("h3", { text: title }), h("p", { text })),
      h("span", { class: "go" }, "Open", h("span", { html: I.arrow })),
      h("span", { class: "chev", html: I.chev }));

    return page(hero, setup, S.me ? null : demoLink(),
      h("h2", { class: "section-title", text: "How can we help you today?" }),
      h("div", { class: "features" },
        feature("#/guidance", I.chat, "Diabetes Care Guidance",
          "Feeling unwell? Answer a few quick questions and get clear advice on what to do now and where to get care."),
        feature("#/sugar", I.drop, "Track Your Blood Sugar",
          "Record your readings and see how your blood sugar changes over days and weeks."),
        feature("#/medicines", I.pill, "Medicine Management",
          "Add your medicines and get a reminder at the times you choose.")),
      h("p", { class: "foot-note" }, h("span", { html: I.shield }),
        "DiaCare gives guidance, not a diagnosis, and does not change your treatment. In an emergency, call Rescue 1122 or go to the nearest emergency."));
  }

  // ================================================================ PROFILE
  function viewProfile() {
    if (!S.me) {
      return page(backLink(), h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", { text: "Profile" }))),
        h("div", { class: "card empty profile-card" },
          h("div", { class: "ill", html: I.user }),
          h("h3", { text: "Set up your profile" }),
          h("p", { text: "We only need five details: your name, gender, age, CNIC and mobile number." }),
          h("a", { class: "btn btn-primary", href: "#/profile/setup" }, "Set up your profile"),
          demoLink()));
    }
    const p = S.me;
    const badges = h("div", {},
      p.registered_with_hospital ? h("span", { class: "badge blue", html: I.shield + "<span>Shalamar Hospital patient</span>" }) : h("span", { class: "badge grey", text: "Self-registered" }),
      p.is_demo ? h("span", { class: "badge warn", text: "Demo record · sample data" }) : null);
    const row = (k, v) => h("div", {}, h("dt", { text: k }), h("dd", { text: v }));
    const signOut = async () => {
      const ok = await confirmDialog({ title: "Sign out on this device?", tone: "info", confirmText: "Sign out",
        message: "Your profile, readings and medicines stay saved. Reminders keep being sent. You can open the profile again later." });
      if (!ok) return;
      await api("POST", "/api/me/logout");
      setToken(null); S.me = null; reminderSeen.clear();
      toast("Signed out on this device.");
      location.hash = "#/";
    };
    return page(backLink(),
      h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", { text: "Profile" }),
        h("p", { class: "sub", text: "Your registered details" }))),
      h("section", { class: "card profile-card" },
        h("div", { class: "profile-top" }, h("div", { class: "big-av", text: initials(p.full_name) }),
          h("div", { class: "who" }, h("b", { text: p.full_name }), badges)),
        h("dl", { class: "rows" }, row("Full name", p.full_name), row("Gender", p.gender), row("Age", p.age + " years"),
          row("CNIC number", p.cnic), row("Mobile number", p.phone)),
        h("div", { class: "card-actions" },
          h("a", { class: "btn btn-primary", href: "#/profile/edit" }, h("span", { html: I.edit }), "Edit profile"),
          h("button", { class: "btn btn-ghost", type: "button", onclick: signOut }, h("span", { html: I.logout }), "Sign out"))));
  }

  // CNIC: 12345-1234567-1 as the patient types
  function fmtCnic(v) {
    const d = v.replace(/\D/g, "").slice(0, 13);
    return d.length > 12 ? `${d.slice(0, 5)}-${d.slice(5, 12)}-${d.slice(12)}` : d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
  }
  function validProfile(v) {
    const e = {};
    const name = v.full_name.trim().replace(/\s+/g, " ");
    if (!name) e.full_name = "Please enter your full name.";
    else if (name.length < 3 || name.length > 60 || /[\d_@#$%^&*()+=<>?/\\|{}[\]~`!:;",]/.test(name)) e.full_name = "Please enter your name using letters only (3 to 60 characters).";
    if (!v.gender) e.gender = "Please choose your gender.";
    if (!v.age) e.age = "Please enter your age.";
    else if (!/^\d{1,3}$/.test(v.age)) e.age = "Please enter your age in years, using numbers only.";
    else if (+v.age < 1 || +v.age > 120) e.age = "Please enter an age between 1 and 120.";
    const cn = v.cnic.replace(/\D/g, "");
    if (!v.cnic.trim()) e.cnic = "Please enter your CNIC number.";
    else if (cn.length !== 13 || cn[0] === "0" || /[^\d\- ]/.test(v.cnic)) e.cnic = "Please enter a valid 13-digit CNIC, for example 35202-1234567-1.";
    const ph = v.phone.replace(/[\s\-()]/g, "");
    if (!ph) e.phone = "Please enter your mobile number.";
    else if (!/^(\+92|0092|92|0)?3\d{9}$/.test(ph)) e.phone = "Please enter a valid Pakistani mobile number, for example 0300-1234567.";
    return e;
  }

  function viewProfileForm(path) {
    const editing = path === "profile/edit";
    if (editing && !S.me) { location.replace("#/profile/setup"); return page(); }
    if (!editing && S.me) { location.replace("#/profile/edit"); return page(); }
    const p = S.me || {};
    const v = { full_name: p.full_name || "", gender: p.gender || "", age: p.age ? String(p.age) : "", cnic: p.cnic || "", phone: p.phone || "" };

    const name = h("input", { class: "input", type: "text", autocomplete: "name", value: v.full_name, maxlength: "60", placeholder: "e.g. Ayesha Khan" });
    name.oninput = () => { v.full_name = name.value; };
    const gender = choiceGroup((S.cfg ? S.cfg.genders : ["Female", "Male", "Other"]).map(g => ({ id: g, label: g })), v.gender, (g) => { v.gender = g; });
    const age = h("input", { class: "input", type: "text", inputmode: "numeric", autocomplete: "off", value: v.age, maxlength: "3", placeholder: "e.g. 52" });
    age.oninput = () => { age.value = age.value.replace(/\D/g, "").slice(0, 3); v.age = age.value; };
    const cnic = h("input", { class: "input", type: "text", inputmode: "numeric", autocomplete: "off", value: v.cnic, maxlength: "15", placeholder: "35202-1234567-1" });
    cnic.oninput = () => { cnic.value = fmtCnic(cnic.value); v.cnic = cnic.value; };
    const phone = h("input", { class: "input", type: "tel", inputmode: "tel", autocomplete: "tel", value: v.phone, maxlength: "16", placeholder: "0300-1234567" });
    phone.oninput = () => { phone.value = phone.value.replace(/[^\d+\-\s]/g, ""); v.phone = phone.value; };

    const save = h("button", { class: "btn btn-primary block", type: "submit", text: editing ? "Save changes" : "Save profile" });
    const form = h("form", { class: "form", novalidate: true },
      h("div", { class: "form-error", role: "alert" }),
      field({ name: "full_name", label: "Full name", input: name }),
      field({ name: "gender", label: "Gender", input: gender }),
      h("div", { class: "grid-2 stack-sm" },
        field({ name: "age", label: "Age (years)", input: age }),
        field({ name: "phone", label: "Mobile number", input: phone, help: "Medicine reminders are sent to this WhatsApp number." })),
      field({ name: "cnic", label: "CNIC number", input: cnic, help: "13 digits, as printed on your CNIC." }),
      save);
    let sending = false;
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (sending) return;
      const errs = validProfile(v);
      if (Object.keys(errs).length) { setErrors(form, errs, "Please check the highlighted fields."); return; }
      sending = true; busyBtn(save, true);
      const r = editing ? await api("PUT", "/api/me", v) : await api("POST", "/api/profile", v);
      sending = false; busyBtn(save, false);
      if (!r.ok) { setErrors(form, r.data.errors || {}, r.data.message); return; }
      if (r.data.token) setToken(r.data.token);
      S.me = r.data.profile;
      toast(editing ? "Your profile has been updated." : "Your profile is saved. Welcome to DiaCare!");
      location.hash = editing ? "#/profile" : "#/";
    };
    return page(backLink(editing ? "#/profile" : "#/", editing ? "Profile" : "Home"),
      h("div", { class: "page-head" }, h("div", { class: "grow" },
        h("h1", { text: editing ? "Edit your profile" : "Set up your profile" }),
        h("p", { class: "sub", text: editing ? "Update your details and save." : "Five quick details. Your information is kept private to your profile." }))),
      h("section", { class: "card card-pad profile-card" }, form),
      editing ? null : demoLink());
  }

  // ================================================================ BLOOD SUGAR
  // The page is a glucose logbook first: the readings (one row each, with Edit
  // and Delete) are the main card. The summary and trend chart sit below as a
  // secondary section. Recording only: no low / normal / high labels and no
  // colours by value (no clinically approved target band is configured).
  let sugarData = [];
  const RANGE_DAYS = { "7": 7, "14": 14, "30": 30 };
  function sugarRange() {
    const f = S.sugar, today = pkNow().date;
    if (f.range === "all") return { from: "", to: "" };
    if (f.range === "custom") return { from: f.from, to: f.to };
    const n = RANGE_DAYS[f.range], to = addDays(today, -n * (f.offset || 0));
    return { from: addDays(to, -(n - 1)), to };
  }
  function periodLabel() {
    const { from, to } = sugarRange();
    if (!from) return "All readings";
    const [fy, fm, fd] = dparts(from), [ty, tm, td] = dparts(to);
    if (fy === ty && fm === tm) return `${fd} – ${td} ${MONTHS[tm - 1]} ${ty}`;
    if (fy === ty) return `${fd} ${MONTHS[fm - 1]} – ${td} ${MONTHS[tm - 1]} ${ty}`;
    return `${fmtMed(from)} – ${fmtMed(to)}`;
  }
  const dayName = (d) => { const [y, m, dd] = dparts(d); return DAYS[new Date(Date.UTC(y, m - 1, dd)).getUTCDay()].slice(0, 3); };

  // logbook columns: meal times across, as in a paper glucose diary
  const LOGBOOK = [
    { group: "", label: "Fasting", cats: ["fasting"] },
    { group: "Breakfast", label: "Before", cats: ["before_breakfast"] }, { group: "Breakfast", label: "After", cats: ["after_breakfast"] },
    { group: "Lunch", label: "Before", cats: ["before_lunch"] }, { group: "Lunch", label: "After", cats: ["after_lunch"] },
    { group: "Dinner", label: "Before", cats: ["before_dinner"] }, { group: "Dinner", label: "After", cats: ["after_dinner"] },
    { group: "", label: "Random / other", cats: ["random", "other"] },
  ];

  function viewSugar() {
    if (!S.me) return page(backLink(), h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", { text: "Track Your Blood Sugar" }))), setupGate("blood sugar readings"));
    const f = S.sugar;
    if (!f.view) { try { f.view = localStorage.getItem("diacare.sugarview") === "logbook" ? "logbook" : "list"; } catch (e) { f.view = "list"; } }
    const addBtn = h("button", { class: "btn btn-primary", type: "button", onclick: () => readingForm() }, h("span", { html: I.plus }), "Add reading");

    // period: previous / next window for 7, 14 and 30 days
    const lbl = h("span", { class: "lbl num", id: "period-lbl", "aria-live": "polite" });
    const prev = h("button", { class: "icon-sq bordered", type: "button", "aria-label": "Earlier readings", html: I.prev });
    const next = h("button", { class: "icon-sq bordered", type: "button", "aria-label": "Later readings", html: I.next });
    const period = h("div", { class: "period", id: "period" }, prev, lbl, next);
    const paintPeriod = () => {
      lbl.textContent = periodLabel();
      const stepping = !!RANGE_DAYS[f.range];
      prev.hidden = next.hidden = !stepping;
      next.disabled = !(f.offset > 0);
    };
    prev.onclick = () => { f.offset = (f.offset || 0) + 1; paintPeriod(); loadSugar(); };
    next.onclick = () => { if (f.offset > 0) { f.offset -= 1; paintPeriod(); loadSugar(); } };

    const ranges = [["7", "Week"], ["14", "2 weeks"], ["30", "30 days"], ["all", "All"], ["custom", "Custom"]];
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Date range" });
    const customRow = h("div", { class: "custom-range" });
    ranges.forEach(([id, label]) => {
      const b = h("button", { type: "button", "aria-pressed": String(f.range === id), text: label });
      b.onclick = () => {
        f.range = id; f.offset = 0; seg.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        customRow.hidden = id !== "custom"; paintPeriod();
        if (id !== "custom") loadSugar(); else if (f.from && f.to) loadSugar();
      };
      seg.append(b);
    });
    const today = pkNow().date;
    if (!f.from) { f.from = addDays(today, -13); f.to = today; }
    const from = h("input", { class: "input", type: "date", value: f.from, max: today });
    const to = h("input", { class: "input", type: "date", value: f.to, max: today });
    const rangeErr = h("p", { class: "err-msg", role: "alert" });
    const apply = h("button", { class: "btn btn-secondary", type: "button", text: "Apply" });
    apply.onclick = () => {
      rangeErr.textContent = "";
      if (!from.value || !to.value) { rangeErr.textContent = "Please choose both dates."; return; }
      if (from.value > to.value) { rangeErr.textContent = "The start date must be on or before the end date."; return; }
      f.from = from.value; f.to = to.value; paintPeriod(); loadSugar();
    };
    customRow.append(field({ name: "from", label: "From", input: from }), field({ name: "to", label: "To", input: to }), apply, rangeErr);
    customRow.hidden = f.range !== "custom";
    paintPeriod();

    const cat = h("select", { class: "input", "aria-label": "Meal context" }, h("option", { value: "", text: "All meal times" }),
      ...S.cfg.glucose.categories.map(c => h("option", { value: c.id, text: c.label })));
    cat.value = f.category;
    cat.onchange = () => { f.category = cat.value; loadSugar(); };

    const unitSeg = h("div", { class: "seg", role: "group", "aria-label": "Show values in" });
    ["mg/dL", "mmol/L"].forEach(u => {
      const b = h("button", { type: "button", "aria-pressed": String(f.unit === u), text: u });
      b.onclick = () => { f.unit = u; try { localStorage.setItem("diacare.unit", u); } catch (e) { /* */ }
        unitSeg.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderSugar(); };
      unitSeg.append(b);
    });

    const viewSeg = h("div", { class: "seg", role: "group", "aria-label": "Layout" });
    [["list", "List"], ["logbook", "Logbook"]].forEach(([id, label]) => {
      const b = h("button", { type: "button", "aria-pressed": String(f.view === id), text: label });
      b.onclick = () => { f.view = id; try { localStorage.setItem("diacare.sugarview", id); } catch (e) { /* */ }
        viewSeg.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderSugar(); };
      viewSeg.append(b);
    });

    return page(backLink(),
      h("div", { class: "page-head" },
        h("div", { class: "grow" }, h("h1", { text: "Track Your Blood Sugar" }),
          h("p", { class: "sub", text: "Your blood glucose log. Add, review, edit and delete your readings." })),
        addBtn),
      // primary: the readings
      h("section", { class: "card", "aria-labelledby": "log-h" },
        h("div", { class: "toolbar" }, period, seg, h("span", { class: "grow" }), cat),
        customRow,
        h("div", { class: "card-head" },
          h("div", { class: "grow" }, h("h2", { id: "log-h", text: "Readings" }), h("p", { class: "sub", id: "log-count" })),
          viewSeg, unitSeg),
        h("div", { id: "log-body" }, h("p", { class: "hint", style: "padding:40px 20px;text-align:center", text: "Loading your readings…" }))),
      // secondary: summary and trend
      h("div", { class: "secondary-head" }, h("h2", { id: "trend-h", text: "Summary and trend" })),
      h("section", { class: "card", "aria-labelledby": "trend-h" },
        h("div", { class: "stats", id: "stats" }),
        h("div", { class: "chart-wrap", id: "chart" }),
        h("div", { class: "chart-legend", id: "chart-legend" })));
  }

  let sugarReq = 0;
  async function loadSugar() {
    const body = $("#log-body"); if (!body) return;
    const { from, to } = sugarRange();
    const qs = new URLSearchParams();
    if (from) qs.set("from", from); if (to) qs.set("to", to);
    if (S.sugar.category) qs.set("category", S.sugar.category);
    const n = ++sugarReq;
    const r = await api("GET", "/api/me/readings?" + qs.toString());
    if (n !== sugarReq || !$("#log-body")) return;
    if (!r.ok) {
      if (r.status === 401) { route(); return; }
      $("#log-body").replaceChildren(h("p", { class: "form-error", style: "margin:16px", text: r.data.message }));
      return;
    }
    sugarData = r.data.readings;
    renderSugar();
  }

  // a value in the unit being shown, plus what was entered when that differs
  function shown(r, unit) {
    const same = r.unit === unit;
    return { v: same ? fmtVal(r.value, r.unit) : fmtVal(inUnit(r.value_mg_dl, unit), unit),
             entered: same ? null : `entered as ${fmtVal(r.value, r.unit)} ${r.unit}` };
  }
  const readingLabel = (r) => `${fmtVal(r.value, r.unit)} ${r.unit}, ${catLabel(r.category)}, ${fmtShort(r.date)} ${t12(r.time)}`;

  function renderSugar() {
    const body = $("#log-body"); if (!body) return;
    closePop();
    const unit = S.sugar.unit, { from, to } = sugarRange();
    const filtered = S.sugar.category || S.sugar.range !== "all";
    const n = sugarData.length;
    $("#log-count").textContent = n ? `${n} reading${n > 1 ? "s" : ""}` + (S.sugar.category ? ` · ${catLabel(S.sugar.category)}` : "") + " · newest first"
                                    : "No readings in this view";
    // primary
    if (!n && S.sugar.view !== "logbook") {
      body.replaceChildren(h("div", { class: "empty" }, h("div", { class: "ill", html: I.drop }),
        h("h3", { text: filtered ? "No readings in this period" : "No readings yet" }),
        h("p", { text: filtered ? "Try an earlier period, a longer range or another meal time, or add a reading."
                                : "Add your first blood sugar reading. It will be listed here, with your trend below." }),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => readingForm() }, h("span", { html: I.plus }), "Add reading")));
    } else {
      body.replaceChildren(S.sugar.view === "logbook" ? logbookTable(unit, from, to) : readingsTable(unit));
    }
    renderTrend(unit, from, to, filtered);
  }

  function readingsTable(unit) {
    const rows = [];
    let day = null;
    for (const r of sugarData) {
      const s = shown(r, unit), cont = r.date === day; day = r.date;
      rows.push(h("tr", { class: cont ? "cont" : null },
        h("td", { class: "day-cell" }, h("b", { text: `${dayName(r.date)}, ${fmtShort(r.date)}` }), h("span", { class: "m-time num", text: `· ${t12(r.time)}` })),
        h("td", { class: "time-cell num", text: t12(r.time) }),
        h("td", { class: "val-cell num" }, h("b", { text: s.v }), h("span", { text: unit }), s.entered ? h("small", { text: s.entered }) : null),
        h("td", { class: "ctx-cell" }, h("span", { class: "ctx" + (["random", "other"].includes(r.category) ? " grey" : ""), text: catLabel(r.category) }),
          h("span", { class: "sr-only", text: ` at ${t12(r.time)}` })),
        h("td", { class: "note-cell", title: r.notes || "", text: r.notes || "" }),
        h("td", { class: "act-cell" }, h("div", { class: "acts" },
          h("button", { class: "icon-sq", type: "button", title: "Edit", "aria-label": `Edit reading ${readingLabel(r)}`, html: I.edit, onclick: () => readingForm(r) }),
          h("button", { class: "icon-sq danger", type: "button", title: "Delete", "aria-label": `Delete reading ${readingLabel(r)}`, html: I.trash, onclick: () => deleteReading(r) })))));
    }
    return h("div", { class: "table-wrap" }, h("table", { class: "dt stack readings" },
      h("thead", {}, h("tr", {}, h("th", { text: "Date" }), h("th", { text: "Time" }), h("th", { text: "Reading" }), h("th", { text: "Meal context" }),
        h("th", { text: "Notes" }), h("th", { class: "right" }, h("span", { class: "sr-only", text: "Actions" })))),
      h("tbody", {}, ...rows)));
  }

  // dates down, meal times across; every empty cell is a shortcut to add that reading
  function logbookTable(unit, from, to) {
    const today = pkNow().date;
    let days;
    if (from && to) {
      days = []; for (let d = to; d >= from && days.length < 62; d = addDays(d, -1)) days.push(d);
    } else days = [...new Set(sugarData.map(r => r.date))];
    const byKey = {};
    for (const r of sugarData) (byKey[r.date + "|" + r.category] = byKey[r.date + "|" + r.category] || []).push(r);
    const head1 = h("tr", {}, h("th", { class: "date-h" }));
    const groups = [];
    LOGBOOK.forEach((c, i) => {
      if (c.group && LOGBOOK[i - 1] && LOGBOOK[i - 1].group === c.group) { groups[groups.length - 1].span++; return; }
      groups.push({ name: c.group, span: 1 });
    });
    groups.forEach(g => head1.append(h("th", { class: "grp", colspan: String(g.span), text: g.name })));
    const head2 = h("tr", {}, h("th", { class: "date-h", text: "Date" }),
      ...LOGBOOK.map((c, i) => h("th", { class: !LOGBOOK[i - 1] || LOGBOOK[i - 1].group !== c.group || !c.group ? "grp" : null, text: c.label })));
    const rows = days.map(d => h("tr", { class: d === today ? "today" : null },
      h("td", { class: "date-c" }, h("b", { text: dayName(d) }), h("span", { class: "num", text: d === today ? `Today, ${fmtShort(d)}` : fmtShort(d) })),
      ...LOGBOOK.map((c, i) => {
        const items = c.cats.flatMap(k => byKey[d + "|" + k] || []).sort((a, b) => a.time.localeCompare(b.time));
        const cell = h("div", { class: "lb-cell" });
        items.forEach(r => {
          const s = shown(r, unit);
          const chip = h("button", { class: "lb-chip num", type: "button", "aria-expanded": "false", "aria-haspopup": "dialog",
            "aria-label": `${s.v} ${unit}, ${catLabel(r.category)}, ${fmtShort(r.date)} ${t12(r.time)}. Show details` },
            h("b", { text: s.v }), h("span", { text: t12(r.time).replace(" AM", "a").replace(" PM", "p") }));
          chip.onclick = (e) => { e.stopPropagation(); readingPop(chip, r, unit); };
          cell.append(chip);
        });
        const filteredOut = S.sugar.category && !c.cats.includes(S.sugar.category);
        if (!items.length && !filteredOut) {
          cell.append(h("button", { class: "lb-add", type: "button", text: "+", title: "Add reading",
            "aria-label": `Add a ${c.group ? c.group.toLowerCase() + " " : ""}${c.label.toLowerCase()} reading for ${dayName(d)} ${fmtShort(d)}`,
            onclick: () => readingForm(null, { date: d, category: c.cats[0] }) }));
        }
        return h("td", { class: !LOGBOOK[i - 1] || LOGBOOK[i - 1].group !== c.group || !c.group ? "grp" : null }, cell);
      })));
    if (!rows.length) {
      return h("div", { class: "empty" }, h("div", { class: "ill", html: I.drop }), h("h3", { text: "No readings yet" }),
        h("p", { text: "Add your first reading. Each reading appears in its meal-time column." }),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => readingForm() }, h("span", { html: I.plus }), "Add reading"));
    }
    return h("div", {},
      h("div", { class: "table-wrap" }, h("table", { class: "lb" }, h("thead", {}, head1, head2), h("tbody", {}, ...rows))),
      h("p", { class: "lb-note", text: "Tap a reading to see its details, edit or delete it. Tap + to add a reading for that day and meal time." }));
  }

  // a small card next to a logbook reading: value, context, note, Edit and Delete
  let popEl = null, popAnchor = null;
  function closePop() {
    if (popEl) { popEl.remove(); popEl = null; }
    if (popAnchor) { popAnchor.setAttribute("aria-expanded", "false"); popAnchor = null; }
  }
  function readingPop(anchor, r, unit) {
    const same = popAnchor === anchor; closePop(); if (same) return;
    const s = shown(r, unit);
    popEl = h("div", { class: "pop", role: "dialog", "aria-label": "Reading details" },
      h("div", { class: "pv num" }, h("b", { text: s.v }), h("span", { text: unit + (s.entered ? ` · ${s.entered}` : "") })),
      h("div", { class: "pc", text: `${catLabel(r.category)} · ${dayName(r.date)} ${fmtShort(r.date)}, ${t12(r.time)}` }),
      r.notes ? h("div", { class: "pn", text: `Note: ${r.notes}` }) : null,
      h("div", { class: "pa" },
        h("button", { class: "btn btn-soft", type: "button", onclick: () => { closePop(); readingForm(r); } }, h("span", { html: I.edit }), "Edit"),
        h("button", { class: "btn btn-soft-danger", type: "button", onclick: () => { closePop(); deleteReading(r); } }, h("span", { html: I.trash }), "Delete")));
    document.body.append(popEl);
    popAnchor = anchor; anchor.setAttribute("aria-expanded", "true");
    const a = anchor.getBoundingClientRect(), p = popEl.getBoundingClientRect();
    let top = a.bottom + 8; if (top + p.height > innerHeight - 8) top = Math.max(8, a.top - p.height - 8);
    const left = Math.min(Math.max(8, a.left + a.width / 2 - p.width / 2), innerWidth - p.width - 8);
    popEl.style.top = top + "px"; popEl.style.left = left + "px";
    popEl.querySelector("button").focus({ preventScroll: true });
  }
  document.addEventListener("click", (e) => { if (popEl && !popEl.contains(e.target)) closePop(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && popEl) { const a = popAnchor; closePop(); if (a) a.focus(); } });
  window.addEventListener("scroll", () => closePop(), { passive: true });

  // secondary: neutral summary figures (no thresholds) and the trend chart
  function renderTrend(unit, from, to, filtered) {
    const chart = $("#chart"), stats = $("#stats"), legend = $("#chart-legend"); if (!chart) return;
    legend.replaceChildren();
    const vals = sugarData.map(r => inUnit(r.value_mg_dl, unit));
    const tile = (k, v, s) => h("div", { class: "stat" }, h("div", { class: "k", text: k }),
      h("div", { class: "v num" }, v, v === "–" ? null : h("small", { text: unit })), h("div", { class: "s", text: s }));
    if (!vals.length) {
      stats.replaceChildren(tile("Readings", "0", periodLabel()), tile("Average", "–", ""), tile("Lowest", "–", ""), tile("Highest", "–", ""));
      stats.firstChild.querySelector("small") && stats.firstChild.querySelector("small").remove();
      chart.replaceChildren(h("p", { class: "hint", style: "padding:28px 20px;text-align:center",
        text: filtered ? "No readings in this period, so there is no trend to show." : "Your trend appears here once you add readings." }));
      return;
    }
    const lo = Math.min(...vals), hi = Math.max(...vals), avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    const loR = sugarData[vals.indexOf(lo)], hiR = sugarData[vals.indexOf(hi)];
    const count = tile("Readings", String(vals.length), periodLabel()); count.querySelector("small").remove();
    stats.replaceChildren(count,
      tile("Average", fmtVal(unit === "mg/dL" ? Math.round(avg) : Math.round(avg * 10) / 10, unit), "of the readings shown"),
      tile("Lowest", fmtVal(lo, unit), `${catLabel(loR.category)} · ${fmtShort(loR.date)}`),
      tile("Highest", fmtVal(hi, unit), `${catLabel(hiR.category)} · ${fmtShort(hiR.date)}`));
    drawChart(chart, sugarData, unit, from && to ? { from, to } : null);
    legend.append(h("span", {}, h("i"), "Each dot is one saved reading. Tap a dot for details."),
      h("span", { text: "Days without readings are left empty." }));
    const band = S.cfg.glucose.target_band;
    if (band) legend.append(h("span", { text: `Shaded: ${band.label || "target range"} (clinically approved)` }));
  }

  function niceTicks(lo, hi, count) {
    const span = hi - lo || 1, raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map(s => s * mag).find(s => span / s <= count) || 10 * mag;
    const out = [];
    // the last tick is at or above the highest value, so every point sits inside the axis
    for (let v = Math.floor(lo / step) * step; ; v += step) {
      out.push(Math.round(v * 1000) / 1000);
      if (v >= hi - step * 1e-9 || out.length > 50) break;
    }
    return out;
  }

  // Each reading is one point at its real date and time. A line joins readings
  // less than two days apart; a longer gap is left open. Nothing is ever drawn
  // for a day without a reading (no zeros, no interpolation).
  function drawChart(wrap, readings, unit, dom) {
    const NS = "http://www.w3.org/2000/svg";
    const s = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
    const pts = readings.map(r => ({ r, t: ms(r.date, r.time), v: inUnit(r.value_mg_dl, unit) })).sort((a, b) => a.t - b.t);
    const W = Math.max(300, Math.round(wrap.clientWidth || 600) - 12), H = W < 520 ? 200 : 240;
    const m = { l: 46, r: 16, t: 18, b: 36 };
    let x0 = dom ? ms(dom.from, "00:00") : pts[0].t, x1 = dom ? ms(dom.to, "23:59") : pts[pts.length - 1].t;
    if (x1 - x0 < 6 * 36e5) { x0 -= 6 * 36e5; x1 += 6 * 36e5; }
    let lo = Math.min(...pts.map(p => p.v)), hi = Math.max(...pts.map(p => p.v));
    const band = S.cfg.glucose.target_band;
    if (band) { lo = Math.min(lo, inUnit(band.low_mg_dl, unit)); hi = Math.max(hi, inUnit(band.high_mg_dl, unit)); }
    const pad = Math.max((hi - lo) * 0.15, unit === "mg/dL" ? 15 : 0.8);
    const yt = niceTicks(Math.max(0, lo - pad), hi + pad, 5);
    const y0 = yt[0], y1 = yt[yt.length - 1];
    const X = (t) => m.l + (t - x0) / (x1 - x0) * (W - m.l - m.r);
    const Y = (v) => H - m.b - (v - y0) / (y1 - y0 || 1) * (H - m.t - m.b);

    const root = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": `Blood sugar chart in ${unit}: ${pts.length} readings from ${fmtShort(pts[0].r.date)} to ${fmtShort(pts[pts.length - 1].r.date)}. The readings table above lists every value.` });
    if (band) {
      const top = Y(inUnit(band.high_mg_dl, unit)), bot = Y(inUnit(band.low_mg_dl, unit));
      root.append(s("rect", { class: "band", x: m.l, y: top, width: W - m.l - m.r, height: Math.max(0, bot - top) }));
    }
    const grid = s("g", { class: "grid" }), axis = s("g", { class: "axis" });
    yt.forEach(v => {
      grid.append(s("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }));
      const tx = s("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }); tx.textContent = fmtVal(v, unit === "mmol/L" && v % 1 ? unit : "mg/dL"); axis.append(tx);
    });
    const spanDays = (x1 - x0) / 864e5;
    if (spanDays <= 2.2) {
      const step = 6 * 36e5;
      for (let t = Math.ceil(x0 / step) * step; t <= x1; t += step) {
        const d = new Date(t), hh = d.getUTCHours();
        const tx = s("text", { x: X(t), y: H - 12, "text-anchor": "middle" });
        tx.textContent = hh === 0 ? fmtShort(isoOf(t)) : `${(hh + 11) % 12 + 1} ${hh < 12 ? "AM" : "PM"}`; axis.append(tx);
      }
    } else {
      const maxLabels = W < 520 ? 4 : 7, stepD = Math.max(1, Math.ceil(spanDays / maxLabels));
      for (let t = Math.ceil(x0 / 864e5) * 864e5; t <= x1; t += stepD * 864e5) {
        const tx = s("text", { x: X(t), y: H - 12, "text-anchor": "middle" }); tx.textContent = fmtShort(isoOf(t)); axis.append(tx);
        grid.append(s("line", { x1: X(t), x2: X(t), y1: m.t, y2: H - m.b, opacity: ".5" }));
      }
    }
    root.append(grid, axis);
    let d = "";
    pts.forEach((p, i) => { d += (i && p.t - pts[i - 1].t <= 2 * 864e5 ? "L" : "M") + X(p.t).toFixed(1) + " " + Y(p.v).toFixed(1); });
    root.append(s("path", { class: "ln", d }));

    const inner = h("div", { style: "position:relative" });
    const tip = h("div", { class: "tip", hidden: true, role: "status" });
    let sel = null;
    const show = (g, p) => {
      if (sel) { sel.classList.remove("on"); sel.lastChild.setAttribute("r", "5"); }
      sel = g; g.classList.add("on"); g.lastChild.setAttribute("r", "7");
      const asEntered = p.r.unit !== unit ? ` (entered as ${fmtVal(p.r.value, p.r.unit)} ${p.r.unit})` : "";
      tip.replaceChildren(h("b", { text: `${fmtVal(p.v, unit)} ${unit}` }), document.createTextNode(asEntered), h("br"),
        h("span", { class: "c", text: catLabel(p.r.category) }), h("br"),
        document.createTextNode(`${fmtLong(p.r.date)}, ${t12(p.r.time)}`));
      const x = X(p.t) / W * 100, y = Y(p.v) / H * 100;
      tip.style.left = Math.min(82, Math.max(18, x)) + "%"; tip.style.top = y + "%";
      tip.classList.toggle("below", Y(p.v) < 95);
      tip.hidden = false;
    };
    const hide = () => { tip.hidden = true; if (sel) { sel.classList.remove("on"); sel.lastChild.setAttribute("r", "5"); sel = null; } };
    pts.forEach((p) => {
      const g = s("g", {});
      const hit = s("circle", { class: "hit", cx: X(p.t), cy: Y(p.v), r: 15, tabindex: "0", role: "button",
        "aria-label": `${fmtVal(p.v, unit)} ${unit}, ${catLabel(p.r.category)}, ${fmtLong(p.r.date)} ${t12(p.r.time)}` });
      const dot = s("circle", { class: "pt", cx: X(p.t), cy: Y(p.v), r: 5, "pointer-events": "none" });
      hit.addEventListener("click", (e) => { e.stopPropagation(); sel === g ? hide() : show(g, p); });
      hit.addEventListener("focus", () => show(g, p));
      hit.addEventListener("keydown", (e) => { if (e.key === "Escape") { hide(); hit.blur(); } });
      g.append(hit, dot); root.append(g);
    });
    root.addEventListener("click", hide);
    inner.append(root, tip);
    wrap.replaceChildren(inner);
  }
  let resizeT;
  window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => { if ($("#chart") && sugarData.length) renderSugar(); }, 150); });

  async function deleteReading(r) {
    const ok = await confirmDialog({ title: "Delete this reading?", tone: "danger", confirmText: "Delete",
      message: `${fmtVal(r.value, r.unit)} ${r.unit} · ${catLabel(r.category)} · ${fmtShort(r.date)}, ${t12(r.time)}. This can't be undone.` });
    if (!ok) return;
    const res = await api("DELETE", `/api/me/readings/${r.id}`);
    if (!res.ok) { toast(res.data.message, I.info); if (res.status === 401) route(); else loadSugar(); return; }
    toast("Reading deleted.");
    loadSugar();
  }

  // preset (from a logbook "+"): that day and meal time. The time is left for the
  // patient to enter unless the day is today, so no reading gets a made-up time.
  function readingForm(existing, preset) {
    const L = S.cfg.glucose.limits, now = pkNow();
    const pDate = preset && preset.date ? preset.date : now.date;
    const v = existing
      ? { date: existing.date, time: existing.time, value: fmtVal(existing.value, existing.unit), unit: existing.unit, category: existing.category, notes: existing.notes || "" }
      : { date: pDate, time: pDate === now.date ? now.time : "", value: "", unit: S.sugar.unit || S.cfg.glucose.default_unit,
          category: (preset && preset.category) || "", notes: "" };
    const clientId = existing ? null : uid();

    const date = h("input", { class: "input", type: "date", value: v.date, max: now.date, min: "2000-01-01", required: true });
    const time = h("input", { class: "input", type: "time", value: v.time, required: true });
    date.oninput = () => { v.date = date.value; }; time.oninput = () => { v.time = time.value; };
    const valueIn = h("input", { class: "input", type: "text", inputmode: "decimal", autocomplete: "off", value: v.value,
      placeholder: v.unit === "mg/dL" ? "e.g. 145" : "e.g. 8.1", maxlength: "6", style: "font-size:22px;font-weight:700" });
    const valueHint = h("p", { class: "help" });
    let valueField;
    const showValueError = (msg) => { valueField.classList.toggle("err", !!msg); valueField.querySelector(".err-msg").textContent = msg || ""; };
    const softCheck = () => {
      valueHint.textContent = "";
      if (!/^\d+(\.\d+)?$/.test(v.value)) return;
      const mg = v.unit === "mmol/L" ? Number(v.value) * L.mmol_factor : Number(v.value);
      const [clo, chi] = L.confirm_outside_mg_dl;
      if ((mg < clo || mg > chi) && mg >= L.entry_mg_dl[0] && mg <= L.entry_mg_dl[1])
        valueHint.textContent = "This is outside the range most home meters can show. Please double-check the number.";
    };
    valueIn.addEventListener("beforeinput", (e) => {
      if (e.data && /[^0-9.,]/.test(e.data)) { e.preventDefault(); showValueError("Please use numbers only. Letters can't be entered here."); }
    });
    valueIn.oninput = () => {
      let s = valueIn.value.replace(",", ".").replace(/[^0-9.]/g, "");
      const i = s.indexOf("."); if (i >= 0) s = s.slice(0, i + 1) + s.slice(i + 1).replace(/\./g, "");
      if (s !== valueIn.value) valueIn.value = s;
      v.value = s; showValueError(""); softCheck();
    };
    const unitSeg = h("div", { class: "seg", role: "radiogroup", "aria-label": "Unit", style: "max-width:260px" });
    S.cfg.glucose.units.forEach(u => {
      const b = h("button", { type: "button", role: "radio", "aria-checked": String(v.unit === u), text: u });
      b.onclick = () => { v.unit = u; unitSeg.querySelectorAll("button").forEach(x => x.setAttribute("aria-checked", String(x === b)));
        valueIn.placeholder = u === "mg/dL" ? "e.g. 145" : "e.g. 8.1"; showValueError(""); softCheck(); };
      unitSeg.append(b);
    });
    valueIn.setAttribute("aria-label", "Blood glucose value");
    const valueRow = h("div", { style: "display:grid;gap:10px" }, valueIn, unitSeg);
    const cats = choiceGroup(S.cfg.glucose.categories, v.category, (c) => { v.category = c; }, "chips grid");
    const notesCount = h("span", { class: "counter", text: `${v.notes.length}/300` });
    const notes = h("textarea", { class: "input", maxlength: "300", rows: "2", placeholder: "e.g. felt dizzy, after a walk" });
    notes.value = v.notes;
    notes.oninput = () => { v.notes = notes.value; notesCount.textContent = `${notes.value.length}/300`; };

    valueField = field({ name: "value", label: "Blood glucose value", input: valueRow });
    valueField.insertBefore(valueHint, valueField.querySelector(".err-msg"));
    const save = h("button", { class: "btn btn-primary", type: "submit", form: "reading-form", text: existing ? "Save changes" : "Save reading" });
    const form = h("form", { class: "form", id: "reading-form", novalidate: true },
      h("div", { class: "form-error", role: "alert" }),
      h("div", { class: "grid-2" }, field({ name: "date", label: "Date", input: date }), field({ name: "time", label: "Time", input: time })),
      valueField,
      field({ name: "category", label: "When was it taken?", input: cats }),
      field({ name: "notes", label: "Notes", optional: true, input: notes, counter: notesCount }));
    softCheck();

    const clientCheck = () => {
      const e = {};
      if (!v.date) e.date = "Please choose a date.";
      if (!v.time) e.time = "Please choose a time.";
      if (v.date && v.time && (v.date > now.date || (v.date === pkNow().date && v.time > pkNow().time)))
        e[v.date > pkNow().date ? "date" : "time"] = "This date and time is in the future. Please choose when the reading was taken.";
      if (!v.value) e.value = "Please enter your blood sugar value.";
      else if (!/^\d+(\.\d+)?$/.test(v.value)) e.value = "Please enter numbers only (for example 145 or 8.1).";
      else if (v.unit === "mg/dL" && v.value.includes(".")) e.value = "mg/dL readings are whole numbers. Please remove the decimal point.";
      else if (v.unit === "mmol/L" && (v.value.split(".")[1] || "").length > L.mmol_decimals) e.value = "Please use one decimal place for mmol/L (for example 8.1).";
      else {
        const lim = v.unit === "mg/dL" ? L.entry_mg_dl : L.entry_mmol, n = Number(v.value);
        if (n < lim[0] || n > lim[1]) e.value = `This doesn't look like a meter reading. Please enter a value between ${fmtVal(lim[0], v.unit)} and ${fmtVal(lim[1], v.unit)} ${v.unit}.`;
      }
      if (!v.category) e.category = "Please choose when this reading was taken.";
      return e;
    };
    let sending = false, close;
    const submit = async (confirmUnusual) => {
      if (sending) return;
      const errs = clientCheck();
      if (Object.keys(errs).length) { setErrors(form, errs, "Please check the highlighted fields."); return; }
      setErrors(form, {});
      sending = true; busyBtn(save, true);
      const body = { ...v, confirm_unusual: !!confirmUnusual, client_id: clientId };
      const r = existing ? await api("PUT", `/api/me/readings/${existing.id}`, body) : await api("POST", "/api/me/readings", body);
      sending = false; busyBtn(save, false);
      if (r.ok) {
        close();
        toast(existing ? "Reading updated." : (r.data.created === false ? "This reading was already saved." : "Reading saved."));
        loadSugar();
        return;
      }
      if (r.data.code === "needs_confirmation") {
        const yes = await confirmDialog({ title: "Please check this value", message: r.data.message, tone: "warn", confirmText: "Save anyway", cancelText: "Edit value" });
        if (yes) submit(true); else valueIn.focus();
        return;
      }
      if (r.status === 401) { close(); route(); return; }
      setErrors(form, r.data.errors || {}, r.data.message);
    };
    form.onsubmit = (e) => { e.preventDefault(); submit(false); };
    close = sheet(existing ? "Edit reading" : "Add a blood sugar reading", form,
      [h("button", { class: "btn btn-secondary", type: "button", onclick: () => close(), text: "Cancel" }), save]);
    setTimeout(() => valueIn.focus(), 60);
  }

  // ================================================================ MEDICINES
  // Same layout as the blood sugar log: one row per medicine with its dose,
  // frequency and reminder times, an on / off switch for its reminders, and
  // Edit and Delete. Prescription details are entered by the patient exactly as
  // prescribed; DiaCare never suggests or changes a dose.
  let medData = { medicines: [], whatsapp: null, today: "" };
  function viewMedicines() {
    if (!S.me) return page(backLink(), h("div", { class: "page-head" }, h("div", { class: "grow" }, h("h1", { text: "Medicine Management" }))), setupGate("medicines and reminders"));
    const M = S.meds;
    const tabs = h("div", { class: "tabs", role: "tablist", "aria-label": "Show medicines", id: "med-tabs" });
    const search = h("input", { class: "input", type: "search", placeholder: "Search medicines", "aria-label": "Search medicines", value: M.q, autocomplete: "off" });
    search.oninput = () => { M.q = search.value; renderMeds(); };
    return page(backLink(),
      h("div", { class: "page-head" },
        h("div", { class: "grow" }, h("h1", { text: "Medicine Management" }),
          h("p", { class: "sub", text: "Always take your medicines exactly as prescribed by your doctor." })),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => medicineForm() }, h("span", { html: I.plus }), "Add medicine")),
      h("section", { class: "card", "aria-label": "Your medicines" },
        h("div", { class: "card-head" }, tabs, h("span", { class: "grow" }), h("div", { class: "search" }, h("span", { html: I.search }), search)),
        h("div", { id: "meds" }, h("p", { class: "hint", style: "padding:40px 20px;text-align:center", text: "Loading your medicines…" }))));
  }

  const freqLabel = (f) => ((S.cfg.medicines.frequencies.find(x => x.id === f)) || { label: f }).label;
  const mealLabel = (m) => ((S.cfg.medicines.meal_relations.find(x => x.id === m)) || { label: "" }).label;

  async function loadMeds() {
    const box = $("#meds"); if (!box) return;
    const r = await api("GET", "/api/me/medicines");
    if (!$("#meds")) return;
    if (!r.ok) { if (r.status === 401) { route(); return; } box.replaceChildren(h("p", { class: "form-error", style: "margin:16px", text: r.data.message })); return; }
    medData = r.data;
    renderMeds();
  }

  function renderMeds() {
    const box = $("#meds"), tabs = $("#med-tabs"); if (!box || !tabs) return;
    const M = S.meds, all = medData.medicines, today = medData.today;
    const counts = { all: all.length, active: all.filter(m => !m.paused).length, paused: all.filter(m => m.paused).length };
    tabs.replaceChildren(...[["all", "All"], ["active", "Active"], ["paused", "Paused"]].map(([id, label]) => {
      const b = h("button", { type: "button", role: "tab", "aria-selected": String(M.tab === id) }, label, h("span", { class: "n num", text: String(counts[id]) }));
      b.onclick = () => { M.tab = id; renderMeds(); };
      return b;
    }));
    if (!all.length) {
      box.replaceChildren(h("div", { class: "empty" }, h("div", { class: "ill", html: I.pill }),
        h("h3", { text: "No medicines added yet" }),
        h("p", { text: "Add a medicine with the dose your doctor prescribed and choose when you'd like to be reminded." }),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => medicineForm() }, h("span", { html: I.plus }), "Add medicine")));
      return;
    }
    const q = M.q.trim().toLowerCase();
    const list = all.filter(m => (M.tab === "all" || (M.tab === "paused") === !!m.paused) &&
      (!q || m.name.toLowerCase().includes(q) || m.dose.toLowerCase().includes(q)));
    if (!list.length) {
      box.replaceChildren(h("p", { class: "hint", style: "padding:32px 20px;text-align:center",
        text: q ? `No medicines match "${M.q.trim()}".` : M.tab === "paused" ? "No medicines have paused reminders." : "No medicines with reminders on." }));
      return;
    }
    box.replaceChildren(h("div", { class: "table-wrap" }, h("table", { class: "dt stack meds" },
      h("thead", {}, h("tr", {}, ...["Medicine", "Dose", "Frequency", "Reminder times", "With food", "Reminders"].map(t => h("th", { text: t })),
        h("th", { class: "right", text: "Actions" }))),
      h("tbody", {}, ...list.map(m => medRow(m, today))))));
  }

  function medRow(m, today) {
    let status = null;
    if (m.start_date > today) status = h("span", { class: "badge blue", text: `Starts ${fmtShort(m.start_date)}` });
    else if (m.end_date && m.end_date < today) status = h("span", { class: "badge grey", text: "Ended" });
    const toggle = h("button", { class: "switch", type: "button", role: "switch", "aria-checked": String(!m.paused),
      "aria-label": `Reminders for ${m.name}` }, h("span", { class: "tr" }), h("span", { text: m.paused ? "Paused" : "On" }));
    toggle.onclick = async () => {
      toggle.disabled = true;
      const r = await api("POST", `/api/me/medicines/${m.id}/${m.paused ? "resume" : "pause"}`);
      if (!r.ok) { toggle.disabled = false; toast(r.data.message, I.info); if (r.status === 401) route(); return; }
      toast(m.paused ? `Reminders resumed for ${m.name}.` : `Reminders paused for ${m.name}.`); loadMeds();
    };
    const del = async () => {
      const ok = await confirmDialog({ title: `Delete ${m.name}?`, tone: "danger", confirmText: "Delete",
        message: "The medicine and all its reminder times will be removed, and no more reminders will be sent for it." });
      if (!ok) return;
      const r = await api("DELETE", `/api/me/medicines/${m.id}`);
      if (!r.ok) { toast(r.data.message, I.info); if (r.status === 401) route(); else loadMeds(); return; }
      toast(`${m.name} deleted.`); loadMeds();
    };
    const since = `Since ${fmtMed(m.start_date)}` + (m.end_date ? ` · until ${fmtMed(m.end_date)}` : "");
    const meal = m.meal_relation && m.meal_relation !== "none" ? mealLabel(m.meal_relation) : "No preference";
    return h("tr", { class: m.paused ? "paused" : null },
      h("td", { class: "c-name" }, h("div", { class: "med-name" }, h("div", { class: "ic", html: I.pill }),
        h("div", {}, h("b", { text: m.name }), h("span", { text: since }), status))),
      h("td", { class: "c-dose strong", "data-l": "Dose" }, m.dose),
      h("td", { class: "c-freq", "data-l": "Frequency", text: freqLabel(m.frequency) }),
      h("td", { class: "c-times", "data-l": "Reminders at" }, h("div", { class: "tchips", "aria-label": "Reminder times" },
        ...m.times.map(t => h("span", { class: "tchip num" }, t12(t.time), t.label ? h("small", { text: t.label }) : null)))),
      h("td", { class: "c-food", "data-l": "With food", text: meal }),
      h("td", { class: "c-rem" }, toggle),
      h("td", { class: "c-acts" }, h("div", { class: "acts" },
        h("button", { class: "icon-sq", type: "button", title: "Edit", "aria-label": `Edit ${m.name}`, html: I.edit, onclick: () => medicineForm(m) }),
        h("button", { class: "icon-sq danger", type: "button", title: "Delete", "aria-label": `Delete ${m.name}`, html: I.trash, onclick: del }))));
  }

  function medicineForm(existing) {
    const C = S.cfg.medicines, today = pkNow().date;
    const v = existing
      ? { name: existing.name, dose: existing.dose, frequency: existing.frequency, times: existing.times.map(t => ({ time: t.time, label: t.label || "" })),
          meal_relation: existing.meal_relation || "none", start_date: existing.start_date, end_date: existing.end_date || "" }
      : { name: "", dose: "", frequency: "", times: [], meal_relation: "none", start_date: today, end_date: "" };
    const clientId = existing ? null : uid();

    const name = h("input", { class: "input", type: "text", maxlength: "80", value: v.name, placeholder: "e.g. Metformin", autocomplete: "off" });
    name.oninput = () => { v.name = name.value; };
    const dose = h("input", { class: "input", type: "text", maxlength: "40", value: v.dose, placeholder: "e.g. 500 mg, 10 units, 1 tablet", autocomplete: "off" });
    dose.oninput = () => { v.dose = dose.value; };

    const listId = "lbl-" + Math.random().toString(36).slice(2, 7);
    const datalist = h("datalist", { id: listId }, ...C.label_suggestions.map(s => h("option", { value: s })));
    const slotsBox = h("div", { class: "slots" });
    const countOut = h("output", { "aria-live": "polite" });
    const minus = h("button", { type: "button", "aria-label": "Fewer reminders", text: "−" });
    const plus = h("button", { type: "button", "aria-label": "More reminders", text: "+" });
    const stepper = h("div", { style: "display:flex;align-items:center;gap:12px;margin-bottom:12px", hidden: v.frequency !== "custom" },
      h("span", { class: "label", style: "margin:0", text: "Reminders per day" }), h("div", { class: "stepper" }, minus, countOut, plus));
    const want = () => { const f = C.frequencies.find(x => x.id === v.frequency); return f ? (f.times || Math.max(1, v.times.length)) : 0; };
    const fit = (n) => { while (v.times.length < n) v.times.push({ time: "", label: "" }); v.times.length = n; };
    const renderSlots = () => {
      const n = want(); fit(n);
      stepper.hidden = v.frequency !== "custom";
      countOut.textContent = String(n); minus.disabled = n <= 1; plus.disabled = n >= C.custom_max_times;
      slotsBox.replaceChildren();
      if (!n) { slotsBox.append(h("p", { class: "help", style: "margin:0", text: "Choose how often first, then set the reminder time(s)." })); return; }
      v.times.forEach((slot, i) => {
        const tb = h("button", { type: "button", class: "time-btn" + (slot.time ? "" : " empty"), "aria-label": `Reminder ${i + 1} time: ${slot.time ? t12(slot.time) : "not set"}. Change time` },
          h("span", { html: I.clock }), slot.time ? t12(slot.time) : "Set time");
        tb.onclick = async () => { const t = await pickTime(slot.time); if (t) { slot.time = t; renderSlots(); } };
        const lbl = h("input", { class: "input", type: "text", maxlength: "30", list: listId, value: slot.label, placeholder: "Label (optional), e.g. Morning",
          "aria-label": `Label for reminder ${i + 1} (optional)` });
        lbl.oninput = () => { slot.label = lbl.value; };
        slotsBox.append(h("div", { class: "slot" }, h("span", { class: "n", text: `Reminder ${i + 1}` }), tb, lbl));
      });
    };
    minus.onclick = () => { if (v.times.length > 1) { v.times.length -= 1; renderSlots(); } };
    plus.onclick = () => { if (v.times.length < C.custom_max_times) { v.times.push({ time: "", label: "" }); renderSlots(); } };
    const freq = choiceGroup(C.frequencies, v.frequency, (f) => {
      v.frequency = f;
      if (f === "custom" && !v.times.length) v.times = [{ time: "", label: "" }];
      renderSlots();
    }, "chips grid");
    const timesWrap = h("div", {}, stepper, slotsBox, datalist);
    renderSlots();

    const meal = choiceGroup(C.meal_relations, v.meal_relation, (m) => { v.meal_relation = m; });
    const start = h("input", { class: "input", type: "date", value: v.start_date, min: "2000-01-01" });
    start.oninput = () => { v.start_date = start.value; end.min = start.value; };
    const end = h("input", { class: "input", type: "date", value: v.end_date, min: v.start_date });
    end.oninput = () => { v.end_date = end.value; };
    const clearEnd = h("button", { class: "link", type: "button", text: "No end date", onclick: () => { end.value = ""; v.end_date = ""; } });

    const save = h("button", { class: "btn btn-primary", type: "submit", form: "med-form", text: existing ? "Save changes" : "Save medicine" });
    const form = h("form", { class: "form", id: "med-form", novalidate: true },
      h("div", { class: "form-error", role: "alert" }),
      field({ name: "name", label: "Medicine name", input: name }),
      field({ name: "dose", label: "Prescribed dose", input: dose, help: "Enter the dose exactly as your doctor prescribed it." }),
      field({ name: "frequency", label: "How often?", input: freq }),
      field({ name: "times", label: "Reminder times", input: timesWrap }),
      field({ name: "meal_relation", label: "With meals", optional: true, input: meal }),
      h("div", { class: "grid-2 stack-sm" },
        field({ name: "start_date", label: "Start date", input: start }),
        h("div", {}, field({ name: "end_date", label: "End date", optional: true, input: end }), clearEnd)));

    const clientCheck = () => {
      const e = {};
      if (!v.name.trim()) e.name = "Please enter the medicine name.";
      if (!v.dose.trim()) e.dose = "Please enter the dose exactly as prescribed (for example 500 mg, 10 units or 1 tablet).";
      if (!v.frequency) e.frequency = "Please choose how often you take this medicine.";
      else {
        const missing = v.times.findIndex(t => !t.time);
        if (missing >= 0) e[`times.${missing}`] = v.times.length > 1 ? "Please set every reminder time." : "Please set the reminder time.";
        const set = v.times.map(t => t.time).filter(Boolean);
        if (!e[`times.${missing}`] && new Set(set).size !== set.length) e.times = "Two reminders have the same time. Please choose different times.";
      }
      if (!v.start_date) e.start_date = "Please choose a start date.";
      if (v.end_date && v.start_date && v.end_date < v.start_date) e.end_date = "The end date can't be before the start date.";
      return e;
    };
    let sending = false, close;
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (sending) return;
      const errs = clientCheck();
      if (Object.keys(errs).length) { setErrors(form, errs, "Please check the highlighted fields."); return; }
      setErrors(form, {});
      sending = true; busyBtn(save, true);
      const body = { ...v, times: v.times.map(t => ({ time: t.time, label: t.label.trim() || null })), end_date: v.end_date || null, client_id: clientId };
      const r = existing ? await api("PUT", `/api/me/medicines/${existing.id}`, body) : await api("POST", "/api/me/medicines", body);
      sending = false; busyBtn(save, false);
      if (r.ok) { close(); toast(existing ? `${v.name.trim()} updated. Future reminders use the new times.` : `${v.name.trim()} added. Reminders are on.`); loadMeds(); return; }
      if (r.status === 401) { close(); route(); return; }
      setErrors(form, r.data.errors || {}, r.data.message);
    };
    close = sheet(existing ? "Edit medicine" : "Add a medicine", form,
      [h("button", { class: "btn btn-secondary", type: "button", onclick: () => close(), text: "Cancel" }), save]);
  }

  // clock-style time picker (like a phone's alarm clock): hour, then minutes, with AM / PM
  function pickTime(initial) {
    return new Promise((resolve) => {
      let [hh, mm] = (initial || "08:00").split(":").map(Number);
      let h12 = (hh + 11) % 12 + 1, pm = hh >= 12, mode = "h", done = false, close;
      const hBtn = h("button", { type: "button", "aria-label": "Hour" }), mBtn = h("button", { type: "button", "aria-label": "Minutes" });
      const am = h("button", { type: "button", text: "AM" }), pmB = h("button", { type: "button", text: "PM" });
      const face = h("div", { class: "face", role: "group" });
      const fine = h("div", { class: "fine" });
      const read = h("div", { class: "clock-read" }, h("div", { class: "hm" }, hBtn, h("span", { class: "colon", text: ":" }), mBtn), h("div", { class: "ampm" }, am, pmB));
      const draw = () => {
        hBtn.textContent = String(h12).padStart(2, "0"); mBtn.textContent = String(mm).padStart(2, "0");
        hBtn.setAttribute("aria-pressed", String(mode === "h")); mBtn.setAttribute("aria-pressed", String(mode === "m"));
        am.setAttribute("aria-pressed", String(!pm)); pmB.setAttribute("aria-pressed", String(pm));
        face.setAttribute("aria-label", mode === "h" ? "Choose the hour" : "Choose the minutes");
        face.replaceChildren();
        const val = mode === "h" ? h12 % 12 : mm / 5;
        const hand = h("div", { class: "hand", style: `top:12%;height:38%;margin-left:-1px;transform:rotate(${val * 30}deg)` });
        face.append(hand, h("div", { class: "hub" }));
        for (let i = 0; i < 12; i++) {
          const n = mode === "h" ? (i === 0 ? 12 : i) : i * 5, a = i * Math.PI / 6;
          const on = mode === "h" ? n === h12 : n === mm;
          const b = h("button", { type: "button", "aria-pressed": String(on), text: mode === "h" ? String(n) : String(n).padStart(2, "0"),
            "aria-label": mode === "h" ? `${n} o'clock` : `${n} minutes`, style: `left:${50 + 38 * Math.sin(a)}%;top:${50 - 38 * Math.cos(a)}%` });
          b.onclick = () => { if (mode === "h") { h12 = n; mode = "m"; } else mm = n; draw(); };
          face.append(b);
        }
        fine.replaceChildren();
        if (mode === "m") {
          fine.append(h("button", { type: "button", text: "− 1 min", onclick: () => { mm = (mm + 59) % 60; draw(); } }),
            h("button", { type: "button", text: "+ 1 min", onclick: () => { mm = (mm + 1) % 60; draw(); } }));
        }
      };
      hBtn.onclick = () => { mode = "h"; draw(); }; mBtn.onclick = () => { mode = "m"; draw(); };
      am.onclick = () => { pm = false; draw(); }; pmB.onclick = () => { pm = true; draw(); };
      draw();
      const finish = (val) => { if (done) return; done = true; close(); resolve(val); };
      const ok = h("button", { class: "btn btn-primary", type: "button", text: "OK",
        onclick: () => finish(`${String((h12 % 12) + (pm ? 12 : 0)).padStart(2, "0")}:${String(mm).padStart(2, "0")}`) });
      const box = h("div", { class: "sheet2 dialog clock-dlg", role: "dialog", "aria-modal": "true", "aria-label": "Set reminder time" },
        h("header", {}, h("h2", { text: "Set reminder time" })),
        h("div", { class: "body2" }, read, face, fine),
        h("footer", {}, h("button", { class: "btn btn-secondary", type: "button", text: "Cancel", onclick: () => finish(null) }), ok));
      close = overlay(box, { center: true, onclose: () => { if (!done) { done = true; resolve(null); } } });
    });
  }

  // ================================================================ in-app reminders
  // The backend scheduler decides when a reminder is due and sends it on
  // WhatsApp. While the app is open it also shows it here (polled; the
  // reminder does not depend on this page being open).
  const reminderSeen = new Set();
  let reminderOpen = false;
  const reminderQueue = [];
  async function pollReminders() {
    if (!S.token || !S.me || document.hidden) return;
    const r = await api("GET", "/api/me/reminders/due");
    if (!r.ok) return;
    for (const rm of r.data.reminders) if (!reminderSeen.has(rm.id)) { reminderSeen.add(rm.id); reminderQueue.push(rm); }
    showReminder();
  }
  function showReminder() {
    if (reminderOpen || !reminderQueue.length) return;
    const rm = reminderQueue.shift();
    reminderOpen = true;
    let close;
    const done = async () => { close(); };
    const box = h("div", { class: "sheet2 dialog reminder-dlg", role: "alertdialog", "aria-modal": "true", "aria-label": "Medicine reminder" },
      h("div", { class: "body2", style: "text-align:center" },
        h("div", { class: "dlg-ic", style: "margin:0 auto 12px", html: I.pill }),
        h("div", { class: "rm-time", text: `Medicine reminder · ${rm.time_12h}` }),
        h("div", { class: "rm-name", text: rm.medicine_name }),
        h("div", { class: "rm-dose", text: rm.dose }),
        h("p", { class: "rm-msg", text: "It's time for your medicine. Please take it as your doctor prescribed." })),
      h("footer", {}, h("button", { class: "btn btn-primary", type: "button", text: "OK", onclick: done })));
    close = overlay(box, { center: true, persist: true, onclose: () => {
      api("POST", `/api/me/reminders/${rm.id}/shown`);
      reminderOpen = false; setTimeout(showReminder, 250);
    } });
  }

  // ================================================================ router
  const screen = document.getElementById("screen");
  const chatEl = document.getElementById("chat");
  const ROUTES = { "": viewHome, profile: viewProfile, "profile/setup": viewProfileForm, "profile/edit": viewProfileForm,
                   sugar: viewSugar, medicines: viewMedicines };
  const TITLES = { "": "DiaCare by Shalamar Hospital", profile: "Profile · DiaCare", "profile/setup": "Set up your profile · DiaCare",
                   "profile/edit": "Edit profile · DiaCare", sugar: "Track Your Blood Sugar · DiaCare", medicines: "Medicine Management · DiaCare",
                   guidance: "Diabetes Care Guidance · DiaCare" };
  function route() {
    const path = location.hash.replace(/^#\/?/, "").replace(/\/$/, "");
    closeOverlays();
    document.title = TITLES[path] || TITLES[""];
    if (path === "guidance") {
      screen.hidden = true; chatEl.hidden = false;
      if (window.DiaChat) window.DiaChat.open();
      return;
    }
    if (window.DiaChat) window.DiaChat.leave();
    chatEl.hidden = true; screen.hidden = false;
    const view = ROUTES[path] || viewHome;
    screen.replaceChildren(topbar(path), view(path));
    window.scrollTo(0, 0);
    if (view === viewSugar && S.me) loadSugar();
    if (view === viewMedicines && S.me) loadMeds();
  }

  async function boot() {
    S.token = loadToken();
    const cfg = await api("GET", "/api/app-config");
    S.cfg = cfg.ok ? cfg.data : null;
    if (!S.cfg) {
      screen.replaceChildren(topbar(), page(h("div", { class: "card empty" }, h("div", { class: "ill", html: I.info }),
        h("h3", { text: "DiaCare couldn't load" }), h("p", { text: cfg.data.message }),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => location.reload(), text: "Try again" }))));
      return;
    }
    if (S.token) {
      const r = await api("GET", "/api/me");
      S.me = r.ok ? r.data.profile : null;
      if (!r.ok && r.status !== 401) toast("We couldn't load your profile just now. Please refresh.", I.info);
    }
    window.addEventListener("hashchange", route);
    route();
    pollReminders();
    setInterval(pollReminders, 30000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) pollReminders(); });
  }
  boot();
})();
