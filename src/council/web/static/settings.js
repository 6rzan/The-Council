/* Preferences and the Settings dialog. Loaded in <head> so the theme applies
   before first paint. Preferences live in localStorage; keys never do. */
"use strict";
const $ = (id) => document.getElementById(id);
const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ENTITIES[c]);
const show = (id, on) => $(id).classList.toggle("hidden", !on);
const radio = (name) => document.querySelector(`input[name="${name}"]:checked`).value;
const setRadio = (name, value) => {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) el.checked = true;
};

/* ---------------- preferences ---------------- */
const PREF_KEY = "council.preferences";
const DEFAULTS = { rounds: "2", panel: "3", theme: "dark", size: "medium", follow: true, trace: false };
const prefs = { ...DEFAULTS };
try { Object.assign(prefs, JSON.parse(localStorage.getItem(PREF_KEY) || "{}")); } catch (_) { /* storage blocked */ }

function applyLook() {
  const light = prefs.theme === "light" ||
    (prefs.theme === "system" && matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.theme = light ? "light" : "dark";
  document.documentElement.dataset.size = prefs.size;
}
applyLook();
matchMedia("(prefers-color-scheme: light)").addEventListener("change", applyLook);

function savePref(name, value) {
  prefs[name] = value;
  try { localStorage.setItem(PREF_KEY, JSON.stringify(prefs)); } catch (_) { /* storage blocked */ }
  applyLook();
}
function showPrefs() {
  ["rounds", "panel", "theme", "size"].forEach((n) => setRadio("pref-" + n, prefs[n]));
  $("pref-follow").checked = prefs.follow;
  $("pref-trace").checked = prefs.trace;
}
function applyRunDefaults() {
  setRadio("rounds", prefs.rounds);
  setRadio("panel", prefs.panel);
  $("trace-sec").open = prefs.trace;
  $("bar").dispatchEvent(new Event("change"));
}

/* ---------------- provider state ---------------- */
let providersData = { providers: [], active: null, configured_any: false };
const providerName = (id) => (providersData.providers.find((p) => p.id === id) || { display_name: id }).display_name;
const spec = () => providersData.providers.find((p) => p.id === radio("p-provider"));

function setProviders(data) {
  providersData = data;
  document.dispatchEvent(new Event("providers"));
}
async function refreshProviders() {
  try { setProviders(await (await fetch("/api/providers")).json()); }
  catch (_) { setProviders({ providers: [], active: null, configured_any: false }); }
}

/* ---------------- dialog ---------------- */
function selectTab(name) {
  document.querySelectorAll('#settings [role="tab"]').forEach((t) => {
    const on = t.id === "tab-" + name;
    t.setAttribute("aria-selected", on);
    t.tabIndex = on ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).classList.toggle("hidden", !on);
  });
}
function openSettings(tab = "model") {
  renderProviders();
  showPrefs();
  selectTab(tab);
  $("settings").showModal();
}

