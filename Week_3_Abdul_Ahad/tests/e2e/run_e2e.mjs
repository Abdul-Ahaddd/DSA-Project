// Frontend integration test: loads the REAL page + app.js from a running server in jsdom and drives it like a user.
//   1) start the server   2) cd tests/e2e && npm install && BASE_URL=http://127.0.0.1:8000 node run_e2e.mjs
import { JSDOM } from "jsdom";

const BASE = process.env.BASE_URL || "http://127.0.0.1:8000";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failed = 0;
function check(name, cond, detail = "") {
  if (!cond) failed++;
  console.log((cond ? "PASS  " : "FAIL  ") + name + (cond ? "" : "   -> " + detail));
}
async function post(path, body) {
  const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return r.json();
}

// seed 25 documents sharing one word, to exercise pagination, plus an XSS probe
for (let i = 0; i < 25; i++) await post("/api/documents", { title: `Pagination probe ${i} zzpage`, body: `zzpage body number ${i}` });
await post("/api/documents", { title: "<img src=x onerror=window.__xss=1> zzxss", body: "<script>window.__xss=2</script> zzxss body" });

const dom = await JSDOM.fromURL(BASE + "/", {
  runScripts: "dangerously", resources: "usable", pretendToBeVisual: true,
  beforeParse(w) {
    w.fetch = (u, o = {}) => { const { signal, ...rest } = o; return fetch(new URL(u, BASE).href, rest); };
    w.scrollTo = () => {};
    w.Blob.prototype.text ??= function () { return new Promise((res) => { const r = new w.FileReader(); r.onload = () => res(r.result); r.readAsText(this); }); };
  },
});
const w = dom.window, d = w.document;
const $ = (id) => d.getElementById(id);
const fire = (el, type, init = {}) => el.dispatchEvent(new w.Event(type, { bubbles: true, cancelable: true, ...init }));
const key = (el, k) => el.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
const type = async (text) => { $("q").value = text; fire($("q"), "input"); await sleep(450); };
const search = async (text) => { $("q").value = text; fire($("search-form"), "submit"); await sleep(700); };
const setFile = (input, name, content) => {
  Object.defineProperty(input, "files", { value: [new w.File([content], name)], configurable: true });
};
await sleep(500);

check("page loads with search UI", $("q") && $("search-form") && $("pagination") && d.title.includes("Search"));
check("footer shows CC BY-SA attribution", d.querySelector("footer").textContent.includes("CC BY-SA 4.0"));

// ---- autocomplete
await type("pyth");
const sugg = [...d.querySelectorAll("#suggestions li")].map((l) => l.textContent);
check("autocomplete dropdown shows suggestions", !$("suggestions").hidden && sugg.includes("python"), JSON.stringify(sugg));
check("autocomplete shows at most 5", sugg.length <= 5);
key($("q"), "ArrowDown");
check("keyboard selection marks an option", d.querySelector("#suggestions li[aria-selected=true]") !== null);
key($("q"), "Enter"); await sleep(700);
check("choosing a suggestion runs the search", d.querySelectorAll(".hit").length > 0 && w.location.search.includes("q=python"), w.location.search);

