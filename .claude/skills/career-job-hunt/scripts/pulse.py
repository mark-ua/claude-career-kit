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
                    [--boards FILE] [--no-feeds]

Output: a summary line, then one line per card
    TAG | key | title | company | published | url | location or salary [| what history.py knows]
or the line "NOTHING NEW". TAG is NEW, RETRY (unread so far), REOPENED (closed before the
user applied, open again) or UNCHECKED (history.py gave no answer). When a card is
UNCHECKED the line "HISTORY FAILED" follows the summary: nothing may be scored or notified
from such a run. "attention:" lines name a feed or board that failed, how many of its rows could
not be read, or a part of candidate.md that could not be read; "note:" lines name boards left to
the full runs and say how many cards of a source with more than CARDS_SHOWN were left for the next
run. What strangers wrote is printed as cells of one line, without line breaks, control or
invisible characters.
--cards FILE writes the cards as JSON with the posting text when the source gives it
(RSS and Himalayas descriptions; Ashby, Lever, Greenhouse, Recruitee, Personio, HiBob,
Teamtailor, Comeet, Pinpoint, Workable, Screenloop and SmartRecruiters details; Breezy,
BambooHR and Rippling give none); a text that was cut ends with "[TEXT CUT]".
A Pulse feed may also be a Himalayas search (`https://himalayas.app/jobs/api/search?...`,
JSON, not RSS), a freehire search (`https://freehire.me/api/v1/jobs/search?...` or
`.../agent/jobs/search?...`, JSON) or a public Telegram channel's web preview
(`https://t.me/s/<channel>`): their jobs are kept only when the title matches the watch
list's title words.
--all also lists the known cards with history.py's answer; --no-state reads and writes no
state (for checking by hand). Feeds keep postings published within --hours (default 72);
boards list open jobs only, so their jobs have no date window.
--boards FILE reads the boards from a JSON file instead of the watch list - a list of
{"name", "system", "slug"} (the same fields as a watch-list line; an optional "company" is the
employer's name for the cards, otherwise they carry "name"), or {"title_words": [...],
"skip_words": [...], "boards": [...]} with its own title words (without them the watch list's
apply) and more words to skip (added to the Pulse entry's).
--no-feeds skips the RSS feeds. Together they check a longer list of company boards once a
day (for example the companies of a region), next to the hourly pulse.
Exit code 0 = ran (failed sources are "attention:" lines), 2 = candidate.md or history.py
missing, or candidate.md or the --boards file cannot be read.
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
import threading
import time
import unicodedata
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
BODY_LIMIT = 40_000_000  # bytes of one answer: a real board list is under 10 MB
TEXT_LIMIT = 15000
MARKUP_LIMIT = 2_000_000  # characters of one description that are looked at
CELL_LIMIT = 1000      # characters of a title, company or place in the cards file
KEY_LIMIT = 4000       # characters of a key or link
CARDS_SHOWN = 300      # cards of one source in one run; the others wait for the next one
REPEAT_HOURS = 24      # a RETRY / REOPENED card shown once is quiet for this long
KEEP_DAYS = 7          # state entries older than this are dropped
SHOW = ("new", "retry", "reopened", "unchecked")
QUIET = ("retry", "reopened")
HISTORY = Path(".claude/skills/career-apply/scripts/history.py")
STATE = Path("career/job-search/pulse-state.json")
SYSTEMS = ("ashby", "lever", "greenhouse", "workable", "recruitee", "personio", "hibob", "screenloop",
           "smartrecruiters", "teamtailor", "breezy", "comeet", "bamboohr", "rippling", "pinpoint")
SR_PAGES = 10          # SmartRecruiters: at most this many pages of 100 jobs per board
RP_PAGES = 10          # Rippling: at most this many more pages per board


def decode(body, charset=None):
    """The text of an answer: UTF-8 when it is valid UTF-8 (a BOM is dropped), otherwise the charset the
    answer declares (Content-Type, then the XML declaration), at worst UTF-8 with the bad bytes replaced."""
    declared = re.match(rb"""\s*<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._:-]+)""", body)
    for name in ("utf-8-sig", charset, declared and declared.group(1).decode("ascii")):
        try:
            if name:
                return body.decode(name)
        except (LookupError, UnicodeDecodeError):
            pass
    return body.decode("utf-8", errors="replace")


def fetch(url, headers=None):
    """The text of one answer, given up after DEADLINE (+ TIMEOUT for the read under way) whatever the host does.
    The request runs in a thread of its own: headers or chunk lines that drip, or a name lookup that hangs, hold
    that thread and not the pulse (main() ends with os._exit, which does not wait for it)."""
    done, box = threading.Event(), {}

    def get():
        try:
            box["text"] = download(url, headers)
        except BaseException as exc:                      # handed to the caller below
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=get, daemon=True).start()
    if not done.wait(DEADLINE + TIMEOUT):
        raise TimeoutError(f"slower than {DEADLINE} s")
    if "error" in box:
        raise box["error"]
    return box["text"]


def download(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "*/*", **(headers or {})})
    start, chunks, size = time.monotonic(), [], 0
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        while True:
            chunk = resp.read1(65536)                     # what has come: a host that drips its answer meets DEADLINE
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > BODY_LIMIT:
                raise ValueError(f"the answer is larger than {BODY_LIMIT // 1_000_000} MB and was not read - "
                                 "check the address")
            if time.monotonic() - start > DEADLINE:
                raise TimeoutError(f"slower than {DEADLINE} s")
        charset = resp.headers.get_content_charset()
    return decode(b"".join(chunks), charset)


def plain(markup, limit=TEXT_LIMIT):
    markup = markup or ""
    whole = len(markup) <= MARKUP_LIMIT
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", html.unescape(markup[:MARKUP_LIMIT]), flags=re.I)
    tags, end = r"<[!?][^<>]*>|</?[A-Za-z][^<>]*>", text.rfind("-->") + 3        # a lone '<' is text
    end = end if end > 2 else 0                           # after the last '-->' no comment is looked for: linear time
    text = html.unescape(re.sub(r"<!--.*?-->|" + tags, " ", text[:end], flags=re.S) + re.sub(tags, " ", text[end:]))
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\s+", lambda run: "\n" if "\n" in run.group(0) else run.group(0), text).strip()
    return text if whole and len(text) <= limit else text[:limit] + "\n[TEXT CUT]"


