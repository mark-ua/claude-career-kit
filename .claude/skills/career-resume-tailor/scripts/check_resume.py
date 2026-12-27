#!/usr/bin/env python3
"""ATS and truth check for a built resume PDF.

Structural checks (what a parser will "see"): page count, file size (over 2.5 MB some ATS,
Greenhouse among them, do not read a resume), text extraction with two independent parsers,
unreadable glyphs, embedded fonts, hidden text (white or near-white, under 4 pt or outside the
page: a parser reads it, a person does not see it), section headings and their order, unusual
characters, an e-mail address, no keyword metadata, no [placeholder] left over from a template
or a profile review plan, no "(unconfirmed)" marker.
Truth checks: forbidden terms (things the candidate must not claim or disclose); with --resume,
that the PDF shows what that JSON says and nothing else, its links and its title included (a PDF
that was not built again after a correction still prints the old text; in a PDF of another program
only the texts of the JSON are looked for); with --master, job titles / employers / dates,
education and certificates as the master resume has them, and nothing that the master resume marks
"(unconfirmed)" printed without that marker.
Information only: keyword coverage against the vacancy.
Warnings (do not fail the check, each one is looked at): a date range joined by a long dash
("Mar 2019 – Jun 2023"; some ATS imports, Workday among them, split ranges only on "-" and
drop such dates), a file over 2 MB (LinkedIn takes uploads under 2 MB), 5+ letters spaced out
("S U M M A R Y"; parsers read single letters, not the word), a last page less than a third full,
and with --vacancy, phrases of 5+ words copied from the posting into the resume or into the
--letter files ("echo"; a recruiter who finds their own sentences reads the application as
generated from the posting). With --master also: numbers, skills, contacts and languages that the master
resume does not hold (each one needs a source), a certificate that has expired, a remark such as "(expired)" or
"(not completed)" that the resume leaves out, a word that may be an "(unconfirmed)" fact, and another
title or employer printed through "original" in a resume that does not look translated.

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
               printed dates keep the years of "original"). An education entry or a
               certificate can have such an "original" too; without one it is a warning in a
               translated resume, since its words cannot be compared.

Missing keywords are reported, not failed: a keyword the candidate cannot honestly
claim must stay missing. Exit code 1 on structural or truth problems.
Side effect: writes <resume>.extracted.txt next to the PDF.
"""
import argparse
import copy
import datetime as dt
import functools
import itertools
import json
import re
import sys
import textwrap
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

sys.dont_write_bytecode = True                    # no __pycache__ inside the skill folders
sys.path.insert(0, str(Path(__file__).resolve().parent))      # build_resume.py, for only_in_pdf()

LABELS = {"summary": "Summary", "skills": "Skills", "experience": "Professional Experience",
          "projects": "Projects", "education": "Education", "certifications": "Certifications",
          "languages": "Languages"}
REQUIRED = ("skills", "experience")
LEGAL = {"inc", "llc", "ltd", "gmbh", "corp", "corporation", "co", "limited", "sa", "ag", "bv", "plc", "ab", "oy",
         "srl", "тов", "jsc", "pjsc", "prjsc", "ojsc", "cjsc"}
# Legal forms that only follow a name ("Contoso Pty Ltd", "Fabrikam GmbH & Co. KG"): never taken out of the middle
# of a name, since some are words too ("AS", "SL"). outbox.py and export_kit.py follow this table.
LEGAL_AFTER = LEGAL | {"llp", "lp", "kg", "pty", "nv", "spa", "sl", "sas", "sarl", "sro", "oyj", "as", "aps", "kft",
                       "zrt", "doo", "uab", "sia", "ou", "oü", "pvt", "pte", "bhd", "kk", "og", "ohg"}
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
WORD = re.compile(r"[^\W_](?:[\w+#'./&-]*[\w+#])?")             # "S&OP" and "P&L" are one word
PART = re.compile(r"[^\W_](?:[\w+#'./&]*[\w+#])?")  # a word without its hyphens: "cross-functional" is 2 parts
STOP = set("""a an the and or nor but of to in on at by for from with without into onto over under
via per as is are was were be been being am this that these those it its our your their my we you they
i me us them who whom which what where when how will would can could should may might must do does did
have has had not no so than then there here also all any each every both such own same other more most
very just only across within about after before during through while if new etc
і й та в у з із зі на до для що як це а але чи по від при про за під над між щоб
и во с со к ко что как это но или от о об между чтобы""".split())
UNCONFIRMED = re.compile(r"\(\s*unconfirmed\s*\)", re.I)
# Scripts without spaces between the words (Thai, Lao, Burmese, Khmer, Chinese, Japanese), and Korean, which glues its
# particles to a name: such a letter beside a term does not make it a part of a longer word.
UNSPACED = ("\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
            "\uf900-\ufaff\U00020000-\U0003ffff")
LETTER = rf"[^\W_{UNSPACED}]"                      # a letter or digit of any other script
CYRILLIC = "а-яёіїєґў"
CASE_ENDING = ("(?:ами|ями|ові|еві|єві|ого|его|ому|ему|ими|ыми|ою|ею|єю|ом|ем|єм|ам|ям|ах|ях|ов|ев|ів|їв|ей|ой|ий|ій|ый"
               "|ої|ьої|їй|ього|ьому|ьою|им|ім|ым|их|іх|ых|ую|юю|ая|яя|ое|ее|ые|ие|ью|а|я|у|ю|е|є|и|і|ї|о|ы|й|ь)?")
HARD = "а|у|ом|ові|і|и|ы|е|ів|ов|ам|ами|ах|ою|ой"                                      # endings of a noun
SOFT = "я|ю|ем|єм|ём|ом|еві|єві|і|ї|и|е|ів|їв|ев|ям|ями|ях|ею|єю"
NUMBER = re.compile(r"(?<![\w.,])\d+(?:[ ,.\u00a0\u202f]\d{3}(?!\d))*(?:[.,]\d+)?")
EXPIRED = re.compile(r"[,;]?\s*\bexpired\b[^(),;]*", re.I)
REMARK = re.compile(r"\bexpired\b|\b(?:not|never|un)[ -]?(?:yet )?(?:completed|finished|graduated)\b|\bincomplete\b"
                    r"|\bexpected\b|\bin progress\b|\bpending\b|\bdropped out\b", re.I)
# An e-mail address, with all that belongs to it: "jane&roe@example.com" is not "roe@example.com". Quotes in front are no part of it.
MAIL = re.compile(r"(?<![\w.+'&-])[.+'&-]*(\w[\w.+'&-]*@[\w-]+(?:\.[\w-]+)+)")
# The same with every other sign in front, up to a space or a sign that no address has there: "jane/roe@example.com" may be one address,
# or a word and an address.
APART = r'\s@()<>\[\],;:|"«»“-„'
WHOLE_MAIL = re.compile(rf"""(?:(?<![^{APART}])(?<!")[^\w{APART}]*|(?<="))(\w[^{APART}]*@[\w-]+(?:\.[\w-]+)+)""")
KEYBOARD = str.maketrans({**dict.fromkeys("‘’ʼ", "'"), **dict.fromkeys("‐‑", "-")})
YEARS_OF = re.compile(r"\+?[ \u00a0-]*(?:years?|yrs?|рок\w*|рік|лет|год\w*|jahr\w*|ans?|años?|lat|let)\b", re.I)
FACTS = {"education": (("degree", "school"), ("dates",)), "certifications": (("name", "issuer"), ("year", "issued"))}
TRANSLATE = str.maketrans({"–": "-", "—": "-", "‑": "-", "‐": "-",
                           "‘": "'", "’": "'", "\u02bc": "'", "“": '"', "”": '"', " ": " "})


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
    hyphen: "Litware-Adatum"), and a legal form is not part of the name: "Acme, Inc.", "Acme GmbH",
    "LLC Acme" and "ТОВ «Акме»" are also checked as "Acme" ("Акме")."""
    plain = re.split(r"\s+[-–—]\s+|\s*[–—]\s*", re.sub(r"\([^)]*\)", " ", term.split(" # ")[0]))[0]
    out = [term.strip()] if term.strip() else []
    if plain.strip() and plain.strip() != term.strip() and len(plain.split()) == 1 and only_legal_forms(plain):
        out.append(plain.strip())                 # "JSC (client, NDA)": here the one word is the name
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
      "content strategies");
    - a Chinese, Japanese, Korean or Thai letter beside the term is no part of its word, so a name is found in
      the middle of such a sentence.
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
    # LETTER is a letter or a digit: an underscore is a separator ("contoso_ui_kit" names Contoso)
    left = rf"(?<!{LETTER})(?<![#+])" if (term[0].isalnum() or term[0] == "_") and not unspaced(term[0]) else ""
    ends_word = (term[-1].isalnum() or term[-1] == "_") and not unspaced(term[-1])
    tail = (r"(?:e?s)?" if plural and term[-1].isalpha() else "") + (rf"(?!{LETTER})(?![#+])" if ends_word else "")
    short = len(re.sub(r"[\W_]", "", term)) <= 3
    if short:
        left, tail = r"(?<!&)" + left, tail + r"(?!&)"
    return re.compile(left + body + tail, 0 if short else re.I)


def unspaced(char):
    return re.match(f"[{UNSPACED}]", char) is not None


def found(term, text, plural=True):
    return any((rx := term_regex(alt, plural)) and rx.search(text) for alt in term.split("|"))


def forbidden(term, text):
    """A forbidden term, also in its English plural ("REST API" in "REST APIs"), with or without the
    accents of its Latin letters ("Zürich" = "Zurich"), and a name of two or more words also when it is
    written as one, as in a domain, an e-mail or a handle ("woodgrovebank.example", "@WoodgroveBank").
    A name in Cyrillic letters is also found in its other cases ("Нортвінд" in "для Нортвінда").
    Terms of up to 3 letters/digits are found only as written."""
    plural = len(re.sub(r"[\W_]", "", term)) > 3
    pairs = [(term, text), (unaccented(term), unaccented(text))]
    if plural:                                    # "work#contoso", "contoso+app": these signs can stand between words, too
        pairs += [(word, re.sub(r"[#+](?=[^\W_])", " ", where)) for word, where in pairs]
    for word, where in dict.fromkeys(pairs):
        if found(word, where, plural) or any(written_together(alt, where) for alt in word.split("|")):
            return True
    return any(declined(alt, text) for alt in term.split("|"))


def cases(word):
    """A regex for a Cyrillic word in its cases: its beginning with an ending, and what a case changes inside the word -
    k to ts ("Вудгровка" in "у Вудгровці"), a vowel that goes ("Вудгранок" in "до Вудгранку"), i to o or e ("Фабрікіл" in
    "для Фабрікола"), and a last y ("Норвудій" in "для Норвудія")."""
    vowels, end = "аеиоуыэюяіїєё", word[-2:].lower()
    bare = re.sub(f"(?:[иіїыо]й|ая|яя|[{vowels}йь])$", "", word, flags=re.I)
    out = [re.escape(bare) + CASE_ENDING]
    soft = {"к": "ц", "г": "з", "х": "с"}.get(bare[-1:].lower())
    if soft:
        out.append(re.escape(bare[:-1]) + soft + "[іїе]")
    lost = re.fullmatch(f"(.*[^{vowels}ь])[оеєё]([кцнрл])(ь?)", word, re.I)
    if lost and lost[2].lower() in "кц":          # "Вудгранок", "Новгравець", also "Вудгрілець" - "Вудгрільця"
        out.append(re.escape(lost[1]) + "ь?" + lost[2] + f"(?:{HARD}|{SOFT})")
    elif lost:                                    # "Норквітер" - "Норквітру"
        out.append(re.escape(lost[1]) + lost[2] + f"(?:{SOFT if lost[3] else HARD})")
    closed = re.fullmatch(f"(.+)([ії])([^{vowels}ьй]{{1,2}})(ь?)", word, re.I)
    if closed:
        out.append(re.escape(closed[1]) + ("[ое]" if closed[2].lower() == "і" else "є") + closed[3]
                   + f"(?:{SOFT if closed[4] else HARD})")
    if end[-1:] == "й":
        out.append(re.escape(word[:-1]) + f"(?:{SOFT})")
        changed = {"ій": "о", "ей": "['ь]"}.get(end)
        if changed:
            out.append(re.escape(word[:-2]) + changed + f"(?:{SOFT})")
    return "(?:" + "|".join(out) + ")"


def declined(term, text):
    """A Ukrainian, Russian or Belarusian name in another case: "Вудгроув Банк" in "для Вудгроув Банку", "Цова Вежа" in
    "для Цової Вежі" - most cases, not all: "Вудколір" in "Вудкольору" is not found. Only a name of one word with five
    letters or more, or of several with seven, and only with the endings of a case: "Атлант" is not in "Атлантик". A name keeps its capital letter in every case, so for a name of
    one word small letters are another word: "Метро" is not in "100 метрів"."""
    words = re.findall(r"[^\W_]+(?:'[^\W_]+)*", norm(term))
    if (not any(re.fullmatch(f"[{CYRILLIC}']+", w, re.I) for w in words)
            or sum(map(len, words)) < (5 if len(words) == 1 else 7)):
        return False
    parts = [cases(w) if len(w) >= (3 if len(words) > 1 else 5) and re.fullmatch(f"[{CYRILLIC}']+", w, re.I) else re.escape(w)
             for w in words]
    name = r"[\W_]+".join(parts)
    named = len(words) == 1 and term != term.lower()       # a term in small letters is a word: any spelling counts
    return any(not named or hit.group() != hit.group().lower()
               for hit in re.finditer(rf"(?<!{LETTER}){name}(?!{LETTER})", norm(text), re.I))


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
    return re.search(rf"(?<!{LETTER})(?i:{body})(?:(?i:e?s))?(?=[\W_{UNSPACED}]|[A-Z]|$)", text) is not None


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
NOTE_LINE = re.compile(r"^\s*(?:[-*]\s+)?(?:url|source|read|date read|found through|published|posted|card|salary|format|contact"
                       r"|location|company|region|title|also seen on|snapshot|note|notes)\s*:.*$", re.I)
OUR_NOTE = re.compile(r"candidate\.md|master-resume|seen\.json", re.I)
POSTING_WORDS = 20                                # a snapshot with fewer words holds no posting to compare with


def posting_body(source):
    """A vacancy.md snapshot without what the kit wrote into it: the block of "- ..." and
    "URL: ..." lines right under the "# heading" (up to the first blank or other line), and
    any line that names the kit's files (the candidate's own facts are not the posting's words). When
    nearly nothing is left that way, the "- ..." lines were the posting's own: then only the "URL: ..."
    lines go."""
    lines, out, n = source.splitlines(), [], 0
    if lines and lines[0].lstrip().startswith("#"):
        out.append(lines[0])
        n = 1
        while n < len(lines) and not lines[n].strip():
            n += 1
        while n < len(lines) and lines[n].strip() and HEADER_KEY.match(lines[n]):
            n += 1                                # the snapshot's own notes
    out += [line for line in lines[n:] if not OUR_NOTE.search(line)]
    if n > 1 and len(words_of("\n".join(out[1:]))) < POSTING_WORDS:
        out = [lines[0]] + [line for line in lines[1:] if not OUR_NOTE.search(line) and not NOTE_LINE.match(line)]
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
    "「」", full-width forms) is usual there, and so are the signs of Hebrew, Arabic, Hindi, Thai and other scripts (vowels,
    tones, "،", "।", the joiner of Persian), so a resume in those languages can pass."""
    def usual(c):
        kind, code = unicodedata.category(c), ord(c)
        return (kind[0] == "P" and (0x3000 <= code <= 0x30FF or 0xFF00 <= code <= 0xFFEF)
                or kind[0] in "MP" and 0x370 <= code < 0x2000 and not unicodedata.name(c, "").startswith("COMBINING")
                or c in "\u200c\u200d" and re.search("[\u0590-\u0fff]", text) is not None)
    return sorted({c for c in text if not (c.isalnum() or c.isspace() or 32 <= ord(c) < 127 or c in ALLOWED_SYMBOLS or usual(c))})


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


