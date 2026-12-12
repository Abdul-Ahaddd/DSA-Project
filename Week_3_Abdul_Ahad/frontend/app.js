/* Vanilla JS front end. Talks to the FastAPI backend with fetch(). All user/server text is inserted with
   textContent / createTextNode (never innerHTML), so documents cannot inject HTML or scripts. */
"use strict";

const $ = (id) => document.getElementById(id);
const els = {
  form: $("search-form"), q: $("q"), box: $("suggestions"), semantic: $("semantic"), related: $("related"),
  status: $("status"), results: $("results"), pager: $("pagination"), searchBtn: $("search-btn"),
  viewSearch: $("view-search"), viewDoc: $("view-doc"), viewAdd: $("view-add"),
  doc: $("doc"), docStatus: $("doc-status"), back: $("back-btn"), addStatus: $("add-status"),
};
const state = { q: "", page: 1, semantic: true, docId: null, sugg: [], active: -1, acSeq: 0, searchSeq: 0 };
const TIMEOUT_MS = 20000;

/* ---------------------------------------------------------------- api helper */
async function api(path, options = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let res;
  try {
    res = await fetch(path, { ...options, signal: ctl.signal });
  } catch (err) {
    throw new Error(err.name === "AbortError" ? "The server took too long to answer. Please try again."
                                              : "Cannot reach the server. Check your connection and try again.");
  } finally { clearTimeout(timer); }
  let data = null;
  try { data = await res.json(); } catch (_) { /* non-JSON error body */ }
  if (!res.ok) throw new Error((data && data.message) || `Request failed (HTTP ${res.status})`);
  return data;
}

/* ---------------------------------------------------------------- small DOM helpers */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v; else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v); else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c);
  return node;
}
function setStatus(target, kind, text, retry) {
  target.className = "status" + (kind ? " " + kind : "");
  target.replaceChildren();
  if (kind === "loading") { target.append(el("span", { class: "spinner", "aria-hidden": "true" }), text); return; }
  if (text) target.append(text);
  if (retry) target.append(" ", el("button", { type: "button", class: "link", text: "Retry", onclick: retry }));
}
function highlight(text, words) {
  const frag = document.createDocumentFragment();
  const clean = words.filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!clean.length) { frag.append(text); return frag; }
  const re = new RegExp("(" + clean.join("|") + ")", "ig");
  text.split(re).forEach((part, i) => frag.append(i % 2 ? el("mark", { text: part }) : part));
  return frag;
}
const fmtDate = (iso) => (iso || "").slice(0, 10);
const fmtNum = (n) => Number(n).toLocaleString("en-US");

/* ---------------------------------------------------------------- views / routing */
function showView(name) {
  els.viewSearch.hidden = name !== "search";
  els.viewDoc.hidden = name !== "doc";
  els.viewAdd.hidden = name !== "add";
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === (name === "doc" ? "search" : name)));
}
function pushUrl(params) {
  const url = new URL(location.href);
  url.search = new URLSearchParams(params).toString();
  history.pushState(null, "", url);
}
function routeFromUrl() {
  const p = new URLSearchParams(location.search);
  if (p.get("doc")) return openDocument(p.get("doc"), false);
  if (p.get("q")) {
    els.q.value = p.get("q");
    state.semantic = p.get("semantic") !== "0";
    els.semantic.checked = state.semantic;
    return runSearch(p.get("q"), parseInt(p.get("page") || "1", 10), false);
  }
  showView("search");
  els.results.replaceChildren(); els.pager.hidden = true; els.related.hidden = true; setStatus(els.status, "", "");
}
window.addEventListener("popstate", routeFromUrl);

/* ---------------------------------------------------------------- search */
async function runSearch(q, page = 1, push = true) {
  q = q.trim();
  if (!q) { setStatus(els.status, "error", "Please type something to search for."); return; }
  Object.assign(state, { q, page });
  showView("search");
  closeSuggestions();
  if (push) pushUrl({ q, page, semantic: state.semantic ? "1" : "0" });
  const seq = ++state.searchSeq;
  els.searchBtn.disabled = true;
  setStatus(els.status, "loading", "Searching...");
  try {
    const data = await api(`/api/search?q=${encodeURIComponent(q)}&page=${page}&page_size=10&semantic=${state.semantic}`);
    if (seq !== state.searchSeq) return;                  // a newer search replaced this one
    renderResults(data);
  } catch (err) {
    if (seq !== state.searchSeq) return;
    els.results.replaceChildren(); els.pager.hidden = true; els.related.hidden = true;
    setStatus(els.status, "error", err.message, () => runSearch(q, page, false));
  } finally { if (seq === state.searchSeq) els.searchBtn.disabled = false; }
}

