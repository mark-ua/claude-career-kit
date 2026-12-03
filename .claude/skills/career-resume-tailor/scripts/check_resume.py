#!/usr/bin/env python3
"""ATS and truth check for a built resume PDF.

Structural checks (what a parser will "see"): page count, text extraction with two
independent parsers, unreadable glyphs, embedded fonts, section headings and their
order, unusual characters, an e-mail address, no keyword metadata, no [placeholder]
left over from a template or a profile review plan, no "(unconfirmed)" marker.
Truth checks: forbidden terms (things the candidate must not claim or disclose) and
job titles / employers / dates identical to the master resume.
Information only: keyword coverage against the vacancy.
Warnings (do not fail the check, each one is looked at): a date range joined by a long dash
("Mar 2019 – Jun 2023"; some ATS imports, Workday among them, split ranges only on "-" and
drop such dates), and with --vacancy, phrases of 5+ words copied from the posting into the
resume or into the --letter files ("echo"; a recruiter who finds their own sentences reads
the application as generated from the posting).

Usage (run with the kit's venv interpreter):
    python check_resume.py resume.pdf
        [--keywords keywords.json] [--forbid forbid.json]
        [--resume resume.json] [--master master-resume.json]
        [--vacancy vacancy.md] [--letter cover-letter.md ...]
        [--max-pages 2] [--preview DIR] [--no-email-ok] [--json]

keywords.json: ["term", ...] or {"must": [...], "nice": [...]}. "A|B" lists true
synonyms of the same thing ("SEO|search engine optimization"), never two different tools.
forbid.json:   ["term", ...] (or an object of such lists) - any occurrence fails the
               check, English plurals, the PDF's metadata and link targets included.
               Write bare terms; an entry with a note ("Acme (NDA)", "X - not
               claimable") or a list ("Acme, Globex") is also checked by its bare parts.
--resume:      the JSON the PDF was built from (gives custom section labels and the
               experience list for the --master comparison). In a translated resume each
               job keeps the master's title/company/dates in "original", and the name in
               meta.original_name; those are compared instead of the printed text.

Missing keywords are reported, not failed: a keyword the candidate cannot honestly
claim must stay missing. Exit code 1 on structural or truth problems.
Side effect: writes <resume>.extracted.txt next to the PDF.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

LABELS = {"summary": "Summary", "skills": "Skills", "experience": "Professional Experience",
          "projects": "Projects", "education": "Education", "certifications": "Certifications",
          "languages": "Languages"}
REQUIRED = ("skills", "experience")
LEGAL = {"inc", "llc", "ltd", "gmbh", "corp", "corporation", "co", "limited", "sa", "ag", "bv", "plc", "ab", "oy",
         "srl", "тов"}
ALLOWED_SYMBOLS = set("•–—‘’“”„«»¿¡…€£№·™®©°×§")
PLACEHOLDER = re.compile(r"\[[^\[\]\n]{1,200}\]")
MONTH = (r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
         r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\b\.?")
NOW = (r"(?i:(?:present|présent|current|now|today|date|ongoing|heute|aujourd'hui|actual\w*|настоящ\w*"
       r"|сейчас|теперішн\w*|дотепер|тепер|нині|сьогодні)\b|наст\.)")
YEAR = r"(?<![/\w.])(?:19|20)\d{2}\b"
# "Mar 2019 – Jun 2023", "2016–2024", "Feb – Aug 2021", "2019 – Present" at the end of a line (a date
# line), never "2020 — now it serves" inside a sentence.
LONG_DASH_DATE = re.compile(rf"(?:\b{MONTH}[ \t\u00a0]*)?(?:{YEAR}|\b{MONTH})[ \t\u00a0]*[\u2010-\u2015\u2212][ \t\u00a0]*"
                            rf"(?:(?:\b{MONTH}[ \t\u00a0]*)?{YEAR}|\b{MONTH}|{NOW}[ \t\u00a0]*$)"
                            rf"|{YEAR[:-2]}[\u2010-\u2015\u2212]\d{{2}}\b(?![/.\d])", re.M)
ECHO_WORDS = 5                                    # a run this long copied from the posting is a lift
WORD = re.compile(r"[^\W_](?:[\w+#'./-]*[\w+#])?")
STOP = set("""a an the and or nor but of to in on at by for from with without into onto over under
via per as is are was were be been being am this that these those it its our your their my we you they
i me us them who whom which what where when how will would can could should may might must do does did
have has had not no so than then there here also all any each every both such own same other more most
very just only across within about after before during through while if new etc
і й та в у з із зі на до для що як це а але чи по від при про за під над між щоб
и во с со к ко что как это но или от о об между чтобы""".split())
TRANSLATE = str.maketrans({"–": "-", "—": "-", "‑": "-", "‐": "-",
                           "‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        sys.exit(f"error: file not found: {path}")
    except (ValueError, UnicodeDecodeError) as exc:
        sys.exit(f"error: {path} is not valid UTF-8 JSON: {exc}")


def term_groups(value, path):
    """keywords.json / forbid.json: a list of terms, one term as text, or an object of such
    lists ({"must": [...], "nice": [...]}). Anything else is refused, never ignored."""
    groups = value if isinstance(value, dict) else {"must": value}
    out = {}
    for group, words in groups.items():
        words = [words] if isinstance(words, str) else words
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            sys.exit(f'error: {path} must be a list of terms such as ["Figma", "Design Systems"], '
                     "or an object of such lists")
        out[group] = words
    return out


def bare_parts(term):
    """A forbidden entry plus its bare parts: "Acme (NDA client)", "Acme - client" and
    "Acme, Globex" are also checked as "Acme" and "Globex". What follows a dash is a note,
    and "Inc." in "Acme, Inc." is not a term."""
    plain = re.split(r"\s+[-–—]\s+", re.sub(r"\([^)]*\)", " ", term.split(" # ")[0]))[0]
    out = [term.strip()] if term.strip() else []
    for part in (plain, *re.split(r"[,;]", plain)):
        part = part.strip()
        if part and part not in out and re.sub(r"[\W_]+", "", part.casefold()) not in LEGAL:
            out.append(part)
    return out


def norm(text):
    """Unify Unicode forms, dashes and quotes, drop invisible characters and collapse whitespace.
    Case is kept: short terms are case-sensitive."""
    text = unicodedata.normalize("NFKC", re.sub("[™®©℠]", " ", text))      # "Acme™" is not "AcmeTM"
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", text.translate(TRANSLATE))


def term_regex(term, plural=True):
    """Regex for one keyword alternative.

    - spaces and hyphens are interchangeable ("end-to-end" = "end to end");
    - neighbours may not be letters, digits, "#" or "+", so "Java" does not match
      "JavaScript" and "C" does not match "C#" or "C++";
    - a term that starts with a symbol (".NET") may follow a word ("ASP.NET");
    - terms of up to 3 letters/digits are case-sensitive ("Go" is not "go/no-go") and do not
      touch "&" ("R" is not in "R&D");
    - an English plural ending is accepted ("design system" = "design systems").
    """
    term = norm(term).strip()
    if not term:
        return None
    tokens = [re.escape(t) for t in re.split(r"[\s-]+", term) if t]
    body = r"[\s-]+".join(tokens)
    left = r"(?<![\w#+])" if (term[0].isalnum() or term[0] == "_") else ""
    ends_word = term[-1].isalnum() or term[-1] == "_"
    tail = (r"(?:e?s)?" if plural and term[-1].isalpha() else "") + (r"(?![\w#+])" if ends_word else "")
    short = len(re.sub(r"[\W_]", "", term)) <= 3
    if short:
        left, tail = r"(?<!&)" + left, tail + r"(?!&)"
    return re.compile(left + body + tail, 0 if short else re.I)


def found(term, text, plural=True):
    return any((rx := term_regex(alt, plural)) and rx.search(text) for alt in term.split("|"))


def forbidden(term, text):
    """A forbidden term, also in its English plural ("REST API" in "REST APIs"). Terms of up to
    3 letters/digits are found only as written."""
    return found(term, text, plural=len(re.sub(r"[\W_]", "", term)) > 3)


def long_dash_dates(text):
    """Date ranges written with a Unicode dash, as the parser sees them ("2016–2024", "Mar 2019 – Present")."""
    return list(dict.fromkeys(" ".join(m.group(0).split()) for m in LONG_DASH_DATE.finditer(text)))


def words_of(text):
    return [w.casefold() for w in WORD.findall(norm(text))]


HEADER_KEY = re.compile(r"^\s*(?:[-*]\s+.*|(?:url|source|read|date read|found through|published|posted|card|"
                        r"salary|format|contact|location|also seen on|snapshot|note|notes)\s*:.*)$", re.I)
OUR_NOTE = re.compile(r"candidate\.md|master-resume|seen\.json", re.I)


def posting_body(source):
    """A vacancy.md snapshot without what the kit wrote into it: the block of "- ..." and
    "URL: ..." lines right under the "# heading" (up to the first blank or other line), and
    any line that names the kit's files (the candidate's own facts are not the posting's words)."""
    lines, out, n = source.splitlines(), [], 0
    if lines and lines[0].lstrip().startswith("#"):
        out.append(lines[0])
        n = 1
        while n < len(lines) and not lines[n].strip():
            n += 1
        while n < len(lines) and lines[n].strip() and HEADER_KEY.match(lines[n]):
            n += 1                                # the snapshot's own notes
    out += [line for line in lines[n:] if not OUR_NOTE.search(line)]
    return "\n".join(out)