def annotations(reader):
    """The links, comments and fields on the pages; an entry of the list can be empty."""
    for page in reader.pages:
        listed = page["/Annots"] if "/Annots" in page else []
        for ref in listed if isinstance(listed, list) else []:
            note = ref.get_object()
            if isinstance(note, dict):
                yield note


def pdf_targets(item, out, depth=0):
    """Where a PDF action leads - a web address, or a file for /GoToR, /Launch, /SubmitForm and the like - following
    /Next, a /Win launch and a file specification."""
    item = item.get_object() if hasattr(item, "get_object") else item
    if depth > 20 or item is None:
        return
    if hasattr(item, "get_data"):                 # a script can be written as a stream
        item = item.get_data()
    if type(item).__name__ == "NameObject":       # "/XYZ", "/Fit": a place on a page
        return
    if isinstance(item, (str, bytes)):
        out.append(item.decode("latin-1") if isinstance(item, bytes) else str(item))
    elif isinstance(item, list):
        for part in item:
            pdf_targets(part, out, depth + 1)
    elif isinstance(item, dict):
        for key in ("/URI", "/F", "/UF", "/DOS", "/Mac", "/Unix", "/Win", "/JS", "/Next"):
            if item.get(key) is not None:
                pdf_targets(item[key], out, depth + 1)


def pdf_actions(triggers, out):
    """pdf_targets() of each action in an /AA dictionary (the actions on opening, closing, printing ...)."""
    triggers = triggers.get_object() if hasattr(triggers, "get_object") else triggers
    for action in (triggers.values() if isinstance(triggers, dict) else []):
        pdf_targets(action, out)


def link_targets(reader):
    """Where the PDF's links lead, sign by sign, as pypdf reads them (pdfplumber misreads a target with a Latin-1 "é"); then what else the
    file opens: a second action behind a link, one for the opening of the file or of a page."""
    clicks, others, root = [], [], reader.trailer["/Root"].get_object()
    for note in annotations(reader):
        action = note["/A"] if "/A" in note else {}
        if isinstance(action, dict):
            pdf_targets(action.get("/URI"), clicks)
            pdf_targets({key: action[key] for key in action if key != "/URI"}, others)
        pdf_actions(note.get("/AA"), others)
    pdf_targets(root.get("/OpenAction"), others)
    for item in (root, *reader.pages):
        pdf_actions(item.get("/AA"), others)
    return clicks + others


def added_notes(reader):
    """What another program has put on the pages: a typed text, a comment, a highlight, a form field. The builder writes
    links only, and no parser reads the others as text of the page."""
    out = []
    for note in annotations(reader):
        if note.get("/Subtype") not in ("/Link", "/Popup"):
            said = " ".join(str(note.get(key) or "") for key in ("/Contents", "/V"))
            out.append(" ".join(said.split()) or str(note.get("/Subtype", "?")).lstrip("/"))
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
        forms = [label.upper()]
        if any(unicodedata.bidirectional(c) in ("R", "AL") for c in label):      # pypdf turns such a line round
            forms.append(label.upper()[::-1])
        m = re.search(rf"^[ \t]*(?:{'|'.join(map(re.escape, forms))})[ \t]*$", text, re.M)   # a heading is a whole line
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


def field(value):
    """A field as text, the way two files may write one thing: Unicode forms, dashes, quotes and white space count for
    nothing."""
    return re.sub(r"\s*-\s*", "-", norm("" if value is None else str(value)).strip())


def items_of(data, section):
    """(number, entry) of each entry that a section of a resume JSON prints."""
    items = data.get(section) if isinstance(data, dict) else None
    return [(i, e) for i, e in enumerate(items if isinstance(items, list) else [], 1)
            if isinstance(e, dict) and e.get("include", True)]


# Words of English headings: "Work Experience" or "Key skills" instead of the kit's own heading makes no translation.
HEADING_WORDS = STOP | set("""
abilities about academic achievement achievements additional areas awards background career certificate
certificates certification certifications chronology college commercial companies competence competences
competencies core course courses credentials degree degrees details development education educational employers
employment executive experience experiences expertise focus further get had highlight highlights history industry
interests job jobs journey key knowledge known language languages learning licences licenses made main objective
other overview personal places portfolio positions previous professional profile project projects qualification
qualifications recent relevant roles school schooling schools selected side skill skills spoken stack statement
story strengths studies summary tech technical technologies technology timeline tool toolbox toolkit tools training
trainings university what where work worked working works years
""".split())


def translated(resume):
    """Whether the resume says that it is a translation of the master file: its headings in another language, a name
    that differs from the master's, or a title in another script than its "original"."""
    meta = resume.get("meta") if isinstance(resume.get("meta"), dict) else {}
    labels = meta.get("labels") if isinstance(meta.get("labels"), dict) else {}
    foreign = {w for v in labels.values() for w in re.findall(r"[^\W\d_]+", field(v).casefold())} - HEADING_WORDS
    return (field(meta.get("original_name")) not in ("", field(resume.get("name"))) or bool(foreign)
            or any(cyrillic(job.get("title")) != cyrillic(job["original"].get("title"))
                   for job in jobs(resume) if isinstance(job.get("original"), dict)))


def cyrillic(text):
    return re.search(f"[{CYRILLIC}]", field(text).casefold()) is not None


def same_date(mine, known):
    """A date may be left out or printed shorter - one of its years, or both ("2016", "2012-2016" or "2012-16" for
    "Sep 2012 - Jun 2016"), or a day without its end ("2016-05" for "2016-05-15") - never changed or turned round."""
    def whole(m):                                 # "2012-16" is "2012-2016", "1998-02" is "1998-2002"
        end = m[1][:2] + m[2]
        return f"{m[1]}-{end if end > m[1] else int(end) + 100}"

    if not mine or mine == known or re.fullmatch(r"\d{4}-\d{2}", mine) and re.fullmatch(mine + r"-\d{2}", known):
        return True
    known = re.sub(r"(?<!\d)((?:19|20)\d{2})-(1[3-9]|[2-9]\d)(?!\d)", whole, known)        # "2016-02" there may be a month
    known_years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", known)
    mine = re.sub(r"((?:19|20)\d{2})-(\d{2})", whole, mine) if re.fullmatch(r"\d{4}-\d{2}", mine) else mine
    if re.fullmatch(r"(?:19|20)\d{2}", mine):
        return mine in known_years
    return re.fullmatch(r"(?:19|20)\d{2}-(?:19|20)\d{2}", mine) is not None and mine.split("-") == known_years


def facts_not_in_master(resume, master):
    """(problems, warnings): education and certificates the resume prints and the master file does not hold. They are
    checked facts like a job title: a field may be left out, but not say something else."""
    problems, warnings = [], []
    for section, (names, dates) in FACTS.items():
        def said(entry):                          # "(CPIM, expired Feb 2019)" is an honest remark, not another certificate
            texts = [re.sub(r"\(\s*\)", "", EXPIRED.sub("", field(entry.get(n)))).strip() for n in names]
            return texts, next((field(entry[d]) for d in dates if entry.get(d)), "")

        def remarks(entry):                       # what the master says against the entry: it goes along with it
            text = " ".join(field(entry.get(n)) for n in (*names, *dates))
            day = next((field(entry[d]) for d in dates if entry.get(d)), "")
            return [m.group(0) for m in (REMARK.search(text), re.search(NOW, day)) if m]

        entries = [e for e in (master.get(section) or []) if isinstance(e, dict)]
        known = [said(e) for e in entries]
        for i, entry in items_of(resume, section):
            original = entry.get("original")
            mine, date = said(original if isinstance(original, dict) else entry)

            def held(plain=lambda text: text):
                return [e for e, (theirs, day) in zip(entries, known)
                        if all(not m or m == plain(k) for m, k in zip(mine, theirs)) and same_date(date, plain(day))]

            what = f'{section}[{i}] "{" - ".join(filter(None, mine))}"' + (f" ({date})" if date else "")
            shown = next((field(entry[d]) for d in dates if entry.get(d)), "")
            if isinstance(original, dict) and held():     # an "original" without a date: the master's own counts
                its_years = years(date) or {y for e in held() for d in dates for y in years(field(e.get(d)))}
                if years(shown) - its_years:
                    problems.append(f'{what} is printed with "{shown}" - a translation keeps the years of its "original"')

            def in_doubt(e):                      # the master marks a field of it that the resume prints
                day = next((field(e[d]) for d in dates if e.get(d)), "")
                return [text for text in (*(field(e.get(n)) for n in names if field(entry.get(n))), day if shown else "")
                        if UNCONFIRMED.search(text)]

            if held() and all(in_doubt(e) for e in held()):
                problems.append(f'{what}: the master resume says "{in_doubt(held()[0])[0]}" - confirm it with the user, or '
                                "leave it out")
                continue
            if held():
                found_remarks = [remarks(e) for e in held()]
                if all(found_remarks) and not remarks(original if isinstance(original, dict) else entry):
                    warnings.append(f'{what}: the master resume says "{found_remarks[0][0]}" about it and the resume '
                                    "does not - keep the remark, or ask the user whether it still holds")
                continue
            if held(lambda text: field(UNCONFIRMED.sub(" ", text))):
                problems.append(f'{what} is marked "(unconfirmed)" in the master resume - confirm it with the user, or '
                                "leave it out")
            elif translated(resume) and not isinstance(original, dict):
                warnings.append(f"{what} is not in the master resume in these words - give the entry an \"original\" with "
                                "the master's words, so that the translation can be checked")
            else:
                problems.append(f"{what} is not in the master resume - copy it from there as it stands, or let the user "
                                "confirm it and add it there first (write protocol of career-setup)")
    return problems, warnings


def strings_of(value, skip=()):
    """[(key, text)] of a resume JSON: every text and number in it, without meta, remarks, links, IDs and `skip`."""
    out = []

    def walk(key, value):
        if isinstance(value, dict):
            for k, v in value.items():
                if k not in ("meta", "note", "notes", "link", "url", "credential_id", *skip):
                    walk(k, v)
        elif isinstance(value, list):
            for v in value:
                walk(key, v)
        elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
            out.append((key, str(value)))
    walk("", value)
    return out


def listed(text):
    """The items of a comma list: "SQL (joins, windows), Excel" are two."""
    return [item.strip() for item in re.split(r"[,;](?![^()]*\))", text) if item.strip()]


# The keys that build_resume.py prints; any other ("tags", an education entry's "location") is ignored there and here.
PRINTED = {"contact": ("text",), "skills": ("label", "items"),
           "experience": ("title", "company", "location", "dates", "intro", "bullets"),
           "projects": ("name", "dates", "description", "bullets"), "education": ("degree", "school", "dates"),
           "certifications": ("name", "issuer", "issued", "year")}


def printed_parts(data, skip=()):
    """Every text the resume prints, without the entries that it leaves out and the keys that the builder ignores."""
    kept = {}
    for section, value in data.items():
        if section in PRINTED and isinstance(value, list):
            value = [{k: v for k, v in e.items() if k in PRINTED[section]} if isinstance(e, dict) else e
                     for e in value if not (isinstance(e, dict) and not e.get("include", True))]
        if section in ("name", "headline", "summary", "languages", *PRINTED):
            kept[section] = value
    return strings_of(kept, skip)


def marked_facts(master):
    """(marked, sure): the pieces of the master file with the marker "(unconfirmed)" - a skill, a language, or the
    sentence before the marker - as (key, text), and the text of all the others."""
    marked, sure = [], []
    for key, text in strings_of(master, ("education", "certifications")):     # those two: facts_not_in_master()
        text = re.sub(r"([.;!?])\s*(\(\s*unconfirmed\s*\))", r" \2\1", text, flags=re.I)   # "... by 35%. (unconfirmed)"
        for piece in listed(text) if key in ("items", "skills", "languages") else re.split(r"(?<=[.;!?])\s+", text):
            plain = field(UNCONFIRMED.sub(" ", piece)).strip(" .;")
            if UNCONFIRMED.search(piece):
                marked.append((key, plain))
            else:
                sure.append(plain)
    return list(dict.fromkeys(marked)), "\n".join(sure)


def department(text):
    """"R & D" is "R&D", and no R."""
    return re.sub(r"\bR ?& ?D\b", "R&D", text)


def standing(piece, text):
    """How a piece of the master file stands in a text: "yes", "perhaps" or "". More than one word, a date or a word
    with a hyphen: in any case. One word can be an ordinary word too: "Go" is not in "go live", "R" not in "R&D", "C"
    not in "C++". A longer one in small letters ("make decisions" for "Make") is a perhaps, and so is a short one that
    begins a sentence ("Make plans", "Go live") or a compound ("Go-to-market", "C-level")."""
    piece = field(piece)                          # "2019 - 2020" is "2019-2020"
    if re.search(r"[\s\d-]", piece):
        return "yes" if re.search(rf"(?<!{LETTER}){re.escape(piece.casefold())}(?!{LETTER})", field(text).casefold()) else ""
    letters = len(re.sub(r"[\W_]", "", piece))
    one = letters == 1                            # "HTML&CSS" holds CSS, "R&D" and "C++" no R and no C - "R&Python" does
    rx = re.compile((r"(?<![&+#])" if one else "") + rf"(?<!{LETTER}){re.escape(piece)}(?!{LETTER})"
                    + (r"(?![&+#])" if one else ""), 0 if letters <= 3 else re.I)
    best = ""
    for line in text.split("\n"):
        line = norm(line)
        if one:
            line = department(line)
            line = re.sub(rf"(?<={LETTER}{{3}})[&+](?={LETTER})|(?<={LETTER})[&+](?={LETTER}{{3}})", " ", line)
        for hit in rx.finditer(line):
            before, after = line[:hit.start()], line[hit.end():]
            opens = re.search(r"(?:^|[.;!?]\s)[\"'(«]*$", before) and after[:1] == " " and after[1:2].islower()
            compound = re.match(r"-[^\W_]", after) or re.search(r"[^\W_]-$", before)
            if not (letters <= 4 and opens or letters <= 3 and compound
                    or hit.group() == hit.group().lower() != piece):
                return "yes"
            best = "perhaps"
    return best


def unconfirmed_facts(resume, master):
    """What the master file marks "(unconfirmed)" and the resume prints without the marker: a skill, a language, or
    the sentence before the marker, word for word. A reworded sentence is the reviewer's to find."""
    return [piece for piece, level in unconfirmed_finds(resume, master) if level == "yes"]


