"""Start a headless Thunderbird with a throw-away profile and drive it with
Marionette. Shared by run.py (the runtime test) and probe.py (debugging).
The view names of the openers here are run.py's --views and probe.py's --view;
a new opener needs its checks in contract.py (contract, surface_contract,
window_contract), its JS document map in scripts.py, and its document in
probe.py (DOC_FOR_VIEW). Binary paths also go through resolve_tb_binary
(tools/fetch_thunderbird.py -> .cache/thunderbird/).

- Never touches a real profile: profiles live in tests/runtime/.work/.
- Headless: no window appears on screen.
- Updates are off while Marionette runs (app.update.disabledForTesting).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))

from marionette import Marionette, MarionetteError  # noqa: E402
from tbprofile import create_profile  # noqa: E402

DEFAULT_BINARY = {
    "win32": r"C:\Program Files\Mozilla Thunderbird\thunderbird.exe",
    "linux": "thunderbird",
    "darwin": "/Applications/Thunderbird.app/Contents/MacOS/thunderbird",
}.get(sys.platform, "thunderbird")


def resolve_tb_binary(spec: str | None = None) -> str:
    """Path, cached version/major (.cache/thunderbird/), or the installed default.

    Used by run.py, probe.py and tools/check.py. Fetch with
    tools/fetch_thunderbird.py.
    """
    import fetch_thunderbird as ft  # noqa: PLC0415 - tools/ already on path

    resolved = ft.resolve_binary(spec)
    if resolved:
        return resolved
    if spec:
        raise SystemExit(
            f"no Thunderbird binary for {spec!r}; "
            f"run: python -I tools/fetch_thunderbird.py --major {spec.split('.', 1)[0]}"
        )
    return DEFAULT_BINARY

PORT = 28282  # also set in tbprofile.BASE_PREFS (marionette.port)

WAIT_FOR_MAIN = """
const deadline = Date.now() + 60000;
while (Date.now() < deadline) {
  const tab = window.gTabmail?.currentAbout3Pane;
  if (tab?.document?.readyState == "complete" && tab.folderTree && tab.threadTree) {
    return true;
  }
  await new Promise(r => setTimeout(r, 250));
}
return false;
"""

# The status bar shows each message for at least 750 ms, so "Loading Message…"
# stays after the message has loaded (showStatusString in mailWindow.js), and
# longer behind the folder's messages: wait until it has gone.
_STATUS_CLEARED = """
const statusCleared = async () => {
  const status = document.getElementById("statusText");
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline && status?.value) {
    await new Promise(r => setTimeout(r, 100));
  }
};
"""

SHOW_INBOX = _STATUS_CLEARED + """
const { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
const account = MailServices.accounts.defaultAccount;
const inbox = account.incomingServer.rootFolder.getFolderWithFlags(Ci.nsMsgFolderFlags.Inbox);
const about3Pane = window.gTabmail.currentAbout3Pane;
about3Pane.displayFolder(inbox.URI);
const deadline = Date.now() + 30000;
while (Date.now() < deadline && !(about3Pane.gDBView?.rowCount >= 5)) {
  await new Promise(r => setTimeout(r, 250));
}
const rows = about3Pane.gDBView?.rowCount ?? -1;
if (rows >= 3) {
  // Select a read message so unread rows stay visible as unread.
  about3Pane.threadTree.selectedIndex = 2;
  await new Promise(r => setTimeout(r, 1500));
  await statusCleared();
}
return rows;
"""

GROUP_BY_DATE = _STATUS_CLEARED + """
const a = window.gTabmail.currentAbout3Pane;
a.gViewWrapper.showGroupedBySort = true;
await new Promise(r => setTimeout(r, 1500));
a.threadTree.selectedIndex = 3;
await new Promise(r => setTimeout(r, 1500));
await statusCleared();
return a.gDBView.rowCount;
"""

OPEN_COMPOSE = """
const { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
const params = Cc["@mozilla.org/messengercompose/composeparams;1"].createInstance(Ci.nsIMsgComposeParams);
const fields = Cc["@mozilla.org/messengercompose/composefields;1"].createInstance(Ci.nsIMsgCompFields);
fields.to = "Mara Lindqvist <mara.lindqvist@northwind.invalid>";
fields.subject = "Re: Agenda for Thursday's planning";
fields.body = "Hi Mara,\\n\\nthanks for the agenda. I will bring the figures for the Q4 review.\\n\\nBest\\nAlex";
params.type = Ci.nsIMsgCompType.New;
params.format = Ci.nsIMsgCompFormat.PlainText;
params.identity = MailServices.accounts.defaultAccount.defaultIdentity;
params.composeFields = fields;
MailServices.compose.OpenComposeWindowWithParams(null, params);
return true;
"""

# Views that open as tabs in the main window.
TAB_OPENERS = {
    "addressbook": """
const { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
const { VCardUtils } = ChromeUtils.importESModule("resource:///modules/VCardUtils.sys.mjs");
const book = MailServices.ab.getDirectory("jsaddrbook://abook.sqlite");
const people = [
  ["Priya", "Raman", "priya.raman@fabrikam.invalid", "Fabrikam", "Engineering Lead", "+49 30 5550 1201"],
  ["Mara", "Lindqvist", "mara.lindqvist@northwind.invalid", "Northwind", "Head of Product", "+46 8 555 0142"],
  ["Jonas", "Berger", "jonas.berger@contoso.invalid", "Contoso", "Operations Manager", "+49 40 5550 7733"],
  ["Sam", "Ortiz", "sam.ortiz@example.invalid", "", "", "+49 170 5550 418"],
  ["Aiko", "Tanaka", "aiko.tanaka@litware.invalid", "Litware", "Designer", "+81 3 5550 2290"],
  ["Lea", "Hoffmann", "lea.hoffmann@fabrikam.invalid", "Fabrikam", "Developer", "+49 30 5550 1288"],
  ["Eli", "Brooks", "eli.brooks@example.invalid", "", "", "+44 20 5550 0917"],
  ["Noah", "Fischer", "noah.fischer@contoso.invalid", "Contoso", "CFO", "+49 40 5550 7700"],
  ["Sofia", "Romano", "sofia.romano@adventure.invalid", "Adventure Works", "Travel Advisor", "+39 06 5550 3381"],
  ["Lukas", "Meyer", "lukas.meyer@example.invalid", "", "", "+49 160 5550 2741"],
];
for (const [first, last, mail, org, title, tel] of people) {
  const vcard = ["BEGIN:VCARD", "VERSION:4.0", `FN:${first} ${last}`, `N:${last};${first};;;`, `EMAIL;PREF=1:${mail}`,
    ...(org ? [`ORG:${org}`] : []), ...(title ? [`TITLE:${title}`] : []), `TEL;TYPE=cell:${tel}`, "END:VCARD"].join("\\r\\n");
  book.addCard(VCardUtils.vCardToAbCard(vcard));
}
window.toAddressBook();
await new Promise(r => setTimeout(r, 2500));
return book.childCardCount;
""",
    "calendar": "window.gTabmail.openTab('calendar'); await new Promise(r => setTimeout(r, 3000)); return true;",
    "settings": "window.openPreferencesTab(); await new Promise(r => setTimeout(r, 3000)); return true;",
}

# A full week in the local calendar (meetings, lunch, sport, all-day items),
# so the calendar and the today pane look used. A new test profile's "Home"
# calendar is disabled, and without an enabled calendar Thunderbird hides the
# today pane.
SEED_CALENDAR = """
const { cal } = ChromeUtils.importESModule("resource:///modules/calendar/calUtils.sys.mjs");
const { CalEvent } = ChromeUtils.importESModule("resource:///modules/CalEvent.sys.mjs");
let calendar = cal.manager.getCalendars()[0];
if (!calendar) {
  calendar = cal.manager.createCalendar("storage", Services.io.newURI("moz-storage-calendar://"));
  calendar.name = "Home";
  cal.manager.registerCalendar(calendar);
}
calendar.setProperty("disabled", false);
window.calendarDeactivator?.refreshDeactivatedState?.();
const today = cal.dtz.now();
// [day offset, start "HH:MM" or null for all day, minutes, title, location]
const items = [
  [0, "09:30", 15, "Team stand-up", ""],
  [0, "11:00", 60, "Design review", "Room Lisbon"],
  [0, "12:30", 60, "Lunch with Sam", "Ramen Ya"],
  [0, "15:00", 45, "Product demo", "Online"],
  [0, "18:30", 90, "Climbing", "Boulder Hall"],
  [1, "09:30", 15, "Team stand-up", ""],
  [1, "10:00", 30, "1:1 with Mara", ""],
  [1, "16:30", 45, "Dentist", "Dr. Weber"],
  [2, null, 0, "Quarterly planning", "Office"],
  [2, "14:00", 60, "Customer call: Contoso", "Online"],
  [3, "09:30", 15, "Team stand-up", ""],
  [3, "13:00", 120, "Hiring interviews", "Room Oslo"],
  [4, null, 0, "Mara's birthday", ""],
  [4, "17:00", 60, "Team drinks", "Harbour Bar"],
  [-1, "15:00", 60, "Sprint retro", "Room Lisbon"],
  [-2, "19:00", 120, "Book club", "City Library"],
  [6, "10:00", 180, "Hike at the lake", ""],
];
for (const [offset, time, minutes, title, location] of items) {
  const event = new CalEvent();
  event.title = title;
  if (location) event.setProperty("LOCATION", location);
  const start = today.clone();
  start.day += offset;
  if (time === null) {
    start.isDate = true;
    const end = start.clone();
    end.day += 1;
    event.startDate = start;
    event.endDate = end;
  } else {
    const [h, m] = time.split(":").map(Number);
    start.hour = h; start.minute = m; start.second = 0;
    const end = start.clone();
    end.minute += minutes;
    event.startDate = start;
    event.endDate = end;
  }
  await calendar.addItem(event);
}
// A few tasks for the tasks view and the today pane.
const { CalTodo } = ChromeUtils.importESModule("resource:///modules/CalTodo.sys.mjs");
for (const [title, offset, done] of [["Send the timeline to Contoso", 0, false], ["Book the meeting room for the offsite", 1, false],
                                     ["Review Priya's benchmark", 2, false], ["Renew library books", 3, false],
                                     ["Submit the travel expenses", -2, true]]) {
  const todo = new CalTodo();
  todo.title = title;
  const due = today.clone();
  due.day += offset; due.hour = 17; due.minute = 0; due.second = 0;
  todo.dueDate = due;
  if (done) todo.isCompleted = true;
  await calendar.addItem(todo);
}
await new Promise(r => setTimeout(r, 1000));
return window.calendarDeactivator?.isCalendarActivated ?? null;
"""

# Further surfaces of the mail tab, opened after the mail view (run.py
# --views). Each leaves the mail tab usable for the next one; documents stay
# loaded, so the contract can check them at the end.
_MAIL = """
const a3 = window.gTabmail.currentAbout3Pane;
const am = a3.messageBrowser.contentWindow;
const sleep = ms => new Promise(r => setTimeout(r, ms));
"""
SURFACE_OPENERS = {
    # Several selected messages: the summary instead of a message.
    "summary": _MAIL + """
a3.threadTree.selectedIndices = [0, 1, 2];
await sleep(2500);
return a3.multiMessageBrowser.currentURI.spec;
""",
    # An account instead of a folder: the account overview.
    "account": _MAIL + """
const { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
a3.displayFolder(MailServices.accounts.defaultAccount.incomingServer.rootFolder.URI);
await sleep(2500);
return a3.accountCentralBrowser.currentURI.spec;
""",
    # Message bars above the message: junk (warning) and blocked remote content.
    "notification": _MAIL + """
a3.threadTree.selectedIndex = 2;
await sleep(1500);
const hdr = am.gMessage;
hdr.setStringProperty("junkscore", "100");
await am.gMessageNotificationBar.setJunkMsg(hdr);
await am.gMessageNotificationBar.setRemoteContentMsg(null, Services.io.newURI("https://example.invalid/pixel.png"), true);
await sleep(1000);
return am.document.querySelectorAll("#mail-notification-top notification-message").length;
""",
    # Find in the message (Ctrl+F).
    "find": _MAIL + """
am.goDoCommand("cmd_find");
await sleep(1500);
const findbar = am.document.querySelector("findbar");
findbar._findField.value = "winter";
findbar._find();
await sleep(800);
return !findbar.hidden;
""",
    # The quick filter with "Unread" on: chips, one of them on. Off and hidden
    # again afterwards (HIDE_QUICK_FILTER).
    "quickfilter": _MAIL + """
a3.commandController.doCommand("cmd_showQuickFilterBar");
await sleep(800);
const unread = a3.document.getElementById("qfb-unread");
unread.click();
await sleep(1200);
return unread.getAttribute("aria-pressed");
""",
    # The message list as a table (back to cards with SHOW_CARDS).
    "tableview": _MAIL + """
Services.prefs.setIntPref("mail.threadpane.listview", 1);
await sleep(1500);
return a3.document.getElementById("threadTree").getAttribute("rows");
""",
    # Today pane next to the mail tab, hidden again afterwards so the other
    # screenshots stay as they were.
    "today": """
const pane = document.getElementById("today-pane-panel");
pane.setVisible(true, true, true);
window.TodayPane.updateDisplay();
await new Promise(r => setTimeout(r, 2500));
return pane.getBoundingClientRect().width;
""",
    # Results of the global search, in a tab of their own.
    "search": """
const { GlodaMsgSearcher } = ChromeUtils.importESModule("resource:///modules/gloda/GlodaMsgSearcher.sys.mjs");
window.gTabmail.openTab("glodaFacet", { searcher: new GlodaMsgSearcher(null, "Agenda") });
await new Promise(r => setTimeout(r, 4000));
return window.gTabmail.currentTabInfo.mode.name;
""",
}

# "Unread" filtered out the shown (read) message: show it again, so the
# next views do not have an empty message pane.
HIDE_QUICK_FILTER = _MAIL + _STATUS_CLEARED + """
const unread = a3.document.getElementById("qfb-unread");
if (unread.getAttribute("aria-pressed") == "true") unread.click();
await sleep(500);
a3.commandController.doCommand("cmd_toggleQuickFilterBar");
await sleep(800);
if (a3.threadTree.selectedIndex < 0) {
  a3.threadTree.selectedIndex = 2;
  await sleep(1500);
  await statusCleared();
}
return a3.document.getElementById("quick-filter-bar").hidden;
"""

SHOW_CARDS = """
Services.prefs.setIntPref("mail.threadpane.listview", 0);
await new Promise(r => setTimeout(r, 1500));
return true;
"""

HIDE_TODAY_PANE = """
document.getElementById("today-pane-panel").setVisible(false, true, true);
await new Promise(r => setTimeout(r, 500));
return true;
"""

# The attachment reminder in the compose window (a message bar): the body
# mentions "figures", which becomes a reminder keyword.
ATTACHMENT_REMINDER = """
Services.prefs.setStringPref("mail.compose.attachment_reminder_keywords", "figures");
await window.gAttachmentNotifier.checkForAttachmentKeywords();
const deadline = Date.now() + 10000;
while (Date.now() < deadline && !window.gComposeNotification.getNotificationWithValue("attachmentReminder")) {
  await new Promise(r => setTimeout(r, 250));
}
await new Promise(r => setTimeout(r, 800));
return !!window.gComposeNotification.getNotificationWithValue("attachmentReminder");
"""

# The contacts sidebar of the compose window (run in the compose window).
CONTACTS_SIDEBAR = """
window.toggleContactsSidebar();
const browser = document.getElementById("contactsBrowser");
const deadline = Date.now() + 10000;
while (Date.now() < deadline && !(browser.currentURI?.spec.includes("abContactsPanel")
       && browser.contentDocument?.readyState == "complete")) {
  await new Promise(r => setTimeout(r, 250));
}
await new Promise(r => setTimeout(r, 800));
return browser.currentURI?.spec;
"""

# Further tabs (run.py --views): checked while shown and closed again with
# CLOSE_TAB, so the tab bar of the other screenshots stays as it was. Each
# returns what the tab shows (falsy if it did not open).
_LOADED = """
const loaded = async part => {
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const b = window.gTabmail.currentTabInfo.browser;
    if (b?.currentURI?.spec.startsWith(part) && b.contentDocument?.readyState == "complete") break;
    await new Promise(r => setTimeout(r, 250));
  }
  await new Promise(r => setTimeout(r, 1500));
  return window.gTabmail.currentTabInfo.browser?.currentURI?.spec;
};
"""
EXTRA_TAB_OPENERS = {
    # Select the first task so the details pane of the card is shown.
    "tasks": """
window.gTabmail.openTab("tasks");
await new Promise(r => setTimeout(r, 2500));
const tree = document.getElementById("calendar-task-tree");
if (tree?.view?.rowCount) tree.view.selection.select(0);
await new Promise(r => setTimeout(r, 1500));
return window.gTabmail.currentTabInfo.mode.name;
""",
    # Without a chat account the tab shows its placeholder.
    "chat": "window.gTabmail.openTab('chat'); await new Promise(r => setTimeout(r, 2500));"
            "return window.gTabmail.currentTabInfo.mode.name;",
    "addons": _LOADED + "window.openAddonsMgr('addons://list/theme'); return await loaded('about:addons');",
    # Account settings, then the outgoing server page (so #smtpServerInfoBox is
    # in the document the contract and the coverage check see).
    "account-settings": _LOADED + """
window.MsgAccountManager();
await loaded("about:accountsettings");
const d = window.gTabmail.currentTabInfo.browser.contentDocument;
const frame = d.getElementById("contentFrame");
const waitFrame = async () => {
  const deadline = Date.now() + 10000;
  while (Date.now() < deadline && frame.contentDocument?.readyState != "complete") {
    await new Promise(r => setTimeout(r, 250));
  }
};
await waitFrame();
const smtp = d.getElementById("smtp") || d.querySelector("#accounttree li.serverType-smtp");
(smtp.querySelector(".container") || smtp).click();
await new Promise(r => setTimeout(r, 500));
await waitFrame();
await new Promise(r => setTimeout(r, 1000));
return frame.contentDocument?.documentURI;
""",
}

# A message in a tab of its own, Saved Files and the import tool.
EXTRA_TAB_OPENERS["msgtab"] = _MAIL + """
a3.threadTree.selectedIndex = 1;
await sleep(1200);
const hdr = a3.gDBView.hdrForFirstSelectedMessage;
window.gTabmail.openTab("mailMessageTab", { messageURI: hdr.folder.getUriForMsg(hdr), viewWrapper: a3.gViewWrapper });
await sleep(3000);
return window.gTabmail.currentTabInfo.mode.name;
"""
EXTRA_TAB_OPENERS["downloads"] = _LOADED + (
    'window.gTabmail.openTab("contentTab", { url: "about:downloads" }); return await loaded("about:downloads");')
EXTRA_TAB_OPENERS["import"] = _LOADED + (
    'window.gTabmail.openTab("contentTab", { url: "about:import" }); return await loaded("about:import");')

CLOSE_TAB = """
window.gTabmail.closeTab(window.gTabmail.currentTabInfo);
window.gTabmail.selectTabByIndex(null, 0);
await new Promise(r => setTimeout(r, 800));
return true;
"""

# A dialog of the settings (Language & Fonts > Advanced), in the settings tab.
SETTINGS_DIALOG = """
const tab = window.gTabmail.tabInfo.find(t => t.browser?.currentURI?.spec.startsWith("about:preferences"));
if (!tab) return null;
window.gTabmail.switchToTab(tab);
const w = tab.browser.contentWindow;
w.gSubDialog.open("chrome://messenger/content/preferences/fonts.xhtml");
const deadline = Date.now() + 10000;
let doc = null;
while (Date.now() < deadline) {
  doc = w.document.querySelector(".dialogFrame")?.contentDocument;
  if (doc?.documentURI.includes("fonts.xhtml") && doc.readyState == "complete") break;
  await new Promise(r => setTimeout(r, 250));
}
await new Promise(r => setTimeout(r, 1000));
return doc?.documentURI;
"""

CLOSE_SETTINGS_DIALOG = """
const tab = window.gTabmail.tabInfo.find(t => t.browser?.currentURI?.spec.startsWith("about:preferences"));
tab.browser.contentDocument.querySelector(".dialogFrame").contentDocument.querySelector("dialog").cancelDialog();
await new Promise(r => setTimeout(r, 800));
return true;
"""

# Windows of their own, opened from the mail tab (run.py --views): the script
# that opens one and the size to give it (None: its own). open_window() finds
# the new window.
_FOLDER_PROPERTIES = """
// From the folder's context menu, as a user does. The dialog is modal, so
// the menu item is activated after this script has returned.
const a3 = window.gTabmail.currentAbout3Pane;
const menu = a3.document.getElementById("folderPaneContext");
const row = a3.folderTree.selectedRow.querySelector(".container");
const box = row.getBoundingClientRect();
const shown = new Promise(r => menu.addEventListener("popupshown", r, { once: true }));
row.dispatchEvent(new a3.MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2,
                                                     clientX: box.left + 20, clientY: box.top + 5 }));
await Promise.race([shown, new Promise(r => setTimeout(r, 5000))]);
const item = a3.document.getElementById("folderPaneContext-properties");
setTimeout(() => menu.activateItem(item), 0);
return menu.state;
"""
WINDOW_OPENERS = {
    "filters": ("window.MsgFilters(); return true;", (900, 700)),
    "activity": ("window.openActivityMgr(); return true;", (900, 700)),
    # A new event: toolbar and status bar around the item form in a frame.
    "event": ("window.createEventWithDialog(); return true;", (900, 700)),
    # The summary of a seeded event, as on double-click.
    "event-summary": ("""
const { cal } = ChromeUtils.importESModule("resource:///modules/calendar/calUtils.sys.mjs");
const calendar = cal.manager.getCalendars()[0];
const items = await calendar.getItemsAsArray(Ci.calICalendar.ITEM_FILTER_TYPE_EVENT, 0, null, null);
window.openEventDialogForViewing(items.find(i => i.title == "Design review") ?? items[0]);
return true;
""", (700, 600)),
    "folder-properties": (_FOLDER_PROPERTIES, None),
    # A message in its own window.
    "msgwindow": (_MAIL + """
a3.threadTree.selectedIndex = 1;
await sleep(1200);
window.MsgOpenNewWindowForMessage(a3.gDBView.hdrForFirstSelectedMessage);
return true;
""", (1000, 750)),
    # Search Messages (Edit > Find > Search Messages) on the shown folder.
    "searchdialog": (_MAIL + "setTimeout(() => window.openSearchDialog(a3.gFolder), 0); return true;", (1000, 700)),
    # A new filter rule. The editor is modal: opened after this script returned.
    "filtereditor": (_MAIL + """
const filterList = a3.gFolder.getEditableFilterList(null);
setTimeout(() => window.openDialog("chrome://messenger/content/FilterEditor.xhtml", "",
  "chrome,modal,resizable,centerscreen,dialog=yes", { filterList, filterPosition: 0, refresh: false, folder: a3.gFolder }), 0);
return true;
""", (900, 700)),
    "keymanager": ('setTimeout(() => window.openDialog("chrome://openpgp/content/ui/enigmailKeyManager.xhtml", "",'
                   ' "chrome,dialog=no,resizable,centerscreen"), 0); return true;', (1000, 650)),
    # Reminders of three seeded events, as when they are due.
    "reminders": ("""
const { cal } = ChromeUtils.importESModule("resource:///modules/calendar/calUtils.sys.mjs");
const { CalAlarm } = ChromeUtils.importESModule("resource:///modules/CalAlarm.sys.mjs");
const calendar = cal.manager.getCalendars()[0];
const items = await calendar.getItemsAsArray(Ci.calICalendar.ITEM_FILTER_TYPE_EVENT, 0, null, null);
const w = window.openDialog("chrome://calendar/content/calendar-alarm-dialog.xhtml", "_blank",
                            "chrome,dialog=yes,all,resizable");
await new Promise(r => w.addEventListener("load", r, { once: true }));
for (const item of items.slice(0, 3)) {
  const alarm = new CalAlarm();
  alarm.related = Ci.calIAlarm.ALARM_RELATED_START;
  alarm.offset = cal.createDuration("-PT15M");
  alarm.action = "DISPLAY";
  w.addWidgetFor(item, alarm);
}
return items.length;
""", (600, 450)),
}

WINDOW_READY = """
const [size] = arguments;
const deadline = Date.now() + 15000;
const frame = document.getElementById("calendar-item-panel-iframe");
while (Date.now() < deadline && (document.readyState != "complete"
       || (frame && frame.contentDocument?.readyState != "complete"))) {
  await new Promise(r => setTimeout(r, 250));
}
if (size) window.resizeTo(...size);
await new Promise(r => setTimeout(r, 1500));
return document.documentURI;
"""


def kill_profile_processes(profile: Path) -> None:
    """End only Thunderbird processes started with this test profile."""
    if sys.platform != "win32":
        subprocess.run(["pkill", "-f", str(profile)], check=False)
        return
    needle = str(profile).replace("'", "''")
    cmd = (
        "Get-CimInstance Win32_Process -Filter \"Name='thunderbird.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*{needle}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd], check=False)


def app_version(binary: str) -> str:
    """Version from application.ini next to the binary (e.g. "161.0").

    The binary may be a path or a name on PATH (e.g. "thunderbird" on Linux)."""
    ini = Path(shutil.which(binary) or binary).resolve().parent / "application.ini"
    if ini.exists():
        for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Version="):
                return line.split("=", 1)[1].strip()
    return "0"


def find_window(m: Marionette, windowtype: str, wait: float = 30.0) -> str:
    deadline = time.time() + wait
    while time.time() < deadline:
        for h in m.handles():
            m.switch(h)
            if m.js("return document.documentElement.getAttribute('windowtype')") == windowtype:
                return h
        time.sleep(0.5)
    raise MarionetteError(f"no window with windowtype {windowtype}")


def open_window(m: Marionette, view: str, wait: float = 30.0) -> tuple[str, str]:
    """Open a window of WINDOW_OPENERS from the current (main) window and
    switch to it. Returns its handle and document URI."""
    script, size = WINDOW_OPENERS[view]
    before = set(m.handles())
    m.js(script)
    deadline = time.time() + wait
    while time.time() < deadline:
        new = [h for h in m.handles() if h not in before]
        if new:
            m.switch(new[0])
            return new[0], m.js(WINDOW_READY, [size])
        time.sleep(0.5)
    raise MarionetteError(f"window {view} did not open")


def close_window(m: Marionette, handle: str, back: str, wait: float = 15.0) -> None:
    """Close the current window (also a modal dialog) and switch to `back`."""
    m.js("setTimeout(() => window.close(), 0); return true;")
    deadline = time.time() + wait
    while time.time() < deadline and handle in m.handles():
        time.sleep(0.3)
    m.switch(back)


class Thunderbird:
    """Profile, process and Marionette session of one test instance.

    tb = Thunderbird(work_dir, binary, userchrome_dir=..., prefs=...)
    tb.create_profile()            # then adjust profile files if needed
    with tb:
        m = tb.start()
        m.js(...)
    """

    def __init__(self, profile: Path, binary: str = DEFAULT_BINARY, *,
                 userchrome_dir: Path | None = None, prefs: dict | None = None):
        self.profile, self.binary = profile, binary
        self.userchrome_dir, self.prefs = userchrome_dir, prefs or {}
        self.proc: subprocess.Popen | None = None
        self.m = Marionette(port=PORT)

    def create_profile(self) -> Path:
        return create_profile(self.profile, userchrome_dir=self.userchrome_dir, extra_prefs=self.prefs)

    def __enter__(self) -> "Thunderbird":
        return self

    def start(self) -> Marionette:
        """Start Thunderbird (call after adjusting files in the profile)."""
        # System access lets Marionette script the chrome (UI) context.
        env = dict(os.environ, MOZ_HEADLESS="1", MOZ_HEADLESS_WIDTH="1600", MOZ_HEADLESS_HEIGHT="1000",
                   MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")
        self.proc = subprocess.Popen([self.binary, "-headless", "-no-remote", "-profile", str(self.profile),
                                      "-marionette"], env=env)
        self.m.connect()
        self.m.start_session()
        find_window(self.m, "mail:3pane", wait=60)
        self.m.js("window.resizeTo(1600, 1000); return true;")
        if not self.m.js(WAIT_FOR_MAIN, timeout_ms=70000):
            raise MarionetteError("mail tab did not become ready")
        return self.m

    def __exit__(self, *exc: object) -> None:
        self.m.quit()
        if self.proc:
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                pass
        kill_profile_processes(self.profile)


def install_theme(m: Marionette, channel: str) -> bool:
    """Install the channel's theme build temporarily and enable it."""
    xpi = sorted((ROOT / "dist").glob(f"leeward-{channel}-*.xpi"))[-1]
    m.send("Addon:Install", {"path": str(xpi), "temporary": True})
    addon_id = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))["addon_id"]
    return bool(m.js(
        "const { AddonManager } = ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');"
        f"const a = await AddonManager.getAddonByID({json.dumps(addon_id)}); await a.enable();"
        "await new Promise(r => setTimeout(r, 1500)); return a.isActive;"
    ))
