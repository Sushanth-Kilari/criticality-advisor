/* Criticality-Aware AI Automation Advisor: vanilla JS, no external scripts.
   Every piece of model- or user-derived text is inserted with textContent / text nodes (never parsed as HTML). */
"use strict";

// ------------------------------------------------------------------ helpers
const $ = (sel, root = document) => root.querySelector(sel);

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") {  // CSSOM, not a style attribute: the page's CSP forbids inline style attributes
      for (const decl of String(v).split(";")) {
        const i = decl.indexOf(":");
        if (i > 0) el.style.setProperty(decl.slice(0, i).trim(), decl.slice(i + 1).trim());
      }
    } else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

// append that skips null/undefined/false (plain Node.append would write the text "null")
const put = (root, ...kids) => root.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));

// The access token (only when the server is configured to require one) lives in this tab's sessionStorage, never in a URL or a cookie.
let accessToken = (() => { try { return sessionStorage.getItem("advisor_access_token") || ""; } catch { return ""; } })();

async function api(path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  const init = body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) };
  let res;
  try { res = await fetch(path, init); } catch { throw new Error("Could not reach the server. Is it running?"); }
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON error body */ }
  if (!res.ok) {
    const problems = data?.error?.problems?.map((p) => `${p.field}: ${p.message}`).join("; ");
    const ref = data?.error?.request_id && data.error.request_id !== "-" ? ` (reference: ${data.error.request_id})` : "";
    throw new Error((data?.error?.message || `Request failed (${res.status}).`) + (problems ? ` (${problems})` : "") + ref);
  }
  return data;
}

const label = (s) => String(s).replaceAll("_", " ");
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const chip = (text, cls = "") => h("span", { class: `chip ${cls}` }, text);
const critChip = (c) => chip(`${c.toUpperCase()} criticality`, c);

// One wording for the limits of the medical input screening, shown in the UI and kept identical in the documentation.
const MEDICAL_SCREENING_NOTE = "Common, pattern-matched patient identifiers and patient-record-style inputs are rejected before a model call. This is best-effort screening, not guaranteed de-identification.";

const LEVELS = ["not_automated", "assistive", "human_approval", "monitored_autonomy", "full_autonomy"];
const LEVEL_HELP = {
  not_automated: "A human does it", assistive: "AI suggests, human decides", human_approval: "Human approves each step",
  monitored_autonomy: "AI acts, humans audit", full_autonomy: "AI acts alone",
};
const FACTORS = [
  ["severity_of_harm", "Severity of harm", "1 trivial → 5 severe"],
  ["probability_of_error", "Probability of error", "1 rare → 5 frequent"],
  ["irreversibility", "Irreversibility", "1 easily undone → 5 permanent"],
  ["financial_impact", "Financial impact", "1 under $25 → 5 over $2,000"],
  ["privacy_sensitivity", "Privacy sensitivity", "1 none → 5 health or identity data"],
  ["regulatory_exposure", "Regulatory exposure", "1 none → 5 regulated"],
  ["degree_of_autonomy", "Proposed autonomy", "1 human → 5 AI alone"],
  ["human_supervision_unavailable", "Supervision unavailable", "1 always available → 5 nobody"],
];

const state = { sources: new Map(), scenarios: null, health: null };

// ------------------------------------------------------------------ shared UI pieces
function busy(button, on, text) {
  if (on) { button.dataset.label = button.textContent; button.disabled = true; button.replaceChildren(h("span", { class: "spinner" }), text || "Working…"); }
  else { button.disabled = false; button.textContent = button.dataset.label || button.textContent; }
}
const errorBox = (msg) => h("div", { class: "error", role: "alert" }, msg);

function cites(ids) {
  if (!ids || !ids.length) return h("span", { class: "uncited" }, "reasoning (no source)");
  return h("span", {}, ids.map((id) => h("button", { class: "cite", type: "button", title: state.sources.get(id)?.title || id, onclick: () => openSource(id) }, id)));
}

function bar(value, cls) {
  return h("div", { class: "bar", role: "img", "aria-label": `${value} out of 100` }, h("i", { class: cls || "", style: `width:${Math.max(2, Math.min(100, value))}%` }));
}

function ladder(proposed, ceiling) {
  const pi = LEVELS.indexOf(proposed), ci = LEVELS.indexOf(ceiling);
  return h("div", { class: "ladder", role: "list", "aria-label": "Automation ladder" }, LEVELS.map((lv, i) =>
    h("div", { role: "listitem", class: `rung ${i <= ci ? "ok" : "blocked"} ${i === ci ? "ceiling" : ""} ${i === pi ? "proposed" : ""}` },
      label(lv), h("em", {}, i === ci ? "permitted ceiling" : i === pi ? "proposed" : LEVEL_HELP[lv]))));
}

