#!/usr/bin/env python3
"""What already happened with vacancies and companies: where the user applied, what they turned
down and why. Reads the tracker, the send logs and seen.json; never writes anything.

Usage (from the project root, with the kit's interpreter):
    python history.py list   [--project ROOT]                          everything, grouped by what happened
    python history.py match  [--project ROOT] --file cards.json        one line per card ("-" reads stdin)
    python history.py match  [--project ROOT] --title T --company C [--key K] [--url U]

cards.json is a list: [{"key": "djinni:1", "title": "Product Designer", "company": "Northwind", "url": ""}]

match prints "ACTION | key | what is known". ACTION is one of:
    skip      this very posting is in seen.json or the tracker already; nothing to do
    retry     in seen.json as unread
    applied   the same job was applied to, handed off or answered (other board, new ID): exclude
    rejected  the same job ended with a rejection: exclude
    declined  the user turned the same job down: exclude unless the recorded reason no longer holds
    tracked   the same job is in the tracker under another ID: do not list it twice
    seen      the same job was read on another board; its verdict is given
    reopened  the same job had closed before the user applied: show it
    new       nothing about this job
A line may end with "company: ..." - other dealings with the same company, for the report.
"company unknown, the same title: ..." - match again when the posting shows the company.
"similar name, the same title: ..." - look whether it is the same job ("Zorq", "ZorqTech").
A job is the same by its board ID or link, or by equal title and alike company ("same title").
Exit code 0 = fine, 1 = something could not be read ("attention:" lines), so the answer is incomplete.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True                    # no __pycache__ inside the skill folders
sys.path.insert(0, str(Path(__file__).resolve().parent))
from outbox import (ANONYMOUS, Broken, alike, app_folders, company_key, job_ids, looks_like, name_words, plain,  # noqa: E402
                    read_app, read_log, remembered, same_job, same_name, title_key)
from tracker import PROGRESS, VACANCY, Tracker, collect, day_of, flat, read_text, same_id  # noqa: E402

GROUP_OF = {                                      # status in the tracker or the send log -> group
    "sent": "applied", "sending": "applied", "unconfirmed": "applied", "handed-off": "applied",
    "replied": "applied", "interview": "applied", "test-task": "applied", "offer": "applied",
    "rejected": "rejected", "skipped": "declined", "closed": "gone",
    "prepared": "tracked", "approved": "tracked", "failed": "tracked", "unknown": "tracked", "found": "tracked"}
TITLES = (("applied", "Applied or in progress"), ("finished", "Applied, closed"),
          ("rejected", "Rejected"), ("declined", "Turned down by the user"),
          ("tracked", "In the tracker, not sent"), ("gone", "Closed before applying"))
ORDER = ("applied", "finished", "rejected", "declined", "tracked", "gone")   # strongest first
ACTION = {"finished": "applied", "gone": "reopened"}
GENERIC = {"agency", "automation", "club", "cloud", "company", "consulting", "corp", "data", "design", "development",
           "digital", "engineering", "global", "group", "international", "lab", "labs", "marketing", "media", "network",
           "online", "partners", "product", "recruiting", "recruitment", "service", "services", "software", "solutions",
           "staffing", "studio", "studios", "system", "systems", "talent", "team", "tech", "technologies", "technology"}
DASHES = ("", "-", "–", "—")


def short(text, limit=220):
    text = flat(text).replace("**", "").replace("&#92;", "\\").replace("&lt;", "<").replace("\\|", "/")
    text = re.sub(r"\\([\[\]])", r"\1", text)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


@remembered
def words(name):
    return {w for w in name_words(plain(name)) if len(w) > 2 and w not in GENERIC}


def same_company(a, b):
    """Looser than same_job: "Northwind" and "ACME Northwind" count. Only used for a remark."""
    x, y = company_key(a), company_key(b)
    if x in ANONYMOUS or y in ANONYMOUS:
        return False
    if x == y or (x not in GENERIC and y not in GENERIC and alike(x, y)):
        return True
    if same_name(a, b) and not ({x, y} & GENERIC):
        return True
    p, q = words(a), words(b)
    return bool(p and q) and (p <= q or q <= p)


def vacancy_cell(cell):
    """(title, company, url) from "[Title](url) · Company" or "Title · Company"."""
    m = re.match(r"\s*\[((?:\\.|[^\]\\])*)\]\((\S*?)\)\s*(?:·\s*(.*))?$", cell)
    if m:
        return short(m.group(1), 200), short(m.group(3) or "", 200), m.group(2)
    title, _, company = cell.rpartition(" · ")
    return (short(title, 200), short(company, 200), "") if title else (short(cell, 200), "", "")


def where_of(root, names):
    """{folder: (date, channel, address)} - how each package went out."""
    out = {}
    for folder in app_folders(root):
        if same_id(folder.name) not in names:
            continue
        try:
            app = read_app(folder) if (folder / "application.json").exists() else {}
            log = read_log(folder)
        except (Broken, OSError, RecursionError):
            continue                              # collect() reports it
        done = [h for h in log["history"] if h.get("status") == log["status"]]
        to = app.get("recipient") or {}
        address = next((a for a in (flat(to.get("address")), flat(to.get("name"))) if a and "://" not in a), "")
        out[same_id(folder.name)] = (day_of((done or [{}])[-1]), flat(app.get("channel")), address,
                                     log["status"])
    return out


def load(root):
    """(jobs, seen entries, problems). A job: id, vacancy, group, status, where, why."""
    jobs, taken, rows = [], set(), []
    records, entries, _, problems = collect(root)
    if root.is_dir():                             # otherwise nothing was prepared yet
        try:
            before, text = read_text(root / "tracker.md")
            rows = Tracker(text).rows() if before is not None else []
            if before is None:
                problems.append("no tracker.md yet - run tracker.py sync; what the user turned down is unknown")
        except Broken as exc:
            problems.append(f"{exc}; what the user turned down is unknown")
    folders = {f for r in records.values() for f in r["folders"]}
    sends = where_of(root, folders) if folders else {}

    def add(name, shown, vacancy, status, record, progress=""):
        entry = (record or {}).get("entry") or entries.get(name, ("", {}))[1]
        logged = (record or {}).get("status")
        group = GROUP_OF.get(status) or GROUP_OF.get(logged) or "tracked"
        out = bool(record and (record["sent_on"] or entry.get("applied") or logged in ("sent", "handed-off")))
        if status == "closed" and (out or entry.get("outcome")):
            group = "finished"
        elif ((group in ("tracked", "gone", "declined") and logged in ("sent", "sending", "unconfirmed"))
              or (group in ("tracked", "gone") and logged == "handed-off")):
            group, status = "applied", logged     # the records outrank an overview
        where = []
        for folder in sorted((record or {}).get("folders", ())):
            date, channel, address, state = sends.get(folder, ("", "", "", "prepared"))
            if state != "prepared":
                where.append(" ".join(filter(None, (date, "via " + channel if channel else "", address, f"({state})"))))
        if not where and entry.get("applied"):
            where.append("applied " + flat(entry["applied"])[:10])
        why = [short(x) for x in (entry.get("outcome"), progress) if x and flat(x) not in DASHES]
        jobs.append({"id": shown, "name": name, "vacancy": vacancy, "group": group, "status": status or logged or "-",
                     "where": "; ".join(dict.fromkeys(where)), "why": " / ".join(dict.fromkeys(why))})
        taken.add(name)

    for row in rows:
        if not row.ok or not row.id:
            problems.append(f"tracker row not read: {short(row.line, 80)}")
            continue
        name = same_id(row.id)
        if name in taken:
            continue
        title, company, url = vacancy_cell(row.cells[VACANCY])
        record, entry = records.get(name), entries.get(name, ("", {}))[1]
        known = dict((record or {}).get("vacancy") or {})
        vacancy = {"key": row.id, "title": known.get("title") or entry.get("title") or title,
                   "company": known.get("company") or entry.get("company") or company,
                   "url": known.get("url") or entry.get("url") or url}
        add(name, row.id, vacancy, row.status, record, row.cells[PROGRESS])
    for name, record in records.items():          # records without a row yet
        if name not in taken:
            add(name, record["id"], record["vacancy"], record["status"] or "unknown", record)
    return jobs, entries, problems


def describe(job, role=True, company=True):
    v = job["vacancy"]
    head = f"{v.get('title') or job['id']} [{job['id']}] " if role else ""
    if role and company and v.get("company"):
        head = f"{v['company']} · {head}"
    return (head + job["status"] + (f", {job['where']}" if job["where"] else "")
            + (f": {job['why']}" if job["why"] else ""))


class Seen:
    """The entries of seen.json by their IDs and by their title: a card is compared with the few that can be the same
    job (same_job() asks for a shared ID or an equal title), not with the thousands that a long search leaves."""
    def __init__(self, entries):
        self.by_id, self.by_title = {}, {}
        for number, (key, entry) in enumerate(entries.values()):
            for job in job_ids({"key": key, "url": entry.get("url")}):
                self.by_id.setdefault(job, []).append((number, key, entry))
            title = title_key(entry.get("title"))
            if title:
                self.by_title.setdefault(title, []).append((number, key, entry))

    def with_ids(self, ids):
        """[(key, entry)] that share an ID, in the order of the file."""
        return [(k, e) for _, k, e in sorted((x for job in ids for x in self.by_id.get(job, ())), key=lambda x: x[0])]

    def alike(self, vacancy):
        """[(key, entry)] that share an ID or the title, in the order of the file."""
        found = {x[0]: x for job in job_ids(vacancy) for x in self.by_id.get(job, ())}
        found.update((x[0], x) for x in self.by_title.get(title_key(vacancy["title"]), ()))
        return [(k, e) for _, k, e in (found[n] for n in sorted(found))]


def match(card, jobs, entries, index=None):
    """(action, text) for one card; `index` is Seen(entries), made once for a file of cards."""
    index = index or Seen(entries)
    vacancy = {k: str(card.get(k) or "") for k in ("key", "title", "company", "url")}
    ids, name = job_ids(vacancy), same_id(vacancy["key"]) if vacancy["key"] else ""
    exact = [j for j in jobs if (name and j["name"] == name) or ids & job_ids(j["vacancy"])]
    alike_jobs = [j for j in jobs if j not in exact and same_job(vacancy, j["vacancy"])]
    others = [j for j in jobs if j not in exact and j not in alike_jobs
              and same_company(vacancy["company"], j["vacancy"].get("company"))]
    others.sort(key=lambda j: ORDER.index(j["group"]))

    def dealings(jobs):
        more = f" (+{len(jobs) - 4} more)" if len(jobs) > 4 else ""
        return " | company: " + " ; ".join(describe(j) for j in jobs[:4]) + more if jobs else ""
    company = dealings(others)

    seen = entries.get(name)
    if not seen:
        seen = next(iter(index.with_ids(ids)), None)
    if exact:
        exact.sort(key=lambda j: ORDER.index(j["group"]))
        stronger = sorted((j for j in alike_jobs if j["group"] != "gone"), key=lambda j: ORDER.index(j["group"]))
        if exact[0]["group"] == "gone" and stronger:      # closed here, but applied to (or declined) under another ID
            job = stronger[0]
            return ACTION.get(job["group"], job["group"]), "same title: " + describe(job) + company
        return "reopened" if exact[0]["group"] == "gone" else "skip", describe(exact[0], role=False) + company
    verdict = (flat(seen[1].get("verdict")) or "no verdict") if seen else ""
    if seen and not verdict.startswith("unread"):
        return "skip", verdict + company
    if alike_jobs:
        alike_jobs.sort(key=lambda j: ORDER.index(j["group"]))
        job = alike_jobs[0]
        return ACTION.get(job["group"], job["group"]), "same title: " + describe(job) + company
    twin = None if seen else next(((k, e) for k, e in index.alike(vacancy) if not flat(e.get("verdict")).startswith("unread")
                                   and same_job(vacancy, {"key": k, **{f: e.get(f) for f in ("title", "company", "url")}})), None)
    if twin:
        return "seen", f"same title: {twin[0]} {short(twin[1].get('verdict'), 160)}" + company
    if seen:
        return "retry", verdict + company
    if company_key(vacancy["company"]) in ANONYMOUS:
        title = title_key(vacancy["title"])
        maybe = [j for j in jobs if len(title.split()) >= 4 and title_key(j["vacancy"].get("title")) == title]
        if maybe:
            maybe.sort(key=lambda j: ORDER.index(j["group"]))
            return "new", "company unknown, the same title: " + describe(maybe[0])
    like = next(((k, e) for k, e in index.alike(vacancy) if not flat(e.get("verdict")).startswith("unread")
                 and looks_like(vacancy["company"], str(e.get("company") or ""))), None)
    near = [j for j in jobs if title_key(vacancy["title"]) and title_key(j["vacancy"].get("title")) == title_key(vacancy["title"])
            and looks_like(vacancy["company"], str(j["vacancy"].get("company") or ""))]
    if near:                                      # an application says more than an entry of the search
        first = min(near, key=lambda j: ORDER.index(j["group"]))
        company = " | similar name, the same title: " + describe(first) + dealings([j for j in others if j is not first])
    elif like:
        company = f" | similar name, the same title: {like[0]} {short(like[1].get('company'), 60)}, {short(like[1].get('verdict'), 100)}" + company
    return "new", company.removeprefix(" | ")


def read_cards(args):
    if not args.file:
        if not (args.title or args.key or args.url):
            sys.exit("error: give --file, or --title and --company, or --key / --url")
        return [{"key": args.key, "title": args.title, "company": args.company, "url": args.url}]
    try:
        raw = (sys.stdin.buffer.read().decode("utf-8-sig") if args.file == "-"     # UTF-8 whatever the code page
               else Path(args.file).read_text(encoding="utf-8-sig"))
        cards = json.loads(raw)
    except (OSError, ValueError) as exc:
        sys.exit(f"error: the cards cannot be read as UTF-8 JSON: {exc}")
    if not isinstance(cards, list) or not all(isinstance(c, dict) for c in cards):
        sys.exit("error: the cards must be a list of objects with key, title, company, url")
    return cards


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("list", "match"))
    ap.add_argument("--project", default=".")
    ap.add_argument("--file")
    for name in ("key", "title", "company", "url"):
        ap.add_argument(f"--{name}", default="")
    args = ap.parse_args()
    root = Path(args.project).resolve() / "career" / "applications"
    if not root.parent.is_dir():
        sys.exit(f"error: {root.parent} not found - run from the project root or pass --project")
    try:
        jobs, entries, problems = load(root)
    except (Broken, OSError, ValueError, RecursionError) as exc:
        sys.exit(f"error: {flat(exc)}")
    if args.command == "match":
        index = Seen(entries)
        for card in read_cards(args):
            action, text = match(card, jobs, entries, index)
            label = flat(card.get("key")) or f"{flat(card.get('title'))} · {flat(card.get('company'))}"
            print(f"{action} | {label}" + (f" | {flat(text)}" if text else ""))     # a title starts no line
    else:
        for group, title in TITLES:
            mine = sorted((j for j in jobs if j["group"] == group),
                          key=lambda j: plain(j["vacancy"].get("company")) or j["id"])
            if mine:
                print(f"\n## {title} ({len(mine)})")
                for job in mine:
                    print(flat(f"- {job['vacancy'].get('company') or '?'} · {describe(job, company=False)}"))
    for problem in problems:
        print("attention: " + flat(problem))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
