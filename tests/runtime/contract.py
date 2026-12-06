"""Design-contract tables for tests/runtime/run.py.

Document names must match scripts.DOCS_JS / WINDOW_DOCS_JS. View names must
match the openers in harness.py. THEME_UNREACHABLE is also used by
run.evaluate when the theme route cannot paint a page.
"""
from __future__ import annotations

# Documents the theme cannot reach (no lightweightthemes attribute), by
# document name (reach) and by view name (checks while shown).
THEME_UNREACHABLE = {"about:preferences", "summary", "search", "settings-dialog", "addons", "about:addons",
                     "account-settings", "about:accountsettings", "account-page", "import", "about:import",
                     "downloads", "about:downloads"}
ALL_VIEWS = ("mail,summary,account,notification,find,quickfilter,tableview,today,filters,activity,event,"
             "event-summary,folder-properties,msgwindow,searchdialog,filtereditor,keymanager,reminders,"
             "compose,contacts,addressbook,calendar,settings,settings-dialog,tasks,chat,addons,account-settings,"
             "msgtab,downloads,import,search")

UNREAD_CARD = '#threadTree .card-layout[data-properties~="unread"]:not([data-properties~="dummy"]):not(.selected)'


def contract(options: dict[str, bool], route: str, views: list[str]) -> list[list]:
    """The checks for this run: [document, selector, pseudo, property, expected, what]."""
    brand = options.get("leeward.appbar-brand", True)
    checks = [
        ["messenger", "#messengerWindow", None, "background-color", "--lw-bg-app", "app background"],
        ["messenger", "#unifiedToolbarContainer", None, "background-color",
         "--lw-brand-fill" if brand else "--lw-bg-app", "app bar colour (option appbar-brand)"],
        ["messenger", ".spaces-toolbar-button.current", "::after", "width", "--lw-indicator-width",
         "active space indicator"],
        ["messenger", ".tab-background[selected]", None, "border-top-left-radius", "--lw-tab-radius", "active tab"],
    ]
    if "mail" in views and route == "userchrome":
        sent_icon = '#folderTree li[data-folder-type="sent"] > .container > .icon'
        if options.get("leeward.mono-folder-icons", True):
            checks.append(["about:3pane", sent_icon, None, "stroke", "--lw-nav-icon",
                           "one colour for every folder icon (option mono-folder-icons)"])
        else:
            checks.append(["about:3pane", sent_icon, None, "stroke", "!--lw-nav-icon",
                           "Thunderbird's colour per folder type (option mono-folder-icons off)"])
        if options.get("leeward.flat", False):
            checks.append(["about:3pane", "#threadPane", None, "border-top-left-radius", "0px",
                           "flat panes (option flat)"])
    if "mail" in views:
        checks += [
            ["about:3pane", "#folderPane", None, "background-color", "--lw-nav-bg", "folder pane"],
            ["about:3pane", "#folderTree li.selected > .container", "::before", "width", "--lw-indicator-width",
             "selected folder pill"],
            ["about:3pane", "#folderTree li.selected > .container", "::before", "background-color",
             "--lw-nav-indicator", "selected folder pill colour"],
            ["about:3pane", "#threadPane", None, "border-top-left-radius", "--lw-pane-radius", "message list card"],
            ["about:3pane", "#threadPane", None, "background-color", "--lw-pane-bg", "message list card colour"],
            ["about:3pane", f"{UNREAD_CARD} > td > .card-container", "::before", "background-color",
             "--lw-row-unread-indicator", "unread pill"],
            ["about:3pane", f"{UNREAD_CARD} > td > .card-container", "::before", "width",
             "--lw-indicator-width", "unread pill width"],
            ["about:3pane", f"{UNREAD_CARD} .subject", None, "color", "--lw-row-unread-subject", "unread subject"],
            ["about:message", "#messageHeader", None, "border-bottom-color", "--lw-divider", "reading-pane divider"],
            ["about:message", "#expandedsubjectBox", None, "font-size", "--lw-subject-size", "subject size"],
            ["about:message", "#headerSenderToolbarContainer", None, "flex-direction", "row-reverse",
             "sender and actions on one line"],
        ]
    if "compose" in views:
        checks += [
            ["compose", "#composeToolbar2", None, "border-top-left-radius", "--lw-pane-radius", "compose toolbar card"],
            ["compose", "#button-send", None, "background-color", "--lw-button-primary-bg", "primary Send button"],
            ["compose", "#attachmentNotificationBox", None, "background-color", "--lw-messagebar-warning-bg",
             "attachment reminder bar"],
        ]
        if "contacts" in views:
            checks.append(["contacts", ":root", None, "background-color", "--lw-nav-bg", "contacts sidebar"])
    if "addressbook" in views:
        checks += [
            ["about:addressbook", "#cardsPane", None, "border-top-left-radius", "--lw-pane-radius",
             "address book card"],
            ["about:addressbook", "#cardsPaneHeader", None, "border-bottom-color", "--lw-divider",
             "address book divider"],
        ]
    if "calendar" in views:
        checks.append(["messenger", 'calendar-minimonth .minimonth-day[today="true"]', None, "background-color",
                       "--lw-calendar-today-label", "today in the mini month"])
    if "settings" in views and route == "userchrome":
        checks.append(["about:preferences", ".main-content", None, "border-top-left-radius", "--lw-pane-radius",
                       "settings card"])
    return checks


