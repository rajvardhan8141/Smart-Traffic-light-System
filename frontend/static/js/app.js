/* Shared client: API helper, toasts, real-time state (Socket.IO with HTTP-polling fallback), junction renderer. */
const STMS = {state: null, listeners: [], lastRx: 0};
const LEVEL_COLOR = {"LOW": "#22c55e", "MEDIUM": "#facc15", "HIGH": "#fb923c", "VERY HIGH": "#ef4444"};
const SIG_COLOR = {GREEN: "#22c55e", YELLOW: "#facc15", RED: "#ef4444"};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

function toast(msg, type = "info") {
  const c = {success: "text-bg-success", danger: "text-bg-danger", info: "text-bg-primary", warning: "text-bg-warning"}[type] || "text-bg-primary";
  const el = document.createElement("div");
  el.className = `toast align-items-center border-0 ${c}`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${msg}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  $("#toasts").appendChild(el);
  const t = new bootstrap.Toast(el, {delay: 3500}); t.show();
  el.addEventListener("hidden.bs.toast", () => el.remove());
}

async function api(path, opts = {}) {
  try {
    if (opts.json) { opts.method = opts.method || "POST"; opts.headers = {"Content-Type": "application/json"}; opts.body = JSON.stringify(opts.json); }
    const r = await fetch("/api" + path, opts);
    const data = await r.json();
    if (!r.ok || data.ok === false) throw new Error(data.error || r.statusText);
    return data;
  } catch (e) { if (!opts.quiet) toast(e.message || "Request failed", "danger"); throw e; }
}
const post = (p, json) => api(p, {json});
function busy(btn, on) { btn.disabled = on; btn.classList.toggle("loading", on); }

const get = (o, path) => path.split(".").reduce((a, k) => (a == null ? a : a[k]), o);
STMS.onState = fn => { STMS.listeners.push(fn); if (STMS.state) fn(STMS.state); };

function lvlBadge(l) { return `<span class="lvl lvl-${l.replace(" ", "_")}">${l}</span>`; }
function sigBadge(s) { return `<span class="sig sig-${s}">${s}</span>`; }

function applyState(s) {
  STMS.state = s; STMS.lastRx = Date.now();
  $$("[data-bind]").forEach(el => { const v = get(s, el.dataset.bind); el.textContent = v == null ? "∞" : v; });
  $("#top-mode").textContent = s.signal.mode.toUpperCase();
  $("#top-status").textContent = "System " + s.system.status;
  $("#top-dot").classList.remove("off");
  const e = s.signal.emergency;
  $("#emg-banner").style.display = e.active ? "block" : "none";
  if (e.active) $("#emg-text").textContent = `Green corridor for ${e.road} Road (${e.method})`;
  STMS.listeners.forEach(fn => fn(s));
}

function connect() {
  fetch("/api/state").then(r => r.json()).then(applyState).catch(() => {});
  if (typeof io !== "undefined") { const sock = io(); sock.on("state", applyState); }
  setInterval(() => {   // polling fallback if no push received
    if (Date.now() - STMS.lastRx > 1500)
      fetch("/api/state").then(r => r.json()).then(applyState).catch(() => { $("#top-dot").classList.add("off"); $("#top-status").textContent = "Disconnected"; });
  }, 1000);
}
setInterval(() => { $("#clock").textContent = new Date().toLocaleTimeString(); }, 1000);

/* ---------- four-way junction renderer ---------- */
function initJunction(el) {
  const R = {North: [210, 70, 0], South: [210, 350, 180], East: [350, 210, 90], West: [70, 210, 270]};
  let h = `<svg viewBox="0 0 420 420"><rect width="420" height="420" rx="14" fill="#0e1a30"/>
  <rect x="165" y="0" width="90" height="420" fill="#2b3447"/><rect x="0" y="165" width="420" height="90" fill="#2b3447"/>
  <line x1="210" y1="0" x2="210" y2="165" stroke="#6b7a96" stroke-dasharray="8 8"/><line x1="210" y1="255" x2="210" y2="420" stroke="#6b7a96" stroke-dasharray="8 8"/>
  <line x1="0" y1="210" x2="165" y2="210" stroke="#6b7a96" stroke-dasharray="8 8"/><line x1="255" y1="210" x2="420" y2="210" stroke="#6b7a96" stroke-dasharray="8 8"/>
  <circle id="jc-ring" cx="210" cy="210" r="46" fill="none" stroke="#ef4444" stroke-width="3" opacity="0"/>
  <text id="jc-time" x="210" y="218" fill="#2dd4bf" font-size="24" font-weight="700" text-anchor="middle">--</text>`;
  const pos = {North: [262, 20], South: [112, 310], East: [330, 262], West: [20, 112]};
  for (const r of window.ROADS) {
    const [x, y] = pos[r];
    h += `<g><rect x="${x}" y="${y}" width="${r==='North'||r==='South'?38:80}" height="${r==='North'||r==='South'?80:38}" rx="8" fill="#0a1020" stroke="#34507d"/>`;
    const v = r === "North" || r === "South";
    ["RED", "YELLOW", "GREEN"].forEach((c, i) => { h += `<circle class="lamp-${r}-${c}" cx="${v ? x + 19 : x + 14 + i * 26}" cy="${v ? y + 14 + i * 26 : y + 19}" r="9" fill="#26324a"/>`; });
    h += `<text id="jl-${r}" x="${v ? x + 19 : x + 40}" y="${v ? y + 98 : y + 54}" fill="#8fa3c0" font-size="12" text-anchor="middle">${r[0]}: 0</text></g>`;
  }
  el.innerHTML = h + "</svg>";
}
function updateJunction(el, s) {
  for (const r of window.ROADS) {
    const sig = s.roads[r].signal;
    ["RED", "YELLOW", "GREEN"].forEach(c => { const l = $(`.lamp-${r}-${c}`, el); if (l) { l.setAttribute("fill", c === sig ? SIG_COLOR[c] : "#26324a"); l.style.filter = c === sig ? `drop-shadow(0 0 6px ${SIG_COLOR[c]})` : "none"; } });
    const t = $(`#jl-${r}`, el); if (t) t.textContent = `${r} ${s.roads[r].total} 🚗`;
  }
  const rem = s.signal.remaining; $("#jc-time", el).textContent = rem == null ? "∞" : Math.ceil(rem);
  $("#jc-ring", el).setAttribute("opacity", s.signal.emergency.active ? 1 : 0);
}
document.addEventListener("DOMContentLoaded", connect);