// ---- search, highlight, related words
await search("merge");
check("results rendered with title, snippet, meta", d.querySelectorAll(".hit").length > 0 && d.querySelector(".hit .snippet") && d.querySelector(".hit .meta"));
check("search terms are highlighted", d.querySelectorAll("mark").length > 0);
check("related (semantic) words are shown", !$("related").hidden && d.querySelectorAll("#related .chip").length > 0);
check("status shows result count and time", /results \(\d/.test($("status").textContent), $("status").textContent);
check("URL keeps the query (back button support)", w.location.search.includes("q=merge"));
$("semantic").checked = false; fire($("semantic"), "change"); await sleep(700);
check("semantic toggle off hides related words", $("related").hidden);
$("semantic").checked = true; fire($("semantic"), "change"); await sleep(300);

await search("zzunknownwordxx");
check("no-results message", d.querySelectorAll(".hit").length === 0 && $("status").textContent.includes("No results"), $("status").textContent);

// ---- pagination (25 hits -> 3 pages)
await search("zzpage");
const btns = () => [...d.querySelectorAll("#pagination button")];
check("pagination appears with 3 pages", !$("pagination").hidden && $("pagination").textContent.includes("Page 1 of 3"), $("pagination").textContent);
check("10 hits on page 1", d.querySelectorAll(".hit").length === 10);
check("Previous disabled on page 1", btns().find((b) => b.textContent === "Previous").disabled);
btns().find((b) => b.textContent === "Next").click(); await sleep(700);
check("Next goes to page 2", $("pagination").textContent.includes("Page 2 of 3") && w.location.search.includes("page=2"));
check("current page is marked", d.querySelector("#pagination button[aria-current=page]").textContent === "2");
btns().find((b) => b.textContent === "3").click(); await sleep(700);
check("page 3 has the remaining 5 hits", d.querySelectorAll(".hit").length === 5 && btns().find((b) => b.textContent === "Next").disabled);

// ---- document details
await search("git rebase");
d.querySelector(".hit-title").click(); await sleep(700);
check("document view opens", !$("view-doc").hidden && $("view-search").hidden && d.querySelector("#doc h2").textContent.length > 0);
check("answers are shown", d.querySelectorAll("#doc .answer").length > 0);
check("attribution + licence link", d.querySelector(".attribution a[href*='creativecommons']") !== null && d.querySelector(".attribution").textContent.includes("Question by"));
check("URL has ?doc=", w.location.search.includes("doc="));
$("back-btn").click(); await sleep(700);
check("back returns to results", !$("view-search").hidden && d.querySelectorAll(".hit").length > 0);

// ---- add document: manual
d.querySelector("#tab-add").click();
check("add view opens", !$("view-add").hidden && $("view-search").hidden);
$("add-title").value = "Manual probe zzmanualfe"; $("add-body").value = "Some body text zzmanualfe"; $("add-tags").value = "git, test"; $("add-author").value = "Tester";
fire($("form-manual"), "submit"); await sleep(700);
check("manual add succeeds", $("add-status").classList.contains("ok") && $("add-status").textContent.includes("Added 1 document"), $("add-status").textContent);
d.querySelector("#tab-search").click(); await sleep(100);
await search("zzmanualfe");
check("added document is searchable at once", d.querySelectorAll(".hit").length === 1);

// ---- add document: JSON + text upload, and an upload error
d.querySelector("#tab-add").click();
d.querySelector('.subtab[data-mode="json"]').click();
check("JSON upload form is shown", !$("form-json").hidden && $("form-manual").hidden);
setFile($("file-json"), "docs.json", JSON.stringify([{ title: "J1 zzjsonfe", body: "b" }, { title: "J2", body: "zzjsonfe b", tags: ["x"] }]));
fire($("form-json"), "submit"); await sleep(800);
check("JSON upload succeeds (2 docs)", $("add-status").textContent.includes("Added 2 documents"), $("add-status").textContent);
setFile($("file-json"), "bad.json", "{not json");
fire($("form-json"), "submit"); await sleep(800);
check("bad JSON shows a readable error", $("add-status").classList.contains("error") && $("add-status").textContent.includes("invalid JSON"), $("add-status").textContent);
d.querySelector('.subtab[data-mode="text"]').click();
setFile($("file-text"), "note.txt", "Text upload title zztextfe\nsecond line zztextfe");
fire($("form-text"), "submit"); await sleep(800);
check("text upload succeeds", $("add-status").textContent.includes("Added 1 document"), $("add-status").textContent);

// ---- XSS safety
d.querySelector("#tab-search").click(); await sleep(100);
await search("zzxss");
d.querySelector(".hit-title").click(); await sleep(700);
check("document HTML is NOT executed", w.__xss === undefined, String(w.__xss));
check("document title shown as literal text", d.querySelector("#doc h2").textContent.includes("<img src=x"), d.querySelector("#doc h2").textContent);

// ---- error handling: server unreachable
d.querySelector("#tab-search").click(); await sleep(100);
const realFetch = w.fetch;
w.fetch = () => Promise.reject(new TypeError("network down"));
await search("git");
check("network error is shown with a Retry button", $("status").classList.contains("error") && $("status").textContent.includes("Cannot reach") && $("status").querySelector("button"), $("status").textContent);
w.fetch = realFetch;
$("status").querySelector("button").click(); await sleep(700);
check("Retry works after the server is back", d.querySelectorAll(".hit").length > 0 && !$("status").classList.contains("error"));
await search("   ");
check("empty search is rejected politely", $("status").classList.contains("error"));

console.log(failed ? `\n${failed} check(s) FAILED` : "\nALL FRONTEND CHECKS PASSED");
process.exit(failed ? 1 : 0);
