#!/usr/bin/env python3
"""Pulse: a quick check for new vacancies between full job-hunt runs, without a browser.

Reads two entries of career/candidate.md - "Pulse" (the RSS feeds and the title words to
skip) and "Watch list" (company job boards and their title words) - fetches each feed and
each board once (public endpoints, no sign-in, no browser), keeps fresh postings with
fitting titles, asks history.py what is already known and prints only what is left. It
does not touch seen.json, the tracker or the reports: the run that reads the output scores
the cards and records them. Its only file is career/job-search/pulse-state.json, which
remembers which RETRY / REOPENED cards it showed, so that they come back once a day and
not every hour.

Usage (from the project root, with the kit's interpreter):
    python pulse.py [--project ROOT] [--hours 72] [--cards FILE] [--all] [--no-state]

Output: a summary line, then one line per card
    TAG | key | title | company | published | url | location or salary [| what history.py knows]
or the line "NOTHING NEW". TAG is NEW, RETRY (unread so far), REOPENED (closed before the
user applied, open again) or UNCHECKED (history.py gave no answer). When a card is
UNCHECKED the line "HISTORY FAILED" follows the summary: nothing may be scored or notified
from such a run. "attention:" lines name a feed or board that failed or a part of
candidate.md that could not be read; "note:" lines name boards left to the full runs.
--cards FILE writes the cards as JSON with the posting text when the source gives it
(RSS descriptions; Ashby, Lever, Greenhouse, Recruitee, Personio, HiBob, Workable and
Screenloop details); a text that was cut ends with "[TEXT CUT]".
--all also lists the known cards with history.py's answer; --no-state reads and writes no
state (for checking by hand). Feeds keep postings published within --hours (default 72);
boards list open jobs only, so their jobs have no date window.
Exit code 0 = ran (failed sources are "attention:" lines), 2 = candidate.md or history.py
missing.
"""
import argparse
import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass
sys.dont_write_bytecode = True

AGENT = "Mozilla/5.0 (compatible; career-kit-pulse/1.0)"
TIMEOUT = 15           # seconds for each network read
DEADLINE = 30          # seconds for one whole request, so a slow host cannot hold the pulse
TEXT_LIMIT = 15000
REPEAT_HOURS = 24      # a RETRY / REOPENED card shown once is quiet for this long
KEEP_DAYS = 7          # state entries older than this are dropped
SHOW = ("new", "retry", "reopened", "unchecked")
QUIET = ("retry", "reopened")
HISTORY = Path(".claude/skills/career-apply/scripts/history.py")
STATE = Path("career/job-search/pulse-state.json")
SYSTEMS = ("ashby", "lever", "greenhouse", "workable", "recruitee", "personio", "hibob", "screenloop")


def fetch(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "*/*", **(headers or {})})
    start, chunks = time.monotonic(), []
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            chunks.append(chunk)
            if time.monotonic() - start > DEADLINE:
                raise TimeoutError(f"slower than {DEADLINE} s")
    return b"".join(chunks).decode("utf-8", errors="replace")


def plain(markup, limit=TEXT_LIMIT):
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", html.unescape(markup or ""), flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text if len(text) <= limit else text[:limit] + "\n[TEXT CUT]"


def flat(text, limit=160):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def aware(stamp):
    return stamp.replace(tzinfo=dt.timezone.utc) if stamp.tzinfo is None else stamp


