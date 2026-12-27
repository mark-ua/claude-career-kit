#!/usr/bin/env python3
"""Keeps career/applications/tracker.md in step with the send logs and the job search.
It never sends anything and changes no other file.

Usage (from the project root, with the kit's interpreter):
    python tracker.py sync  [--project ROOT] [--days 7] [--quiet 10] [--stale 45] [--settle 2]
    python tracker.py check [--project ROOT] [--days 7] [--quiet 10] [--stale 45] [--settle 2]
    python tracker.py stats [--project ROOT]
sync creates or updates tracker.md; check prints the same report and writes nothing; stats
writes nothing either: how the applications fared, per channel, per source and in total.

sync adds a row for every application folder and for every vacancy of the last --days days
that seen.json lists as recommended or needs-checking, sets Status to what the send log
says, refreshes the Application column and puts each row under the heading of its status.
Everything else in the file stays as it is. Where a row says more than the records (for
example "interview" without a recorded send) it is reported, never overwritten.

Waiting for an answer (rows with Status "sent"): "quiet:" when the last contact with the
employer was --quiet days ago or more and fewer than two follow-ups went out - time to
offer a follow-up (not for an application sent only through a form: company site, Indeed,
LinkedIn Easy Apply, DOU - there is no thread to write in; an Indeed or DOU vacancy handed off to
the user, channel "manual", went through that board's form too); "stale:" when the first contact
was --stale days ago or more, or two follow-ups got no answer - time to offer closing the
row. A contact is each sent package (the application and the messages on top of it, one a
day; the day the user named for a hand-off, "sent_on" in the send log, comes before the day it was
reported), an application recorded only in seen.json ("applied"), and a follow-up the user sent
by hand ("followed_up": [dates] in the vacancy's seen.json entry). A "quiet:" line quotes the row's
Next step: it may say in the user's own language that no reminder is wanted. A date in Due that is
still ahead silences both until that day; a Next step that is the words "no follow-up" -
alone, or followed by a note after a comma or a dash with spaces around it - silences
"quiet:" for that row, and closing is still offered when it is stale. A follow-up folder
(<folder>_followup, ...) that is sending, unconfirmed, handed off or approved less than a
day ago gets a "note:" instead of a new offer - also on a row that was answered, on one
without a dated contact and while a day in Due is still ahead. A vacancy handed off --settle days
ago or more, whose user never said whether it was sent, gets a "note:" too, and so do, in one line
for all, the answered rows without a day in Due: nothing else would bring either of them back.

stats counts the rows as sync would leave them, one line per channel and per source (most
sent first), one per band of the Fit column when a counted row has a score, and a total.
The fit lines leave out the rows of the channel "inbound": the company wrote first, so the
score did not choose them.
Sent: Status sent, replied, interview, test-task, offer or rejected, or closed with a
recorded send (a send log or "applied" in seen.json) or a recorded stage; answered:
replied, interview, test-task, offer or rejected, with answered / sent in whole percent;
interviews: interview, test-task or offer. A row that is rejected or closed now keeps the
stage it got to when the vacancy's seen.json entry has "reached": "replied", "interview",
"test-task" or "offer" - without it a rejection after two interviews counts as no interview,
and a row closed after an answer as unanswered ("outcome" is free text and proves neither).
Such rows are named in a "note:" above the counts: every counted row that is rejected, and every
one closed with an "outcome", as long as "reached" is none of the four stages. "reached": "sent"
says that it got no further than the application: the row counts as before and is not named again.
A row that stands at one of the four stages while "reached" still says "sent" (it was opened again)
gets an "attention:" line: closed later with that word, it would hide the stage without a note.
A row that is not yet answered although "reached" says so gets an "attention:" line, and
neither "quiet:" nor "stale:": it was answered. A follow-up of it that is still out keeps its
"note:" - an answer does not say what became of that message.
The channel is "via" of that entry when it has one ("referral": how the application really
travelled), else that of the application's first package that went out (not a follow-up),
"seen.json" for a send known only from there; the source is the vacancy key before ":"
(djinni, linkedin, other, ...).
Exit code 0 = fine, 1 = refused or, for check, out of date / needs attention.
"""
import argparse
import codecs
import datetime as dt
import os
import re
import shutil
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True                    # no __pycache__ inside the skill folders
sys.path.insert(0, str(Path(__file__).resolve().parent))
from outbox import (APPROVAL_HOURS, Broken, Lock, app_folders, job_ids, read_app, read_log,  # noqa: E402
                    read_seen, same_job, title_key)

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "tracker.template.md"
COLUMNS = 8                                       # ID Vacancy Fit Status Application Progress Next-step Due
ID, VACANCY, FIT, STATUS, APPLICATION, PROGRESS, NEXT, DUE = range(COLUMNS)
SECTION_OF = {
    "found": "found", "unknown": "active", "prepared": "active", "approved": "active", "sending": "active",
    "sent": "active", "failed": "active", "unconfirmed": "active", "handed-off": "active", "replied": "active",
    "interview": "active", "test-task": "active", "offer": "active",
    "rejected": "closed", "skipped": "closed", "closed": "closed"}