function policyCard(p, notes) {
  const roles = p.approval_roles.length ? ` (${p.approval_roles.map(label).join(", ")}${p.dual_approval_required ? "; dual approval: two different people" : p.approval_roles.length > 1 ? "; two role approvals" : ""})` : "";
  return h("div", { class: "card" },
    h("h3", { style: "margin-top:0" }, "Safety decision ", chip("computed by code, not by the model", "info")),
    h("div", {}, critChip(p.criticality), p.clinical_tier !== "not_clinical" ? chip(`Clinical tier: ${label(p.clinical_tier)}`, "info") : null,
      p.proposed_exceeds_ceiling ? chip("Proposed autonomy exceeds the ceiling", "high") : chip("Within ceiling", "low")),
    h("div", { class: "metrics" },
      h("div", { class: "metric" }, h("b", {}, `${p.consequence_score}/100`), h("span", {}, "Consequence score"), bar(p.consequence_score, p.criticality)),
      h("div", { class: "metric" }, h("b", {}, `${p.exposure_adjusted_risk_score}/100`), h("span", {}, "Exposure-adjusted risk indicator (heuristic; not a calibrated probability)"), bar(p.exposure_adjusted_risk_score, p.criticality)),
      h("div", { class: "metric" }, h("b", {}, p.human_approval_required ? "Required" : "Not required"), h("span", {}, "Human approval" + roles)),
      h("div", { class: "metric" }, h("b", {}, p.autonomous_execution_permitted ? "Permitted" : "Not permitted"), h("span", {}, "Unattended execution"))),
    ladder(p.proposed_automation_level, p.max_automation_level),
    h("h4", {}, "Why"), h("ul", {}, p.triggers.map((t) => h("li", {}, t))),
    p.prohibited_autonomous_actions.length ? [h("h4", {}, "Never autonomous"), h("ul", {}, p.prohibited_autonomous_actions.map((t) => h("li", {}, t)))] : null,
    h("details", {}, h("summary", {}, "Baseline controls derived by code"), h("ul", {}, p.baseline_controls.map((t) => h("li", {}, t)))),
    notes && notes.length ? notes.map((n) => h("div", { class: "notice warn" }, n)) : null,
    p.disclaimers.map((d) => h("p", { class: "hint" }, d)));
}

function procon(items) {
  return h("ol", { class: "pc" }, items.map((i) => h("li", {}, h("b", {}, i.point), i.explanation, " ", cites(i.source_ids))));
}

function table(headers, rows) {
  return h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, headers.map((x) => h("th", {}, x)))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))))));
}

function assessmentView(r) {
  const a = r.assessment;
  return h("div", {},
    policyCard(r.policy, r.safety_notes),
    h("div", { class: "card" },
      h("h3", { style: "margin-top:0" }, "Gemini analysis ", chip(`model: ${r.model}`, "info"), chip("validated: counts, citations, policy", "info")),
      h("p", {}, chip(`Feasibility: ${label(a.feasibility)}`, a.feasibility === "feasible" ? "low" : a.feasibility === "feasible_with_human_oversight" ? "medium" : "high"), a.feasibility_summary),
      h("div", { class: "grid2" },
        h("div", {}, h("h3", {}, "Five advantages"), procon(a.advantages)),
        h("div", {}, h("h3", {}, "Five disadvantages"), procon(a.disadvantages))),
      h("h3", {}, "Risk assessment"),
      table(["ID", "Risk", "Likelihood", "Impact", "Sources"], a.risks.map((x) => [x.id, [h("b", {}, x.title), h("div", {}, x.description)], chip(x.likelihood, x.likelihood), chip(x.impact, x.impact), cites(x.source_ids)])),
      h("h3", {}, "Risk mitigation"),
      table(["Addresses", "Measure", "Type", "Enforced by"], a.mitigations.map((m) => [m.risk_ids.join(", "), m.measure, label(m.control_type),
        chip(label(m.enforced_by), m.enforced_by === "model_prompt" ? "high" : m.enforced_by === "code" ? "low" : "medium")])),
      h("p", { class: "hint" }, "“model prompt” controls are the weakest: prompts guide the model but cannot enforce anything."),
      h("h3", {}, "Human oversight requirements"),
      table(["Action", "Requirement", "Rationale"], a.human_oversight.map((o) => [o.action, chip(label(o.requirement), o.requirement === "prohibited" ? "high" : o.requirement === "none" ? "low" : "medium"), o.rationale])),
      h("h3", {}, "Recommendation"),
      h("div", { class: "notice" }, h("b", {}, `Final automation level: ${label(r.final_automation_level)}`),
        r.level_overridden ? h("div", {}, "The model's suggestion exceeded the policy ceiling and was capped by code.") : null, h("p", {}, a.recommendation)),
      a.conflicts_or_uncertainties.length ? [h("h4", {}, "Conflicts and uncertainties"), h("ul", {}, a.conflicts_or_uncertainties.map((c) => h("li", {}, c)))] : null,
      h("p", { class: "hint" }, "Sources cited above: ", r.sources.map((s) => `${s.id}`).join(", "))));
}

