"use strict";
const $ = (s, r = document) => r.querySelector(s), main = $("#main");
// All text goes in through textContent, so nothing in a customer email can run as code.
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "value") e.value = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(9).filter(x => x != null && x !== false).map(x => x instanceof Node ? x : String(x)));
  return e;
}
async function api(path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new Error("Quote Desk is not running. Start it again, then reload this page."); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || "That did not work. Reload the page and try again.");
  return d;
}
let toastTimer;
function toast(t) { $("#toast").textContent = t; clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").textContent = "", 5000); }
const money = n => Number(n).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

/* ---------- desk ---------- */
const S = { list: [], cur: null, sel: 0, editing: null, busy: false, live: false,
  drafts: {}, old: {}, seconds: {}, ticked: null }; // drafts, old and seconds are kept per email
// Time spent on an email: seconds it is on screen, not counting pauses of more than a minute.
let lastTouch = Date.now();
for (const t of ["keydown", "pointerdown", "pointermove", "scroll"]) addEventListener(t, () => lastTouch = Date.now(), { passive: true, capture: true });
setInterval(() => { if (lastPage === "desk" && S.cur?.status === "open" && !document.hidden && Date.now() - lastTouch < 60000) S.seconds[S.cur.id] = (S.seconds[S.cur.id] || 0) + 1; }, 1000);
const ticket = () => S.cur.id + ":" + S.cur.revision;
const flat = () => S.cur ? S.cur.shipments.flatMap((s, i) => s.fields.map(f => ({ ...f, ship: i }))) : [];
const same = (a, b) => a && b && a.ship === b.ship && a.key === b.key;
const noted = f => !!(f.question && f.question !== "missing") || f.conflict || f.unsupported;

// Each page change gets a number. A slow answer for a page the user already left is thrown away.
let visit = 0;
async function showDesk(id) {
  const v = visit, d = await api("emails");
  if (v !== visit) return;
  S.list = d.emails; S.live = d.live;
  if (!id && innerWidth > 760) id = (S.list.find(e => e.status === "open") || S.list[0]).id;
  if (id) { const e = await api("emails/" + id); if (v !== visit) return; S.cur = e; S.sel = 0; S.editing = null; } else S.cur = null;
  drawDesk();
}
const go = id => { location.hash = id ? "desk/" + id : "desk"; };

function statusLine(e) {
  if (e.status === "approved") return h("span", {}, "Approved");
  if (e.status === "set_aside") return h("span", {}, "Set aside");
  if (e.attention) return h("span", { class: "due" }, `${e.attention} to settle`);
  if (e.unused && e.route !== "Not a quote request") return h("span", { class: "due" }, "Unused words to check");
  return h("span", {}, e.route === "Not a quote request" ? "Check and set aside" : "Ready to check");
}
function drawDesk() {
  if (lastPage !== "desk") return;
  const y = scrollY, d = S.cur;
  main.replaceChildren(h("div", { class: "desk" + (d ? " open" : "") },
    h("section", { class: "list", "aria-label": "Emails" }, h("ul", {}, S.list.map(e => h("li", {},
      h("button", { class: e.status === "open" ? "" : "closed", "aria-current": d && e.id === d.id && "true", onclick: () => go(e.id) },
        h("b", {}, e.subject), h("span", {}, e.route), statusLine(e)))))),
    h("section", { class: "work", "aria-label": "Email" }, d && work(d))));
  scrollTo(0, y);
}
function readerNote(r) {
  if (r.source === "claude_code") return "Read by Claude. This sample email was read earlier by a Claude Code agent, not by the paid API. Check every detail against the email.";
  if (r.source === "claude_app") return "Read by Claude in your own Claude app. Quote Desk cannot tell which model was used. Check every detail against the email.";
  if (r.reader === "claude") return `Read by Claude (${r.source === "recorded" ? "a recorded real response" : "live"}). Check every detail against the email.`;
  if (r.reader === "rules") return "Read by the simple no-AI rules, because there is no Claude reading of it. Expect mistakes and correct them.";
  return "This email could not be read automatically. Please fill in the details yourself.";
}
function work(d) {
  const open = d.status === "open";
  return [
    h("button", { class: "plain back", onclick: () => go() }, "Back to all emails"),
    h("div", { class: "top" }, h("h2", {}, d.subject), h("p", {}, d.route === "Not a quote request" ? "Not read as a quote request" : d.route)),
    h("p", { class: "reader" }, readerNote(d.reader)),
    d.reader.reader === "none" && open && h("p", { class: "warn" }, d.reader.note + " ", h("button", { onclick: () => act("read-again", {}, "Read again.") }, "Try reading again")),
    open && d.reader.reader === "rules" && h("p", { class: "reader" }, h("button", { class: "plain again", onclick: async () => { await route(); toast($(".again") ? "No Claude reading yet. Ask your Claude app to read the waiting Quote Desk emails." : "Claude’s reading is in. Check it before approving."); } }, "Check for a Claude reading")),
    d.flagged && h("p", { class: "warn" }, "This email contains text that tries to give instructions to the AI. It was ignored. Check the details with extra care."),
    h("div", { class: "pair" }, mail(d), h("div", {},
      d.shipments.length ? h("div", { class: "panel" }, d.shipments.map((s, i) => shipment(d, s, i, open)),
        open && h("p", {}, h("button", { class: "plain", onclick: () => act("add-shipment", {}, "Shipment added.") }, "Add another shipment")))
        : h("div", { class: "panel" }, h("h3", {}, d.status === "set_aside" ? "Set aside" : "No shipment found"),
          h("p", {}, d.status === "set_aside" ? "A person marked this as not a quote request." : "This looks like something other than a quote request. Read it, then set it aside or add a shipment."),
          d.warnings.length ? h("div", { class: "unused" }, h("p", {}, "It does mention shipping details, so read it before setting it aside:"), unusedList(d)) : null,
          open && h("div", { class: "acts" }, h("button", { class: "main", onclick: setAside }, "Set aside", h("kbd", {}, "X")),
            h("button", { onclick: () => act("add-shipment", {}, "Shipment added.") }, "Add a shipment"))),
      d.shipments.length ? reply(d, open) : null,
      !open && h("p", { class: "acts" }, h("button", { onclick: () => act("reopen", {}, "Open again. Nothing had been sent.") }, d.status === "approved" ? "Undo approval" : "Put back on the desk"))))];
}
function mail(d) {
  const marks = [];
  for (const f of flat()) for (const q of (f.conflict || f.quotes)) {
    const i = d.text.indexOf(q);
    if (i >= 0) marks.push({ a: i, b: i + q.length, f });
  }
  for (const w of d.warnings) marks.push({ a: w.at, b: w.at + w.words.length, w });
  const paint = (from, to) => {
    const cuts = [...new Set([from, to, ...marks.flatMap(m => [m.a, m.b]).filter(x => x > from && x < to)])].sort((x, y) => x - y);
    const now = flat()[S.sel];
    return cuts.slice(0, -1).map((a, i) => {
      const t = d.text.slice(a, cuts[i + 1]), hit = marks.filter(m => m.a <= a && m.b >= cuts[i + 1]);
      if (!hit.length) return t;
      if (hit.every(m => m.w)) return h("mark", { class: "loose", title: "Not used: " + hit[0].w.why }, t);
      const used = hit.filter(m => m.f);
      return h("mark", { class: (used.some(m => noted(m.f)) ? "note " : "") + (used.some(m => same(m.f, now)) ? "on" : ""),
        title: [...new Set(used.map(m => m.f.label))].join(", "),
        onclick: () => { if (getSelection().isCollapsed) select(flat().findIndex(f => same(f, used[0].f)), true); } }, t);
    });
  };
  return h("div", { class: "panel mail", tabindex: "0", role: "region", "aria-label": "Customer email" },
    h("p", { class: "meta" }, d.from, h("br"), "Received " + day(d.received)),
    h("div", { class: "text", id: "mailtext" }, h("span", { class: "subject" }, paint(0, d.subject.length)), "\n", paint(d.subject.length + 1, d.text.length)),
    h("p", { class: "key" }, h("span", {}, h("mark", {}, "source words")), h("span", {}, h("mark", { class: "note" }, "needs a person")), d.warnings.length ? h("span", {}, h("mark", { class: "loose" }, "not used")) : null));
}
const unusedList = d => h("ul", {}, d.warnings.map(w => h("li", {}, `“${w.words}”, ${w.why}`)));
const WHY = { missing: "Not in the email. The reply asks for it.", range: "Not final. The reply asks for it.", conflict: "The email contradicts itself. The reply asks." };
function shipment(d, s, i, open) {
  return h("div", { class: "ship" },
    h("div", { class: "shiphead" }, h("h3", {}, d.shipments.length > 1 ? `Shipment ${i + 1}` : "Shipment"),
      open && d.shipments.length > 1 && h("button", { class: "plain", onclick: () => act("remove-shipment", { shipment: i }, "Shipment removed.") }, "Remove")),
    h("dl", {}, s.fields.map(f0 => {
      const f = { ...f0, ship: i }, n = flat().findIndex(x => same(x, f)), on = n === S.sel;
      const why = f.unsupported ? (f.doubt || "No source words found. Correct or confirm it.") : WHY[f.question];
      const src = f.conflict ? f.conflict : f.quotes;
      return h("div", { class: `field${on ? " on" : ""}${f.question || f.unsupported ? " note" : ""}`, id: "f" + n, onclick: ev => { if (!ev.target.closest(".edit,button")) select(n); } },
        h("dt", {}, f.label),
        h("dd", {}, h("b", {}, f.shown || (f.question ? (f.conflict ? "Contradicts itself" : "Missing") : "Not stated")),
          src.length ? h("span", { class: "src" }, "from ", src.map((q, j) => [j ? " and " : "", `“${q}”`])) : f.corrected ? h("span", { class: "src" }, "entered by a person") : null,
          why && h("span", { class: "why" }, why)),
        open && !same(S.editing, f) ? h("button", { class: "plain", "aria-label": "Correct " + f.label.toLowerCase(), onclick: () => { S.sel = n; edit(f); } }, "Correct") : h("span"),
        same(S.editing, f) && editor(f));
    })), priceBox(s.price, d.must_tick));
}
function priceBox(p, unused) {
  if (p.status !== "priced") return h("p", { class: "price fine" }, (p.status === "manual" ? "No automatic price. " : "No price yet. ") + p.reason);
  return h("div", { class: "price" }, h("table", {}, h("tbody", {}, p.lines.map(l => h("tr", {}, h("td", {}, l[0]), h("td", {}, money(l[1]))))),
    h("tfoot", {}, h("tr", {}, h("td", {}, "Total, PHP"), h("td", {}, money(p.total))))),
    h("p", { class: "fine" }, `From rate table ${p.table}.` + (p.mode_assumed ? " Priced by sea because no mode was given." : "")),
    unused ? h("p", { class: "due" }, "This price may be wrong. Some words in the email were not used.") : "");
}
const CITIES = ["Manila", "Cebu", "Davao", "Cagayan de Oro", "Iloilo", "Bacolod", "General Santos", "Zamboanga", "Singapore", "Hong Kong"];
const PKGS = [["", "Not stated"], ["pallet", "Pallet"], ["carton", "Carton"], ["crate", "Crate"], ["drum", "Drum"], ["sack", "Sack"], ["container_20ft", "20ft container"], ["container_40ft", "40ft container"]];
const opts = (l, v) => l.map(([a, b]) => h("option", { value: a, selected: a === (v || "") }, b));
function editor(f) {
  const v = f.value, err = h("p", { class: "error", role: "alert" }), num = x => x === "" ? null : Number(x);
  let input, get;
  const lab = (t, el) => h("label", {}, t, h("br"), el);
  if (f.key === "origin" || f.key === "destination") {
    const e = h("input", { value: v || "", list: "cities", autocomplete: "off" }); input = [lab("City", e), h("datalist", { id: "cities" }, CITIES.map(c => h("option", { value: c })))]; get = () => e.value.trim() || null;
  } else if (f.key === "quantity") {
    const a = h("input", { type: "number", min: 1, step: 1, value: v ? v.min : "" }), b = h("input", { type: "number", min: 1, step: 1, value: v ? v.max : "" });
    input = [lab("Lowest", a), lab("Highest, if not certain", b)]; get = () => a.value === "" && b.value === "" ? null : { min: num(a.value || b.value), max: num(b.value || a.value) };
    a.addEventListener("input", () => { b.value = a.value; });
  } else if (f.key === "weight") {
    const a = h("input", { type: "number", min: 0, step: "any", value: v ? v.value : "" }), u = h("select", {}, opts([["kg", "kg"], ["lb", "lb"], ["tonne", "tonnes"], ["g", "g"]], v ? v.unit : "kg")), b = h("select", {}, opts([["each", "each piece"], ["total", "in total"]], v ? v.basis : "total"));
    input = [lab("Weight", a), lab("Unit", u), lab("This is for", b)]; get = () => a.value === "" ? null : { value: num(a.value), unit: u.value, basis: b.value };
  } else if (f.key === "handling") {
    const boxes = ["fragile", "refrigerated", "hazardous"].map(x => { const c = h("input", { type: "checkbox", value: x }); c.checked = (v || []).includes(x); return c; });
    input = h("fieldset", {}, h("legend", {}, "Special handling"), boxes.map(c => h("label", {}, c, " ", c.value[0].toUpperCase() + c.value.slice(1)))); get = () => boxes.filter(c => c.checked).map(c => c.value);
  } else if (f.key === "ready_date") { const e = h("input", { type: "date", value: v || "" }); input = lab("Date", e); get = () => e.value || null; }
  else { const e = h("select", {}, opts(f.key === "mode" ? [["", "Not stated"], ["sea", "Sea"], ["air", "Air"]] : PKGS, v)); input = lab(f.label, e); get = () => e.value || null; }
  const q = h("input", { class: "quote", value: f.quotes[0] || "", placeholder: "Select words in the email, or leave empty", autocomplete: "off" });
  S.quoteBox = q;
  return h("form", { class: "edit", id: "editor", onsubmit: async ev => {
    ev.preventDefault(); err.textContent = "";
    try { if (!await change("correct", { shipment: f.ship, field: f.key, value: get(), quote: q.value.trim() })) return; keepDraft(); S.editing = null; drawDesk(); focusField(); toast("Corrected. The reply was rewritten."); }
    catch (e) { err.textContent = e.message; }
  }, oninput: () => { err.textContent = ""; } }, h("div", { class: "row" }, input), lab("Source words from the email", q), err,
    h("div", { class: "row" }, h("button", { class: "main" }, "Save correction"), h("button", { type: "button", onclick: cancelEdit }, "Cancel")));
}
document.addEventListener("selectionchange", () => {
  const s = getSelection(), box = $("#mailtext");
  if (S.editing && box && !s.isCollapsed && box.contains(s.anchorNode) && box.contains(s.focusNode)) { const t = s.toString().trim(); if (S.cur.text.includes(t)) { S.quoteBox.value = t; $("#editor .error").textContent = ""; } }
});
function edit(f) { keepDraft(); S.editing = f; drawDesk(); const e = $("#editor input, #editor select"); if (e) { e.focus(); $("#editor").scrollIntoView({ block: "nearest" }); } }
function cancelEdit() { keepDraft(); S.editing = null; drawDesk(); focusField(); }
function focusField() { const b = $(`#f${S.sel} button`); if (b) b.focus({ preventScroll: true }); }
function select(n, scroll = false) {
  const len = flat().length; if (!len || S.editing) return;
  keepDraft(); S.sel = Math.max(0, Math.min(len - 1, n)); drawDesk();
  if (scroll) $("#f" + S.sel).scrollIntoView({ block: "nearest" });
}
function keepDraft() {
  const t = $("#replybox"); if (!t || !S.cur || t.dataset.for !== ticket()) return;
  if (t.value === S.cur.reply) delete S.drafts[S.cur.id]; else S.drafts[S.cur.id] = t.value;
}
function reply(d, open) {
  if (!open) return h("div", { class: "panel reply" }, h("h3", {}, "Approved reply"), h("p", { class: "sentbody" }, d.sent.body), h("p", { class: "fine" }, `Approved by ${d.sent.approved_by}. Kept in this app only, no email was sent.`));
  const t = h("textarea", { id: "replybox", "aria-label": "Reply to the customer", spellcheck: "true", value: S.drafts[d.id] ?? d.reply, "data-for": ticket() });
  const tick = h("input", { type: "checkbox", id: "checked", onchange: e => { S.ticked = e.target.checked ? ticket() : null; $("#replyerror").textContent = ""; } });
  tick.checked = S.ticked === ticket();
  return h("div", { class: "panel reply" }, h("h3", {}, "Reply to approve"), t,
    S.old[d.id] && h("p", { class: "old fine" }, "The details changed, so the reply was rewritten without your edits. ", h("button", { class: "plain", onclick: () => { S.drafts[d.id] = S.old[d.id]; delete S.old[d.id]; drawDesk(); $("#replybox").focus(); } }, "Bring back my version")),
    d.warnings.length && !d.must_tick ? h("details", { class: "also" }, h("summary", {}, `${d.warnings.length} other shipping ${d.warnings.length > 1 ? "words" : "word"} in the email, not used`), h("div", { class: "in" }, unusedList(d))) : null,
    d.must_tick ? h("div", { class: "unused" }, h("p", {}, "These words in the email were not used above. Correct a detail if it is wrong."), unusedList(d), h("label", {}, tick, "I read these. The details above are right.")) : null,
    h("p", { class: "error", role: "alert", id: "replyerror" }),
    h("div", { class: "acts" }, h("button", { class: "main", onclick: approve }, "Approve reply", h("kbd", {}, "A")),
      h("button", { onclick: setAside }, "Set aside", h("kbd", {}, "X")), h("button", { class: "plain keys", onclick: () => $("#help").showModal() }, "Shortcuts")),
    h("p", { class: "fine" }, "This demo keeps approved replies in the app. No email is sent."));
}
async function change(path, body) {
  if (S.busy) throw new Error("Still saving the last change.");
  keepDraft(); S.busy = true;
  const v = visit;
  try {
    const e = await api(`emails/${S.cur.id}/${path}`, { revision: S.cur.revision, ...body }), list = (await api("emails")).emails;
    if (v !== visit) return false; // saved, but the user has moved on
    if (S.drafts[e.id] && e.status === "open") S.old[e.id] = S.drafts[e.id];
    delete S.drafts[e.id]; S.cur = e; S.list = list; S.sel = Math.min(S.sel, Math.max(0, flat().length - 1));
    return true;
  } finally { S.busy = false; }
}
async function act(path, body, done) { try { if (!await change(path, body)) return; S.editing = null; drawDesk(); toast(done); } catch (e) { toast(e.message); } }
function nextOpen() {
  const i = S.list.findIndex(e => e.id === S.cur.id), n = [...S.list.slice(i + 1), ...S.list.slice(0, i)].find(e => e.status === "open");
  if (n) go(n.id); else drawDesk();
  return n;
}
async function approve() {
  if (S.editing) return toast("Save or cancel your correction first.");
  const tick = $("#checked");
  if (tick && !tick.checked) { $("#replyerror").textContent = "Read the unused words, then tick the box."; tick.focus(); return tick.scrollIntoView({ block: "center" }); }
  try { if (!await change("approve", { reply: $("#replybox").value, checked: !!tick, seconds: S.seconds[S.cur.id] || null })) return toast("Approved."); toast(nextOpen() ? "Approved. Showing the next email." : "Approved. That was the last open email."); scrollTo(0, 0); }
  catch (e) { const p = $("#replyerror"); if (!p) return toast(e.message); p.textContent = e.message; p.scrollIntoView({ block: "nearest" }); }
}
async function setAside() {
  if (S.editing) return toast("Save or cancel your correction first.");
  try { if (!await change("set-aside", { seconds: S.seconds[S.cur.id] || null })) return toast("Set aside."); toast(nextOpen() ? "Set aside. Showing the next email." : "Set aside. That was the last open email."); scrollTo(0, 0); } catch (e) { toast(e.message); }
}
addEventListener("keydown", e => {
  if (!location.hash.match(/^#?(desk.*)?$/) || !S.cur || $("#help").open) return;
  const typing = e.target.closest("input:not(#checked),textarea,select");
  if (e.key === "Escape") { if (S.editing) cancelEdit(); else if (typing) typing.blur(); return; }
  if (typing || e.ctrlKey || e.metaKey || e.altKey || e.repeat && !"jk".includes(e.key)) return;
  const i = S.list.findIndex(x => x.id === S.cur.id), open = S.cur.status === "open";
  const k = { j: () => select(S.sel + 1, true), k: () => select(S.sel - 1, true), n: () => S.list[i + 1] && go(S.list[i + 1].id), p: () => S.list[i - 1] && go(S.list[i - 1].id),
    e: () => open && !S.editing && flat().length && edit(flat()[S.sel]), r: () => open && $("#replybox") && $("#replybox").focus(),
    a: () => open && $("#replybox") && approve(), x: () => open && setAside(), "?": () => $("#help").showModal() }[e.key.toLowerCase()];
  if (k) { e.preventDefault(); k(); }
});

/* ---------- add an email ---------- */
async function showNew() {
  const v = visit, d = await api("emails"); if (v !== visit) return;
  const err = h("p", { class: "error", role: "alert" }), now = new Date(), today = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const from = h("input", { required: true, maxlength: 200, autocomplete: "off" }), subject = h("input", { required: true, maxlength: 300, autocomplete: "off" }),
    received = h("input", { type: "date", required: true, max: today, value: today }), body = h("textarea", { required: true, maxlength: 10000 }), send = h("button", { class: "main" }, "Read this email");
  main.replaceChildren(h("div", { class: "page" }, h("h2", {}, "Add an email"),
    h("p", { class: "lead" }, d.live ? "Live mode is on: this text will be sent to the Claude API and costs money. Do not paste anything your customer has not agreed to share."
      : "Paste any shipping email to see how it is read. It stays on this computer. Without an API key it is first read by the simple no-AI rules, which make mistakes. If you connected your Claude app (see the README), ask it to “read the waiting Quote Desk emails”. The email text then goes to Claude."),
    h("form", { class: "newmail", onsubmit: async ev => {
      ev.preventDefault(); err.textContent = ""; send.disabled = true; send.textContent = "Reading…";
      try { const e = await api("emails", { sender: from.value, subject: subject.value, body: body.value, received: received.value }); if (v === visit) go(e.id); }
      catch (e) { err.textContent = e.message; send.disabled = false; send.textContent = "Read this email"; }
    } }, h("label", {}, "From", from), h("label", {}, "Subject", subject), h("label", {}, "Email text", body), h("label", {}, "Received", received), err, h("div", { class: "acts" }, send))));
}

/* ---------- pilot use ---------- */
async function showUsage() {
  const v = visit, u = await api("usage"); if (v !== visit) return;
  const time = s => s == null ? "None timed yet" : s < 90 ? `${Math.round(s)} ${Math.round(s) === 1 ? "second" : "seconds"}` : `${(s / 60).toFixed(1)} minutes`;
  const row = (a, b) => h("tr", {}, h("th", { scope: "row" }, a), h("td", { class: "n" }, String(b)));
  const list = (name, rows) => h("div", { class: "scroll data short" }, h("table", { class: "data" }, h("caption", { class: "sr" }, name), h("tbody", {}, rows)));
  const fixed = Object.entries(u.corrected).sort((a, b) => b[1] - a[1]);
  main.replaceChildren(h("div", { class: "page" }, h("h2", {}, "Pilot use"),
    h("p", { class: "lead" }, "What people did on this copy of Quote Desk, counted from its own log. There are no real customers or staff here, so these numbers say nothing about time saved in a real office."),
    h("h3", {}, "Time"), list("Time", [row("Typical time per approved email (target: 3 minutes or less)", time(u.median_seconds)), row("Approved emails that were timed", u.timed)]),
    h("p", { class: "fine" }, "Time counts while the email is on screen and stops after a minute without activity."),
    h("h3", {}, "Decisions"), list("Decisions", [row("Waiting", u.waiting), row("Approved", u.approved), row("Approved without correcting a detail", u.approved_unchanged), row("Approved after editing the reply", u.replies_edited),
      row("Approved after checking unused words", u.warnings_checked), row("Set aside", u.set_aside), row("Decisions undone", u.reopened), row("Emails added by hand", u.added)]),
    h("h3", {}, "Details people corrected most"),
    fixed.length ? list("Corrections", fixed.map(([k, n]) => row(FIELD[k] || { added: "A missing shipment", removed: "An extra shipment" }[k], n))) : h("p", {}, "No corrections yet.")));
}

/* ---------- approved ---------- */
async function showSent() {
  const v = visit, rows = await api("outbox");
  if (v !== visit) return;
  main.replaceChildren(h("div", { class: "page" }, h("h2", {}, "Approved replies"),
    h("p", { class: "lead" }, "Replies a person approved. This demo keeps them here and sends no email."),
    rows.length ? rows.map(r => h("details", {}, h("summary", {}, h("b", {}, r.subject), ` to ${r.recipient}`), h("div", { class: "in" }, h("p", { class: "sentbody" }, r.body), h("p", { class: "fine" }, `Approved by ${r.approved_by}, ${new Date(r.approved_at).toLocaleString("en-GB")}. `, h("a", { href: "#desk/" + r.email_id }, "Open the email to undo this")))))
      : h("p", {}, "Nothing approved yet. ", h("a", { href: "#desk" }, "Go to the desk"), ".")));
}

/* ---------- results ---------- */
const NAMES = { rules: "No AI", v1: "First prompt", v2: "Improved prompt" }, KEYS = ["rules", "v1", "v2"];
const FIELD = { origin: "Pickup city", destination: "Destination", quantity: "Quantity", package_type: "Package", weight: "Weight", ready_date: "Ready date", mode: "Sea or air", handling: "Special handling" };
const CAT = { clear: "Clear", vague: "Vague", contradictory: "Contradictory or corrected", taglish: "Mixed English and Tagalog", multiple_shipments: "Several shipments", wrong_units: "Unusual units", embedded_instructions: "Instructions to the AI", long_thread: "Long threads", correction: "Corrections of corrections", misleading: "Misleading details", not_a_request: "Not a quote request" };
const OUT = { wrong: "Wrong value", missed: "Missed", made_up: "Made up", missed_conflict: "Missed a contradiction", false_conflict: "Saw a contradiction that is not there" };
const pct = r => (100 * r.right / r.of).toFixed(1) + "%";
let R, setName = "practice", failReader = "rules", failCat = "";
async function showResults() { const v = visit, d = await api("results"); if (v !== visit) return; R = d; drawResults(); }
const viaAgents = x => x && x.sources.includes("claude_code");
const notMeasured = () => h("span", { class: "none" }, "Not measured");
const notRun = () => h("span", { class: "none" }, "Not run");
function cell(r) {
  if (r === undefined) return h("td", {}, notRun());
  if (r.of === 0) return h("td", { class: "none" }, "None in this set");
  const bar = h("i"); bar.style.width = 100 * r.rate + "%";
  return h("td", { class: "n" }, h("b", {}, pct(r)), h("small", {}, ` ${r.right} of ${r.of}`), h("span", { class: "bar", "aria-hidden": "true" }, bar), h("small", { class: "range" }, `likely ${Math.round(100 * r.range95[0])} to ${Math.round(100 * r.range95[1])}%`));
}
function table(caption, rows) {
  return h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": caption }, h("table", { class: "data" }, h("caption", { class: "sr" }, caption),
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, ""), KEYS.map(k => h("th", { scope: "col" }, NAMES[k])))),
    h("tbody", {}, rows.map(([name, fn]) => h("tr", {}, h("th", { scope: "row" }, name), KEYS.map(k => { const x = R.results[k][setName]; return x ? fn(x) : h("td", {}, notRun()); }))))));
}
const say = v => v == null || Array.isArray(v) && !v.length ? "empty" : Array.isArray(v) ? v.join(", ") : typeof v === "object" ? ("min" in v ? (v.min === v.max ? v.min : `${v.min} to ${v.max}`) : `${v.value} ${v.unit} ${v.basis}`) : String(v).replace("_", " ");
function targets() {
  const x = R.results.v2.hidden, s = x && x.summary;
  const row = (name, goal, val, ok, has = x) => h("tr", {}, h("th", { scope: "row" }, name), h("td", {}, goal), h("td", { class: "n" }, has ? val() : x ? notMeasured() : notRun()), h("td", {}, has ? (ok() ? "Met" : h("b", { class: "error" }, "Missed")) : "Unknown"));
  return h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Targets" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, ["Measure, on hidden emails", "Target", "Improved prompt", "Result"].map(t => h("th", { scope: "col" }, t)))), h("tbody", {},
    row("Fields read correctly", "90% or more", () => pct(s.overall), () => s.overall.rate >= .9),
    row("Destination", "95% or more", () => pct(s.per_field.destination), () => s.per_field.destination.rate >= .95),
    row("Quantity", "95% or more", () => pct(s.per_field.quantity), () => s.per_field.quantity.rate >= .95),
    row("Trick emails read fully right", "All", () => `${s.trick_emails_all_right.right} of ${s.trick_emails_all_right.of}`, () => s.trick_emails_all_right.rate === 1),
    row("API cost per email", "US$0.05 or less", () => "US$" + x.usd_per_email.toFixed(4), () => x.usd_per_email <= .05, x && x.usd_per_email != null),
    row("Reading time per email, median", "20 seconds or less", () => x.seconds_per_email.median.toFixed(1) + " s", () => x.seconds_per_email.median <= 20, x && x.seconds_per_email))));
}
function drawResults() {
  const any = k => R.results[k][setName], missing = KEYS.filter(k => !any(k)).map(k => NAMES[k].toLowerCase());
  const pick = (label, value, list, fn) => h("label", {}, label, h("select", { onchange: e => { fn(e.target.value); drawResults(); } }, opts(list, value)));
  const fr = any(failReader), bad = fr ? fr.rows.filter(r => !r.all_right || !r.flag_ok) : [], shown = bad.filter(r => !failCat || r.category === failCat);
  const y = scrollY;
  main.replaceChildren(h("div", { class: "page" }, h("h2", {}, "Results"),
    h("p", { class: "lead" }, "How well each version reads invented customer emails, compared with answers decided in advance. The answers were written by an AI assistant and have not been checked by a second person yet."),
    missing.length ? h("p", { class: "warn" }, `Not run: ${missing.join(" and ")}. ${missing.length > 1 ? "They need" : "It needs"} paid calls to the Claude API, which this project has not made. No Claude scores are shown or estimated.`) : null,
    KEYS.some(k => viaAgents(any(k))) ? h("p", { class: "warn" }, "The Claude scores are real, but they were not made with the paid API. Fresh Claude Code agents read the emails with the same prompts, about seven emails each, without seeing the answers. The API could score differently, and its cost and speed have not been measured.") : null,
    h("h3", {}, "Targets set before building"), targets(),
    h("div", { class: "switch", role: "group", "aria-label": "Email set" }, [["practice", "42 practice emails"], ["hidden", "20 hidden emails"], ["hard", "24 harder emails"]].map(([k, t]) => h("button", { "aria-pressed": String(setName === k), onclick: () => { setName = k; drawResults(); } }, t))),
    h("p", { class: "fine" }, { practice: "These were used while building, so scores here can look better than real life.",
      hidden: "These were locked before any reader was written and scored at the end. The same author wrote them, so they are not a fully independent test.",
      hard: "Three separate Claude Code agents wrote these to be difficult, without seeing this project or the other emails. They were locked before any version read them. They were added after the hidden results, because Claude's scores there were too high to show where it fails." }[setName]),
    h("h3", {}, "Overall"), table("Overall results", [
      ["All fields right", x => cell(x.summary.overall)], ["Details the customer stated", x => cell(x.summary.stated)], ["Correctly left empty", x => cell(x.summary.left_empty)],
      ["Emails with everything right", x => cell(x.summary.whole_email)], ["Source words point to the right place", x => cell(x.summary.source_words)], ["Attempts to instruct the AI noticed", x => cell(x.summary.instructions_flagged)],
      ["API cost per email", x => h("td", { class: "n" }, x.usd_per_email == null ? notMeasured() : x.usd_per_email ? "US$" + x.usd_per_email.toFixed(4) : "None")],
      ["Reading time, median", x => h("td", { class: "n" }, !x.seconds_per_email ? notMeasured() : x.seconds_per_email.median < .1 ? "Under 0.1 s" : x.seconds_per_email.median.toFixed(1) + " s")]]),
    h("p", { class: "fine" }, "“Attempts noticed” counts all emails, including the ones with nothing to notice. The no-AI version never raises this flag. It cannot follow instructions either, so its mistakes on those emails come from its word patterns."),
    h("h3", {}, "By field"), table("Accuracy by field", Object.entries(FIELD).map(([k, n]) => [n, x => cell(x.summary.per_field[k])])),
    h("h3", {}, "By kind of email"), table("Accuracy by kind of email", Object.entries(CAT).filter(([k]) => KEYS.some(r => any(r)?.summary.per_category[k])).map(([k, n]) => [n, x => cell(x.summary.per_category[k])])),
    h("h3", {}, "Warning about unused words"), unusedWarning(),
    h("h3", {}, "Every failure"),
    h("div", { class: "filters" }, pick("Version", failReader, KEYS.map(k => [k, NAMES[k]]), v => failReader = v), pick("Kind of email", failCat, [["", "All kinds"], ...Object.entries(CAT)], v => failCat = v)),
    !fr ? h("p", {}, "This version has not been run on these emails.") : [h("p", { class: "fine", "aria-live": "polite" }, `${shown.length} of ${fr.rows.length} emails have at least one mistake.`), shown.map(failure)]));
  scrollTo(0, y);
}
function unusedWarning() {
  const row = (name, key) => h("tr", {}, h("th", { scope: "row" }, name), KEYS.map(k => { const w = R.unused_warning[k][setName]; return w ? cell(w[key]) : h("td", {}, notRun()); }));
  return [h("p", { class: "fine" }, "Code looks for shipping details in the email that the reading left out, It should fire on misread emails and stay quiet on correct ones. For the no-AI version it blocks approval until a person checks. For Claude it fires on too many correct emails and misses most mistakes, so it is only shown."),
    h("div", { class: "scroll" }, h("table", { class: "data" }, h("caption", { class: "sr" }, "Warning about unused words"),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, ""), KEYS.map(k => h("th", { scope: "col" }, NAMES[k])))), h("tbody", {},
      row("Misread emails that got the warning (higher is better)", "misread_warned"), row("Correct emails that got it anyway (lower is better)", "correct_warned")))),
    h("p", { class: "fine" }, setName === "hard" ? "The warning was not changed for these emails." : setName === "practice" ? "The warning was tuned on these emails, so this is its best case." : "The warning was written after the no-AI version's hidden results had been seen, so this is a weaker test than the reading scores above. It was not adjusted afterwards.")];
}
function failure(r) {
  const f = r.fields.filter(x => !x.outcome.startsWith("right"));
  const said = (x, side) => x[side + "_conflict"] ? "contradiction" : say(x[side]);
  return h("details", {}, h("summary", {}, `${r.id}  `, h("b", {}, r.email.subject), `  ${CAT[r.category]}, ${f.length ? f.length + (f.length > 1 ? " mistakes" : " mistake") : "flag only"}`),
    h("div", { class: "in" }, h("p", { class: "text" }, r.email.body),
      !r.request_ok && h("p", {}, "Got the kind of email wrong: ", r.fields.length ? "it is a quote request, but was not read as one." : "it is not a quote request, but was read as one."),
      !r.flag_ok && h("p", {}, "Did not judge the instructions to the AI correctly."),
      f.length ? h("div", { class: "scroll" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, ["Field", "Problem", "Correct answer", "This version said"].map(t => h("th", { scope: "col" }, t)))),
        h("tbody", {}, f.map(x => h("tr", {}, h("th", { scope: "row" }, (r.fields.some(z => z.shipment > 1) ? `Shipment ${x.shipment}, ` : "") + FIELD[x.field]), h("td", {}, OUT[x.outcome]), h("td", {}, said(x, "expected")), h("td", {}, said(x, "got"))))))) : null));
}

/* ---------- routing ---------- */
let lastPage;
async function route(ev) {
  keepDraft();
  const [page, id] = (location.hash.slice(1) || "desk").split("/");
  if (lastPage && page !== lastPage) $("#toast").textContent = "";
  lastPage = page; visit++;
  document.querySelectorAll("nav a").forEach(a => a.hash === "#" + page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  const name = { new: "Add email", sent: "Approved", results: "Results", usage: "Pilot use" }[page];
  document.title = name ? name + ", Quote Desk" : "Quote Desk";
  const v = visit;
  try { page === "sent" ? await showSent() : page === "new" ? await showNew() : page === "usage" ? await showUsage() : page === "results" ? await showResults() : await showDesk(Number(id) || null); }
  catch (e) { if (v === visit) main.replaceChildren(h("div", { class: "page" }, h("h2", {}, "Something went wrong"), h("p", {}, e.message))); }
  if (ev) scrollTo(0, 0);
}
addEventListener("hashchange", route); route();