ANSWERED = ("replied", "interview", "test-task", "offer", "rejected")
AFTER_SENDING = ("sent", *ANSWERED)
DROPPED = ("skipped", "closed")
BEST_FIRST = ("sent", "unconfirmed", "sending", "handed-off", "approved", "prepared", "failed")
MARKER = re.compile(r"\s*<!--\s*tracker:(active|found|closed)\s*-->\s*")
SEPARATOR = re.compile(r":?-+:?")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FILES = r"(?:\d{4}-\d{2}-\d{2} )?(?:[a-z-]+ )?\[files\]\([^()\s|]*/\)"
AUTO = re.compile(rf"{FILES}(?:; {FILES})*|applied(?: \d{{4}}-\d{{2}}-\d{{2}})?")     # an Application cell sync wrote
EMPTY = ("", "-", "–", "—")
MAX_FOLLOWUPS = 2                                 # after two silent follow-ups the honest step is closing
PENDING = ("approved", "sending", "unconfirmed", "handed-off")   # a follow-up on its way, not settled
NO_FOLLOWUP = ("company-site", "indeed", "linkedin-easy-apply", "dou")   # a form: no thread to write in
NOT_WANTED = re.compile(r"no[ _-]?follow[ _-]?ups?\.?", re.I)   # the whole Next step, or its part before "," or a dash
FOLLOWUP_FOLDER = re.compile(r"_follow[-_]?up\d*$", re.I)
REACHED = ("replied", "interview", "test-task", "offer")   # "reached" in seen.json: how far an application got
NO_FURTHER = "sent"                               # "reached" when nobody answered, or a rejected row got only the no
FIT_BANDS = ((85, "fit 85-100"), (70, "fit 70-84"), (55, "fit 55-69"), (0, "fit below 55"))   # the labels of scoring.md
NO_FIT = "fit unknown"


def flat(text):
    """One line without control, bidi and unpaired surrogate characters."""
    text = "".join(" " if c.isspace() else c for c in str(text or "") if c.isspace() or unicodedata.category(c)[0] != "C")
    return " ".join(text.split())


def clean(text, limit=140):
    """Text from a posting as one safe table cell."""
    text = flat(text)
    text = text if len(text) <= limit else text[:limit - 1].rstrip() + "…"
    text = text.replace("\\", "&#92;").replace("<", "&lt;").replace("`", "'")
    return re.sub(r"([|\[\]])", r"\\\1", text)


def link(title, url):
    url = re.sub(r"[\s|()<>`\\\[\]]", lambda m: quote(m.group(0)), flat(url))
    return f"[{title}]({url})" if re.match(r"https?://\S", url, re.I) else title


def row_id(text):
    return re.sub(r"[`|\\*<>\[\]\s]+", "-", unicodedata.normalize("NFC", flat(text))).strip("-")


def same_id(text):
    return row_id(text).casefold()


def cell_id(cell):
    code = re.search(r"`([^`]+)`", cell)
    return row_id(code.group(1) if code else cell.strip("*_~ "))


def split_row(line):
    """Cells of a table line, with or without the outer pipes; "\\|" is a literal pipe."""
    text = line.strip()
    text = text[1:] if text.startswith("|") else text
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", text)]


def is_separator(line):
    return "|" in line and all(SEPARATOR.fullmatch(c) for c in split_row(line))


class Row:
    def __init__(self, line, cells=None, stray=False):
        self.line, self.cells, self.dirty, self.stray = line, cells or split_row(line), bool(cells), stray
        self.ok = len(self.cells) == COLUMNS
        self.id = cell_id(self.cells[ID])

    @property
    def status(self):
        return re.sub(r"[\s_]+", "-", self.cells[STATUS].strip("*_`~ ").casefold()) if self.ok else ""

    def put(self, column, value):
        self.cells[column], self.dirty = value, True

    def text(self, eol):
        return "| " + " | ".join(self.cells) + " |" + eol if self.dirty else self.line