function renderProviders() {
  const active = providersData.active;
  const label = (p) => {
    if (active && active.provider === p.id) return "In use";
    return p.key_source === "env" ? "Key in environment" : "";
  };
  $("p-providers").innerHTML = providersData.providers.map((p) =>
    `<label class="provider"><input type="radio" name="p-provider" value="${esc(p.id)}"><span>${esc(p.display_name)}</span><em>${label(p)}</em></label>`).join("");
  setRadio("p-provider", active ? active.provider : (providersData.providers[0] || {}).id);
  $("p-current").textContent = active
    ? `Connected to ${providerName(active.provider)}, using ${active.model}. ${active.source === "ui" ? "Chosen in Settings." : "Set by the environment."}`
    : "No model is connected yet.";
  show("p-forget", Boolean(active && active.source === "ui"));
  show("p-error", false);
  $("p-key").value = "";
  setKeyVisible(false);
  if (providersData.providers.length) onProviderChange();
}
function onProviderChange() {
  const p = spec(), active = providersData.active;
  const current = active && active.provider === p.id ? active.model : "";
  $("p-model").innerHTML = p.curated_models.map((m) => `<option>${esc(m)}</option>`).join("") +
    '<option value="__other__">Another model…</option>';
  const listed = p.curated_models.includes(current || p.default_model);
  $("p-model").value = listed ? current || p.default_model : "__other__";
  $("p-model-custom").value = listed ? "" : current;
  onModelChange();
  show("p-baseurl-field", p.allows_custom_base_url);
  const kept = Boolean(active && active.source === "ui" && active.provider === p.id);
  $("p-key").placeholder = kept ? "Leave empty to keep the current key"
    : p.key_source === "env" ? "Using the key from your environment" : "Paste your key";
  $("p-baseurl").placeholder = kept ? "Leave empty to keep the current address" : "Such as http://localhost:11434/v1";
  show("p-error", false);
}
const onModelChange = () => show("p-model-custom-field", $("p-model").value === "__other__");
function setKeyVisible(on) {
  $("p-key").type = on ? "text" : "password";
  $("p-show").textContent = on ? "Hide" : "Show";
  $("p-show").setAttribute("aria-pressed", on);
}
function showFormError(err) {
  $("p-error").innerHTML = `<b>${esc(err.message)}</b>${esc(err.hint || "")}`;
  show("p-error", true);
}

async function saveSettings(event) {
  event.preventDefault();
  const p = spec();
  const other = $("p-model").value === "__other__";
  const body = { provider: p.id, model: other ? $("p-model-custom").value.trim() : $("p-model").value };
  const key = $("p-key").value.trim();
  if (key) body.api_key = key;
  if (p.allows_custom_base_url) body.base_url = $("p-baseurl").value.trim();
  $("p-save").disabled = true;
  $("p-save").textContent = "Connecting…";
  try {
    const r = await fetch("/api/providers/active", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await r.json();
    if (!r.ok) { showFormError(data.error || { message: "Those settings were not accepted." }); return; }
    await refreshProviders();
    $("settings").close();
  } catch (_) {
    showFormError({ message: "The server did not respond.", hint: "Check that the app is still running." });
  } finally {
    $("p-save").disabled = false;
    $("p-save").textContent = "Save and connect";
  }
}
async function forgetKey() {
  try {
    setProviders(await (await fetch("/api/providers/active", { method: "DELETE" })).json());
    renderProviders();
  } catch (_) { showFormError({ message: "The server did not respond.", hint: "The key was not removed." }); }
}

function wireSettings() {
  const tabs = [...document.querySelectorAll('#settings [role="tab"]')];
  tabs.forEach((t, i) => {
    t.onclick = () => selectTab(t.id.slice(4));
    t.onkeydown = (e) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const next = tabs[(i + step + tabs.length) % tabs.length];
      selectTab(next.id.slice(4));
      next.focus();
    };
  });
  $("open-settings").onclick = $("chip").onclick = $("getstarted-btn").onclick = () => openSettings();
  $("close-settings").onclick = () => $("settings").close();
  $("settings").onclick = (e) => { if (e.target === $("settings")) $("settings").close(); };
  $("settings").onclose = () => { $("p-key").value = ""; setKeyVisible(false); };
  $("p-providers").onchange = onProviderChange;
  $("p-model").onchange = onModelChange;
  $("p-show").onclick = () => setKeyVisible($("p-key").type === "password");
  $("p-forget").onclick = forgetKey;
  $("set-model").onsubmit = saveSettings;
  ["rounds", "panel", "theme", "size"].forEach((n) => document.querySelectorAll(`input[name="pref-${n}"]`)
    .forEach((el) => { el.onchange = () => { savePref(n, el.value); if (n === "rounds" || n === "panel") applyRunDefaults(); }; }));
  $("pref-follow").onchange = (e) => savePref("follow", e.target.checked);
  $("pref-trace").onchange = (e) => { savePref("trace", e.target.checked); $("trace-sec").open = e.target.checked; };
  $("pref-reset").onclick = () => {
    Object.entries(DEFAULTS).forEach(([k, v]) => savePref(k, v));
    showPrefs();
    applyRunDefaults();
  };
}