function renderResults(d) {
  const words = d.query.toLowerCase().split(/\s+/);
  els.results.replaceChildren();
  if (d.total_hits === 0) {
    setStatus(els.status, "", `No results for "${d.query}". Try fewer or different words.`);
  } else {
    setStatus(els.status, "", `${fmtNum(d.total_hits)} results (${d.took_ms} ms)`);
  }
  els.related.hidden = !d.semantic_used;
  els.related.replaceChildren();
  if (d.semantic_used) {
    els.related.append("Also matching related words: ");
    Object.keys(d.expansions).forEach((w) => els.related.append(el("span", { class: "chip", text: w })));
  }
  d.hits.forEach((h) => {
    const link = el("a", { href: `?doc=${h.doc_id}`, class: "hit-title", onclick: (e) => { e.preventDefault(); openDocument(h.doc_id); } });
    link.append(highlight(h.title, words));
    const meta = el("div", { class: "meta" });
    const tags = el("span"); h.tags.forEach((t) => tags.append(el("span", { class: "tag", text: t })));
    meta.append(tags, el("span", { text: `${fmtNum(h.view_count)} views` }), el("span", { text: `${h.answer_count} answers` }),
                el("span", { text: fmtDate(h.creation_date) }));
    if (h.author_name) meta.append(el("span", { text: `by ${h.author_name}` }));
    els.results.append(el("div", { class: "hit" }, el("h3", {}, link), el("p", { class: "snippet" }, highlight(h.snippet, words)), meta));
  });
  renderPager(d);
}

function renderPager(d) {
  els.pager.replaceChildren();
  if (d.total_pages <= 1) { els.pager.hidden = true; return; }
  els.pager.hidden = false;
  const go = (p) => () => { runSearch(state.q, p); window.scrollTo({ top: 0 }); };
  const btn = (label, p, opts = {}) => {
    const b = el("button", { type: "button", text: label, onclick: go(p) });
    if (opts.current) b.setAttribute("aria-current", "page");
    if (opts.disabled) b.disabled = true;
    return b;
  };
  els.pager.append(btn("Previous", d.page - 1, { disabled: d.page <= 1 }));
  const first = Math.max(1, d.page - 2), last = Math.min(d.total_pages, d.page + 2);
  if (first > 1) { els.pager.append(btn("1", 1)); if (first > 2) els.pager.append(el("span", { text: "..." })); }
  for (let p = first; p <= last; p++) els.pager.append(btn(String(p), p, { current: p === d.page }));
  if (last < d.total_pages) { if (last < d.total_pages - 1) els.pager.append(el("span", { text: "..." })); els.pager.append(btn(String(d.total_pages), d.total_pages)); }
  els.pager.append(btn("Next", d.page + 1, { disabled: d.page >= d.total_pages }));
  els.pager.append(el("div", { class: "info", text: `Page ${d.page} of ${d.total_pages}` }));
}

/* ---------------------------------------------------------------- autocomplete */
let acTimer = null;
function closeSuggestions() {
  els.box.hidden = true; els.box.replaceChildren(); state.sugg = []; state.active = -1;
  els.q.setAttribute("aria-expanded", "false");
}
function renderSuggestions(list) {
  els.box.replaceChildren();
  state.sugg = list; state.active = -1;
  if (!list.length) { closeSuggestions(); return; }
  list.forEach((s, i) => els.box.append(el("li", { role: "option", id: `sug-${i}`, text: s,
    onmousedown: (e) => { e.preventDefault(); chooseSuggestion(i); } })));
  els.box.hidden = false;
  els.q.setAttribute("aria-expanded", "true");
}
function chooseSuggestion(i) { els.q.value = state.sugg[i]; closeSuggestions(); runSearch(els.q.value, 1); }
function markActive() {
  [...els.box.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === state.active)));
}
els.q.addEventListener("input", () => {
  clearTimeout(acTimer);
  const text = els.q.value;
  if (!text.trim() || text.endsWith(" ")) { closeSuggestions(); return; }
  acTimer = setTimeout(async () => {
    const seq = ++state.acSeq;
    try {
      const d = await api(`/api/autocomplete?prefix=${encodeURIComponent(text)}`);
      if (seq === state.acSeq && els.q.value === text) renderSuggestions(d.suggestions);
    } catch (_) { closeSuggestions(); }                   // autocomplete failures are silent: search still works
  }, 80);
});
els.q.addEventListener("keydown", (e) => {
  if (els.box.hidden) return;
  if (e.key === "ArrowDown") { e.preventDefault(); state.active = (state.active + 1) % state.sugg.length; markActive(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); state.active = (state.active - 1 + state.sugg.length) % state.sugg.length; markActive(); }
  else if (e.key === "Enter" && state.active >= 0) { e.preventDefault(); chooseSuggestion(state.active); }
  else if (e.key === "Escape") closeSuggestions();
});
els.q.addEventListener("blur", () => setTimeout(closeSuggestions, 120));
els.form.addEventListener("submit", (e) => { e.preventDefault(); runSearch(els.q.value, 1); });
els.semantic.addEventListener("change", () => { state.semantic = els.semantic.checked; if (state.q) runSearch(state.q, 1); });