class Tracker:
    """tracker.md as lines. Under each of the three marked tables: rows, and the lines between
    and after them (kept as they are) up to the next heading."""
    def __init__(self, text):
        self.eol = "\r" if text.split("\n", 1)[0].endswith("\r") else ""
        self.lines = (text if text.endswith("\n") else text + self.eol + "\n").split("\n")
        self.span, self.items = {}, {}
        for number, line in enumerate(self.lines):
            mark = MARKER.fullmatch(line)
            if not mark:
                continue
            name, top = mark.group(1), number + 1
            if name in self.span:
                raise Broken(f"tracker.md has two tracker:{name} lines")
            while top < len(self.lines) and not self.lines[top].strip():
                top += 1
            table = self.lines[top:top + 2]
            if len(table) < 2 or not is_separator(table[1]) or {len(split_row(x)) for x in table} != {COLUMNS}:
                raise Broken(f"tracker.md: no table with {COLUMNS} columns under the tracker:{name} line")
            end = top + 2
            while end < len(self.lines) and not self.lines[end].lstrip().startswith("#") and not MARKER.fullmatch(self.lines[end]):
                end += 1
            self.span[name], self.items[name] = (top + 2, end), self.parse(self.lines[top + 2:end])
        missing = [n for n in ("active", "found", "closed") if n not in self.span]
        if missing:
            raise Broken("tracker.md is not in the kit's format (no line " +
                         ", ".join(f"<!-- tracker:{n} -->" for n in missing) + "). Nothing was changed. With the "
                         "user's yes rename it to tracker-old.md, run sync, then carry its notes over")

    @staticmethod
    def parse(lines):
        items, table = [], True                   # still in the unbroken table?
        for line in lines:
            cells = split_row(line)
            full = len(cells) == COLUMNS and not is_separator(line)
            named = full and "`" in cells[ID]
            if named or (table and line.strip().startswith("|")) or (full and Row(line).status in SECTION_OF):
                items.append(Row(line, stray=not table))
            else:
                items, table = items + [line], False
        return items

    def rows(self):
        return [x for items in self.items.values() for x in items if isinstance(x, Row)]

    def elsewhere(self):
        """IDs in the first cell of table lines that are not rows of the three tables."""
        inside = {n for start, end in self.span.values() for n in range(start, end)}
        lines = [x for n, x in enumerate(self.lines) if n not in inside]
        lines += [x for items in self.items.values() for x in items if isinstance(x, str)]
        return {same_id(cell_id(split_row(x)[ID])) for x in lines if "|" in x and "`" in split_row(x)[ID]}

    def insert(self, row):
        items = self.items[SECTION_OF[row.status]]
        items.insert(next((n for n, x in enumerate(items) if isinstance(x, str)), len(items)), row)

    def place(self):
        """Move each row to the table of its status; returns the IDs that moved."""
        moved = []
        for name, items in self.items.items():
            for row in [x for x in items if isinstance(x, Row)]:
                if row.ok and SECTION_OF.get(row.status, name) != name:
                    items.remove(row)
                    self.insert(row)
                    moved.append(row.id)
        return moved

    def text(self):
        out, at = [], 0
        for name, (start, end) in sorted(self.span.items(), key=lambda x: x[1]):
            out += self.lines[at:start] + [x.text(self.eol) if isinstance(x, Row) else x for x in self.items[name]]
            at = end
        return "\n".join(out + self.lines[at:])


class Jobs:
    """Finds another entry for the same job without comparing every pair."""
    def __init__(self):
        self.known = {}

    @staticmethod
    def tokens(vacancy):
        return job_ids(vacancy) | {"title " + title_key(vacancy.get("title"))}

    def add(self, name, vacancy):
        for token in self.tokens(vacancy):
            self.known.setdefault(token, []).append((name, vacancy))

    def find(self, name, vacancy):
        return next((n for t in self.tokens(vacancy) for n, v in self.known.get(t, ())
                     if n != name and same_job(vacancy, v)), None)


def vacancy_of(key, entry):
    return {"key": str(key), **{f: str(entry.get(f) or "") for f in ("title", "company", "url")}}


def pack_of(entry):
    return entry["pack"].strip().rstrip("/\\").casefold() if isinstance(entry.get("pack"), str) else ""


def read_entries(root, problems):
    """seen.json as {comparable ID: (key, entry)}."""
    entries = {}
    for key, entry in read_seen(root / "any").items():
        if not isinstance(entry, dict):
            continue
        name = same_id(key)
        if not name:
            problems.append(f"seen.json: unusable key {key!r}")
        elif name not in entries:
            entries[name] = (key, entry)
        else:
            problems.append(f"seen.json: {key} and {entries[name][0]} count as one key")
            if entry.get("applied") and not entries[name][1].get("applied"):
                entries[name] = (key, entry)
    return entries


def expired(log):
    """An approved package whose yes is over a day old can no longer be sent: it is a draft
    again, not a follow-up on its way (outbox.py refuses it the same way: in real time when the
    yes has its "utc_offset", in local time when it was recorded without one)."""
    if log["status"] != "approved":
        return False
    try:
        approval = log.get("approval") if isinstance(log.get("approval"), dict) else {}
        at = dt.datetime.fromisoformat(flat(approval.get("at")) + flat(approval.get("utc_offset")))
        now = dt.datetime.now().astimezone() if at.tzinfo else dt.datetime.now()
        return not dt.timedelta(0) <= now - at < dt.timedelta(hours=APPROVAL_HOURS)
    except (ValueError, TypeError):
        return True


def day_of(entry):
    """The day of a history entry: the one the user named for a send they reported later, else the day it was written."""
    named = flat(entry.get("sent_on"))
    return named if DATE.fullmatch(named) else flat(entry.get("at"))[:10]


def sent_day(history):
    """The day a package went out: the day the user named ("sent_on"), its last "sending" before the "sent"
    that counts (the button was pressed then, even when the proof came later), else the day "sent" was
    recorded. A "failed" after it - a bounce, a send that did not arrive - drops that day: the next send
    that goes out counts. A "failed" recorded by mistake and corrected drops it too, since the log does not
    say which of the two it was: the wait then runs from the correction, and "sent_on" puts it right."""
    day = out = ""
    for entry in history:
        if entry.get("status") == "sending":
            day = flat(entry.get("at"))[:10]
        elif entry.get("status") == "sent":
            out = day_of(entry) if entry.get("sent_on") else out or day or day_of(entry)
        elif entry.get("status") == "failed":    # it did not go out: the next one that does counts
            day = out = ""
    return out


