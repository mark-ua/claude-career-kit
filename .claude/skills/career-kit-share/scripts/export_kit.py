#!/usr/bin/env python3
"""Package the career kit skills into a shareable zip or folder, without personal data.

The script is a safety net, not a guarantee: it catches the owner's known identifiers
(name, e-mail, phone, handles, profile URLs and domains, employers, schools, the names
of people reviewed with career-profile-review, and the "Export check terms" list in
career/candidate.md). It cannot recognise a personal fact that was paraphrased into an
"example" - that needs the read-through described in SKILL.md.

It fails closed. Nothing is written when:
  * a private term appears in a file's text or in a file/folder name - also when it is
    written with %20, an HTML entity or an escaped line break in a JSON string;
  * a file is not a known text type and is not listed in kit.json "binary_files";
  * a text file is not valid UTF-8 or holds NUL bytes (UTF-16), a .json file is not valid
    JSON, or a path is a symlink;
  * career/ is set up only halfway (candidate.md or master-resume.json missing or unreadable),
    or a line under "Export check terms" is not a list item and so cannot be used;
  * kit.json is incomplete, or the target folder's .gitignore cannot be read;
  * no private terms could be collected (unless --allow-empty-terms).

Usage (from the project root; use `py -3` instead of `python3` on Windows):
    python3 .claude/skills/career-kit-share/scripts/export_kit.py
        [--project ROOT] [--out PATH.zip] [--to-dir FOLDER]
        [--extra-term TEXT ...] [--allow TERM ...] [--allow-empty-terms]
        [--mark-reviewed] [--show-terms]

--to-dir writes the kit into a folder (for example a git checkout) instead of a zip.
The folder must be new, empty (a .git folder alone is fine) or hold a copy of the kit.
The kit's own skill folders (those in its kit.json) and root files are replaced, the
kit's rules are added to .gitignore, and everything else (.git, other skills, a career/
folder with someone's data) is left alone. Add --out for a zip too.

"Changed since the last read-through" compares with the last run that had
--mark-reviewed - pass it only after the listed files were read through.
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import unquote

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".yaml", ".yml", ".swift"}
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "__pycache__", ".venv", "node_modules"}
JUNK_SUFFIXES = {".pyc", ".bak", ".orig", ".tmp", ".swp"}
SKIP_DIR_SUFFIX = "-workspace"                    # skill-creator eval workspaces
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
ALNUM = r"[^\W_]"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HANDLE = re.compile(r"(?<![\w.@/])@([A-Za-z0-9_][A-Za-z0-9_.]{2,})")   # @name, not an e-mail
PHONE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
URLISH = re.compile(r"(https?://)?(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(/\S*)?", re.I)
URL_IN_TEXT = re.compile(r"(?<![\w/.@-])(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}"
                         r"(?:/[^\s<>()\[\]`\"'*|]*)?", re.I)       # a link standing on its own, not a path's tail
FILE_NAME = re.compile(r"\.(?:md|txt|json|jsonl|py|ya?ml|swift|pdf|docx?|png|jpe?g|csv|html?|ics|wav|zip|log)$", re.I)
PLATFORMS = {"linkedin.com", "github.com", "gitlab.com", "indeed.com", "djinni.co", "dou.ua",
             "behance.net", "dribbble.com", "medium.com", "t.me", "x.com", "twitter.com",
             "facebook.com", "instagram.com", "youtube.com", "stackoverflow.com", "upwork.com",
             "dev.to", "linktr.ee", "about.me", "calendly.com", "huggingface.co", "kaggle.com", "google.com"}
OWN_SUBDOMAINS = {"medium.com"}                   # <name>.medium.com is the writer's own site
CREDENTIALS = re.compile(r"(ph\.?d\.?|mba|pmp|cpa|cfa|msc|bsc|jr\.?|sr\.?|ii|iii|iv|esq\.?)", re.I)
HANDLE_FIRST = {"github.com", "gitlab.com", "behance.net", "dribbble.com", "medium.com", "t.me", "x.com",
                "twitter.com", "facebook.com", "instagram.com", "youtube.com",
                "dev.to", "linktr.ee", "about.me", "calendly.com"}               # <site>/<handle>/...
LEGAL = re.compile(r"(inc|llc|llp|lp|ltd|gmbh|corp|corporation|co|limited|s\.?a|ag|b\.?v|n\.?v|plc|ab|oy|oyj|aps|as"
                   r"|srl|sarl|sas|pty|pvt|pte|kft|zrt|uab|sia|o[uü]|d\.?o\.?o|kg|sl|spa|sro|bhd|kk"
                   r"|тов|ооо|тоо|ао|пао)\.?", re.I)          # the forms of check_resume.py's LEGAL_AFTER, and more
LEGAL_FIRST = re.compile(r"(llc|llp|ltd|inc|gmbh|plc|тов|тзов|ооо|тоо|фоп|прат|пат|зат|ат|пп|чп|ао|пао|ип)\.?", re.I)
QUOTES = " ,;:&«»\"“”„‟'‘’‚"                               # around a name, not part of it
LEGAL_WORDS = re.compile(r"(?<![^\W_])(?:sp\.?\s*z\.?\s*o\.?\s*o|s\.\s?r\.\s?o|s\.\s?[aà]\.?\s?r\.\s?l|s\.\s?p\.\s?a)"
                         r"(?![^\W_])\.?", re.I)                               # "Sp. z o.o.", "s.r.o."
CONFUSABLE = str.maketrans("аеорсухіјѕ", "aeopcyxijs")   # Cyrillic letters that look Latin
TERMS_HEADING = re.compile(r"^#{2,3}\s*(export[- ]check terms|private terms)\b.*$", re.I | re.M)
DEFAULT_ROOT_FILES = {"README.md": "career-kit-share/assets/README.md"}
GITIGNORE = """# Personal data - never commit or share
career/*
!career/.gitkeep
dist/

# Local tooling
.venv/
__pycache__/
*.pyc
.DS_Store
.claude/settings.local.json
"""


def fold(text):
    """Comparable form of a text: case, width and accents are folded, and invisible
    characters (zero-width space, soft hyphen) and Cyrillic look-alikes of Latin letters
    cannot hide a term."""
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    return "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf")).translate(CONFUSABLE)


def is_platform(domain):
    """linkedin.com, and its subdomains such as profile.indeed.com - not a personal domain
    (a writer's own <name>.medium.com is one)."""
    domain = domain.lower()
    return any(domain == p or (domain.endswith("." + p) and p not in OWN_SUBDOMAINS) for p in PLATFORMS)


def collapse(text):
    """Folded text with every whitespace run as one space, so line wraps cannot hide a term."""
    return re.sub(r"\s+", " ", fold(text))


def is_junk(rel):
    return any(part in JUNK_NAMES or part.endswith(SKIP_DIR_SUFFIX) or part.startswith(("~$", "._"))
               or part.endswith("~") for part in rel.parts) or rel.suffix.lower() in JUNK_SUFFIXES


# ---------------------------------------------------------------- private terms

def name_terms(name):
    """A person's name as written and without a suffix ("Jane Doe, PhD", "Jane Doe (she/her)"),
    plus the surname and longer middle parts. A first name alone is too common to check."""
    name = str(name or "").strip()
    parts = re.split(r"\s*[,(|/]", name)[0].split()
    while len(parts) > 1 and CREDENTIALS.fullmatch(parts[-1]):
        parts.pop()
    terms = {name, " ".join(parts)}
    if len(parts) > 1:
        terms.add(parts[-1])
        terms.update(p for p in parts[1:-1] if len(p) >= 4)
    return terms


def mail_terms(text):
    """E-mail addresses in a text, and what stands before the "@" when it is long enough to check."""
    terms = set()
    for mail in EMAIL.findall(text):
        terms.add(mail)
        if len(mail.split("@")[0]) >= 4:          # "me@..." alone would hit every text
            terms.add(mail.split("@")[0])
    return terms


def url_terms(url):
    """One profile link or personal page: the page without its ?query, a handle written with
    "@" (medium.com/@name), the handle alone where a platform puts it first or after /in/, and a
    personal domain - the site of every link that is not on a known platform, also when the link
    points to a page of it (there the path names a page, such as /cv, and is not a handle)."""
    terms = set()
    bare = re.sub(r"^(https?://)?(www\.)?", "", url.strip(), flags=re.I)
    bare = re.split(r"[?#]", bare)[0].strip("/.,;:")
    site, _, path = bare.partition("/")
    path = path.strip("/")
    if "." not in site:
        return terms
    platform = is_platform(site) or site.lower() in HANDLE_FIRST
    if not platform:
        terms.add(site)                                       # a personal domain: janedoe.dev
    if not path:
        return terms
    parts = path.split("/")
    terms.add(f"{site}/{path}")                               # linkedin.com/in/<slug>
    if platform and (len(parts) == 1 or parts[0] == "in"):
        terms.add("/" + path)                                 # t.me/<handle>, /in/<slug>
    elif site.lower() in HANDLE_FIRST:
        terms.add("/" + parts[0])                             # github.com/<handle>/<repository>
    for part in parts:
        if part.startswith("@") and len(part) > 3:
            terms.add(part)                                   # medium.com/@handle
    if platform and parts[0] == "in" and len(parts) > 1 and sum(c.isalnum() for c in parts[1]) >= 6:
        terms.add(parts[1])                                   # the LinkedIn handle without "/in/"
    return terms


def phone_forms(run, phones, tails):
    """One phone number as digits: the whole number, its last nine digits ("+44 20…" is
    "020…" at home), and into tails what is left when a country code of one to three digits is
    dropped from a short number ("+45 55 50 01 00" is "55 50 01 00")."""
    digits = re.sub(r"\D", "", run)
    if len(digits) < 7:
        return
    phones.add(digits)
    if len(digits) >= 10:
        phones.add(digits[-9:])
    if run.lstrip().startswith("+"):
        tails.update(digits[cut:] for cut in (1, 2, 3) if 7 <= len(digits) - cut <= 8)


def contact_terms(text, link, phones, tails):
    """E-mails, handles, personal pages and domains of one contact; phone digits go to phones."""
    both = f"{text} {link}"
    terms = mail_terms(both)
    terms.update("@" + h.rstrip(".") for h in HANDLE.findall(both))
    dial = link[4:] if link.startswith("tel:") else ""
    plain = "" if URLISH.fullmatch(text.strip()) else re.sub(r"@[\w.]+", " ", EMAIL.sub(" ", text))
    for run in PHONE.findall(f"{plain} {dial}"):  # "+1 415 555 0142 (Telegram @name)", "Phone: ..."
        phone_forms(run, phones, tails)
    for url in (text.strip(), link.strip()):
        if url.startswith(("mailto:", "tel:")) or EMAIL.fullmatch(url) or not URLISH.fullmatch(url):
            continue
        terms |= url_terms(url)
    return terms


def company_terms(name, unchecked=None):
    """"Acme Ltd", "Acme, Inc." and "Acme (via Globex)" are also checked as "Acme" and "Globex". A name
    that ends in a number keeps it ("Web 2.0 Ltd" is "Web 2.0", never "Web"); the name before the
    number is a term too when it has two or more words ("Contoso Bank 24"), and one word goes into
    `unchecked` instead ("Proseware 365"), to be named as not checked."""
    terms = {name.strip()}
    for inner in re.findall(r"\(\s*(?:via|through|for|formerly|ex)[\s:-]+([^()]+)\)", name, re.I):
        terms.add(inner)
    for part in re.split(r"[|;]|,(?!\d)|(?<!\d),|(?<!\d)/|/(?!\d)", re.sub(r"\([^)]*\)", " ", name)):  # "24/7", "1,5"
        words = LEGAL_WORDS.sub(" ", part).split()
        while words and (LEGAL.fullmatch(words[-1]) or not re.search(r"[^\W_]", words[-1])):
            words.pop()                                    # "Fabrikam GmbH & Co. KG"; "Web 2.0 Ltd" keeps its "2.0"
        while len(words) > 1 and LEGAL_FIRST.fullmatch(words[0]):     # "LLC Acme", the usual place in Cyrillic
            words.pop(0)
        terms.add(" ".join(words).strip(QUOTES))                      # "ТзОВ «Контосо»" is "Контосо"
        brand = list(words)
        while len(brand) > 1 and not re.search(r"[^\W\d_]", brand[-1]):     # "Contoso Bank 24", "Proseware 365"
            brand.pop()
        if 1 < len(brand) < len(words):
            terms.add(" ".join(brand).strip(QUOTES))                         # "Litware GmbH" of "Litware GmbH 2"
        while len(brand) > 1 and LEGAL.fullmatch(brand[-1]):                # and its brand "Litware"
            brand.pop()
        if len(brand) < len(words):
            if len(brand) > 1:
                terms.add(" ".join(brand).strip(QUOTES))
            elif unchecked is not None:
                unchecked.add(brand[0].strip(QUOTES))
    return terms


def entry_terms(entry):
    """One "Export check terms" line. Its bare parts are checked too - without (notes) and
    split at "," and ";" - so "Acme (NDA client)" and "Acme, Globex" also catch "Acme"."""
    entry = entry.split(" # ")[0].strip().strip("`").strip()
    plain = re.sub(r"\([^)]*\)", " ", entry)
    return {entry, plain, *(p for p in re.split(r";|,(?!\d)|(?<!\d),", plain)     # "7,300" stays one term
                            if not LEGAL.fullmatch(p.strip()))}


def section(text, title):
    """The body of the "## <title>" section of candidate.md, or "" when there is none."""
    found = re.search(rf"^## {title}\b(.*?)(?=^## |\Z)", text, re.S | re.M | re.I)
    return re.sub(r"<!--.*?-->", "", found.group(1), flags=re.S) if found else ""


def collect_terms(project, extra):
    """Return (terms, phones, tails, problems, skipped, unchecked). Terms are matched as text, phones
    by their digits anywhere, tails (short national forms) as one phone-like run of digits; skipped
    are terms too short to check; unchecked are employers' names before a number, not checked alone."""
    terms, phones, tails, problems, unchecked = set(extra), set(), set(), [], set()
    career = project / "career"
    master, cand = career / "master-resume.json", career / "candidate.md"
    if master.exists() != cand.exists():
        missing = cand if master.exists() else master
        problems.append(f"career/{missing.name} is missing - finish career-setup first, so that names, "
                        "contacts and confidential terms can all be checked")

    if master.exists():
        try:
            data = json.loads(master.read_text(encoding="utf-8-sig"))
        except (ValueError, UnicodeDecodeError) as exc:
            problems.append(f"career/master-resume.json cannot be read ({exc}) - fix it and rerun")
            data = {}
        data = data if isinstance(data, dict) else {}
        terms |= name_terms(data.get("name"))
        for c in data.get("contact") or []:
            if isinstance(c, dict):
                terms |= contact_terms(str(c.get("text") or ""), str(c.get("link") or ""), phones, tails)
        for job in data.get("experience") or []:
            if isinstance(job, dict):
                terms |= company_terms(str(job.get("company") or ""), unchecked)
        for ed in data.get("education") or []:
            if isinstance(ed, dict):
                terms.add(str(ed.get("school") or "").split(",")[0])

    if cand.exists():
        try:
            text = cand.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            problems.append("career/candidate.md is not UTF-8 - save it as UTF-8 and rerun")
            text = ""
        name = re.search(r"^\s*[-*]\s*Name:[ \t]*(\S.*)$", text, re.M)
        if name:
            terms |= name_terms(name.group(1))
        heading = TERMS_HEADING.search(text)
        if not heading:
            problems.append('career/candidate.md has no "## Export check terms" section - '
                            "add it (it may be empty) so confidential names are checked")
        else:
            level = len(heading.group(0)) - len(heading.group(0).lstrip("#"))
            body = text[heading.end():]
            nxt = re.search(rf"^#{{1,{level}}}\s", body, re.M)       # a deeper heading stays inside the section
            body = re.sub(r"<!--.*?-->", "", body[:nxt.start()] if nxt else body, flags=re.S)
            for line in body.splitlines():
                m = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)", line)
                if m:
                    terms |= entry_terms(m.group(1))
                elif line.strip() and not re.match(r"\s*(?:#{1,6}\s|[-*+]\s*$)", line):
                    problems.append('career/candidate.md, "Export check terms": this line is not a list item, so '
                                    f'it is not checked - write it as "- term": {line.strip()[:60]!r}')
        profiles = section(text, "Profiles")
        terms |= mail_terms(profiles)
        terms.update("@" + h.rstrip(".") for h in HANDLE.findall(profiles))
        for url in URL_IN_TEXT.findall(EMAIL.sub(" ", profiles)):
            if "/" not in url and not url.lower().startswith("http") and FILE_NAME.search(url):
                continue                          # "see changelog.md" names a file, not a personal domain
            terms |= url_terms(url)
        for title in ("Identity", "Applications"):                  # the address applications are sent from
            terms |= mail_terms(section(text, title))

    reviews = career / "reviews"                  # people helped with career-profile-review
    for folder in sorted(reviews.iterdir()) if reviews.is_dir() else []:
        if folder.is_dir() and not folder.name.startswith("."):
            slug = re.sub(r"^\d{4}-\d{2}-\d{2}[-_ ]*", "", folder.name)       # <date>_<first-last>
            parts = [p for p in re.split(r"[-_ ]", slug) if p and not p.isdigit()]   # "..._jane-doe-2"
            terms.add("-".join(parts))
            terms.update(p for p in parts[1:] if len(p) >= 4)

    terms = {t.strip().strip("`\"'").strip() for t in terms}
    skipped = sorted(t for t in terms if len(t) == 1 and t.isascii())
    terms = sorted(t for t in terms if len(t) >= 2 or (t and not t.isascii()))   # one CJK character is a name
    unchecked = sorted(u for u in unchecked if u and u.casefold() not in {t.casefold() for t in terms})
    return terms, sorted(phones), sorted(tails), problems, skipped, unchecked


def term_regex(term):
    """Tokens of the term in order, with any separators (or none) between them.

    "Acme Corp" also matches "AcmeCorp", "acme-corp" and "Acme\\nCorp". Short terms
    must stand alone as a word so that a 3-letter employer does not hit every text.
    """
    tokens = re.findall(ALNUM + "+", fold(term))
    if not tokens:
        return None
    body = r"[\W_]*".join(re.escape(t) for t in tokens)
    spaced = not any(ord(c) >= 0x2E80 for t in tokens for c in t)     # Chinese, Japanese: no spaces between words
    if spaced and sum(len(t) for t in tokens) < 8:
        body = f"(?<!{ALNUM}){body}(?!{ALNUM})"
    return re.compile(body)


# ---------------------------------------------------------------- files

def kit_files(skills_dir, kit):
    """Return (files to ship, junk not shipped, blocking problems)."""
    binary = {Path(p).as_posix() for p in kit.get("binary_files", [])}
    ship, junk, problems = [], [], []
    for skill in kit["skills"]:
        if not isinstance(skill, str) or not SKILL_NAME.fullmatch(skill):
            problems.append(f"kit.json: {skill!r} is not a skill folder name")
            continue
        root = skills_dir / skill
        if root.is_symlink() or not root.is_dir():
            problems.append(f"skill folder missing or a symlink: {skill}")
            continue
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(skills_dir)
            if is_junk(rel):
                if path.is_file():
                    junk.append(rel.as_posix())
                continue
            if path.is_symlink():
                problems.append(f"symlink (not allowed): {rel.as_posix()}")
            elif path.is_file():
                kind = ("text" if path.suffix.lower() in TEXT_SUFFIXES else
                        "binary" if rel.as_posix() in binary else None)
                if kind is None:
                    problems.append(f"unknown file type (not scanned, so not shipped): {rel.as_posix()}"
                                    ' - remove it, or list it in kit.json "binary_files" after checking it')
                else:
                    ship.append((path, Path(".claude/skills") / rel, kind))
    return ship, junk, problems


def json_strings(data):
    """Every key and text value of loaded JSON."""
    if isinstance(data, str):
        yield data
    elif isinstance(data, dict):
        for key, value in data.items():
            yield str(key)
            yield from json_strings(value)
    elif isinstance(data, list):
        for value in data:
            yield from json_strings(value)


def scan(files, terms, phones, allow, tails=()):
    allow = {fold(a) for a in allow}
    patterns = [(t, term_regex(t)) for t in terms if fold(t) not in allow]
    patterns = [(t, p) for t, p in patterns if p]
    hits, problems, seen = [], [], set()

    def check(where, text):
        # As written, and as a browser or a form would read it: "%20" and "&amp;" hide a term too.
        for flat in dict.fromkeys(collapse(t) for t in (text, unquote(text), html.unescape(text))):
            for term, pat in patterns:
                m = pat.search(flat)
                if m and (where, term) not in seen:
                    seen.add((where, term))
                    hits.append((where, term, flat[max(0, m.start() - 40):m.end() + 40]))
        if "phone" in allow or (where, "phone") in seen:
            return
        digits = re.sub(r"\D", "", text)
        runs = [re.sub(r"\D", "", run) for run in PHONE.findall(text)] if tails else []
        found = next((ph for ph in phones if ph in digits), None) or next(
            (t for t in tails for run in runs if run == t or (len(run) == len(t) + 1 and run.endswith(t))), None)
        if found:
            seen.add((where, "phone"))
            hits.append((where, "phone number", f"digits …{found[-4:]}"))

    for src, rel, kind in files:
        check(f"{rel.as_posix()} (file name)", rel.as_posix())
        if kind != "text":
            continue
        try:
            text = src.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            problems.append(f"not valid UTF-8 (cannot be scanned): {rel.as_posix()}")
            continue
        if "\x00" in text:                        # UTF-16 without a mark passes as UTF-8, letter by letter
            problems.append(f"not a text file in UTF-8 (it holds NUL bytes - saved as UTF-16?): {rel.as_posix()}")
            continue
        check(rel.as_posix(), text)
        if src.suffix.lower() == ".json":         # "\u0041cme" and "A\ncme Ltd" are plain text once loaded
            try:
                check(rel.as_posix(), "\n".join(json_strings(json.loads(text))))
            except ValueError:
                problems.append(f"not valid JSON (escaped text cannot be scanned): {rel.as_posix()}")
    return hits, problems


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def same_place(a, b):
    """True when a and b are the same folder - also on case-insensitive disks (macOS,
    Windows), where "~/documents/kit" and "~/Documents/kit" differ as text."""
    try:
        return a.resolve() == b.resolve() or os.path.samefile(a, b)
    except OSError:
        return False


def within(path, folder):
    """True when path is folder itself or anywhere below it."""
    return any(same_place(p, folder) for p in (path, *path.parents))


def check_target(target, project, skills_dir, kit):
    """Refuse a folder where writing the kit would destroy the source, someone's skills or files."""
    if within(project, target):
        return "--to-dir must not be the project itself or a folder that contains it"
    if within(target, project / "career") or within(target, skills_dir):
        return "--to-dir must not be inside career/ or .claude/skills/"
    if target.exists() and not target.is_dir():
        return f"{target} is a file, not a folder"
    managed = target / ".claude" / "skills"
    if managed.is_symlink() or managed.parent.is_symlink():
        return f"{managed} or its .claude folder is a symlink - not touching it"
    if within(managed, skills_dir):
        return f"{managed} is this project's own skills folder - not touching it"
    owned = [managed / s for s in sorted(kit_skills(managed) | {str(s) for s in kit["skills"]})]
    for path in [*owned, *(target / f for f in (*kit.get("root_files", DEFAULT_ROOT_FILES), ".gitignore"))]:
        if path.is_symlink():
            return f"{path} is a symlink - not touching it"
    ignore = target / ".gitignore"
    if ignore.is_file():
        try:
            if "\x00" in ignore.read_text(encoding="utf-8-sig"):
                raise ValueError("NUL bytes")
        except (OSError, ValueError) as exc:      # UnicodeDecodeError is a ValueError
            return (f"{ignore} cannot be read as UTF-8 text ({type(exc).__name__}) - save it as UTF-8 first, "
                    "so that the kit's rules can be added to it")
    if (managed / "career-kit-share" / "kit.json").is_file():
        return None                               # an earlier copy of the kit: update it
    if managed.exists():
        return f"{managed} exists but does not hold a career kit - not touching it"
    others = sorted(p.name for p in target.iterdir() if p.name not in (".git", ".DS_Store")) \
        if target.exists() else []
    if others:
        return (f"{target} is not empty and holds no copy of the kit ({', '.join(others[:5])}"
                f"{', …' if len(others) > 5 else ''}) - use a new or empty folder, or a clone of the kit")
    return None


def kit_skills(managed):
    """The skill folders that an existing copy of the kit owns, from its kit.json."""
    try:
        data = json.loads((managed / "career-kit-share" / "kit.json").read_text(encoding="utf-8-sig"))
        return {s for s in data.get("skills", []) if isinstance(s, str) and SKILL_NAME.fullmatch(s)}
    except (OSError, ValueError, AttributeError):
        return set()


def kit_root_files(managed):
    """The root files that an existing copy of the kit put into its folder, from its kit.json."""
    try:
        data = json.loads((managed / "career-kit-share" / "kit.json").read_text(encoding="utf-8-sig"))
        names = data.get("root_files", DEFAULT_ROOT_FILES)
        return {n for n in names if isinstance(n, str) and n and not Path(n).is_absolute() and ".." not in Path(n).parts}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def merge_gitignore(path):
    """Add the kit's rules to .gitignore and keep every line that is already there."""
    old = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    have = {line.strip() for line in old.splitlines()}
    missing = [line for line in GITIGNORE.splitlines()
               if line.strip() and not line.startswith("#") and line.strip() not in have]
    if not old.strip():
        path.write_text(GITIGNORE, encoding="utf-8")
    elif missing:
        path.write_text(old.rstrip("\n") + "\n\n# Career kit\n" + "\n".join(missing) + "\n", encoding="utf-8")


def write_dir(target, files, kit):
    """Replace the kit's own skill folders and root files. Return (removed files, other skills kept)."""
    managed = target / ".claude" / "skills"
    owned = kit_skills(managed) | set(kit["skills"])   # skills dropped from the kit disappear too
    shipped = {target / rel for _, rel, _ in files}
    removed = []
    for name in sorted(kit_root_files(managed) - set(kit.get("root_files", DEFAULT_ROOT_FILES))):
        old = target / name                            # a root file that the kit no longer has
        if old.is_file() and not old.is_symlink():
            old.unlink()
            removed.append(Path(name).as_posix())
    for name in sorted(owned):
        folder = managed / name
        if folder.is_dir():
            removed += [p.relative_to(target).as_posix() for p in sorted(folder.rglob("*"))
                        if p.is_file() and p not in shipped and not is_junk(p.relative_to(managed))]
            shutil.rmtree(folder)
    for src, rel, _ in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    (target / "career").mkdir(parents=True, exist_ok=True)
    (target / "career" / ".gitkeep").touch()
    merge_gitignore(target / ".gitignore")
    kept = sorted(p.name for p in managed.iterdir() if p.is_dir() and p.name not in owned)
    return removed, kept


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", default=".")
    ap.add_argument("--out", help="zip to write (default dist/career-kit_<date>.zip; "
                                  "with --to-dir a zip is written only when --out is given)")
    ap.add_argument("--to-dir", help="write the kit into this folder (for example a git checkout)")
    ap.add_argument("--extra-term", action="append", default=[],
                    help="additional private term for this run (repeatable)")
    ap.add_argument("--allow", action="append", default=[],
                    help='term to exclude from the check after the owner confirmed a false positive; '
                         '"phone" disables the phone-number check')
    ap.add_argument("--allow-empty-terms", action="store_true",
                    help="export even though no private terms exist (kit not set up yet)")
    ap.add_argument("--mark-reviewed", action="store_true",
                    help="record this export as read through: later runs list only what changes after it")
    ap.add_argument("--show-terms", action="store_true", help="print the private terms that were checked")
    args = ap.parse_args()

    project = Path(args.project).resolve()
    skills_dir = project / ".claude" / "skills"
    share_dir = skills_dir / "career-kit-share"
    if not (share_dir / "kit.json").exists():
        sys.exit(f"error: {share_dir / 'kit.json'} not found - run from the project root or pass --project")
    try:
        kit = json.loads((share_dir / "kit.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        sys.exit(f"error: {share_dir / 'kit.json'} cannot be read as UTF-8 JSON ({exc})")
    roots = kit.get("root_files", DEFAULT_ROOT_FILES) if isinstance(kit, dict) else None
    if (not isinstance(kit, dict) or not all(isinstance(kit.get(k), str) and kit[k].strip() for k in ("name", "version"))
            or not isinstance(kit.get("skills"), list) or not kit["skills"] or not isinstance(roots, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in roots.items())
            or not isinstance(kit.get("binary_files", []), list)):
        sys.exit(f"error: {share_dir / 'kit.json'} must be an object with \"name\", \"version\", a list \"skills\" "
                 "and, when given, an object \"root_files\" and a list \"binary_files\" - nothing was written")

    files, junk, problems = kit_files(skills_dir, kit)
    for dest, src in kit.get("root_files", DEFAULT_ROOT_FILES).items():
        path = skills_dir / src
        if path.is_symlink() or not path.is_file():
            problems.append(f"root file missing or a symlink: {src}")
        else:
            files.append((path, Path(dest), "text"))

    target = Path(args.to_dir).expanduser().resolve() if args.to_dir else None
    if target:
        problem = check_target(target, project, skills_dir, kit)
        if problem:
            problems.append(problem)

    terms, phones, tails, term_problems, skipped, unchecked = collect_terms(project, args.extra_term)
    problems += term_problems
    if not terms and not args.allow_empty_terms:
        problems.append("no private terms found (is career/ set up?) - the check would compare "
                        "against nothing; pass --allow-empty-terms only if the kit holds no personal data yet")

    hits, scan_problems = scan(files, terms, phones, args.allow, tails)
    problems += scan_problems

    print(f"private terms checked: {len(terms)} + {len(phones) + len(tails)} phone pattern(s)"
          + (":\n  " + "\n  ".join(terms) if args.show_terms else " (--show-terms lists them)"))
    if skipped:
        print("not checked, too short to tell from ordinary text (one character): " + ", ".join(skipped))
    if unchecked:
        print("not checked on its own, the employer's name goes on with a number (add it under "
              '"Export check terms" if it is used alone): ' + ", ".join(unchecked))
    if args.allow:
        print("excluded from the check by --allow: " + "; ".join(args.allow))
        allowed = {fold(a) for a in args.allow}
        numbers = (phones, tails) if "phone" in allowed else ([], [])
        for where, term, _ in scan(files, [t for t in terms if fold(t) in allowed], numbers[0], [], numbers[1])[0]:
            print(f"  allowed  {where}  [{term}]")
    if problems or hits:
        print(f"\nEXPORT BLOCKED - nothing was written ({len(hits)} leak hit(s), {len(problems)} problem(s)):\n")
        for where, term, excerpt in hits:
            print(f"  LEAK  {where}  [{term}]  …{excerpt}…")
        for p in problems:
            print(f"  STOP  {p}")
        print("\nReplace personal details with neutral examples (or move the fact into career/) and rerun.")
        sys.exit(1)

    out = None
    if args.out or not target:
        out = Path(args.out).expanduser() if args.out else project / "dist" / f"career-kit_{dt.date.today()}.zip"
        out.parent.mkdir(parents=True, exist_ok=True)
    manifest = {rel.as_posix(): sha256(src) for src, rel, _ in files}
    manifest_path = project / "dist" / "last-export.json"   # the last export that was read through
    previous = {}
    if manifest_path.exists():
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})
        except (ValueError, AttributeError):
            previous = {}

    if out:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for src, rel, _ in files:                 # flat layout: the unzipped folder IS the project
                z.write(src, rel.as_posix())
            z.writestr("career/.gitkeep", "")
            z.writestr(".gitignore", GITIGNORE)
    removed, kept = write_dir(target, files, kit) if target else ([], [])

    changed = sorted(p for p, h in manifest.items() if previous.get(p) != h)
    gone = sorted(set(previous) - set(manifest))
    print(f"kit: {kit['name']} v{kit['version']}")
    print(f"skills: {', '.join(kit['skills'])}")
    print(f"files shipped: {len(files)}  leak hits: 0")
    if junk:
        print(f"not shipped (junk): {', '.join(junk)}")
    unlisted = sorted(d.name for d in skills_dir.iterdir()
                      if d.is_dir() and (d / "SKILL.md").is_file() and d.name not in kit["skills"])
    if unlisted:
        print("skills in .claude/skills that are not in kit.json, not shipped: " + ", ".join(unlisted))
    if previous:
        print("changed since the last read-through (read these before sending): "
              + (", ".join(changed) if changed else "nothing"))
        if gone:
            print("no longer in the kit: " + ", ".join(gone))
    else:
        print("no read-through recorded yet: every file is new - read all of them before sending")
    if args.mark_reviewed:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(
            {"kit": kit["name"], "version": kit["version"], "date": str(dt.date.today()), "files": manifest},
            indent=2), encoding="utf-8")
        print("recorded as read through: the next run lists only what changes after this one")
    else:
        print("after the read-through, rerun with --mark-reviewed")
    if out:
        print(f"zip: {out}")
    if target:
        print(f"folder: {target}")
        if removed:
            print("removed from the folder (no longer in the kit): " + ", ".join(removed))
        if kept:
            print("other skills in the folder, left alone: " + ", ".join(kept))


if __name__ == "__main__":
    main()