def parse_time(value):
    """An aware datetime from an RSS date, an ISO string or epoch milliseconds; None if unknown."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return dt.datetime.fromtimestamp(value / 1000, dt.timezone.utc)
        text = str(value).strip()
        if re.match(r"\d{4}-\d{2}-\d{2}", text):
            text = text.replace("Z", "+00:00")
            text = re.sub(r"(\.\d{1,6})\d*", lambda m: m.group(1).ljust(7, "0"), text)   # 3.10 wants 3 or 6
            return aware(dt.datetime.fromisoformat(text))
        return aware(email.utils.parsedate_to_datetime(text))
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return None


def when(value):
    stamp = parse_time(value)
    if not stamp:
        return "" if value in (None, "") else str(value)[:25]
    try:
        return stamp.astimezone().isoformat(timespec="minutes")
    except (OverflowError, OSError, ValueError):            # Windows: dates before 1970
        return stamp.isoformat(timespec="minutes")


# ---------------------------------------------------------------- candidate.md

def bullet(lines, head):
    """The top-level bullet '- <head>' (bold allowed) and its indented sub-bullets.
    Blank lines inside the list are passed over; the list ends at the next line that is not
    indented (a top-level bullet, a heading, plain text)."""
    want = re.compile(rf"^[-*]\s+\**\s*{re.escape(head)}\b", re.I)
    for i, line in enumerate(lines):
        if want.match(line):
            subs = []
            for sub in lines[i + 1:]:
                if not sub.strip():
                    continue
                if not sub[0].isspace():
                    break
                subs.append(re.sub(r"^[-*]\s+", "", sub.strip()))
            return line, subs
    return None, []


def word_list(text, label):
    found = re.search(rf"{label}:\s*([^.]+)\.", text or "", re.I)
    if not found:
        return []
    return [w.strip(" *`") for w in re.split(r"[,/]", found.group(1)) if w.strip(" *`")]


def pattern(words):
    if not words:
        return None
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in words) + r")(?!\w)", re.I)


def read_config(candidate):
    text = re.sub(r"(?s)<!--.*?-->", "", candidate.read_text(encoding="utf-8-sig"))   # comments and examples
    lines = text.splitlines()
    problems, notes = [], []
    pulse, pulse_lines = bullet(lines, "Pulse")
    pulse = " ".join([pulse] + pulse_lines) if pulse else None
    feeds, skip = [], []
    if pulse:
        feeds = re.findall(r"`(https?://[^`]+)`", pulse)
        skip = word_list(pulse, "Skip titles with")
        if not feeds:
            problems.append("candidate.md: the Pulse entry names no feed (`https://...`)")
    else:
        problems.append("candidate.md has no '- Pulse' entry under the search preferences: feeds are not read")
    watch, subs = bullet(lines, "Watch list")
    titles = word_list(watch, "Title words") if watch else []
    boards = []
    for sub in subs:
        parts = [p.strip() for p in sub.split("|")]
        if len(parts) < 2 or not parts[0]:
            continue
        found = re.search(r"`([^`]+)`", parts[1])
        boards.append({"name": parts[0].strip("* "), "system": (parts[1].split() or [""])[0].strip("*").lower(),
                       "slug": found.group(1) if found else ""})
    if not watch:
        notes.append("candidate.md has no Watch list - only the feeds are read")
    elif not titles:
        problems.append("candidate.md: the Watch list gives no 'Title words: ...' - its boards are not read")
    elif not boards:
        problems.append("candidate.md: no board could be read from the Watch list (expected '  - name | System `slug` | note')")
    return feeds, pattern(skip), pattern(titles), boards, problems, notes


# ---------------------------------------------------------------- feeds

def squash(text):
    return re.sub(r"[\W_]+", "", (text or "").lower())


def alike(a, b):
    a, b = squash(a), squash(b)
    n = min(len(a), len(b), 6)
    return n >= 3 and a[:n] == b[:n]


def dou_title(title, slug):
    """DOU feed titles read '<title> в <company>[, <salary>][, <cities>]'. The title itself may
    contain ' в ', so the split whose company matches the link's company slug wins, else the last."""
    parts = title.split(" в ")
    best = (title, slug, "")
    for i in range(1, len(parts)):
        head, rest = " в ".join(parts[:i]), " в ".join(parts[i:])
        company, _, extra = rest.partition(", ")
        best = (head, company, extra)
        if alike(company, slug):
            return best
    return best


def feed_key(link):
    dou = re.search(r"jobs\.dou\.ua/companies/([^/]+)/vacancies/(\d+)", link)
    if dou:
        return f"dou:{dou.group(2)}", dou.group(1)
    djinni = re.search(r"djinni\.co/jobs/(\d+)-", link)
    if djinni:
        return f"djinni:{djinni.group(1)}", ""
    return "", ""