def collect(root):
    """(records, entries, broken, problems): one record per vacancy that has an application
    folder or was applied to; seen.json; the IDs whose folder cannot be read."""
    problems, records, broken = [], {}, set()
    entries = read_entries(root, problems)
    by_pack = {pack_of(e): name for name, (_, e) in entries.items() if pack_of(e)}

    def record(name, key, vacancy=None):
        seen_key, entry = entries.get(name, (key, {}))
        return records.setdefault(name, {
            "id": row_id(key), "vacancy": vacancy or vacancy_of(seen_key, entry), "entry": entry, "logs": [],
            "files": [], "folders": set(), "history": False, "sent_on": [], "sends": [], "channels": [], "pending": [],
            "open": [], "handed": [],
            "packages": []})

    for folder in app_folders(root) if root.is_dir() else []:
        linked, key = by_pack.get(folder.name.casefold(), ""), ""
        try:
            app = read_app(folder) if (folder / "application.json").exists() else None
            vacancy = (app or {}).get("vacancy") or {}
            key = vacancy.get("key") or ""
            logged = app is not None or (folder / "send-log.json").exists()
            log = read_log(folder)
        except (Broken, OSError, RecursionError) as exc:
            problems.append(f"{folder.name}: {exc}")
            broken |= {same_id(key), linked, same_id(folder.name)} - {""}
            continue
        if not same_id(key):
            vacancy, key = None, entries[linked][0] if linked else folder.name
        if not same_id(key):
            problems.append(f"{folder.name}: no usable vacancy.key")
            continue
        item = record(same_id(key), key, vacancy)
        item["folders"].add(same_id(folder.name))
        sent = [day_of(h) for h in log["history"] if h.get("status") == "sent"]
        channel = flat((app or {}).get("channel"))
        what = [sent[-1] if sent and log["status"] == "sent" and DATE.fullmatch(sent[-1]) else "",
                channel if re.fullmatch(r"[a-z-]+", channel) else "", f"[files]({quote(folder.name)}/)"]
        item["files"].append(" ".join(filter(None, what)))
        if logged:
            item["logs"].append(log["status"])
            item["history"] |= bool(log["history"])
            item["sent_on"] += sent
            day = sent_day(log["history"])
            item["packages"].append((folder.name, channel, log["status"], day))
            if log["status"] == "sent" and DATE.fullmatch(day):
                item["sends"].append(day)         # one contact per package that went out
                board = str(key).split(":", 1)[0].casefold()
                item["channels"].append(board if channel == "manual" and board in ("indeed", "dou") else channel)
            if FOLLOWUP_FOLDER.search(folder.name) and log["status"] in PENDING and not expired(log):
                item["pending"].append((log["status"], folder.name))
            if log["status"] in ("sending", "unconfirmed"):
                item["open"].append((log["status"], folder.name))
            if log["status"] == "handed-off" and not FOLLOWUP_FOLDER.search(folder.name):
                item["handed"].append((next((day_of(h) for h in reversed(log["history"])
                                             if h.get("status") == "handed-off"), ""), folder.name))
    for name, (key, entry) in entries.items():
        if entry.get("applied") or entry.get("outcome"):
            record(name, key)
    for name in broken:
        records.pop(name, None)
    for item in records.values():
        applied, status = flat(item["entry"].get("applied")), next((s for s in BEST_FIRST if s in item["logs"]), None)
        elsewhere = not item["sent_on"] or applied[:10] < min(item["sent_on"])
        if applied and elsewhere and all(FOLLOWUP_FOLDER.search(f) for _, f in item["open"]):
            status = "sent"                       # not by the packages in these folders
        elif applied and status != "sent":
            problems.append(f"{item['id']}: seen.json says applied {applied}, the send log says {status}")
        item["status"] = status
        item["application"] = "; ".join(item["files"]) or (
            ("applied " + applied[:10] if DATE.fullmatch(applied[:10]) else "applied") if applied else "-")
    return records, entries, broken, problems


def new_row(key, vacancy, entry, status, application="-", progress="-"):
    title, company = clean(vacancy.get("title")) or clean(key), clean(vacancy.get("company"))
    score = entry.get("score")
    fit = str(score)[:6] if isinstance(score, (int, float)) and not isinstance(score, bool) else "-"
    name = link(title, vacancy.get("url")) + (f" · {company}" if company else "")
    return Row("", [f"`{row_id(key)}`", name, fit, status, application, progress, "-", "-"])


def update_row(row, record):
    """Bring one row in line with its record; returns (changes, problems)."""
    says, is_, changes, problems = row.status, record["status"], [], []
    outcome = record["entry"].get("outcome")
    if says and says not in SECTION_OF:           # a typo, a translation, shifted columns: leave the row alone
        return changes, problems
    if row.cells[APPLICATION] != record["application"]:
        if row.cells[APPLICATION] in EMPTY or AUTO.fullmatch(row.cells[APPLICATION]):
            row.put(APPLICATION, record["application"])
            changes.append(f"application: {row.id}")
        elif record["files"]:
            problems.append(f"{row.id}: Application was edited by hand and is not refreshed - move the text to Progress")
    if is_ is None and says == "found" and record["files"]:
        is_ = "prepared"                          # a pack was built for it, nothing is logged yet
    if is_ is None:
        if says in AFTER_SENDING and not outcome:
            problems.append(f"{row.id}: {says}, but no send is recorded - ask the user, then record it (applied in seen.json)")
    elif says == is_ or (is_ == "sent" and says in (*AFTER_SENDING, "closed")):
        pass
    elif outcome and says in ANSWERED and is_ in ("prepared", "approved", "failed"):
        pass                                      # they wrote first, the pack comes later
    elif says == "closed" and is_ == "unconfirmed":
        pass                                      # the user gave up waiting; the repeat guard stays
    elif ((says in AFTER_SENDING and not (says == "sent" and record["sent_on"]))
          or (says in DROPPED and is_ in ("sent", "sending", "unconfirmed"))
          or (says in ("sending", "unconfirmed", "handed-off") and is_ == "prepared" and not record["history"])):
        problems.append(f"{row.id}: the tracker says {says}, the records say {is_} - ask the user, then correct the wrong one")
    elif says not in DROPPED:
        row.put(STATUS, is_)
        changes.append(f"status: {row.id} {says or '(empty)'} -> {is_}")
    return changes, problems


