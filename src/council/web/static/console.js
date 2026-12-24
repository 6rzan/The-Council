/* The console: runs a deliberation over SSE and renders it. Every run keeps its
   events, so earlier runs in the session can be reopened. EventSource + fetch only. */
"use strict";
const COLORS = ["var(--sky)", "var(--amber)", "var(--violet)", "var(--coral)"];
const STAGES = ["recruit", "debate", "factcheck", "synth", "verdict"];
const TERMINAL = new Set(["verdict", "refusal", "clarify", "error", "stopped"]);
const SAMPLE = "Should a mid-size city ban gas leaf blowers by 2030?"; // council/sample.py debates this
const EXAMPLES = [
  SAMPLE,
  "Should public schools ban smartphones during the school day?",
  "Is a four-day work week realistic for small companies?",
  "Should governments fund new nuclear plants or more grid storage?",
];

let sessionId = crypto.randomUUID();
let runs = [];         // every run in this session, oldest first
let viewed = null;     // the run on screen
let live = null;       // { run, source, timer } while a stream is open
let focusName = null;  // panelist whose argument is highlighted
let noticeClosed = false;

const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;
const add = (id, html) => $(id).insertAdjacentHTML("beforeend", html);
const eventsOf = (run, kind) => run.events.filter((e) => e.kind === kind).map((e) => e.d);
const isVerdict = (run) => run.status === "verdict" && !run.sample; // the sample is never context
const verdictOf = (run) => eventsOf(run, "verdict")[0];
const rosterOf = (run) => {
  const fallback = eventsOf(run, "fallback")[0];
  return fallback ? fallback.roster.panelists : eventsOf(run, "recruit").map((d) => d.panelist);
};
const colorFor = (name) => COLORS[Math.max(0, rosterOf(viewed).findIndex((p) => p.name === name)) % COLORS.length];

/* ---------------- stages ---------------- */
function setStage(name) {
  const idx = STAGES.indexOf(name);
  document.querySelectorAll(".step").forEach((el, i) => {
    el.classList.toggle("done", i < idx || name === "all");
    el.classList.toggle("active", i === idx);
  });
}
function pendingText(run) {
  const kinds = run.events.map((e) => e.kind);
  if (kinds.includes("synthesize")) return "Writing the verdict";
  if (kinds.includes("tool_call")) return "Sorting the evidence";
  const roster = rosterOf(run), turns = eventsOf(run, "turn").length;
  if (!roster.length) return "Choosing the experts";
  if (turns >= roster.length * run.rounds) return "Checking claims against Wikipedia";
  return `${roster[turns % roster.length].name} is preparing ${turns < roster.length ? "an opening argument" : "a rebuttal"}`;
}

/* ---------------- event rendering ---------------- */
function panelCard(p) {
  show("panel-sec", true);
  add("panel-cards",
    `<button class="pcard" data-name="${esc(p.name)}" aria-pressed="false" style="--c:${colorFor(p.name)}">
       <span class="name">${esc(p.name)}</span>${p.is_challenger ? '<span class="badge">Challenger</span>' : ""}
       <span class="meta">${esc(p.expertise)}</span><span class="stance">${esc(p.stance)}</span>
       <span class="reason">${esc(p.recruitment_reason)}</span></button>`);
}
function claimRow(c) {
  const link = c.source_url
    ? `<a href="${esc(c.source_url)}" target="_blank" rel="noopener noreferrer">${esc(c.source_title || "Source")}</a>` : "";
  const quote = c.evidence ? `<blockquote>${esc(c.evidence)}</blockquote>` : "";
  add("facts", `<div class="claim"><span class="status ${esc(c.status)}">${esc(c.status)}</span>
    <div>${esc(c.text)} ${link}${quote}</div></div>`);
}
function terminal(kind, title, detail, next) {
  setStage("none");
  $("terminal").className = "terminal " + kind;
  $("terminal").innerHTML = `<b>${esc(title)}</b><p>${esc(detail)}</p>${next ? `<p>${esc(next)}</p>` : ""}`;
}