def lines_norm(text):
    """norm() line by line: the line breaks stay, so a quotation cannot run across lines."""
    return "\n".join(norm(line) for line in text.splitlines())


QUOTE = re.compile(r'"[^"\n]{1,120}"|«[^»\n]{1,120}»|(?<!\w)\'[^\'\n]{1,120}\'(?!\w)')


def echo_lifts(source, draft, known=(), size=ECHO_WORDS):
    """Phrases of `size`+ words that `draft` shares with `source`, as written in the draft.

    Tool lists, job titles and keyword strings are not lifts: a phrase is reported only when at
    least two of its words are neither function words nor words of the `known` terms
    (keywords, the target role, the company, and the "# heading" that opens a vacancy.md
    snapshot). Words inside a short quotation on one line are a reference, not a claim, and
    are not counted. A snapshot's own notes are left out (posting_body).
    """
    src = words_of(posting_body(source))
    grams = {tuple(src[i:i + size]) for i in range(len(src) - size + 1)}
    text = lines_norm(draft)
    marks = list(WORD.finditer(text))
    words = [m.group(0).casefold() for m in marks]
    hit = [False] * len(words)
    for i in range(len(words) - size + 1):
        if tuple(words[i:i + size]) in grams:
            hit[i:i + size] = [True] * size
    quotes, q = [m.span() for m in QUOTE.finditer(text)], 0    # in order, not overlapping
    for n, mark in enumerate(marks):
        while q < len(quotes) and quotes[q][1] <= mark.start():
            q += 1
        if q < len(quotes) and quotes[q][0] < mark.start():
            hit[n] = False
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    heading = lines[0] if lines and lines[0].startswith("#") else ""
    known = [*known, heading.lstrip("# ")] if heading else list(known)
    own_terms = {w for term in known for part in str(term).split("|") for w in words_of(part)}
    out, i = [], 0
    while i < len(words):
        if not hit[i]:
            i += 1
            continue
        j = i
        while j < len(words) and hit[j]:
            j += 1
        own = [w for w in words[i:j] if w not in STOP and w not in own_terms and not w.isdigit()]
        phrase = " ".join(text[marks[i].start():marks[j - 1].end()].split())
        if j - i >= size and len(own) >= 2 and phrase not in out:
            out.append(phrase)
        i = j
    return out