def cell(text):
    """Text from anywhere as a part of one printed line: line breaks and other white space are single spaces,
    control and format characters (escape, bidirectional marks, zero-width signs) are dropped."""
    text = str(text)
    if not text.isprintable():
        text = "".join(" " if c.isspace() else c for c in text
                       if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf"))
    return " ".join(text.split())


def say(line):
    """Print one line - the only way anything reaches the output."""
    print(cell(line))


def flat(text, limit=160):
    text = cell(str(text or "")[:100_000])
    return text if len(text) <= limit else text[:limit - 1] + "…"


def place(text, limit):
    """flat() for a place list: a closing mark such as ' (remote)' survives the cut."""
    text = flat(text, 10 ** 6)
    mark = re.search(r" \([^()]{1,40}\)$", text)
    if len(text) <= limit or not mark:
        return flat(text, limit)
    return flat(text[:mark.start()], limit - len(mark.group(0))) + mark.group(0)


def same_key(key):
    """A card key as history.py prints it (tracker.flat): no control or format characters, single spaces."""
    return " ".join("".join(c for c in str(key or "") if c.isspace() or unicodedata.category(c)[0] != "C").split())


def as_text(value):
    """The text of one field: a string or a number. A list, an object and true/false are no text ("")."""
    return str(value) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""


def must(value, limit=KEY_LIMIT):
    """An ID or a title as one clean line; without it the row cannot be read (ValueError)."""
    text = cell(as_text(value))
    if not text or len(text) > limit:
        raise ValueError("no ID or title")
    return text


def apart(title):
    """A title with a space for the zero-width signs that stand between two words ("Senior<U+200B>Chef"); cell()
    drops them, and "SeniorChef" holds no title word."""
    return as_text(title).replace("\u200b", " ").replace("\ufeff", " ")


def web_link(value):
    """The value when it is an http(s) address, otherwise ""."""
    text = cell(as_text(value)[:KEY_LIMIT + 1])
    return text if len(text) <= KEY_LIMIT and re.match(r"https?://[^\s/]", text, re.I) else ""


def one_cell(key):
    """The key or link without a bar that stands alone: " | " would cut history.py's answer and the printed line in
    two. Any other bar stays, as in the keys that are recorded already."""
    return re.sub(r"(?<!\S)\|(?!\S)", "/", key)


def tidy(card):
    """The card with every cell but the posting text as one clean line of bounded length. The key is the one that
    history.py answers with, that is printed and that goes into the cards file and the state."""
    key = one_cell(same_key(card["key"]))
    if len(key) > KEY_LIMIT:
        raise ValueError("the key is too long")
    return {**card, "key": key, "title": flat(as_text(card["title"]), CELL_LIMIT),
            "company": flat(as_text(card["company"]), CELL_LIMIT), "url": web_link(card["url"]),
            "published": flat(card["published"], 40), "where": place(card["where"], CELL_LIMIT),
            "source": cell(card["source"])}


def read_rows(rows, read, notes):
    """[read(row), ...] without the Nones. A row that cannot be read is skipped and counted in one note:
    one odd row never costs the whole source."""
    out, broken = [], 0
    for row in rows:
        try:
            found = read(row)
        except Exception:
            broken += 1
            continue
        if found is not None:
            out.append(found)
    if broken:
        notes.append(f"{broken} row(s) could not be read and were skipped (no ID, title or link, or an odd value) - "
                     "open the source by hand, its format may have changed")
    return out


def aware(stamp):
    return stamp.replace(tzinfo=dt.timezone.utc) if stamp.tzinfo is None else stamp


def parse_time(value):
    """An aware datetime from an RSS date, an ISO string or epoch seconds or milliseconds; None if unknown."""
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        text = str(value).strip()
        if isinstance(value, (int, float)) or re.fullmatch(r"[0-9]{10}|[0-9]{13}", text):
            number = float(value)
            number = number / 1000 if number > 1e11 else number               # 1e11: the year 5138 or, in ms, 1973
            return dt.datetime.fromtimestamp(number, dt.timezone.utc) if number > 1e8 else None   # 0 or 2026 is no date
        if re.match(r"\d{4}-\d{2}-\d{2}", text):
            text = text.replace("Z", "+00:00")
            text = re.sub(r"(\.\d{1,6})\d*", lambda m: m.group(1).ljust(7, "0"), text)   # 3.10 wants 3 or 6
            text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)                         # and +09:00, not +0900
            return aware(dt.datetime.fromisoformat(text))
        return aware(email.utils.parsedate_to_datetime(text))
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return None