const RENDER = {
  run_config: () => setStage("recruit"),
  recruit: (d) => { setStage("recruit"); panelCard(d.panelist); },
  fallback: (d) => {
    setStage("recruit");
    $("notice").textContent = "Recruiting failed, so a standard three-person panel stepped in.";
    show("notice", true);
    d.roster.panelists.forEach(panelCard);
  },
  turn: (d) => {
    setStage("debate");
    show("debate-sec", true);
    $("debate-label").textContent = `Debate, round ${d.round} of ${viewed.rounds}`;
    if (!$("debate").querySelector(`[data-round="${Number(d.round)}"]`)) {
      add("debate", `<h3 data-round="${Number(d.round)}">Round ${Number(d.round)}</h3>`);
    }
    add("debate", `<article class="turn" data-name="${esc(d.panelist_name)}" style="--c:${colorFor(d.panelist_name)}">
      <div class="who">${esc(d.panelist_name)}${d.references_prior ? '<span class="tag">rebuttal</span>' : ""}</div>
      <div>${esc(d.content)}</div></article>`);
  },
  tool_call: () => setStage("factcheck"),
  guardrail: () => {},
  synthesize: () => setStage("synth"),
  verdict: (v) => {
    setStage("all");
    const facts = v.fact_checks || [];
    show("facts-sec", facts.length > 0);
    $("facts-count").textContent = `${facts.filter((c) => c.status === "supported").length} of ${facts.length} supported`;
    facts.forEach(claimRow);
    const pct = { high: 100, medium: 60, low: 30 }[v.confidence] || 30;
    const positions = (v.positions || []).map((p) => `<div><dt>${esc(p.label)}</dt><dd>${esc(p.strongest_argument)}</dd></div>`).join("");
    const dissents = (v.dissents || []).map((x) => `<div><dt>${esc(x.panelist_name)}</dt><dd>${esc(x.objection)}</dd></div>`).join("");
    $("verdict").innerHTML =
      `<h2>Verdict</h2><p class="rec">${esc(v.recommendation)}</p>
       <div class="conf"><span>Confidence: <b>${esc(v.confidence)}</b></span><div class="meter"><i style="width:${pct}%"></i></div></div>
       <div class="split"><section><h3>Strongest arguments</h3><dl>${positions}</dl></section>
       ${dissents ? `<section><h3>Still disagrees</h3><dl>${dissents}</dl></section>` : ""}</div>`;
    show("verdict-sec", true);
    show("exports", true);
  },
  refusal: (d) => terminal("refusal", "The Council declined this question", d.reason || "It is out of bounds."),
  clarify: (d) => terminal("clarify", "The Council needs a clearer question", d.question_back || "Could you add more detail?"),
  error: (d) => terminal("error", "This run could not finish", d.detail || "Something went wrong.",
    d.code === "unconfigured" ? "Open Settings to connect a model." : "Check your model settings, then try again."),
  stopped: () => terminal("clarify", "You stopped this run", "Anything that arrived before you stopped is shown below."),
};

function traceRow(e) {
  const d = e.d;
  const actor = d.panelist ? d.panelist.name : d.panelist_name || d.tool || d.rule || d.provider || "";
  const detail = d.reason || d.question_back || d.outcome || d.detail || d.model || (d.round ? `round ${d.round}` : "");
  add("trace", `<div><time>${clock(e.t)}</time><b>${esc(e.kind)}</b><span>${esc(actor)} ${esc(detail)}</span></div>`);
}
function render(e) {
  RENDER[e.kind](e.d);
  traceRow(e);
  $("trace-count").textContent = `${$("trace").childElementCount} events`;
}
function renderStatus() {
  const run = viewed, running = Boolean(live && live.run === run);
  const states = { verdict: "Finished in", refusal: "Declined after", clarify: "Paused after", error: "Failed after", stopped: "Stopped after" };
  const elapsed = running ? Date.now() - run.started : run.elapsed;
  $("run-meta").textContent = `${running ? "Running" : states[run.status]} ${clock(elapsed)}` +
    (run.sample ? " · Sample with scripted text and live Wikipedia checks" : run.model ? ` · ${run.model}` : "") +
    (run.followUp ? " · Follow-up" : "");
  show("pending", running);
  if (running) $("pending").textContent = pendingText(run);
}

