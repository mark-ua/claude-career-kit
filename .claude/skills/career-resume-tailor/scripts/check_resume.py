#!/usr/bin/env python3
"""ATS and truth check for a built resume PDF.

Structural checks (what a parser will "see"): page count, file size (over 2.5 MB some ATS,
Greenhouse among them, do not read a resume), text extraction with two independent parsers,
unreadable glyphs, embedded fonts, hidden text (white or near-white, under 4 pt or outside the
page: a parser reads it, a person does not see it), section headings and their order, unusual
characters, an e-mail address, no keyword metadata, no [placeholder] left over from a template
or a profile review plan, no "(unconfirmed)" marker.
Truth checks: forbidden terms (things the candidate must not claim or disclose) and
job titles / employers / dates identical to the master resume.
Information only: keyword coverage against the vacancy.
Warnings (do not fail the check, each one is looked at): a date range joined by a long dash
("Mar 2019 – Jun 2023"; some ATS imports, Workday among them, split ranges only on "-" and
drop such dates), a file over 2 MB (LinkedIn takes uploads under 2 MB), 5+ letters spaced out
("S U M M A R Y"; parsers read single letters, not the word), and with --vacancy, phrases of 5+
words copied from the posting into the resume or into the --letter files ("echo"; a recruiter
who finds their own sentences reads the application as generated from the posting).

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
               claimable"), a legal form ("Acme GmbH") or a list ("Acme, Globex") is
               also checked by its bare parts.
--resume:      the JSON the PDF was built from (gives custom section labels and the
               experience list for the --master comparison). In a translated resume each
               job keeps the master's title/company/dates in "original", and the name in
               meta.original_name; those are compared instead of the printed text (the
               printed dates keep the years of "original").

Missing keywords are reported, not failed: a keyword the candidate cannot honestly
claim must stay missing. Exit code 1 on structural or truth problems.
Side effect: writes <resume>.extracted.txt next to the PDF.
"""
import argparse
import functools
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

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
         "srl", "тов", "jsc", "pjsc", "prjsc", "ojsc", "cjsc"}
# Legal forms that only follow a name ("Contoso Pty Ltd", "Fabrikam GmbH & Co. KG"): never taken out of the middle
# of a name, since some are words too ("AS", "SL"). outbox.py and export_kit.py follow this table.
LEGAL_AFTER = LEGAL | {"llp", "lp", "kg", "pty", "nv", "spa", "sl", "sas", "sarl", "sro", "oyj", "as", "aps", "kft",
                       "zrt", "doo", "uab", "sia", "ou", "oü", "pvt", "pte", "bhd", "kk"}
# Legal forms of several words, dropped whole: "Sp. z o.o.", "s.r.o.", "S.à r.l.", "S.p.A.".
LEGAL_WORDS = re.compile(r"(?<![^\W_])(?:sp(?:ółka|olka)?[.\s]+z[.\s]+o[.\s]*o|s\.\s?r\.\s?o|s\.\s?[aà]\.?\s?r\.\s?l"
                         r"|s\.\s?p\.\s?a)(?![^\W_])\.?", re.I)
# Legal forms that also stand before a name: "ТОВ Контосо", "LLC Contoso" (not "AB", "AG": "AB testing", "AG Grid").
LEGAL_FIRST = {"llc", "ltd", "inc", "gmbh", "тов", "тзов", "ооо", "тоо", "фоп", "прат", "пат", "зат", "ат", "пп", "чп",
               "ао", "пао", "ип", "jsc", "pjsc", "prjsc", "ojsc", "cjsc"}
