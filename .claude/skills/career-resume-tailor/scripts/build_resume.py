#!/usr/bin/env python3
"""Build an ATS-friendly resume (PDF, optionally DOCX) from a resume JSON file.

ATS rules baked in: single column, no tables / text boxes / images / icons, standard
section headings, embedded Unicode font, contact details in the body (not in a page
header), no hidden keywords in the file metadata.

Usage (run with the kit's venv interpreter):
    python build_resume.py resume.json out.pdf [--docx out.docx] [--page-size a4|letter]
                           [--font REGULAR.ttf BOLD.ttf]

JSON schema (unknown keys such as "note" are ignored; empty sections are skipped;
any list item may carry "include": false to keep it in the file but out of the output):
{
  "meta": {"target_role": "Product Designer",        # used in the PDF title only
           "company": "Acme",                         # informational
           "page_size": "a4",                         # "a4" (default) or "letter"
           "labels": {"summary": "Profil"}},          # optional heading overrides, see LABELS
  "name": "First Last",
  "headline": "Role | Strength | Core tools",
  "contact": [{"text": "City, Country (UTC+1)"}, {"text": "me@mail.com", "link": "mailto:me@mail.com"}],
                                                    # link: https://, mailto: or tel:; a bare address gets its scheme
  "summary": "3-4 lines.",
  "skills": [{"label": "Research", "items": "Interviews, Surveys, ..."}],
  "experience": [{"title": "", "company": "", "location": "", "dates": "Mar 2021 - Present",
                  "intro": "", "bullets": ["..."],
                  "original": {"title": "", "company": "", "dates": ""}}],   # translated resume only:
                                                    # the master's version, for check_resume --master
  "projects": [{"name": "", "dates": "", "description": "", "bullets": []}],
  "education": [{"degree": "", "school": "", "dates": ""}],   # degree or school required
  "certifications": [{"name": "", "issuer": "", "issued": "Apr 2025", "expires": "",
                      "credential_id": "", "url": "", "skills": []}],   # only name, issuer, year are printed
                                                    # (an "issued" marked "(unconfirmed)" prints the marker too)
  "languages": "English (C1), ..."
}
"""
import argparse
import contextlib
import errno
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import zipfile
import zlib
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

LABELS = {"summary": "Summary", "skills": "Skills", "experience": "Professional Experience",
          "projects": "Projects", "education": "Education", "certifications": "Certifications",
          "languages": "Languages"}

# (family, regular file, bold file) - looked up in FONT_DIRS in this order.
FONT_FILES = [
    ("Arial", "Arial.ttf", "Arial Bold.ttf"),
    ("Arial", "arial.ttf", "arialbd.ttf"),
    ("LiberationSans", "LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"),
    ("Arimo", "Arimo-Regular.ttf", "Arimo-Bold.ttf"),
    ("NotoSans", "NotoSans-Regular.ttf", "NotoSans-Bold.ttf"),
    ("DejaVuSans", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
]
TEXT_KEYS = ("text", "link", "label", "items", "title", "company", "location", "dates", "intro", "name",
             "description", "degree", "school", "issuer", "issued", "year")
INK = "#1a1a1a"
MUTED = "#444444"


def fail(message):
    sys.exit(f"error: {message}")


def font_dirs():
    home = Path.home()
    dirs = [Path(__file__).resolve().parent.parent / "assets" / "fonts",   # a font placed in the skill
            Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"), home / "Library/Fonts",
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/mnt/c/Windows/Fonts"),
            Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
            home / ".fonts", home / ".local/share/fonts"]
    return [d for d in dirs if d.is_dir()]


def find_fonts(explicit):
    """Return (family, regular path, bold path). Fails instead of using a built-in font:
    built-in Helvetica is not embedded and breaks bullets and non-Latin text in ATS parsers."""
    if explicit:
        regular, bold = (Path(p) for p in explicit)
        for p in (regular, bold):
            if not p.is_file():
                fail(f"font file not found: {p}")
        from reportlab.pdfbase.ttfonts import TTFont
        for p in (regular, bold):
            try:                                  # an .otf or a CFF .ttc (Noto Sans CJK) cannot be embedded
                TTFont("FontProbe", str(p))
            except Exception as exc:              # TTFError, or struct.error for a damaged file
                fail(f"{p} cannot be embedded ({exc}) - pass TrueType fonts (.ttf) with --font")
        return "ResumeFont", regular, bold
    dirs = font_dirs()
    for family, reg_name, bold_name in FONT_FILES:
        for d in dirs:
            reg = d / reg_name if (d / reg_name).is_file() else next(d.rglob(reg_name), None)
            bold = d / bold_name if (d / bold_name).is_file() else next(d.rglob(bold_name), None)
            if reg and bold:
                return family, reg, bold
    fail("no usable TrueType font found (looked for Arial, Liberation Sans, Arimo, Noto Sans, "
         "DejaVu Sans). Install one of them (Linux: the fonts-liberation or dejavu fonts package) "
         "or pass --font REGULAR.ttf BOLD.ttf")


def missing_glyphs(texts, font_path):
    """Characters the embedded font cannot draw (emoji, scripts it does not cover), and those beyond U+FFFF ("𠮷"): the
    font may have them, but reportlab writes them in a way that no parser reads."""
    from reportlab.pdfbase.ttfonts import TTFont
    covered = TTFont("GlyphProbe", str(font_path)).face.charToGlyph
    return sorted({c for t in texts for c in t if not c.isspace() and (ord(c) not in covered or ord(c) > 0xFFFF)})


# ---------------------------------------------------------------- input

def clean(value):
    """Drop control characters that break PDF/DOCX writers, and soft hyphens (a text copied from a web page has them): the
    PDF would print one as a real hyphen at the end of a line, and a parser would read half a word."""
    if isinstance(value, str):
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\xad]", "", value)
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    return value