/* ---------------- viewing a run ---------------- */
function view(run) {
  viewed = run;
  focusName = null;
  ["panel-cards", "debate", "facts", "verdict", "trace"].forEach((id) => { $(id).innerHTML = ""; });
  ["panel-sec", "debate-sec", "facts-sec", "verdict-sec", "notice", "exports", "terminal"].forEach((id) => show(id, false));
  $("debate-label").textContent = "Debate";
  $("run-question").textContent = run.question;
  setStage("none");
  show("idle", false);
  show("run", true);
  run.events.forEach(render);
  renderStatus();
  renderHistory();
}
function renderHistory() {
  show("history-sec", runs.length > 0);
  const label = { verdict: "Verdict", refusal: "Declined", clarify: "Unclear", error: "Failed", stopped: "Stopped" };
  $("history").innerHTML = runs.map((r, i) =>
    `<li><button data-run="${i}"${r === viewed ? ' aria-current="true"' : ""}><span>${esc(r.question)}</span><em data-status="${esc(r.status)}">${r.sample && r.status === "verdict" ? "Sample" : label[r.status] || "Running"}</em></button></li>`).reverse().join("");
  const prior = runs.filter(isVerdict).length;
  $("followup").textContent = `Builds on ${prior} earlier verdict${prior === 1 ? "" : "s"} from this session.`;
  show("followup", prior > 0);
}
function togglePanelist(name) {
  focusName = focusName === name ? null : name;
  document.querySelectorAll(".pcard").forEach((el) => el.setAttribute("aria-pressed", el.dataset.name === focusName));
  document.querySelectorAll("#debate .turn").forEach((el) => el.classList.toggle("dim", Boolean(focusName) && el.dataset.name !== focusName));
}

/* ---------------- running ---------------- */
function receive(run, kind, d) {
  const e = { kind, d, t: Date.now() - run.started };
  run.events.push(e);
  if (kind === "run_config") run.model = d.model;
  if (TERMINAL.has(kind)) finish(run, kind);
  if (viewed !== run) return;
  render(e);
  renderStatus();
  if (focusName) { const name = focusName; focusName = null; togglePanelist(name); }
  if (kind === "verdict") $("run").scrollIntoView();
  else if (live && prefs.follow) $("pending").scrollIntoView({ block: "end" });
}
function finish(run, status) {
  live.source.close();
  clearInterval(live.timer);
  live = null;
  run.status = status;
  run.elapsed = Date.now() - run.started;
  setRunning(false);
  renderHistory();
  if (status === "error") refreshProviders();
}
function setRunning(on) {
  show("ask", !on);
  show("stop", on);
  $("q").readOnly = on;
  $("new-session").disabled = on;
}
function start(question, sample = false) {
  const run = {
    question, sample, rounds: sample ? 2 : Number(radio("rounds")), panel: Number(radio("panel")), events: [],
    started: Date.now(), status: "running", followUp: !sample && runs.some(isVerdict),
  };
  runs.push(run);
  const query = new URLSearchParams({ question, rounds: run.rounds, panel: run.panel, session_id: sessionId, sample });
  const source = new EventSource(`/api/deliberate/stream?${query}`);
  live = { run, source, timer: setInterval(() => { if (viewed === run) renderStatus(); }, 1000) };
  Object.keys(RENDER).filter((k) => k !== "error" && k !== "stopped").forEach((kind) =>
    source.addEventListener(kind, (e) => receive(run, kind, JSON.parse(e.data))));
  // Server "error" events carry data; a dropped connection fires the same name without any.
  source.addEventListener("error", (e) => {
    if (live && live.run === run) receive(run, "error", e.data ? JSON.parse(e.data) : { detail: "The connection to the server was lost." });
  });
  setRunning(true);
  view(run);
}
function submit(event) {
  if (event) event.preventDefault();
  if (live) return;
  const q = $("q").value.trim();
  if (!q) { $("q").focus(); return; }
  if (!providersData.active) { askForModel(); return; }
  start(q);
}
function newSession() {
  sessionId = crypto.randomUUID();
  runs = [];
  viewed = null;
  $("q").value = "";
  renderHistory();
  onProviders(); // also restores the notice text
}