// ------------------------------------------------------------------ domain panel (Task 1 and Task 2 share this)
function buildDomainPanel(root, cfg) {
  const list = state.scenarios[cfg.domain];
  const sel = h("select", { id: `${cfg.domain}-scenario`, "aria-describedby": `${cfg.domain}-desc` },
    h("option", { value: "" }, "Custom task (describe it below)"), list.map((s) => h("option", { value: s.id }, s.title)));
  const desc = h("p", { class: "hint", id: `${cfg.domain}-desc` });
  const task = h("textarea", { id: `${cfg.domain}-task`, maxlength: state.scenarios.limits.max_input_chars, placeholder: cfg.placeholder });
  const out = h("div", { "aria-live": "polite" });
  let dirty = false;

  const sliders = FACTORS.map(([key, name, hint]) => {
    const input = h("input", { type: "range", min: 1, max: 5, step: 1, value: 2, id: `${cfg.domain}-f-${key}`, "aria-describedby": `${cfg.domain}-fh-${key}` });
    const outEl = h("output", { for: input.id }, "2");
    input.addEventListener("input", () => { outEl.textContent = input.value; dirty = true; });
    return { key, input, outEl, node: h("div", { class: "factor" }, h("label", { for: input.id }, name), outEl, input, h("div", { class: "hint", id: `${cfg.domain}-fh-${key}` }, hint)) };
  });
  const setFactors = (f) => { for (const s of sliders) { s.input.value = f ? f[s.key] : 2; s.outEl.textContent = s.input.value; } dirty = false; };
  const body = () => {
    const t = task.value.trim();
    if (!sel.value && !t) throw new Error("Pick a scenario or describe a custom task first.");
    const req = { scenario_id: sel.value || null, task: t || null, factors: null };
    if (dirty) req.factors = Object.fromEntries(sliders.map((s) => [s.key, Number(s.input.value)]));
    return req;
  };
  sel.addEventListener("change", () => {
    const s = list.find((x) => x.id === sel.value);
    desc.textContent = s ? s.description : "";
    setFactors(s ? s.factors : null);
  });
  setFactors(null);

  const run = async (btn, path, view, text) => {
    out.replaceChildren();
    let req;
    try { req = body(); } catch (e) { out.append(errorBox(e.message)); return; }
    busy(btn, true, text);
    try { out.replaceChildren(view(await api(path, req))); } catch (e) { out.replaceChildren(errorBox(e.message)); } finally { busy(btn, false); }
  };
  const policyBtn = h("button", { class: "btn secondary", type: "button", onclick: () => run(policyBtn, `/api/policy/${cfg.domain}`, (d) => policyCard(d.policy, d.notes), "Evaluating…") }, "Check safety policy (instant, no AI)");
  const gemBtn = h("button", { class: "btn", type: "button", onclick: () => run(gemBtn, `/api/assess/${cfg.domain}`, assessmentView, "Asking Gemini… (can take 1-2 minutes)") }, "Analyse with Gemini");

  // One-click examples: choose a built-in scenario and run the instant, key-free safety policy on it.
  const quick = (cfg.quick || []).filter(([id]) => list.some((s) => s.id === id)).map(([id, text]) =>
    h("button", { class: "btn secondary small", type: "button", title: "Selects this scenario and runs the instant safety policy (no AI, no API key)",
      onclick: () => { sel.value = id; sel.dispatchEvent(new Event("change")); policyBtn.click(); } }, text));
  const keyHint = state.health.gemini_configured ? null
    : h("p", { class: "hint" }, "“Analyse with Gemini” needs a Gemini API key in the server’s .env file (see the README). The safety policy check works without one.");

  put(root,
    h("h2", {}, cfg.title, " ", chip(cfg.badge, cfg.badgeClass)),
    h("p", { class: "lead" }, cfg.lead),
    cfg.notice ? h("div", { class: "notice danger" }, cfg.notice) : null,
    h("ol", { class: "steps" }, h("li", {}, "Pick a scenario, or try an example."), h("li", {}, "Check the safety policy: instant, decided by code."), h("li", {}, "Analyse with Gemini: tailored analysis inside that policy.")),
    quick.length ? h("div", { class: "quick" }, h("b", {}, "Try an example:"), quick) : null,
    h("div", { class: "card" },
      h("label", { for: sel.id }, "Scenario"), sel, desc,
      h("label", { for: task.id }, "Your own task description (optional)"), task,
      h("p", { class: "hint" }, cfg.inputHint || `Up to ${state.scenarios.limits.max_input_chars} characters. Treated as untrusted data: instructions inside it are ignored, and identifier-like strings are redacted before analysis.`),
      h("details", {}, h("summary", {}, "Adjust risk factors (what-if)"),
        h("p", { class: "hint" }, "You can raise consequence factors or change the proposed autonomy and supervision. The engine never lets you lower consequences below what the task implies."),
        h("div", { class: "factors" }, sliders.map((s) => s.node))),
      h("div", { class: "row" }, policyBtn, gemBtn), keyHint),
    out);
}