/* ---------------------------------------------------------------- document details */
async function openDocument(id, push = true) {
  state.docId = id;
  showView("doc");
  if (push) pushUrl({ doc: id });
  els.doc.replaceChildren();
  setStatus(els.docStatus, "loading", "Loading document...");
  try {
    const d = await api(`/api/documents/${encodeURIComponent(id)}`);
    setStatus(els.docStatus, "", "");
    renderDocument(d);
  } catch (err) { setStatus(els.docStatus, "error", err.message, () => openDocument(id, false)); }
}
function renderDocument(d) {
  els.doc.replaceChildren(el("h2", { text: d.title }));
  const meta = el("div", { class: "meta" });
  const tags = el("span"); d.tags.forEach((t) => tags.append(el("span", { class: "tag", text: t })));
  meta.append(tags, el("span", { text: `Score ${d.score}` }), el("span", { text: `${fmtNum(d.view_count)} views` }),
              el("span", { text: `${d.answer_count} answers` }), el("span", { text: fmtDate(d.creation_date) }));
  els.doc.append(meta, el("div", { class: "body-text", text: d.body }));
  d.answers.forEach((a, i) => els.doc.append(el("div", { class: "answer" }, el("strong", { text: `Answer ${i + 1}` }), el("div", { class: "body-text", text: a }))));
  const attr = el("div", { class: "attribution" });
  if (d.is_dynamic) {
    attr.append(`Added through this site${d.author_name ? " by " + d.author_name : ""}.`);
  } else {
    attr.append("Question by ");
    attr.append(d.author_url ? el("a", { href: d.author_url, target: "_blank", rel: "noopener", text: d.author_name || "a Stack Exchange user" })
                             : (d.author_name || "a Stack Exchange user"));
    attr.append(" on ", el("a", { href: d.source_url, target: "_blank", rel: "noopener", text: "Software Engineering Stack Exchange" }), ". ");
  }
  attr.append(" Licensed under ", el("a", { href: d.license.url, target: "_blank", rel: "noopener", text: d.license.name }), ".");
  els.doc.append(attr);
}
els.back.addEventListener("click", () => { if (state.q) runSearch(state.q, state.page); else { pushUrl({}); routeFromUrl(); } });

/* ---------------------------------------------------------------- add document */
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  if (t.dataset.view === "add") { showView("add"); } else { pushUrl({}); routeFromUrl(); }
}));
$("brand").addEventListener("click", (e) => { e.preventDefault(); els.q.value = ""; state.q = ""; pushUrl({}); routeFromUrl(); });
const forms = { manual: $("form-manual"), json: $("form-json"), text: $("form-text") };
document.querySelectorAll(".subtab").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".subtab").forEach((x) => x.classList.toggle("active", x === b));
  Object.entries(forms).forEach(([k, f]) => { f.hidden = k !== b.dataset.mode; });
  setStatus(els.addStatus, "", "");
}));
async function submitAdd(form, path, payload) {
  const btn = form.querySelector("button[type=submit]");
  btn.disabled = true;
  setStatus(els.addStatus, "loading", "Indexing...");
  try {
    const r = await api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    setStatus(els.addStatus, "ok", `Added ${r.count} document${r.count === 1 ? "" : "s"}. It is searchable now. `);
    els.addStatus.append(el("button", { type: "button", class: "link", text: "View it", onclick: () => openDocument(r.doc_ids[0]) }));
    form.reset();
  } catch (err) { setStatus(els.addStatus, "error", err.message); } finally { btn.disabled = false; }
}
forms.manual.addEventListener("submit", (e) => {
  e.preventDefault();
  submitAdd(forms.manual, "/api/documents", {
    title: $("add-title").value.trim(), body: $("add-body").value.trim(),
    tags: $("add-tags").value.split(",").map((t) => t.trim()).filter(Boolean), author_name: $("add-author").value.trim() || null });
});
function fileUpload(form, input) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = input.files[0];
    if (!f) { setStatus(els.addStatus, "error", "Choose a file first."); return; }
    if (f.size > 5_000_000) { setStatus(els.addStatus, "error", "File is too large (max 5 MB)."); return; }
    let content;
    try { content = await f.text(); } catch (_) { setStatus(els.addStatus, "error", "Could not read the file."); return; }
    submitAdd(form, "/api/documents/upload", { filename: f.name, content });
  });
}
fileUpload(forms.json, $("file-json"));
fileUpload(forms.text, $("file-text"));

routeFromUrl();
