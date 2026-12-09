"use strict";

const $ = (id) => document.getElementById(id);
const escapeHTML = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const e = escapeHTML;
const human = (value) => String(value || "Unknown").toLowerCase().replaceAll("_", " ");
const showDate = (value) => value || "Not established";
const state = {catalog: [], instrument: null, section: null, result: null, docRequest: 0, sectionRequest: 0, queryRequest: 0};

async function api(path, params = {}) {
  const response = await fetch(`/api/${path}?${new URLSearchParams(params)}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The dataset could not be loaded.");
  return data;
}
function error(message) { $("error").textContent = message; $("error").hidden = !message; }
function tag(text, tone = "") { return `<span class="tag ${tone}">${e(text)}</span>`; }
function empty(text) { return `<p class="empty">${e(text)}</p>`; }
function detail(title, body) { return `<details><summary>${e(title)}</summary><div class="detail-body">${body}</div></details>`; }
function textBlock(text, extra = "") { return `<div class="provision-text ${extra}">${e(text)}</div>`; }
function safeLink(url, label) {
  try { const parsed = new URL(url); if (["https:", "http:"].includes(parsed.protocol)) return `<a href="${e(parsed.href)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`; } catch (_) { /* unavailable source */ }
  return "";
}
function titleFor(id) { return state.catalog.find((i) => i.id === id)?.title || id; }
function instrumentLink(id, fallback) {
  return state.catalog.some((i) => i.id === id)
    ? `<button type="button" data-open="${e(id)}">${e(titleFor(id))}</button>`
    : `${e(fallback || id || "Unresolved instrument")}<small>Not collected or unresolved</small>`;
}

function renderLibrary() {
  const needle = $("search").value.toLowerCase();
  const type = $("type-filter").value;
  const instruments = state.catalog.filter((i) => (!type || i.type === type || (type === "AMENDMENT_ACT" && i.summary_only)) && `${i.title} ${i.id} ${i.year}`.toLowerCase().includes(needle));
  $("instrument-list").innerHTML = instruments.length ? instruments.map((i) =>
    `<button class="instrument-item" type="button" data-open="${e(i.id)}" aria-current="${state.instrument?.id === i.id}">${e(i.title)}<small>${e(human(i.type))}${i.not_enacted ? " · Not enacted" : ""}${i.history_available ? " · Version history" : ""}</small></button>`).join("") : `<p class="muted">No instruments match your search.</p>`;
  $("library-count").textContent = instruments.length;
}

function switchTab(name, focus = false) {
  document.querySelectorAll("[data-tab]").forEach((tab) => {
    const selected = tab.dataset.tab === name;
    tab.setAttribute("aria-selected", String(selected)); tab.tabIndex = selected ? 0 : -1;
    $("panel-" + tab.dataset.tab).hidden = !selected;
    if (selected && focus) tab.focus();
  });
  document.querySelector(".section-picker").hidden = name === "relationships";
}

function renderSections() {
  const data = state.instrument;
  const filter = data.constitution_chain ? $("focus-select").value : "all";
  const sections = data.sections.filter((s) => filter === "all" || s.focus === "fr" || (filter === "related" && s.focus === "related"));
  $("section-select").innerHTML = sections.map((s) => `<option value="${e(s.key)}">${e(s.label)}${s.heading ? " — " + e(s.heading.replaceAll("\n", " ")) : ""}</option>`).join("");
  $("section-count").textContent = `${sections.length} of ${data.sections.length} provisions`;
}

function renderConstitutionCoverage() {
  const c = state.instrument.constitution_chain;
  $("constitution-coverage").hidden = !c && !state.instrument.snapshot;
  if (!c) {
    $("constitution-coverage").innerHTML = state.instrument.snapshot ? `<p class="notice">Parliament-published consolidated snapshot, through Amendment ${e(state.instrument.snapshot.through_amendment)} (${e(state.instrument.snapshot.as_of)}). The publisher calls this an unofficial edition. It is not a separate amending Act.</p>` : "";
    return;
  }
  const snapshots = [...(c.snapshots || [])].sort((a,b) => a.as_of.localeCompare(b.as_of));
  const catalog = c.amendment_catalog || [];
  const missing = catalog.filter((a) => a.status === "ENACTED" && !a.original_collected).length;
  const table = `<div class="table-wrap"><table><thead><tr><th>Amendment</th><th>Certified</th><th>Collection status</th><th>Evidence</th></tr></thead><tbody>${catalog.map((a) => `<tr><td>${a.instrument_id ? instrumentLink(a.instrument_id) : e("Amendment " + a.number)}</td><td>${e(a.certified_on || "—")}</td><td>${e(a.status === "NOT_ENACTED" ? "Not enacted" : a.original_collected ? "Original PDF collected" : "Original PDF missing; later snapshots contain consolidated text")}</td><td>${safeLink(a.source_page,"Official source")}</td></tr>`).join("")}</tbody></table></div>`;
  $("constitution-coverage").innerHTML = `<p class="notice"><strong>Whole Constitution · FR-focused view</strong><br>Starting snapshots published by Parliament: ${snapshots.map((s) => e(s.as_of)).join(" · ")}. The publisher labels these “unofficial editions”. ${missing} early enacted amendment originals are missing. Dates before ${e(snapshots[0]?.as_of || "available coverage")} return a coverage gap. Checked ${e(c.discovered_at?.slice(0,10))}.</p>` + detail("Constitution chain: amendments & starting snapshots", `<p class="muted">An amendment changes the law. A consolidated edition combines earlier changes into a dated snapshot. Selecting a snapshot does not apply those amendments twice.</p>${snapshots.map((s) => `<p>${instrumentLink(s.instrument_id)} · cutoff ${e(s.as_of)}</p>`).join("")}${table}`);
}

async function loadInstrument(id) {
  const request = ++state.docRequest;
  ++state.sectionRequest; ++state.queryRequest;
  state.section = null; state.result = null;
  $("workspace").hidden = true; error("");
  try {
    const data = await api("instrument", {id});
    if (request !== state.docRequest) return;
    state.instrument = data;
    $("document-title").textContent = data.title || data.id;
    $("document-id").textContent = data.id;
    $("document-tags").innerHTML = tag(human(data.type)) + (data.year ? tag(data.year) : "") + tag(data.history_available ? "Historical lookup available" : "Collected text", data.history_available ? "teal" : "");
    $("document-source").innerHTML = data.files.map((f) => safeLink(f.url, human(f.representation) + " · source PDF")).filter(Boolean).join(" · ");
    $("focus-control").hidden = !data.constitution_chain;
    renderSections(); renderConstitutionCoverage(); renderUserSummaries();
    if (data.constitution_chain) { $("section-select").value = "s12"; $("case-date").value = data.constitution_chain.discovered_at.slice(0,10); }
    else if (data.id === "LK-ACT-2006-10") { $("section-select").value = "s7"; $("case-date").value = "2015-06-15"; }
    else if (data.sections.some((s) => s.key === "s7")) $("section-select").value = "s7";
    $("date-form").hidden = !data.history_available;
    $("coverage-note").hidden = data.history_available;
    $("coverage-note").textContent = "Historical reconstruction is not configured for this instrument. You can browse its collected provisions and extracted relationships below.";
    if (data.summary_only) {
      $("coverage-note").textContent = `${data.not_enacted ? "Not enacted. " : ""}User-supplied summary only. ${data.user_summary.certified_on_as_supplied ? "Certification date as supplied: " + data.user_summary.certified_on_as_supplied + ". " : ""}Full Amendment Act text is not collected for this entry.`;
      $("document-tags").innerHTML = tag("Amendment summary") + tag(data.not_enacted ? "Not enacted" : "Summary only", "warning");
    }
    $("workspace").hidden = false;
    renderLibrary(); renderRelationships(); switchTab("provision");
    await loadSection();
  } catch (err) { if (request === state.docRequest) error(err.message); }
}

function renderUserSummaries() {
  const rows = (state.instrument.constitution_chain?.amendment_catalog || (state.instrument.user_summary && !state.instrument.summary_only ? [{number:state.instrument.user_summary.number,user_summary:state.instrument.user_summary}] : [])).filter((a) => a.user_summary);
  if (!rows.length) return;
  $("constitution-coverage").hidden = false;
  $("constitution-coverage").innerHTML += detail(`User-supplied amendment summaries (${rows.length})`,
    `<p class="source-caption">Descriptions and certification dates supplied as reference data. These summaries do not provide complete legal wording for historical reconstruction. Article mentions can include cross-references.</p>` + rows.map((a) => {
      const s = a.user_summary;
      return detail(`Amendment ${a.number} · ${s.enactment_status_as_supplied === "NOT_ENACTED" ? "Not enacted" : s.certified_on_as_supplied || "Date not supplied"}`,
        `<p class="source-caption">User supplied · Summary only · Verification pending</p>${s.catalog_conflicts.length ? `<p class="notice warning">${e(s.catalog_conflicts.join("; "))}</p>` : ""}${textBlock(s.summary_text || "No description was supplied for this amendment.")}`);
    }).join(""));
}

async function loadSection() {
  const request = ++state.sectionRequest;
  ++state.queryRequest; state.result = null; state.section = null;
  $("result").innerHTML = ""; $("history-content").innerHTML = "";
  const key = $("section-select").value;
  if (!key) { $("result").innerHTML = empty("No parsed provisions are available for this instrument."); return; }
  $("lookup-status").textContent = "Loading provision…";
  $("lookup-button").disabled = true;
  try {
    const data = await api("section", {id: state.instrument.id, section: key});
    if (request !== state.sectionRequest) return;
    state.section = data;
    $("lookup-status").textContent = "";
    renderHistory();
    if (state.instrument.history_available) await lookup();
    else renderSource();
  } catch (err) { if (request === state.sectionRequest) { error(err.message); $("lookup-status").textContent = ""; } }
  finally { if (request === state.sectionRequest) $("lookup-button").disabled = false; }
}

function renderSource() {
  const s = state.section;
  if (state.instrument.summary_only) {
    $("result").innerHTML = `<article class="card"><p class="eyebrow">User-supplied summary</p><h2>${e(state.instrument.title)}</h2><p class="source-caption">Reference description · Verification pending</p>${textBlock(s.text)}</article>`;
    return;
  }
  $("result").innerHTML = `<article class="card"><p class="eyebrow">Collected source text</p><h2>${e(s.label)} · ${e(s.heading || "Untitled provision")}</h2><p class="source-caption">${s.page ? "Source PDF page " + e(s.page) : "Page not recorded"}. This is the collected document text, not a date-specific reconstruction.</p>${textBlock(s.text || "Source text is unavailable.")}</article>`;
}

async function lookup() {
  if (!state.section || !state.instrument.history_available) return;
  const request = ++state.queryRequest;
  const params = {id: state.instrument.id, section: state.section.key, date: $("case-date").value};
  if ($("known-on").value) params.known_on = $("known-on").value;
  $("lookup-button").disabled = true; $("lookup-status").textContent = "Checking commencement and amendment dates…";
  $("result").innerHTML = ""; state.result = null; error("");
  try {
    const result = await api("at", params);
    if (request !== state.queryRequest) return;
    state.result = result;
    renderResult(); renderHistory();
    $("lookup-status").textContent = `Showing ${state.section.label} at ${result.as_of}${result.known_on ? ", known on " + result.known_on : ""}.`;
  } catch (err) { if (request === state.queryRequest) { error(err.message); $("lookup-status").textContent = ""; } }
  finally { if (request === state.queryRequest) $("lookup-button").disabled = false; }
}

function renderResult() {
  const r = state.result;
  const applied = r.amendments_applied || [];
  const failed = applied.filter((a) => /^(FAILED|NOT_APPLIED)/.test(a.status));
  const successful = applied.filter((a) => a.status.startsWith("APPLIED"));
  const active = state.section.versions.find((v) => v.valid_from && v.valid_from <= r.as_of && (!v.valid_to || r.as_of <= v.valid_to));
  const confidenceTone = r.confidence === "LOW" ? "warning" : "";
  const timelineLabel = active && !r.known_on ? `Saved interval: ${active.valid_from} to ${active.valid_to || "no known end"}.` : "Live reconstruction from the collected amendment chain.";
  const hasLast = r.last_version_before_repeal != null;
  let content = `<article class="card"><div class="result-header"><div><p class="eyebrow">Historical lookup result</p><h2>${e(state.section.label)}${state.section.heading ? " · " + e(state.section.heading) : ""}</h2></div><div class="tags">${tag(human(r.status), r.status === "REPEALED" ? "danger" : "teal")}${r.confidence ? tag(human(r.confidence) + " confidence", confidenceTone) : ""}</div></div>`;
  content += `<div class="steps"><div class="step"><p class="eyebrow">Case date</p><strong>${e(r.as_of)}</strong><span>${r.known_on ? "Known on " + e(r.known_on) : "Includes later retrospective amendments"}</span></div><div class="step"><p class="eyebrow">Commencement</p><strong>${e(showDate(r.commencement?.date))}</strong><span>${r.commencement?.default_rule ? "Certification-date assumption · needs verification" : "Recorded commencement evidence"}</span></div><div class="step"><p class="eyebrow">Amendment replay</p><strong>${successful.length} applied · ${failed.length} failed</strong><span>${(r.pending_amendments || []).length} pending · repeal checked separately</span></div></div>`;
  if (failed.length || r.confidence === "LOW") content += `<div class="notice warning">This reconstruction needs review.${failed.length ? " " + failed.length + " eligible instruction(s) could not be applied." : " Unresolved evidence affects confidence."} Review the evidence before using the text.</div>`;
  content += `<p class="source-caption">${e(timelineLabel)}</p>`;
  if (r.baseline) content += `<p class="notice"><strong>Starting snapshot:</strong> ${e(r.baseline.instrument_id)} · amendment cutoff ${e(r.baseline.as_of)}. Earlier included amendments are already incorporated. Parliament-published unofficial edition.<br><small>${e(r.baseline.normalization || "")}</small></p>`;
  if (r.status === "HISTORICAL_COVERAGE_GAP") content += `<p class="notice warning">No eligible snapshot exists for this date${r.known_on ? " and known-on limit" : ""}. Available cutoffs: ${e((r.available_snapshot_dates || []).join(", "))}. The current text is not projected backwards.</p>`;
  if (r.temporal_cautions?.length) content += detail("Provision-specific commencement conditions", r.temporal_cautions.map((c) => `<p class="notice warning">${e(c.reason)}</p><p class="source-caption">${e(c.source_id)} · ${e(c.source_section)} · PDF page ${e(c.page)}</p>${textBlock(c.evidence)}`).join(""));
  if (r.text != null) content += textBlock(r.text);
  else content += `<p class="result-empty">${r.status === "REPEALED" ? "No generally operative text is returned after the recorded repeal. Savings clauses may preserve earlier law for particular matters." : "No applicable text can be returned for this date from the available evidence."}</p>`;
  content += `<p class="result-footnote">Machine-inferred reconstruction · Verification pending. Effective dates select eligible instructions, which the prototype replays in enactment order. Transitional conditions require review.</p></article>`;
  if (hasLast) content += detail("Last reconstructed version before repeal", textBlock(r.last_version_before_repeal));
  if (r.text_as_known_on_that_date != null) content += detail("Before the retrospective amendments: text as known on the case date", `<p class="source-caption">The main result includes later amendments with an earlier effective date. This was the text known on ${e(r.as_of)}.</p>${textBlock(r.text_as_known_on_that_date, "retrospective-text")}`);
  const reasons = [...new Set([...(r.caveats || []), ...(r.confidence_reasons || [])])];
  content += detail(`Date evidence & review notes (${reasons.length})`, `<p class="source-caption">Commencement basis: ${e(r.commencement?.basis || "Not recorded")}</p>${r.repeal ? `<p class="source-caption">Repeal: ${e(r.repeal.citation)} · effective ${e(r.repeal.effective_from)} · ${e(r.repeal.basis)}</p>` : ""}<ul>${reasons.map((x) => `<li>${e(x)}</li>`).join("")}</ul>`);
  if (applied.length || r.pending_amendments?.length) content += detail(`Instruction application log (${applied.length + r.pending_amendments.length})`, auditTable([...applied, ...r.pending_amendments]));
  const trans = r.transitional_provisions || [];
  content += detail(`Savings & transitional clauses (${trans.length})`, trans.length ? `<p class="source-caption">Related source clauses are shown for review. The engine does not determine whether their conditions match the case facts.</p>${trans.map((t) => detail(`${titleFor(t.source_id)} · section ${t.section}`, `<p class="source-caption">${e(human(t.kind))} · source page ${e(t.page || "not recorded")}</p><div class="source-excerpt">${e(t.text)}</div>`)).join("")}` : `<p class="muted">No matching clauses were surfaced by the current extraction. This does not prove that no transitional conditions exist.</p>`);
  $("result").innerHTML = content;
}

function auditTable(rows) {
  return `<div class="table-wrap"><table><thead><tr><th>Source instruction</th><th>Effective date</th><th>Result</th></tr></thead><tbody>${rows.map((a) => `<tr><td>${e(a.instrument_id)}<small>${e(a.instruction_label || a.event_id)} · ${e(human(a.operation))}</small></td><td>${e(showDate(a.effective_from))}<small>${e(a.effective_basis)}</small></td><td>${e(human(a.status))}<small>${e(a.detail)}</small></td></tr>`).join("")}</tbody></table></div>`;
}

function instructionDetails(rows) {
  return rows.map((a) => detail(`${a.citation || a.instrument_id || "Source instruction"} · ${a.instruction_label || a.source_section || "unnumbered"} · ${human(a.operation)}`,
    `<div class="instruction-meta"><span>Certified: ${e(showDate(a.enacted_on))}</span><span>Effective: ${e(showDate(a.effective_from || a.effective_date))}</span><span>Source page: ${e(a.source_page || "not recorded")}</span></div><p class="muted">${e(a.effective_basis || a.effective_date_basis || "See instrument commencement evidence")}</p><div class="source-excerpt">${e(a.instruction_text)}</div>`)).join("");
}

function renderHistory() {
  const s = state.section;
  if (!s) return;
  let content = "";
  if (!s.versions.length) content = empty("No saved historical timeline is available for this provision.");
  else {
    content = `<p class="notice">This timeline includes later retrospective amendments. Each row preserves an effective-date boundary, including failed or unchanged instructions. “View” runs a live lookup for that date and clears the optional “Known on” filter.</p>`;
    if (state.instrument.constitution_chain) content += `<p class="source-caption">Snapshot boundaries are included even when wording is unchanged. Each live result names the starting snapshot. Instructions incorporated into a snapshot are preserved below for audit; they are not replayed a second time.</p>`;
    content += `<div class="card table-wrap"><table><thead><tr><th>From / through</th><th>Version status</th><th>Change evidence</th><th><span class="sr-only">Open version</span></th></tr></thead><tbody>${s.versions.map((v) => {
      const selected = state.result && !state.result.known_on && v.valid_from && v.valid_from <= state.result.as_of && (!v.valid_to || state.result.as_of <= v.valid_to);
      return `<tr${selected ? ' class="selected"' : ""}><td class="timeline-date">${e(showDate(v.valid_from))}<small>through ${e(v.valid_to || "no known end")}</small></td><td>${e(human(v.status))}<small>${e(v.confidence ? human(v.confidence) + " confidence" : "")}${v.retrospective ? " · Retrospective" : ""}</small></td><td>${v.changed_by?.length ? [...new Set(v.changed_by.map((a) => a.instrument_id))].map(e).join("<br>") : "Base provision / no change recorded"}<small>${v.changed_by?.length || 0} instruction(s) at this boundary</small></td><td>${v.valid_from ? `<button type="button" data-date="${e(v.valid_from)}" aria-label="View version from ${e(v.valid_from)}">View</button>` : ""}</td></tr>`;
    }).join("")}</tbody></table></div>`;
  }
  let instructions = s.instructions;
  if (!state.instrument.history_available) {
    instructions = state.instrument.relationships.filter((r) => r.source_id === state.instrument.id).flatMap((r) => r.affected_provisions.filter((a) => `s${a.source_section}` === s.key).map((a) => ({...a, instrument_id: r.source_id, effective_date: a.effective_date || r.effective_date})));
  }
  content += `<div class="panel-heading"><h2>Source amendment instructions</h2><p class="muted">${instructions.length} instruction(s) for this provision, including any Act-wide changes. Expand to read the extracted wording.</p></div>`;
  content += instructions.length ? instructionDetails(instructions) : empty("No amendment instructions are recorded for this selection.");
  $("history-content").innerHTML = content;
}

function renderRelationships() {
  const relationships = state.instrument.relationships;
  const meaning = {AMENDS:"changes the text of", REPEALS:"repeals", MADE_UNDER:"draws its authority from", CONSOLIDATES:"combines changes into a dated snapshot of"};
  $("relationships-content").innerHTML = relationships.length ? relationships.map((r) => `<article class="relation"><div class="relation-line"><div class="relation-name">${instrumentLink(r.source_id)}<small>Source instrument</small></div><div class="relation-type">${tag(r.relationship_type)}<small>${e(meaning[r.relationship_type] || human(r.relationship_type))}</small></div><div class="relation-name">${instrumentLink(r.target_id, r.target_citation)}<small>Target instrument</small></div></div>${detail(`Evidence · ${r.affected_provisions.length} affected provision(s)`, `<p class="source-caption">${e(human(r.provenance_level))} · ${e(human(r.verification_status))} · source page ${e(r.evidence?.page || "not recorded")}</p><p class="muted">Effective date: ${e(showDate(r.effective_date))}${r.commencement_dependency ? " · " + e(r.commencement_dependency) : ""}</p><div class="source-excerpt">${e(r.evidence?.text || "No text excerpt recorded.")}</div>`)}</article>`).join("") : empty("No relationships are recorded for this instrument.");
}

document.addEventListener("click", (event) => {
  const open = event.target.closest("[data-open]");
  if (open) { loadInstrument(open.dataset.open); return; }
  const tab = event.target.closest("[data-tab]");
  if (tab) { switchTab(tab.dataset.tab); return; }
  const version = event.target.closest("[data-date]");
  if (version) { $("case-date").value = version.dataset.date; $("known-on").value = ""; switchTab("provision"); lookup(); $("date-form").scrollIntoView({behavior:"smooth", block:"start"}); }
});
document.querySelector(".tabs").addEventListener("keydown", (event) => {
  const tabs = [...document.querySelectorAll("[data-tab]")];
  const index = tabs.indexOf(document.activeElement);
  if (index < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  switchTab(tabs[next].dataset.tab, true);
});
$("search").addEventListener("input", renderLibrary);
$("type-filter").addEventListener("change", renderLibrary);
$("section-select").addEventListener("change", loadSection);
$("focus-select").addEventListener("change", () => { renderSections(); loadSection(); });
$("date-form").addEventListener("submit", (event) => { event.preventDefault(); lookup(); });
[$("case-date"), $("known-on")].forEach((input) => input.addEventListener("input", () => {
  ++state.queryRequest; state.result = null; $("result").innerHTML = "";
  $("lookup-status").textContent = "Date changed. Select Find version to update the result.";
  $("lookup-button").disabled = !state.section;
}));

async function init() {
  try {
    const data = await api("catalog"); state.catalog = [...data.instruments, ...(data.summary_entries || [])];
    const labels = {instruments:"Collected instruments", relationships:"Extracted relationships", history_chains:"Configured history chains", review_instructions:"History instructions to review"};
    $("overview").innerHTML = Object.entries(labels).map(([key, label]) => `<div class="metric"><strong>${e(data.counts[key])}</strong><span>${e(label)}</span></div>`).join("");
    $("type-filter").innerHTML += [...new Set(state.catalog.map((i) => i.type))].sort().map((type) => `<option value="${e(type)}">${e(type === "AMENDMENT_ACT" ? "Amendments (Acts & summaries)" : human(type))}</option>`).join("");
    renderLibrary();
    const initial = state.catalog.find((i) => i.id === "LK-CONST-1978" && i.history_available) || state.catalog.find((i) => i.history_available) || state.catalog[0];
    if (initial) await loadInstrument(initial.id);
    else error("No instruments are available. Run the existing dataset pipeline first.");
  } catch (err) { error(err.message + " Start the interface with python -m lklegis serve."); }
}
init();