def surface_contract(view: str, route: str) -> list[list]:
    """Checks for a surface, run while it is shown: hidden documents have no
    computed style, and the summary changes with the selection."""
    if route == "theme" and view in THEME_UNREACHABLE:
        return []
    bar = '#mail-notification-top notification-message[type="warning"]'
    return {
        "summary": [
            ["summary", "#heading", None, "font-size", "--lw-subject-size", "summary title"],
            ["summary", "#messageList > li.unread", "::before", "background-color", "--lw-row-unread-indicator",
             "summary unread pill"],
            ["summary", "#header-view-toolbox .toolbarbutton-text", None, "display", "none", "summary icon buttons"],
        ],
        "account": [
            ["about:3pane", "#accountCentralBrowser", None, "border-top-left-radius", "--lw-pane-radius",
             "account overview card"],
            ["account", ".account-central-header", None, "border-bottom-color", "--lw-divider",
             "account overview divider"],
            ["account", ".btn-hub", None, "border-top-left-radius", "--lw-button-radius", "account overview buttons"],
        ],
        "notification": [
            ["about:message", bar, None, "background-color", "--lw-messagebar-warning-bg", "warning bar"],
            ["about:message", bar, None, "border-top-color", "--lw-messagebar-warning-stroke", "warning bar stroke"],
            ["about:message", bar, None, "border-top-left-radius", "--lw-messagebar-radius", "message bar radius"],
        ],
        "find": [
            ["about:message", "findbar", None, "background-color", "--lw-pane-bg", "find bar"],
            ["about:message", "findbar input", None, "border-top-left-radius", "--lw-input-radius", "find field"],
        ],
        "quickfilter": [
            ["about:3pane", "#qfb-unread", None, "border-top-left-radius", "--lw-toggle-radius",
             "quick filter chips"],
            ["about:3pane", "#qfb-unread", None, "background-color", "--lw-toggle-on-bg", "quick filter chip that is on"],
            ["about:3pane", "#qfb-unread", "::before", "display", "none", "no lamp on a chip that is on"],
            ["about:3pane", "#qfb-starred", None, "background-color", "--lw-toggle-bg", "quick filter chip that is off"],
        ],
        "tableview": [
            ["about:3pane", '#threadTree th[is="tree-view-table-header-cell"]', None, "background-color",
             "--lw-pane-bg", "table view: column header on the card"],
        ],
        "msgtab": [
            ["messenger", '#tabpanelcontainer browser[src="about:message"]', None, "border-top-left-radius",
             "--lw-pane-radius", "message in a tab: on a card"],
        ],
        "downloads": [
            ["about:downloads", ":root", None, "background-color", "--lw-bg-app", "saved files: background"],
            ["about:downloads", "#msgDownloadsRichListBox", None, "border-top-left-radius", "--lw-pane-radius",
             "saved files: list card"],
        ],
        "import": [
            ["about:import", "body", None, "background-color", "--lw-bg-app", "import tool: background"],
            ["about:import", "#start-sources", None, "border-top-left-radius", "--lw-pane-radius",
             "import tool: step on a card"],
            ["about:import", "#start-sources", None, "background-color", "--lw-pane-bg", "import tool: card colour"],
        ],
        "today": [
            ["messenger", "#today-pane-panel", None, "border-top-left-radius", "--lw-pane-radius", "today pane card"],
            ["messenger", "#today-pane-panel", None, "background-color", "--lw-pane-bg", "today pane colour"],
        ],
        "search": [
            ["search", "#main-column", None, "background-color", "--lw-pane-bg", "search results card"],
            ["search", "#gloda-facet-view .message", None, "border-top-left-radius", "--lw-row-radius",
             "search result rows"],
            ["search", ".facet-checkbox-bubble", None, "border-top-left-radius", "--lw-toggle-radius",
             "search filters as chips"],
            ["search", ".facet-checkbox-count", "::before", "content", "none", "chip counts without brackets"],
        ],
        "settings-dialog": [
            ["settings-dialog", "dialog >>> button[dlgtype='accept']", None, "background-color",
             "--lw-button-primary-bg", "settings dialog: primary button"],
        ],
        "tasks": [
            ["messenger", "#calendar-task-box", None, "border-top-left-radius", "--lw-pane-radius", "tasks card"],
            ["messenger", "#calendar-task-box", None, "background-color", "--lw-pane-bg", "tasks card colour"],
            ["messenger", "#task-addition-box", None, "border-bottom-color", "--lw-divider", "tasks input row divider"],
            ["messenger", "#calendar-task-details", None, "background-color", "--lw-pane-bg",
             "selected task details on the card"],
        ],
        "chat": [
            ["messenger", "#conversationsBox", None, "border-top-left-radius", "--lw-pane-radius", "chat card"],
            ["messenger", "#noConvScreen", None, "box-shadow", "none", "no card inside the chat card"],
            ["messenger", "#listPaneBox", None, "background-color", "--lw-bg-app", "chat contact list"],
        ],
        "addons": [
            ["about:addons", "#sidebar", None, "background-color", "--lw-bg-app", "add-ons categories"],
            ["about:addons", "categories-box moz-page-nav-button", None, "--page-nav-button-border-radius",
             "--lw-nav-item-radius", "add-ons category pills"],
            ["about:addons", "#content", None, "border-top-left-radius", "--lw-pane-radius", "add-ons card"],
            ["about:addons", "#content", None, "background-color", "--lw-pane-bg", "add-ons card colour"],
        ],
        "account-settings": [
            ["about:accountsettings", "#accountTreeBox", None, "background-color", "--lw-bg-app", "account list"],
            ["about:accountsettings", "#contentFrame", None, "border-top-left-radius", "--lw-pane-radius",
             "account settings card"],
            ["about:accountsettings", "aside:has(> #contentFrame)", None, "padding-right", "--lw-pane-gap",
             "space around the account settings card"],
            ["account-page", ":root", None, "background-color", "--lw-pane-bg", "account settings page"],
            ["account-page", "#smtpServerInfoBox", None, "background-color", "--lw-bg-card-subtle",
             "outgoing server details box"],
        ],
    }.get(view, [])