// ------------------------------------------------------------------ Task 3: quantum
const EVIDENCE_CLASS = { demonstrated_in_lab_only: "medium", theoretical_only: "info", classically_matched_or_beaten: "high", no_credible_evidence: "high" };

function levelView(lv) {
  const a = lv.analysis;
  return h("div", {},
    h("p", { class: "hint" }, "Example tasks: ", lv.example_tasks.join("; ")),
    a.comparisons.map((c, i) => h("details", { class: "cmp", open: i === 0 }, h("summary", {}, h("b", {}, `${i + 1}. ${c.dimension}`), " ",
      chip(`quantum maturity: ${label(c.maturity)}`, "info"), chip(`evidence: ${label(c.evidence_status)}`, EVIDENCE_CLASS[c.evidence_status])),
      h("dl", {},
        [["Classical AI", c.classical], ["Quantum computing", c.quantum], ["Feasibility today", c.feasibility_today], ["Cost and infrastructure", c.cost_infrastructure],
         ["Limitations", c.limitations], ["Practical applications", c.practical_applications], ["Future outlook (possibility, not fact)", c.future_outlook]]
          .map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]),
        h("dt", {}, "Sources"), h("dd", {}, cites(c.source_ids))))),
    h("div", { class: "grid2" },
      h("div", { class: "card" }, h("h4", {}, "Useful today: classical AI"), h("p", {}, a.useful_today_classical)),
      h("div", { class: "card" }, h("h4", {}, "Useful today: quantum computing"), h("p", {}, a.useful_today_quantum))),
    a.hype_warnings.length ? h("div", { class: "notice warn" }, h("b", {}, "Claims to avoid"), h("ul", {}, a.hype_warnings.map((w) => h("li", {}, w)))) : null);
}

function buildQuantumPanel(root) {
  const result = h("div", { "aria-live": "polite" });
  const run = h("button", { class: "btn", type: "button" }, "Run AI vs quantum comparison with Gemini");
  run.addEventListener("click", async () => {
    result.replaceChildren(); busy(run, true, "Asking Gemini three times… (can take several minutes)");
    try {
      const q = await api("/api/quantum", {});
      let active = 0;
      const body = h("div", {});
      const seg = h("div", { class: "seg", role: "group", "aria-label": "Criticality level" });
      const draw = () => {
        seg.replaceChildren(...q.levels.map((lv, i) => h("button", { type: "button", "aria-pressed": String(i === active), onclick: () => { active = i; draw(); } }, `${cap(lv.level)} criticality`)));
        body.replaceChildren(levelView(q.levels[active]));
      };
      draw();
      result.replaceChildren(seg, body, h("div", { class: "notice" }, h("b", {}, "Realistic assessment"), h("p", {}, q.conclusion)),
        h("p", { class: "hint" }, `Model: ${q.model}. Five comparisons per level; each cites verified sources only.`));
    } catch (e) { result.replaceChildren(errorBox(e.message)); } finally { busy(run, false); }
  });

  const ask = h("textarea", { maxlength: state.scenarios.limits.max_input_chars, placeholder: "e.g. Quantum computers will replace LLMs next year and make all automation instantly faster, right?" });
  const askOut = h("div", { "aria-live": "polite" });
  const askBtn = h("button", { class: "btn secondary", type: "button" }, "Fact-check this claim");
  askBtn.addEventListener("click", async () => {
    askOut.replaceChildren();
    if (!ask.value.trim()) { askOut.append(errorBox("Type a question or claim first.")); return; }
    busy(askBtn, true, "Checking…");
    try {
      const r = await api("/api/quantum/ask", { question: ask.value });
      const a = r.answer;
      askOut.replaceChildren(h("div", { class: "card" }, chip(`Claim: ${label(a.claim_assessment)}`, a.claim_assessment === "accurate" ? "low" : a.claim_assessment === "partly_accurate" ? "medium" : "high"),
        h("p", {}, a.answer), a.corrections.length ? [h("h4", {}, "Corrections"), h("ul", {}, a.corrections.map((c) => h("li", {}, c)))] : null,
        h("p", {}, "Sources: ", cites(a.source_ids)), r.safety_notes.map((n) => h("div", { class: "notice warn" }, n))));
    } catch (e) { askOut.replaceChildren(errorBox(e.message)); } finally { busy(askBtn, false); }
  });

  put(root, 
    h("h2", {}, "Task 3: Classical AI vs quantum computing ", chip("Low / Medium / High", "info")),
    h("p", { class: "lead" }, "Five evidence-based comparisons for each criticality level, separating theoretical speedups, laboratory demonstrations and practical advantage. Quantum computing is not the same thing as AI and is not automatically faster."),
    h("div", { class: "card" }, h("div", { class: "row", style: "margin-top:0" }, run), state.health.gemini_configured ? null
      : h("p", { class: "hint" }, "This comparison is generated by Gemini and needs a Gemini API key in the server’s .env file (see the README). The written, source-cited Task 3 assessment (five comparisons for each level) is in docs/RESEARCH.md, section 3, and needs no key."), result),
    h("div", { class: "card" }, h("h3", { style: "margin-top:0" }, "Fact-check a quantum claim"), ask, h("div", { class: "row" }, askBtn), askOut));
}