def unconfirmed_doubts(resume, master):
    """The same where only a look can tell: the word may be an ordinary one, or perhaps only the level or the detail in
    brackets is unconfirmed ("German (B1)" in the master file, "German (B2)" here)."""
    return [piece for piece, level in unconfirmed_finds(resume, master) if level == "perhaps"]


def unconfirmed_finds(resume, master):
    """[(piece, "yes" or "perhaps")] for unconfirmed_facts() and unconfirmed_doubts()."""
    marked, sure = marked_facts(master)
    contact = "\n".join("| " + text for _, text in printed_parts({"contact": resume.get("contact")}))
    parts = printed_parts({k: v for k, v in resume.items() if k not in ("name", "contact")})     # "Jane C. Roe" is no C
    sentences = ("summary", "intro", "description", "bullets")
    mine = "\n".join(text if key in sentences else "| " + text for key, text in parts)     # "| ": no sentence begins
    items = [field(item) for key, text in parts if key in ("items", "languages")
             for part in re.split(r"\s[|·•]\s", text) for item in listed(part)]

    def name_of(piece):                           # "German" for "German (B1)", "German B1" and "German: native"
        return re.split(r"\s*[(:]|[\s-]+(?:[ABC][12]\b|native\b|fluent\b)", piece)[0].strip()

    out = []
    for key, piece in marked:
        if not piece:
            continue
        if piece.casefold() in {i.casefold() for i in items}:
            level = "yes"                         # an item of its own, in whatever letters
        else:
            level = standing(piece, f"{contact}\n{mine}" if key == "text" else mine)     # "text": a contact of the master
        elsewhere = standing(piece, sure)         # without the marker
        if level and not elsewhere:
            out.append((piece, level))
        elif level == "yes" and elsewhere == "perhaps":
            out.append((piece, "perhaps"))
        elif not level and key in ("items", "skills", "languages"):
            name = name_of(piece)
            if name and any(name_of(i).casefold() == name.casefold() for i in items) and not standing(name, sure):
                out.append((piece, "perhaps"))
    def bare(text):
        return field(UNCONFIRMED.sub(" ", field(text)))

    def entries(section):
        return [e for e in master.get(section) or [] if isinstance(e, dict)]

    # "2019" for "2019 - 2020 (unconfirmed)": the mark stands behind. A project under another name can only be a doubt.
    def span(day):                                # the years from the first to the last one of a date
        some = sorted(map(int, years(day)))
        return set(range(some[0], some[-1] + 1)) if some else set()

    known = [(bare(p.get("name")).casefold(), field(p.get("dates"))) for p in entries("projects")]
    for _, project in items_of(resume, "projects"):
        shown, name = field(project.get("dates")), field(project.get("name")).casefold()
        same = [day for title, day in known if title == name]
        near = (same or [day for _, day in known if years(day) & years(shown)]
                or [day for _, day in known if span(day) & span(shown)])
        if shown and near and all(UNCONFIRMED.search(day) for day in near):
            out.append((bare(near[0]), "yes" if same else "perhaps"))
    # A marked degree or certificate that comes in as a word of the summary or as a skill, also by its short name:
    # "QPIM" of "Certified Planner (QPIM)".
    prose = "\n".join("| " + text for key, text in printed_parts({k: v for k, v in resume.items() if k not in (
        "name", "contact", "education", "certifications")}))
    for section, (names, _) in FACTS.items():
        titles = [field(e.get(names[0])) for e in entries(section)]
        confirmed = [title for title in titles if title and not UNCONFIRMED.search(title)]
        plain, rest = "\n".join(confirmed), prose        # rest: without the confirmed titles, which may hold a marked one
        for title in sorted(confirmed, key=len, reverse=True):
            rest = re.sub(re.escape(title), " ", rest, flags=re.I)
        for title in (bare(title) for title in titles if UNCONFIRMED.search(title)):
            whole = standing(title, rest) == "yes" and not standing(title, sure)
            if whole or any(standing(short, prose) == "yes" and not standing(short, f"{plain}\n{sure}")
                            for short in re.findall(r"\(([A-Z][A-Z\d+-]{2,})\)", title)):         # not "(UK)"
                out.append((title, "perhaps"))
    surely = {piece for piece, level in out if level == "yes"}
    return [one for one in dict.fromkeys(out) if one[1] == "yes" or one[0] not in surely]


def numbers_not_in_master(resume, master):
    """Figures that the resume prints and the master file does not hold. A count of years that the dates allow
    ("9 years") is none of them."""
    def figures(texts):
        for text in texts:                        # "03.2021", "15/03/2021": the day and the month of a date
            text = re.sub(r"(?<![\d.,/])(?:\d{1,2}[./]){1,2}(?=(?:19|20)\d{2}(?!\d))", "", text)
            for m in NUMBER.finditer(text):
                figure = re.sub(r"[ ,.\u00a0\u202f](?=\d{3}(?!\d))", "", m.group(0)).replace(",", ".")
                yield figure, m.group(0), YEARS_OF.match(text, m.end()) is not None

    known = {figure for figure, _, _ in figures(text for _, text in strings_of(master))}
    starts = [int(y) for job in jobs(master) for y in years(job.get("dates"))]
    span = dt.date.today().year - min(starts) + 1 if starts else 0
    return list(dict.fromkeys(shown for figure, shown, counts_years in
                              figures(" ".join(sorted(years(text))) if key in ("dates", "issued", "year") else text
                                      for key, text in printed_parts(resume, ("contact", "credential_id")))
                              if figure not in known and not (counts_years and float(figure) <= span)))


AGENT = ("er", "ers", "or", "ors", "en")
ENDINGS = ("ation", "ations", "ment", "ments", "ion", "ions", "ing", "ings", "ed", "ic", "ics", "ical", "is", "es", "e",
           "ership", *AGENT)


def forms(word, skill=False):
    """The word and what is left of it without an English ending (four letters or more): "planned" is also "plan",
    "analysis" also "analys". skill=True: the word of a skill, which is often a name - "Docker" or "Illustrator" is no
    form of "dock" or "illustrated"."""
    out = {word}
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "canvas")):
        out.add(word[:-1])                        # "maps", "APIs"
    if len(word) > 4 and word.endswith("ies"):
        out.add(word[:-3] + "y")
    for one in list(out):
        for end in (*ENDINGS, *(["y"] if len(one) > 5 else [])):          # "discovery", not "Unity"
            cut = one[:-len(end)]
            if one.endswith(end) and len(cut) >= 4 and not (skill and end in AGENT):
                out |= {cut, re.sub(r"([bdgmnprt])\1$", r"\1", cut), cut.removesuffix("e") if len(cut) > 4 else cut}
    return {re.sub(r"l[y][szt]t?$", "lys", w) for w in out}     # analysis, analyse, analyze, analyst, analytics


def skills_not_in_master(resume, master):
    """Items of the skills section with a word that the master file does not hold in any form: "Icon design" stands on
    "designed icon sets", "Blender" on nothing. A word of one or two letters or with a sign ("R", "C#", "AI") is looked
    for as it stands."""
    bank = department(norm(" ; ".join(text for _, text in strings_of(master))))
    known = {form for w in re.findall(r"[^\W_]+", bank) for form in forms(w.casefold())}

    def held(text):
        text = department(norm(text))
        if found(text, bank, plural=False):       # forms() knows the plurals: "Canva" is not on a "canvas"
            return True
        words = [w.strip(".") for w in re.split(r"[^\w+#&.]+|_", norm(text))]
        words = [w for w in words if re.search(r"[^\W_]", w) and w.casefold() not in STOP]
        return bool(words) and all(
            found(w, bank) if len(w) <= 2 or re.search(r"[+#&]", w) else
            all(forms(part.casefold(), skill=True) & known for part in re.findall(r"[^\W_]+", w)) for w in words)

    out = []
    for _, group in items_of(resume, "skills"):
        for item in listed(str(group.get("items") or "")):
            parts = [p for p in re.split(r"[()]", item) if re.search(r"[^\W_]", p)]
            if not held(item) and not all(held(part) for part in parts):
                out.append(item)
    return list(dict.fromkeys(out))


def bare_address(link):
    """A web address as people compare it: without its scheme, "www." and the "/" at its end."""
    link = re.sub(r"^(?:https?://)?(?:www\.|[a-z]{2}\.(?=linkedin\.com))?|/+$", "", unquote(link).strip().casefold())
    return re.sub(r"^(linkedin\.com/in/[^/]+)/[a-z]{2}(?:[-_][a-z]{2})?$", r"\1", link)           # the profile in another language


TRACKING = re.compile(r"(?:utm_\w+|trk\w*|ref\w*|lipi|src|source|from|share\w*|si|igsh\w*|fbclid|gclid|original\w*|hl|lang|locale)$", re.I)


def without_tracking(link):
    """A web address without what only says where a visitor came from: "?utm_source=share", and the place on the page."""
    page, _, query = re.sub(r"#(?![/!]).*", "", link).partition("?")
    kept = [field for field in query.split("&") if field and not TRACKING.match(field.partition("=")[0])]
    return page + ("?" + "&".join(kept) if kept else "")


def same_place(shown, link):
    """Whether a link opens the page that a text shows, or one behind it: "x.example/in/jane" and "x.example/in/jane?a=1", not
    "x.example/in/jane-2", and not "x.example" for "x.example/in/jane"."""
    link = bare_address(link)
    return any(link.startswith(a) and link[len(a):len(a) + 1] in ("", "/", "?", "#") for a in (bare_address(shown), bare_address(without_tracking(shown))))


def typed(text):
    """The text with the apostrophe and the hyphen of a keyboard for those of a word processor, and with a space behind each e-mail
    address and between a Chinese or Japanese word and it: what stands there without one is no part of it."""
    text = unicodedata.normalize("NFKC", text).translate(KEYBOARD)
    return re.sub(rf"(@[\w-]+(?:\.[\w-]+)+)|(?<=[{UNSPACED}])(?=[\w.+'&-]{{0,64}}@)(?![{UNSPACED}])", lambda m: f"{m[0]} ", text)


def mails_in(text, whole=False):
    """The e-mail addresses in a text; whole: with every sign that stands in front."""
    return (WHOLE_MAIL if whole else MAIL).findall(typed(text))


def recipients(link):
    """Everybody to whom a link writes, also behind "?cc=" and "&bcc="; [] when it is no address."""
    kind, _, target = link.strip().partition(":")
    if kind.casefold() != "mailto":
        return [link.strip()] if MAIL.fullmatch(link.strip()) else []
    to, _, fields = target.partition("?")
    copies = [field.partition("=")[2] for field in fields.split("&") if re.match(r"(?i)(?:to|cc|bcc)=", field)]
    parts = [unquote(part).strip() for some in (to, *copies) for part in some.split(",")]
    return [one for part in parts if part for one in mails_in(part, True) or [part]]


EXTENSION = r"[;,]?\s*(?i:ext(?:ension)?|x)\W*"


def numbers_in(text):
    """The telephone numbers in a text: "+44 (0)20 5550 0123" is "+44 20 5550 0123", "0171/5550123" is one, and two of them are two."""
    text = re.sub(r"(?<=[\d)])[\u2010-\u2015\u2212](?=[\d(])", "-", WHOLE_MAIL.sub(" ", typed(text))).replace("(0)", " ")
    found = re.findall(r"(?:\+?\(?\d(?:[\s().-]*\d){0,5}[\s().-]*/\s?\d(?:[\s().-]*\d){5,}|\+?\(?\d[\d\s().-]{5,}\d)" + rf"(?:{EXTENSION}\d{{1,6}})?", text)
    return [number for number in found if len(re.sub(r"\D", "", number)) > 6]


def pages_in(text):
    """The addresses of web pages in a text, with a path: "LinkedIn: linkedin.com/in/jane"; and the text when it is one, with every
    sign of it: "example.com/jane,roe" is not "example.com/jane"."""
    whole = re.fullmatch(r"\s*((?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?(?:[/?#]\S*)?)\s*", text)
    found = re.findall(r"(?<![\w.-])(?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?/[^\s;|()<>]+", text)
    return [whole[1]] if whole else [page.rstrip(".,:!?") for page in found]


def sites_in(text):
    """The pages that a contact shows: those with a path, or a bare domain behind a label: "Portfolio: janeroe.example", not "Vue.js"."""
    return pages_in(text) or re.findall(r"[:|]\s*((?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?)\s*$", text)


def addresses_in(text):
    """Everything in a text that can be the address of a web page, to look a link up among them; not the domain of a mailbox."""
    found = re.findall(r"(?<![\w.-])(?:https?://)?(?:[\w-]+\.)+[^\W\d_]{2,}(?:/[^\s,;|()<>]*)?", WHOLE_MAIL.sub(" ", typed(text)))
    return [*pages_in(text)[:1], *(x.rstrip(".,;:!?)") for x in found)]


TWO_DIGIT_CODES = set("20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 64 65 66 81 82 84 86 "
                      "90 91 92 93 94 95 98".split())            # of countries; 1 and 7 have one digit, all the others three
AT_HOME = {"36": "6", "7": "8", "375": "8", "380": "8", "370": "8"}          # what stands there for the code: "06 20 ..." is "+36 20 ..."
FROM_ABROAD = {"54": "9", "52": "1"}              # "+54 9 11 ..." is "11 ..." at home


def same_number(a, b):
    """"+47 555 01 23", "0047 555 01 23" and "555 01 23": the code of the country can be left out, and nothing else. Without a "+" or
    "00" it is believed only in a number of eleven digits or more, and where a group of them ends: "(202) 555-0142" is no "20" and
    "2 555-0142", nor "(11) 95555-0123" a "1" and "1 95555-0123". The same digits behind a "+" are "+20 25 55 01 42", in Egypt."""
    def code_of(digits):
        return digits[:1 if digits[:1] in ("1", "7") else 2 if digits[:2] in TWO_DIGIT_CODES else 3]

    def read(number):
        number, _, extension = re.sub(EXTENSION + r"(?=\d)", ";", unquote(number)).partition(";")
        digits, extension = re.sub(r"\D", "", number), re.sub(r"\D", "", extension)
        abroad = "+" in number or digits.startswith("00")
        ends = {0} if re.fullmatch(r"\D*\d+\D*", number) else set(itertools.accumulate(map(len, re.findall(r"\d+", number))))
        return abroad, digits.lstrip("0"), extension, digits[:1] == "0" and not abroad, ends

    (abroad_a, a, extension_a, zero_a, ends_a), (abroad_b, b, extension_b, zero_b, ends_b) = read(a), read(b)
    if extension_a and extension_b and extension_a != extension_b:
        return False
    if a == b:
        zero, ends = (zero_b, ends_b) if abroad_a else (zero_a, ends_a)          # of the one without a "+"
        return len(a) >= 6 and (abroad_a == abroad_b or not zero and bool({0, len(code_of(a)), len(code_of(a).rstrip("0"))} & ends))
    if abroad_a and abroad_b:
        return False
    if abroad_b or not abroad_a and len(b) > len(a):
        a, b, zero_a, ends_a = b, a, zero_b, ends_b         # a: with the code, b: as it is dialled at home
    if zero_a:
        return False                              # "0171 ..." is dialled at home too: no code of a country stands in it
    code = code_of(a)
    if not (abroad_a or abroad_b) and (len(a) < 11 or not {0, len(code), len(code.rstrip("0"))} & ends_a):         # "38 (050) ..." is "380 50 ..."
        return False
    end = a[len(code):].lstrip("0")
    home = {end, AT_HOME.get(code, "") + end, AT_HOME.get(code, "") + "0" + end, end.removeprefix(FROM_ABROAD.get(code, ""))}
    return len(end) >= 6 and b in home