MONTH = (r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
         r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\b\.?")
NOW = (r"(?i:(?:present|présent|current|now|today|date|ongoing|heute|aujourd'hui|actual\w*|настоящ\w*"
       r"|сейчас|теперішн\w*|дотепер|тепер|нині|сьогодні)\b|наст\.)")
DATE_DASH = re.compile(r"(?<=\S)[ \t\u00a0]*[\u2010-\u2015\u2212](?:[ \t\u00a0]*(?=\S)|[ \t\u00a0]*\Z)")   # in a date field
TEXT_DASH = re.compile(rf"((?<![/\w.])(?:19|20)\d{{2}}\b|\b{MONTH})[ \t\u00a0]*[\u2010-\u2015\u2212][ \t\u00a0]*"
                       rf"(?=(?:{MONTH}[ \t\u00a0]*)?(?:19|20)\d{{2}}\b(?![/\w])|{MONTH}|{NOW}[ \t\u00a0]*$)"
                       rf"|((?<![/\w.])(?:19|20)\d{{2}})[\u2010-\u2015\u2212](?=\d{{2}}\b(?![/.\d]))"
                       rf"|((?<![/\w.])(?:19|20)\d{{2}}\b)[ \t\u00a0]*[\u2010-\u2015\u2212][ \t\u00a0]*"
                       rf"(?=[^\W\d_]{{3,}}\.?[ \t\u00a0]+(?:19|20)\d{{2}}\b(?![/\w])"
                       rf"(?![ \t\u00a0]*[^\W\d_]))")   # in a sentence
DATE_KEYS = ("dates", "issued", "expires", "year")


def ascii_dates(value, key=""):
    """"Mar 2019 – Jun 2023" -> "Mar 2019 - Jun 2023": some ATS imports (Workday among them) split
    a date range only on the ASCII hyphen and drop a range joined by an en or em dash. In a date
    field every range is changed, in any language ("2019 – Present", "2016–17", "Juni 2016 –
    Februar 2021"), an open one too ("Mar 2021 –" is printed "Mar 2021 -"); in other text
    year-to-year, month-to-month, a year to a month and year in any language, "2016–17" and a
    closing "– Present", so "2020 — now it serves" and "example.com/2019–2020/" stay. Links are
    left alone; the JSON file itself is not changed, so the --master comparison still holds."""
    if isinstance(value, str):
        if key in ("link", "url"):
            return value
        if key in DATE_KEYS:
            return DATE_DASH.sub(lambda m: " -" if m.end() == len(value) else " - ", value)
        return TEXT_DASH.sub(lambda m: next(g for g in m.groups() if g) + " - ", value)
    if isinstance(value, list):
        return [ascii_dates(v, key) for v in value]
    if isinstance(value, dict):
        return {k: ascii_dates(v, k) for k, v in value.items()}
    return value


def validate(data):
    if not isinstance(data, dict):
        fail("the resume file must contain one JSON object")
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        fail('"name" is required and must be text')
    if data.get("meta") is None:
        data["meta"] = {}
    if not isinstance(data["meta"], dict):
        fail('"meta" must be an object')
    for key in ("headline", "summary", "languages"):
        if data.get(key) is None:
            data[key] = ""
        if not isinstance(data[key], str):
            fail(f'"{key}" must be text')
    required = {"contact": ("text",), "skills": ("label",), "experience": ("title",), "projects": ("name",),
                "education": ("degree", "school"), "certifications": ("name",)}   # degree is often not given
    for section, keys in required.items():
        if data.get(section) is None:
            data[section] = []
        if not isinstance(data[section], list):
            fail(f'"{section}" must be a list')
        for i, item in enumerate(data[section], 1):
            where = f'{section}[{i}]'
            if not isinstance(item, dict):
                fail(f"{where} must be an object")
            for k, v in item.items():                 # "dates": 2015 is meant as text
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    item[k] = str(v)
            if not any(isinstance(item.get(k), str) and item[k].strip() for k in keys):
                fail(f'{where} needs ' + " or ".join(f'"{k}"' for k in keys) + " (text)")
            for k in TEXT_KEYS:
                if item.get(k) is not None and not isinstance(item[k], str):
                    fail(f'{where}: "{k}" must be text')
            if "include" in item and not isinstance(item["include"], bool):
                fail(f'{where}: "include" must be true or false (not text)')
            if "bullets" in item:
                if item["bullets"] is None:
                    item["bullets"] = []
                if not isinstance(item["bullets"], list) or not all(isinstance(b, str) for b in item["bullets"]):
                    fail(f'{where}: "bullets" must be a list of texts')
                item["bullets"] = [b for b in item["bullets"] if b.strip()]
            if section == "contact" and (not (item.get("link") or "").strip() or not item.get("include", True)):
                item.pop("link", None)                # "" or a space is no link, and what is not printed is not checked
            elif section == "contact":
                item["link"] = whole_link(item["link"].strip()) or fail(
                    f'{where}: "link" must be a web address (https://...), an e-mail address or a telephone number '
                    f'(tel:...), not "{item["link"]}"')
            if section == "skills" and not isinstance(item.get("items"), str):
                fail(f'{where} needs "items" (one text with comma-separated skills)')
    labels = data["meta"].get("labels") or {}
    if not isinstance(labels, dict) or set(labels) - set(LABELS):
        fail(f'"meta.labels" may only contain: {", ".join(LABELS)}')
    if not all(isinstance(v, str) and v.strip() for v in labels.values()):
        fail('"meta.labels" values must be non-empty text')
    return data


def page_size_of(data, arg):
    size = str(arg or data["meta"].get("page_size") or "a4").strip().lower()
    if size not in ("a4", "letter"):
        fail(f'page size must be "a4" or "letter", got "{size}"')
    return size


def included(items):
    return [i for i in items if i.get("include", True)]


def join_meta(*parts):
    return "  |  ".join(p for p in parts if p)


def cert_line(c):
    year = str(c.get("year") or "")
    if not year:
        issued = str(c.get("issued") or "")
        found = re.search(r"\b(19|20)\d{2}\b", issued)
        year = found.group(0) if found else ""
        if year and re.search(r"\(\s*unconfirmed\s*\)", issued, re.I):
            year += " (unconfirmed)"              # an inferred date keeps its marker: the checker refuses it
    tail = ", ".join(p for p in (c.get("issuer"), year) if p)
    return f'{c["name"]}, {tail}' if tail else c["name"]     # no dash: "Award 2017 – 2017" reads as a range


def whole_link(link):
    """A link target with its scheme, or "" when it is none that belongs on a resume. Without "https://" a PDF viewer
    takes "linkedin.com/in/jane" for a file next to the resume, and the recruiter's click opens nothing."""
    link = re.sub(r"(?i)^(mailto|tel):\s+", r"\1:", link)
    if re.match(r"(?i)https?://[^\s/]|mailto:[^\s@]+@|tel:\(?[+\d]", link):
        return link
    if re.match(r"(?i)(?:tg|skype|whatsapp|viber|signal|sms|callto|facetime|xmpp|matrix):[^\s:]", link):
        return link                               # opens the program of that name
    if re.fullmatch(r"[^\s@/:]+@[\w-]+(?:\.[\w-]+)+", link):
        return "mailto:" + link
    if re.fullmatch(r"\+?\(?\d[\d\s().-]{5,}\d", link):
        return "tel:" + link
    if re.fullmatch(r"[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}(?::\d+)?(?:[/?#].*)?", link):
        return "https://" + link
    return ""


def ascii_link(link):
    """A link target in 7-bit ASCII, as the PDF format wants it: "https://linkedin.com/in/rené-roe" becomes
    "https://linkedin.com/in/ren%C3%A9-roe". Written as it is, an accented letter is stored as a Latin-1 byte
    that pdfplumber misreads (the checker then cannot read the file, or reads the target as garbage)."""
    return re.sub(r"[^\x21-\x7e]+", lambda m: quote(m.group(0)), link)


def contact_lines(contact):
    """One line for up to 3 items, otherwise two balanced lines."""
    if len(contact) <= 3:
        return [contact] if contact else []
    cut = len(contact) // 2
    return [contact[:cut], contact[cut:]]


def sections(data):
    """The resume body as [(heading, [group, ...])]; a group is a list of blocks kept together.

    Block kinds: ("job", text) bold line, ("meta", text) muted line, ("body", text),
    ("labeled", label, text), ("bullets", [text, ...]). Both renderers walk this one structure.
    """
    labels = {**LABELS, **(data["meta"].get("labels") or {})}
    out = []

    def add(key, groups):
        groups = [g for g in groups if g]
        if groups:
            out.append((labels[key], groups))

    add("summary", [[("body", data["summary"])]] if data["summary"] else [])
    add("skills", [[("labeled", g["label"], g["items"]) for g in included(data["skills"])]])
    jobs = []
    for job in included(data["experience"]):
        group = [("job", job["title"])]
        meta = join_meta(job.get("company"), job.get("location"), job.get("dates"))
        if meta:
            group.append(("meta", meta))
        if job.get("intro"):
            group.append(("body", job["intro"]))
        if job.get("bullets"):
            group.append(("bullets", job["bullets"]))
        jobs.append(group)
    add("experience", jobs)
    projects = []
    for pr in included(data["projects"]):
        group = [("job", pr["name"])]
        if pr.get("dates"):
            group.append(("meta", pr["dates"]))
        if pr.get("description"):
            group.append(("body", pr["description"]))
        if pr.get("bullets"):
            group.append(("bullets", pr["bullets"]))
        projects.append(group)
    add("projects", projects)
    schools = []
    for ed in included(data["education"]):
        degree = str(ed.get("degree") or "").strip()
        group = [("job", degree or ed["school"])]          # no degree given: the school is the line
        meta = join_meta(ed.get("school") if degree else "", ed.get("dates"))
        if meta:
            group.append(("meta", meta))
        schools.append(group)
    add("education", schools)
    certs = [cert_line(c) for c in included(data["certifications"])]
    add("certifications", [[("bullets", certs)]] if certs else [])
    add("languages", [[("body", data["languages"])]] if data["languages"] else [])
    return out


def document_title(data):
    """The title of the file, which a PDF viewer shows above the page."""
    role = str(data["meta"].get("target_role") or "").strip()
    return f'{data["name"]} - Resume' + (f" - {role}" if role else "")


MARK = "r1"                                       # a new number when the same resume.json is printed in another way


def document_mark(data):
    """A short code for all that a resume says: its texts in their order, its links and its title. The builder writes it
    into the properties of the PDF, and the check compares it with resume.json as it is now: what cannot be told from the
    page, such as a link that stood on another word, is seen too."""
    links = [[c["text"], ascii_link(c.get("link") or "")] for c in included(data["contact"])]
    said = json.dumps([document_title(data), printed_texts(data), links], ensure_ascii=False)
    return f'{MARK}-{hashlib.sha256(said.encode("utf-8", "surrogatepass")).hexdigest()[:12]}'


def printed_texts(data):
    """Every text the PDF prints, with the colon after a label, the bullet sign included (some CJK fonts have none)."""
    out = [data["name"], data["headline"], *(c["text"] for c in included(data["contact"]))]
    for heading, groups in sections(data):
        out.append(heading.upper())
        for block in (b for group in groups for b in group):
            texts = (f"{block[1]}:", block[2]) if block[0] == "labeled" else block[1:]
            for part in texts:
                out += part if isinstance(part, list) else [part]
            if block[0] == "bullets":
                out.append("•")
    return out


# ---------------------------------------------------------------- the old file under the same name

NO_CODE = "0" * 12
PDF_CODE = re.compile(rb"/Producer\s*\(ReportLab[^\r\n]{0,200}? ([0-9a-f]{12})\)")


def pdf_code(data):
    """(where the code of a PDF stands in it, the code that its bytes have, those twelve left out); None when it has no place for one."""
    place = PDF_CODE.search(data)
    return place and (place.span(1), hashlib.sha256(data[:place.start(1)] + data[place.end(1):]).hexdigest()[:12].encode())


def docx_code(file):
    """The code that the parts of a DOCX have, the place in its properties left out where it stands."""
    code = hashlib.sha256()
    with zipfile.ZipFile(file) as z:
        for part in sorted(z.infolist(), key=lambda part: part.filename):
            data = z.read(part)
            if part.is_dir() and not data or re.search(r"(?:^|/)\._|^__MACOSX/", part.filename):       # "word/", and what macOS adds
                continue
            if part.filename == "docProps/core.xml":
                data = re.sub(rb"(?<=<dc:identifier>)[^<]*", b"", data)
            code.update(f"{part.filename}\n{len(data)}\n".encode("utf-8", "surrogatepass") + data)
    return code.hexdigest()[:12]


def write_pdf(data, out_path):
    """Write a PDF, with its code where the builder left the place for it (NO_CODE)."""
    if pdf_code(data):
        (start, end), code = pdf_code(data)
        data = data[:start] + code + data[end:]
    if hasattr(out_path, "write"):
        out_path.write(data)
    else:
        Path(out_path).write_bytes(data)


def write_docx(doc, out_path):
    """Save a DOCX with its code in its properties."""
    draft = io.BytesIO()
    doc.core_properties.identifier = MARK
    doc.save(draft)
    doc.core_properties.identifier = f"{MARK} {docx_code(draft)}"
    doc.save(out_path if hasattr(out_path, "write") else str(out_path))


def state_of(file):
    """What a PDF or DOCX (its path, or its bytes) is to the kit. "built": every byte is as a builder of the kit wrote it, for the code
    in it says so (or there is none: an empty file has nothing to lose). "changed": its code no longer fits, or another program has
    left traces of its own. "unknown": nothing tells, for a file of a version before 2.19, of a script or of another program has no
    code. "damaged": a DOCX that was cut short or lost a part."""
    data = file if isinstance(file, bytes) else Path(file).read_bytes()
    if not data:
        return "built"
    if not data.startswith(b"PK"):
        found = pdf_code(data)
        if found:
            (start, end), code = found
            return "built" if data[start:end] == code else "changed"
        return "unknown" if b"%PDF" in data[:1024] else "changed"            # an empty line can stand in front of it
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.testzip() is not None:
                return "damaged"
            core = z.read("docProps/core.xml").decode("utf-8", "replace")
        code = re.search(r"<dc:identifier>r\d+ ([0-9a-f]{12})<", core)
        if code:
            return "built" if docx_code(io.BytesIO(data)) == code[1] else "changed"
        # Word changes one of the two dates, Pages and TextEdit drop some of this; python-docx leaves all of it as it is in its template.
        dates = re.findall(r"<dcterms:(?:created|modified)\b[^>]*>([^<]*)<", core)
        return "unknown" if len(dates) == 2 and dates[0] == dates[1] and "<cp:revision>" in core else "changed"
    except (zipfile.BadZipFile, zlib.error):
        return "damaged"
    except Exception:                             # Google Docs writes no properties; a part can be packed in a way of its own
        return "changed"


def as_reportlab_wrote_it(data):
    """Whether no other program has saved a PDF since ReportLab wrote it: none writes that line in front, and one that adds something to the
    file writes a second end."""
    return data.startswith(b"%PDF") and b"ReportLab Generated PDF document" in data[:200] and data.count(b"%%EOF") == 1


def has_notes(path):
    """Whether a PDF has comments or typed texts on its pages, which may be somebody's corrections."""
    try:
        from check_resume import added_notes
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        len(reader.pages)
    except Exception:                             # no pypdf, or a PDF that nobody can open
        return False
    try:
        return bool(added_notes(reader))
    except Exception:                             # there is something that cannot be read
        return True


def patiently(act):
    """Write, rename or delete a file. On Windows a virus scanner can hold it for a moment."""
    for _ in range(5 if os.name == "nt" else 0):
        try:
            return act()
        except PermissionError:
            time.sleep(0.2)
    return act()


def refused(path, exc):
    folder = Path(path).resolve().parent
    if exc.errno == errno.EROFS or isinstance(exc, PermissionError) and folder.is_dir() and not os.access(folder, os.W_OK):
        return f"cannot write {path} ({exc.strerror}) - its folder takes no new files: give another one"
    if exc.errno == errno.ENOSPC:
        return f"cannot write {path} ({exc.strerror}) - make some space on the disk and run again"
    return f"cannot write {path} ({exc.strerror}) - if it is open in Word or a PDF reader, close it and run again"


class SavedMeanwhile(Exception):
    """Another program has saved a file under this name since the script looked, or written into the one that it was writing."""


def check_places(pdf, docx, source):
    """Stop before either file changes when one of them cannot be written: afterwards the two have to match. A DOCX in which somebody
    has worked stops the build too: its corrections belong into the JSON first."""
    if not str(pdf).strip():
        fail("the new PDF needs a name")
    if docx and str(Path(pdf).resolve()).casefold() == str(Path(docx).resolve()).casefold():
        fail("the PDF and the DOCX need two names")
    for path in filter(None, (pdf, docx)):
        if not os.path.exists(path):
            continue
        if not os.path.isfile(path):
            fail(f"{path} is a folder or no plain file - give the new file a name of its own")
        try:
            with open(path, "ab"):                # Word and PDF readers lock the files they show (Windows)
                pass
            changed = path == docx and state_of(path) == "changed"
        except OSError as exc:
            fail(refused(path, exc))
        if changed:
            fail(f"{path} was changed or saved in another program after the build and may hold corrections - it is not written over. "
                 f"Bring {source} in line with it and build the PDF only, or give the new DOCX another name")


def write_over(path, data):
    """Write the new content into the old file itself when every byte of that is as a builder of the kit wrote it: its rights, its
    tags and a link that shares it from a cloud folder stay. False for any other file; that one is not touched. What another program
    writes into it between the last look and the end of the writing, a part of a millisecond, is lost."""
    with open(path, "r+b", buffering=0) as f:
        old, seen = f.read(), None
        while seen != old:                        # once more when somebody has saved it while this script looked at it
            seen = old
            if state_of(seen) != "built":
                return False
            f.seek(0)
            old = f.read()

        def write(content, place):
            f.seek(place)
            rest = memoryview(content)
            while rest:
                rest = rest[f.write(rest):]

        try:                                      # what needs more room first: a full disk refuses it while the old text is whole
            write(data[len(old):], len(old))
            write(data[:len(old)], 0)
            f.truncate(len(data))
        except BaseException:                     # a full disk, Ctrl-C; one that writes every block to a new place refuses the old text too
            try:
                write(old, 0)
            finally:
                f.truncate(len(old))
            raise
    return True


def move(path, new):
    """Give a file another name, never one that is taken; on a disk without hard links, as far as the look before it can tell."""
    if os.name != "nt":                           # there a renaming does not replace anything
        try:
            os.link(path, new)
        except FileExistsError:
            raise
        except OSError:                           # a disk without hard links
            if os.path.lexists(new):
                raise FileExistsError(new) from None
        else:
            try:
                return os.unlink(path)
            except OSError:                       # nothing may be deleted in this folder: the file has its name, and one more
                return None
    os.rename(path, new)


def free_name(path, end):
    """Make an empty file under a free name beside this one, "Jane_Roe_old.pdf" or "Jane_Roe_old2.pdf": the name is this script's then."""
    for n in ("", *range(2, 1000)):
        stem, tail = path.stem, f"_{end}{n}{path.suffix}"
        while stem and len(os.fsencode(stem + tail)) > 255:
            stem = stem[:-1]
        name = path.with_name(stem + tail)
        with contextlib.suppress(FileExistsError):
            os.close(os.open(name, os.O_CREAT | os.O_EXCL, 0o600))
            return name
        with contextlib.suppress(OSError):        # an empty one that could not be removed some time ago; a new one is another build's
            if name.is_file() and not name.stat().st_size and time.time() - name.stat().st_mtime > 60:
                return name
    raise FileExistsError(errno.EEXIST, "no free name beside it")


def word_for(path):
    """What an old file is called that is not the kit's own untouched work: "old", "with_notes" or "damaged"."""
    return "damaged" if state_of(path) == "damaged" else "with_notes" if path.suffix.lower() != ".docx" and has_notes(path) else "old"


def step_aside(given, path, end):
    """Give such a file a free name beside it, which everybody can see: (that path, a line that says so)."""
    kind, kept = "DOCX" if path.suffix.lower() == ".docx" else "PDF", None
    try:
        kept = free_name(path, end)
        patiently(lambda: os.replace(path, kept))          # in one step: whatever has the name at this moment goes with it
    except OSError as exc:
        with contextlib.suppress(OSError):
            if kept and not kept.stat().st_size:
                kept.unlink()
        fail(f"{given} is not the kit's own untouched file, so it is not written over, and it cannot get another name here "
             f"({exc.strerror}) - give the new file another name")
    shown = given.with_name(kept.name) if given.parent.resolve() == path.parent else kept
    return kept, f"note: the old {kind} " + {
        "damaged": f"is damaged (a full disk, a broken copy) - it is {shown} now",
        "with_notes": f"has notes or typed texts on its pages, which may be corrections - it is {shown} now: read them",
        "old": f"is {shown} now: it comes from another program or from a version before 2.19, or it was changed after the build, so it may "
               "hold something that the new one does not. Show it to the user: only they can say whether something in it has to stay"}[end]


def put_in_place(path, data, done=""):
    """Give a new PDF or DOCX its name. An old file that is as a builder of the kit wrote it gets the new content; any other one gets
    another name first, and the answer is a line that says which. The new file is whole before it gets its name, and it never takes the
    place of one that somebody saves there at that moment. done: what to add to an error, when another file has been written already."""
    given, path, kept, note = Path(path), Path(path).resolve(), None, None            # behind a link stands the file itself
    part = path.with_name(f".{os.urandom(4).hex()}.part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and patiently(lambda: write_over(path, data)):
            if patiently(path.read_bytes) == data:
                return None
            raise SavedMeanwhile("wrote into")
        end = word_for(path) if path.is_file() else "old"
        part.write_bytes(data)
        if path.is_file():
            kept, note = step_aside(given, path, end)
            with contextlib.suppress(OSError):    # a disk without rights
                shutil.copymode(kept, part)
        try:
            patiently(lambda: move(part, path))
        except FileExistsError:
            raise SavedMeanwhile("saved") from None
        return note
    except BaseException as exc:
        with contextlib.suppress(OSError):
            if kept:
                patiently(lambda: move(kept, path))
                kept = None
        left = (f". The file that was there is {kept} now" if kept else "") + done
        if isinstance(exc, SavedMeanwhile):
            fail(f"another program {exc} {given} at this moment, " + ("and it is not written over" if str(exc) == "saved" else "so it may hold a mixture")
                 + f" - look what it holds, then build again{left}")
        if isinstance(exc, OSError):
            fail(refused(given, exc) + left)
        if left:
            print(f"stopped{left}", file=sys.stderr)
        raise
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)


def put_both(pdf_path, pdf, docx_path, docx):
    """Put the finished PDF and DOCX in place. What has become of an old one is said at once: the next step can fail."""
    for path, new, done in ((pdf_path, pdf, ""), (docx_path, docx, f". The PDF {pdf_path} is already the new one")):
        note = path and put_in_place(path, new.getvalue(), done)
        if note:
            print(note, flush=True)


# ---------------------------------------------------------------- PDF

def build_pdf(data, out_path, page_size, fonts):
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfdoc import PDFInfo
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (HRFlowable, KeepTogether, ListFlowable, ListItem,
                                    Paragraph, SimpleDocTemplate, Spacer)

    family, reg_path, bold_path = fonts
    regular, bold = family, f"{family}-Bold"
    pdfmetrics.registerFont(TTFont(regular, str(reg_path)))
    pdfmetrics.registerFont(TTFont(bold, str(bold_path)))
    pdfmetrics.registerFontFamily(family, normal=regular, bold=bold)

    S = {
        "name": ParagraphStyle("name", fontName=bold, fontSize=18, leading=22,
                               alignment=TA_CENTER, textColor=INK),
        "headline": ParagraphStyle("headline", fontName=regular, fontSize=10.5, leading=14,
                                   alignment=TA_CENTER, textColor=INK),
        "contact": ParagraphStyle("contact", fontName=regular, fontSize=9.5, leading=13,
                                  alignment=TA_CENTER, textColor=MUTED),
        "h": ParagraphStyle("h", fontName=bold, fontSize=11, leading=14, textColor=INK,
                            spaceBefore=9, spaceAfter=2),
        "body": ParagraphStyle("body", fontName=regular, fontSize=9.6, leading=12.6,
                               textColor=INK),
        "job": ParagraphStyle("job", fontName=bold, fontSize=10, leading=13, textColor=INK,
                              spaceBefore=6),
        "meta": ParagraphStyle("meta", fontName=regular, fontSize=9.4, leading=12.4,
                               textColor=MUTED),
        "bullet": ParagraphStyle("bullet", fontName=regular, fontSize=9.6, leading=12.4,
                                 textColor=INK),
    }

    def p(text, style):
        return Paragraph(escape(text), S[style])

    def render(block):
        kind = block[0]
        if kind == "labeled":
            return Paragraph(f"<b>{escape(block[1])}:</b> {escape(block[2])}", S["body"])
        if kind == "bullets":
            return ListFlowable(
                [ListItem(p(t, "bullet"), leftIndent=12, value="•") for t in block[1]],
                bulletType="bullet", start="•", leftIndent=12, bulletFontName=regular,
                bulletFontSize=9, spaceBefore=1)
        return p(block[1], kind)

    story = [p(data["name"], "name")]
    if data["headline"]:
        story.append(p(data["headline"], "headline"))
    for line in contact_lines(included(data["contact"])):
        story.append(Paragraph("  |  ".join(
            f'<a href="{escape(ascii_link(c["link"]), {chr(34): "&quot;"})}">{escape(c["text"])}</a>'
            if c.get("link") else escape(c["text"]) for c in line), S["contact"]))
    story.append(Spacer(1, 2))

    for heading, groups in sections(data):
        head = [p(heading.upper(), "h"),
                HRFlowable(width="100%", thickness=0.6, color=MUTED, spaceBefore=0, spaceAfter=4)]
        for i, group in enumerate(groups):
            flowables = [render(b) for b in group]
            # The heading travels with the first group so it is never left alone at a page end;
            # a group stays on one page unless it cannot fit a whole page.
            story.append(KeepTogether(head + flowables if i == 0 else flowables))

    role = str(data["meta"].get("target_role") or "").strip()
    draft = io.BytesIO()
    doc = SimpleDocTemplate(
        draft, pagesize=A4 if page_size == "a4" else letter,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        topMargin=0.5 * inch, bottomMargin=0.5 * inch,
        title=document_title(data),
        author=data["name"], subject=f"{role} resume" if role else "Resume",
        creator=data["name"], producer=f"{PDFInfo.producer} {document_mark(data)} {NO_CODE}")
    doc.build(story)
    write_pdf(draft.getvalue(), out_path)


# ---------------------------------------------------------------- DOCX

def drawn_wrong(c):
    """Whether build_pdf() shows this letter in a way that a reader cannot read: Hebrew and Arabic from the wrong end, the vowels
    of Hindi, Tamil, Burmese or Khmer beside the wrong letter. The DOCX is right."""
    return (unicodedata.bidirectional(c) in ("R", "AL")
            or any(first <= ord(c) <= last for first, last in ((0x900, 0xDFF), (0xF00, 0x109F), (0x1780, 0x17FF))))


def build_docx(data, out_path, page_size):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Mm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    if page_size == "a4":
        sec.page_width, sec.page_height = Mm(210), Mm(297)
    else:
        sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = Inches(0.6)
    sec.top_margin = sec.bottom_margin = Inches(0.5)
    base = doc.styles["Normal"]
    base.font.name, base.font.size = "Arial", Pt(10)
    base.paragraph_format.space_after = Pt(0)

    def para(text="", bold=False, size=None, center=False, style=None, before=0):
        par = doc.add_paragraph(style=style)
        run = par.add_run(text)
        run.bold = bold
        run.font.name = "Arial"
        run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
        if size:
            run.font.size = Pt(size)
        if center:
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.space_before = Pt(before)
        return par

    para(data["name"], bold=True, size=18, center=True)
    if data["headline"]:
        para(data["headline"], center=True, size=10.5)
    for line in contact_lines(included(data["contact"])):
        para("  |  ".join(c["text"] for c in line), center=True, size=9.5)

    for heading, groups in sections(data):
        para(heading.upper(), bold=True, size=11, before=9)
        for group in groups:
            for block in group:
                kind = block[0]
                if kind == "job":
                    para(block[1], bold=True, before=6)
                elif kind == "labeled":
                    par = para(f"{block[1]}: ", bold=True)
                    par.add_run(block[2]).font.name = "Arial"
                elif kind == "bullets":
                    for t in block[1]:
                        para(t, style="List Bullet")
                else:
                    para(block[1])

    props = doc.core_properties
    props.author = data["name"]
    props.title = f'{data["name"]} - Resume'
    props.comments = ""
    write_docx(doc, out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("resume_json")
    ap.add_argument("out_pdf")
    ap.add_argument("--docx", help="also write a DOCX copy (plain text, links not clickable)")
    ap.add_argument("--page-size", help="a4 (default) or letter (US/Canada)")
    ap.add_argument("--font", nargs=2, metavar=("REGULAR", "BOLD"), help="TrueType font files to embed")
    args = ap.parse_args()

    try:
        raw = json.loads(Path(args.resume_json).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        fail(f"file not found: {args.resume_json}")
    except UnicodeDecodeError:
        fail(f"{args.resume_json} is not UTF-8 - save it as UTF-8")
    except json.JSONDecodeError as exc:
        fail(f"{args.resume_json} is not valid JSON: {exc}")
    data = ascii_dates(validate(clean(raw)))
    page_size = page_size_of(data, args.page_size)
    fonts = find_fonts(args.font)
    check_places(args.out_pdf, args.docx, "the resume JSON")
    pdf, docx = io.BytesIO(), io.BytesIO()        # both are ready before the first one takes its place
    build_pdf(data, pdf, page_size, fonts)
    if args.docx:
        build_docx(data, docx, page_size)
    put_both(args.out_pdf, pdf, args.docx, docx)
    print(f"pdf: {args.out_pdf} (font: {fonts[0]}, page: {page_size})")
    missing = missing_glyphs(printed_texts(data), fonts[1])
    if missing:
        print(f"warning: the font has no glyph for {' '.join(missing)} - the PDF cannot show these characters "
              "and the checker will refuse it; drop them, or pass --font with a font that covers the language")
    if any(unicodedata.bidirectional(c) in ("R", "AL") for t in printed_texts(data) for c in t):
        print("warning: right-to-left text (Hebrew, Arabic) comes out left to right in the PDF, its letters "
              "reversed (the DOCX is fine) - write the resume in a left-to-right language, or send the DOCX "
              "(--docx) and read it before sending")
    elif any(drawn_wrong(c) for t in printed_texts(data) for c in t):
        print("warning: Hindi, Tamil and scripts like them come out with vowels in the wrong place in the PDF (the DOCX is "
              "fine) - send the DOCX (--docx) and read it before sending")
    if args.docx:
        print(f"docx: {args.docx}")


if __name__ == "__main__":
    main()