def keyword_terms(path):
    """Every term of a keywords.json file, for echo_lifts(known=...); [] when the file is
    missing, unreadable or not in the expected shape - the echo check then knows fewer terms."""
    try:
        if not path or not Path(path).is_file():  # a folder or a pipe of that name is not a list
            return []
        return [t for words in term_groups(load_json(path), path).values() for t in words]
    except (SystemExit, OSError, ValueError, RecursionError):   # load_json / term_groups stop with a message
        return []


def read_text_or_none(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig") if Path(path).is_file() else None
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def odd_characters(text):
    return sorted({c for c in text if not (c.isalnum() or c.isspace() or 32 <= ord(c) < 127
                                           or c in ALLOWED_SYMBOLS)})


def unembedded_fonts(reader):
    bad = set()
    for page in reader.pages:
        resources = page.get("/Resources")
        fonts = (resources.get_object() if resources is not None else {}).get("/Font")
        for ref in (fonts.get_object().values() if fonts is not None else []):
            font = ref.get_object()
            holder = font
            if font.get("/Subtype") == "/Type0" and font.get("/DescendantFonts"):
                holder = font["/DescendantFonts"][0].get_object()
            desc = holder.get("/FontDescriptor")
            desc = desc.get_object() if desc is not None else {}
            if not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                bad.add(str(font.get("/BaseFont", "?")).lstrip("/"))
    return sorted(bad)


def section_report(text, labels, required=REQUIRED):
    pos = {}
    for key, label in labels.items():
        m = re.search(rf"^[ \t]*{re.escape(label.upper())}[ \t]*$", text, re.M)   # a heading is a whole line
        if m:
            pos[key] = m.start()
    present = [k for k in labels if k in pos]
    in_order = all(pos[a] < pos[b] for a, b in zip(present, present[1:]))
    return present, in_order, [labels[k] for k in required if k not in pos]


def jobs(data):
    items = data.get("experience") if isinstance(data, dict) else None
    return [j for j in items or [] if isinstance(j, dict)]


def job_key(job):
    """Title, employer and dates as text: the builder prints 2015 and "2015" the same way."""
    return tuple("" if job.get(k) is None else str(job[k]).strip() for k in ("title", "company", "dates"))


def compare_with_master(resume, master):
    """Titles, employers and dates must come from the master file unchanged. A translated
    job is compared through its "original" (the master's title, company and dates)."""
    known = {job_key(j) for j in jobs(master)}
    problems = []
    for i, job in enumerate(jobs(resume), 1):
        if not job.get("include", True):
            continue
        src = job["original"] if isinstance(job.get("original"), dict) else job
        if job_key(src) not in known:
            problems.append(f'experience[{i}] "{src.get("title")}" at "{src.get("company")}" '
                            f'({src.get("dates")}) does not match any job in the master resume '
                            "(title, employer and dates must stay identical)")
    name = (resume.get("meta") or {}).get("original_name") or resume.get("name")
    if name != master.get("name"):
        problems.append("name differs from the master resume")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf")
    ap.add_argument("--keywords")
    ap.add_argument("--forbid")
    ap.add_argument("--resume")
    ap.add_argument("--master")
    ap.add_argument("--vacancy", help="the posting snapshot (vacancy.md) for the echo check")
    ap.add_argument("--letter", action="append", default=[],
                    help="cover-letter.md, message.md: also checked for echo (repeat the option for more)")
    ap.add_argument("--max-pages", type=int, default=2)
    ap.add_argument("--preview", help="directory for PNG page previews")
    ap.add_argument("--no-email-ok", action="store_true",
                    help="do not fail on a missing e-mail (only when the person gave none)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args()

    import pdfplumber
    from pypdf import PdfReader

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        sys.exit(f"error: file not found: {pdf_path}")
    if args.master and not args.resume:
        sys.exit("error: --master needs --resume (the JSON the PDF was built from)")
    if args.letter and not args.vacancy:
        sys.exit("error: --letter needs --vacancy (the posting to compare with)")
    resume = load_json(args.resume) if args.resume else None
    master = load_json(args.master) if args.master else None
    for path, data in ((args.resume, resume), (args.master, master)):
        if path and not isinstance(data, dict):
            sys.exit(f"error: {path} must contain one JSON object")
    labels = {**LABELS, **(((resume or {}).get("meta") or {}).get("labels") or {})}

    # A first resume may have no jobs at all; dropping jobs the master file has is a mistake.
    no_jobs = resume is not None and not any(j.get("include", True) for j in jobs(resume)) and not jobs(master)
    required = [k for k in REQUIRED if not (k == "experience" and no_jobs)]

    try:
        reader = PdfReader(pdf_path)
        texts = {"pypdf": "\n".join(pg.extract_text() or "" for pg in reader.pages)}
        with pdfplumber.open(pdf_path) as pdf:
            texts["pdfplumber"] = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
            used_fonts = {c.get("fontname", "") for pg in pdf.pages for c in pg.chars}
            links = [str(h.get("uri") or "") for pg in pdf.pages for h in pg.hyperlinks]
    except Exception as exc:                      # both parsers raise their own types for a damaged file
        sys.exit(f"error: {pdf_path.name} cannot be read as a PDF ({type(exc).__name__}) - rebuild it")

    problems = []
    meta = {k.lstrip("/"): str(v) for k, v in (reader.metadata or {}).items()
            if k in ("/Title", "/Author", "/Subject", "/Keywords")}
    report = {"file": str(pdf_path), "pages": len(reader.pages),
              "size_kb": pdf_path.stat().st_size // 1024, "metadata": meta, "parsers": {}}
    if report["pages"] > args.max_pages:
        problems.append(f"{report['pages']} pages (max {args.max_pages})")
    if meta.get("Keywords"):
        problems.append("the PDF carries keyword metadata - keywords belong in the visible text only")

    # A PDF may declare a built-in font it never draws with; only fonts that set text count.
    not_embedded = [f for f in unembedded_fonts(reader)
                    if any(u == f or u.endswith("+" + f) for u in used_fonts)]
    if not_embedded:
        problems.append(f"fonts not embedded: {not_embedded} - text may be unreadable for an ATS; "
                        "rebuild with a TrueType font")

    for name, text in texts.items():
        present, in_order, missing = section_report(text, labels, required)
        odd = odd_characters(text)
        unreadable = len(re.findall(r"\(cid:\d+\)", text)) + text.count("\x00") + text.count("�")
        report["parsers"][name] = {"chars": len(text), "sections": present,
                                   "sections_in_order": in_order, "odd_chars": odd,
                                   "unreadable_glyphs": unreadable}
        if len(text) < 500:
            problems.append(f"{name}: almost no text extracted - the PDF is not machine-readable")
        if unreadable:
            problems.append(f"{name}: {unreadable} characters cannot be extracted (font problem) - "
                            "an ATS will see garbage there")
        if not in_order:
            problems.append(f"{name}: sections are extracted out of order")
        if missing:
            problems.append(f"{name}: missing section headings {missing}")
        if odd:
            problems.append(f"{name}: unusual characters {odd} (may turn into garbage in an ATS)")

    a, b = (len(t) for t in texts.values())
    if min(a, b) < 0.9 * max(a, b):
        problems.append("the two parsers disagree by more than 10% - layout is fragile")

    text = norm(texts["pdfplumber"])
    report["has_email"] = bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text))
    if not report["has_email"] and not args.no_email_ok:
        problems.append("no e-mail address found in the extracted text")
    placeholders = sorted(set(PLACEHOLDER.findall(text)))
    if placeholders:
        problems.append(f"unfilled placeholders {placeholders} - a resume must not contain [brackets]: "
                        "use a confirmed fact or drop the phrase")
    if re.search(r"\(\s*unconfirmed\s*\)", text, re.I):
        problems.append('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out')

    if args.forbid:
        entries = [t for words in term_groups(load_json(args.forbid), args.forbid).values() for t in words]
        unseen = norm(" ; ".join([*meta.values(), *links]))        # goes out with the file too
        hits, hidden = [], []
        for part in (p for entry in entries for p in bare_parts(entry)):
            if part not in hits and forbidden(part, text):
                hits.append(part)
            elif part not in hits + hidden and forbidden(part, unseen):
                hidden.append(part)
        report["forbidden_found"] = hits + hidden
        if hits:
            problems.append(f"forbidden terms present: {hits} - remove them (not claimable or confidential)")
        if hidden:
            problems.append(f"forbidden terms in the PDF's title, subject or link targets: {hidden} - change "
                            "meta.target_role or the link")

    if args.master:
        mismatches = compare_with_master(resume, master)
        report["master_mismatches"] = mismatches
        problems += mismatches

    if args.keywords:
        report["keywords"] = {}
        for group, words in term_groups(load_json(args.keywords), args.keywords).items():
            missing = [w for w in words if not found(w, text)]
            total = len(words)
            report["keywords"][group] = {
                "covered": total - len(missing), "total": total,
                "coverage_pct": round(100 * (total - len(missing)) / total) if total else None,
                "missing": missing}

    warnings = []
    dashed = list(dict.fromkeys(d for t in texts.values() for d in long_dash_dates(t)))
    if dashed:
        warnings.append(f"date ranges with a long dash {dashed[:5]} - some ATS imports (Workday) split a range "
                        "only on \"-\" and lose the date; rebuild with the kit's build_resume.py, which prints \" - \" (if one "
                        "stays, write that range with \"-\" in resume.json)")
    if args.vacancy:
        posting, meta_in = read_text_or_none(args.vacancy), ((resume or {}).get("meta") or {})
        known = keyword_terms(args.keywords) + [str(meta_in.get(k) or "") for k in ("target_role", "company")]
        drafts = [("resume", texts["pdfplumber"])]
        for path in args.letter:
            body = read_text_or_none(path)
            if body is None:
                warnings.append(f"{Path(path).name}: missing or not UTF-8 text - not checked for echo")
            else:
                drafts.append((Path(path).name, body))
        report["echo"] = {}
        if posting is None:
            warnings.append(f"{Path(args.vacancy).name}: missing or not UTF-8 text - the echo check was skipped")
            drafts = []
        for label, draft in drafts:
            lifts = echo_lifts(posting, draft, known)
            report["echo"][label] = lifts
            for phrase in lifts:
                warnings.append(f'echo in {label}: "{phrase}" - {ECHO_WORDS}+ words copied from the posting; '
                                "say it in the candidate's own words, keep the hard keywords")
    report["warnings"] = warnings

    if args.preview:
        import pypdfium2 as pdfium
        out = Path(args.preview)
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("page_*.png"):            # a shorter rebuild must not leave stale pages
            old.unlink()
        doc = pdfium.PdfDocument(str(pdf_path))
        for i in range(len(doc)):
            doc[i].render(scale=1.6).to_pil().save(out / f"page_{i + 1}.png")
        report["previews"] = str(out)

    pdf_path.with_suffix(".extracted.txt").write_text(texts["pdfplumber"], encoding="utf-8")
    report["problems"] = problems
    report["ok"] = not problems

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"pages: {report['pages']}  size: {report['size_kb']} KB  metadata: {meta}")
        for name, r in report["parsers"].items():
            print(f"[{name}] chars={r['chars']} sections_in_order={r['sections_in_order']} "
                  f"unreadable={r['unreadable_glyphs']} odd_chars={r['odd_chars']}")
        for group, r in report.get("keywords", {}).items():
            pct = "n/a" if r["coverage_pct"] is None else f"{r['coverage_pct']}%"
            print(f"keywords[{group}]: {r['covered']}/{r['total']} ({pct})  missing: {r['missing']}")
        if "forbidden_found" in report:
            print(f"forbidden terms found: {report['forbidden_found']}")
        if report.get("previews"):
            print(f"previews: {report['previews']}")
        for line in warnings:
            print(f"warning: {line}")
        print("OK" if report["ok"] else "PROBLEMS:\n- " + "\n- ".join(problems))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