/* ---------------- export ---------------- */
function toMarkdown(run) {
  const v = verdictOf(run);
  const list = (items, line) => items.length ? items.map((x) => `- ${line(x)}`).join("\n") : "None.";
  return [
    `# ${run.question}`,
    ...(run.sample ? ["*Sample debate with scripted text.*"] : []),
    `**Recommendation (${v.confidence} confidence):** ${v.recommendation}`,
    `## Strongest arguments\n\n${list(v.positions || [], (p) => `**${p.label}:** ${p.strongest_argument}`)}`,
    `## Still disagrees\n\n${list(v.dissents || [], (d) => `**${d.panelist_name}:** ${d.objection}`)}`,
    `## Fact-checks\n\n${list(v.fact_checks || [], (c) => `${c.status}: ${c.text}${c.source_url ? ` ([${c.source_title || "source"}](${c.source_url}))` : ""}`)}`,
    `## Debate\n\n${eventsOf(run, "turn").map((t) => `**${t.panelist_name}, round ${t.round}:** ${t.content}`).join("\n\n")}`,
    "---\n\nGenerated by AI personas with The Council. It may be wrong and is not professional advice.",
  ].join("\n\n") + "\n";
}
function download(name, type, text) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function copyMarkdown() {
  let label = "Copied";
  try { await navigator.clipboard.writeText(toMarkdown(viewed)); } catch (_) { label = "Copy blocked"; }
  $("copy-md").textContent = label;
  setTimeout(() => { $("copy-md").textContent = "Copy"; }, 1600);
}

/* ---------------- page state ---------------- */
function showHome() {
  show("run", Boolean(viewed));
  show("idle", !viewed);
  show("sample", !providersData.active);
  show("getstarted", !providersData.active && !noticeClosed);
}
function setNotice(title, text) {
  $("connect-title").textContent = title;
  $("connect-text").textContent = text;
}
function askForModel() {
  setNotice("Connect a model to debate your question", "Your question stays here while you do.");
  noticeClosed = false;
  showHome();
  $("getstarted").scrollIntoView({ block: "center" });
  $("getstarted-btn").focus();
}
function onProviders() {
  const active = providersData.active;
  $("chip").classList.toggle("off", !active);
  $("chip-provider").textContent = active ? providerName(active.provider) : "No model connected";
  $("chip-model").textContent = active ? active.model : "";
  setNotice("No model is connected", "Connect one in Settings to debate your own questions.");
  showHome();
}
function updateEstimate() {
  // recruit + turns + fact-check (a tool request and a summary) + structuring + synthesis
  $("estimate").textContent = `Uses at least ${radio("rounds") * radio("panel") + 5} model calls.`;
}

function wireConsole() {
  $("bar").onsubmit = submit;
  $("bar").addEventListener("change", updateEstimate);
  $("stop").onclick = () => { if (live) receive(live.run, "stopped", {}); };
  $("new-session").onclick = newSession;
  $("run-sample").onclick = () => { if (!live) start(SAMPLE, true); };
  $("getstarted-close").onclick = () => { noticeClosed = true; showHome(); };
  $("q").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) submit(e); };
  $("examples").innerHTML = EXAMPLES.map((q) => `<button type="button">${esc(q)}</button>`).join("");
  $("examples").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) { $("q").value = b.textContent; $("q").focus(); }
  };
  $("history").onclick = (e) => { const b = e.target.closest("[data-run]"); if (b) view(runs[b.dataset.run]); };
  $("panel-cards").onclick = (e) => { const b = e.target.closest(".pcard"); if (b) togglePanelist(b.dataset.name); };
  $("copy-md").onclick = copyMarkdown;
  $("dl-md").onclick = () => download(`council-${viewed.sample ? "sample" : "verdict"}.md`, "text/markdown", toMarkdown(viewed));
  $("dl").onclick = () => download(`council-${viewed.sample ? "sample" : "verdict"}.json`, "application/json", JSON.stringify(verdictOf(viewed), null, 2));
  document.addEventListener("providers", onProviders);
  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if (e.key === "/" && !typing && !$("settings").open) { e.preventDefault(); $("q").focus(); }
  });
}

wireConsole();
wireSettings();
applyRunDefaults();
refreshProviders();