def window_contract(view: str, route: str) -> list[list]:
    """Checks for a window of its own (WINDOW_OPENERS), run while it is open:
    "window" is its document, "item" the event dialog's form."""
    if route == "theme" and view in THEME_UNREACHABLE:
        return []
    accept = "dialog >>> button[dlgtype='accept']"
    return {
        "filters": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "filters window"],
            ["window", "#filterList", None, "border-top-left-radius", "--lw-pane-radius", "filter list card"],
            ["window", "#filterList", None, "background-color", "--lw-pane-bg", "filter list colour"],
        ],
        "activity": [
            ["window", "#activityView", None, "border-top-left-radius", "--lw-pane-radius", "activity list card"],
            ["window", "#activityContainer", None, "padding-top", "--lw-pane-gap", "space around the activity list"],
        ],
        "event": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "event window"],
            ["window", "#calendar-item-panel-iframe", None, "border-top-left-radius", "--lw-pane-radius",
             "event form card"],
            ["window", "#button-saveandclose", None, "background-color", "--lw-button-primary-bg",
             "event dialog: Save and Close"],
            ["item", ":root", None, "background-color", "--lw-pane-bg", "event form"],
            ["item", "#event-grid-tabs > tab[selected]", None, "box-shadow", "!none", "event form: selected tab"],
        ],
        "event-summary": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "event summary window"],
            ["window", "#calendar-item-summary", None, "border-top-left-radius", "--lw-pane-radius",
             "event summary card"],
            ["window", "#calendar-item-summary", None, "background-color", "--lw-pane-bg", "event summary colour"],
            ["window", ".calendar-summary-table", None, "display", "grid", "event details in two columns"],
            ["window", ".calendar-summary-table .item-title", None, "font-size", "--lw-subject-size", "event summary title"],
        ],
        "msgwindow": [
            ["window", "#mail-toolbox", None, "background-color", "--lw-bg-app", "message window: toolbar"],
            ["window", "#messageBrowser", None, "border-top-left-radius", "--lw-pane-radius",
             "message window: message on a card"],
        ],
        "searchdialog": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "search messages: background"],
            ["window", "#searchTerms", None, "border-top-left-radius", "--lw-pane-radius",
             "search messages: conditions card"],
            ["window", "#searchResults", None, "background-color", "--lw-pane-bg", "search messages: results card"],
        ],
        "filtereditor": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "filter editor: background"],
            ["window", "#applyFiltersSettings", None, "border-top-left-radius", "--lw-pane-radius",
             "filter editor: cards"],
            ["window", "#filterActionsBox", None, "background-color", "--lw-pane-bg", "filter editor: actions card"],
        ],
        "keymanager": [
            ["window", ":root", None, "background-color", "--lw-bg-app", "key manager: background"],
            ["window", "#pgpKeyList", None, "border-top-left-radius", "--lw-pane-radius", "key manager: list card"],
        ],
        "reminders": [
            ["window", "#alarm-richlist", None, "border-top-left-radius", "--lw-pane-radius", "reminders: card"],
            ["window", "#alarm-richlist > richlistitem[selected]", None, "background-color", "--lw-row-selected",
             "reminders: selected reminder"],
        ],
        "folder-properties": [
            ["window", ":root", None, "background-color", "--lw-bg-card", "folder properties window"],
            ["window", accept, None, "background-color", "--lw-button-primary-bg",
             "folder properties: primary button"],
            ["window", "input#name", None, "background-color", "--lw-input-bg",
             "folder properties: field on the card"],
        ],
    }.get(view, [])