MESSENGER = re.compile(r"(?:sms|smsto|whatsapp|viber|signal|callto|facetime|skype|tg):|https?://(?:wa\.me|(?:api|web)\.whatsapp\.com|signal\.me|t\.me/\+?\d)", re.I)


def dialled(link):
    """The telephone numbers in a link that opens a messenger: "https://wa.me/4755501234"."""
    return ["+" + number for number in re.findall(r"\d{7,}", re.sub(r"[\s().-]", "", unquote(link)))] if MESSENGER.match(link) else []


def links_elsewhere(resume):
    """(problems, warnings) about a contact that shows one address and leads to another: the page is right, and a click writes to
    somebody else."""
    from build_resume import clean

    def one_of(address, mails):                   # jane+cv@... is the mailbox of jane@...
        return re.sub(r"\+[^@]*@", "@", address.casefold()) in {re.sub(r"\+[^@]*@", "@", mail.casefold()) for mail in mails}

    def leads(link, mails, numbers, pages):       # a number can open a messenger, but no mailbox
        if link.lower().startswith("tel:") or numbers and dialled(link):
            return any(same_number(x, number) for x in numbers for number in dialled(link) or [link])
        return not recipients(link) and (any(same_place(x, link) for x in pages) or not (pages or mails))

    problems, warnings = [], []
    for i, c in items_of(clean(copy.deepcopy(resume)), "contact"):
        text, link = str(c.get("text") or ""), str(c.get("link") or "").strip()
        mails, whole, numbers, pages = mails_in(text), mails_in(text, True), numbers_in(text), sites_in(text)
        shown = f'contact[{i}] shows "{text}", and its link '
        if mails and recipients(link):
            for one in recipients(link):
                if one_of(one, mails) and not one_of(one, whole):
                    warnings.append(f'{shown}writes to "{one}" - look whether that is the whole address')
                elif not one_of(one, whole):
                    (warnings if "xn--" in f"{one}{text}".lower() else problems).append(f'{shown}writes to "{one}" - one of them is wrong')
        elif link and (mails or numbers or pages) and not leads(link, mails, numbers, pages):
            warnings.append(f'{shown}leads to "{link}" - look whether that is right')
    return problems, warnings


def contacts_not_in_master(resume, master):
    """Addresses, telephone numbers and links of the contact line that the master file does not hold: an older resume still
    has the former number, and one wrong sign loses the answer of the recruiter."""
    # The master file keeps some of them with "include": false.
    held = [str(c.get(key) or "") for c in master.get("contact") or [] if isinstance(c, dict) for key in ("text", "link")]
    known = {" ".join(t.split()).casefold() for t in held}         # whole: a number without its last digit is another one
    mails = {m.casefold() for t in held for m in recipients(t) or mails_in(unquote(t), True)}
    numbers, pages = [x for t in held for x in numbers_in(t)], [t for t in held if t] + [x for t in held for x in addresses_in(t)]
    everywhere = {m.casefold() for _, t in strings_of(master) for m in mails_in(t, True)} | mails
    out = [m for key, t in printed_parts({k: v for k, v in resume.items() if k != "contact"}) for m in mails_in(t, True) if m.casefold() not in everywhere]
    for _, c in items_of(resume, "contact"):
        text, link = (" ".join(str(c.get(key) or "").split()) for key in ("text", "link"))
        if text.casefold() not in known:
            out += [m for m in mails_in(text, True) if m.casefold() not in mails]
            out += [x for x in numbers_in(text) if not any(same_number(x, y) for y in numbers)]
            out += [x for x in sites_in(text) if not any(same_place(x, y) or same_place(y, x) for y in pages)]
        if link and link.casefold() not in known:
            if link.lower().startswith("tel:") or numbers and dialled(link):
                out += [] if any(same_number(number, y) for number in dialled(link) or [link] for y in numbers) else [link]
            elif recipients(link):
                out += [m for m in recipients(link) if m.casefold() not in mails]
            elif not any(bare_address(x) == bare_address(y) for x in (link, without_tracking(link)) for z in pages for y in (z, without_tracking(z))):
                out.append(link)                  # "...?utm_source=share" of the master file can be left out
    return list(dict.fromkeys(x.strip() for x in out)) if held else []


def languages_not_in_master(resume, master):
    """Languages, or levels of them, that the master file does not hold: "English (C1)" where it says "English (B2)"."""
    def words(text):
        return set(re.findall(r"[\w+]+", norm(text).casefold()))

    def pieces(data):
        parts = re.split(r"\s[|·•/]\s|\n|\s(?:and|&)\s", str(data.get("languages") or ""))
        return [piece for part in parts for piece in listed(part)]

    held = [words(piece) for piece in pieces(master)]
    return [piece for piece in pieces(resume) if held and not any(words(piece) <= one for one in held)]


def month_end(text):
    """(year, month) of the last date in "May 2024", "05/2024", "2024-05" or "2024" (its December); None without a year."""
    found_years = list(re.finditer(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text))
    if not found_years:
        return None
    last = found_years[-1]
    before, after = text[:last.start()], text[last.end():]
    name = re.search(rf"\b(?:\d{{1,2}}\s+)?({MONTH})[\s,]*(?:\d{{1,2}},?\s*)?$", before)
    number = re.match(r"-(\d{1,2})(?!\d)", after) or re.search(r"(?<!\d)(\d{1,2})[./]$", before)
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    month = months.index(name.group(1)[:3].casefold()) + 1 if name else int(number.group(1)) if number else 12
    return int(last.group()), month if 1 <= month <= 12 else 12


def expired_certificates(resume, master):
    """Certificates that the resume prints although their "expires" - here or in the master file - has passed."""
    def bare(name):                               # without a remark such as "(expired Feb 2019)"
        return re.sub(r"\(\s*\)", "", EXPIRED.sub("", field(name))).strip()

    dates = {bare(e.get("name")): e.get("expires") for e in (master or {}).get("certifications") or []
             if isinstance(e, dict)}
    today, out = dt.date.today(), []
    for i, entry in items_of(resume, "certifications"):
        source = entry["original"] if isinstance(entry.get("original"), dict) else {}     # the master's words
        end = field(entry.get("expires") or source.get("expires") or dates.get(bare(source.get("name")))
                    or dates.get(bare(entry.get("name"))))
        shown = field(entry.get("name"))
        if (month_end(end) and month_end(end) < (today.year, today.month) and not EXPIRED.search(shown)
                and not (source and years(end) & years(shown))):         # "(gültig bis 05/2022)" says it too
            out.append(f'certifications[{i}] "{entry.get("name")}" expired ({end}) - ask the user whether it was renewed; '
                       "if not, leave it out")
    return out


def better_titles(resume):
    """Warnings for what an "original" lets through: another title, employer, degree or certificate in a resume that does
    not look translated, and in any resume a field of a degree or certificate that its "original" leaves out."""
    out, same_language = [], not translated(resume)
    for section, names in (("experience", ("title", "company")), *((s, names) for s, (names, _) in FACTS.items())):
        for i, entry in items_of(resume, section):
            original = entry.get("original")
            for k in names if isinstance(original, dict) else ():
                shown, held = field(entry.get(k)), field(original.get(k))
                if section != "experience" and not shown:
                    continue                      # a field may be left out
                if section != "experience" and not held:
                    out.append(f'{section}[{i}] prints "{entry[k]}", and its "original" has no "{k}" - add the master\'s '
                               "words there, or take the text out")
                elif same_language and shown != held:
                    out.append(f'{section}[{i}] prints "{entry.get(k)}" where the master resume says "{original.get(k)}" '
                               '("original") - right only in a translated resume; a better title, degree or certificate is '
                               "never printed")
    return out


def addressed(text):
    """The text as an e-mail address in it is looked for: a long dash beside it is no part of it."""
    return norm(re.sub("[\u2013-\u2015]", " ", text))


def address_stands(mail, texts):
    """Whether an e-mail address stands in a PDF sign by sign; a line may end inside it."""
    rx = re.compile(r"(?<!\w[.+'&_-])" + r"\s*".join(map(re.escape, mail)) + r"(?!-\w|\.\w)", re.I)
    return any(rx.search(addressed(t)) for t in texts.values())


def page_stands(address, text):
    """Whether the address of a page stands in a text sign by sign, not as a part of a longer one: "x.example/in/jane" is not in
    "x.example/in/jane-2". A line may end inside it."""
    signs = r"\s*".join(map(re.escape, bare_address(address)))
    return re.search(rf"(?<![\w-]){signs}(?![\w-])", unquote(addressed(text)), re.I) is not None


def not_in_pdf(resume, texts):
    """The texts of resume.json that neither parser finds in the PDF: it was built from another version of the file.
    Only letters and digits are compared, so line breaks, dashes and bullets do not matter - except in an e-mail address,
    where "jane-roe@..." and "janeroe@..." are two people."""
    def bare(text):
        return re.sub(r"[\W_]+", "", norm(text).casefold())

    pages, out = [bare(t) for t in texts.values()], []
    for section, value in resume.items():         # a certificate prints the year alone of its date of issue
        for _, text in printed_parts({section: value}, ("issued", "year") if section == "certifications" else ()):
            if bare(text) and not any(bare(text) in page for page in pages):
                out.append(" ".join(text.split()))
            else:
                out += [mail for mail in MAIL.findall(addressed(text)) if not address_stands(mail, texts)]
    return out


def pieces_of(text):
    """The words of a text and its whole figures: "250" is no part of "1,250", which is "1250" and "1 250" too."""
    text = "".join(sign for _, sign in in_one_form(norm(text))).casefold()
    text = text.translate(str.maketrans("\u06cc\u0649\u06a9\u06be\u06c1", "\u064a\u064a\u0643\u0647\u0647"))       # two forms of one Arabic letter
    text = re.sub("[\u064b-\u065f]", "", re.sub(r"(?<=\d)[.,'](?=\d{3}(?!\d))", "", text))                 # and its vowel signs
    return re.findall(r"(?:[^\W_]|(?<=\d)[.,^](?=\d))+", text)


def in_pieces(text, texts, exact=False):
    """Whether every word and figure of a text stands in a file of another program, if not in one run: a table, a page number in
    the middle of a paragraph, or words from right to left break a right text up for a parser. An e-mail address has no pieces.
    exact: the text of a DOCX, in which no word is broken at the end of a line."""
    if not all(address_stands(mail, texts) for mail in MAIL.findall(addressed(text))):
        return False

    def together(some):
        return re.sub(r"(?<=\d)\s(?=\d{3}(?!\d))", "", some)

    for page in texts.values():
        words = pieces_of(page)
        every, run = {*words, *pieces_of(together(page))}, "".join(words)          # "tick-" and "ets" at the end of a line
        for groups in map(str.split, re.findall(r"(?<!\d)\d{1,3}(?:\s\d{3})+(?!\d)", page)):         # "40 476 104 labels" can be 40,476 and 104
            every |= {"".join(groups[a:b]) for a in range(len(groups[:9])) for b in range(a + 1, len(groups[:9]) + 1)}
        if any(all(w in every or not exact and (not w.isascii() and w[::-1] in every or len(w) > 4 and w.isalpha() and w in run) for w in pieces_of(some))
               for some in (text, together(text))):
            return True
    return False


def longer_mail(resume, texts):
    """[(address in resume.json, address in the file)] where the file has it only as a part of a longer one: "jane@contoso.co"
    in "jane@contoso.com". It may be another address, or the next word without a space: a person has to look."""
    shown = {mail.casefold() for t in texts.values() for mail in mails_in(t, True)}
    mine = mails_in("\n".join(text for _, text in printed_parts(resume)))
    return [(mail, near) for mail in dict.fromkeys(mine) if mail.casefold() not in shown
            for near in sorted(shown) if mail.casefold() in near]


def shown_signs(text, spaces=False):
    """The text of a PDF from build_resume.py, sign by sign, without what the layout adds or leaves out at the end of a line:
    white space, bullets and "|". Every other sign comes out of the PDF as the builder wrote it: a hyphen in an address, a
    minus, the colon of "3:1", the "²" of "10²", and a space between two figures: "2 10" is not "210". Only a ligature ("ﬁ") can come
    apart, and an accent stand beside its letter. spaces: every one of them counts, as in a DOCX, which has them as they were typed."""
    text = re.sub("[\ufb00-\ufb06]", lambda m: unicodedata.normalize("NFKC", m[0]), text.translate(TRANSLATE))
    text = "".join(" " if c.isspace() or c in "|•" else c for c in text if unicodedata.category(c) != "Cf")
    text = re.sub(" +", " ", unicodedata.normalize("NFC", text)).strip()
    return text if spaces else re.sub(r"(?<!\d) | (?!\d)", "", text)


TOUCHING = "+%‰°#$€£¥₴₽"                          # signs that say something right beside a letter or a figure: "C#", "10+", "$5M"
IN_FRONT = re.compile(rf"(?:(?<![\w)%{TOUCHING}])-)?[{TOUCHING}~<>≤≥±]{{0,6}}(?=\d)|(?<![\w{TOUCHING}])[{TOUCHING}]{{1,6}}(?=[^\W\d])")
BEHIND = re.compile(rf"(?<=\w)(?: ?[%$€£¥₴₽]|[{TOUCHING}]{{1,6}})(?!\w)")


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
SAME_DATE = re.compile(r"\b(?P<long>January|February|March|April|June|July|August|Sept(?:ember)?|October|November|December)(?=[.,]*\s+(?:19|20)\d\d\b)"
                       r"|(?<![\w/.])(?P<number>0?[1-9]|1[0-2])[/.](?=(?:19|20)\d\d(?![\w/.]))|(?<![\w/.-])(?P<dashed>0?[1-9]|1[0-2])-(?=(?:19|20)\d\d(?![\w/.]))"
                       r"|(?<![\w/.-])(?P<year>(?:19|20)\d\d)[-/.](?P<behind>0[1-9]|1[0-2])(?![\w/.]|-\d)"
                       r"|\b(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
                       r"(?:\.?[^\S\n]+['\u2019]?|['\u2019-])(?P<short>\d\d)(?=\s*(?:$|[-\u2013\u2014|,;:()\u00b7\u2022\n]|(?-i:[^\W\d_a-z])|(?:to|until|till)\b))(?![\w'\u2019.,:/-]*\d(?<![-\u2013\u2014]\d))"
                       # "to" behind a date and in front of another one; "from 45 to 12" and "from 2000 to 50,000" are none. "win...": the
                       # season is a surname too, and people with it export the kit
                       r"|(?:(?<=\b(?:19|20)\d\d)|(?<=\b(?:19|20)\d\d[-/.]\d\d)|(?<=['\u2019]\d\d)|(?<=(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[\s-]\d\d)"
                       r"|(?<=(?:uary|arch|pril|june|july|gust|sept|mber|ober)[\s-]\d\d)|(?<=(?:jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec|ept)\.\s\d\d))"
                       r"(?P<to>\s+(?:to|until|till)\s+)(?:(?P<still>now|today|current|date|present)\b|(?=(?:\d{1,2}\s+)?"
                       r"(?:(?:MONTH|spring|summer|autumn|fall|win\w{3}|early|mid|late)[\s-]+|(?:\d{1,2}[/.-]){1,2})?(?:19|20)\d\d\b|(?:MONTH[\s'\u2019-]+|['\u2019])\d\d\b))"
                       .replace("MONTH", r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}\.?") +
                       r"|(?<=\d)(?P<gap>\s*[-\u2013\u2014]\s*)(?P<now>now|today|current|date)\b", re.I)