def wanted(entry, since):
    """A vacancy from the job search that still waits for the user's decision."""
    return (entry.get("verdict") in ("recommended", "needs-checking") and not entry.get("applied")
            and not entry.get("outcome") and str(entry.get("first_seen") or "") >= since)


def number(entry):
    score = entry.get("score")
    return score if isinstance(score, (int, float)) else -1


def rename_rows(tracker, records):
    """A row that had only its folder's name as ID gets the vacancy's key."""
    key_of = {f: name for name, r in records.items() for f in r["folders"] if f != name}
    present, changes, problems = {same_id(r.id) for r in tracker.rows()}, [], []
    for row in tracker.rows():
        old = same_id(row.id)
        new = key_of.get(old)
        if not row.ok or old in records or not new:
            continue
        if new in present:
            problems.append(f"{row.id}: the same application as {records[new]['id']} - move its notes there and delete this row")
            continue
        present.add(new)
        changes.append(f"id: {row.id} -> {records[new]['id']}")
        row.put(ID, f"`{records[new]['id']}`")
        row.id = records[new]["id"]
    return changes, problems


def check_row(row, record, entry, jobs, vacancy, today):
    """(problems, due) that depend on one row alone."""
    if not row.ok:
        return [f"{row.id or 'a row without an ID'}: {len(row.cells)} columns instead of {COLUMNS} - "
                "write a | inside a cell as \\|"], []
    problems, due, status = [], [], row.status
    if status not in SECTION_OF:
        problems.append(f"{row.id}: unknown status \"{row.cells[STATUS]}\"")
    if not row.id:
        problems.append(f"a row has no ID: {row.cells[VACANCY]}")
    if row.stray:
        problems.append(f"{row.id}: something above this row breaks the table (a blank line, a comment)")
    if status == "unknown":
        problems.append(f"{row.id}: no send log - ask the user whether it was sent")
    if entry.get("outcome") and status not in (*ANSWERED, *DROPPED):
        problems.append(f"{row.id}: seen.json has an outcome ({entry['outcome']}) - set the status that fits it")
    elif reached_of(entry) and status in SECTION_OF and status not in (*ANSWERED, *DROPPED):
        problems.append(f"{row.id}: {status}, but seen.json says it reached {reached_of(entry)} - set the status that fits")
    elif status in ("found", "prepared", "approved") and str(entry.get("verdict")).startswith("excluded"):
        problems.append(f"{row.id}: {status}, but seen.json says {entry['verdict']}")
    if status in REACHED and stage_in(entry) == NO_FURTHER:
        problems.append(f'{row.id}: {status}, but seen.json still has "reached": "{NO_FURTHER}" - write {status} there')
    twin = jobs.find(same_id(row.id), vacancy) if status == "found" and vacancy else None
    if twin:
        problems.append(f"{row.id}: the same job has an application as {twin}")
    if record is None and (status in AFTER_SENDING or status in ("approved", "sending", "unconfirmed")):
        problems.append(f"{row.id}: {status}, but no application is recorded - ask the user, then record it "
                        "(applied in seen.json)")
    if row.cells[DUE] not in EMPTY:
        try:
            if not DATE.fullmatch(row.cells[DUE]):
                raise ValueError
            day = dt.date.fromisoformat(row.cells[DUE])
            if day <= today and SECTION_OF.get(status) != "closed":
                due.append(f"{row.id}: {row.cells[NEXT]} ({day})")
        except ValueError:
            problems.append(f"{row.id}: Due must be YYYY-MM-DD or -, not \"{row.cells[DUE]}\"")
    return problems, due


def contacts(record, entry, today):
    """Sorted dates on which the employer was written to about this job (one a day). A date in
    the future or before 2000 is a typo, not a contact."""
    dates = list(record["sends"])
    applied = flat(entry.get("applied"))[:10]
    if DATE.fullmatch(applied) and (not dates or applied < min(dates)):
        dates.append(applied)                     # applied without this kit, or before its packages
    by_hand = entry.get("followed_up")
    for item in by_hand if isinstance(by_hand, list) else [by_hand] if by_hand else []:
        dates += DATE.findall(flat(item))         # "2026-11-20, 2026-11-25" written as one text
    valid = set()
    for day in dates:
        try:
            day = dt.date.fromisoformat(day)
        except ValueError:                        # 2026-13-45: not a date, not a contact
            continue
        if dt.date(2000, 1, 1) <= day <= today:
            valid.add(day)
    return sorted(valid)


def not_wanted(cell):
    """True when a Next step cell is the user's mark "no follow-up": the whole cell, or its part before a
    comma or a dash with spaces around it ("no follow-up, they said two weeks", "no follow-up – asked
    Ravi"); quotation marks or emphasis around the words do not count. A sentence that only holds the
    words ("no follow-up yet - draft one") is not the mark, and neither are the words struck out."""
    mark = re.split(r",|\s(?:-{1,3}|[–—−])\s", cell, maxsplit=1)[0].strip("*_`\"'“”„‘’‚«» ")
    return bool(NOT_WANTED.fullmatch(mark))