def when(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        return value.strip()                              # a date without a time keeps its day in every time zone
    stamp = parse_time(value)
    if not stamp:
        return as_text(value)[:25]
    try:
        return stamp.astimezone().isoformat(timespec="minutes")
    except (OverflowError, OSError, ValueError):            # Windows: dates before 1970
        return stamp.isoformat(timespec="minutes")


# ---------------------------------------------------------------- candidate.md

FIELD = re.compile(r"\**[A-Z][\w ]{0,30}?\**\s*:(?!//)|Notify from score\b")   # "Skip titles with:", not "with:"


def bullet(lines, head):
    """The top-level bullet '- <head>' (bold allowed) and its indented sub-bullets.
    Blank lines inside the list are passed over; the list ends at the next line that is not
    indented (a top-level bullet, a heading, plain text). An indented line without a list
    sign is the wrapped rest of the line above, and is joined to it with a space - unless it
    starts a field of its own ("Skip titles with: ...", "Notify from score 80"), which keeps its
    own line. List signs are "-", "*", "+" and a number ("2." or "2)") that is 1, comes after a
    numbered item, holds a board row ("|") or comes after a line that ends with ".", ":" or ";"
    (also "**Pulse:**"); any other number is wrapped text ("... Support Line\n  2. Notify from
    score 80.")."""
    want = re.compile(rf"^[-*+]\s+\**\s*{re.escape(head)}\b", re.I)
    for i, line in enumerate(lines):
        if want.match(line):
            subs, numbered = [], False                    # numbered: a numbered item was read
            for sub in lines[i + 1:]:
                if not sub.strip():
                    continue
                if not sub[0].isspace():
                    break
                text = sub.strip()
                number = re.match(r"(\d{1,3})[.)]\s+", text)
                above = (subs[-1] if subs else line).rstrip().rstrip("*_")
                if number and not (numbered or number.group(1) == "1" or "|" in text
                                   or above.endswith((".", ":", ";"))):
                    number = None                         # wrapped text that starts with a number
                numbered = numbered or bool(number)
                item = re.match(r"[-*+]\s+", text) or number
                glue = "\n" if FIELD.match(text) else " "
                if item:
                    subs.append(text[item.end():])
                elif subs:
                    subs[-1] += glue + text               # a wrapped sub-bullet
                else:
                    line = line.rstrip() + glue + text    # the entry itself goes on
            return line, subs
    return None, []


# Short forms written with a dot that does not end a sentence ("Sr. Accountant"), English and a few others.
SHORT = (r"\b(?:sr|snr|jr|jnr|dr|st|prof|mgr|mngr|asst|assoc|eng|engr|dept|dir|exec|acct|coord|supv|dipl|ing|stv|"
         r"ст|мол|гол|зав|зам|пом|інж|инж|нач)")


SMALL_WORDS = {"of", "and", "or", "for", "in", "to", "the", "at", "with", "de", "der", "und", "et",
               "і", "й", "та", "и", "з", "із", "по"}       # written small inside a title: "Sr. Head of Design"
# Words that no title holds, so what follows a short form is a sentence: a small one inside it, or its first word. Only
# sure ones: a title taken for a sentence leaves "Sr", which hides every such job. So no "it" ("head of it"), no "do" and
# "we" (Portuguese and Polish titles), no "a", "my" or "not" ("not for profit manager").
PROSE = {"jobs", "roles", "vacancies", "is", "are", "was", "were", "been", "has", "have", "does", "did", "must",
         "should", "never", "every", "each", "this", "these", "those", "that", "they", "them", "you", "if", "when",
         "є", "не", "це", "ці", "всі", "усі", "теж", "також", "лише", "якщо", "коли", "щоб", "треба", "вони", "їх",
         "их", "это", "все", "тоже", "они", "если", "когда", "чтобы", "нужно", "надо"}
PROSE_FIRST = {"the", "we", "prefer", "notify", "usually", "everything", "nothing", "please", "решта", "інші",
               "вакансії", "остальное", "остальные", "вакансии", "перевіряй", "проверяй", "показуй", "показывай",
               "дивись", "смотри", "шукай", "ищи"} | PROSE
# These begin a title too: "Jobs Coordinator" - but "Jobs older than ten days ..." and "Jobs in Europe come first".
NAMES_A_JOB = {"jobs", "roles", "vacancies", "вакансії", "вакансии"}
SAID_OF_JOBS = {"come", "comes", "go", "goes", "stay", "stays", "first", "last", "than", "only", "out", "older", "newer",
                "above", "below", "under", "over", "without", "outside", "where", "which", "before", "after", "need", "needs",
                "can", "count", "posted", "always", "not", "старші", "старше", "старые", "тільки", "только",
                "без"} | PROSE                    # in small letters: "Jobs First Program Manager"
RIGHT_BEHIND = {"with", "from", "on", "за", "від", "от"}     # "Jobs from Contoso", but "Jobs Coordinator from home"
ORDERS = {"read", "show", "skip", "check", "ask", "see", "use", "keep", "leave", "look"}     # but "Use Case Manager"
OBJECTS = {"the", "a", "an", "all", "any", "it", "my", "your"}                               # "Read the feeds hourly"
VERB_END = ("ться", "тся", "ить", "ять", "ють", "уть", "ує", "ює", "ает", "яет", "ует", "ают", "яют", "уют")


def goes_on(before, after):
    """True when the dot between the two texts belongs to a short form and the word list goes on behind it. It ends
    there after all when nothing, another field ("Notify from score 80", "Key `web:...`") or a sentence follows: one
    with a word that no title holds ("Feeds are read hourly"), or more than eight words that are not written like a
    title. "Fashion designer in residence" is a title: taken for a sentence it would leave "Sr", which hides every such
    job."""
    after = after.strip()
    words = re.split(r"[,/.]", after)[0].split()
    small = [w for w in words[1:] if w.islower() and w not in SMALL_WORDS]
    first = words[0].lower() if len(words) > 1 else ""
    short = len(words) <= 4 or all(w[:1].isupper() for w in words if w not in SMALL_WORDS and w != "&")
    said = SAID_OF_JOBS & set(words[1:]) or RIGHT_BEHIND & set(words[1:2])
    if words and (words[0] == "IS" or first in NAMES_A_JOB and short and not said):
        first = ""                                # "Sr. IS Manager", "Sr. Jobs Coordinator", "sr. jobs coordinator"
    sentence = (first in PROSE_FIRST or first in ORDERS and bool(OBJECTS & set(words[1:]))
                or any(w in PROSE or w.endswith(VERB_END) for w in small) or len(words) > 8 and len(small) > 2)
    return bool(re.search(SHORT + "$", before, re.I) and after and not FIELD.match(after)
                and not re.match(r"Key\s+[`*]|[-–—(]", after) and not sentence)


def word_list(text, label):
    """The words after '<label>:' (also '**<label>**:') up to a full stop that ends a sentence (not the one in Vue.js
    or in "Sr. Accountant") or the line's end. The label may wrap onto the next line ("Skip titles\n  with:")."""
    label = r"\s+".join(map(re.escape, label.split()))
    found = re.search(rf"{label}\**\s*:\s*(.*)$", text or "", re.I | re.M)
    if not found:
        return []
    line = found.group(1)
    end = next((dot.start() for dot in re.finditer(r"\.(?=\s|$)", line)
                if not goes_on(line[max(0, dot.start() - 20):dot.start()], line[dot.end():dot.end() + 300])), len(line))
    return [w.strip(" *`") for w in re.split(r"[,/]", line[:end]) if w.strip(" *`")]


def fold(text):
    """Text to compare titles and the user's words in: NFKC (full-width and decomposed letters, no-break and thin
    spaces, the no-break hyphen), one clean line."""
    return cell(unicodedata.normalize("NFKC", cell(text))).replace("\u2010", "-")


def pattern(words):
    """Any of the words, each a whole word; empty words are left out. A word that starts or ends with a sign needs
    no word boundary on that side, so '.NET' also finds 'ASP.NET'. The dot of a short form may be missing in the
    title: 'Sr. Accountant' also finds 'Sr Accountant'."""
    words = [re.sub(rf"({SHORT})\.$", r"\1", fold(w), flags=re.I) for w in words]
    words = [w for w in words if w]
    if not words:
        return None
    return re.compile("|".join(("(?<!\\w)" if re.match(r"\w", w) else "")
                               + re.sub(rf"({SHORT})\\\.(?=\\ )", r"\1\\.?", re.escape(w), flags=re.I)
                               + ("(?!\\w)" if re.search(r"\w$", w) else "") for w in words), re.I)


def fits(words, title):
    """True when one of the words is in the title - as it is written or after fold(), which would glue a sign such as
    the one in 'Figma™' to its word."""
    return any(words.search(form) for form in (cell(title), fold(title)))


def read_config(candidate):
    text = re.sub(r"(?s)<!--.*?-->", "", candidate.read_text(encoding="utf-8-sig"))   # comments and examples
    lines = text.splitlines()
    problems, notes = [], []
    pulse, pulse_lines = bullet(lines, "Pulse")
    pulse = "\n".join([pulse] + pulse_lines) if pulse else None             # a sub-bullet ends its list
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
        problems.append("candidate.md: no board could be read from the Watch list (expected an indented "
                        "'- name | System `slug` | note')")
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
    parts = title.split(" в ", 50)                        # a real title has two or three: keeps the loop short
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
    startup = re.search(r"startup\.jobs/[^/?#]*?-(\d+)(?:[/?#]|$)", link)
    if startup:
        return f"startupjobs:{startup.group(1)}", ""
    return "", ""


def asked(url, name):
    """The values of one query parameter of a search address (repeated or comma-separated), case-folded."""
    values = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get(name, [])
    return {v.strip().casefold() for value in values for v in value.split(",") if v.strip()}


FREEHIRE_ATS = {"greenhouse": "https://job-boards.greenhouse.io/{0}/jobs/{1}", "lever": "https://jobs.lever.co/{0}/{1}",
                "ashby": "https://jobs.ashbyhq.com/{0}/{1}", "workable": "https://apply.workable.com/{0}/j/{1}",
                "smartrecruiters": "https://jobs.smartrecruiters.com/{0}/{1}", "teamtailor": "https://{0}/jobs/{1}"}


def freehire_card(j, limit, url):
    """One freehire row as a card, None when it is older than the window. Raises on a broken row."""
    stamp = parse_time(j.get("posted_at") or j.get("created_at"))
    if stamp and stamp < limit:
        return None
    source = as_text(j.get("source")).lower()
    ext = as_text(j.get("external_id"))
    found_url = re.search(r"https?://\S+", ext)
    if found_url:                                         # '<board>:<URL>' or a bare URL
        board, job_id = ext[:found_url.start()].rstrip(":"), found_url.group(0)
    else:
        board, _, job_id = ext.rpartition(":")
    slug = as_text(j.get("public_slug"))
    key, link = (f"freehire:{slug}" if slug else f"freehire:{source}:{ext}"), web_link(j.get("url"))
    found = re.search(r"himalayas\.app/companies/([^/?#]+)/jobs/([^/?#]+)", job_id)
    if found:
        key, link = f"himalayas:{found.group(1)}/{found.group(2)}", link or job_id
    elif source == "djinni" and job_id.isdigit():         # a Djinni page does not open by its ID alone (404)
        key = f"djinni:{job_id}"
    elif source == "dou" and job_id.isdigit():
        key = f"dou:{job_id}"
    elif source == "linkedin" and job_id.isdigit():
        key, link = f"linkedin:{job_id}", link or f"https://www.linkedin.com/jobs/view/{job_id}/"
    elif source == "startupjobs" and job_id.isdigit():
        key = f"startupjobs:{job_id}"
    elif source in FREEHIRE_ATS and board and job_id and not link:
        host = board if source != "teamtailor" or "." in board else f"{board}.teamtailor.com"
        link = FREEHIRE_ATS[source].format(host, job_id)
    if not link and slug:
        link = f"https://freehire.me/jobs/{slug}"
    if not (slug or ext) or not link:
        raise ValueError("no job ID and no link")
    company = j.get("company")
    company = company.get("name") if isinstance(company, dict) else company
    countries = [c for c in j.get("countries") or [] if isinstance(c, str)] if isinstance(j.get("countries"), list) else []
    mine = [c for c in countries if c.casefold() in asked(url, "countries")]       # the country the search asks for
    where = (", ".join(countries) if len(countries) <= 6     # long lists are freehire's guess, not the posting's
             else (f"{mine[0]} and " if mine else "") + f"{len(countries)} countries")
    where += f" ({j.get('work_mode')})" if j.get("work_mode") else ""
    reality = j.get("reality") if isinstance(j.get("reality"), dict) else {}
    try:
        reposts = int(reality.get("repost_count") or 0)
    except (TypeError, ValueError):
        reposts = 0
    flags = [str(reality.get("class") or "")] + (["fake freshness"] if reality.get("fake_freshness") is True else []) \
        + ([f"reposted {reposts}x"] if reposts > 1 else [])
    where = "; ".join(part for part in (where.strip(), ", ".join(f for f in flags if f)) if part)
    return tidy({"key": key, "title": must(apart(html.unescape(as_text(j.get("title"))))), "company": company,
                 "url": link, "published": when(stamp.isoformat()) if stamp else "", "where": where,
                 "text": plain(as_text(j.get("description"))), "source": url})


def read_freehire(url, hours):
    """A freehire search (JSON, https://freehire.me/api/v1/jobs/search or .../agent/jobs/search).
    Key freehire:<public_slug>, or the job's own board key when freehire took it from DOU, Djinni,
    LinkedIn, Himalayas or startup.jobs. The link goes to the employer's posting when the ATS id
    allows it, otherwise to the job's freehire page - never to the /api/v1/go/ redirect."""
    data = json.loads(fetch(url))
    rows = need(data, "data")
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    unread = []
    cards = read_rows(rows, lambda j: freehire_card(j, limit, url), unread)
    notes = [f"freehire dropped part of the query ({name}: {flat(json.dumps(meta[name]), 120)})"
             for name in ("ignored_params", "ignored_values") if meta.get(name)] + unread
    if not rows:
        notes.append("the search returned no jobs - normal for a narrow query, check the address if it repeats")
    return cards, len(rows), notes


TG_TITLE = ("Job title", "Title", "Position", "Vacancy", "Role", "Вакансія", "Вакансия", "Позиція", "Позиция", "Посада",
            "Должность")
TG_COMPANY = ("Company name", "Company", "Компанія", "Компания")


def tg_field(lines, names):
    """The value of the first 'Label: value' line with one of the labels; emoji or bullets may lead."""
    label = re.compile(rf"^[\W_]*(?:{'|'.join(re.escape(n) for n in names)})\s*:\s*", re.I)
    for line in lines:
        if label.match(line):
            return label.sub("", line, count=1).strip()
    return ""


def read_telegram(url, hours):
    """A public Telegram channel's web preview, https://t.me/s/<channel>: its newest ~20 posts.
    Key tg:<channel>/<post id>. Title and company from 'Title:' / 'Company:' lines when the
    post has them, else the first line; the link is the first one in the post that leaves
    Telegram (usually the posting - the run still checks it), else the post itself."""
    channel = re.search(r"t\.me/s/([A-Za-z0-9_]+)", url)
    if not channel:
        raise ValueError("not a channel preview address (https://t.me/s/<channel>)")
    page = fetch(url)
    blocks = re.split(r'(?=<div class="tgme_widget_message_wrap)', page)
    limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    notes, total = [], 0

    def read(block):
        nonlocal total
        post = re.search(r'data-post="([^"/]+)/(\d+)"', block)
        start = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>', block)
        body, closed, _ = block[start.end():].partition("</div>") if start else ("", "", "")
        if not post or not closed or "service_message" in block:   # photos only, pins and other service posts
            return None
        total += 1
        stamp = parse_time((re.search(r'<time datetime="([^"]+)"', block) or [None, None])[1])
        if stamp and stamp < limit:
            return None
        text = plain(body)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = tg_field(lines, TG_TITLE) or (re.sub(r"^[\W_]+", "", lines[0]) if lines else "")
        company = tg_field(lines, TG_COMPANY)
        links = [web_link(html.unescape(h)) for h in re.findall(r'href="(https?://[^"]+)"', body)
                 if not re.match(r"https?://(t\.me|telegram\.(me|org))/", h)]
        post_link = f"https://t.me/{post.group(1)}/{post.group(2)}"
        return tidy({"key": f"tg:{post.group(1).lower()}/{post.group(2)}", "title": flat(apart(title), 160),
                     "company": flat(company, 80), "url": next(filter(None, links), post_link),
                     "published": when(stamp.isoformat()) if stamp else "", "where": f"via {post_link}",
                     "text": text, "source": url})

    cards = read_rows(blocks, read, notes)
    if not total:
        notes.append("no posts found - the channel is private, empty or the page format changed")
    return cards, total, notes


def read_himalayas(url, hours):
    """A Himalayas search (JSON). Key himalayas:<companySlug>/<jobSlug>, the last parts of guid."""
    data = json.loads(fetch(url))
    rows = need(data, "jobs")
    limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    notes, searched = [], asked(url, "country")

    def read(j):
        stamp = parse_time(j.get("pubDate"))              # epoch seconds today
        if stamp and stamp < limit:
            return None
        link = web_link(j.get("guid")) or web_link(j.get("applicationLink"))
        found = re.search(r"himalayas\.app/companies/([^/?#]+)/jobs/([^/?#]+)", as_text(j.get("guid")) or link)
        if not (found or link):
            raise ValueError("no job ID and no link")
        countries = [c for c in j.get("locationRestrictions") or [] if isinstance(c, str) and c]
        mine = [c for c in countries if c.casefold() in searched]                   # the country the search asks for
        where = "worldwide" if not countries else (
            ", ".join(countries) if len(countries) <= 4 else
            (f"{mine[0]} and " if mine else "") + f"{len(countries)} countries")
        if j.get("minSalary") or j.get("maxSalary"):
            where += f"; {j.get('minSalary') or '?'}-{j.get('maxSalary') or '?'} {j.get('currency') or ''}"
            where += f" ({j['salaryPeriod']})" if j.get("salaryPeriod") else ""
        return tidy({"key": f"himalayas:{found.group(1)}/{found.group(2)}" if found else f"feed:{link}",
                     "title": must(apart(html.unescape(as_text(j.get("title"))))), "company": j.get("companyName"),
                     "url": link, "published": when(stamp.isoformat()) if stamp else "", "where": where,
                     "text": plain(as_text(j.get("description")) or as_text(j.get("excerpt"))), "source": url})

    cards = read_rows(rows, read, notes)
    if not rows:
        notes.append("the search returned no jobs - check the address")
    return cards, len(rows), notes


def read_feed(url, hours):
    if re.match(r"https://(www\.)?himalayas\.app/jobs/api/", url):
        return read_himalayas(url, hours)
    if re.match(r"https://(www\.)?freehire\.me/api/", url):
        return read_freehire(url, hours)
    if re.match(r"https://t\.me/s/", url):
        return read_telegram(url, hours)
    root = ET.fromstring(fetch(url))
    if root.tag.lower() != "rss" and root.find("channel") is None:
        raise ValueError(f"not an RSS feed (root element <{root.tag}>)")
    keyword = re.search(r"[?&]primary_keyword=([^&]+)", url)
    wanted = urllib.parse.unquote_plus(keyword.group(1)) if keyword else ""
    categories, unread, total, unlinked = set(), [], 0, 0
    limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)

    def read(item):
        nonlocal total, unlinked
        total += 1
        title = flat(apart(html.unescape(item.findtext("title") or "")), CELL_LIMIT)
        written = [(item.findtext(name) or "").strip() for name in ("link", "guid")]   # RSS 2.0: may be in guid only
        link = next(filter(None, map(web_link, written)), "")
        link = link.split("?")[0] if "jobs.dou.ua" in link else link
        published = item.findtext("pubDate") or ""
        for cat in item.findall("category"):
            categories.add((cat.text or "").strip())
        stamp = parse_time(published)
        if stamp and stamp < limit:
            return None
        if not any(written):                              # no address to read it at or to key it by
            unlinked += 1
            return None
        if not link:
            raise ValueError("the link is no http(s) address")
        key, slug = feed_key(link)
        company, extra = slug, ""
        if key.startswith("dou:"):
            title, company, extra = dou_title(title, slug)
        elif key.startswith("startupjobs:"):              # '<role> at <company>'; the text ends with the place
            parts = title.split(" at ", 50)               # pick the split whose company matches the link's slug
            if len(parts) > 1:
                tail = re.sub(r"-\d+$", "", urllib.parse.urlsplit(link).path.strip("/"))
                cut = next((i for i in range(1, len(parts)) if squash(tail).endswith(squash(" at ".join(parts[i:])))),
                           len(parts) - 1)
                title, company = " at ".join(parts[:cut]), " at ".join(parts[cut:])
            link = link.split("?")[0]
            summary = plain(item.findtext("description") or "").splitlines()
            extra = summary[-1] if len(summary) > 1 and len(summary[-1]) < 120 else ""
        return tidy({"key": key or f"feed:{link}", "title": title, "company": company, "url": link,
                     "published": when(published), "where": extra,
                     "text": plain(item.findtext("description") or ""), "source": url})

    cards = read_rows(root.iter("item"), read, unread)
    notes = ([f"{unlinked} item(s) without <link> or <guid> were left out"] if unlinked else []) + unread
    if total == 0:
        notes.append("the feed has no items - check the address")
    if wanted and categories and wanted not in categories:
        notes.append(f"the feed ignored primary_keyword={wanted} (items are in {flat(sorted(categories)[:3])})"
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
    """One open job; without an ID or a title it cannot be read: "None" would be one ID for all of them."""
    return {"id": must(job_id, 500), "title": must(apart(title)), "url": url, "where": where, "published": published,
            "text": text}


def board_jobs(system, slug, notes=None):
    """The board's open jobs: [{id, title, url, where, published, text}]; what the caller should know goes to notes."""
    notes = [] if notes is None else notes
    if system == "ashby":
        data = json.loads(fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
        return read_rows(need(data, "jobs"), lambda j: job(
            j.get("id"), j.get("title"), j.get("jobUrl"),
            "; ".join([j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []])
            + (" (remote)" if j.get("isRemote") else ""), j.get("publishedAt"),
            plain(j.get("descriptionPlain"))), notes)
    if system == "lever":
        try:
            data = json.loads(fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json"))
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            data = json.loads(fetch(f"https://api.eu.lever.co/v0/postings/{slug}?mode=json"))
        if not isinstance(data, list):
            raise ValueError("the answer is not a list - the API format changed")

        def posting(j):
            cat = j.get("categories") or {}
            lists = "\n".join(f"{x.get('text', '')}\n{plain(x.get('content', ''))}" for x in j.get("lists") or [])
            return job(j.get("id"), j.get("text"), j.get("hostedUrl"),
                       "; ".join(cat.get("allLocations") or [cat.get("location") or ""])
                       + (f" ({j.get('workplaceType')})" if j.get("workplaceType") else ""), j.get("createdAt"),
                       plain("\n".join([j.get("descriptionPlain") or "", lists, j.get("additionalPlain") or ""])))
        return read_rows(data, posting, notes)
    if system == "greenhouse":                            # no content=true: big boards are megabytes; text in details()
        data = json.loads(fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"))
        return read_rows(need(data, "jobs"), lambda j: job(
            j.get("id"), j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name", ""),
            j.get("first_published") or j.get("updated_at")), notes)
    if system == "workable":
        data = json.loads(fetch(f"https://apply.workable.com/api/v1/widget/accounts/{slug}"))
        merged = {}

        def merge(j):
            code, title = must(j.get("shortcode"), 500), must(apart(j.get("title")))
            places = [", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
                      for loc in j.get("locations") or [{"country": j.get("country"), "city": j.get("city")}]]
            merged.setdefault(code, {"title": title, "where": set(), "published": j.get("published_on"),
                                     "remote": j.get("telecommuting")})["where"].update(places)
        read_rows(need(data, "jobs"), merge, notes)
        return [job(code, r["title"], f"https://apply.workable.com/j/{code}",
                    "; ".join(sorted(w for w in r["where"] if w)) + (" (remote)" if r["remote"] else ""), r["published"])
                for code, r in merged.items()]
    if system == "recruitee":
        data = json.loads(fetch(f"https://{slug}.recruitee.com/api/offers/"))
        return read_rows(need(data, "offers"), lambda j: job(
            j.get("id"), j.get("title"), j.get("careers_url"),
            (j.get("location") or "") + (" (remote)" if j.get("remote") else ""), j.get("published_at"),
            plain((j.get("description") or "") + "\n" + (j.get("requirements") or ""))), notes)
    if system == "personio":
        root = ET.fromstring(fetch(f"https://{slug}.jobs.personio.de/xml"))
        if root.find(".//position") is None and "job" not in root.tag.lower():
            raise ValueError(f"not a Personio job feed (root element <{root.tag}>)")

        def position(pos):
            text = "\n".join(f"{(d.findtext('name') or '').strip()}\n{plain(d.findtext('value') or '')}"
                             for d in pos.iter("jobDescription"))
            offices = [pos.findtext("office") or ""] + [o.text or "" for o in pos.findall("./additionalOffices/office")]
            return job(pos.findtext("id"), pos.findtext("name"),
                       f"https://{slug}.jobs.personio.de/job/{pos.findtext('id')}",
                       "; ".join(o for o in offices if o), pos.findtext("createdAt"), plain(text))
        return read_rows(root.iter("position"), position, notes)
    if system == "hibob":
        data = json.loads(fetch(f"https://{slug}.careers.hibob.com/api/job-ad", {"companyidentifier": slug}))
        return read_rows(need(data, "jobAdDetails"), lambda j: job(
            j.get("id"), j.get("title"), f"https://{slug}.careers.hibob.com/jobs/{j.get('id')}",
            ", ".join(x for x in (j.get("site"), j.get("country")) if x), j.get("publishedAt"),
            plain("\n".join(j.get(k) or "" for k in ("description", "responsibilities", "requirements")))), notes)
    if system == "screenloop":
        posts = json_after(html.unescape(fetch(f"https://app.screenloop.com/careers/{slug}")), '"jobPosts":')
        return read_rows(posts, lambda p: job(
            p.get("id"), p.get("name"), f"https://app.screenloop.com/careers/{slug}/job_posts/{p.get('id')}",
            (p.get("location") or {}).get("name", "")), notes)
    if system == "smartrecruiters":
        # slug "<company>" or "<company>/<country code>": the code keeps one country's jobs of a big board
        company, _, country = slug.partition("/")
        only = f"&country={urllib.parse.quote(country.lower())}" if country else ""
        jobs = []

        def posting(j):
            loc = j.get("location") or {}
            where = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
            where += " (remote)" if loc.get("remote") else " (hybrid)" if loc.get("hybrid") else ""
            return job(j.get("id"), j.get("name"), f"https://jobs.smartrecruiters.com/{company}/{j.get('id')}",
                       where, j.get("releasedDate"))
        for page in range(SR_PAGES):
            data = json.loads(fetch(f"https://api.smartrecruiters.com/v1/companies/{company}/postings"
                                    f"?limit=100&offset={page * 100}{only}"))
            rows = need(data, "content")
            jobs += rows
            if not rows or len(jobs) >= (data.get("totalFound") or 0):
                break
        if len(jobs) >= SR_PAGES * 100:
            notes.append(f"only the first {SR_PAGES * 100} jobs were read")
        return read_rows(jobs, posting, notes)
    if system == "teamtailor":
        host = slug if "." in slug else f"{slug}.teamtailor.com"
        root = ET.fromstring(fetch(f"https://{host}/jobs.rss"))
        if root.find("channel") is None:
            raise ValueError(f"not a Teamtailor job feed (root element <{root.tag}>)")
        ns = {"tt": "https://teamtailor.com/locations"}

        def posting(item):
            link = item.findtext("link") or ""
            found = re.search(r"/jobs/(\d+)", link)
            places = [loc.findtext("tt:name", "", ns) for loc in item.findall("tt:locations/tt:location", ns)]
            remote = (item.findtext("remoteStatus") or "").strip()
            return job(found.group(1) if found else item.findtext("guid"), item.findtext("title"), link,
                       "; ".join(p for p in places if p)
                       + (f" (remote: {remote})" if remote and remote != "none" else ""),
                       item.findtext("pubDate"), plain(item.findtext("description")))
        return read_rows(root.iter("item"), posting, notes)
    if system == "breezy":                                # the list has no text; the run reads the page
        data = json.loads(fetch(f"https://{slug}.breezy.hr/json"))
        if not isinstance(data, list):
            raise ValueError("the answer is not a list - the API format changed")

        def posting(j):
            places = j.get("locations") or [j.get("location") or {}]
            where = "; ".join(", ".join(x for x in (p.get("city"), (p.get("country") or {}).get("name")) if x)
                              + (" (remote)" if p.get("is_remote") else "") for p in places if isinstance(p, dict))
            return job(j.get("id"), j.get("name"), j.get("url"), where, j.get("published_date"))
        return read_rows(data, posting, notes)
    if system == "comeet":                                # slug "<company>/<company uid>" as in comeet.com/jobs/...
        page = fetch(f"https://www.comeet.com/jobs/{slug}")
        found = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*\[", page)
        if not found:
            raise ValueError("COMPANY_POSITIONS_DATA = [...] not found - the page format changed")
        posts, _ = json.JSONDecoder().raw_decode(page, found.end() - 1)

        def posting(p):
            loc = p.get("location") or {}
            where = ", ".join(x for x in (loc.get("city"), loc.get("name")) if x)
            where += f" ({p.get('workplace_type')})" if p.get("workplace_type") else ""
            text = "\n".join(f"{d.get('name') or ''}\n{plain(d.get('value') or '')}"
                             for d in (p.get("custom_fields") or {}).get("details") or [] if isinstance(d, dict))
            return job(p.get("uid"), p.get("name"), p.get("url_active_page") or p.get("url_comeet_hosted_page"),
                       where, p.get("time_updated"), plain(text))
        return read_rows(posts, posting, notes)
    if system == "bamboohr":                              # the list has no text; the run reads the page
        data = json.loads(fetch(f"https://{slug}.bamboohr.com/careers/list", {"Accept": "application/json"}))

        def posting(j):
            loc, country = j.get("location") or {}, (j.get("atsLocation") or {}).get("country")
            where = ", ".join(x for x in (loc.get("city"), loc.get("state"), country) if x)
            return job(j.get("id"), j.get("jobOpeningName"), f"https://{slug}.bamboohr.com/careers/{j.get('id')}",
                       where + (" (remote)" if j.get("isRemote") else ""))
        return read_rows(need(data, "result"), posting, notes)
    if system == "rippling":                              # the list has no text; the run reads the page
        base = f"https://ats.rippling.com/api/v2/board/{slug}/jobs"
        data = json.loads(fetch(base))
        rows, pages = list(need(data, "items")), data.get("totalPages")
        pages = pages if isinstance(pages, int) else 1
        for page in range(1, min(pages, RP_PAGES) + 1) if pages > 1 else ():   # pages counted from 0 or 1:
            more = need(json.loads(fetch(f"{base}?page={page}")), "items")      # a page read twice is merged by id
            if not more:
                break
            rows += more
        seen = set()

        def item(j):
            job_id = must(j.get("id"), 500)
            if job_id in seen:
                return None
            places = [str(p if isinstance(p, str) else p.get("name") or ", ".join(    # a name, or a record of its parts
                          str(x) for x in (p.get("city"), p.get("state"), p.get("country")) if x))
                      for p in j.get("locations") or [] if isinstance(p, (str, dict))]
            row = job(job_id, j.get("name"), j.get("url"), "; ".join(p for p in places if p))
            seen.add(job_id)
            return row
        jobs = read_rows(rows, item, notes)
        if pages > RP_PAGES:
            notes.append(f"only the first {len(jobs)} jobs were read ({pages} pages)")
        return jobs
    if system == "pinpoint":                              # the text is in the list
        data = json.loads(fetch(f"https://{slug}.pinpointhq.com/postings.json"))

        def posting(j):
            loc = j.get("location") or {}
            name, city = str(loc.get("name") or ""), str(loc.get("city") or "")
            where = name if city.lower() in name.lower() else ", ".join(x for x in (city, name) if x)
            where += f" ({j.get('workplace_type')})" if j.get("workplace_type") else ""
            text = "\n".join(j.get(k) or "" for k in ("description", "key_responsibilities", "skills_knowledge_expertise",
                                                     "benefits"))
            return job(j.get("id"), j.get("title"), j.get("url"), where, None, plain(text))
        return read_rows(need(data, "data"), posting, notes)
    raise LookupError(f"system '{system}' is not read by the pulse")


def details(system, slug, job_id, url):
    """The posting text for systems whose list has none (one more request per shown job). Breezy, BambooHR
    and Rippling give it only on the job page: their cards go out without text and the run reads the page."""
    if system == "workable":
        data = json.loads(fetch(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{job_id}"))
        where = "; ".join(sorted({", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
                                  for loc in data.get("locations") or []} - {""}))
        return plain("\n".join(data.get(k) or "" for k in ("description", "requirements", "benefits"))), where
    if system == "screenloop":
        return plain(json_after(html.unescape(fetch(url)), '"description":')), ""
    if system == "greenhouse":
        data = json.loads(fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}"))
        return plain(data.get("content")), ""
    if system == "smartrecruiters":
        data = json.loads(fetch(f"https://api.smartrecruiters.com/v1/companies/{slug.partition('/')[0]}/postings/{job_id}"))
        sections = ((data.get("jobAd") or {}).get("sections") or {}).values()
        return plain("\n".join(f"{s.get('title') or ''}\n{s.get('text') or ''}" for s in sections if isinstance(s, dict))), ""
    return "", ""


def read_board(board, titles, skip):
    said = []
    jobs = board_jobs(board["system"], board["slug"], said)
    cards = []
    for item in jobs:
        title = flat(item["title"], 200)
        if not fits(titles, title) or (skip and fits(skip, title)):
            continue
        cards.append(tidy({"key": f"web:{board['name']}/{item['id']}", "title": title,
                           "company": board.get("company") or board["name"],
                           "url": item["url"], "published": when(item["published"]), "where": place(item["where"], 120),
                           "text": item["text"] or "", "source": f"{board['name']} ({board['system']})",
                           "fetch": [board["system"], board["slug"], item["id"]] if not item["text"] else None}))
    notes = [f"board {board['name']} ({board['system']} {board['slug']}): {note}" for note in said]
    return cards, len(jobs), notes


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
    found, problems = {}, []
    for line in run.stdout.split("\n"):                   # splitlines() would also cut at U+2028 and the like
        if line.startswith("attention:"):
            problems.append("history.py: " + line.removeprefix("attention:").strip())
            continue
        parts = line.split(" | ", 2)
        if len(parts) >= 2 and parts[0] in ("skip", "retry", "applied", "rejected", "declined", "tracked", "seen",
                                            "reopened", "new"):
            found[same_key(parts[1])] = (parts[0], cell(parts[2]) if len(parts) > 2 else "")
    answers = {c["key"]: found[same_key(c["key"])] for c in cards if same_key(c["key"]) in found}   # printed flat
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
    ap.add_argument("--boards", help="read the company boards from this JSON file instead of the watch list")
    ap.add_argument("--no-feeds", action="store_true", help="read no RSS feeds, only boards")
    args = ap.parse_args()
    project = Path(args.project).resolve()
    candidate = project / "career" / "candidate.md"
    if not candidate.is_file() or not (project / HISTORY).is_file():
        print(f"error: {candidate} or {project / HISTORY} not found - run from the project root or pass --project",
              file=sys.stderr)
        sys.exit(2)

    try:
        feeds, skip, titles, boards, problems, notes = read_config(candidate)
    except (OSError, UnicodeDecodeError) as exc:          # an editor saved it as ANSI or UTF-16
        print(f"error: {candidate} cannot be read as UTF-8 ({flat(exc, 160)}) - save it as UTF-8", file=sys.stderr)
        sys.exit(2)
    if args.no_feeds:
        feeds = []
        problems = [p for p in problems if "Pulse" not in p]
    label = "watch list"
    if args.boards:
        try:
            listed = json.loads(Path(args.boards).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            print(f"error: {args.boards}: {flat(exc, 200)}", file=sys.stderr)
            sys.exit(2)
        if isinstance(listed, dict):                      # {"title_words": [...], "skip_words": [...], "boards": [...]}
            for name in ("title_words", "skip_words"):
                if listed.get(name) is not None and not isinstance(listed[name], list):
                    print(f"error: {args.boards}: {name} must be a list of words", file=sys.stderr)
                    sys.exit(2)
            if listed.get("title_words"):                 # only empty words: the watch list's apply
                titles = pattern([str(w) for w in listed["title_words"]]) or titles
            extra = pattern([str(w) for w in listed.get("skip_words") or []])
            if extra:
                skip = re.compile("|".join(p.pattern for p in (skip, extra) if p), re.I)
            listed = listed.get("boards")
        if not isinstance(listed, list):
            print(f"error: {args.boards}: expected a list of boards or {{\"boards\": [...]}}", file=sys.stderr)
            sys.exit(2)
        named = [isinstance(b, dict) and bool(str(b.get("name") or "").strip()) for b in listed]
        boards = [{"name": str(b.get("name") or "").strip(), "system": str(b.get("system") or "").strip().lower(),
                   "slug": str(b.get("slug") or "").strip(), "company": str(b.get("company") or "").strip()}
                  for b, ok in zip(listed, named) if ok]
        problems = [p for p in problems if "Watch list" not in p] if titles else problems
        notes = [n for n in notes if "Watch list" not in n]
        nameless = [flat(json.dumps(b, ensure_ascii=False), 80) for b, ok in zip(listed, named) if not ok]
        if nameless:                                      # so that the user can add the name or drop the line
            notes.append(f"{len(nameless)} board(s) without a name were left out: " + ", ".join(nameless))
        label = f"boards ({Path(args.boards).name})"
    readable = [b for b in boards if b["slug"] and b["system"] in SYSTEMS] if titles else []
    if args.boards and not titles:
        problems.append(f"{label}: no title words (the file's title_words or the Watch list's 'Title words: ...') "
                        "- no board is read")
    skipped = [b for b in boards if titles and b not in readable]
    if args.boards and skipped:                           # a boards file is read only here: name them once
        notes.append(f"{len(skipped)} board(s) not read by this script (no slug or another system): "
                     + ", ".join(f"{b['name']} ({b['system'] or '?'})" for b in skipped))
    else:
        for b in skipped:                                 # a system the script reads: its slug is missing
            why = " without a slug in backticks" if b["system"] in SYSTEMS else ""
            notes.append(f"{b['name']}: {b['system'] or 'no system'} board{why} - left to the full runs")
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
        fresh = [c for c in found if not (skip and fits(skip, c["title"]))]
        if re.search(r"himalayas\.app/|freehire\.me/|t\.me/s/", url):   # mixed fields: keep fitting titles only
            if not titles:
                problems.append(f"feed {url}: no title words (Watch list 'Title words: ...') - its jobs are not kept")
            fresh = [c for c in fresh if titles and fits(titles, c["title"])]
        counts.append(f"{urllib.parse.urlsplit(url).netloc} {len(fresh)}/{total}")
        cards += fresh
    named_alike = {}                                      # {name: the boards of that name that were read}
    for future, b in board_futures.items():
        try:
            found, total, board_problems = future.result()
        except Exception as exc:
            problems.append(f"board {b['name']} ({b['system']} {b['slug']}): {flat(exc, 160)}")
            continue
        jobs_total += total
        problems += board_problems
        cards += found
        alike_boards = named_alike.setdefault(one_cell(same_key(b["name"])).casefold(), {})
        slug = b["slug"].partition("/")[0] if b["system"] == "smartrecruiters" else b["slug"]   # IDs of a company
        alike_boards.setdefault((b["system"], slug.casefold()), f"{b['name']} ({b['system']} {b['slug']})")
    pool.shutdown(wait=False)
    twins = ["; ".join(found.values()) for found in named_alike.values() if len(found) > 1]
    if twins:                                             # both keys are web:<name>/<job ID>
        problems.append(f"{label}: these boards share a name, so openings with the same ID count as one and the second "
                        f"is lost: {' | '.join(twins)}. Ask the user to rename all but one of them.")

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
    show, quiet, waiting, taken = [], 0, {}, {}
    for c in sorted(cards, key=lambda c: c["published"] or "~"):   # oldest first: the next to leave the feeds' window
        action, text = answers.get(c["key"], ("unchecked", ""))
        if action not in SHOW:
            continue
        mark = f"{c['key']}|{action}"
        last = parse_time(shown.get(mark))
        if action in QUIET and last and now - last < dt.timedelta(hours=REPEAT_HOURS):
            quiet += 1
            continue
        taken[c["source"]] = taken.get(c["source"], 0) + 1
        if taken[c["source"]] > CARDS_SHOWN:              # not marked as shown: it comes back
            waiting[c["source"]] = taken[c["source"]] - CARDS_SHOWN
            continue
        if action in QUIET:
            shown[mark] = now.isoformat(timespec="seconds")
        show.append({**c, "history": action, "history_note": text})
    place_of = {c["key"]: n for n, c in enumerate(cards)}
    show.sort(key=lambda c: place_of[c["key"]])           # the cards file keeps the order of the sources
    notes += [f"{source}: {count} more card(s) than the {CARDS_SHOWN} printed are left for the next run; they come "
              "once the printed ones are recorded in seen.json" for source, count in waiting.items()]
    failed = any(c["history"] == "unchecked" for c in show)
    wanted = [c for c in show if c.get("fetch") and not failed]
    if wanted:                                            # text for shown jobs only: known ones cost nothing
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as texts:
            futures = {texts.submit(details, *c["fetch"], c["url"]): c for c in wanted}
            for future, c in futures.items():
                try:
                    c["text"], where = future.result()
                    if where:
                        c["where"] = place(where + (" (remote)" if c["where"].endswith("(remote)") else ""), 120)
                except Exception as exc:                  # the card still goes out, without text
                    problems.append(f"{c['source']}: no text for {c['key']}: {flat(exc, 120)}")
    for c in show:
        c.pop("fetch", None)

    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    say(f"pulse {stamp} | feeds: {', '.join(counts) or 'none'} | {label}: {len(readable)} boards, "
        f"{jobs_total} open jobs | cards {len(cards)} | to look at {len(show)}"
        + (f" | quiet repeats {quiet}" if quiet else ""))
    if failed:
        say("HISTORY FAILED: some cards could not be checked against the history - "
            "do not score or notify from this run")
    for c in sorted(show, key=lambda c: c["published"] or "", reverse=True):
        cells = [c["history"].upper(), c["key"], flat(c["title"], 120), flat(c["company"], 60) or "?",
                 c["published"] or "-", c["url"] or "-", place(c["where"], 100) or "-"]
        cells += [flat(c["history_note"], 160)] if c["history_note"] else []
        say(" | ".join(one_cell(text) if text in (c["key"], c["url"]) else cell(text).replace("|", "/")
                       for text in cells))
    if not show:
        say("NOTHING NEW")
    if args.all:
        for c in cards:
            action, text = answers.get(c["key"], ("unchecked", ""))
            if action not in SHOW:
                say(" | ".join((f"known: {action}", c["key"], *(flat(part, limit).replace("|", "/")
                                                                for part, limit in ((c["title"], 80), (text, 100))))))
    for note in notes:
        say("note: " + note)
    for problem in problems:
        say("attention: " + problem)
    if args.cards:                                        # half an emoji from a source becomes '?', not a traceback
        try:
            Path(args.cards).parent.mkdir(parents=True, exist_ok=True)
            Path(args.cards).write_text(json.dumps(show, ensure_ascii=False, indent=1), encoding="utf-8", errors="replace")
        except OSError as exc:
            say(f"attention: {args.cards} could not be written: {flat(exc, 120)}")
    if use_state and not failed:
        try:
            save_state(state_path, shown)
        except OSError as exc:
            say(f"attention: {state_path} could not be written: {flat(exc, 120)}")
    sys.stdout.flush()
    os._exit(0)                                           # do not wait for a source still dripping data


if __name__ == "__main__":
    main()