def in_one_form(text):
    """[(its place, a sign)] of a text, its dates as the kit writes them: "March 2021 - today", "03/2021 - Present", "2021-03" and "Mar '21"
    are "Mar 2021 - Present" in many files of people."""
    out, at = [], 0
    for m in SAME_DATE.finditer(text):
        start, end, word = m.start(), m.end(), "Present"
        if m["now"]:
            start = m.start("now")
        elif m["number"] or m["dashed"]:
            word = MONTHS[int(m["number"] or m["dashed"]) - 1] + " "
        elif m["year"]:
            word = f"{MONTHS[int(m['behind']) - 1]} {m['year']}"
        elif m["to"]:
            word = " - Present" if m["still"] else " - "
        elif m["month"]:
            word = f"{m['month'][:3]} {'20' if int(m['short']) < 50 else '19'}{m['short']}"
        else:
            word = text[start:start + 3]
        out += [(n, text[n]) for n in range(at, start)]
        out += [(end - 1 if n == len(word) - 1 else min(start + n, end - 1), sign) for n, sign in enumerate(word)]
        at = end
    return out + [(n, text[n]) for n in range(at, len(text))]


BORDER = "\x1e"                                     # stands in a run between two texts that no line of a file can join


class Run:
    """The letters of a text in one run, "#" for each of its figures: a text is found by its words however the lines break, and every
    figure in it is compared with the one in its place."""

    def __init__(self, text):
        self.text = unicodedata.normalize("NFC", text)
        run, gap, self.spans, self.figures = [], "", [], {}      # figures: {place in the run: [(a digit, what is in front of it, its place)]}
        for place, char in in_one_form(self.text):
            if unicodedata.category(char) == "Cf":
                continue
            plain = " " if char in "™®©℠" else unicodedata.normalize("NFKC", char).translate(TRANSLATE).replace("\u2212", "-")
            if plain[:1].isdecimal():             # "10²" is no "102", and "2½" is "2 1/2"
                gap += {"<super>": "^", "<fraction>": " "}.get(unicodedata.decomposition(char).split(" ")[0], "")
            for one in plain:
                if one == BORDER:
                    run.append(one)
                    self.spans.append((place, place))
                    gap = ""
                elif one.isdecimal():
                    if run[-1:] != ["#"]:
                        self.figures[len(run)] = []
                        run.append("#")
                        self.spans.append((place, place))
                    self.figures[len(run) - 1].append((str(unicodedata.decimal(one)), gap, place))
                    self.spans[-1] = self.spans[-1][0], place
                    gap = ""
                elif one.isalnum():
                    for letter in filter(str.isalnum, one.casefold()):
                        run.append(letter)
                        self.spans.append((place, place))
                    gap = ""
                else:
                    gap += one
        self.telephone = False                    # its groups can have any size
        self.run, self.signs, self.touch = "".join(run), {}, {}  # {place in the run: the signs in front of it and behind it}, {(0 or 1, sign of the text): one}
        text = self.text.translate(TRANSLATE).replace("\u2212", "-")
        starts = {span[0]: n for n, span in reversed(list(enumerate(self.spans)))}          # of "ﬁ" the first letter
        ends = {span[1]: n for n, span in enumerate(self.spans)}
        for side, places, found in ((0, starts, IN_FRONT.finditer(text)), (1, ends, BEHIND.finditer(text))):
            for m in found:
                beside = m.start() - 1 if side else m.end()
                if m[0].strip():
                    self.touch[side, beside] = m[0].strip()
                    if beside in places:
                        self.signs.setdefault(places[beside], ["", ""])[side] = m[0].strip()

    def places(self, run):
        """Where another run begins in this one, up to a thousand times."""
        return [m.start() for m in itertools.islice(re.finditer(f"(?={re.escape(run)})", self.run), 1000)]

    def alone(self, start, length, left=False, right=False):
        """Whether it stands there as words of its own: "Java" is not in "JavaScript", nor "MBA" in "team based". left, right: a word
        may be cut there, by the end of a line."""
        first, last, text = self.spans[start][0], self.spans[start + length - 1][1], self.text
        return (left or not (first and text[first - 1].isalpha() and text[first].isalpha())) and (
            right or not (text[last].isalpha() and text[last + 1:last + 2].isalpha()))

    def quoted(self, first, last):
        """The words of the text from one place to another."""
        first = len(re.sub(r"\S{1,60}\Z", "", self.text[:first]))
        said = " ".join((self.text[first:last] + re.match(r"\S{0,60}", self.text[last:])[0]).split()).strip(",;:!?()\"").rstrip(".")
        return said if len(said) <= 80 else said[:77] + "..."


def between(gap):
    """What stands between two digits, as it is compared: "2. 10 teams" is not "2.10 teams"."""
    sign = "".join(gap.split())
    return sign + " " if sign in (".", ",", ":") and gap[-1:].isspace() else sign or gap[:1] and " "


def figures_apart(mine, theirs, first, last, exact, telephone=False):
    """(how much the figures in one place of a text differ from those in a file: 0 not at all, 1 a person has to look, 2 they are others;
    which digits of the file to show). first, last: the text begins or ends with them, so that figures of another text can stand beside
    them: "a team of 5" is not "a team of 50", nor of "5.5". Between thousands ",", "'" and nothing are one number. A space or a "." there
    can be more than that, a parser can lose a space (not in a DOCX: exact), "10²" can be a small 2, and another sign between the same
    figures ("3.5", "3-5") is another thing only in some texts: a person compares them. A telephone number has groups of any size."""
    digits, there = ("".join(digit for digit, _, _ in some) for some in (mine, theirs))

    def thousands(some, n):                       # the gap in front of the digit n is one between thousands
        def size(step, n, count=1):
            while count < 5 and 0 <= n + step < len(some) and not some[max(n, n + step)][1]:
                n, count = n + step, count + 1
            return count
        return size(1, n) == 3 and size(-1, n - 1) < 4

    def grouped(some):                            # "10,00,000" is "1,000,000"
        text = "".join(gap * (n > 0) + digit for n, (digit, gap, _) in enumerate(some))
        return re.fullmatch(r"\d+|\d{1,3}(?:[,']\d{2,3})*[,']\d{3}", text) is not None

    def inside(n, at):
        a, b = between(mine[n][1]), between(theirs[at + n][1])
        if a == b or telephone:
            return 0
        apart = thousands(mine, n) if a else thousands(theirs, at + n)
        if apart and {a, b} <= {"", ",", "'"}:
            return 0
        sure = not (a and b) and not (apart and a + b in " .") and a + b != "^" and (exact or a + b != " ")
        return 2 if sure and not (grouped(mine) and grouped(theirs[at:at + len(mine)])) else 1

    def beside(n, open_end):                      # what stands between a figure of the text and the next one of the file
        gap, raw = between(theirs[n][1]), theirs[n][1]
        if gap == "" or gap in (".", ",", "'") and not telephone:
            return 2 if exact or not open_end else 1          # a parser can lose the space in front of another text
        return int(not telephone and "\n" not in raw and (gap in ("-", "/", ":", "^") or gap == " " and thousands(theirs, n)))

    best, at = (2, 0, len(theirs) - 1), there.find(digits)
    for _ in range(200):
        if at < 0:
            break
        end = at + len(digits)
        left, right = at and beside(at, first), end < len(there) and beside(end, last)
        worst = max([left, right, 1 if at and not first or end < len(there) and not last else 0, *(inside(n, at) for n in range(1, len(digits)))])
        if worst < best[0] or best[0] == 2:
            best = worst, at - (left > 0), end - 1 + (right > 0)
        if not worst:
            break
        at = there.find(digits, at + 1)
    if best[0] == 2 and not exact:                # a page number or a figure of the next column between two figures of the text
        own, others = ("".join(gap * (n > 0) + digit for n, (digit, gap, _) in enumerate(some)).split() for some in (mine, theirs))
        rest = iter(others)
        if len(own) > 1 and all(one in rest for one in own):
            return 1, 0, len(theirs) - 1
    return best


def unlike(mine, start, theirs, exact=False, telephone=False):
    """[(the place in the text, the digits of the file to show, whether that is another figure for sure)], the text standing in the file
    from `start` on, each figure and the signs that touch a word or a figure compared; in_words() says it. None: the figure at one end of
    the text is on another line there, and another one: it belongs to the next text, as the year in front of the next certificate."""
    out, last, none = [], len(mine.run) - 1, ["", ""]

    def line_between(some, n):
        return "\n" in some.text[some.spans[n][1]:some.spans[n + 1][0]]

    for n, figure in mine.figures.items():
        there = theirs.figures[start + n]
        degree, *digits = figures_apart(figure, there, n == 0, n == last, exact, telephone)
        end = n - 1 if n == last else n if n == 0 else -1
        if degree == 2 and last and end >= 0 and line_between(theirs, start + end) and not line_between(mine, end):
            return None
        if degree or not telephone and any(mine.touch.get((side, figure[-side][2])) != theirs.touch.get((side, there[digits[side]][2])) for side in (0, 1)):
            out.append((n, digits, degree == 2))
    for n in () if telephone else sorted({*mine.signs, *(n - start for n in theirs.signs if 0 <= n - start <= last)} - {*mine.figures}):
        if mine.signs.get(n, none) != theirs.signs.get(start + n, none):
            out.append((n, None, False))
    return out


def in_words(mine, start, theirs, others):
    """unlike() for a message: [(what the text says, what the file says in its place, whether that is another figure for sure)]."""
    def said(some, n, digits, first):             # with the word before and behind it, when the text has them
        near = [some.spans[n + step] for step in (-1, 1) if 0 <= n + step - first < len(mine.run)]
        own = [(some.figures[n][digit][2],) * 2 for digit in digits] if digits else [some.spans[n]]
        return some.quoted(min(a for a, _ in near + own), max(b for _, b in near + own))
    return [(said(mine, n, None, 0), said(theirs, start + n, digits, start), sure) for n, digits, sure in others]


AS_IN_THE_MASTER = "titles, employers and dates stay as in the master resume"
ENTRIES = {"experience": ("title", "company", "dates"), "education": ("degree", "school", "dates"), "projects": ("name", "dates")}


def compared(resume, texts, exact=False):
    """What a file shows other than resume.json when another program wrote it, or somebody has changed it, so that it has a layout of
    its own: (missing, pieces, figures). missing: texts of resume.json whose words do not stand in it. pieces: those that stand there
    only in another order, or not as often as resume.json prints them; and a job, a degree or a project whose title, place and dates do
    not stand together, for each of them can be the one of another. figures: [(mine, theirs, sure)] for the figures and signs that differ
    in a text whose words are all in their place. exact: the text of a DOCX, in which no parser loses a space."""
    from build_resume import cert_line, clean
    data = clean(copy.deepcopy(resume))
    parts = [(section, key, text) for section, value in resume.items()       # a certificate prints the year alone of its date of issue
             for key, text in printed_parts({section: value}, ("issued", "year") if section == "certifications" else ())]
    certificates = [cert_line({key: str(c.get(key) or "") for key in ("name", "issuer", "issued", "year")}) for _, c in items_of(data, "certifications")]
    whole = Run("\n".join([*(text for section, _, text in parts if section != "certifications"), *certificates]))       # each text as often as it is printed
    parts += [("certifications", "", line) for line in certificates if years(line)]
    pages, found, stands = [Run(page) for page in texts.values()], [], {}        # stands: where each text stands as it should, in each reading

    def places(mine, there, telephone=False):
        return [(start, others) for start in there.places(mine.run) for others in [unlike(mine, start, there, exact, telephone)] if others is not None]

    def right(mine, there, some):                 # where the text stands as it should, as words of its own
        return [start for start, others in some if not others and there.alone(start, len(mine.run))]

    for section, key, text in parts:
        mine, telephone = Run(text), section == "contact" and bool(numbers_in(text))
        if mine.run:
            there = [places(mine, page, telephone) for page in pages]
            rights = [right(mine, page, some) for page, some in zip(pages, there)]
            found.append((section, key, text, mine, there, rights))
            if key in ("company", "school") and not any(rights):               # "Fabrikam" for "Fabrikam Ltd"
                mine = Run(without_legal_form(" ".join(text.split())))
                rights = [right(mine, page, places(mine, page)) if mine.run else [] for page in pages]
            stands[found[-1][3].run, text] = [[(start, start + len(mine.run)) for start in some] for some in rights]
    missing, pieces, figures = [], [], []
    companies = [(section, company_word(text)) for section, key, text in parts if key in ("company", "school")]
    for section, key, text, mine, there, rights in found:
        long, words = len(mine.run), " ".join(text.split())
        n = max(range(len(pages)), key=lambda n: (len(rights[n]), len(there[n]), -n))              # the parser that reads most of it
        wanted = max(1, len(right(mine, whole, places(mine, whole))))
        above_two = max(0, companies.count((section, company_word(text))) - 1) if key in ("company", "school") else 0      # it can stand once above its jobs
        if len(rights[n]) < max(1, wanted - above_two):
            taken = [(start, start + len(other.run), not others) for *_, other, some, _ in found if len(other.run) >= long
                     for start, others in some[n] if not any(sure for *_, sure in others)]           # where a text of resume.json stands
            free = [(start, others) for start, others in there[n] if others and not any(
                a <= start and start + long <= b and (sure or b - a > long) for a, b, sure in taken)]
            if free and long - mine.run.count("#") >= 4:
                start, others = min(free, key=lambda one: (sum(sure for *_, sure in one[1]), len(one[1])))
                figures += in_words(mine, start, pages[n], others[:20])
            else:
                glued = not exact and any(not others for some in there for _, others in some)           # a parser can lose the space beside it
                if rights[n] or glued or in_pieces(text, texts, exact):
                    pieces.append(words)
                elif any(stands[mine.run, text]):               # a company without its legal form
                    figures.append((words, without_legal_form(words), False))
                else:                             # "JEROMQE" for "J\u00e9r\u00f4mqe": capitals are often written so
                    flat = Run(without_accents(text))
                    near = [(shown, page.spans[start][0], page.spans[start + len(flat.run) - 1][1]) for shown in pages
                            for page in [Run(without_accents(shown.text))] for start in right(flat, page, places(flat, page))]
                    if near:
                        shown, start, end = near[0]
                        figures.append((words, shown.quoted(start, end), False))
                    else:
                        missing.append(words)
        elif len(rights[n]) > wanted and (key == "headline" or key in ENTRIES.get(section, ()) and key != "dates"):
            pieces.append(words)                  # a better title from another job, or the headline of the user's own file
        start = next((start for start, others in there[n] if not others), None)
        if start is not None:
            missing += [mail for mail in MAIL.findall(addressed(text)) if not address_stands(mail, texts)]
            as_shown = pages[n].quoted(pages[n].spans[start][0], pages[n].spans[start + long - 1][1])
            figures += [(address, as_shown, False) for address in (pages_in(text) if section == "contact" else ())
                        if not any(page_stands(address, some) for some in texts.values())]
    others = numbers_in_the_place(resume, pages, stands, {*missing, *pieces}, exact)
    missing, pieces = ([text for text in some if text not in {mine for mine, _ in others}] for some in (missing, pieces))
    figures += [(mine, theirs, True) for mine, theirs in others]
    pieces += apart_from_each_other(resume, stands, {(mine.run, text) for _, key, text, mine, *_ in found if key in ("intro", "bullets", "description", "summary")},
                                    len(pages))
    return tuple(list(dict.fromkeys(some)) for some in (missing, pieces, figures))


