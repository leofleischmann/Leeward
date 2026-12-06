"""Create a throw-away Thunderbird profile with sample mail for UI tests.

The profile has one POP3 account on a host under .invalid (never resolves) that
never connects (no login at startup, no checks), plus a few folders with
fictional messages so every part of the mail UI has content.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import json
import shutil
from pathlib import Path

ACCOUNT_DIR = "Mail/pop.example.invalid"

BASE_PREFS = {
    # Test harness
    "marionette.port": 28282,
    "app.update.disabledForTesting": True,
    "toolkit.legacyUserProfileCustomizations.stylesheets": True,
    "layout.css.report_errors": True,
    # Quiet first run
    "mail.shell.checkDefaultClient": False,
    "mailnews.start_page.enabled": False,
    "mail.rights.version": 1,
    "mail.inappnotifications.enabled": False,
    "app.donation.eoy.version.viewed": 999,
    "mail.spotlight.firstRunDone": True,
    "mail.winsearch.firstRunDone": True,
    "mail.tabs.firstRunDone": True,
    "datareporting.policy.dataSubmissionEnabled": False,
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    "browser.dom.window.dump.enabled": True,
    "offline.autoDetect": False,
    "calendar.timezone.local": "Europe/Berlin",
    "calendar.timezone.useSystemTimezone": False,
    # Layout the design targets
    "mail.pane_config.dynamic": 2,
    "mail.threadpane.cardsview.rowcount": 2,
    "mail.addressDisplayFormat": 2,
    "mail.fixed_width_messages": False,
    # Account
    "mail.accountmanager.accounts": "account1,account2",
    "mail.accountmanager.defaultaccount": "account1",
    "mail.accountmanager.localfoldersserver": "server2",
    "mail.account.account1.identities": "id1",
    "mail.account.account1.server": "server1",
    "mail.account.account2.server": "server2",
    "mail.identity.id1.fullName": "Alex Morgan",
    "mail.identity.id1.useremail": "alex.morgan@example.invalid",
    "mail.identity.id1.valid": True,
    "mail.server.server1.type": "pop3",
    "mail.server.server1.hostname": "pop.example.invalid",
    "mail.server.server1.name": "alex.morgan@example.invalid",
    "mail.server.server1.userName": "alex.morgan",
    "mail.server.server1.directory-rel": "[ProfD]" + ACCOUNT_DIR,
    "mail.server.server1.login_at_startup": False,
    "mail.server.server1.check_new_mail": False,
    "mail.server.server1.download_on_biff": False,
    "mail.server.server2.type": "none",
    "mail.server.server2.hostname": "Local Folders",
    "mail.server.server2.name": "Local Folders",
    "mail.server.server2.userName": "nobody",
    "mail.server.server2.directory-rel": "[ProfD]Mail/Local Folders",
}

# Fictional people and companies only; every address ends in .invalid or
# example.invalid, so nothing can ever be sent anywhere.
ME = "Alex Morgan <alex.morgan@example.invalid>"
READ, REPLIED, FLAGGED, UNREAD = 0x0001, 0x0002, 0x0004, 0x0000

# Inbox, newest first: (days ago, hour, sender, subject, status flags, body,
# attachment name or None). Index 2 is the message the views select (a
# read newsletter: the find bar looks for "winter", the junk bar sits on it).
MESSAGES = [
    (0, 10, "Priya Raman <priya.raman@fabrikam.invalid>", "Design review moved to 11:00", UNREAD,
     "Hi Alex,\n\nthe room was double-booked, so the design review starts at 11:00 instead of 10:00.\n"
     "Same link as before.\n\nPriya", None),
    (0, 9, "Mara Lindqvist <mara.lindqvist@northwind.invalid>", "Agenda for Thursday's planning", UNREAD,
     "Hi all,\n\nhere is the agenda for Thursday:\n\n1. Review of the Q4 numbers\n2. Roadmap for Q1\n"
     "3. Hiring plan\n4. Anything else\n\nPlease add your topics by Wednesday evening.\n\nMara", None),
    (0, 8, "Northwind Outfitters <hello@outfitters.invalid>", "Winter collection: 20% off for members", READ,
     "Hello Alex,\n\nour new winter collection is here: warm jackets, wool sweaters and boots for every trail.\n"
     "As a member you get 20% off until Sunday.\n\nStay warm,\nYour Northwind Outfitters team", None),
    (0, 7, "Fabrikam CI <builds@fabrikam.invalid>", "[Build passed] web-app main · 4f2a9c1", READ,
     "All 412 tests passed in 6 min 12 s.\n\nCommit 4f2a9c1 by Priya Raman: Speed up the search index.", None),
    (1, 18, "Jonas Berger <jonas.berger@contoso.invalid>", "Re: Proposal for the process review", READ | FLAGGED,
     "Hi Alex,\n\nthanks for the proposal. We would like to start in January.\n"
     "Could you send us a short timeline for the first four weeks?\n\nBest regards\nJonas", None),
    (1, 16, "Sam Ortiz <sam.ortiz@example.invalid>", "Lunch tomorrow?", UNREAD,
     "Hey, the new ramen place opened next to the office. Lunch tomorrow at 12:30?\n\nSam", None),
    (1, 11, "Aiko Tanaka <aiko.tanaka@litware.invalid>", "Photos from the team day", UNREAD,
     "Hi everyone,\n\nthe photos from the team day are attached. The kayak race was a close one!\n\nAiko",
     "team-day-photos.txt"),
    (1, 9, "Adventure Works Travel <trips@adventure.invalid>", "Your trip to Lisbon is confirmed", READ,
     "Your booking is confirmed.\n\nFlight: 14 March, 08:40\nHotel: Casa do Rio, 3 nights\n\nHave a great trip!", None),
    (2, 17, "Lea Hoffmann <lea.hoffmann@fabrikam.invalid>", "Re: Holiday request 4–7 January", READ | REPLIED,
     "Thanks, Alex! I have put it in the team calendar.\n\nLea", None),
    (2, 14, "Priya Raman <priya.raman@fabrikam.invalid>", "Notes from the customer call", READ,
     "Hi Alex,\n\nmy notes from today's call are attached. Main points: faster export, a dark mode for the "
     "reports, and a second admin role.\n\nPriya", "call-notes.txt"),
    (3, 16, "Contoso Bank <service@contoso-bank.invalid>", "Your November statement is ready", READ,
     "Your account statement for November is ready in online banking.", None),
    (3, 10, "Mara Lindqvist <mara.lindqvist@northwind.invalid>", "Re: Q1 roadmap draft", READ,
     "Looks good to me. Let's discuss the hiring part on Thursday.\n\nMara", None),
    (4, 19, "Eli Brooks <eli.brooks@example.invalid>", "Climbing on Saturday", READ,
     "Are you in for climbing on Saturday? The gym opens at 10.\n\nEli", None),
    (5, 12, "Wingtip Festival <tickets@wingtip.invalid>", "Day tickets at the winter price", READ,
     "Only this week: day tickets for the summer festival at the winter price.", None),
    (6, 9, "Northwind Domains <hostmaster@northwind.invalid>", "Please confirm your domain contact details", READ,
     "Please confirm the contact details for your domain within 14 days.", None),
    (7, 15, "Litware Store <orders@litware.invalid>", "Your order has shipped", READ,
     "Your order 10-4471 is on its way and should arrive on Tuesday.", None),
    (9, 11, "Jonas Berger <jonas.berger@contoso.invalid>", "Proposal for the process review", READ | REPLIED,
     "Hi Alex,\n\ncould you send us a proposal for reviewing our order process?\n\nBest regards\nJonas", None),
    (11, 8, "Fabrikam CI <builds@fabrikam.invalid>", "[Build failed] web-app main · 91be03d", READ,
     "2 of 409 tests failed: search/test_index.py.", None),
    (13, 17, "Priya Raman <priya.raman@fabrikam.invalid>", "Welcome to the team!", READ,
     "Hi Alex,\n\nwelcome aboard! Your laptop is ready at the front desk.\n\nPriya", None),
    (16, 10, "City Library <library@city.invalid>", "Reminder: two books are due on Friday", READ,
     "Two of your books are due on Friday. You can renew them online.", None),
    (20, 14, "Sam Ortiz <sam.ortiz@example.invalid>", "Re: Weekend plans", READ,
     "Sounds great, see you at the lake!\n\nSam", None),
]

# Other folders: (folder, days ago, hour, sender, to, subject, flags, body).
FOLDERS = {
    "Sent": [
        (1, 19, ME, "Jonas Berger <jonas.berger@contoso.invalid>", "Re: Proposal for the process review", READ,
         "Hi Jonas,\n\nhere is the timeline for the first four weeks.\n\nBest\nAlex"),
        (2, 15, ME, "Lea Hoffmann <lea.hoffmann@fabrikam.invalid>", "Re: Holiday request 4–7 January", READ,
         "Approved, enjoy the days off!\n\nAlex"),
    ],
    "Drafts": [
        (0, 9, ME, "Sam Ortiz <sam.ortiz@example.invalid>", "Re: Lunch tomorrow?", READ, "Sure, 12:30 works"),
    ],
    "Archive": [
        (30, 10, "Priya Raman <priya.raman@fabrikam.invalid>", ME, "Q3 report", READ, "The Q3 report is final."),
        (45, 16, "Mara Lindqvist <mara.lindqvist@northwind.invalid>", ME, "Offsite in Hamburg", READ,
         "The offsite is booked."),
    ],
    "Projects": [
        (1, 13, "Priya Raman <priya.raman@fabrikam.invalid>", ME, "Search index: benchmark results", UNREAD,
         "The new index is 3x faster on large mailboxes."),
        (5, 11, "Jonas Berger <jonas.berger@contoso.invalid>", ME, "Kick-off slides", READ, "Slides attached."),
    ],
    "Trash": [],
}


def _mbox_entry(when: dt.datetime, sender: str, to: str, subject: str, flags: int, body: str, idx: str,
                attachment: str | None = None) -> str:
    date = email.utils.format_datetime(when)
    lines = [
        f"From - {when.strftime('%a %b %d %H:%M:%S %Y')}",
        f"X-Mozilla-Status: {flags:04x}",
        "X-Mozilla-Status2: 00000000",
        f"Date: {date}",
        f"From: {sender}",
        f"To: {to}",
        f"Subject: {subject}",
        f"Message-ID: <leeward-{idx}@example.invalid>",
        "MIME-Version: 1.0",
    ]
    if attachment:
        lines += [
            'Content-Type: multipart/mixed; boundary="sample-boundary"',
            "",
            "--sample-boundary",
            "Content-Type: text/plain; charset=UTF-8",
            "",
            body,
            "--sample-boundary",
            f'Content-Type: text/plain; name="{attachment}"',
            f'Content-Disposition: attachment; filename="{attachment}"',
            "",
            "Sample attachment",
            "--sample-boundary--",
        ]
    else:
        lines += ["Content-Type: text/plain; charset=UTF-8", "Content-Transfer-Encoding: 8bit", "", body]
    return "\n".join(lines) + "\n\n"


def _write_prefs(path: Path, prefs: dict) -> None:
    out = []
    for key, value in prefs.items():
        out.append(f"user_pref({json.dumps(key)}, {json.dumps(value)});")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def create_profile(path: Path, *, userchrome_dir: Path | None = None, extra_prefs: dict | None = None) -> Path:
    if path.exists():
        shutil.rmtree(path)
    (path / ACCOUNT_DIR).mkdir(parents=True)
    (path / "Mail" / "Local Folders").mkdir(parents=True)
    now = dt.datetime.now().astimezone().replace(minute=12, second=0, microsecond=0)
    inbox = []
    for idx, (days, hour, sender, subject, flags, body, attachment) in enumerate(MESSAGES):
        when = (now - dt.timedelta(days=days)).replace(hour=hour)
        inbox.append(_mbox_entry(when, sender, ME, subject, flags, body, str(idx), attachment))
    (path / ACCOUNT_DIR / "Inbox").write_text("".join(inbox), encoding="utf-8")
    for folder, messages in FOLDERS.items():
        entries = [_mbox_entry((now - dt.timedelta(days=days)).replace(hour=hour), sender, to, subject, flags, body,
                               f"{folder}-{i}")
                   for i, (days, hour, sender, to, subject, flags, body) in enumerate(messages)]
        (path / ACCOUNT_DIR / folder).write_text("".join(entries), encoding="utf-8")
    prefs = dict(BASE_PREFS)
    prefs.update(extra_prefs or {})
    _write_prefs(path / "user.js", prefs)
    if userchrome_dir:
        shutil.copytree(userchrome_dir / "chrome", path / "chrome")
    return path
