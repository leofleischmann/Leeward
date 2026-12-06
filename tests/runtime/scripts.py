"""Marionette JavaScript used by tests/runtime/run.py.

Keep document discovery (DOCS_JS / WINDOW_DOCS_JS) in sync with the openers in
harness.py and with the document names in contract.py. Coverage and contract
checks run after each view; a new frame needs to show up in DOCS_JS (or the
generic about:/window walk) or its selectors stay unmatched.
"""

# Does userChrome.css evaluate -moz-pref()? (basis of the version gate)
PREF_PROBE = """
@media -moz-pref("leeward.probe") { :root { --lw-probe-bool: yes; } }
@media -moz-pref("extensions.lastAppVersion", "%s") { :root { --lw-probe-version: yes; } }
"""

# ... and which channel blocks the version gate switches on (--lw-gate-<channel>, tools/build.py gate).
PROBE = """
const [channels] = arguments;
const cs = getComputedStyle(document.documentElement);
return {
  bool: cs.getPropertyValue("--lw-probe-bool").trim(),
  version: cs.getPropertyValue("--lw-probe-version").trim(),
  appVersion: Services.appinfo.version,
  gates: channels.filter(c => cs.getPropertyValue("--lw-gate-" + c).trim() == "on"),
};
"""

CSS_ERRORS = """
const msgs = Services.console.getMessageArray() || [];
return msgs.filter(m => m instanceof Ci.nsIScriptError && /leeward|userChrome/i.test(m.sourceName || ""))
  .map(m => ({ category: m.category, source: m.sourceName, line: m.lineNumber, message: m.errorMessage }));
"""

# Documents by name, shared by the checks below.
DOCS_JS = """
const docs = { messenger: document };
const mailTab = window.gTabmail.tabInfo.find(t => t.mode.name == "mail3PaneTab");
const a3 = mailTab?.chromeBrowser?.contentWindow;
docs["about:3pane"] = a3?.document;
docs["about:message"] = a3?.messageBrowser?.contentDocument;
const loaded = (browser, part) => browser?.currentURI?.spec.includes(part) ? browser.contentDocument : undefined;
docs.summary = loaded(a3?.multiMessageBrowser, "multimessageview");
docs.account = loaded(a3?.accountCentralBrowser, "msgAccountCentral");
docs.conversations = loaded(a3?.multiMessageBrowser, "chrome://conversations/");
for (const t of window.gTabmail.tabInfo) {
  const url = t.browser?.currentURI?.spec;
  if (url && url.startsWith("about:") && !docs[url.split("#")[0]]) docs[url.split("#")[0]] = t.browser.contentDocument;
  if (t.mode.name == "glodaFacet") docs.search = t.iframe?.contentDocument?.querySelector("iframe, browser")?.contentDocument;
}
const page = docs["about:accountsettings"]?.getElementById("contentFrame")?.contentDocument;
if (page?.documentURI.startsWith("chrome://messenger/content/am-")) docs["account-page"] = page;
const dialog = docs["about:preferences"]?.querySelector(".dialogFrame")?.contentDocument;
if (dialog?.documentURI.startsWith("chrome://messenger/content/preferences/")) docs["settings-dialog"] = dialog;
for (const w of Services.wm.getEnumerator("msgcompose")) {
  docs.compose = w.document;
  docs.contacts = loaded(w.document.getElementById("contactsBrowser"), "abContactsPanel");
}
"""

# Documents of a window of its own (WINDOW_OPENERS), shared by the checks below.
WINDOW_DOCS_JS = """
const docs = { window: document };
const item = document.getElementById("calendar-item-panel-iframe");
if (item?.contentDocument) docs.item = item.contentDocument;
"""

REACH = DOCS_JS + """
const out = {};
for (const [name, doc] of Object.entries(docs)) {
  out[name] = doc ? getComputedStyle(doc.documentElement).getPropertyValue("--lw-bg-app").trim() != "" : null;
}
return out;
"""

# Every selector of the bundle is tried in all open documents: every window
# and the frames in it (run after each view, see merge_coverage). Shadow
# trees stay out of reach, so rules inside them (message bars, search
# fields) count as unmatched.
COVERAGE = """
const [selectors] = arguments;
const all = [];
const add = doc => {
  if (!doc || all.includes(doc)) return;
  all.push(doc);
  for (const frame of doc.querySelectorAll("iframe, browser")) {
    let inner = null;
    try { inner = frame.contentDocument; } catch (e) {}
    add(inner);
  }
};
for (const w of Services.wm.getEnumerator(null)) add(w.document);
const result = {};
for (const sel of selectors) {
  let count = 0, invalid = false;
  for (const d of all) {
    try { count += d.querySelectorAll(sel).length; } catch (e) { invalid = true; }
  }
  result[sel] = invalid ? -1 : count;
}
return result;
"""