def numbers_in_the_place(resume, pages, stands, unsettled, exact):
    """[(mine, theirs)]: the years beside a degree, a job, a project or a certificate, and telephone numbers, which resume.json does not know
    and which stand in the place of the ones it has. A text of nothing but figures has no words by which compared() finds its place, and
    "2012 - 2016" is not only in pieces when the file says "2012 - 2019" there and both right years stand somewhere else. stands: as for
    apart_from_each_other(). unsettled: the texts that do not stand in the file as they should."""
    from build_resume import cert_line, clean
    data = clean(copy.deepcopy(resume))

    def digits_of(figure):
        return "".join(digit for digit, _, _ in figure)

    def lines_of(figure):                         # the years at the end of one line and at the beginning of the next are one in the run
        starts = [n for n, (_, gap, _) in enumerate(figure) if n == 0 or "\n" in gap]
        return [figure[a:b] for a, b in zip(starts, [*starts[1:], len(figure)])]

    def nearly(mine, theirs):                     # one digit more or less, or some other ones
        ends = sum(1 for one, other in ((mine, theirs), (mine[::-1], theirs[::-1])) for _ in itertools.takewhile(lambda two: two[0] == two[1], zip(one, other)))
        return abs(len(mine) - len(theirs)) < 2 and 5 * max(ends, sum(a == b for a, b in zip(mine, theirs))) >= 3 * len(mine)

    known = {digits_of(figure) for text in every_text(data) for figure in Run(text).figures.values()}
    certificates = [(c, cert_line({key: str(c.get(key) or "") for key in ("name", "issuer", "issued", "year")})) for _, c in items_of(data, "certifications")]
    entries = [([entry.get(key) for key in keys if key != "dates"], str(entry.get("dates") or ""), "") for section, keys in ENTRIES.items() for _, entry in items_of(resume, section)]
    entries += [([c.get("name"), c.get("issuer")], sorted(years(line))[-1], line) for c, line in certificates if years(line) and " ".join(line.split()) in unsettled]
    out = []
    for facts, when, line in entries:
        mine, facts = Run(when), [(Run(str(fact or "")).run, str(fact or "")) for fact in facts]
        for n, page in enumerate(pages if mine.run == "#" else ()):
            there = sorted((stands[fact][n] for fact in facts if fact in stands and stands[fact][n]), key=len)
            if not there or len(there[0]) > 1:    # the same degree or title twice: which one is it?
                continue
            right = [place for place in page.figures if unlike(mine, place, page, exact) == []]
            if any(far < 3 or far < 60 and "\n" not in page.text[slice(*sorted((page.spans[a][0], page.spans[place][0])))]
                   for some in there for a, b in some for place in right for far in [max(place - b, a - place - 1, 0)]):
                continue                          # "Planner, 2017 - 2019" under "Contoso, 2017 - 2021"; "valid until 2019, issued 2016"
            start, end = there[0][0]
            for some in there[1:]:                # the title and the employer beside it
                a, b = min(some, key=lambda one: max(one[0] - end, start - one[1]))
                start, end = (min(a, start), max(b, end)) if max(a - end, start - b) < 60 else (start, end)
            near = sorted((max(place - end, start - place - 1, 0), place) for place, figure in page.figures.items() if len(figure) > 2)
            near = [place for far, place in near if far < 60 and far < near[0][0] + 3]
            if not any(unlike(mine, place, page, exact) == [] for place in near):
                beside = [lines_of(page.figures[place])[-1 if place < start else 0] for place in near]
                out += [(" ".join((line or when).split()), page.quoted(one[0][2], one[-1][2])) for one in beside
                        if digits_of(one) not in known and nearly(digits_of(mine.figures[0]), digits_of(one))][:1]
    for _, text in printed_parts({"contact": resume.get("contact")}):
        mine = Run(text)
        if mine.run == "#" and numbers_in(text) and " ".join(text.split()) in unsettled:
            other = next(((page, one) for page in pages for figure in page.figures.values() for one in lines_of(figure)
                          if len(one) > 6 and digits_of(one) not in known and nearly(digits_of(mine.figures[0]), digits_of(one))
                          and not any(same_number(a, b) for a in numbers_in(text) for b in numbers_in(page.text[one[0][2]:one[-1][2] + 1]))), None)          # "+44 (0)20 ..."
            out += [(" ".join(text.split()), other[0].quoted(other[1][0][2], other[1][-1][2]))] if other else []
    return list(dict.fromkeys(out))


def without_accents(text):
    """The letters of a text in any script without their accents, and the Turkish "\u0131" as "i"; each sign stays in its place."""
    return "".join("\u200b" if unicodedata.combining(c) else unicodedata.normalize("NFD", c)[0] for c in unicodedata.normalize("NFC", text)).replace("\u0131", "i")


def apart_from_each_other(resume, stands, sentences, pages):
    """["title | company | dates"] for the entries whose facts all stand in a file, but not beside each other, or with a sentence or a fact
    of another entry between them. Each place of a company belongs to one job; a company that stands there fewer times than it has jobs
    stands above them, and then it has to be the nearest one in front. stands: {(the run of a text, the text): [[(where it begins, where
    it ends)] in each reading of the file]}."""
    entries = []
    for section, keys in ENTRIES.items():
        for _, entry in items_of(resume, section):
            facts = {key: (Run(str(entry.get(key) or "")).run, str(entry.get(key) or "")) for key in keys}
            entries.append((section, facts.get("company") or facts.get("school") or ("", ""), [fact for fact in facts.values() if fact[0]]))
    bad = []
    for n in range(pages):
        chosen, apart, unread = {}, set(), set()  # chosen: {number of the entry: (its company, the places of it that fit)}
        for i, (section, company, facts) in enumerate(entries):
            if len(facts) < 2 or not all(fact in stands and stands[fact][n] for fact in facts):
                unread.add(i)                     # what is missing is named on its own; another reading of the page may have it whole
                continue
            firms = {other for name, other, _ in entries if name == section and other[0]}
            shared = sum(name == section and company_word(other[1]) == company_word(company[1]) for name, other, _ in entries) if company[0] else 0
            above = shared > 1 and len(stands[company][n]) < shared
            use = [fact for fact in facts if not (above and fact == company)]
            own = {run for run, _ in facts}
            others = [one for run, text in sentences.union(*(some for k, (_, _, some) in enumerate(entries) if k != i))
                      if run not in own and (run, text) in stands for one in stands[run, text][n]]
            there = [stands[fact][n] for fact in use]
            first = use.index(company) if company in use else min(range(len(there)), key=lambda k: len(there[k]))
            fits = set()
            for a, b in there[first]:
                window = [(a, b), *(min(some, key=lambda one: max(one[0] - b, a - one[1])) for k, some in enumerate(there) if k != first)]
                start, end = min(a for a, _ in window), max(b for _, b in window)
                between = any(start <= x and y <= end and not any(x < b and a < y for a, b in window) for x, y in others)
                if above:                         # the nearest company in front of the job
                    before = max(((x, firm) for firm in firms for x, _ in (stands.get(firm) or [[]] * pages)[n] if x <= start), default=(0, company))
                    between = between or company_word(before[1][1]) != company_word(company[1])
                if end - start - sum(b - a for a, b in window) <= 200 and not between:
                    fits.add(a)
            if not fits:
                apart.add(i)
            elif company in use:
                chosen[i] = company[0], fits
        taken = {}

        def seat(i, seen):                        # one place of a company for each of its jobs
            for place in ((chosen[i][0], start) for start in chosen[i][1]):
                if place not in seen:
                    seen.add(place)
                    if place not in taken or seat(taken[place], seen):
                        taken[place] = i
                        return True
            return False
        bad.append((apart | {i for i in chosen if not seat(i, set())}, unread))
    return [" | ".join(" ".join(text.split()) for _, text in facts) for i, (_, _, facts) in enumerate(entries)
            if any(i in some for some, _ in bad) and all(i in some or i in unread for some, unread in bad)]


def company_word(name):
    return " ".join(norm(without_legal_form(name)).casefold().split())


HEADINGS = {"profile", "about", "about me", "objective", "summary", "professional summary", "experience", "work experience", "professional experience",
            "work", "career", "career summary", "volunteering", "volunteer experience", "volunteer work", "awards", "publications", "tools", "skills and tools",
            "education and training", "education and certificates", "education and certifications", "personal information", "personal details",
            "additional information", "hobbies and interests", "contact information", "personal data", "tech stack", "technology stack", "degrees",
            "honors & awards", "honors and awards", "awards & honors", "awards and honors", "honours & awards", "honours and awards", "contact data",
            "honors & certificates", "honors and certificates", "honours & certificates", "honours and certificates",
            "employment", "employment history", "work history", "career history", "skills", "key skills", "core skills", "technical skills",
            "education", "training", "courses", "certificates", "certifications", "languages", "projects", "interests", "hobbies", "contact",
            "contacts", "contact details", "references", "references available on request", "references available upon request",
            "curriculum vitae", "resume", "cv"}        # what a person adds to a file and what claims nothing
# What stands between the parts of a line in somebody's own layout; words that say nothing beside a title, a date or a contact.
BETWEEN_PARTS = re.compile(r"[|;:()\u2022\u00b7\t]|,(?!\d)|\s[-\u2013\u2014]\s|\s(?:at|in|and|und|et|for|with|to|from|by|since|until|till|bei|chez|&)\s"
                           r"|^(?:at|in|and|for|with|from|since)\s", re.I)
JOINING_WORDS = set("at in by for from to with since until till bei chez".split())          # between the facts of an entry
ABOUT_THE_FILE = set("resume cv curriculum vitae lebenslauf резюме".split())          # beside the name
IN_LABELS = {word: kinds for kinds, words in {     # what stands in front of a fact of its own kind: "Phone: +351 ...", "Position | UX Designer"
    ("contact",): "e mail email p phone telephone tel t m mobile mob cell number no nr linkedin profile github web website site portfolio telegram skype whatsapp mobil telefon",
    ("contact", "location"): "address adresse location city", ("title", "headline"): "position title role", ("company",): "employer company", ("company", "issuer"): "organisation organization",
    ("dates", "year"): "dates date period", ("degree",): "degree", ("school",): "school", ("name",): "name"}.items() for word in words.split()}
OWN_HEADING = HEADING_WORDS - set("university college degree degrees certificate technology stack".split()) | set("""
    references hobbies volunteer volunteering contact contacts introduction publications talks speaking engagements
    curriculum vitae resume cv licences licensing memberships interests causes extra activities
    profil kenntnisse berufserfahrung ausbildung sprachen sprachkenntnisse kontakt kontaktdaten fähigkeiten projekte zertifikate lebenslauf werdegang
    interessen persönliche daten über mich weiterbildung
    doświadczenie zawodowe wykształcenie umiejętności języki projekty certyfikaty mnie zainteresowania
    профіль досвід роботи освіта навички мови контакти проєкти проекти сертифікати себе мене резюме інтереси
    профиль опыт работы образование навыки языки контакты проекты сертификаты обо мне интересы
    expérience expériences professionnelle professionnelles formation compétences langues projets certificats centres intérêt intérêts coordonnées propos
    perfil experiencia experiência profesional profissional educación educação formación formação habilidades idiomas proyectos projetos
    certificados contacto contato sobre
    profilo esperienza professionale istruzione formazione competenze lingue progetti certificati contatti""".split())
NUMBER_OF_PAGE = re.compile(r"(?:^|[\s|,\u00b7\u2022\u2013\u2014-]+)(?P<page>page|p\.|seite|stron\w*|стор\w*|стр\w*)?\s*\d{1,2}(?:\s*(?:/|of|von|z|з|из)\s*\d{1,2})?\s*$"
                            r"|^\s*\d{1,2}(?:\s*/\s*\d{1,2})?[\s|,\u00b7\u2022\u2013\u2014-]+", re.I)
PAGE_NUMBER = re.compile(r"[\s|.()-]*(?:page|p\.|seite|stron\w*|стор\w*|стр\w*)?[\s|.()-]*\d(?:\s*(?:/|of|von|z|з|из)\s*\d)?[\s|.()-]*", re.I)


def joined_pages(pages):
    """The text of the pages of a file as if they were one: what its program repeats on them stands there once, at the beginning or at the
    end - the lines at the top or the foot of a page that the page before or behind it has there too, and the numbers of the pages. A
    sentence goes on over the page then, and a title in a header hides no wrong one below."""
    lines = [[line for line in page.splitlines() if line.strip()] for page in pages]
    alike = [[" ".join(re.sub(rf"(?<!\d){n}(?!\d)", "#", line, count=1).split()) for line in page] for n, page in enumerate(lines, 1)]

    def repeated(n, sign):                        # how many lines at the top (1) or the foot (-1) of a page are no part of its text
        def same(other, k):
            return 0 <= other < len(alike) and k < min(len(alike[n]), len(alike[other])) and alike[n][::sign][k] == alike[other][::sign][k]
        count = 0
        while count < min(3, len(lines[n])) and (same(n - 1, count) or same(n + 1, count) or (
                PAGE_NUMBER.fullmatch(lines[n][::sign][count]) and re.search(r"\d", lines[n][::sign][count])[0] == str(n + 1))):
            count += 1
        return count

    heads, feet, body = {}, {}, []
    for n, page in enumerate(lines):
        top = repeated(n, 1)
        foot = min(repeated(n, -1), len(page) - top)
        for k in range(len(page)):
            if k < top or k >= len(page) - foot:
                if not PAGE_NUMBER.fullmatch(page[k]):
                    (heads if k < top else feet).setdefault(alike[n][k], page[k])
            else:
                body.append(page[k])
    return "\n".join([*heads.values(), *body, *feet.values()])