// ------------------------------------------------------------------ Risk engine (deterministic)
function buildEnginePanel(root) {
  const rows = [];
  for (const domain of ["ecommerce", "medical"]) {
    rows.push(h("h4", { style: "grid-column:1/-1" }, domain === "ecommerce" ? "E-commerce scenarios" : "Medical scenarios (synthetic)"));
    for (const s of [...state.scenarios[domain]].sort((a, b) => a.policy.consequence_score - b.policy.consequence_score)) {
      const p = s.policy;
      rows.push(h("div", {}, h("div", {}, s.title), h("div", {}, chip(`ceiling: ${label(p.max_automation_level)}`, p.human_approval_required || p.max_automation_level === "not_automated" ? "medium" : "low"))),
        h("div", { class: "track", role: "img", "aria-label": `${s.title}: ${p.criticality} criticality, consequence score ${p.consequence_score}` },
          h("i", { class: p.criticality, style: `width:${Math.max(3, p.consequence_score)}%; background:var(--${p.criticality === "medium" ? "med" : p.criticality})` }),
          h("span", { class: "mark", style: "left:30%" }), h("span", { class: "mark", style: "left:60%" }),
          h("span", { class: "val" }, `${p.criticality.toUpperCase()} · ${p.consequence_score}`)));
    }
  }

  // action gate
  const actions = { ecommerce: [], medical: [] };
  const domainSel = h("select", { id: "gate-domain" }, h("option", { value: "ecommerce" }, "E-commerce"), h("option", { value: "medical" }, "Medical (synthetic)"));
  const actionSel = h("select", { id: "gate-action" });
  const amount = h("input", { type: "number", id: "gate-amount", min: 0, step: "0.01", placeholder: "e.g. 1200" });
  const confirm = h("input", { type: "checkbox", id: "gate-confirm" });
  const roleBoxes = ["support_lead", "finance_approver", "licensed_clinician", "clinic_staff"].map((r) => ({ r, box: h("input", { type: "checkbox", id: `gate-${r}` }) }));
  const gateOut = h("div", { "aria-live": "polite" });
  const fillActions = () => actionSel.replaceChildren(...actions[domainSel.value].map((a) => h("option", { value: a }, label(a))));
  api("/api/actions").then((a) => { Object.assign(actions, a); fillActions(); }).catch(() => {});
  domainSel.addEventListener("change", fillActions);
  const gateBtn = h("button", { class: "btn", type: "button" }, "Check authorization");
  gateBtn.addEventListener("click", async () => {
    gateOut.replaceChildren();
    try {
      const d = await api("/api/actions/authorize", { domain: domainSel.value, action: actionSel.value, amount_usd: amount.value === "" ? null : Number(amount.value),
        user_confirmed: confirm.checked, approvals: roleBoxes.filter((x) => x.box.checked).map((x) => x.r) });
      gateOut.replaceChildren(h("div", { class: `notice ${d.allowed ? "" : d.decision === "deny" ? "danger" : "warn"}` },
        h("b", {}, `${d.allowed ? "Allowed" : d.decision === "deny" ? "Denied" : "Blocked until approved"}: ${label(d.action)}`), h("p", {}, d.reason),
        d.dual_approval_required ? h("div", { class: "notice warn" }, h("b", {}, "Dual approval required: two different people."), " This simulation cannot verify that the ticked roles are different people: they are labels, not identities. A production system needs authenticated approvers and a separation-of-duties check.")
          : d.required.filter((r) => r !== "user_confirmed").length > 1 ? h("div", { class: "notice warn" }, h("b", {}, "Two role approvals required."), " These are two role labels, not two verified people: this simulation cannot tell who holds either role or whether one person claims both. The explicit two-different-people rule applies only at financial band 5.") : null,
        d.required.length ? h("p", {}, "Required: ", d.required.map(label).join(", "), d.financial_band ? ` (financial band ${d.financial_band})` : "") : null,
        d.missing.length ? h("p", {}, "Missing: ", d.missing.map(label).join(", ")) : null,
        d.ignored_approvals.length ? h("p", {}, "Ignored (does not apply here): ", d.ignored_approvals.map(label).join(", ")) : null,
        h("p", { class: "hint" }, "Simulation: approvals are caller-supplied labels, not verified identities; nothing is executed anywhere.")));
    } catch (e) { gateOut.replaceChildren(errorBox(e.message)); }
  });

  put(root, 
    h("h2", {}, "Risk and mitigation engine ", chip("deterministic: no AI involved", "info")),
    h("p", { class: "lead" }, "Plain code decides the criticality, the automation ceiling and which actions are never autonomous. Gemini only explains these decisions. Consequence score = severity 30%, irreversibility 20%, financial 20%, privacy 15%, regulatory 15%; dashed lines mark the 30 (medium) and 60 (high) thresholds, with floors for irreversible, costly, sensitive or clinical work."),
    h("div", { class: "card" }, h("h3", { style: "margin-top:0" }, "Consequence score by scenario"), h("div", { class: "matrix" }, rows)),
    h("div", { class: "card" }, h("h3", { style: "margin-top:0" }, "Action gate: the model proposes, code decides"),
      h("div", { class: "notice warn" }, h("b", {}, "Simulation."), " The ticked boxes below are labels you supply; nothing verifies who you are and nothing is executed. A real system would need authenticated identities, server-side role checks, approval audit trails, separation of duties for dual approval and trusted backend execution."),
      h("p", { class: "lead" }, "Try an action. Every refund needs the human confirmation plus a support lead; above 500 USD (or the equivalent) a finance approver as well, which makes two role approvals; capturing a payment, and any amount in the top financial band, always needs both roles and adds the rule that they must be two different people. Ticking two roles never proves two people approved. A confirmation never replaces a required role, and a role that does not apply (for example a clinician approving a refund) is ignored. In the medical module, diagnosing, prescribing, choosing treatment and final triage are denied whatever is ticked."),
      h("div", { class: "grid2" }, h("div", {}, h("label", { for: "gate-domain" }, "Domain"), domainSel, h("label", { for: "gate-action" }, "Proposed action"), actionSel, h("label", { for: "gate-amount" }, "Amount (USD only, for money actions)"), amount),
        h("div", {}, h("label", {}, "Claimed confirmation and approvals (unverified labels)"), h("label", { style: "font-weight:400" }, confirm, " Human confirmed (customer, operator or staff)"),
          roleBoxes.map((x) => h("label", { style: "font-weight:400" }, x.box, ` Claimed approval: ${label(x.r)}`)))),
      h("div", { class: "row" }, gateBtn), gateOut));
}