def silence(row, record, entry, today, quiet, stale):
    """(quiet, stale, note) lines for a sent application that got no answer."""
    if not row.ok or row.status != "sent" or not record:
        return [], [], []
    # A follow-up that is on its way is settled first: on a stale row, on an answered one, on a row without a
    # dated contact and before a day in Due - that day says when to look at the silence again, not what
    # became of a message.
    if record.get("pending"):
        status, folder = record["pending"][0]
        return [], [], [f"{row.id}: the follow-up {folder} is {status} - settle it (ask the user; sent or "
                         "failed) before another one is offered"]
    if row.cells[DUE] not in EMPTY:
        try:
            if not DATE.fullmatch(row.cells[DUE]):
                raise ValueError
            if dt.date.fromisoformat(row.cells[DUE]) > today:
                return [], [], []                 # the user or an auto-reply set a day to look again
        except ValueError:
            pass                                  # check_row reports the bad Due; the clock still runs
    dates = contacts(record, entry, today)
    if not dates:
        return [], [], []
    waited, total, followups = (today - dates[-1]).days, (today - dates[0]).days, len(dates) - 1
    if reached_of(entry):                         # it was answered: check_row asks for the status, and no follow-up
        return [], [], []                         # or closing is offered - a message still out was noted above
    if total >= stale or (followups >= MAX_FOLLOWUPS and waited >= quiet):
        return [], [f"{row.id}: no answer {total} days after the application of {dates[0]} "
                    f"(follow-ups: {followups}) - offer to close it as no answer"], []
    channels = record.get("channels") or []
    if not_wanted(row.cells[NEXT]):               # the user's own mark; "stale:" above still offers closing
        return [], [], []
    if waited >= quiet and not (channels and all(c in NO_FOLLOWUP for c in channels)):
        step = "" if row.cells[NEXT] in EMPTY else f' (its Next step: "{row.cells[NEXT][:80]}")'
        return [f"{row.id}: no answer for {waited} days since {dates[-1]} "
                f"(follow-ups: {followups} of {MAX_FOLLOWUPS}) - offer a follow-up{step}"], [], []
    return [], [], []


def later(cell, today):
    """Whether a Due cell holds a day that is still ahead."""
    try:
        return bool(DATE.fullmatch(cell)) and dt.date.fromisoformat(cell) > today
    except ValueError:
        return False


def unsettled(row, record, entry, today, settle):
    """A "note:" for an application that was handed to the user and never settled: it counts nowhere until then."""
    if not row.ok or row.status != "handed-off" or not record or not record.get("handed") or entry.get("applied"):
        return []
    day, folder = min(record["handed"])
    try:
        since = (today - dt.date.fromisoformat(day)).days
    except ValueError:
        return []
    if since < settle or later(row.cells[DUE], today):
        return []
    return [f"{row.id}: handed off {since} days ago - ask the user whether they sent it, and when; then outbox.py finish "
            f"{folder} --status sent --sent-on <day>, or --status failed"]


def synchronise(tracker, root, days, today, quiet=10, stale=45, settle=2):
    """Change the tracker in memory; returns (changes, problems, due, notes, quiet, stale)."""
    records, entries, broken, problems = collect(root)
    changes, odd = rename_rows(tracker, records)
    problems += odd
    taken = Counter(same_id(r.id) for r in tracker.rows() if r.id)
    problems += [f"{name}: {n} rows with this ID" for name, n in taken.items() if n > 1]
    for row in tracker.rows():
        name = same_id(row.id)
        if row.ok and taken[name] == 1 and name in records:
            done, odd = update_row(row, records[name])
            changes, problems = changes + done, problems + odd

    elsewhere = tracker.elsewhere() - set(taken)
    sent_jobs, shown = Jobs(), Jobs()
    for name, record in records.items():
        shown.add(name, record["vacancy"])
        if record["status"] in ("sent", "sending", "unconfirmed", "handed-off"):
            sent_jobs.add(record["id"], record["vacancy"])
    for name in taken:
        if name in entries:
            shown.add(name, vacancy_of(*entries[name]))
    given_up = {same_id(r.id) for r in tracker.rows() if r.status == "closed"}
    problems += [f"{folder}: {status} - look whether it went out; never resend before that"
                 for name, record in records.items() for status, folder in record["open"]
                 if not (status == "unconfirmed" and name in given_up)]
    notes = []
    packs = {r for record in records.values() for r in record["folders"]}
    since = str(today - dt.timedelta(days=max(0, min(days, 36500))))
    waiting = [(name, key, entry) for name, (key, entry) in entries.items()
               if wanted(entry, since) and name not in records and name not in broken and pack_of(entry) not in packs]
    for name, record in records.items():
        if name in elsewhere:
            problems.append(f"{record['id']}: its row is outside the three tables - move it back, it is not kept in step")
        elif name not in taken:
            outcome = record["entry"].get("outcome")
            status = "replied" if outcome and record["status"] in (None, "sent") else record["status"] or "unknown"
            tracker.insert(new_row(record["id"], record["vacancy"], record["entry"], status,
                                   record["application"], clean(outcome, 300) or "-"))
            changes.append(f"added: {record['id']} ({status})")
            if outcome:
                problems.append(f"{record['id']}: added as {status} - set the status that fits the outcome in seen.json")
    for name, key, entry in sorted(waiting, key=lambda x: -number(x[2])):
        if name in elsewhere:
            problems.append(f"{row_id(key)}: its row is outside the three tables - move it back, it is not kept in step")
        elif name in taken:
            continue
        elif shown.find(name, vacancy_of(key, entry)):
            notes.append(f"{row_id(key)} gets no row - the same job as {shown.find(name, vacancy_of(key, entry))}")
        else:
            tracker.insert(new_row(key, vacancy_of(key, entry), entry, "found"))
            shown.add(name, vacancy_of(key, entry))
            changes.append(f"added: {row_id(key)} (found)")

    due, waiting, closing, dateless = [], [], [], []
    for row in tracker.rows():
        name = same_id(row.id)
        key, entry = entries.get(name, ("", {}))
        record = {} if name in broken else records.get(name)
        odd, late = check_row(row, record, entry, sent_jobs, vacancy_of(key, entry) if key else None, today)
        problems, due = problems + odd, due + late
        if taken[name] <= 1:                      # a doubled ID is reported above, not guessed at
            soon, old, odd = silence(row, record, entry, today, quiet, stale)
            waiting, closing, notes = waiting + soon, closing + old, notes + odd + unsettled(row, record, entry, today, settle)
            if row.ok and row.status in REACHED and row.cells[DUE] in EMPTY:
                dateless.append(f"{row.id} ({row.status})")
    if dateless:
        notes.append(f"answered, but without a day in Due, so nothing brings them back: {', '.join(dateless)} - write the "
                     "next step and its day")
    changes += [f"moved: {i}" for i in tracker.place()]
    return changes, problems, due, notes, waiting, closing