def read_feed(url, hours):
    root = ET.fromstring(fetch(url))
    if root.tag.lower() != "rss" and root.find("channel") is None:
        raise ValueError(f"not an RSS feed (root element <{root.tag}>)")
    keyword = re.search(r"[?&]primary_keyword=([^&]+)", url)
    wanted = urllib.parse.unquote_plus(keyword.group(1)) if keyword else ""
    cards, categories, total = [], set(), 0
    limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    for item in root.iter("item"):
        total += 1
        title = html.unescape(item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        link = link.split("?")[0] if "jobs.dou.ua" in link else link
        published = item.findtext("pubDate") or ""
        for cat in item.findall("category"):
            categories.add((cat.text or "").strip())
        stamp = parse_time(published)
        if stamp and stamp < limit:
            continue
        key, slug = feed_key(link)
        company, extra = slug, ""
        if key.startswith("dou:"):
            title, company, extra = dou_title(title, slug)
        cards.append({"key": key or f"feed:{link}", "title": title, "company": company, "url": link,
                      "published": when(published), "where": extra,
                      "text": plain(item.findtext("description") or ""), "source": url})
    notes = []
    if total == 0:
        notes.append("the feed has no items - check the address")
    if wanted and categories and wanted not in categories:
        notes.append(f"the feed ignored primary_keyword={wanted} (items are in {sorted(categories)[:3]})"
                     " - the key is unknown to the site, its cards are not that category")
    return cards, total, notes


# ---------------------------------------------------------------- watch-list boards

def json_after(page, marker):
    at = page.find(marker)
    if at < 0:
        raise ValueError(f"{marker} not found - the page format changed")
    value, _ = json.JSONDecoder().raw_decode(page, at + len(marker))
    return value


def need(data, key):
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError(f"no '{key}' list in the answer - the API format changed")
    return data[key]


def job(job_id, title, url, where="", published=None, text=""):
    return {"id": job_id, "title": title, "url": url, "where": where, "published": published, "text": text}


def board_jobs(system, slug):
    """The board's open jobs: [{id, title, url, where, published, text}]."""
    if system == "ashby":
        data = json.loads(fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
        return [job(j.get("id"), j.get("title"), j.get("jobUrl"),
                    "; ".join([j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []])
                    + (" (remote)" if j.get("isRemote") else ""), j.get("publishedAt"), plain(j.get("descriptionPlain")))
                for j in need(data, "jobs")]
    if system == "lever":
        try:
            data = json.loads(fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json"))
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            data = json.loads(fetch(f"https://api.eu.lever.co/v0/postings/{slug}?mode=json"))
        if not isinstance(data, list):
            raise ValueError("the answer is not a list - the API format changed")
        jobs = []
        for j in data:
            cat = j.get("categories") or {}
            lists = "\n".join(f"{x.get('text', '')}\n{plain(x.get('content', ''))}" for x in j.get("lists") or [])
            jobs.append(job(j.get("id"), j.get("text"), j.get("hostedUrl"),
                            "; ".join(cat.get("allLocations") or [cat.get("location") or ""])
                            + (f" ({j.get('workplaceType')})" if j.get("workplaceType") else ""), j.get("createdAt"),
                            plain("\n".join([j.get("descriptionPlain") or "", lists, j.get("additionalPlain") or ""]))))
        return jobs
    if system == "greenhouse":
        data = json.loads(fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"))
        return [job(j.get("id"), j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name", ""),
                    j.get("first_published") or j.get("updated_at"), plain(j.get("content")))
                for j in need(data, "jobs")]
    if system == "workable":
        data = json.loads(fetch(f"https://apply.workable.com/api/v1/widget/accounts/{slug}"))
        merged = {}
        for j in need(data, "jobs"):
            row = merged.setdefault(j.get("shortcode"), {"title": j.get("title"), "where": set(),
                                                          "published": j.get("published_on"), "remote": j.get("telecommuting")})
            for loc in j.get("locations") or [{"country": j.get("country"), "city": j.get("city")}]:
                row["where"].add(", ".join(x for x in (loc.get("city"), loc.get("country")) if x))
        return [job(code, r["title"], f"https://apply.workable.com/j/{code}",
                    "; ".join(sorted(w for w in r["where"] if w)) + (" (remote)" if r["remote"] else ""), r["published"])
                for code, r in merged.items()]
    if system == "recruitee":
        data = json.loads(fetch(f"https://{slug}.recruitee.com/api/offers/"))
        return [job(j.get("id"), j.get("title"), j.get("careers_url"),
                    (j.get("location") or "") + (" (remote)" if j.get("remote") else ""), j.get("published_at"),
                    plain((j.get("description") or "") + "\n" + (j.get("requirements") or "")))
                for j in need(data, "offers")]
    if system == "personio":
        root = ET.fromstring(fetch(f"https://{slug}.jobs.personio.de/xml"))
        if root.find(".//position") is None and "job" not in root.tag.lower():
            raise ValueError(f"not a Personio job feed (root element <{root.tag}>)")
        jobs = []
        for pos in root.iter("position"):
            text = "\n".join(f"{(d.findtext('name') or '').strip()}\n{plain(d.findtext('value') or '')}"
                             for d in pos.iter("jobDescription"))
            offices = [pos.findtext("office") or ""] + [o.text or "" for o in pos.findall("./additionalOffices/office")]
            jobs.append(job(pos.findtext("id"), pos.findtext("name"), f"https://{slug}.jobs.personio.de/job/{pos.findtext('id')}",
                            "; ".join(o for o in offices if o), pos.findtext("createdAt"), plain(text)))
        return jobs
    if system == "hibob":
        data = json.loads(fetch(f"https://{slug}.careers.hibob.com/api/job-ad", {"companyidentifier": slug}))
        return [job(j.get("id"), j.get("title"), f"https://{slug}.careers.hibob.com/jobs/{j.get('id')}",
                    ", ".join(x for x in (j.get("site"), j.get("country")) if x), j.get("publishedAt"),
                    plain("\n".join(j.get(k) or "" for k in ("description", "responsibilities", "requirements"))))
                for j in need(data, "jobAdDetails")]
    if system == "screenloop":
        posts = json_after(html.unescape(fetch(f"https://app.screenloop.com/careers/{slug}")), '"jobPosts":')
        return [job(p.get("id"), p.get("name"), f"https://app.screenloop.com/careers/{slug}/job_posts/{p.get('id')}",
                    (p.get("location") or {}).get("name", "")) for p in posts if isinstance(p, dict)]
    raise LookupError(f"system '{system}' is not read by the pulse")


def details(system, slug, job_id, url):
    """The posting text for systems whose list has none (one more request per shown job)."""
    if system == "workable":
        data = json.loads(fetch(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{job_id}"))
        where = "; ".join(sorted({", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
                                  for loc in data.get("locations") or []} - {""}))
        return plain("\n".join(data.get(k) or "" for k in ("description", "requirements", "benefits"))), where
    if system == "screenloop":
        return plain(json_after(html.unescape(fetch(url)), '"description":')), ""
    return "", ""


def read_board(board, titles, skip):
    jobs = board_jobs(board["system"], board["slug"])
    cards = []
    for item in jobs:
        title = flat(item["title"], 200)
        if not titles.search(title) or (skip and skip.search(title)):
            continue
        cards.append({"key": f"web:{board['name']}/{item['id']}", "title": title, "company": board["name"],
                      "url": item["url"] or "", "published": when(item["published"]), "where": flat(item["where"], 120),
                      "text": item["text"] or "", "source": f"{board['name']} ({board['system']})",
                      "fetch": [board["system"], board["slug"], item["id"]] if not item["text"] else None})
    return cards, len(jobs), []


# ---------------------------------------------------------------- history and state

def known(project, cards):
    """({key: (action, text)}, problems) from history.py match."""
    if not cards:
        return {}, []
    payload = json.dumps([{k: c[k] for k in ("key", "title", "company", "url")} for c in cards])   # ASCII: safe on any code page
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        run = subprocess.run([sys.executable, str(project / HISTORY), "match", "--project", str(project), "--file", "-"],
                             input=payload, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=120, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return {}, [f"history.py could not run: {flat(exc, 200)}"]
    answers, problems = {}, []
    for line in run.stdout.splitlines():
        if line.startswith("attention:"):
            problems.append("history.py: " + line.removeprefix("attention:").strip())
            continue
        parts = line.split(" | ", 2)
        if len(parts) >= 2 and parts[0] in ("skip", "retry", "applied", "rejected", "declined", "tracked", "seen",
                                            "reopened", "new"):
            answers[parts[1]] = (parts[0], parts[2] if len(parts) > 2 else "")
    if run.returncode not in (0, 1):
        answers = {}
    missing = sum(1 for c in cards if c["key"] not in answers)
    if run.returncode not in (0, 1) or missing:
        problems.append(f"history.py answered {len(cards) - missing} of {len(cards)} cards (exit {run.returncode})"
                        + (f": {flat(run.stderr, 200)}" if run.stderr.strip() else ""))
    return answers, problems


def load_state(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        shown = data.get("shown", {}) if isinstance(data, dict) else {}
        return {k: v for k, v in shown.items() if isinstance(k, str) and isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def save_state(path, shown):
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=KEEP_DAYS)
    shown = {k: v for k, v in shown.items() if (parse_time(v) or cutoff) > cutoff}
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".pulse-state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"shown": shown}, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", default=".")
    ap.add_argument("--hours", type=float, default=72)
    ap.add_argument("--cards", help="write the cards as JSON to this file")
    ap.add_argument("--all", action="store_true", help="also list known cards with history.py's answer")
    ap.add_argument("--no-state", action="store_true", help="read and write no state (checking by hand)")
    args = ap.parse_args()
    project = Path(args.project).resolve()
    candidate = project / "career" / "candidate.md"
    if not candidate.is_file() or not (project / HISTORY).is_file():
        print(f"error: {candidate} or {project / HISTORY} not found - run from the project root or pass --project",
              file=sys.stderr)
        sys.exit(2)

    feeds, skip, titles, boards, problems, notes = read_config(candidate)
    readable = [b for b in boards if b["slug"] and b["system"] in SYSTEMS] if titles else []
    for b in boards:
        if titles and b not in readable:
            notes.append(f"{b['name']}: {b['system'] or 'no system'} board - left to the full runs")
    cards, counts, jobs_total = [], [], 0
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
    feed_jobs = {pool.submit(read_feed, url, args.hours): url for url in feeds}
    board_futures = {pool.submit(read_board, b, titles, skip): b for b in readable}
    for future, url in feed_jobs.items():
        try:
            found, total, feed_notes = future.result()
        except Exception as exc:                          # one bad source never stops the pulse
            problems.append(f"feed {url}: {flat(exc, 160)}")
            continue
        problems += [f"feed {url}: {n}" for n in feed_notes]
        fresh = [c for c in found if not (skip and skip.search(c["title"]))]
        counts.append(f"{urllib.parse.urlsplit(url).netloc} {len(fresh)}/{total}")
        cards += fresh
    for future, b in board_futures.items():
        try:
            found, total, board_problems = future.result()
        except Exception as exc:
            problems.append(f"board {b['name']} ({b['system']} {b['slug']}): {flat(exc, 160)}")
            continue
        jobs_total += total
        problems += board_problems
        cards += found
    pool.shutdown(wait=False)

    unique = {}
    for c in cards:                                       # the same key from two feeds: keep one
        unique.setdefault(c["key"], c)
    cards = list(unique.values())
    answers, history_problems = known(project, cards)
    problems += history_problems

    state_path = project / STATE
    use_state = not args.no_state and state_path.parent.is_dir()
    shown = load_state(state_path) if use_state else {}
    now = dt.datetime.now(dt.timezone.utc)
    show, quiet = [], 0
    for c in cards:
        action, text = answers.get(c["key"], ("unchecked", ""))
        if action not in SHOW:
            continue
        mark = f"{c['key']}|{action}"
        last = parse_time(shown.get(mark))
        if action in QUIET and last and now - last < dt.timedelta(hours=REPEAT_HOURS):
            quiet += 1
            continue
        if action in QUIET:
            shown[mark] = now.isoformat(timespec="seconds")
        show.append({**c, "history": action, "history_note": text})
    failed = any(c["history"] == "unchecked" for c in show)
    wanted = [c for c in show if c.get("fetch") and not failed]
    if wanted:                                            # text for shown jobs only: known ones cost nothing
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as texts:
            futures = {texts.submit(details, *c["fetch"], c["url"]): c for c in wanted}
            for future, c in futures.items():
                try:
                    c["text"], where = future.result()
                    if where:
                        c["where"] = flat(where + (" (remote)" if c["where"].endswith("(remote)") else ""), 120)
                except Exception as exc:                  # the card still goes out, without text
                    problems.append(f"{c['source']}: no text for {c['key']}: {flat(exc, 120)}")
    for c in show:
        c.pop("fetch", None)

    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    print(f"pulse {stamp} | feeds: {', '.join(counts) or 'none'} | watch list: {len(readable)} boards, "
          f"{jobs_total} open jobs | cards {len(cards)} | to look at {len(show)}"
          + (f" | quiet repeats {quiet}" if quiet else ""))
    if failed:
        print("HISTORY FAILED: some cards could not be checked against the history - do not score or notify from this run")
    for c in sorted(show, key=lambda c: c["published"] or "", reverse=True):
        cells = [c["history"].upper(), c["key"], flat(c["title"], 120), flat(c["company"], 60) or "?",
                 c["published"] or "-", c["url"], flat(c["where"], 100) or "-"]
        cells += [flat(c["history_note"], 160)] if c["history_note"] else []
        print(" | ".join(cell.replace("|", "/") for cell in cells))
    if not show:
        print("NOTHING NEW")
    if args.all:
        for c in cards:
            action, text = answers.get(c["key"], ("unchecked", ""))
            if action not in SHOW:
                print(f"known: {action} | {c['key']} | {flat(c['title'], 80)} | {flat(text, 100)}")
    for note in notes:
        print("note: " + note)
    for problem in problems:
        print("attention: " + problem)
    if args.cards:
        Path(args.cards).write_text(json.dumps(show, ensure_ascii=False, indent=1), encoding="utf-8")
    if use_state and not failed:
        try:
            save_state(state_path, shown)
        except OSError as exc:
            print(f"attention: {state_path} could not be written: {flat(exc, 120)}")
    sys.stdout.flush()
    os._exit(0)                                           # do not wait for a source still dripping data


if __name__ == "__main__":
    main()