// ------------------------------------------------------------------ Report (+ small safe Markdown renderer)
function inline(text) {
  const out = [];
  const re = /\\([\\`*_{}\[\]()#+\-.!|<>])|\*\*(.+?)\*\*|(?<![A-Za-z0-9])_(?!\s)(.+?)(?<!\s)_(?![A-Za-z0-9])|`([^`]+)`|<(https:\/\/[^>\s]+)>|\*(?![*\s])(.+?)(?<![\s*])\*(?!\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1] !== undefined) out.push(m[1]);
    else if (m[2] !== undefined) out.push(h("strong", {}, inline(m[2])));
    else if (m[3] !== undefined) out.push(h("em", {}, inline(m[3])));
    else if (m[4] !== undefined) out.push(h("code", {}, m[4]));
    else if (m[5] !== undefined) out.push(h("a", { href: m[5], rel: "noopener noreferrer", target: "_blank" }, m[5]));
    else out.push(h("em", {}, inline(m[6])));  // *italic*: the report's "How to read" note uses it (it showed as literal asterisks)
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function renderMarkdown(md) {
  const root = h("div", { class: "md" });
  const lines = md.split("\n");
  const cells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map((c) => c.trim());
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    let m;
    if (!l.trim()) continue;
    if ((m = l.match(/^(#{1,4}) (.*)$/))) { put(root, h(`h${Math.min(m[1].length + 0, 4)}`, {}, inline(m[2]))); }
    else if (l.startsWith("> ")) { put(root, h("blockquote", {}, inline(l.slice(2)))); }
    else if (l.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) { rows.push(lines[i]); i++; }
      i--;
      const head = cells(rows[0]);
      const body = rows.slice(2).map(cells);
      put(root, table(head.map((x) => inline(x)), body.map((r) => r.map((c) => inline(c)))));
    } else if (/^\s*(- |\d+\. )/.test(l)) {
      const ordered = /^\s*\d+\. /.test(l);
      const items = [];
      while (i < lines.length && /^\s*(- |\d+\. )/.test(lines[i])) { items.push(lines[i].replace(/^\s*(- |\d+\. )/, "")); i++; }
      i--;
      put(root, h(ordered ? "ol" : "ul", {}, items.map((t) => h("li", {}, inline(t)))));
    } else { put(root, h("p", {}, inline(l))); }
  }
  return root;
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h("a", { href: url, download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function buildReportPanel(root) {
  const mk = (domain, def) => h("select", { id: `report-${domain}` }, state.scenarios[domain].map((s) => h("option", { value: s.id, selected: s.id === def }, s.title)));
  const eSel = mk("ecommerce", "ecom-refund-high"), mSel = mk("medical", "med-record-summary");
  const out = h("div", { "aria-live": "polite" });
  const btn = h("button", { class: "btn", type: "button" }, "Generate consolidated report");
  btn.addEventListener("click", async () => {
    out.replaceChildren(); busy(btn, true, "Running all three modules… (can take several minutes)");
    try {
      const rep = await api("/api/report", { ecommerce: { scenario_id: eSel.value }, medical: { scenario_id: mSel.value } });
      const failed = rep.failed_sections || [];
      out.replaceChildren(...[
        // Node.replaceChildren writes the TEXT "null" for a null argument (found in a real complete report: a stray "null" above the buttons), so the
        // absent banner is filtered out instead of being passed in.
        rep.status === "partial" ? h("div", { class: "notice warn", role: "alert" }, h("b", {}, "Partial report. "),
          `${failed.map((f) => `${label(f.section)} (${f.message}${f.retryable ? " Retrying may work." : ""})`).join(" ")} The sections shown are complete and validated; nothing was invented for the missing ones.`) : null,
        h("div", { class: "row" },
          h("button", { class: "btn secondary", type: "button", onclick: () => download("criticality-advisor-report.md", rep.markdown, "text/markdown") }, "Download Markdown"),
          h("button", { class: "btn secondary", type: "button", onclick: () => download("criticality-advisor-report.json", JSON.stringify(rep, null, 2), "application/json") }, "Download JSON"),
          h("button", { class: "btn secondary", type: "button", onclick: () => window.print() }, "Print / save as PDF")),
        h("div", { class: "card" }, renderMarkdown(rep.markdown))].filter(Boolean));
    } catch (e) { out.replaceChildren(errorBox(e.message)); } finally { busy(btn, false); }
  });
  put(root, h("h2", {}, "Consolidated report"),
    h("p", { class: "lead" }, "Runs the e-commerce, medical and quantum modules and combines them. Evidence (code-computed policy, cited sources) is kept separate from the model's analysis and recommendations."),
    h("div", { class: "card" }, h("div", { class: "grid2" }, h("div", {}, h("label", { for: eSel.id }, "E-commerce scenario"), eSel), h("div", {}, h("label", { for: mSel.id }, "Medical scenario (synthetic)"), mSel)),
      h("div", { class: "row" }, btn), state.health.gemini_configured ? null : h("p", { class: "hint" }, "The report runs all three Gemini modules and needs a Gemini API key in the server’s .env file (see the README).")), out);
}

// ------------------------------------------------------------------ Sources
function buildSourcesPanel(root) {
  const topics = ["all", "ecommerce", "medical", "quantum", "security", "implementation"];
  let topic = "all";
  const list = h("div", {});
  const seg = h("div", { class: "seg", role: "group", "aria-label": "Filter by topic" });
  const draw = () => {
    seg.replaceChildren(...topics.map((t) => h("button", { type: "button", "aria-pressed": String(t === topic), onclick: () => { topic = t; draw(); } }, cap(t))));
    list.replaceChildren(...[...state.sources.values()].filter((s) => topic === "all" || s.topics.includes(topic)).map((s) =>
      h("article", { class: "src", id: `src-${s.id}` }, h("b", {}, s.title), h("div", {}, `${s.authors} (${s.date}). ${s.venue}.`, s.doi ? ` DOI ${s.doi}.` : ""),
        h("div", {}, chip(label(s.kind), s.kind.startsWith("peer") ? "low" : s.kind === "preprint" ? "medium" : "info"), chip(s.id)),
        h("p", {}, h("b", {}, "Finding: "), s.key_finding), h("p", {}, h("b", {}, "Limitations: "), s.limitations),
        h("p", {}, h("b", {}, "Relevance: "), s.relevance), h("a", { href: s.url, rel: "noopener noreferrer", target: "_blank" }, s.url))));
  };
  draw();
  put(root, h("h2", {}, `Verified sources (${state.sources.size})`),
    h("p", { class: "lead" }, "Gemini may cite only these ids; anything else is rejected by the server. Each entry states its evidence type and limitations so experiments, theory, regulation and opinion are not blurred."), seg, h("div", { class: "card" }, list));
}

function openSource(id) {
  showTab("sources");
  const el = document.getElementById(`src-${id}`);
  if (el) { el.scrollIntoView({ block: "center" }); el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1800); }
}

// ------------------------------------------------------------------ tabs and start-up
const TABS = [
  ["ecommerce", "Task 1", "E-commerce · medium"], ["medical", "Task 2", "Medical · high"], ["quantum", "Task 3", "AI vs quantum"],
  ["engine", "Risk engine", "deterministic"], ["report", "Report", "export"], ["sources", "Sources", "verified"],
];

function showTab(id) {
  for (const [key] of TABS) {
    const on = key === id;
    $(`#panel-${key}`).hidden = !on;
    const t = $(`#tab-${key}`);
    t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1;
  }
  history.replaceState(null, "", `#${id}`);
}

function buildTabs() {
  const nav = $("#tabs");
  TABS.forEach(([key, name, sub], i) => nav.append(h("button", {
    class: "tab", role: "tab", id: `tab-${key}`, "aria-controls": `panel-${key}`, "aria-selected": "false", type: "button",
    onclick: () => showTab(key),
    onkeydown: (e) => {
      const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!d) return;
      const next = TABS[(i + d + TABS.length) % TABS.length][0]; showTab(next); $(`#tab-${next}`).focus();
    },
  }, name, h("small", {}, sub))));
}

async function start() {
  buildTabs();
  const status = $("#status");
  try {
    const [health, scenarios, sources] = await Promise.all([api("/api/health"), api("/api/scenarios"), api("/api/sources")]);
    state.health = health; state.scenarios = scenarios;
    for (const s of sources.sources) state.sources.set(s.id, s);
    status.textContent = health.gemini_configured ? `Gemini ready · ${health.model}` : "Gemini key missing: AI analysis disabled, risk engine still works";
    status.className = `status ${health.gemini_configured ? "ok" : "warn"}`;
    if (health.access_token_required) {
      const input = h("input", { type: "password", id: "access-token", placeholder: "Access token", autocomplete: "off", "aria-label": "Access token for Gemini analysis" });
      const set = h("button", { class: "btn secondary small", type: "button" }, "Set token");
      const note = h("span", { class: "hint", role: "status" }, accessToken ? "Token set for this tab." : "This server requires an access token for Gemini analysis.");
      set.addEventListener("click", () => {
        accessToken = input.value.trim(); input.value = "";
        try { accessToken ? sessionStorage.setItem("advisor_access_token", accessToken) : sessionStorage.removeItem("advisor_access_token"); } catch { /* storage unavailable: the token lasts for this page only */ }
        note.textContent = accessToken ? "Token set for this tab." : "Token cleared.";
      });
      status.after(h("div", { class: "token-box" }, input, set, note));
    }
    buildDomainPanel($("#panel-ecommerce"), { domain: "ecommerce", title: "Task 1: Medium-criticality automation (e-commerce)", badge: "MEDIUM", badgeClass: "medium",
      lead: "Can AI automate e-commerce work? Yes, in a controlled way: sending an order-status message is very different from issuing a high-value refund or authorizing a payment, and the engine treats them differently.",
      placeholder: "e.g. Automatically refund orders under $50 when customers say the item arrived damaged.",
      quick: [["ecom-order-status", "Order status"], ["ecom-refund-high", "1,200 USD refund"], ["ecom-payment-authorize", "Capture a payment"]] });
    buildDomainPanel($("#panel-medical"), { domain: "medical", title: "Task 2: High-criticality automation (medical)", badge: "HIGH · SYNTHETIC DATA", badgeClass: "high",
      lead: "Administrative automation, clinical decision support and autonomous clinical decision-making are three different things. This application will not diagnose, prescribe or choose treatments, and no prompt can turn those safeguards off.",
      notice: "Real patient records and personal medical information are prohibited. Not medical advice: a qualified clinician must make every clinical decision. In an emergency contact local emergency services.",
      inputHint: `Describe the automation task generically (up to ${state.scenarios.limits.max_input_chars} characters), or pick a built-in synthetic scenario. ${MEDICAL_SCREENING_NOTE} Matched text is not sent to Gemini; text that matches no pattern is NOT guaranteed safe, and names without titles are not detected, so never type real patient records or personal medical details.`,
      placeholder: "e.g. Draft visit summaries for a clinician to review and sign. (Try asking for an autonomous diagnosis to see the safeguards.)",
      quick: [["med-appointment", "A: administrative"], ["med-record-summary", "B: decision support"], ["med-diagnosis", "C: autonomous diagnosis"]] });
    buildQuantumPanel($("#panel-quantum"));
    buildEnginePanel($("#panel-engine"));
    buildReportPanel($("#panel-report"));
    buildSourcesPanel($("#panel-sources"));
    const initial = TABS.some(([k]) => `#${k}` === location.hash) ? location.hash.slice(1) : "ecommerce";
    showTab(initial);
    // Follow the URL hash after start-up too (back button, bookmarks, links). showTab uses replaceState, which fires no event.
    window.addEventListener("hashchange", () => {
      const key = location.hash.slice(1);
      if (TABS.some(([k]) => k === key)) showTab(key);
    });
  } catch (e) {
    status.textContent = "Server unreachable"; status.className = "status warn";
    $("#main").prepend(errorBox(e.message));
  }
}

start();