# Design contract: element style == token resolved in the same document.
# Selector "host >>> inner": an element in the host's shadow root. Expected
# value with "!" in front: anything but that value.
CHECK_JS = """
const [checks] = arguments;
const resolve = (doc, prop, token) => {
  // An undefined token would make both sides fall back to the initial value.
  if (!getComputedStyle(doc.documentElement).getPropertyValue(token).trim()) return `undefined token ${token}`;
  const probe = doc.createElementNS("http://www.w3.org/1999/xhtml", "div");
  probe.style.setProperty("position", "absolute");
  probe.style.setProperty(prop, `var(${token})`);
  doc.documentElement.append(probe);
  const value = doc.defaultView.getComputedStyle(probe).getPropertyValue(prop).trim();
  probe.remove();
  return value;
};
const find = (doc, selector) => {
  const [outer, inner] = selector.split(" >>> ");
  const el = doc.querySelector(outer);
  return inner ? el?.shadowRoot?.querySelector(inner) : el;
};
return checks.map(([docName, selector, pseudo, prop, expected, what]) => {
  const doc = docs[docName];
  if (!doc) return { what, ok: false, actual: `no document ${docName}` };
  const el = find(doc, selector);
  if (!el) return { what, ok: false, actual: `no element ${selector}` };
  const actual = doc.defaultView.getComputedStyle(el, pseudo).getPropertyValue(prop).trim();
  const differ = expected.startsWith("!");
  const value = differ ? expected.slice(1) : expected;
  const want = value.startsWith("--") ? resolve(doc, prop, value) : value;
  return { what, ok: differ ? actual != want : actual == want, actual, expected: `${expected} = ${want}` };
});
"""
CONTRACT_JS = DOCS_JS + CHECK_JS
WINDOW_CONTRACT_JS = WINDOW_DOCS_JS + CHECK_JS

# The add-on "Conversations For Thunderbird" (--conversations XPI): its
# welcome tab closed, a message shown in its view and the contact card of the
# sender opened as on hovering.
CONVERSATIONS_SETUP = """
await new Promise(r => setTimeout(r, 4000));
const t = window.gTabmail;
while (t.tabInfo.length > 1) t.closeTab(t.tabInfo[t.tabInfo.length - 1]);
t.switchToTab(0);
return true;
"""
CONVERSATIONS_VIEW = """
const a3 = window.gTabmail.currentAbout3Pane;
a3.threadTree.selectedIndex = 1;
const deadline = Date.now() + 20000;
let doc = null;
while (Date.now() < deadline) {
  doc = a3.multiMessageBrowser.contentDocument;
  if (doc?.documentURI?.includes("conversations") && doc.querySelector(".quickReply .replyBox")) break;
  await new Promise(r => setTimeout(r, 300));
}
await new Promise(r => setTimeout(r, 2000));
const card = doc?.querySelector("contact-label")?.shadowRoot?.querySelector("contact-detail");
if (card) for (const [p, v] of [["visibility", "visible"], ["opacity", "1"], ["transition", "none"]])
  card.style.setProperty(p, v, "important");
await new Promise(r => setTimeout(r, 800));
return !!card;
"""

# Rows whose text runs outside the row (row heights come from JavaScript).
ROW_FIT = """
const doc = window.gTabmail.tabInfo.find(t => t.mode.name == "mail3PaneTab").chromeBrowser.contentDocument;
const clipped = [];
let rows = 0;
for (const row of doc.querySelectorAll("#threadTree tr.card-layout")) {
  const td = row.querySelector("td");
  if (!td || !td.getClientRects().length) continue;
  rows++;
  const box = td.getBoundingClientRect();
  for (const el of row.querySelectorAll(".sender, .subject, .date")) {
    const r = el.getBoundingClientRect();
    if (r.height && (r.bottom > box.bottom + 0.5 || r.top < box.top - 0.5)) {
      clipped.push(`${el.className}: ${el.textContent.trim().slice(0, 30)}`);
    }
  }
}
return { rows, clipped };
"""