def channel_of(record, entry):
    """How the application itself went out: "via" of the vacancy's seen.json entry when the user
    said how it really travelled ("referral"), else the channel of its first sent package that is
    not a follow-up, "seen.json" when only seen.json knows of it (or knows of an earlier one), else
    the channel of a package that may have gone out (handed off, unconfirmed), else "unknown"."""
    via = entry.get("via") if isinstance(entry.get("via"), str) else ""
    via = re.sub(r"[\W_]+", "-", flat(via).casefold()).strip("-")[:30].rstrip("-")
    if via:
        return via
    packages = [p for p in (record or {}).get("packages", ()) if not FOLLOWUP_FOLDER.search(p[0])]
    went = sorted((day if DATE.fullmatch(day) else "~", name, channel) for name, channel, status, day in packages
                  if status == "sent")
    applied = flat(entry.get("applied"))[:10]
    if went and not (DATE.fullmatch(applied) and applied < went[0][0]):
        return went[0][2] or "unknown"
    if entry.get("applied") or entry.get("outcome"):
        return "seen.json"
    return next((c for _, c, s, _ in packages if c and s in ("handed-off", "unconfirmed", "sending")), "unknown")


def stage_in(entry):
    """The "reached" of a seen.json entry, written like a status."""
    return re.sub(r"[\s_]+", "-", flat(entry.get("reached")).strip("*_`~ ").casefold())


def reached_of(entry):
    """How far an application got, as the vacancy's seen.json entry keeps it: a status of REACHED or ""."""
    value = stage_in(entry)
    return value if value in REACHED else ""


def fit_band(cell):
    """The stats group of a Fit cell: its band, or NO_FIT when the cell does not start with a score of 0-100
    ("86", "86 · strong", "**86**")."""
    found = re.match(r"(\d{1,3})(?!\d)", cell.strip("*_`~ "))
    if not found or int(found.group(1)) > 100:
        return NO_FIT
    return next(name for floor, name in FIT_BANDS if int(found.group(1)) >= floor)


def funnel(tracker, records, entries):
    """The stats lines: a note with the ended rows whose stage nobody recorded, then the counts per
    channel, per source (most sent first), per band of the Fit column (only when a counted row has a
    score; without the rows of the channel "inbound") and in total."""
    groups, counted, bands, rejections, closings = {}, set(), [], [], []

    def add(group, counts):
        groups[group] = [a + b for a, b in zip(groups.get(group, (0,) * 5), counts)]

    for row in tracker.rows():
        name, status = same_id(row.id), row.status
        record, entry = records.get(name), entries.get(name, ("", {}))[1]
        recorded = "sent" in (record or {}).get("logs", ()) or bool(flat(entry.get("applied")))
        reached = reached_of(entry)
        if (name and name in counted) or not (status in AFTER_SENDING or (status == "closed" and (recorded or reached))):
            continue
        counted.add(name)
        if name and not reached and stage_in(entry) != NO_FURTHER:
            if status == "rejected":
                rejections.append(row.id)
            elif status == "closed" and flat(entry.get("outcome")):   # without one it was most likely never answered
                closings.append(row.id)
        source = flat(row.id.split(":", 1)[0]).casefold() if ":" in row.id else ""
        stages = {status, reached}                # where the row is now, and how far it got before
        counts = (1, bool(stages & set(ANSWERED)), bool(stages & {"interview", "test-task", "offer"}),
                  "offer" in stages, status == "rejected")
        channel = channel_of(record, entry)
        for group in (f"channel {channel}", f"source {source or 'unknown'}", "total"):
            add(group, counts)
        if channel != "inbound":                  # they wrote first: the score did not choose this row
            bands.append((fit_band(row.cells[FIT]), counts))
    if any(band != NO_FIT for band, _ in bands):
        for band, counts in bands:
            add(band, counts)

    def most_sent_first(prefix):
        return sorted((g for g in groups if g.startswith(prefix)), key=lambda g: (-groups[g][0], g))

    order = (most_sent_first("channel ") + most_sent_first("source ")
             + [band for band in (*(name for _, name in FIT_BANDS), NO_FIT) if band in groups] + ["total"])
    lines = [f'note: {counts_as}, but seen.json has no stage in "reached" (look it up or ask, never guess; '
             f'"{NO_FURTHER}" only when {when}): {", ".join(ids)}'
             for counts_as, when, ids in (
                 ("rejected, counted as no interview", "the no was the only answer", rejections),
                 ("closed with an outcome, counted as unanswered", "no person answered", closings)) if ids]
    for group in order:
        sent, answered, interviews, offers, rejected = groups.get(group, (0,) * 5)
        rate = f"{(200 * answered + sent) // (2 * sent)}%" if sent else "-"
        lines.append(f"{group}: sent {sent}, answered {answered} ({rate}), interviews {interviews}, offers {offers}, "
                     f"rejected {rejected}")
    return lines