def lines_apart(resume, lines, explained=None):
    """[(line, whether it says something that resume.json does not say)] for the lines of a file which another program wrote or somebody
    changed: those that do not stand in resume.json in one run, figure by figure, as words of their own, or stand there less often. A line
    that only puts its words in another order says nothing new, but whose dates it shows is for a person to see. Headings, page numbers and
    lines that hold nothing but whole texts of one entry ("Fabrikam, Remote") are left out; those go into the set `explained`."""
    from build_resume import ascii_dates, cert_line, clean, printed_texts, validate
    try:
        data = ascii_dates(validate(clean(copy.deepcopy(resume))))
    except SystemExit:                            # nothing can be built from it now: main() says so
        return []
    printed = "\n".join(printed_texts(data))
    entries = [[data["name"], data["headline"], *(text for _, text in printed_parts({"contact": data["contact"]}))]]           # short texts that stand together
    entries += [[text for key, text in printed_parts({section: [entry]}) if key not in ("intro", "bullets", "description")]
                for section in ("experience", "projects", "education") for _, entry in items_of(data, section)]
    entries += [[str(c.get("name") or ""), str(c.get("issuer") or ""), *sorted(years(cert_line(c)))[-1:]] for _, c in items_of(data, "certifications")]
    sentences = [text for section in ("summary", "languages", "skills", "experience", "projects") for key, text in printed_parts({section: data.get(section)})
                 if key in ("summary", "languages", "items", "intro", "bullets", "description")]
    groups = ["\n".join(some) for some in entries] + [f"{one['label']}\n{one.get('items') or ''}" for _, one in items_of(data, "skills")] + sentences
    lines = [" ".join(line.split()) for line in lines if line.strip()]
    said, out = Run(f"\n{BORDER}\n".join(groups)), {}
    facts = [[mine for mine in map(Run, some) if mine.run] for some in entries]
    kinds = {}                                    # {the run of a fact: what it is}
    for key, text in [("name", data["name"]), ("headline", data["headline"]), *(("contact", text) for _, text in printed_parts({"contact": data["contact"]})),
                      *printed_parts({key: data.get(key) for key in ("experience", "projects", "education", "certifications")}, ("issued",)),
                      *(("year", year) for _, c in items_of(data, "certifications") for year in years(cert_line(c)))]:
        kinds.setdefault(Run(text).run, set()).add(key)
    for mine in facts[0]:
        mine.telephone = "contact" in kinds[mine.run] and bool(numbers_in(mine.text))
    contacts = [mine for mine in facts[0] if kinds[mine.run] & {"name", "contact"}]
    titles = {Run(str(entry.get(key) or "")).run for section, keys in ENTRIES.items() for _, entry in items_of(data, section) for key in keys[:2] if key != "dates"}
    places = [mine for mine in map(Run, {str(job.get("location") or "") for _, job in items_of(data, "experience")}) if mine.run]
    header = facts[0] + [mine for mine in map(Run, (job.get("title") or "" for _, job in items_of(data, "experience"))) if mine.run]          # above a page
    bullets = {sign for sign in "o\u00d8\u00fcvqn\u00e0\u00e8" if sum(line.startswith(f"{sign} ") for line in lines) > 1}         # what Word's own signs become

    def is_heading(line):
        words = re.findall(r"[^\W_]+", line.casefold())
        return line.casefold().rstrip(":.") in HEADINGS or 0 < len(words) < 7 and all(word in OWN_HEADING for word in words)

    def tiles(mine, some):
        """(which letters of a line belong to no whole text of these, whether a title or a company is among them, the texts it does not hold)"""
        free, title, left = [True] * len(mine.run), False, []

        def country_sign(some, n):                # "351 555 0142" is not yet "+351 555 0142"
            return any(some.touch.get((0, place)) == "+" for _, _, place in some.figures.get(n, ()))

        for fact in sorted(some, key=lambda fact: -len(fact.run)):
            for start in mine.places(fact.run):
                end = start + len(fact.run)
                if all(free[start:end]) and mine.alone(start, len(fact.run)) and unlike(fact, start, mine, telephone=fact.telephone) == [] and not (
                        fact.telephone and any(country_sign(fact, n) != country_sign(mine, start + n) for n in fact.figures)):
                    free[start:end], title = [False] * len(fact.run), title or fact.run in titles
                    break
            else:
                left.append(fact)
        numbers = {"".join(digit for digit, _, _ in figure) for fact in some for figure in fact.figures.values()}
        for n, figure in mine.figures.items():    # figures that stand side by side are one in the run: "+351 555 0142 | +351 555 0143", "Feb 2021, 15"
            digits, ends = "".join(digit for digit, _, _ in figure), {0}
            for at in range(len(digits)):
                ends |= {at + len(one) for one in numbers if at in ends and digits.startswith(one, at)}
            free[n] = free[n] or len(digits) not in ends
        return free, title, left

    def made_of(mine, some):
        """2 when a line holds nothing but texts of these, in any order, with words between them that say nothing ("at", "Phone:" in front of a
        contact), 1.5 when one of them is cut off at either end of the line, 1 when it has other words beside a title or a company."""
        (free, title, left), cut_off = tiles(mine, some), False
        if all(free):
            return 0
        words = [(m[0].casefold(), [n for n, (first, _) in enumerate(mine.spans) if m.start() <= first < m.end()]) for m in re.finditer(r"['\u2019]?[^\W_]+", mine.text)]
        words = [(word, some) for word, some in words if some]             # "'21" is a whole year in the run
        for words_from_here in (words[::-1], words):          # the end of the line, and its beginning
            beside = list(itertools.takewhile(lambda one: any(free[n] for n in one[1]), words_from_here))
            while beside and beside[-1][0] in JOINING_WORDS:
                beside.pop()                      # "at Litware" for "Litware Toys"
            start, end = min((n for _, some in beside for n in some), default=0), max((n + 1 for _, some in beside for n in some), default=0)
            part = Run(mine.text[mine.spans[start][0]:mine.spans[end - 1][1] + 1]) if end - start > 2 else None
            for fact in left if part else ():
                if any(at >= 0 and fact.run[at:at + len(part.run)] == part.run and fact.alone(at, len(part.run)) and unlike(part, at, fact) == []
                       for at in (0, len(fact.run) - len(part.run))):
                    free[start:end], cut_off = [False] * (end - start), True

        def says_nothing(n):
            word, start, end = words[n][0], n, n
            if word not in IN_LABELS:
                return word in JOINING_WORDS or word in ABOUT_THE_FILE and facts[0][0].run in mine.run
            while end + 1 < len(words) and words[end + 1][0] in IN_LABELS and any(free[k] for k in words[end + 1][1]):
                end += 1                          # "Company / Location:", "Company name:": together they stand in front of a fact of either kind
            while start and words[start - 1][0] in IN_LABELS and any(free[k] for k in words[start - 1][1]):
                start -= 1
            at = words[end][1][-1] + 1
            if words[end][0] != "name" and not re.match(r"\s*:", mine.text[mine.spans[at - 1][1] + 1:]):
                start = end                       # "Position: Mobile UX Designer" is another title, "Phone no. +351 ..." a contact
            fit = {kind for label, _ in words[start:end + 1] for kind in IN_LABELS[label]}
            return any(kinds.get(one.run, set()) & fit and mine.run.startswith(one.run, at) and unlike(one, at, mine, telephone=one.telephone) == []
                       for one in itertools.chain(*facts))         # "Mobile: Jan 2017 ..." behind "UX Designer" is another title too
        if all(says_nothing(n) for n, (_, some) in enumerate(words) if any(free[k] for k in some)):
            return 1.5 if cut_off else 2
        return int(title)

    # "Jane Roe, Designer" in a header is no second "Designer".
    page = Run("\n".join(line for line in lines for mine in [Run(line)] if not (facts[0][0].run in mine.run and made_of(mine, header) == 2)))

    def times(text, mine, cut=(False, False)):
        return sum(text.alone(start, len(mine.run), *cut) and unlike(mine, start, text) == [] for start in text.places(mine.run))

    def stands(part):
        """Whether resume.json says this somewhere, if with another sign or thousands apart: compared() asks about those."""
        return not part.run or any(said.alone(start, len(part.run)) and others is not None and not any(sure for *_, sure in others)
                                   for start in said.places(part.run) for others in [unlike(part, start, said)])

    def judged(line, before="", explain=lambda: None):
        """None: resume.json says it. False: only in another order. True: it says something new."""
        cut = [re.search(r"[^\W\d_][-\u2010]$", one) is not None for one in (before, line)]          # "Product De-" / "signer"
        bare = re.sub(r"^\(?\d{1,2}[.)]\s+", "", line[2:] if line[:1] in bullets and line[1:2] == " " else line)          # a bullet of Word, "1."
        short = NUMBER_OF_PAGE.sub("", line)
        if not Run(bare).run or line.casefold().rstrip(":.") in HEADINGS or PAGE_NUMBER.fullmatch(line) or short != line and (
                not Run(short).run and re.search(r"[^\W\d]", line) or made_of(Run(short), header) == 2 and facts[0][0].run in Run(short).run
                or is_heading(short) and NUMBER_OF_PAGE.search(line)["page"]):          # "Resume - page 2", and not "Awards: 12"
            return None
        mine = next((mine for mine in map(Run, dict.fromkeys((line, bare))) if times(said, mine, cut)), None)
        if mine:                                  # "Senior Designer" once more, at an older job; not a name with a title above each page
            more = (mine.run.strip("#") or len(re.findall(r"\d+", line)) > 1) and times(page, mine, cut) > times(said, mine, cut) and not (
                made_of(mine, contacts) == 2)
            state = max(made_of(mine, some) for some in facts)
            if not more and state == 2 and in_pieces(line, {"json": printed}, True):
                explain()
            return True if more else False if state == 1.5 else None          # "Director, Contoso" out of "Deputy Director", "Contoso"
        entry = max(made_of(Run(bare), some) for some in facts)
        if entry == 2:
            explain()
            return None
        if entry == 1.5 or facts[0][0].run in Run(bare).run and made_of(Run(bare), header) == 2:          # "Jane Roe, Designer" above a page
            return False
        for place in places if not entry else ():         # "Remote Led the shop": a place in a column of its own, and a sentence
            line_here = Run(bare)
            free, _, _ = tiles(line_here, [place])
            rest = [list(some) for left, some in itertools.groupby(range(len(free)), lambda n: free[n]) if left]
            if not all(free) and all(stands(Run(line_here.text[line_here.spans[one[0]][0]:line_here.spans[one[-1]][1] + 1])) for one in rest):
                return False
        if is_heading(line):                      # "Core Competencies", and "University degree" too: a person sees it
            return False
        spoken = re.sub(rf"\b(?:{'|'.join(IN_LABELS)})\s*:", " | ", "".join(sign for _, sign in in_one_form(bare)), flags=re.I)
        parts = [part.split() for part in re.split(BETWEEN_PARTS, spoken)]
        parts = [part[cut[0] and n == 0:len(part) - (cut[1] and n == len(parts) - 1)] for n, part in enumerate(parts)]        # without half a word
        parts = [Run(" ".join(part)) for part in parts if part and " ".join(part).casefold() not in HEADINGS and not {word.casefold() for word in part} <= JOINING_WORDS]
        if not any(part.run for part in parts) and any(cut):
            return None
        return entry == 1 or not all(map(stands, parts))         # "Senior Designer": the title has a word more

    for before, line in zip(["", *lines], lines):
        shown = textwrap.wrap(line, 90, break_long_words=False, break_on_hyphens=False)          # what is new at the end of a long line was cut off
        new = judged(line, before, lambda: explained.update(shown) if explained is not None else None)
        if new is None or len(shown) == 1:
            out.update({line: new} if new is not None else {})
            continue
        some = {part: judged(part) for part in shown}
        out.update({part: one for part, one in some.items() if one is not None} if new in some.values() else {shown[0]: new})
    return list(out.items())


def quoted(texts, most=12):
    """Texts for a message, each in quotes and cut when it is long; "(...)" stands as it is."""
    shown = [t if t.startswith("(") else f'"{t if len(t) <= 110 else t[:107] + "..."}"' for t in texts[:most]]
    return ("; ".join(shown) if len(shown) > 2 else " and ".join(shown)) + (f" and {len(texts) - most} more" if len(texts) > most else "")


def every_text(value):
    """Every text in a JSON value, links too, without the entries that are left out of the resume."""
    if isinstance(value, dict):
        value = [] if value.get("include") is False else list(value.values())
    return [text for one in value for text in every_text(one)] if isinstance(value, list) else [value] if isinstance(value, str) else []


def links_apart(resume, links, text):
    """The links of a file that another program wrote which resume.json does not have, however that program writes them ("http://", a "/"
    at the end): (those that write to an address which the page does not show either, the others)."""
    from build_resume import clean
    held = every_text(clean(copy.deepcopy(resume)))
    mails = {mail.casefold() for one in held for mail in recipients(one) or mails_in(one, True)}
    numbers = [number for one in held for number in numbers_in(one)]
    pages = {bare_address(form) for one in held for page in (one, *addresses_in(one)) for form in (page, without_tracking(page))}
    seen, hidden, others = {mail.casefold() for mail in mails_in(text, True)}, [], []

    def mailboxes(some):                          # "jane.roe+cv@..." is the one of jane.roe@...
        return {re.sub(r"(?<=.)\+[^@]*(?=@)", "", mail) for mail in some}

    for link in dict.fromkeys(links):
        to = {mail.casefold() for mail in recipients(link)}
        if to and not to <= mails:
            (others if mailboxes(to) <= mailboxes(mails | seen) else hidden).append(link)
        elif not to and not any(same_number(link, x) for x in numbers) and not {bare_address(link), bare_address(without_tracking(link))} & pages:
            others.append(link)
    return hidden, others