ALLOWED_SYMBOLS = set("•–—‘’“”„«»¿¡…€£№·™®©°×§")
PLACEHOLDER = re.compile(r"\[[^\[\]\n]{1,200}\]")
MONTH = (r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
         r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\b\.?")
NOW = (r"(?i:(?:present|présent|current|now|today|date|ongoing|heute|aujourd'hui|actual\w*|настоящ\w*"
       r"|сейчас|теперішн\w*|дотепер|тепер|нині|сьогодні)\b|наст\.)")
YEAR = r"(?<![/\w.])(?:19|20)\d{2}\b"
# "Mar 2019 – Jun 2023", "2016–2024", "Feb – Aug 2021", "2019 – Present" at the end of a line (a date
# line), a year to a month and year in any language ("Juni 2016 – Februar 2021"), an open range at the
# end of a date line ("| Mar 2021 –", "| 2021–"), never "2020 — now it serves" inside a sentence.
LONG_DASH_DATE = re.compile(rf"(?:\b{MONTH}[ \t\u00a0]*)?(?:{YEAR}|\b{MONTH})[ \t\u00a0]*[\u2010-\u2015\u2212][ \t\u00a0]*"
                            rf"(?:(?:\b{MONTH}[ \t\u00a0]*)?{YEAR}|\b{MONTH}|{NOW}[ \t\u00a0]*$)"
                            rf"|{YEAR[:-2]}[\u2010-\u2015\u2212]\d{{2}}\b(?![/.\d])"
                            rf"|{YEAR}[ \t\u00a0]*[\u2010-\u2015\u2212][ \t\u00a0]*[^\W\d_]{{3,}}\.?[ \t\u00a0]+{YEAR}"
                            r"(?![ \t\u00a0]*[^\W\d_])"
                            rf"|(?:\b{MONTH}[ \t\u00a0]*|(?:^|(?<=\|))[ \t\u00a0]*){YEAR}[ \t\u00a0]*"
                            r"[\u2010-\u2015\u2212][ \t\u00a0]*$", re.M)
SPACED = re.compile(r"(?<!\S)(?:[^\W\d_][ \t]+){4,}[^\W\d_](?!\S)")         # "S U M M A R Y"
MB = 1_000_000                                    # the stricter reading of "2 MB"
SIZE_WARN, SIZE_MAX = 2 * MB, 2.5 * MB            # LinkedIn takes uploads under 2 MB; Greenhouse reads up to 2.5 MB
WHITE, TINY = 0.9, 4                              # a fill this light (1 = white) and text under 4 pt are not seen
HIDDEN = {"white": "white or near-white", "tiny": "under 4 pt", "off-page": "outside the page"}
ECHO_WORDS = 5                                    # a run this long copied from the posting is a lift
WORD = re.compile(r"[^\W_](?:[\w+#'./-]*[\w+#])?")
PART = re.compile(r"[^\W_](?:[\w+#'./]*[\w+#])?")  # a word without its hyphens: "cross-functional" is 2 parts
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
    """A forbidden entry plus its bare parts: "Acme (NDA client)", "Acme - client", "Acme—client" and
    "Acme, Globex" are also checked as "Acme" and "Globex" (a comma inside a number, "7,300", splits
    nothing). What follows a dash is a note (never a
    hyphen: "Hewlett-Packard"), and a legal form is not part of the name: "Acme, Inc.", "Acme GmbH",
    "LLC Acme" and "ТОВ «Акме»" are also checked as "Acme" ("Акме")."""
    plain = re.split(r"\s+[-–—]\s+|\s*[–—]\s*", re.sub(r"\([^)]*\)", " ", term.split(" # ")[0]))[0]
    out = [term.strip()] if term.strip() else []
    for part in (plain, *re.split(r";|,(?!\d)|(?<!\d),", plain)):
        if only_legal_forms(part):                                     # "Pty Ltd" alone is no name, "7300" is a term
            continue
        for name in (part.strip(), without_legal_form(part)):
            if name and name not in out and re.sub(r"[\W_]+", "", name.casefold()) not in LEGAL_AFTER | LEGAL_FIRST:
                out.append(name)
    return out


def only_legal_forms(text):
    """True when the text holds nothing but legal forms and signs: "Pty Ltd", "GmbH & Co. KG", "S.à r.l."."""
    return all(re.sub(r"[\W_]+", "", word.casefold()) in LEGAL_AFTER | LEGAL_FIRST | {""}
               for word in LEGAL_WORDS.sub(" ", text).split())


def without_legal_form(name):
    """The name without the legal forms after it ("Tailspin Toys Inc.") or before it ("ТОВ Контосо"), and
    without the quotes and "&" around it ("Contoso & Co." is "Contoso"); "" when no letter is left."""
    def legal(word, forms):
        bare = re.sub(r"[\W_]+", "", word.casefold())
        return not bare or bare in forms
    words = LEGAL_WORDS.sub(" ", name).split()
    while words and legal(words[-1], LEGAL_AFTER):
        words.pop()
    while len(words) > 1 and legal(words[0], LEGAL_FIRST):
        words.pop(0)
    rest = " ".join(words).strip(" ,;:&«»\"“”„‟'‘’‚")
    return rest if re.search(r"[^\W\d_]", rest) else ""          # "Inc. 5000" is not "5000"


def norm(text):
    """Unify Unicode forms, dashes and quotes, drop invisible characters and collapse whitespace.
    Case is kept: short terms are case-sensitive."""
    text = unicodedata.normalize("NFKC", re.sub("[™®©℠]", " ", text))      # "Acme™" is not "AcmeTM"
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", text.translate(TRANSLATE))


def term_regex(term, plural=True):
    """Regex for one keyword alternative.

    - spaces, hyphens and underscores are interchangeable ("end-to-end" = "end to end",
      "woodgrove_bank_ui_kit" names Woodgrove Bank);
    - neighbours may not be letters, digits, "#" or "+", so "Java" does not match
      "JavaScript" and "C" does not match "C#" or "C++";
    - a term that starts with a symbol (".NET") may follow a word ("ASP.NET");
    - terms of up to 3 letters/digits are case-sensitive ("Go" is not "go-to-market") and do not
      touch "&" ("R" is not in "R&D");
    - an English plural ending is accepted ("design system" = "design systems", "content strategy" =
      "content strategies").
    """
    term = norm(term).strip()
    if not term:
        return None
    tokens = [re.escape(t) for t in re.split(r"[\s_-]+", term) if t]
    if not tokens:                                # "_" or "-" alone
        tokens = [re.escape(term)]
    body = r"[\s_-]+".join(tokens)
    if plural and re.search(r"[b-df-hj-np-tv-xz]y$", term, re.I):
        body = body[:-1] + ("(?:Y|IES)" if term[-1] == "Y" else "(?:y|ies)")   # short terms keep their case: "DRY"
    # [^\W_] is a letter or a digit: an underscore is a separator ("contoso_ui_kit" names Contoso)
    left = r"(?<![^\W_])(?<![#+])" if (term[0].isalnum() or term[0] == "_") else ""
    ends_word = term[-1].isalnum() or term[-1] == "_"
    tail = (r"(?:e?s)?" if plural and term[-1].isalpha() else "") + (r"(?![^\W_])(?![#+])" if ends_word else "")
    short = len(re.sub(r"[\W_]", "", term)) <= 3
    if short:
        left, tail = r"(?<!&)" + left, tail + r"(?!&)"
    return re.compile(left + body + tail, 0 if short else re.I)


def found(term, text, plural=True):
    return any((rx := term_regex(alt, plural)) and rx.search(text) for alt in term.split("|"))


def forbidden(term, text):
    """A forbidden term, also in its English plural ("REST API" in "REST APIs"), with or without the
    accents of its Latin letters ("Zürich" = "Zurich"), and a name of two or more words also when it is
    written as one, as in a domain, an e-mail or a handle ("woodgrovebank.example", "@WoodgroveBank").
    Terms of up to 3 letters/digits are found only as written."""
    plural = len(re.sub(r"[\W_]", "", term)) > 3
    for word, where in dict.fromkeys(((term, text), (unaccented(term), unaccented(text)))):
        if found(word, where, plural) or any(written_together(alt, where) for alt in word.split("|")):
            return True
    return False


@functools.lru_cache(maxsize=64)
def unaccented(text):
    """Latin letters without their accents ("Crédit" -> "Credit"); other scripts stay as they are."""
    if text.isascii():
        return text
    out = []
    for c in text:
        parts = unicodedata.normalize("NFD", c)
        out.append(parts[0] if len(parts) > 1 and parts[0].isascii() else c)
    return "".join(out)


def written_together(term, text):
    """A name of two or more words (5+ letters and digits in all) written as one: "woodgrovebank.example",
    "jane@woodgrovebank.example", "@WoodgroveBank", "WoodgroveBankAPI". A word that goes on in lower
    case is another word ("First Bank" is not in "firstbanking")."""
    words = re.findall(r"[^\W_]+", norm(term))
    if len(words) < 2 or len("".join(words)) < 5:
        return False
    body = re.escape("".join(words))
    return re.search(rf"(?<![^\W_])(?i:{body})(?:(?i:e?s))?(?=[\W_]|[A-Z]|$)", text) is not None


def rejoined(text):
    """Extracted text with the words that the PDF broke at a line end made whole again: "Con-" + "toso"
    (a soft hyphen) and a link, path or address cut anywhere ("example.com/contos" + "o-payments")."""
    def join(m):
        word = m.group(1)
        if re.search(r"[-\u00ad\u2010\u2011]$", word):
            return word[:-1]
        return word if re.search(r"[/@.]", word) else word + " "
    return re.sub(r"(\S*)\n", join, text)


def long_dash_dates(text):
    """Date ranges written with a Unicode dash, as the parser sees them ("2016–2024", "Mar 2019 – Present")."""
    return list(dict.fromkeys(" ".join(m.group(0).split()) for m in LONG_DASH_DATE.finditer(text)))


def words_of(text):
    return [w.casefold() for w in PART.findall(norm(text))]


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

    A hyphen inside a word counts as a space, so "cross-functional teams" in the draft matches
    "cross functional teams" in the posting and the other way round; the length is counted in the
    draft's own words ("state-of-the-art" is one).
    Tool lists, job titles and keyword strings are not lifts: a phrase is reported only when at
    least two of its words are neither function words nor words of the `known` terms
    (keywords, the target role, the company, and the "# heading" that opens a vacancy.md
    snapshot). Words inside a short quotation on one line are a reference, not a claim, and
    are not counted. A snapshot's own notes are left out (posting_body).
    """
    src = words_of(posting_body(source))
    grams = {tuple(src[i:i + size]) for i in range(len(src) - size + 1)}
    text = lines_norm(draft)
    marks, owner = [], []                         # the parts of the draft's words, and whose part each is
    for n, word in enumerate(WORD.finditer(text)):
        for part in PART.finditer(text, word.start(), word.end()):
            marks.append(part)
            owner.append(n)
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
        if len(set(owner[i:j])) >= size and len(own) >= 2 and phrase not in out:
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
    """Characters an ATS may turn into garbage. The punctuation of Chinese and Japanese text ("，", "。",
    "「」", full-width forms) is usual there, so a resume in those languages can pass."""
    return sorted({c for c in text if not (c.isalnum() or c.isspace() or 32 <= ord(c) < 127
                                           or c in ALLOWED_SYMBOLS
                                           or ((0x3000 <= ord(c) <= 0x30FF or 0xFF00 <= ord(c) <= 0xFFEF)
                                               and unicodedata.category(c).startswith("P")))})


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


def link_targets(reader):
    """Where the PDF's links lead, as pypdf reads them (pdfplumber misreads a target with a Latin-1
    "é"), with %-escapes undone: "%C3%A9tudes" and "acme%20bank" are read as the words they are."""
    out = []
    for page in reader.pages:
        notes = page.get("/Annots")
        for ref in (notes.get_object() if notes is not None else []):
            action = ref.get_object().get("/A")
            uri = action.get_object().get("/URI") if action is not None else None
            if uri is not None:
                out.append(unquote(uri.decode("latin-1") if isinstance(uri, bytes) else str(uri)))
    return out


def lightness(color, space=""):
    """How light a fill is, from 0 (black) to 1 (white), for a gray, RGB or CMYK colour; None when
    it cannot be told (a pattern, a spot or an indexed colour)."""
    if re.search(r"Separation|DeviceN|Indexed|Pattern|Lab", str(space or "")):
        return None
    if not isinstance(color, (tuple, list)) or not all(isinstance(v, (int, float)) for v in color):
        return None
    if len(color) == 1:
        return color[0]
    if len(color) == 3:
        return 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    if len(color) == 4:
        c, m, y, k = color
        return (1 - k) * (1 - 0.299 * c - 0.587 * m - 0.114 * y)
    return None


def hidden_text(pdf):
    """Text a parser reads but a person does not see (resume-rules.md forbids it): drawn white or
    near-white, under 4 pt, or outside the page. {"white" | "tiny" | "off-page": the text}."""
    from pdfplumber.utils import extract_text
    found = {}
    for page in pdf.pages:
        left, top, right, bottom = page.cropbox
        chars = {}
        for ch in page.chars:
            if ch["x1"] <= left or ch["x0"] >= right or ch["bottom"] <= top or ch["top"] >= bottom:
                why = "off-page"
            elif ch.get("upright", True) and ch["size"] < TINY:       # turned text has no usable size
                why = "tiny"
            elif (lightness(ch.get("non_stroking_color"), ch.get("ncs")) or 0) >= WHITE:
                why = "white"
            else:
                continue
            chars.setdefault(why, []).append(ch)
        for why, group in chars.items():
            found.setdefault(why, []).append(extract_text(group))
    texts = {why: " ".join(" ".join(parts).split()) for why, parts in found.items()}
    return {why: text for why, text in texts.items() if text}           # white spaces hide nothing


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


def years(text):
    """The four-digit years of a date text: "Jun 2016 - Feb 2021" -> {"2016", "2021"}."""
    return set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", "" if text is None else str(text)))


def compare_with_master(resume, master):
    """Titles, employers and dates must come from the master file unchanged. A translated
    job is compared through its "original" (the master's title, company and dates): it prints the
    same years as "original" and no "present" for a job that ended, and a job the master marks
    "(unconfirmed)" is refused, because the translation prints the fact without the marker."""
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
        elif src is not job and re.search(r"\(\s*unconfirmed\s*\)", " ".join(job_key(src)), re.I):
            problems.append(f'experience[{i}] "{src.get("title")}" at "{src.get("company")}" ({src.get("dates")}) '
                            'is marked "(unconfirmed)" in the master resume - confirm it with the user, or leave '
                            "the job out")
        elif src is not job and (years(job.get("dates")) != years(src.get("dates"))
                                  or (re.search(NOW, str(job.get("dates") or ""))
                                      and not re.search(NOW, str(src.get("dates") or "")))):
            problems.append(f'experience[{i}] prints the dates "{job.get("dates")}" for "{src.get("dates")}" in '
                            '"original" - a translation keeps the years of the master resume, and a job that '
                            'ended does not become current')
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
        links = link_targets(reader)
        with pdfplumber.open(pdf_path) as pdf:
            texts["pdfplumber"] = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
            used_fonts = {c.get("fontname", "") for pg in pdf.pages for c in pg.chars}
            invisible = hidden_text(pdf)
    except Exception as exc:                      # both parsers raise their own types for a damaged file
        sys.exit(f"error: {pdf_path.name} cannot be read as a PDF ({type(exc).__name__}) - rebuild it")

    problems = []
    meta = {k.lstrip("/"): str(v) for k, v in (reader.metadata or {}).items()
            if k in ("/Title", "/Author", "/Subject", "/Keywords")}
    size = pdf_path.stat().st_size
    report = {"file": str(pdf_path), "pages": len(reader.pages),
              "size_kb": size // 1024, "metadata": meta, "parsers": {}, "hidden_text": invisible}
    if report["pages"] > args.max_pages:
        problems.append(f"{report['pages']} pages (max {args.max_pages})")
    if size > SIZE_MAX:
        problems.append(f"the file is {size / MB:.2f} MB (max 2.5 MB) - some ATS (Greenhouse) do not read a "
                        "larger resume at all; rebuild it without images")
    if meta.get("Keywords"):
        problems.append("the PDF carries keyword metadata - keywords belong in the visible text only")

    # A PDF may declare a built-in font it never draws with; only fonts that set text count.
    not_embedded = [f for f in unembedded_fonts(reader)
                    if any(u == f or u.endswith("+" + f) for u in used_fonts)]
    if not_embedded:
        problems.append(f"fonts not embedded: {not_embedded} - text may be unreadable for an ATS; "
                        "rebuild with a TrueType font")
    if invisible:
        cut = {why: t if len(t) <= 80 else t[:77] + "..." for why, t in invisible.items()}
        shown = "; ".join(f'{HIDDEN[why]}: "{t}"' for why, t in cut.items())
        problems.append(f"hidden text ({shown}) - an ATS reads it but a person does not see it; remove it "
                        "(hidden keywords are not allowed)")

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
    # Both parsers: letters set apart by character spacing ("C O N T O S O" to pdfplumber) are one word to pypdf.
    if any(re.search(r"\(\s*unconfirmed\s*\)", norm(t), re.I) for t in texts.values()):
        problems.append('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out')

    if args.forbid:
        entries = [t for words in term_groups(load_json(args.forbid), args.forbid).values() for t in words]
        unseen = norm(" ; ".join([*meta.values(), *links]))        # goes out with the file too
        seen = [norm(form) for t in texts.values() for form in (t, rejoined(t))]   # "Con-" / "toso" at a line end
        hits, hidden = [], []
        for part in (p for entry in entries for p in bare_parts(entry)):
            if part not in hits and any(forbidden(part, t) for t in seen):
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
    if SIZE_WARN < size <= SIZE_MAX:
        warnings.append(f"{pdf_path.name} is {size / MB:.2f} MB - LinkedIn takes uploads under 2 MB; rebuild it "
                        "without images before it goes there")
    spaced = list(dict.fromkeys(" ".join(m.group(0).split()) for t in texts.values() for m in SPACED.finditer(t)))
    if spaced:
        warnings.append(f"letter-spaced text {spaced[:5]} - parsers read single letters, not the word, so an ATS "
                        "does not find it; write the word without the spaces (the kit's build_resume.py does not "
                        "space letters out)")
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