def read_text(path):
    data = path.read_bytes() if path.exists() else None
    try:
        text = (data or b"").decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Broken("tracker.md is not UTF-8 - save it as UTF-8 and run again") from exc
    if data is not None and not text.strip():
        raise Broken("tracker.md is empty - restore it from a backup; delete it only if nothing was in it")
    return data, text


def write(path, before, text):
    """Replace the file, unless somebody saved it in the meantime."""
    if before is not None and not os.access(path, os.W_OK):
        raise Broken("tracker.md is read-only")
    data = (codecs.BOM_UTF8 if (before or b"").startswith(codecs.BOM_UTF8) else b"") + text.encode("utf-8")
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        if before is not None:
            shutil.copymode(path, tmp)
        for attempt in range(6):
            if (path.read_bytes() if path.exists() else None) != before:
                raise Broken("tracker.md was changed by somebody else just now - nothing was written; run again")
            try:
                os.replace(tmp, path)
                return
            except PermissionError:               # Windows: the file is open elsewhere for a moment
                if attempt == 5:
                    raise
                time.sleep(0.3)
    finally:
        tmp.unlink(missing_ok=True)


class TrackerLock(Lock):
    """Its own file, so that it is never in the way of a send."""
    def __init__(self, root):
        self.path = root / ".tracker.lock"

    def __enter__(self):
        try:
            super().__enter__()
        except SystemExit:
            sys.exit(f"refused: another tracker sync is running (if not, delete {self.path})")


def run(root, command, days, today, quiet=10, stale=45, settle=2):
    path = (root / "tracker.md").resolve()
    before, text = read_text(path)
    tracker = Tracker(text if before is not None else TEMPLATE.read_text(encoding="utf-8"))
    changes, problems, due, notes, waiting, closing = synchronise(tracker, root, days, today, quiet, stale, settle)
    if command == "stats":                        # the rows as sync would leave them; nothing is written
        for line in funnel(tracker, *collect(root)[:2]):
            print(flat(line))
        return 0
    if before is None:
        changes.insert(0, "created: tracker.md")
    if command == "sync" and changes:
        write(path, before, tracker.text())
    would = "" if command == "sync" else "to do by sync - "
    for word, lines in ((would, changes), ("note: ", notes), ("attention: ", problems), ("due: ", due),
                        ("quiet: ", waiting), ("stale: ", closing)):
        for line in lines:
            print(flat(word + line))
    total = Counter(r.status for r in tracker.rows())
    print("total: " + (", ".join(f"{s} {total[s]}" for s in SECTION_OF if total[s]) or "no rows"))
    return 1 if command == "check" and (changes or problems) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("sync", "check", "stats"))
    ap.add_argument("--project", default=".")
    ap.add_argument("--days", type=int, default=7, help="how far back to look for found vacancies")
    ap.add_argument("--quiet", type=int, default=10, help="days without an answer before a follow-up is offered")
    ap.add_argument("--stale", type=int, default=45, help="days after the application before closing is offered")
    ap.add_argument("--settle", type=int, default=2, help="days after a hand-off before the user is asked about it")
    args = ap.parse_args()
    if args.quiet < 1 or args.stale < 1 or args.settle < 1:
        sys.exit("error: --quiet, --stale and --settle must be 1 or more days")
    root = Path(args.project).resolve() / "career" / "applications"
    if not root.parent.is_dir():
        sys.exit(f"error: {root.parent} not found - run from the project root or pass --project")
    try:
        if args.command in ("check", "stats"):
            sys.exit(run(root, args.command, args.days, dt.date.today(), args.quiet, args.stale, args.settle))
        root.mkdir(exist_ok=True)
        with TrackerLock(root):
            sys.exit(run(root, "sync", args.days, dt.date.today(), args.quiet, args.stale, args.settle))
    except (Broken, OSError, ValueError, RecursionError) as exc:
        sys.exit(f"refused: {flat(exc)}")


if __name__ == "__main__":
    main()