def only_in_pdf(resume, texts, links=None, title=None, mark=None, exact=False):
    """Lines of a PDF from build_resume.py that resume.json does not say: a bullet, a degree or a figure that was taken
    out or corrected after the build; where its links go, when that is not a link of resume.json: the address on the
    page can be right and a click still reach the old one; and its title, which names the role. [] when the whole text of
    the PDF is the text that the builder prints from resume.json now, or printed when a certificate still was
    "Name – Issuer, 2019" (before 2.6); what cannot be named by its line is named in general. mark: the code that the
    builder writes into the file since 2.19; it tells what the text does not: a space between two words, or a link on another
    word. exact: the text of a DOCX, where every space counts. A ValueError says why nothing can be built from it."""
    from build_resume import (MARK, ascii_dates, ascii_link, cert_line, clean, document_mark, document_title, included,
                              printed_texts, validate)
    raw = clean(copy.deepcopy(resume))
    try:
        data = ascii_dates(validate(copy.deepcopy(raw)))
    except SystemExit as exc:                     # fail(): "error: ..."
        raise ValueError(str(exc.code).removeprefix("error: ")) from exc
    certificates = {cert_line(c): c["name"] for c in included(data["certifications"])}
    now = printed_texts(data)
    older = [f"{certificates[t]} -{t[len(certificates[t]) + 1:]}" if t != certificates.get(t, t) else t for t in now]
    said = [shown_signs("\n".join(some), exact) for some in (now, older)]

    def says(text, one):
        if exact:
            return shown_signs(text, exact) == one
        parts = re.split(r"(?<=\d)\s*\n\s*(?=\d)", text)       # a word longer than the line: its end can stand between two digits
        out = re.escape(shown_signs(parts[0]))
        for before, behind in zip(parts, parts[1:]):
            long = len(re.search(r"\S*$", before)[0]) + len(re.match(r"\S*", behind)[0]) >= 30       # the builder breaks no shorter one
            out += (" ?" if long else " ") + re.escape(shown_signs(behind))
        return re.fullmatch(out, one) is not None

    def runs(targets):
        return [(link, len(list(some))) for link, some in itertools.groupby(targets)]

    def in_turn(contact, written):
        return runs(written(target) for target in (str(c.get("link") or "").strip() for c in included(contact or [])) if target)

    def as_built(some):                           # a link over the end of a line stands there twice, so more is no change
        found = runs(links)
        return [link for link, _ in found] == [link for link, _ in some] and all(n >= m for (_, n), (_, m) in zip(found, some))

    # As this builder writes them; as 2.11 to 2.18 did, without adding "https://"; and as they stand in the file, before.
    built = [in_turn(data["contact"], ascii_link), in_turn(raw.get("contact"), lambda link: re.sub(
        r"[^\x00-\x7f]+", lambda m: quote(m[0]), link)), in_turn(raw.get("contact"), str)]
    stale = []
    if links is not None and not any(map(as_built, built)):
        stale = [f"(a link to {link})" for link in dict.fromkeys(links) if not any(link in dict(some) for some in built)] or [
            "(a link is missing, or leads where another one should)"]
    if title is not None and shown_signs(title) != shown_signs(document_title(data)):
        stale.append(f'(the title "{title}")')
    if any(unicodedata.bidirectional(c) in ("R", "AL") for c in said[0]):          # pypdf turns such words round
        texts = {"pdfplumber": texts["pdfplumber"]}
    if any(says(t, one) for t in texts.values() for one in said):
        if mark and mark.startswith(f"{MARK}-") and mark != document_mark(data) and not stale:
            stale = ["(something that the page does not show, such as a space between two words or the place of a link)"]
        return stale
    lines = [" ".join(line.split()) for line in texts["pdfplumber"].splitlines()]
    return (list(dict.fromkeys(x for x in lines if not any(shown_signs(x, exact) in one for one in said))) or [
        "(a text that stands there twice or in another order)"]) + stale


CANNOT_DRAW = "the builder cannot draw "


def drawn_wrong_words(data, text):
    """The words of the resume (of the PDF when there is no JSON) that build_pdf() draws in a way that nobody can read."""
    from build_resume import clean, drawn_wrong, printed_texts, validate
    if data is not None:
        try:
            text = " ".join(printed_texts(validate(clean(copy.deepcopy(data)))))
        except SystemExit:                        # nothing can be built from it now: main() says so
            pass
    words = [w.strip(".,;:!?()|") for w in text.split() if any(map(drawn_wrong, w))]
    return list(dict.fromkeys(words))


def built_by_the_kit(metadata):
    """Whether build_resume.py made the PDF: its title, its library, and one name as author and creator, which no other script
    writes. Another program breaks lines, orders and signs text in ways of its own, so its whole text is not compared."""
    producer, title, author, creator = (str((metadata or {}).get(key) or "") for key in ("/Producer", "/Title", "/Author", "/Creator"))
    return "ReportLab" in producer and re.search(r" - Resume(?: - |$)", title) is not None and author == creator


def last_page_fill(pdf):
    """How much of the last page's height holds text, 0-1, with the first page's top margin taken for both ends."""
    if len(pdf.pages) < 2:
        return 1.0
    first, last = pdf.pages[0], pdf.pages[-1]
    if not first.chars or not last.chars:
        return 0.0
    margin = min(c["top"] for c in first.chars)
    room = last.height - 2 * margin
    return max(0.0, min(1.0, (max(c["bottom"] for c in last.chars) - margin) / room)) if room > 0 else 1.0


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
    labels = {**LABELS, **{key: " ".join(str(label).replace("\u00ad", "").split()) for key, label in
                           (((resume or {}).get("meta") or {}).get("labels") or {}).items()}}        # as the page prints them

    # A first resume may have no jobs at all; dropping jobs the master file has is a mistake.
    no_jobs = resume is not None and not any(j.get("include", True) for j in jobs(resume)) and not jobs(master)
    required = [k for k in REQUIRED if not (k == "experience" and no_jobs)]

    try:
        reader = PdfReader(pdf_path)
        by_page = {"pypdf": [pg.extract_text() or "" for pg in reader.pages]}
        links, notes = link_targets(reader), added_notes(reader)
        with pdfplumber.open(pdf_path) as pdf:
            by_page["pdfplumber"] = [pg.extract_text() or "" for pg in pdf.pages]
            texts = {parser: "\n".join(pages) for parser, pages in by_page.items()}
            used_fonts = {c.get("fontname", "") for pg in pdf.pages for c in pg.chars}
            invisible, filled = hidden_text(pdf), last_page_fill(pdf)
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

    from build_resume import as_reportlab_wrote_it, clean, drawn_wrong, state_of, validate
    turned = any(map(drawn_wrong, "".join(labels.values())))
    for name, text in texts.items():
        present, in_order, missing = section_report(text, labels, required)
        if turned and (missing or not in_order):  # "כישורי UX": pypdf gives neither this nor its mirror image
            present, in_order, missing = section_report(texts["pdfplumber"], labels, required)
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
    # outbox.py sends the DOCX of a resume in such a script, never this PDF. A word or two of it are a warning.
    letters = [c for c in text if c.isalpha()]
    report["script_drawn_wrong"] = built_by_the_kit(reader.metadata) and (
        turned or 5 * sum(map(drawn_wrong, letters)) > len(letters))
    placeholders = sorted(set(PLACEHOLDER.findall(text)))
    if placeholders:
        problems.append(f"unfilled placeholders {placeholders} - a resume must not contain [brackets]: "
                        "use a confirmed fact or drop the phrase")
    # Both parsers: letters set apart by character spacing ("C O N T O S O" to pdfplumber) are one word to pypdf.
    if any(re.search(r"\(\s*unconfirmed\s*\)", norm(t), re.I) for t in texts.values()):
        problems.append('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out')

    if args.forbid:
        entries = [t for words in term_groups(load_json(args.forbid), args.forbid).values() for t in words]
        # They go out with the file too. "%C3%A9tudes" and "acme%20bank" are read as the words they are.
        unseen = norm(" ; ".join([*meta.values(), *map(unquote, links), *notes]))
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
            problems.append(f"forbidden terms in the PDF's title, subject or link targets: {hidden} - " + (
                "change meta.target_role or the link" + (", or build a PDF without the notes on its pages" if notes else "")
                if built_by_the_kit(reader.metadata) else "change them in the program that made the PDF"))

    unreadable = any(r["unreadable_glyphs"] for r in report["parsers"].values())
    ours, state, foreign = built_by_the_kit(reader.metadata), state_of(pdf_path), []
    report["made_by_the_kit"], report["state"] = ours, state
    if resume is not None and not unreadable:     # letters the font cannot draw are reported above
        report["not_in_pdf"], report["only_in_pdf"], report["other_figures"] = [], [], []
        # In the properties as pypdf reads them: PDFium writes them without a space, a password hides them in the file.
        mark = re.search(r" (r\d+-[0-9a-f]{12}) [0-9a-f]{12}$", str((reader.metadata or {}).get("/Producer") or ""))
        if mark and state != "built" and not (ours and notes):
            problems.append("the PDF was changed after the build - write what has to stay into the resume JSON, then build the PDF again (the "
                            "builder keeps this one beside it)")
        if ours:
            advice = "it was built from another version; build it again"
            report["not_in_pdf"] = not_in_pdf(resume, texts)
            try:
                report["only_in_pdf"] = only_in_pdf(resume, texts, links, meta.get("Title", ""), mark and mark[1])
            except ValueError as exc:
                problems.append(f"no PDF can be built from the resume JSON as it is now ({exc}) - correct it, then build "
                                "the PDF again")
            size_of_page = str(((resume.get("meta") or {}) if isinstance(resume.get("meta"), dict) else {}).get("page_size") or "").strip().lower()
            if size_of_page in ("a4", "letter") and (float(reader.pages[0].mediabox.width) > 604) != (size_of_page == "letter"):
                foreign.append(f"the pages of the PDF are not the size that the resume JSON asks for ({size_of_page}) - build it again without "
                               "--page-size, or change meta.page_size")
            if not mark and not as_reportlab_wrote_it(pdf_path.read_bytes()):
                foreign.append("another program has saved this PDF again after the build, and only its texts and links were compared - look at every "
                               "page, or build it again")
        else:
            advice = (f"another program made this PDF, so change it there or bring the JSON in line with it ({AS_IN_THE_MASTER})")
            try:
                validate(clean(copy.deepcopy(resume)))
            except SystemExit as exc:
                problems.append(f"no resume can be built from the resume JSON as it is now ({str(exc.code).removeprefix('error: ')}), so the lines of the "
                                "PDF were not compared with it - correct it")
            bodies = {parser: joined_pages(pages) for parser, pages in by_page.items()}
            report["not_in_pdf"], pieces, report["other_figures"] = compared(resume, bodies)
            hidden, others = links_apart(resume, links, texts["pdfplumber"])
            problems += [f'a link in the PDF leads to "{link}", an address that neither its page nor the resume JSON shows - {advice}' for link in hidden]
            apart = sorted(lines_apart(resume, bodies["pdfplumber"].splitlines()), key=lambda one: not one[1])
            report["other_lines"], report["new_lines"] = [line for line, _ in apart], [line for line, new in apart if new]
            foreign.append("another program made this PDF, not build_resume.py: its words, figures and links were compared with the resume JSON, which "
                           "is what the other checks read - read it whole, and look yourself at its other signs and at which bullets stand under which job"
                           + (f'; a viewer shows its title, "{meta["Title"]}"' if meta.get("Title") else ""))
            if apart:
                foreign.append(f"lines of the PDF that the resume JSON does not say, or says in another order: {quoted(report['other_lines'])}")
            if pieces:
                foreign.append("texts of the resume JSON that stand in the PDF in pieces, in another order (a table, a page number between them), or fewer "
                               f"or more times: {quoted(pieces)} - compare each one by eye, its figures and dates too")
            if others:
                foreign.append(f"links in the PDF that the resume JSON does not have lead to {quoted(others)} - look whether they are right")
            foreign += [f'the PDF shows the e-mail address "{near}" and the resume JSON "{mail}" - compare them letter by letter'
                        for mail, near in longer_mail(resume, texts)]
            foreign += [f'the PDF shows "{theirs}" where the resume JSON says "{mine}" - look at the page: is it the same?'
                        for mine, theirs, sure in report["other_figures"] if not sure]
        for other, what in ((report["not_in_pdf"], "the PDF does not show what the resume JSON says"),
                            (report["only_in_pdf"], "the PDF shows what the resume JSON does not say")):
            if other:
                more = f" and {len(other) - 1} more text{'s' if len(other) > 2 else ''}" if len(other) > 1 else ""
                problems.append(f"{what}: {quoted(other[:1])}{more} - {advice}")
        problems += [f'the PDF shows "{theirs}" where the resume JSON says "{mine}" - {advice}'
                     for mine, theirs, sure in report["other_figures"] if sure]
    fact_warnings, contact_warnings = [], []
    if resume is not None:
        wrong, contact_warnings = links_elsewhere(resume)
        problems += wrong
    if args.master:
        mismatches = compare_with_master(resume, master)
        report["master_mismatches"] = mismatches
        report["facts_not_in_master"], fact_warnings = facts_not_in_master(resume, master)
        report["unconfirmed"] = unconfirmed_facts(resume, master)
        problems += mismatches + report["facts_not_in_master"]
        problems += [f'"{fact}" is marked "(unconfirmed)" in the master resume and printed here without the marker - '
                     "confirm it with the user, or leave it out" for fact in report["unconfirmed"]]
        fact_warnings += [f'"{fact}" is marked "(unconfirmed)" in the master resume, and the resume has the same word '
                          "- look whether it says that: then confirm it with the user, or leave it out"
                          for fact in unconfirmed_doubts(resume, master)]
        report["contacts_not_in_master"] = strange = contacts_not_in_master(resume, master)
        if strange:
            fact_warnings.append(f"contacts that the master resume does not hold: {strange[:6]} - compare them letter by letter: "
                                 "an answer to a former number or to a wrong address never arrives")
        if not translated(resume):
            report["languages_not_in_master"] = strange = languages_not_in_master(resume, master)
            if strange:
                fact_warnings.append(f"languages or levels that the master resume does not hold: {strange[:6]} - correct them, or "
                                     "let the user confirm them and add them to the master file")

    if args.keywords:
        report["keywords"] = {}
        for group, words in term_groups(load_json(args.keywords), args.keywords).items():
            missing = [w for w in words if not found(department(norm(w)), department(text))]
            total = len(words)
            report["keywords"][group] = {
                "covered": total - len(missing), "total": total,
                "coverage_pct": round(100 * (total - len(missing)) / total) if total else None,
                "missing": missing}

    warnings = contact_warnings
    if report["script_drawn_wrong"]:
        warnings.append(f"{CANNOT_DRAW}this script right (Hebrew, Arabic, Hindi and others), so nobody can read the PDF - send the "
                        "DOCX (build_resume.py --docx)")
    elif built_by_the_kit(reader.metadata) and any(map(drawn_wrong, text)):
        words = drawn_wrong_words(resume, text)
        warnings.append(f"{CANNOT_DRAW}these words right in the PDF: {' '.join(words[:8])}{' ...' if len(words) > 8 else ''} - write them in "
                        "Latin letters, or send the DOCX (build_resume.py --docx)")
    if notes:
        said = f"another program has put something on its pages: {notes[:20]}"
        if built_by_the_kit(reader.metadata):
            problems.append(f"{said} - a reader sees it. When it is a correction, write it into the resume JSON first; then build "
                            "the PDF again (the builder keeps this one beside it)")
        else:
            warnings.append(f"{said} - a reader sees it: look whether it is meant to go out")
    warnings += foreign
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
    if report["pages"] > 1 and filled < 1 / 3:
        warnings.append(f"page {report['pages']} is only about {round(100 * filled)}% full - a last page needs at least a "
                        "third: cut the text to one page less, or bring back a proof that was cut")
    if args.master:
        warnings += fact_warnings + better_titles(resume)
        report["numbers_not_in_master"] = figures = numbers_not_in_master(resume, master)
        if figures:
            warnings.append(f"numbers that the master resume does not hold: {figures[:12]} - each one needs a source: a "
                            "count worked out from the dates is fine, any other figure is confirmed by the user and "
                            "written to the master file first")
        if not translated(resume):                # a translated skill has other words
            report["skills_not_in_master"] = skills = skills_not_in_master(resume, master)
            if skills:
                warnings.append(f"skills that the master resume does not hold: {skills[:12]} - take them out, or let the "
                                "user confirm them and add them to the master file")
        warnings += expired_certificates(resume, master)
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
        elif len(words_of(posting_body(posting))) < POSTING_WORDS:
            warnings.append(f"{Path(args.vacancy).name} holds almost no text of the posting - the echo check compared "
                            "nothing; save the whole posting there")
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
