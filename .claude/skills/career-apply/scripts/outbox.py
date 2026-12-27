#!/usr/bin/env python3
"""Guard and log for outgoing job applications. It never sends anything itself.

Usage (from the project root, with the kit's venv interpreter):
    python outbox.py check   FOLDER                   prints the problems, notes and package code
    python outbox.py audit   FOLDER --code CODE --verdict GO|NO-GO   the reviewer's verdict on that code
    python outbox.py approve FOLDER --code CODE       after the user said yes to exactly that package
    python outbox.py begin   FOLDER                   right before the final button; refuses if unsafe
    python outbox.py finish  FOLDER --status sent|failed|unconfirmed --evidence TEXT [--sent-on YYYY-MM-DD]
    python outbox.py handoff FOLDER --code CODE --evidence TEXT   after the user's yes to hand it over
    python outbox.py list    [--project ROOT]

FOLDER is career/applications/<date>_<company>_<role>. It holds application.json:
{
  "vacancy": {"key": "indeed:0123abcd", "title": "Product Designer",
              "company": "Northwind", "url": "https://..."},   (url may be "" for an other:... key)
  "channel": "company-site | gmail | linkedin-easy-apply | linkedin-message | indeed | dou | djinni | manual",
  "from": "account the message is sent from (gmail: the address)",
  "recipient": {"name": "", "address": "jobs@northwind.example", "source": "the posting"},
  "subject": "Application: Product Designer - First Last",   (gmail)
  "message_file": "message.md",                               (null if the form has no text field)
  "attachments": ["First_Last_Designer_Northwind.pdf"],       (the resume, one file)
  "extra_attachments": ["Northwind_Checkout_Redesign.pdf"],   (optional, see below)
  "form_answers": [{"question": "", "answer": ""}],
  "repeat_reason": "the user's words"     (only when the user insists on a repeat or a follow-up)
}
extra_attachments: files that go out besides the resume, only in a message on top of an application
(a follow-up or a thank-you note: a folder <folder>_followup, _followup2, ... sent by gmail,
linkedin-message or manual) - a portfolio or a work sample the user asked to add, PDF or DOCX, in the
folder. Never a private note or the resume again. Their words, what goes out with them unseen
(properties, XMP packets, the earlier properties a PDF update leaves, comments and their authors,
tracked changes, field codes, picture descriptions, bookmarks) and their link targets are checked
against forbid.json (what a program writes about itself - its name and version, its IDs, a
vendor's schemas, a photo's camera, the fonts' registry - does not count); a local path in the
properties or link targets, an e-mail address in the properties or comments, or a file embedded
inside is refused.
The same holds for a resume that goes out as a DOCX (its PDF is read by check_resume.py), and its
words are compared with resume.json.
--sent-on: the day the user sent a hand-off, when it is reported later; the follow-up counts from it.
Status, approval, the audit's verdict and history are kept in send-log.json, which only this
script writes. Its "schema" is 1 or absent; a log with a newer or any other schema is refused,
never rewritten. Fields added later to schema 1 ("audit", "package" and "sources" in "approval",
"via", "code" and "approval_withdrawn" in a hand-off's history entry, "sent_on" in a "sent" one) are
only added: an older kit reads such a log. "no_go_codes" keeps every NO-GO until an audit of the same code says GO, also
when another version was audited in between; "no_go_at" in "approval" marks a yes that a NO-GO
for its code came after: begin then needs a new yes.

Status: prepared -> approved -> sending -> sent | failed | unconfirmed; prepared, approved or
failed -> handed-off (only through handoff, with the code shown).
The code stands for the package and its sources: application.json, the message and the files that
go out, and what the audit reads besides them - candidate.md, master-resume.json, the folder's
resume.json, vacancy.md and forbid.json, the kit's version and, for a message on top of an
application, that application's package. A change to any of them is a new code: a new audit, a
new yes. begin needs a GO from the audit for the code it sends.
forbid.json may be a list (every term blocks) or {"claim": [...], "disclosure": [...]}:
"claim" terms block the resume and are notes elsewhere, because "I have not used X" is
an honest sentence; every other term blocks everywhere.
Exit code 0 = fine, 1 = refused or problems found.
"""
import argparse
import copy
import datetime as dt
import errno
import functools
import hashlib
import html
import io
import itertools
import json
import os
import re
import stat
import subprocess
import sys
import textwrap
import time
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

sys.dont_write_bytecode = True                    # no __pycache__ inside the skill folders
CHECKER = Path(__file__).resolve().parents[2] / "career-resume-tailor" / "scripts" / "check_resume.py"
KIT_JSON = Path(__file__).resolve().parents[2] / "career-kit-share" / "kit.json"
sys.path.insert(0, str(CHECKER.parent))
try:
    from check_resume import (AS_IN_THE_MASTER, CANNOT_DRAW, ECHO_WORDS, HEADINGS, LEGAL, LEGAL_AFTER, LEGAL_WORDS, UNSPACED, bare_parts, compared,
                              echo_lifts, forbidden, keyword_terms, lines_apart, links_apart, longer_mail, norm, not_in_pdf, only_in_pdf, pdf_actions,
                              pdf_targets, quoted, rejoined, term_groups, term_regex, unaccented, without_legal_form)
except ImportError:
    sys.exit(f"error: {CHECKER} is missing or older than career-apply - install both skills from the same "
             "version of the kit")

CHANNELS = ("company-site", "gmail", "linkedin-easy-apply", "linkedin-message", "indeed", "dou", "djinni", "manual")
STATUSES = ("prepared", "approved", "sending", "sent", "failed", "unconfirmed", "handed-off")
TAKEN = ("sending", "sent", "unconfirmed")        # may already be with the employer
FINISH_FROM = {                                   # which results can be recorded from where
    "prepared": ("sent",), "approved": ("sent", "failed"),   # failed: it will not go out
    "sending": ("sent", "failed", "unconfirmed"),
    "unconfirmed": ("sent", "failed"), "handed-off": ("sent", "failed"),
    "failed": ("sent", "failed"), "sent": ("sent", "failed")}
HANDOFF_FROM = ("prepared", "approved", "failed")  # handed-off is reached only through handoff, with the code shown
VERDICTS = ("GO", "NO-GO")
DAILY_LIMIT = 5                                   # LinkedIn and Indeed together: account risk
LIMITED = ("linkedin-easy-apply", "linkedin-message", "indeed")
APPROVAL_HOURS = 24
LOG_SCHEMA = 1                                    # the send-log.json format this script reads; a newer one is refused
FIELDS = {"vacancy", "channel", "from", "recipient", "subject", "message_file", "attachments",
          "extra_attachments", "form_answers", "repeat_reason"}
EMAIL = re.compile(r"[A-Za-z0-9_.+'&-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")        # of a recipient or a sender
FOLLOWUP_FOLDER = re.compile(r"_follow[-_]?up\d*$", re.I)       # a message on top of an application (tracker.py: the same)
MESSAGE_CHANNELS = ("gmail", "linkedin-message", "manual")      # a thread that takes a file besides the resume
EXTRA = "extra attachment "                                     # the label of such a file in the checks below
IN_BYTES = " (left in its bytes)"                               # and of what only its bytes show, in no property
IN_TEMPLATE = " (building blocks of its template)"              # and of the texts that Word offers to insert
# Where a file came from on this computer, as it can stay in the file's properties or links: a file: link or a network
# share (smb://, afp://, \\server\share), a home folder (/Users/jane, /home/jane, C:\Users\jane, /mnt/c/Users/jane, ~/),
# a disk (/Volumes/Work, /media/jane, /run/media/jane) or a Windows drive (D:\Clients\..., C:/Projects/...). A path counts
# only at the start of a word or after "." (../Users/jane), so a web address (example.com/home/jobs) is none.
LOCAL_PATH = re.compile(r"(?<![\w.+-])(?i:file|smb|afp|nfs|cifs):/+[^\s\"'<>]*"
                        r"|(?<![^\s\"'(<>\[=,;.])(?:(?:/mnt/[a-z]|/run|[A-Za-z]:)?[\\/](?i:users|home|documents and settings"
                        r"|volumes|media)[\\/][^\\/\s\"'<>]+|[A-Za-z]:[\\/][^\s\"'<>]+|~[\\/][^\s\"'<>]+"
                        r"|\\\\[^\\\s\"'<>]+\\[^\s\"'<>]*)")
ADDRESS = re.compile(r"[^\s@<>]+@[^\s@<>]+")                                 # what is read as one, not as a name: "Net@Zorq GmbH" is a name
# Whole, as MAIL is: a hidden "roe@example.com" does not stand on the page in "jane&roe@example.com". In the bytes of a file a letter such as
# "é" can be two others, so there only the plain ones count.
MAIL_SEEN = re.compile(r"(?<![\w.+'&-])[.+'&-]*(\w[\w.+'&-]*@[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,})(?![^\W_]|-)")
MAIL_IN_BYTES = re.compile(r"(?<![A-Za-z0-9_.+'&-])[.+'&-]*([A-Za-z0-9_][A-Za-z0-9_.+'&-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![A-Za-z0-9-])")
XML_SIGNS = re.compile(r"&(?:amp|apos|#0*(?:38|39|64)|#x0*(?:26|27|40));", re.I)      # "&", "'" and "@"; "&region" is no sign
# A picture's file name is no address: "Step 1@2x.png" ends in a file type, which no mail domain does.
NOT_A_MAIL = re.compile(r"@(?:[\w-]+\.)*example\.(?:com|org|net)$"
                        r"|\.(?:png|jpe?g|gif|svg|webp|heic|tiff?|bmp|psd|sketch|fig|pdf|docx?|xlsx?|pptx?|mp4)$", re.I)
# What a program writes about itself - its name and version, the schemas it uses, its IDs for files, the camera and
# the raw settings of a photo, the registry of its fonts - is the tool's, not the user's: a forbidden name in it
# ("Microsoft Office Word", "Adobe XMP Core", "Intel Mac OS X", "adobe:docid:photoshop:...") counts for nothing. Those
# strings are still read for paths and addresses. A schema counts as a tool's only on a known vendor's host, so a
# client's own namespace, a template's name and font names are still read for forbidden terms.
SCHEMA_HOSTS = (r"(?:adobe:ns:meta/?|https?://(?:[\w-]+\.)*(?:adobe\.com|microsoft\.com|openxmlformats\.org|purl\.org"
                r"|w3\.org|apple\.com|iptc\.org|cipa\.jp|useplus\.org|google\.com|aiim\.org)(?:[/#][^\"']*)?)")
TOOL_FIELDS = (r"CreatorTool|Producer|Application|AppVersion|softwareAgent|xmptk|parameters|DocumentID|InstanceID"
               r"|OriginalDocumentID|documentID|instanceID|DocumentAncestors|CreatorSubTool|format|ColorMode|ICCProfile|Make|Model"
               r"|Software|LensModel|Lens|SerialNumber")
TOOL_STRINGS = re.compile(
    rf"""\b[\w:.-]+=(["']){SCHEMA_HOSTS}\1"""
    rf"""|\b(?:[\w.-]+:)?(?:{TOOL_FIELDS})=(["']).*?\2"""
    rf"""|<((?:[\w.-]+:)?(?:{TOOL_FIELDS}))\b[^>]*(?<!/)>.*?</\3>"""        # not <x:DocumentID/>: it has no end
    r"""|<(crs:\w+)\b[^>]*(?<!/)>.*?</\4>|\bcrs:\w+=(["']).*?\5"""
    r"""|adobe:docid:[^\s"'<>]*|xmp\.[id]id:[^\s"'<>]*|application/vnd\.[\w.+-]+"""
    r"""|^(?:Producer|Creator): [^\n]*$"""
    r"""|/(?:Producer|Creator|Registry|Ordering)\s*(?:\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|/[^\s/<>\[\]()]*"""
    r"""|<[0-9A-Fa-f\s]*>)""", re.S | re.M)
# What the DOCX format itself writes into the properties: the names of its elements ("<Words>0</Words>" is no mention of
# a client called Words), the labels of the statistics, Word's own template. The name of a property is the user's.
PDF_FRAME = re.compile(r"^(?:CreationDate|ModDate|Trapped): [^\n]*$|^(?:Title|Author|Subject|Keywords): ", re.M)
# The same between the texts of a PDF: "2 0 R", the names of its keys and types. The keys that a program adds and the names of fonts stay.
PDF_WORDS = """Type Subtype Root Info Size Prev Next First Last Parent Kids Count Catalog Pages Page PageMode PageLayout PageLabels UseNone UseOutlines OneColumn SinglePage
    Contents Resources MediaBox CropBox ArtBox TrimBox BleedBox Rotate Annot Annots Link Border Rect URI Action GoTo Dest Dests Names Outlines Title Author Subject Keywords
    CreationDate ModDate Trapped True False Font FontDescriptor FontName FontFamily FontBBox FontFile FontFile2 FontFile3 Ascent Descent CapHeight XHeight AvgWidth MaxWidth
    Leading StemV StemH Flags ItalicAngle MissingWidth FirstChar LastChar Widths Encoding Differences BaseFont DescendantFonts CIDSystemInfo CIDToGIDMap Identity ToUnicode
    TrueType Type0 Type1 Type3 ProcSet PDF Text Image ImageB ImageC ImageI XObject Form Matrix BBox ColorSpace DeviceRGB DeviceGray DeviceCMYK ICCBased Indexed ExtGState
    Pattern Shading Function Domain Range Decode Width Height BitsPerComponent Interpolate Mask SMask Group Transparency Properties Length Length1 Length2 Length3 Filter
    FlateDecode DCTDecode ASCII85Decode LZWDecode DecodeParms Predictor Columns Colors XRef ObjStm Index Extends XML Metadata ID Lang MarkInfo Marked StructTreeRoot StructElem
    StructParent StructParents ParentTree ParentTreeNextKey RoleMap Tabs Document Sect Span Figure Table TR TH TD LI Lbl LBody Artifact ViewerPreferences DisplayDocTitle
    Version Extensions Linearized AcroForm Fields Popup Highlight FreeText Widget Rows Limits Nums Open State Fit FitH XYZ Normal""".split()
PDF_SYNTAX = re.compile(r"(?:^|(?<=\r))%[^\r\n]*|\b\d+ \d+ (?:R|obj)\b|\b(?:endobj|xref|trailer|startxref)\b|/(?:[A-Za-z]{1,2}|H[1-6]|" + "|".join(PDF_WORDS)
                        + r")(?=[\s/<>\[\]()]|$)", re.M)
FIELD_SWITCH = re.compile(r"\\[*#@]\s*(?:\"[^\"]*\"|\w+)")         # "PAGE \\* Arabic \\* MERGEFORMAT": how Word writes a number
DOCX_FRAME = re.compile(
    r"<\?xml\b[^>]*>|<Template>\s*Normal(?:\.dotm?)?\s*</Template>|<HeadingPairs\b[^>]*>.*?</HeadingPairs>"
    r"|</?(?:(?:cp|dc|dcterms|dcmitype|vt|op|ap|b|ds):)?(?:coreProperties|category|contentStatus|contentType|created"
    r"|creator|description|identifier|keywords?|language|lastModifiedBy|lastPrinted|modified|revision|subject|title"
    r"|version|Properties|Template|Manager|Company|Pages|Words|Characters|CharactersWithSpaces|PresentationFormat|Lines"
    r"|Paragraphs|Slides|Notes|TotalTime|HiddenSlides|MMClips|ScaleCrop|TitlesOfParts|LinksUpToDate|SharedDoc"
    r"|HyperlinkBase|HLinks|HyperlinksChanged|DigSig|DocSecurity|property|vector|variant|lpw?str|bstr|i[1248]|ui[1248]"
    r"|int|uint|r[48]|decimal|bool|date|filetime|cy|error|array|blob|empty|null|clsid|Sources|datastoreItem"
    r"|schemaRefs?)\b"
    r"(?:\s+(?:xsi:type|baseType|size|fmtid|pid|SelectedStyle|StyleName|Version|URI|ds:itemID)=(?:\"[^\"]*\"|'[^']*'))*"
    r"(?:\s+name=(?=[\"']))?\s*/?>?", re.S)
TREE_LIMIT = 100_000                              # structure elements read for picture descriptions
# Headings that make a file a resume (with the candidate's name on it): one of each group, as a line of its own.
RESUME_HEADINGS = (re.compile(r"(?:professional |work |relevant )?experience|employment(?: history)?|work history"
                              r"|career history", re.I),
                   re.compile(r"education(?: and training)?|academic background", re.I))
TRACKING = re.compile(r"utm_|gh_src$|trk|ref|src|source$|from$|tk$|lipi|alternatechannel|position$|pagenum", re.I)
NOT_A_NAME = LEGAL | {"the", "com", "ооо", "тоо", "тзов", "прат", "пат", "зат", "ат", "ао", "пао", "пп", "чп", "фоп",
                      "ип"}                       # in Cyrillic the legal form comes first: ПрАТ «Нортвінд»
AFTER_NAME = LEGAL_AFTER - LEGAL               # legal forms at the end of a name (check_resume.py keeps the table)
                                                  # only ("Contoso KG"); a name may start with such a word
JOINING = {"and", "und", "et", "og", "och", "та", "і", "й", "и"}       # "Adatum and Litware" is "Adatum & Litware"
JOINED = ("and", "und", "et", "og", "och")         # what a domain or a handle writes for "&": "contosoetfils"
LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i"})
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ø": "oe", "å": "aa"})   # "Litwäre" is also "Litwaere"
DOTTED = re.compile(r"(?<!\w)\w(?:\.\w)+\.?(?!\w)")                    # S.A., B.V., L.L.C. are SA, BV, LLC
GLUED = 8                                         # letters of a glued name whose beginning is no chance any more
GLUED_WHOLE = 5                                   # the same when the beginning is itself a whole name: "The Zed", "thezedteam"
DEPARTMENTS = {"hr", "it", "pr", "qa", "team", "department", "talent", "people", "recruiting", "recruitment", "recruiter", "hiring", "manager",
               "careers", "jobs", "the", "and"}   # as the name of a recipient they are no company
ANONYMOUS = {"", "confidential", "anonymous", "stealth", "stealthstartup", "undisclosed"}
FILLER = {"company", "employer", "client", "mode", "startup"}   # "Confidential Company", "Stealth Mode": still hidden
PRESENT = re.compile(r"present|présent|current|now\b|today|\bdate\b|ongoing|heute|aujourd|actual|настоящ|наст\."
                     r"|сейчас|тепер|нині|сьогодн|поточн|текущ|obecn|současn|derzeit|attual|atual|[-–—+]\s*$", re.I)
SINCE = re.compile(r"\s*(?:since|from|seit|depuis|desde|з|із|від|с|от)\s", re.I)
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
SHORT_YEAR = re.compile(r"(?<![\d./])(\d{1,2})\s?[./]\s?(\d{2})(?![\d./])|([^\W\d_]{3,9})\.?\s?['’](\d{2})(?!\d)")   # 06/27, Jun '27
LOCK_WAIT = 10                                    # seconds: three commands started at once go one after another
PRIVATE_WORD = (r"(?:prep|interview|fit[-_ ]?analysis|keywords?|forbid|vacancy|study|brief"
                r"|notes|cover[-_ ]?letter)")
# A private note starts with one of these words (prep, cover-letter, interview-session-...) or
# ends with it after an underscore, as the prep file does: <Company>_<Role>_prep, <Company>_<Role>_prep.<lang>.
PRIVATE_FILE = re.compile(rf"(?:[a-z]+[-_ ])?{PRIVATE_WORD}(?:[-_ .]|$)|.*_{PRIVATE_WORD}(?:\.[a-z]{{2,3}})?$", re.I)
PLACEHOLDER = re.compile(r"\[[^\[\]\n]{1,200}\](?!\()|\{\{?[^{}\n]{1,40}\}\}?|<(?![^<>]*(?:@|://))[A-Za-z/][^<>\n]{0,40}>"
                         r"|\bTODO\b|\bTBD\b|_{3,}")
MARKDOWN = re.compile(r"^#{1,6}\s|^```|\*\*|\]\(|^subject\s*:", re.I | re.M)


class Broken(Exception):
    pass


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:          # UnicodeDecodeError is a ValueError
        raise Broken(f"{path} cannot be read as UTF-8 JSON: {exc}") from exc


def save(path, data):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                       errors="backslashreplace")  # half an emoji (\ud83d) is written back as the escape it was
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:               # Windows: the file is open elsewhere for a moment
                if attempt == 5:
                    raise
                time.sleep(0.3)
    finally:
        tmp.unlink(missing_ok=True)


def read_marker(path):
    """What a lock marker says, for a caller that has just seen a small plain file at its place: at most 65
    bytes, so that a longer text is seen as one. Something else can lie there by now. So, where the system
    has the means (POSIX), the opening does not wait for the other end of a pipe and does not follow a link,
    and the open file itself is asked what it is: b"" for all that is no plain file. A plain file that
    cannot be read is an error, as it was."""
    if os.name != "posix":
        with open(path, "rb") as stream:
            return stream.read(65)
    try:
        marker = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        if not stat.S_ISREG(os.lstat(path).st_mode):  # a link or a socket now: what does not open at all (the
            return b""                                # systems do not agree on the error for it)
        raise
    try:
        try:
            info = os.fstat(marker)
        except OSError:                           # a disk that does not describe an open file: its path is asked
            info = os.lstat(path)                 # once more. A pipe is not read: what waits in it is not ours
        return os.read(marker, 65) if stat.S_ISREG(info.st_mode) else b""
    finally:
        os.close(marker)


class Lock:
    """One outbox command that writes at a time."""
    label, displaced, stuck = b"", False, False   # for kit_update.py: what its marker says, and how the exit went
    held, by_id = None, os.name == "posix"        # and the marker itself, kept open where its ID is asked: see same()

    def __init__(self, root):
        self.path = root / ".outbox.lock"

    def __enter__(self, *, recover=True, text=""):
        """For kit_update.py - recover=False: never take a marker for a crashed run's, however old it is (one
        that turns up between its look and this call may be a restored file of a live run). text: what the
        new marker says, so that its maker knows it again among the files that may lie here later. A marker
        whose text cannot be written whole is taken away again, where the file system can tell it from a
        file that took its place. With a text the marker is also kept open (see keep_open); when this call
        fails it is closed again."""
        try:
            if recover and time.time() - self.path.stat().st_mtime > 600:
                self.path.unlink()                # left by a crashed run
        except OSError:
            pass
        patience = time.monotonic() + (LOCK_WAIT if recover else 0)
        while True:
            try:
                marker = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:               # another command of this script is done in a moment
                if time.monotonic() >= patience or self.taken().startswith("refused: a new version"):
                    sys.exit(self.taken())
                time.sleep(0.1)
        made = None
        try:
            try:
                if text:
                    rest = text.encode("ascii")
                    while rest:
                        sent = os.write(marker, rest)
                        if sent <= 0:
                            raise OSError("the lock marker could not be written")
                        rest = rest[sent:]
                    self.sync(marker)
            finally:
                try:                              # which file this call made, however the writing went
                    if text and self.by_id:
                        self.keep_open(marker)
                    elif text:
                        made = os.fstat(marker)   # noted down, where a file is not kept open (Windows)
                except OSError:                   # the system does not say which file it is.
                    pass                          # Not told: the lock works, by its text alone
                finally:
                    if self.held != marker:       # else keep_open kept this one on
                        os.close(marker)
        except (OSError, ValueError):
            try:
                if self.made_here(made):
                    self.path.unlink()            # the file this call made, not one that took its place
            except OSError:
                pass
            finally:
                self.close_held()
            raise
        except BaseException:                     # the user's stop: nothing is taken away, and nothing stays open
            self.close_held()
            raise
        self.label = text.encode("ascii")

    def taken(self):
        """What to tell when a marker lies there: an installation's says so in its text, and its file is not to be
        deleted before somebody has looked whether the kit is whole. A marker without a text can be one that an
        installation is just making. On Windows nobody looks: a file that is open here cannot be removed by its owner."""
        said = b""
        try:
            if self.by_id and stat.S_ISREG(self.path.lstat().st_mode):
                said = read_marker(self.path)
        except OSError:                           # gone since, or it cannot be read
            pass
        if said.startswith(b"kit_update.py "):
            return ("refused: a new version of the kit is being installed. If no installation is running any more, run "
                    "kit_update.py --check first: it says whether one was cut off. Then try again: a lock file older than "
                    f"ten minutes ({self.path}) no longer counts")
        return ("refused: another outbox command is running, or a new version of the kit is being installed "
                f"(if neither, delete {self.path})")

    @staticmethod
    def sync(marker):
        """A network disk may say only here that the text did not arrive: while the marker is kept open, no closing
        tells it. A disk without this call is no reason to stop; what the marker says is read again before
        anything rests on it."""
        try:
            os.fsync(marker)
        except OSError as failed:
            if failed.errno not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP):
                raise

    def keep_open(self, marker):
        """For same(): `marker`, the descriptor that made the file, stays open for as long as the lock is held.
        So what is kept is the file that was made, whatever lies at its path by now: nothing is asked there. A
        copy that is put back says the same text and is another file; its ID tells (almost always: see same()),
        and a marker that is deleted keeps its ID while it is open, which FAT and ext4 otherwise give to the
        next file at once. Nothing is kept only where the system does not describe an open file at all - asked
        twice, because one error is no answer. The text is all there is then."""
        for _ in range(2):
            try:
                self.describe(marker)
            except OSError:
                continue
            self.held = marker
            return

    @staticmethod
    def describe(descriptor):
        """os.fstat. None where the system does not find the open file any more (some network disks and shared
        folders know it only by a name that is gone): nothing shows then that the file at the marker's place
        is ours."""
        try:
            return os.fstat(descriptor)
        except OSError as failed:
            if failed.errno in (errno.ENOENT, errno.ESTALE):
                return None
            raise

    def made_here(self, made):
        """After a text that failed: whether the file at the marker's place is still the one this call made.
        Where the marker is kept open, only that says so: an ID that was noted down may be another file's
        once the descriptor it came from is closed. Elsewhere (Windows) there is nothing but `made`, that ID."""
        if self.by_id:
            return self.held is not None and self.same()
        return made is not None and os.path.samestat(made, self.path.lstat())

    def __exit__(self, *_):
        try:
            try:
                if self.label and self.says() != self.label:
                    self.displaced = True         # gone, another command's by now, or a copy of ours: that one stays
                    return
            except OSError:
                self.stuck = True                 # it cannot be looked at: whose it is now is not known
                return
            try:
                self.path.unlink(missing_ok=True)
            except OSError as exc:                # the result is already recorded
                self.stuck = True
                print(f"note: delete {self.path} ({exc})")
        finally:
            self.close_held()

    def close_held(self):
        held, self.held = self.held, None
        if held is not None:
            try:
                os.close(held)
            except OSError:
                pass

    def says(self):
        """What the marker this command made says at this moment; None when no plain file of that length is at
        its place, or when same() says no. That is asked after the reading, however it went: a file that came
        during it is seen too, and another file that cannot be read is another file, not a marker that could
        not be looked at."""
        try:
            info = self.path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_size == len(self.label):
                try:
                    said, failed = read_marker(self.path), None
                except OSError as exc:
                    said, failed = b"", exc
                if self.same():
                    if failed:
                        raise failed
                    return said
        except (FileNotFoundError, NotADirectoryError):   # also when the folder itself is gone or no folder now
            pass
        return None

    def same(self):
        """Whether the file at the marker's place is the one this command made: its path shows the ID of the
        marker that is kept open and, where the system tells it (macOS), its creation time. There the ID is not
        always enough: on a network share without IDs macOS makes one from the name, the same for every file at
        this path, and on FAT a file that is emptied gives its ID to the next one. What is left there: a copy with
        the marker's creation time, because it keeps it or was made in the same step of that clock (two seconds
        on FAT), and on such a share one that another computer puts there (macOS then shows that file's time for
        the open marker too).

        Only that is a yes, so a yes is as good as the path's last answer. Nothing else that was seen at the path
        adds up to one: between any two questions another file can come and go. They are asked up to three times,
        because FAT and exFAT under macOS give a file a new ID each time it is emptied or written again in place.
        On a disk that never shows a path the ID of its open file the answer is always no, and an installation
        stops before it changes a file (nobody has seen such a disk). Where no marker is kept open - Windows, a
        system that does not describe an open file, and after the exit - the text is all there is. No promise
        either way: after this look another file can still take the place, and a network disk may show only some
        seconds later what another computer did there."""
        if self.held is None:
            return True
        for _ in range(3):
            marker = self.describe(self.held)
            if marker is None:
                return False
            there = self.path.lstat()
            if (os.path.samestat(marker, there)
                    and getattr(marker, "st_birthtime", None) == getattr(there, "st_birthtime", None)):
                return True
        return False


def read_app(folder):
    app = read_json(folder / "application.json")
    if not isinstance(app, dict):
        raise Broken(f"{folder.name}/application.json must be an object")
    for field in ("vacancy", "recipient"):
        part = app.get(field, {})
        if not isinstance(part, dict) or not all(isinstance(v, str) for v in part.values()):
            raise Broken(f"{folder.name}/application.json: {field} must be an object of texts")
    for field in ("channel", "from", "subject", "message_file", "repeat_reason"):
        if app.get(field) is not None and not isinstance(app[field], str):
            raise Broken(f"{folder.name}/application.json: {field} must be text")
    if not all(isinstance(app.get(f) or [], list) for f in ("attachments", "extra_attachments", "form_answers")):
        raise Broken(f"{folder.name}/application.json: attachments, extra_attachments and form_answers must be lists")
    if set(app) - FIELDS:
        raise Broken(f"{folder.name}/application.json: unknown fields {sorted(set(app) - FIELDS)}")
    return app


def read_log(folder):
    path = folder / "send-log.json"
    if not path.exists():
        return {"status": "prepared", "history": []}
    log = read_json(path)
    schema = log.get("schema", LOG_SCHEMA) if isinstance(log, dict) else LOG_SCHEMA
    if isinstance(schema, int) and not isinstance(schema, bool) and schema > LOG_SCHEMA:
        raise Broken(f"{path} was written by a newer version of the kit (schema {schema}) - update the kit "
                     "before you touch this application; nothing was changed")
    if not isinstance(schema, int) or isinstance(schema, bool) or schema != LOG_SCHEMA:
        raise Broken(f"{path} has an unknown schema ({schema!r}) - do not send; tell the user; nothing was changed")
    if (not isinstance(log, dict) or log.get("status") not in STATUSES
            or not isinstance(log.get("history"), list)
            or not all(isinstance(h, dict) for h in log["history"])):
        raise Broken(f"{path} is damaged - do not send; tell the user")
    return log


def inside(folder, name):
    """The file called `name` directly in the folder, or None."""
    if not isinstance(name, str) or not name or Path(name).name != name or re.search(r"[\\:/]", name):
        return None
    path = folder / name
    return path if path.is_file() and not path.is_symlink() else None


def plain(text):
    text = unicodedata.normalize("NFKC", re.sub("[\u2122\u00ae\u00a9\u2120]", " ", str(text or ""))).casefold()          # "Zorq\u2122" is not "ZorqTM"
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def as_written(name):
    """A company's name with its capitals, its "&amp;" as "&", each accent on its letter and no invisible signs."""
    text = unicodedata.normalize("NFC", XML_SIGNS.sub(lambda m: html.unescape(m[0]), str(name or "")[:600]))
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def plain_name(name):
    """plain() of a company's name. None has more than 150 signs: what a crafted feed writes behind them would cost seconds."""
    return plain(as_written(name))[:150]


def remembered(function):
    """The answer for a text that was asked before: a search compares every card with thousands of old entries."""
    kept = functools.lru_cache(maxsize=200_000)(function)
    return functools.wraps(function)(lambda text: kept(str(text or "")))


@remembered
def title_key(text):
    return " ".join(re.sub(r"[^\w#+]+", " ", re.sub(r"\([^)]*\)", " ", plain(text))).split())


def name_words(text):
    """The words of a company name without the accents of Latin letters: "Café Contoso" and "Cafe Contoso" are one."""
    return re.sub(r"[\W_]+", " ", unaccented(text).translate(LETTERS)).split()


@remembered
def company_key(name):
    return key_of(plain_name(name))


def cut_off(text):
    """Whether a board has cut the name: "Contoso and Desi..."."""
    return text.rstrip().endswith("...")


def key_of(text):
    """company_key() of a text of any length: a letter may name the company far behind its first words."""
    words = name_words(undotted(text))
    while len(words) > 1 and words[-1] in JOINING:
        words.pop()                               # "Contoso and...": a board has cut the name
    words = [w for n, w in enumerate(words) if w not in JOINING or n in (0, len(words) - 1)]
    hidden = [w for w in words if w in ANONYMOUS]
    if hidden and set(words) <= ANONYMOUS | FILLER | NOT_A_NAME:
        return hidden[0]                          # a hidden employer, whatever words go with it
    kept = [w for w in words if w not in NOT_A_NAME]
    while len(kept) > 1 and kept[-1] in AFTER_NAME:   # "Fabrikam GmbH & Co. KG", "Contoso Pty Ltd"
        kept.pop()
    return "".join(kept) or "".join(words)


def named_in(company, text):
    """Whether a letter, the name of a file or of a folder names this company. Between other words "and" says nothing, nor does
    the "OG" of an Austrian company, so such words are left out on both sides."""
    mine = key_of(" ".join(w for w in name_words(undotted(plain_name(company))) if w not in JOINING))
    there = "".join(w for w in name_words(undotted(plain(text))) if w not in JOINING | NOT_A_NAME)
    return mine != "" and mine in there or company_key(company) in key_of(plain(text))


def alike(a, b, shortest=3):
    """The same company, or one name starts with the other ("Northwind", "Northwind Europe")."""
    if a in ANONYMOUS or b in ANONYMOUS:
        return False
    return a == b or (min(len(a), len(b)) >= shortest and (a.startswith(b) or b.startswith(a)))


def ampersand(text):
    """The text with "&" written out, as a board slug does it."""
    return re.sub(r"(?<=\w)\s*[&+]\s*(?=\w)", " and ", text)


def written_out(text):
    """The text as it is and with its umlauts written out, each letter in one way: "åsön", "aasön", "åsoen", "aasoen"."""
    forms = {text}
    for letter, pair in UMLAUTS.items():
        if chr(letter) in text:
            forms |= {form.replace(chr(letter), pair) for form in forms}
    return forms


def undotted(text):
    """A name with "S.A." as "SA" and without legal forms of several words."""
    return DOTTED.sub(lambda m: m.group(0).replace(".", ""), LEGAL_WORDS.sub(" ", text))


def spelled_words(form):
    """The words of a name with "S.A." as one word and "&" as "and"."""
    return name_words(ampersand(undotted(form)))


@remembered
def joined_texts(name):
    """(whole, cut) - the name with its "&" or "and" as a word that a domain glues in, here with "&" before that word:
    "litware &and sohne", "litware &und sohne", "litwaere &und soehne" for "Litwäre & Söhne", also with all its words
    ("litwaere &und soehne gmbh", "the contoso &et fils"); and in cut also what stands before a later word or sign: "contoso
    &und sohne" for "Contoso & Söhne Toys" and "Contoso & Söhne & Cie". Only when both sides of the sign have three letters or
    more: "L & S" is not "Lets". Before a legal word ("Zorq & Co.") it is "and" or "und". A part of a domain has 63 letters
    at most."""
    whole, cut = set(), set()
    for form in written_out(plain_name(name)):
        words = spelled_words(form)
        parts = [[]]
        for n, word in enumerate(words):
            if word in JOINING and 0 < n < len(words) - 1:
                parts.append([])
            else:
                parts[-1].append(word)
        bare = [[w for w in part if w not in NOT_A_NAME] for part in parts]
        while len(bare[-1]) > 1 and bare[-1][-1] in AFTER_NAME:
            bare[-1].pop()
        for some in (parts, [part for part in bare if set(part) - AFTER_NAME]):         # "... GmbH & Co. KG"
            for count in range(2, len(some) + 1):
                *first, last = some[:count]
                legal = set(last) <= NOT_A_NAME | AFTER_NAME
                if min(len("".join(part)) for part in first) < 3 or len("".join(last)) < 3 and not legal:
                    continue
                for sign in (f" &{sign} " for sign in (("and", "und") if legal else JOINED)):
                    for joint in (sign, " "):     # "A, B & C": one sign or two
                        text = joint.join(map(" ".join, first)) + sign.rstrip()
                        for n, word in enumerate(last, 1):
                            text += " " + word
                            if len(re.sub("[ &]", "", text)) > 63:
                                break
                            cut.add(text)
                            if n == len(last) and count == len(some):
                                whole.add(text)
    return frozenset(whole), frozenset(cut)


def glued(text):
    return re.sub("[ &]", "", text)


@remembered
def joined_keys(name):
    """The same as one word: "litwareandsohne", "litwaereundsoehnegmbh"."""
    return tuple(frozenset(map(glued, texts)) for texts in joined_texts(name))


@remembered
def written_texts(name):
    """The name with the sign that it writes as a word itself, also with a part of one or two letters, whole and cut behind a
    later word: "qx &und partner gmbh", "qx &und partner"."""
    return texts_with_sign(words for form in written_out(plain_name(name)) for words in (name_words(form), name_words(undotted(form))))


@remembered
def sign_texts(name):
    """The same, and with "&" as "and": "q &and zo group", "q &and zo"."""
    return written_texts(name) | texts_with_sign(
        words for form in written_out(plain_name(name)) for words in (name_words(ampersand(form)), spelled_words(form)))


def texts_with_sign(lists):
    out = set()
    for words in lists:
        for some in (words, [w for w in words if w not in NOT_A_NAME]):
            if set(some[1:-1]) & JOINING:
                marked = ["&" + w if w in JOINING and 0 < n < len(some) - 1 else w for n, w in enumerate(some)]
                first = next((n for n, w in enumerate(marked) if w[0] == "&"), len(marked))
                out |= {" ".join(marked[:n]) for n in range(first + 2, len(marked) + 1) if marked[n - 1][0] != "&"}
    return frozenset(out)


@remembered
def sign_keys(name):
    """The same as one word: "islanddesign" for "Isl & Design". Another name in several words is not compared with these keys:
    "Island Design" is another company."""
    return frozenset(map(glued, sign_texts(name)))


@remembered
def joined_pattern(name):
    """[(a pattern for a part of a domain, the text it stands for)], the longest first. Hyphens can stand between the words:
    "litwaere-undsoehne". One behind the sign needs one before it, unless the name writes that word itself: "cabinet-partners" is
    "Cabinet Partners" and not "Cabin & Partners". Behind the whole name anything can follow, behind a cut one a hyphen, and a
    name with a short part of a few letters stands alone, or has its sign between two hyphens ("q-and-zo-group")."""
    whole, cut = joined_texts(name)
    full = {"".join(w for w in words if w != "&") for words in name_forms(name)}         # its legal form can be left out

    def complete(text):                           # "b &and b" is not all of "B&B Contoso"
        bare = "".join(w for w in text.split() if w[0] != "&" and w not in NOT_A_NAME | AFTER_NAME)         # "co" says nothing
        return bool(full & {bare, re.sub(r"&\w+| ", "", text)})

    def end(text):
        long = len(glued(text)) >= (GLUED_WHOLE if text in written_texts(name) else GLUED)
        if text in whole or long and complete(text):
            return ""
        return "(?![^-])" if long or text in cut else "$"

    def pattern(text, last):
        def spelled(sign):
            return re.sub(r" &(\w+) ", sign, text).replace(" ", "-?")
        # "health-and-safety-..." has only the first words of "Health and Safety Labs"; "healthandsafety-..." is its name.
        whole_name = complete(text) or text in whole
        glued_in = spelled((r"-?\1-?" if whole_name else r"(?:-\1|\1-?)") if text in written_texts(name) else
                           r"(?:-\1-?|\1)" if whole_name else r"-?\1")
        apart = "|" + spelled(r"-\1-") + ("(?![^-])" if last == "$" and complete(text) else "$")        # "q-and-zo" is all of the domain
        return re.compile(f"(?:{glued_in}{last}{apart})")

    ends = {text: end(text) for text in {*sign_texts(name), *cut, *whole}}
    return [(pattern(text, ends[text]), text) for text in sorted(ends, key=lambda text: (-len(glued(text)), text)) if len(glued(text)) < 64]


@remembered
def company_keys(name):
    """The name without legal words and "the", and the name with all its words: a board slug glues them
    ("Northwind Ltd" and "northwindltd", "The Northwind" and "thenorthwind", "Adatum & Litware" and
    "adatumandlitware"). An umlaut may be written out ("Litwäre", "Litwaere")."""
    every = {"".join(name_words(text)) for form in written_out(plain_name(name)) for text in (form, ampersand(form))}
    return frozenset(every | own_keys(name))


def one_word(name):
    """Whether a name is one word, a legal form aside."""
    return sum(w not in NOT_A_NAME | AFTER_NAME for w in spelled_words(plain_name(name))) < 2


def glued_keys(name, other):
    """The keys of a name for a comparison with this other name. One with a sign glued in counts when the other is one word, and
    then it is long, or the name writes that sign as a word: "qandzogroup" is "Q & Zo Group", "QandZ" is "Q and Z", and "Panda"
    is not "P & A"."""
    keys, signed = company_keys(name), sign_keys(name)
    if not one_word(other):
        return keys - signed
    written = {glued(text) for text in written_texts(name)}
    return keys - signed | {k for k in signed if len(k) > GLUED_WHOLE or k in written}


@remembered
def first_word(name):
    return next((w for w in name_words(undotted(plain_name(name))) if w not in NOT_A_NAME), "")


def first_words(name):
    """first_word() in each way to write its umlauts: "jöh" is "joh" and "joeh"."""
    return {first_word(form) for form in written_out(plain_name(name))}


def short_brand(a, b):
    """One name of two characters is the first word of the other: "QX" and "QX Ukraine", "7Z" and "7Z Deutschland", "Q&Z" and "QZ
    Tech". Not "H und R" and "HR Fabrikam", where a word would be left out, nor "HR Contoso" and "H & R": that is a question."""
    return any(len(company_key(x)) == 2 and company_key(x) == first_word(y)
               and (company_key(x) == first_word(x) or x is a and not JOINING & set(name_words(plain_name(x)))) for x, y in ((a, b), (b, a)))


@remembered
def own_keys(name):
    """The name without legal words and "the", also with its umlauts written out: the keys whose beginning counts."""
    return frozenset(company_key(form) for form in written_out(plain_name(name)))


@remembered
def name_forms(name):
    """The words of a name without its signs and legal words, in each way to write its umlauts, and with every sign as "&"."""
    out = []
    for form in written_out(plain_name(name)):
        words = spelled_words(form)
        words = ["&" if w in JOINING and 0 < n < len(words) - 1 else w for n, w in enumerate(words) if w not in NOT_A_NAME]
        while len(words) > 1 and words[-1] in AFTER_NAME | {"&"}:
            words.pop()
        out.append(tuple(words))
    return tuple(out)


@remembered
def own_openings(name):
    """What stands at the beginning of its key when that is cut between two words: "zorq", "zorqgroup" for "The Zorq Group"."""
    return frozenset("".join(w for w in words[:n + 1] if w != "&") for words in name_forms(name) for n in range(len(words)))


@remembered
def initials(name):
    """The first letters of its keys. Two names without a common one are two companies: a search compares millions of pairs."""
    return frozenset(key[0] for key in company_keys(name) | sign_keys(name) if key)


@remembered
def joints(name):
    """[(its key, the places where a joining word is left out in it, whether the name writes that word itself)]: ("zorquerqen", {5}, True)
    for "Zorqu und Erqen", and with False for "Zorqu & Erqen"."""
    out = {}
    for form in written_out(plain_name(name)):
        for own, text in ((False, ampersand(undotted(form))), (True, undotted(form))):
            words = [w for w in name_words(text) if w not in NOT_A_NAME]
            key, places = "", set()
            for n, word in enumerate(words):
                if word in JOINING and 0 < n < len(words) - 1:
                    places.add(len(key))
                else:
                    key += word
            if places:
                out[key, frozenset(places)] = own
    return tuple((*one, own) for one, own in out.items())


def over_the_joint(other, name):
    """Whether another name, or a part of a domain, has the letters of this one, but a word of its own runs over the place where this
    name writes its joining word: "Zorquer" and "Zorqustoqe Labs" for "Zorqu und Erqen" and "Zorqu and Stoqe". It is another company,
    or a question. A capital or a hyphen can stand at that place: "ZorquStoqe", "zorqu-stoqe". For a name with "&" only a word that ends
    behind that place is another one: "Zorqustoqe" is all of "Zorqu & Stoqe", and the beginning of "Zorqu & Stoqe Europe"."""
    signs = joints(name)
    return bool(signs) and any(p < len(there) and p not in ends | capitals for key, places, own in signs
                               for there, ends, _, capitals in map(borders, in_two_letters(without_legal_behind(other)))
                               if key.startswith(there) and (own or there not in own_openings(name)) or own and there.startswith(key) for p in places)


def without_legal_behind(name):
    """"Zorquer" for "Zorquer GmbH": what stands at the end of the name and is nobody's name."""
    words = as_written(name).split()
    while len(words) > 1 and set(name_words(undotted(plain_name(words[-1])))) <= NOT_A_NAME | AFTER_NAME:
        words.pop()
    return " ".join(words).rstrip(",")


def shortened(x, texts):
    """Whether one word is a name of these texts with its joining word, cut inside the word behind it: "zorquinandassoc"."""
    return any(whole != x and whole.startswith(x) and len(x) > len(glued(text[:text.index(" ", text.rindex("&"))]))
               for text, whole in ((text, glued(text)) for text in texts))


def begins(name, other, sure=True):
    """Whether one name is the beginning of the other: "Northwind" of "Northwind Europe", "Q and Z" of "Q & Z Group". Three or
    four letters have to end where a word ends: "Zorq" is not the beginning of "Zorqado Labs". Japanese, Chinese and Korean
    show no such end, so beside one of their signs it counts everywhere. With sure=False the last letter of a name that was cut
    can begin any joining word: "QX a..." of "QX & Toys"."""
    for x in own_keys(name):
        if len(x) >= 3 and x not in ANONYMOUS:
            for y in own_keys(other):
                if y.startswith(x) and y not in ANONYMOUS and (len(x) >= GLUED_WHOLE or x == y or x in own_openings(other)
                                                               or re.search(f"[{UNSPACED}]", y[len(x) - 1:len(x) + 1])):
                    return True
    if any("&" in x and y[:len(x)] == x for x in name_forms(name) for y in name_forms(other)):
        return True
    if not cut_off(plain_name(name)):
        return False                              # "Q and Z..." of "Q and Zorquin", "Contoso a..." of "Contoso and Toys"
    own_signs = JOINING & set(name_words(plain_name(other))) if sure else JOINING          # "Contoso E..." can be "Contoso Energy", and is no "Contoso and Toys"
    return any(len(y) >= len(x) > 1 and y[:len(x) - 1] == x[:-1] and (
        "&" in x and y[len(x) - 1].startswith(x[-1])
        or y[len(x) - 1] == "&" and any(sign.startswith(x[-1]) for sign in own_signs or (JOINING if len(x[-1]) > 1 else ())))
        for x in name_forms(name) for y in name_forms(other))


@remembered
def behind_sign(name):
    """The glued name when it is cut right behind a joining word: "island" for "Isl & Design". Another company can be called so."""
    lists = [words for form in written_out(plain_name(name)) for words in (name_words(form), name_words(ampersand(form)), spelled_words(form))]
    lists += [[w for w in words if w not in NOT_A_NAME] for words in lists]          # "SA", "The" in front of it
    return frozenset("".join(words[:n]) for words in lists for n in range(2, len(words)) if words[n - 1] in JOINING)


@remembered
def openings(name):
    """What stands at the beginning of the glued name when it is cut between two words: "sa", "sazorq", "sazorqgroup" for
    "SA Zorq Group". With an "and" that is only a guess for "&" it has to be long: "panda" is none of "P & A Media"."""
    out = set()
    for form in written_out(plain_name(name)):
        for words, least in ((name_words(form), 0), (name_words(ampersand(form)), GLUED)):
            cuts = {"".join(words[:n]): JOINING & set(words[1:n]) for n in range(1, len(words) + 1)}
            out |= {text for text, signs in cuts.items() if not signs or len(text) >= least}
    return frozenset(out)


@remembered
def glued_names(name):
    """The whole name with a word that own_keys() leaves out glued on in front or inside: "thezed" for "The Zed", "sazorq"
    for "SA Zorq", "qandzo" for "Q & Zo". None for "Zeta SA" and "L & S": "zetasales" and "landscape" begin so by chance."""
    words = name_words(plain_name(name))
    if not words or words[-1] in NOT_A_NAME:
        return frozenset()
    return frozenset(k for k in company_keys(name) - own_keys(name) if len(k) > GLUED_WHOLE or k == "".join(words))


def opens(x, y, whole, cuts=()):
    """Whether the glued name y begins with x, and not by chance: "theor" is the beginning of "theorqel" too. x is long,
    or a whole name behind its "the" or "SA" (whole), or ends where a word of y ends (cuts)."""
    return y.startswith(x) and len(x) >= (GLUED_WHOLE if whole or x in cuts else GLUED)


@remembered
def joined_as_name(name):
    """[(the glued name, [(beginning and end of a sign in it, whether three letters or more stand on both sides)], where its
    words end, whether anything can follow, whether the name writes the sign as a word itself, whether it is long enough to be read
    in one word with others)], for a comparison with the name of another company."""
    whole, cut = joined_texts(name)
    written = written_texts(name)
    long = {text for text in written if len(glued(text)) >= GLUED}
    open_end, readable = whole | long, whole | cut | long          # once: a crafted name has thousands of texts
    out = []
    for text in sorted(whole | cut | sign_texts(name)):
        words, place, signs, own = text.split(), 0, [], {0}
        for n, word in enumerate(words):
            if word[0] == "&":
                signs.append((place, place + len(word) - 1, min(len(words[n - 1]), len(words[n + 1])) >= 3))
            place += len(word.lstrip("&"))
            own.add(place)
        out.append((glued(text), tuple(signs), own, text in open_end, text in written, text in readable))
    return tuple(out)


@remembered
def borders(name):
    """The glued name without a legal form in front, where its words end, where a space stands, and where a capital begins inside a
    word: ("oqeilandtoyscareers", {0, 1, 12, 19}, {0, 12, 19}, {8}) for "O'QeilandToys Careers"."""
    def read(text):
        there, ends, spaces = "", {0}, {0}
        for piece in undotted(plain_name(text)).split():
            for word in name_words(piece):
                if there or word not in NOT_A_NAME:
                    there += word
                    ends.add(len(there))
            spaces.add(len(there))
        return there, ends, spaces

    there, ends, spaces = read(name)
    letters = as_written(name)
    apart, more, _ = read("".join(f" {c}" if c.isupper() and before.islower() else c for before, c in zip(" " + letters, letters)))
    return there, ends, spaces, more - ends if apart == there else set()


def joined_alike(name, other, sure=True):
    """Whether another name is this name, its "&" written as a word and glued in, or begins with it: "ContosoEtFils" and
    "contosoetfilsgroup" for "Contoso & Fils", "O'QeilandToys Careers" for "O'Qeil and Toys". With sure=False also what a person has
    to look at. When a border between two words stands on one side of the sign, these tell it from a part of a word:
    - a capital: "Contoso AndToys", "ContosoAnd Toys" for "Contoso & Toys";
    - the name writes the word itself, so that all letters are its own: "Contoso-andToys" for "Contoso and Toys"; with a space
      before it, or a border behind it, it is a question ("Zorq Andante" for "Zorq and Ante", "Island Design" for "Isl and Design");
    - a hyphen before the "and" that is only a guess for "&" is a question too ("Contoso-andtoys" for "Contoso & Toys").
    Nothing else is: "Cabinet Partners" for "Cabin & Partners", "Zorq Andante" for "Zorq & Ante". Without such a border a chance
    beginning does not count ("litwarsundf" for "Litwars & Fun"); a border in the sign ("Pine Trail" for "Pin & Rail"), a short word
    that holds it ("Sands Media" for "S and S Media"), or a space where this name has none is a question."""
    texts = joined_as_name(name)
    return bool(texts) and any(joined_there(texts, form, sure) for form in in_two_letters(other))


def in_two_letters(name):
    """The name as it is written, and with its umlauts written out, its capitals kept: "Müqller-undSöhne", "Mueqller-undSoehne"."""
    name = as_written(name)
    both = {ord(chr(letter).upper()): pair.upper() if name.isupper() else pair.capitalize() for letter, pair in UMLAUTS.items()}
    return {name, name.translate({**UMLAUTS, **both})}


def joined_there(texts, other, sure):
    """joined_alike() for the texts of one name and one way to write the other."""
    there, ends, spaces, capitals = borders(other)

    def glued_in_there(start, end, long, written, readable):
        """2: yes, 1: a question, 0: no; 3: it is a word of its own, and only the other signs can say something."""
        before, behind = start in ends, end in ends
        if before and behind:
            return 3
        if before or behind:
            if start in capitals or end in capitals:
                return 2
            hyphen = before and start not in spaces
            return 2 if written and hyphen else 1 if written or hyphen else 0
        if not readable:
            return 1 if written else 0
        return 2 if not any(start < e < end for e in ends | capitals) and (
            long or min(e for e in spaces if e >= end) - max(e for e in spaces if e <= start) > GLUED) else 1

    for text, signs, own, anything, written, readable in texts:
        whole = there.startswith(text) and (anything or len(text) in ends or written and not sure)
        if ((whole or written and signs and len(there) > signs[-1][1] and text.startswith(there))         # "Zorquin-andAssoc"
                and (not sure or all(e in own for e in spaces if e < min(len(text), len(there))))):
            found = {glued_in_there(*sign, written, readable) for sign in signs}
            if found != {3} and min(found) >= (2 if sure else 1):
                return True
    return False


def keys_alike(a, b):
    """Whether two names are one company, or one begins the other. In a key with all its words "the", "AB" or "Co" is glued to
    the name, so a short word can be the beginning of it by chance ("Theor" and "The Orqel", "ABC" and "AB Contoso"): such a key
    counts whole, or as opens() says ("The Northwind" and "thenorthwindeurope", "SA Zorq" and "sazorqgroup"), but never when the
    other name goes on right behind its sign ("Island" and "Isl & Design")."""
    if not initials(a) & initials(b):
        return False
    if joined_alike(a, b) or joined_alike(b, a):
        return True
    if over_the_joint(a, b) or over_the_joint(b, a):
        return False
    if own_keys(a) & own_keys(b) - ANONYMOUS or begins(a, b) or begins(b, a):
        return True
    return any(x == y or (len(x) > GLUED_WHOLE or x not in sign_keys(one)) and x not in behind_sign(other)
               and opens(x, y, x in glued_names(one), openings(other))
               for one, other in ((a, b), (b, a)) for x in glued_keys(one, other) - ANONYMOUS
               for y in glued_keys(other, one) - ANONYMOUS)


def same_name(a, b):
    """alike() for two company names as written."""
    if company_key(a) in ANONYMOUS or company_key(b) in ANONYMOUS:
        return False
    return keys_alike(a, b) or short_brand(a, b)


def split_url(vacancy):
    url = str(vacancy.get("url") or "").strip()
    try:
        return urlsplit(url if "://" in url or not re.match(r"[\w-]+(\.[\w-]+)+/", url) else "https://" + url)
    except ValueError:                            # not a usable link
        return urlsplit("")


def job_ids(vacancy):
    """Identities of one job: the board's own ID from the link or key."""
    return set(ids_of(str(vacancy.get("key") or ""), str(vacancy.get("url") or "")))


@functools.lru_cache(maxsize=200_000)
def ids_of(key, url):
    ids = set()
    key = plain(key).strip()
    if key and ":~" not in key:
        ids.add(key)
    parts = split_url({"url": url})
    host, query = parts.netloc.lower(), dict(parse_qsl(parts.query))
    if re.search(r"(^|\.)linkedin\.com$", host):
        m = re.search(r"/jobs/view/(?:[^/]*?-)?(\d{6,})(?:/|$)", parts.path)
        job = m.group(1) if m else query.get("currentJobId")
        ids |= {f"linkedin:{job}"} if job else set()
    elif re.search(r"(^|\.)indeed\.", host):
        job = query.get("vjk") or query.get("jk")
        ids |= {f"indeed:{job.lower()}"} if job else set()
    elif re.search(r"(^|\.)djinni\.co$", host):
        m = re.search(r"/jobs/(\d+)(?:-|/|$)", parts.path)
        ids |= {f"djinni:{m.group(1)}"} if m else set()
    elif re.search(r"(^|\.)dou\.ua$", host):
        m = re.search(r"/vacancies/(\d+)", parts.path)
        ids |= {f"dou:{m.group(1)}"} if m else set()
    return ids


def generic_url(vacancy):
    parts = split_url(vacancy)
    if not parts.netloc:
        return ""
    query = sorted((k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k))
    return f"{re.sub(r'^www[.]', '', parts.netloc.lower())}{parts.path.rstrip('/')}?{query}#{parts.fragment}"


def same_job(a, b):
    if job_ids(a) & job_ids(b):
        return True
    if not title_key(a.get("title")) or title_key(a.get("title")) != title_key(b.get("title")):
        return False
    return (same_name(a.get("company"), b.get("company"))
            or bool(generic_url(a)) and generic_url(a) == generic_url(b))


def app_folders(root):
    """The application folders in `root`: for the list, the tracker, the check for repeats and the look for a package in
    sending. A folder whose name starts with a dot is one when an application's file is in it, because run() takes it by
    its path. Any other such folder is a program's own."""
    return sorted(p for p in root.iterdir() if p.is_dir() and (not p.name.startswith(".") or any(
        os.path.lexists(p / name) for name in ("application.json", "send-log.json"))))


def writable_folders(root):
    """Every folder in `root` that run() takes as an application folder when it is given its path - each
    hidden one too, also before a file of an application is in it. For kit_update.py: what a command could
    still write to while a new version comes in. A link to nowhere is an OSError, not "no application".
    A link into another folder named applications is Broken: run() resolves the link and takes the lock
    of that other folder, so the lock on `root` does not keep its commands out. Keep this in step with
    the first lines of run()."""
    found = []
    for entry in root.iterdir():
        target = entry.resolve(strict=True)
        if not target.is_dir():
            continue
        if target.parent.name.lower() == "applications" and not os.path.samefile(target.parent, root):
            raise Broken(f"{entry.name} is a link into another applications folder, which has its own lock")
        found.append(entry)
    return sorted(found)


def hidden_twin(a, b):
    """Two postings of a hidden employer ("Confidential Company") with the same title: they cannot be told
    apart by name, so they may be one posting on two boards - or two separate openings."""
    title = title_key(a.get("title"))
    return bool(title) and title == title_key(b.get("title")) \
        and company_key(a.get("company")) in ANONYMOUS and company_key(b.get("company")) in ANONYMOUS


def same_title(a, b):
    title = title_key(a.get("title"))
    return bool(title) and title == title_key(b.get("title"))


def duplicates(folder, vacancy, repeat):
    problems, notes = [], []
    hard = notes if repeat else problems
    for path in app_folders(folder.parent):
        if path == folder:
            continue
        if not (path / "application.json").exists() and not (path / "send-log.json").exists():
            mine = company_key(vacancy.get("company"))
            if mine not in ANONYMOUS and len(mine) >= 3 and named_in(vacancy.get("company"), path.name):
                notes.append(f"earlier folder for this company without a send log: {path.name} - ask the "
                             "user whether an application was sent")
            continue
        try:
            theirs, status = read_app(path).get("vacancy") or {}, read_log(path)["status"]
        except Broken as exc:
            problems.append(f"cannot tell whether this is a repeat: {exc}")
            continue
        if status not in (*TAKEN, "handed-off"):
            continue
        if same_job(vacancy, theirs):
            (notes if status == "handed-off" else hard).append(
                f"already applied to this job: {path.name} ({status})" if status != "handed-off" else
                f"this job was handed off to the user: {path.name} - ask whether they sent it")
        elif same_name(vacancy.get("company"), theirs.get("company")):
            notes.append(f"another application to the same company: {path.name} ({status})")
        elif looks_like(vacancy.get("company"), theirs.get("company")):
            notes.append(f"{path.name}: the same title at {theirs.get('company')}, a similar name ({status}) - ask the user "
                         "whether it is the same job" if same_title(vacancy, theirs) else
                         f"another application at a similar name, {theirs.get('company')}: {path.name} ({status})")
        elif hidden_twin(vacancy, theirs):
            notes.append(f"{path.name}: the same title at a hidden employer ({status}) - ask the user whether "
                         "it is the same job")
    try:
        seen = read_seen(folder)
    except Broken as exc:
        problems.append(str(exc))
        seen = {}
    for key, entry in seen.items():
        if not isinstance(entry, dict) or not (entry.get("applied") or entry.get("outcome")):
            continue
        theirs = {"key": key, **{k: str(entry.get(k) or "") for k in ("title", "company", "url")}}
        text = f"seen.json {key}: applied {entry.get('applied', 'before')}, outcome: {entry.get('outcome', '-')}"
        if same_job(vacancy, theirs):
            hard.append(f"already applied to this job - {text}")
        elif same_name(vacancy.get("company"), theirs["company"]):
            notes.append(f"same company - {text}")
        elif looks_like(vacancy.get("company"), theirs["company"]):
            notes.append(f"the same title at {theirs['company']}, a similar name - {text} - ask the user whether it is the same job"
                         if same_title(vacancy, theirs) else f"an application at a similar name, {theirs['company']} - {text}")
        elif hidden_twin(vacancy, theirs):
            notes.append(f"the same title at a hidden employer - {text} - ask the user whether it is the same job")
    return problems, notes


def read_seen(folder):
    path = folder.parent.parent / "job-search" / "seen.json"
    seen = read_json(path) if path.exists() else {}
    if not isinstance(seen, dict):
        raise Broken(f"{path} must be an object")
    return seen


MONTH_NUMBER = {name: number for number, names in enumerate((
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
    ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
    ("dec", "december")), 1) for name in names}


def end_not_passed(text, end_year, end, today):
    """True while an end date has not passed. In the current year the month decides - a name
    ("Dec 2026"), "12/2026" or "2026-12" - and a month that cannot be read counts as not passed."""
    if end_year != today.year:
        return end_year > today.year
    before, after = text[:end[0]], text[end[1]:]
    name = re.search(r"([^\W\d_]{3,9})\.?\s*$", before)
    number = re.search(r"(?<!\d)(\d{1,2})\s*[./]\s*$", before) or re.match(r"\s*[-/.]\s*(\d{1,2})(?!\d)", after)
    month = MONTH_NUMBER.get(name.group(1).casefold()) if name else None
    if month is None and number and 1 <= int(number.group(1)) <= 12:
        month = int(number.group(1))
    return month is None or month >= today.month


def still_running(dates):
    """"Mar 2021 – Present", "2021 –", "since 2021", "since Mar '21", one year followed by anything
    that is not an end date, or an end that has not passed yet ("Jan 2025 – Jun 2028", a contract or
    a notice period; "Jan 2025 – Dec 2026" until December 2026 is over; "(contract until March 2027)").
    When in doubt the job counts as running: the check then refuses."""
    if PRESENT.search(dates):
        return True
    today = dt.date.today()
    if any(int(year) > today.year for year in YEAR.findall(dates)):
        return True                               # an end in a later year, also one in brackets
    text = re.sub(r"\([^)]*\)", " ", dates).strip()
    years = list(YEAR.finditer(text))
    if not years and SINCE.match(text) and len(re.findall(r"['’]\d{2}\b", text)) <= 1:
        return True                               # "since Mar '21": a start without a four-digit year
    if len(years) > 1:
        return end_not_passed(text, int(years[-1].group()), years[-1].span(), today)
    if not years:
        short = list(SHORT_YEAR.finditer(text))   # "03/21 - 06/27", "Mar '21 - Jun '27": the end is what counts
        if len(short) < 2:
            return False
        number, year, name, quoted = short[-1].groups()
        month = int(number) if number else MONTH_NUMBER.get(name.casefold(), 12)
        year = int(year or quoted)
        year += 2000 if year < today.year % 100 + 30 else 1900
        return (year, month if 1 <= month <= 12 else 12) >= (today.year, today.month)
    rest = text[years[0].end():].strip(" .,")
    if not rest and int(years[0].group()) == today.year:
        return True                               # "Dec 2026" alone: begun this year, and nothing says that it ended
    month = re.fullmatch(r"-(?:0[1-9]|1[0-2])", rest)                     # "2021-03", "2011-12": a month, no end
    end = None if month else re.search(r"([./'’]?)(?<!\d)(\d{2})$", rest)   # "2019 - 05/21", "2017-21", "2017–21"
    ended = bool(end) and (bool(end.group(1)) or end.group(2) >= years[0].group()[2:])
    if ended:                                     # a two-digit end year: running while it has not passed
        digits = re.search(r"(?<!\d)(\d{2})[\s.,]*$", text)
        return end_not_passed(text, int(years[0].group()[:2] + end.group(2)), digits.span(1), today)
    return bool(SINCE.match(text)) or bool(rest)


def two_digit_years(dates):
    """Whether still_running() could read all of a date without a four-digit year: "03/21 - 05/22", "Mar '21 - May '22".
    A figure that is left over says no: in "Mar 21 - Jun 27" nobody knows the day from the year."""
    text = re.sub(r"\([^)]*\)", " ", dates)
    return bool(SHORT_YEAR.search(text)) and not re.search(r"\d", SHORT_YEAR.sub(" ", text))


def employers(folder):
    """(names of the employers whose job is still running, names of those whose job has no dates that can be read), as
    the master resume writes them, without what stands in brackets."""
    master = read_json(folder.parent.parent / "master-resume.json")
    jobs = (master.get("experience") or []) if isinstance(master, dict) else []
    if not isinstance(jobs, list):
        raise Broken("master-resume.json: \"experience\" must be a list of jobs - the current employer cannot be told")
    running, undated = set(), set()
    for job in jobs:
        if not isinstance(job, dict):
            continue
        dates = str(job.get("dates") or "")
        company = re.sub(r"\([^)]*\)", " ", str(job.get("company") or ""))
        company = re.sub(r"\b([^\W\d_])/([^\W\d_])\b", r"\1\2", company)          # "Contoso A/S", "Contoso S/A": one name
        names = {part.strip() for part in re.split(r"[/|]", company)}
        names = {n for n in names if company_key(n) not in ANONYMOUS}
        if still_running(dates):
            running |= names
        elif not (YEAR.search(dates) or two_digit_years(dates)):
            undated |= names
    return sorted(running), sorted(undated - running)


def readable(label):
    """A part of a domain with letters outside ASCII, which mail programs write as "xn--...": "litwäre", "litstraße"."""
    if not label.startswith("xn--"):
        return label
    try:
        return label.encode("ascii").decode("idna")
    except UnicodeError:                          # Python knows the older rules only, which have no "ß"
        try:
            word = label[4:].encode("ascii").decode("punycode")
            return label if word.isascii() else word
        except UnicodeError:
            return label


def hyphenated(label, name):
    """A part of a domain with hyphens, read as a name: "litwaere-und-soehne-gmbh" without its "und" and the legal words
    behind it. In front a "the" or a legal word goes only when the employer's own name begins with it, or is all that
    follows ("the-contoso-toys" for "Contoso Toys"): "co-pilot", "co-op" and "the-planet" are names of their own."""
    words = name_words(label)
    words = [w for n, w in enumerate(words) if w not in JOINING or n in (0, len(words) - 1)]
    while len(words) > 1 and words[-1] in NOT_A_NAME | AFTER_NAME:
        words.pop()
    if len(words) > 1 and words[0] in NOT_A_NAME and (words[:1] == name_words(plain_name(name))[:1]
                                                      or len(words) > 2 and words[0] != "co"
                                                      and "".join(words[1:]) in own_keys(name)):
        words.pop(0)
    return "".join(words)


def label_words(label):
    """The words between the hyphens of a part of a domain, without a "the" or a legal form in front."""
    words = name_words(label)
    while len(words) > 1 and words[0] in NOT_A_NAME:
        words.pop(0)
    return words


def joined_in(name, label):
    """(how many letters at the beginning of a part of a domain are this name with its "&" as a word, where that word begins and
    ends). A legal form behind the name is not counted: it is nobody's name."""
    words = "-".join(label_words(label))
    text = next((text for pattern, text in joined_pattern(name) if pattern.match(words)), "")
    if not text:
        return 0, set()
    before, _, rest = text.partition(" &")
    start, letters, last = len(before.replace(" ", "")), len(glued(text)), rest.split("&")[-1].split()
    while len(last) > 1 and last[-1] in NOT_A_NAME | AFTER_NAME:
        letters -= len(last.pop())
    return letters, {start, start + len(rest.split()[0])}


def explained(company, label, sign):
    """How many letters at the beginning of a part of a domain are the name of the vacancy's company, whole or up to the end of
    one of its words, when it reads them in another way than the employer's name. A company that has the employer's sign as a
    word at the same place (sign: where it begins and ends) reads the same: "SARL Contoso et Fils". Hyphens can stand only
    between two of its words."""
    words, most = label_words(label), 0
    domain, hyphens = "".join(words), set(itertools.accumulate(map(len, words[:-1])))
    for form in written_out(plain_name(company)):
        spelled = spelled_words(form)
        for some in (name_words(form), spelled, [w for n, w in enumerate(spelled) if w not in JOINING or n in (0, len(spelled) - 1)]):
            some = some[:len(domain)]             # what is longer than the domain cannot be in it
            while some:                           # "SIA Cabinet Partners": also without the legal form in front
                ends = {end for end in itertools.accumulate(map(len, some)) if end <= len(domain)}
                if not sign <= ends:
                    letters = "".join(some)
                    most = max([most, *(e for e in ends if domain[:e] == letters[:e] and {h for h in hyphens if h < e} <= ends)])
                some = some[1:] if some[0] in NOT_A_NAME | AFTER_NAME else []
    return most


@remembered
def without_front(name):
    """The name without a legal form in front that can be a word as well: "Contoso" for "UAB Contoso", "SARL Contoso"."""
    words, name = spelled_words(plain_name(name)), as_written(name)
    front = next((n for n, w in enumerate(words) if w not in NOT_A_NAME | AFTER_NAME), 0)
    if not front:
        return name
    ends = (m.end() for m in re.finditer(r"\S+\s+", name))         # with its capitals, umlauts and hyphens where it can be cut so
    return next((name[end:] for end in ends if len(spelled_words(plain_name(name[:end]))) == front), " ".join(words[front:]))


@remembered
def three_letters(name):
    """How a name begins, its accents kept: "Bäq" is not "Baq"."""
    return "".join(w for w in re.split(r"[\W_]+", undotted(plain_name(name))) if w not in NOT_A_NAME)[:3]


def glued_in(name, word):
    """Whether a word is this name with its sign glued in ("qandz" for "Q & Z"), or begins so when the name writes the sign as a
    word ("qandzgroup" for "Q and Z"), or ends with a sign that is a legal form too ("ZorqOG" for "Zorq OG Wien")."""
    written = tuple(key for key in map(glued, written_texts(name)) if len(key) >= GLUED_WHOLE)
    legal = any(w in AFTER_NAME for w in name_words(plain_name(name))) and word.endswith(tuple(JOINING & AFTER_NAME))
    return word in sign_keys(name) or word.startswith(written) or legal and word in behind_sign(name)


def sign_in_domain(name, address):
    """Whether a person has to look at an address whose domain may have a short name with its "&" glued in: "qandzo-group" and
    "q-andzo" for "Q & Zo", the name behind another word: "karriere-contoso", or shortened: "contosoassoc" and "contosoandassoc", where
    is_employer() is not sure."""
    labels = [plain(readable(x)) for x in plain(address).rsplit("@", 1)[-1].split(".")[:-1]]
    whole = {key for key in own_keys(name) | sign_keys(name) if len(key) >= GLUED_WHOLE}

    def behind_a_word(words):
        return any("".join(words[n:m]) in whole for n in range(1, len(words)) for m in range(n + 1, len(words) + 1))

    def cut_short(words):
        return over_the_joint("-".join(words), name) or len("".join(words)) >= GLUED_WHOLE and shortened("".join(words), sign_texts(name))

    def in_front_of_a_department(words):          # "health-and-care-careers" for "Health & Care Institute"
        while len(words) > 1 and words[-1] in DEPARTMENTS | NOT_A_NAME | {"group"}:
            words = words[:-1]
        return joined_in(name, "-".join(words))[0] > 0

    return any(glued_in(name, words[0]) or joined_alike(name, x, sure=False) or behind_a_word(name_words(x)[:8]) or cut_short(words)
               or in_front_of_a_department(words) for x, words in ((x, label_words(x)) for x in labels) if words)


def looks_like(name, other):
    """Whether a person has to look at two names that are not one company for same_name(): a legal form in front of one, three or
    four common letters ("Zorq" and "Zorqado Labs", not "Bäq" and "Baq"), or a short name with its "&" glued in ("BandB Group") or
    left out ("H und R" and "HR Fabrikam")."""
    if not (initials(name) | initials(without_front(name))) & (initials(other) | initials(without_front(other))):
        return False                              # a search asks this about every job with the same title
    if company_key(name) in ANONYMOUS or company_key(other) in ANONYMOUS:
        return False                              # hidden_twin() has a note of its own for "Confidential Company"
    same = three_letters(name) == three_letters(other) != "" or over_the_joint(other, name) or over_the_joint(name, other)
    bare, bare_other = without_front(name), without_front(other)

    def cut_short(x, y):                          # "Contoso an" for "Contoso and Toys", "ContosoandCo" for "Contoso & Company"
        *words, last = name_words(undotted(plain_name(y))) or [""]
        return (words and any(sign.startswith(last) for sign in JOINING) and alike(company_key(x), key_of(" ".join(words)))
                or len(first_word(y)) >= GLUED_WHOLE and shortened(first_word(y), sign_texts(x)))

    return (same and (any(alike(x, y) for x in own_keys(name) for y in own_keys(other)) or cut_short(name, other) or cut_short(other, name))
            or is_employer(bare, bare_other)
            or any(cut_off(plain_name(x)) and (begins(x, y, sure=False) or "".join(name_words(plain_name(x))) in openings(y))          # "ContosoAnd..."
                   for x, y in ((name, other), (other, name)))
            or any(glued_in(x, first_word(y)) or joined_alike(x, y, sure=False) or len(company_key(x)) == 2
                   and company_key(x) == first_word(y) for x, y in ((name, other), (other, name), (bare, bare_other), (bare_other, bare))))


def names_and_addresses(text):
    """[(a part, whether it is an address)] of a field: "Contoso Careers <careers@ats.example>" is a name and an address."""
    mail = r"(?<![^\s@<>(),;])[^\s@<>(),;]+@[^\s@<>(),;]+\.[^\s@<>(),;]+"
    rest = " ".join(re.sub(rf"[<(]?{mail}[>)]?", " ", text).split())
    return [part for part in ((rest.strip(" ,;"), False), *((one, True) for one in re.findall(mail, text))) if part[0]]


def is_employer(name, text, company=""):
    """A company's name, or an address on its domain, that belongs to the employer `name`. The first word of
    its name is often the whole domain: coho.example for "Coho Winery". The top-level domain is never compared:
    .it, .dev, .cloud, .global belong to no employer. `company` is the vacancy's: its own domain can have the letters of
    the employer's name with an "et" or "und" in it ("Cabin & Partners", and cabinetpartners.example of "Cabinet
    Partners"). Such a domain is the employer's when that company's name does not explain as many of its letters."""
    keys, firsts = company_keys(name), first_words(name)
    if ADDRESS.fullmatch(text.strip()) and plain(text) != plain(name):
        written = [plain(readable(x)) for x in plain(text).strip().rsplit("@", 1)[1].split(".")]
        written = [form for x in written[:-1] or written for form in sorted(written_out(x))]         # without the top-level domain
        labels = ["".join(name_words(x)) for x in written]
        as_they_are = dict(zip(labels, written))  # with the hyphens between their words
        if any(len(first) >= 3 and first in labels for first in firsts):
            return True
        while len(labels) > 1 and labels[-1] in ("co", "com", "net", "org"):   # qx.co.example, qx.com.example
            labels = labels[:-1]
        if len(labels[-1]) == 2 and labels[-1] in firsts:     # the domain itself: "ua" and "it" are often a part before it
            return True
        own, keys = own_keys(name), keys - sign_keys(name)
        other = company_key(company) not in ANONYMOUS and not is_employer(name, company)
        if not other and any(len(key) >= 3 and x.startswith(key + "-") for key in own - ANONYMOUS for x in written):
            return True                           # "zorq-careers" is "Zorq", as "Zorq Careers" is; at another company it is a note
        for x in written:
            (letters, sign), theirs = joined_in(name, x), 0
            if letters and other:                 # the same reading counts only when it goes on: "Contoso & Fils Toys"
                longer = joined_in(company, x)[0]
                theirs = longer if longer > letters else explained(company, x, sign)
            if letters > theirs:
                return True
            whole = "".join(label_words(x))       # "zorquinandassoc" for "Zorquin and Associates"
            if len(whole) >= GLUED and shortened(whole, written_texts(name)) and not (other and explained(company, x, {-1}) == len(whole)):
                return True
        labels += [hyphenated(x, name) for x in written if len(name_words(x)) > 1]
        as_they_are |= {hyphenated(x, name): x for x in written}
        return any(x == key or (key in own and min(len(x), len(key)) >= 5 and x.startswith(key)) or opens(key, x, key in glued_names(name))
                   or (key in own and len(x) >= 5 and key.startswith(x) or opens(x, key, False, openings(name)))
                   and not over_the_joint(as_they_are[x], name)
                   for x in labels for key in keys | own)     # fabrikamsystems.example, and fabrikam.example too
    words = name_words(plain_name(text))
    if not words:
        return False
    first = words[0] in glued_keys(name, text) and (len(words[0]) > 2 or words[0] in firsts) and not over_the_joint(text, name)      # "HR" is not "H und R"
    return first or keys_alike(name, text) or short_brand(name, text)


def docx_text(path, fields=True):
    """The words of a DOCX: the body, headers, footers, footnotes, endnotes and comments, deleted
    revisions included (they stay in the file). fields=False leaves out field codes (HYPERLINK ..., INCLUDEPICTURE ...)."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = [z.read(n).decode("utf-8") for n in z.namelist()
                   if re.fullmatch(r"word/(document\d*|header\d*|footer\d*|footnotes|endnotes|comments)\.xml", n)]
    except Exception as exc:                      # a damaged or encrypted zip raises many kinds of errors
        raise Broken(f"{path.name} cannot be read as DOCX: {exc}") from exc
    return ooxml_text("\n".join(xml), fields)


def docx_against_json(folder, path, part, older=False):
    """What a DOCX of the resume shows other than resume.json, whose facts are the ones that check_resume.py compares:
    (problems, notes). part: docx_parts() of it. In a file as the builder wrote it, and in one of an older builder that shows no
    change (state_of(), by which the builder too knows what it may write over), every sign counts. One that somebody changed or
    another program saved has a layout and words of its own: the texts of the JSON must be in it, figure by figure, and a person reads
    what it says besides. older: than resume.json, which may have lost since what the file still says. That file is the person's work:
    no message asks to build it again."""
    name, resume = path.name, read_json(folder / "resume.json")
    if not isinstance(resume, dict):
        return [], []                             # check_pdf() says so
    from build_resume import state_of
    with zipfile.ZipFile(path) as z:
        core = z.read("docProps/core.xml").decode("utf-8", "replace") if "docProps/core.xml" in z.namelist() else ""
    state = state_of(path)
    # Before 2.19 the builder left the remarks empty; a script that makes a DOCX with the same library leaves words there.
    ours = " - Resume</dc:title>" in core and (state == "built" or state == "unknown" and re.search(r"<dc:description(?:/>|></)", core) is not None)

    def lines(text):
        return [line for words in text.splitlines() for line in textwrap.wrap(" ".join(words.split()), 90, break_long_words=False, break_on_hyphens=False)]

    def flat(text):
        return " ".join(text.split()).casefold().rstrip(":.")

    page = {"pdfplumber": "\n".join(lines(part["seen"]))}
    try:
        more = only_in_pdf(resume, page, exact=True)
    except ValueError as exc:
        return [f"{name} cannot be compared with resume.json: nothing can be built from that as it is now ({exc}) - correct it"], []
    hidden, others = links_apart(resume, part["links"], part["seen"])
    hidden, others = [link for link in hidden if link not in part["unused"]], others + [link for link in hidden if link in part["unused"]]
    notes = [f"{name}: links in it that resume.json does not have lead to {quoted(others)} - look whether they are right"] if others else []
    if ours:
        way = ": build it again" if state == "built" else (
            ", or changed after the build: write into resume.json what has to stay, then build it again (the builder keeps this one beside it). "
            "When it is the user's own work, let them save it once more in Word: then only its texts and figures are compared")
        first = [line for line in more if not line.startswith("(")] or not_in_pdf(resume, page) or more
        return [f"{name} does not say what resume.json says: {quoted(first, 2)} - it was built from another version{way}"] if more else [], notes
    way = f" - change it in the program that saved it, or bring resume.json in line with it ({AS_IN_THE_MASTER}) and build only the PDF again"
    missing, pieces, figures = compared(resume, page, exact=True)
    margins, explained = set(map(flat, lines(part["margins"]))), set()
    apart = dict(lines_apart(resume, part["seen"].splitlines(), explained))
    problems = [f'{name}: a link in it leads to "{link}", an address that neither its page nor resume.json shows{way}' for link in hidden]
    problems += [f'{name} says "{theirs}" where resume.json says "{mine}"{way}' for mine, theirs, sure in figures if sure]
    notes += [f'{name} says "{theirs}" where resume.json says "{mine}" - is it the same?' for mine, theirs, sure in figures if not sure]
    if missing:
        new = [line for line, new in apart.items() if new]
        problems.append(f"{name}: texts of resume.json are missing in it: {quoted(missing, 3)}{'; it says ' + quoted(new, 3) if new else ''}{way}")
    if pieces:
        notes.append(f"{name}: texts of resume.json that stand in it only in pieces, in another order, or fewer or more times: {quoted(pieces)} - compare "
                     "each one by eye, its figures and dates too")
    notes += [f'{name} shows the e-mail address "{near}" and resume.json "{mail}" - compare them letter by letter' for mail, near in longer_mail(resume, page)]
    lost = [line for line, new in apart.items() if new and flat(line) not in margins]
    if older and lost:
        problems.append(f"{name} says {quoted(lost)}, and resume.json, which was changed after it, does not - "
                        "take it out there; when it is meant to be there, save the file once more in that program")
    first = sorted(dict.fromkeys([line for line in more if not line.startswith("(") and line not in explained] + [line for line, new in apart.items() if new]),
                   key=lambda line: (not apart.get(line), flat(line) in HEADINGS, (flat(line) in margins) != bool(apart.get(line)), line not in apart))
    if first and not (older and lost):            # what is new, a header first; then another order or other signs, then headings
        notes.append(f"{name} says more than resume.json, or has other signs or another order: {quoted(first)} - read it: "
                     "only what resume.json says was compared with the master resume")
    if state == "changed":
        notes.append(f"{name} was changed or saved in another program after the build - look for lines in it that are struck out, highlighted or hidden")
    return problems, notes


def ooxml_text(xml, fields=True, spaced=False):
    """The text of WordprocessingML: runs joined as Word shows them, a line per paragraph. spaced: every tag is a
    space (chart and diagram parts, where each value stands alone)."""
    if not fields:
        xml = re.sub(r"<w:instrText\b[^>]*>.*?</w:instrText>", " ", xml, flags=re.S)
    text = re.sub(r"<w:(?:br|tab)\b[^>]*>", " ", re.sub(r"</w:p>", "\n", xml))
    text = re.sub(r"<w:sym\b[^>]*>", "\ufffd", re.sub(r"<w:noBreakHyphen\b[^>]*>", "-", text))     # a sign of a symbol font
    return html.unescape(re.sub(r"<[^>]+>", " " if spaced else "", text))


def shown_text(xml):
    """The text of WordprocessingML sign by sign as Word shows it, a line per paragraph. Only what stands in a text element counts: a
    space between two elements is no space in the line ("2" and "10" in two of them are "210"), nor is one at the end of an element
    that does not ask to keep it. What was moved while changes are tracked stands where it was moved to. A text box stands behind the
    paragraph that holds it, and once: the same box for old programs (Fallback) is not shown."""
    levels, hidden = [([], [])], 0                # (the text, the boxes of its open paragraph) of the document and of each open box
    for end, name, given, text in re.findall(r"<(/?)(?:[\w.-]+:)?(t|p|br|cr|p?tab|noBreakHyphen|sym|inline|pict|object|moveFrom|Fallback|txbxContent)(?=[\s/>])([^>]*)>([^<]*)", xml):
        out, boxes = levels[-1]
        if name in ("moveFrom", "Fallback"):
            hidden = max(0, hidden + (0 if given.endswith("/") else -1 if end else 1))
        elif hidden or given.endswith("/") and name in ("t", "p", "txbxContent"):
            continue
        elif name == "txbxContent" and not end:
            levels.append(([], []))
        elif name == "txbxContent" and len(levels) > 1:
            levels.pop()
            levels[-1][1].append("".join(out + boxes))
        elif end and name == "p":
            out += ["\n", *boxes]
            boxes.clear()
        elif not end and name == "t":
            out.append(html.unescape(text if "preserve" in given else text.strip(" \t\r\n")))
        elif not end and name != "p":
            out.append({"br": "\n", "cr": "\n", "noBreakHyphen": "-", "sym": "\ufffd"}.get(name, " "))
    return "".join(part for level in levels for some in level for part in some)


XMP = re.compile(r"<\?xpacket begin.*?<\?xpacket end[^>]*>|<x:xmpmeta\b.*?</x:xmpmeta>", re.S)


def xmp_packets(text):
    """The XMP packets in a text or in a file's bytes read as Latin-1 - a picture keeps its own, with the paths and
    the author of the program that made it - and nothing else of the bytes around them."""
    return XMP.findall(text)


def without_xmp_marks(text):
    """The properties of a file with only the title, description, keywords and author of an XMP packet: the rest are words of a
    program ("R=41 G=171", "illustrator:Type"), and no claim of a person."""
    def words(packet):
        fields = re.findall(r"<(dc:(?:title|description|subject|creator)|pdf:Keywords|photoshop:Headline)\b[^>]*>(.*?)</\1>", packet[0], re.S)
        fields += re.findall(r"\b(pdf:Keywords|photoshop:Headline)=\"([^\"]*)\"", packet[0])
        return "\n".join(re.sub(r"<[^>]*>", " ", some) for _, some in fields)
    return XMP.sub(words, text)


# Attributes of a DOCX that hold names, addresses or paths: the authors and initials of comments and changes, the
# accounts in people.xml, field codes, link tips; the names, descriptions and titles of pictures (DrawingML and VML);
# document variables; the names and tags of content controls.
DOCX_ATTRS = re.compile(r"\b\w+:(?:author|initials|userId|providerId|instr|tooltip|title)=([\"'])(.*?)\1", re.S)
DOCX_TAGS = ((re.compile(r"<\w+:(?:docPr|cNvPr)\b[^>]*>"), re.compile(r"\b(?:name|descr|title)=([\"'])(.*?)\1", re.S)),
             (re.compile(r"<v:\w+\b[^>]*>"), re.compile(r"\balt=([\"'])(.*?)\1", re.S)),
             (re.compile(r"<w:(?:docVar|alias|tag)\b[^>]*>"), re.compile(r"\bw:(?:name|val)=([\"'])(.*?)\1", re.S)))


def docx_parts(path):
    """file_parts() of a DOCX."""
    words = docx_text(path, fields=False)
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            main = next((n for n in names if re.fullmatch(r"word/document\d*\.xml", n)), "")   # document2.xml: Word on the web
            if not main:
                raise Broken(f"{path.name} cannot be read as DOCX: it has no word/document.xml")
            parts = {n: z.read(n).decode("utf-8", "replace") for n in names
                     if re.fullmatch(r"docProps/[^/]+\.xml|customXml/[^/]+\.xml|word/.+\.xml|(?:.*/)?_rels/[^/]*\.rels", n)}
            pictures = [packet for n in names if n.startswith("word/media/")
                        for packet in xmp_packets(z.read(n).decode("latin-1"))]
    except Broken:
        raise
    except Exception as exc:
        raise Broken(f"{path.name} cannot be read as DOCX: {exc}") from exc
    properties, links, unused, template = list(pictures), [], [], ""
    for name, xml in parts.items():
        if name.endswith(".rels"):
            user = parts.get(name.replace("_rels/", "").removesuffix(".rels"), "")
            for tag in re.findall(r"<Relationship\b[^>]*>", xml):
                if re.search(r"TargetMode=[\"']External", tag):
                    found = [html.unescape(target) for target in re.findall(r"\bTarget=[\"']([^\"']*)", tag)]
                    links += found
                    if not any(re.search(rf"[\"']{re.escape(one)}[\"']", user) for one in re.findall(r"\bId=[\"']([^\"']*)", tag)):
                        unused += found           # a program has left it there: nobody can click on it
        elif not name.startswith("word/"):
            properties.append(html.unescape(xml))
        else:
            found = [value for _, value in DOCX_ATTRS.findall(xml)]
            found += [value for tags, attrs in DOCX_TAGS for tag in tags.findall(xml) for _, value in attrs.findall(tag)]
            fields = re.findall(r"<w:instrText\b[^>]*>(.*?)</w:instrText>", xml, re.S)   # a field code in pieces
            found += fields
            properties += [html.unescape(value) for value in found if value.strip()]
            simple = [value for _, value in re.findall(r"\bw:instr=([\"'])(.*?)\1", xml, re.S)]
            links += [html.unescape(target) for _, target in re.findall(r"<v:\w+\b[^>]*?\bhref=([\"'])(.*?)\1", xml, re.S)]           # a drawn shape
            codes = html.unescape(" ".join(simple) + " " + "".join(fields))
            links += re.findall(r'HYPERLINK\s+(?:\\\w\s+)*"([^"]+)"', codes)   # a field's link, shown as its text
            if name == "word/comments.xml":
                properties.append(ooxml_text(xml))          # read with the words too; an address in a note is checked
            elif name == "word/glossary/document.xml":
                template = ooxml_text(xml)          # texts that Word offers to insert
            elif re.fullmatch(r"word/(?:charts/chart|diagrams/data)\d*\.xml", name):
                words += "\n" + ooxml_text(re.sub(r"<(c\d*:(?:f|sqref))>[^<]*</\1>", " ", xml), spaced=True)          # not "Sheet1!$C$1"
    parts = {name: re.sub(r"<c:v>([^<]*)</c:v>", r"<a:p><a:t>\1</a:t></a:p>", xml) if name.startswith("word/charts/") else xml for name, xml in parts.items()}
    seen = "\n".join(shown_text(xml) for name, xml in parts.items()
                     if re.fullmatch(r"word/(?:document\d*|header\d*|footer\d*|footnotes|endnotes|diagrams/data\d*|charts/chart\d*)\.xml", name))    # and SmartArt
    margins = "\n".join(shown_text(xml) for name, xml in parts.items() if re.fullmatch(r"word/(?:header|footer)\d*\.xml", name))
    return {"words": words, "template": template, "seen": seen, "margins": margins, "properties": properties, "links": links, "unused": unused, "pages": None, "raw": "",
            "embedded": [n for n in names if n.startswith("word/embeddings/") and not n.endswith("/")],
            "comments": bool(re.search(r"<w:comment\b", parts.get("word/comments.xml", ""))), "chunks": bool(re.search(r"<w:altChunk\b", parts.get(main, ""))),
            "changes": bool(re.search(r"<w:(?:ins|del|moveFrom|moveTo|\w+Change)\b", parts.get(main, "")))}


def pdf_unescape(text):
    """PDF literal-string escapes undone: \\100 is "@", \\( is "(", \\\\ is one backslash."""
    def one(match):
        code = match.group(1)
        if code[0] in "01234567":
            return chr(int(code, 8) & 0xFF)
        return {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}.get(code, code)
    return re.sub(r"\\([0-7]{1,3}|.)", one, text, flags=re.S)


def without_syntax(text):
    """The bytes of a PDF without the words of the format: "2 0 R", "/Type /Catalog". What stands in brackets is a text and stays as it is:
    "(Portfolio/Root)"."""
    text = re.sub(r"(?:^|(?<=[\r\n]))%(?:PDF-|%EOF| ReportLab )[^\r\n]*", " ", text)
    out, end, start, depth = [], 0, 0, 0
    for m in re.finditer(r"\\.|[()]", text, re.S):
        if m[0] == "(":
            start, depth = start if depth else m.start(), depth + 1
        elif m[0] == ")" and depth:
            depth -= 1
            if not depth:
                out += [PDF_SYNTAX.sub(" ", text[end:start]), text[start:m.end()]]
                end = m.end()
    return "".join([*out, text[end:] if depth else PDF_SYNTAX.sub(" ", text[end:])])


def pdf_raw(data, syntax=True):
    """A PDF as it lies on disk, without its streams (page content, pictures, fonts) but with the XMP packets in them
    (a picture's own included), literal strings unescaped: an update appends new properties and leaves the old ones
    in the file, where a reader no longer shows them. syntax=False: without the words of the format itself between those strings."""
    kept = []

    def drop(match):
        if "xmpmeta" in match.group(1) or "xpacket" in match.group(1):
            kept.extend(xmp_packets(match.group(1)))
        return " "
    rest = re.sub(r"(?<!end)stream\r?\n(.*?)endstream", drop, data.decode("latin-1"), flags=re.S)
    if not syntax:
        rest = without_syntax(TOOL_STRINGS.sub(" ", rest))
    return "\n".join([pdf_unescape(rest), *kept])


def pdf_tree_texts(tree, out, limit=TREE_LIMIT):
    """The alternate and actual texts of a tagged PDF's structure tree - the descriptions of its pictures, which
    Chrome writes in UTF-16 for any language - visiting at most `limit` elements. True when it stopped there."""
    stack, seen = [tree], set()
    while stack and len(seen) < limit:
        item = stack.pop()
        item = item.get_object() if hasattr(item, "get_object") else item
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, dict):
            for key in ("/Alt", "/ActualText", "/E"):
                value = item.get(key)
                value = value.get_object() if hasattr(value, "get_object") else value
                if isinstance(value, (str, bytes)) and str(value).strip():
                    out.append(value.decode("latin-1") if isinstance(value, bytes) else str(value))
            if item.get("/K") is not None:
                stack.append(item["/K"])
        elif isinstance(item, list):
            stack.extend(item)
    return bool(stack)


def shown_field(note):
    """Whether a reader sees a form field: it is not hidden, and has a size."""
    flags, box = note.get("/F"), note.get("/Rect")
    flags, box = (one.get_object() if hasattr(one, "get_object") else one for one in (flags, box))
    try:
        sides = [float(side) for side in box]
        return not int(flags or 0) & 0b100010 and abs(sides[2] - sides[0]) > 1 and abs(sides[3] - sides[1]) > 1
    except (TypeError, ValueError, IndexError):
        return False


def pdf_meta(reader):
    """(properties, links, embedded, comments, unread, filled) of a parsed PDF: the document information, the XMP packet, the
    text and authors of comments on its pages, bookmarks, the descriptions of its pictures; where links and actions
    lead; files embedded or attached to a page; whether it carries comments; whether its structure was too large to
    read every picture description."""
    properties = [f"{str(key).lstrip('/')}: {value.get_object() if hasattr(value, 'get_object') else value}"
                  for key, value in (reader.metadata or {}).items()]
    root = reader.trailer["/Root"].get_object()
    xmp = root.get("/Metadata")
    if xmp is not None:
        properties.append(xmp.get_object().get_data().decode("utf-8", "replace"))
    links, embedded, comments, filled = [], list(reader.attachments), False, []
    for page in reader.pages:
        annots = page.get("/Annots")
        annots = annots.get_object() if annots is not None else []
        for ref in annots if isinstance(annots, list) else []:
            note = ref.get_object() if hasattr(ref, "get_object") else ref
            if not isinstance(note, dict):        # a null entry
                continue
            kind = note.get("/Subtype")
            for key in ("/Contents", "/RC", "/Subj") + (() if kind == "/Link" else ("/V", "/DV", "/TU") if kind == "/Widget" else ("/T",)):
                value = note.get(key)
                value = value.get_object() if hasattr(value, "get_object") else value
                if isinstance(value, (str, bytes)) and str(value).strip():
                    properties.append(value.decode("latin-1") if isinstance(value, bytes) else str(value))
                    filled += properties[-1:] if key == "/V" and shown_field(note) else []           # what is filled in stands on the page
                    comments = comments or (key == "/Contents" and kind not in ("/Link", "/Widget", "/Popup"))
            if kind == "/FileAttachment":
                spec = note.get("/FS")
                spec = spec.get_object() if hasattr(spec, "get_object") else spec
                embedded.append(str(spec.get("/UF") or spec.get("/F") or "a file") if isinstance(spec, dict)
                                else str(spec or "a file"))
            pdf_targets(note.get("/A"), links)
            pdf_actions(note.get("/AA"), links)
    pdf_targets(root.get("/OpenAction"), links)
    pdf_actions(root.get("/AA"), links)
    layers = root
    for key in ("/OCProperties", "/OCGs"):
        layers = layers.get(key) if isinstance(layers, dict) else None
        layers = layers.get_object() if hasattr(layers, "get_object") else layers
    for layer in layers if isinstance(layers, list) else []:
        layer = layer.get_object() if hasattr(layer, "get_object") else layer
        properties += [str(layer["/Name"])] if isinstance(layer, dict) and "/Name" in layer else []

    def titles(items):
        for item in items:
            if isinstance(item, list):
                titles(item)
            elif getattr(item, "title", None):
                properties.append(str(item.title))
    titles(reader.outline)
    unread = pdf_tree_texts(root.get("/StructTreeRoot"), properties)
    return properties, [unquote(link) for link in links], embedded, comments, unread, filled           # "acme%20bank" is "acme bank"


def pdf_parts(path):
    """file_parts() of a PDF. Each earlier version that an update left in the file is read as well."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise Broken(f"{path.name} cannot be checked: pypdf is missing - run outbox.py with the kit's venv "
                     "interpreter") from None
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise Broken(f"{path.name} is protected by a password - attach a copy without one")
        words = "\n".join(page.extract_text() or "" for page in reader.pages)
        properties, links, embedded, comments, unread, filled = pdf_meta(reader)
        data = path.read_bytes()
        for end in [m.end() for m in re.finditer(rb"%%EOF", data)][:-1][:30]:     # earlier versions
            try:
                earlier = PdfReader(io.BytesIO(data[:end]))
                old = pdf_meta(earlier) if not earlier.is_encrypted else ([], [], [], False, False, [])
            except Exception:                     # the first part of a linearized file is no whole PDF
                continue
            properties += old[0]
            links += old[1]
            embedded += [name for name in old[2] if name not in embedded]
        return {"words": words, "seen": "\n".join([words, *filled]), "properties": properties, "links": links, "pages": len(reader.pages),
                "raw": pdf_raw(data), "strings": pdf_raw(data, syntax=False), "embedded": embedded, "comments": comments, "changes": False, "unread": unread}
    except Broken:
        raise
    except Exception as exc:                      # pypdf raises its own types for a damaged file
        raise Broken(f"{path.name} cannot be read as a PDF ({type(exc).__name__}) - export it again") from exc


def file_parts(path):
    """What goes out with a PDF or DOCX besides what a reader sees on the page, as a dict: words; seen (the words a
    reader sees: no comments, no deleted text); properties (the
    document information, XMP packets - a picture's own too -, document properties, comments and the authors of
    comments and changes, field codes, picture descriptions, bookmarks, and those of earlier versions a PDF update
    left inside); links (where links and actions lead); raw (a PDF's bytes outside its streams, unescaped); embedded
    (files inside it); pages (None for a DOCX); comments and changes (whether it carries comments or tracked
    changes). Raises Broken when the file cannot be read."""
    return docx_parts(path) if path.suffix.lower() == ".docx" else pdf_parts(path)


def looks_like_resume(words, who):
    """The candidate's name and the headings of a resume, "Experience" and "Education", each on a line of its own."""
    flat = " ".join(words.split()).casefold()
    lines = {re.sub(r"[\s:.]+$", "", " ".join(line.split())) for line in words.splitlines()}
    return (any(" ".join(name.split()).casefold() in flat for name in who)
            and all(any(heading.fullmatch(line) for line in lines) for heading in RESUME_HEADINGS))


def unseen_parts(name, part):
    """(problems, notes) about what goes out with a file besides its page: paths and addresses in its properties or
    links, files inside it, comments and tracked changes. `part` is file_parts() of it."""
    problems, notes = [], []
    words, properties, links, raw = part["words"], part["properties"], part["links"], part["raw"]
    shown = list(dict.fromkeys(m.group(0) for m in LOCAL_PATH.finditer(words)))

    def mails_of(text, pattern=MAIL_SEEN):        # what follows an address without a space is another one
        text = XML_SIGNS.sub(lambda m: html.unescape(m[0]), text)
        text = re.sub(rf"(?<=[{UNSPACED}])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[{UNSPACED}])", " ", text)          # "...exampleまで"
        return pattern.findall(re.sub(r"(@[\w-]+(?:\.[\w-]+)+)", r"\1 ", text))

    visible = {mail.casefold() for text in (part["seen"], *links) for mail in mails_of(text)}
    paths = list(dict.fromkeys([m.group(0) for t in properties + links for m in LOCAL_PATH.finditer(t)]
                               + [m.group(0) for m in LOCAL_PATH.finditer(raw) if m.group(0) not in shown]))
    found = [mail for text in properties for mail in mails_of(text) if mail.casefold() not in visible]
    in_bytes = visible | {mail for one in visible for mail in mails_of(one, MAIL_IN_BYTES)}
    found += [mail for mail in mails_of(unquote(raw), MAIL_IN_BYTES) if mail.casefold() not in in_bytes]                 # not react@18.2.0
    mails = [mail for mail in dict.fromkeys(found) if not NOT_A_MAIL.search(mail)]     # placeholders, file names
    if paths:
        problems.append(f"{name}: a local path in its properties or links {paths[:3]} - clear the document "
                        "properties, save its pictures again without their metadata, or export it again")
    if mails:
        problems.append(f"{name}: an e-mail address in its properties or comments {mails[:3]} - clear the "
                        "document properties (author, last modified by) and comments, or export it again")
    if part["embedded"]:
        problems.append(f"{name} has files embedded in it {part['embedded'][:3]} - save it again without them, or "
                        + ("send it as a PDF" if part["pages"] is None else "print it to a new PDF, which leaves them out"))
    if shown:
        notes.append(f"{name}: its text shows a local path {shown[:3]} - a printed page header or footer adds "
                     "one; keep it only if it is meant to be there")
    if part["comments"]:
        notes.append(f"{name} has comments in it - they go along with the file; delete the ones not meant for "
                     "the employer")
    if part["changes"]:
        notes.append(f"{name} has tracked changes - deleted text stays inside the file; accept or reject them first")
    if part.get("unread"):
        notes.append(f"{name}: its structure is too large to read every picture description - look at them yourself")
    if part.get("chunks"):
        notes.append(f"{name}: a part of it is another file (altChunk) whose words were not read - open it in Word and save it once more")
    return problems, notes


def unseen_texts(label, part):
    """The same parts as texts for the forbid.json check, without what a program writes about itself: what a reader can open, and the bytes
    of a PDF, where only names are looked for: "R", "C" and "XML" are words of every PDF, not a claim of its author."""
    kept = [TOOL_STRINGS.sub(" ", text) for text in part["properties"]]           # cut part by part: no cut runs on
    kept = [(DOCX_FRAME if part["pages"] is None else PDF_FRAME).sub("\n", FIELD_SWITCH.sub(" ", text)) for text in kept]
    raw = [(f"{label}{IN_BYTES}", TOOL_STRINGS.sub(" ", part.get("strings", part["raw"])))] if part["raw"] else []
    return [(f"{label} (properties and links)", "\n".join([*kept, *part["links"]])), *raw]


def check_extras(folder, app, files):
    """Problems, notes and the texts for the forbid.json check of the files in extra_attachments."""
    problems, notes, texts = [], [], []
    extras = app.get("extra_attachments") or []
    if not extras:
        return problems, notes, texts
    if not FOLLOWUP_FOLDER.search(folder.name):
        problems.append("extra_attachments: only a message on top of an application (a folder <folder>_followup) "
                        "carries files besides the resume - an application sends the resume and the letter only")
    elif app.get("channel") not in MESSAGE_CHANNELS:
        problems.append(f"extra_attachments go only with a message: channel {', '.join(MESSAGE_CHANNELS)}")
    resumes = {inside(folder, n) for n in files} - {None}
    resumes |= {p.with_suffix(".pdf") for p in resumes if p.with_suffix(".pdf").is_file()}
    digests = {hashlib.sha256(p.read_bytes()).digest() for p in resumes}
    who = set()                                   # build_resume.py titles a resume "<name> - Resume"
    for source in (folder / "resume.json", folder.parent.parent / "master-resume.json"):
        try:
            data = read_json(source) if source.is_file() else {}
        except Broken:
            data = {}
        if isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"].strip():
            who.add(data["name"].strip())
    again = "is the resume again - the resume goes in attachments, where it is checked"
    attached = [p for p in (inside(folder, n) for n in files) if p]
    listed, total = {str(n).casefold() for n in files}, sum(p.stat().st_size for p in attached)
    for name in extras:
        if str(name).casefold() in listed:        # Clean.docx and Clean.DOCX are one file on macOS and Windows;
            problems.append(f"{name} is listed twice")   # checked by name first, so Linux says the same
            continue
        listed.add(str(name).casefold())
        path = inside(folder, name)
        if not path or path.suffix.lower() not in (".pdf", ".docx"):
            problems.append(f"extra attachment must be a .pdf or .docx in this folder: {name}")
            continue
        if PRIVATE_FILE.match(re.sub(r"case[-_ ]?stud(?:y|ies)", "case", path.stem, flags=re.I)):
            problems.append(f"{name} looks like a private note - it is never sent")   # a case study is a work sample
            continue
        if path.stem.casefold() in {p.stem.casefold() for p in resumes} \
                or hashlib.sha256(path.read_bytes()).digest() in digests:
            problems.append(f"{name} {again}")    # a copy, or the same resume in the other format
            continue
        try:
            part = file_parts(path)
        except Broken as exc:
            problems.append(str(exc))
            continue
        words, properties = "\n".join([part["words"], part.get("template", "")]).strip("\n"), part["properties"]
        if any(re.search(rf"(?:^Title: |<dc:title>){re.escape(n)} - Resume", t, re.M) for n in who for t in properties):
            problems.append(f"{name} {again}")
            continue
        if looks_like_resume(words, who):
            notes.append(f"{name} looks like a resume or holds one (your name with Experience and Education "
                         "headings) - a resume goes in attachments; if it is a work sample with an About page, the "
                         "audit checks that page against the master resume")
        found, warned = unseen_parts(name, part)
        problems, notes = problems + found, notes + warned
        if len(words.split()) < 30:
            notes.append(f"{name}: little text can be read in it - the check does not see words in pictures; "
                         "look at every page")
        size = path.stat().st_size
        total += size
        size = f"{size / 1_000_000:.1f} MB" if size >= 1_000_000 else f"{max(1, round(size / 1000))} KB"
        pages = part["pages"]
        shape = f"{pages} page{'s' if pages > 1 else ''}, " if pages else ""
        notes.append(f"also attached: {name} ({shape}{size}) - list it in the package; the audit reads it whole")
        texts.append((f"{EXTRA}{name}", f"{words}\n{rejoined(words)}" if pages else words))
        texts += unseen_texts(f"{EXTRA}{name}", part)
    if app.get("channel") == "gmail" and total > 25_000_000:
        notes.append(f"the files come to {total / 1_000_000:.0f} MB - Gmail sends more than 25 MB as a Drive link, "
                     "not as attachments; send fewer or smaller files")
    return problems, notes, texts


def signed_by_another(name, part, person):
    """A note on the title and the author in the properties of a file, which a reader can open, when they do not name the person."""
    said = []
    for what, fields in (("title", r"^Title: (.+)$|<dc:title>([^<]+)</dc:title>"), ("author", r"^Author: (.+)$|<dc:creator>([^<]+)</dc:creator>")):
        found = next((next(filter(None, m.groups())).strip() for text in part["properties"] for m in re.finditer(fields, text, re.M)), "")
        if found and set(name_words(plain(person))) - set(name_words(plain(found))) and plain(found) not in ("(unspecified)", "(anonymous)", "untitled", "python-docx"):
            said.append(f'the {what} "{one_line(found)[:100]}"')
    return [f"{name}: its properties show {' and '.join(said)} - look whether an employer may see that"] if said else []


def corrected_beside(folder, docx):
    """Notes on a DOCX of the same resume that somebody has changed after the build: the PDF beside it goes out without that."""
    from build_resume import state_of
    try:
        if not docx.is_file() or state_of(docx) != "changed":
            return []
        part = docx_parts(docx)
        found, warned = docx_against_json(folder, docx, part)
    except Broken:
        return []
    said = [f"{docx.name} says something in comments or tracked changes"] if part["comments"] or part["changes"] else []
    said += [text for text in found + warned if " says " in text or " missing " in text]
    return [f"the DOCX beside it was changed after the build, and only the PDF goes out: {said[0]}"] if said else []


def damaged(docx):
    """Whether a DOCX was cut short or has a broken part."""
    from build_resume import state_of
    return state_of(docx) == "damaged"


def proven(pdf):
    """Whether a PDF is byte for byte as the builder of this kit wrote it."""
    from build_resume import state_of
    return state_of(pdf) == "built"


def check_pdf(folder, pdf, sent, older=False):
    """Run the resume checker now; an old result says nothing about this file. sent: the PDF itself goes out, not a DOCX
    beside it. older: than resume.json. That says nothing against a PDF with the builder's code, which was compared with the JSON as a
    whole; one of a version before 2.19 is built again; in somebody's own can still stand what the JSON has lost since. Returns
    (problems, warnings); warnings (long-dash dates, phrases copied from vacancy.md into the resume) are shown to the user and the
    auditor, they do not block."""
    cmd = [sys.executable, "-B", str(CHECKER), str(pdf), "--resume", str(folder / "resume.json"), "--master",
           str(folder.parent.parent / "master-resume.json"), "--forbid", str(folder / "forbid.json"), "--json"]
    if (folder / "vacancy.md").is_file():
        cmd += ["--vacancy", str(folder / "vacancy.md")]
        if keyword_terms(str(folder / "keywords.json")):   # a broken file would stop the checker
            cmd += ["--keywords", str(folder / "keywords.json")]
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        report = json.loads(run.stdout)
        problems, notes = [f"{pdf.name}: {p}" for p in report["problems"]], []
        if sent and older and report.get("state") != "built":
            if report.get("made_by_the_kit"):
                problems.append(f"{pdf.name} is older than resume.json - build it again")
            elif report.get("new_lines"):
                problems.append(f"{pdf.name} says {quoted(report['new_lines'])}, and resume.json, which was changed after it, does not - take it out "
                                "there; when it is meant to be there, save the PDF once more in that program")
            else:
                notes.append(f"resume.json was changed after {pdf.name} was saved - what it has lost since may still stand in the PDF: read it")
        for text in report.get("warnings", []):
            drawing = text.startswith(CANNOT_DRAW)
            if drawing and not sent:              # the DOCX goes out, and it shows them right
                continue
            blocks = drawing and report.get("script_drawn_wrong")
            (problems if blocks else notes).append(f"{pdf.name}: {text}" if drawing or text.startswith("date") else text)
        return problems, notes
    except (ValueError, KeyError, TypeError):
        last = (run.stderr.strip() or "no output").splitlines()[-1]
        return [f"{pdf.name}: the resume checker failed ({last}) - use the kit's venv interpreter"], []


def package_digest(folder, app):
    """What goes out: application.json and the files it names, as one SHA-256."""
    h = hashlib.sha256(json.dumps(app, sort_keys=True, ensure_ascii=False).encode("utf-8", "surrogatepass"))
    for name in [app.get("message_file"), *(app.get("attachments") or []), *(app.get("extra_attachments") or [])]:
        path = inside(folder, name)
        if name and path is None:                 # check() names it for the package itself; this is the one it follows
            raise Broken(f"{folder.name}: {name} is listed in application.json but is missing or not a plain file "
                         "in the folder - restore it, then run check again")
        h.update(f"|{name}|".encode("utf-8", "surrogatepass"))
        h.update(hashlib.sha256(path.read_bytes()).digest() if path else b"missing")
    return h.hexdigest()


def file_digest(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return "missing"
    if not path.is_file():
        raise Broken(f"{path.name} is not a readable source file")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def kit_version():
    data = read_json(KIT_JSON)
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise Broken("cannot determine the version in kit.json")
    return version


def sources(folder):
    """What the audit reads besides the package, each as a digest ("missing" when absent): the candidate's facts, the
    folder's resume data, posting and forbidden terms, the kit's version, and for a message on top of an application
    (<folder>_followup) the package of that application - nothing in the message may go beyond what it said."""
    career = folder.parent.parent
    found = {name: file_digest(path) for name, path in (
        ("candidate.md", career / "candidate.md"), ("master-resume.json", career / "master-resume.json"),
        ("resume.json", folder / "resume.json"), ("vacancy.md", folder / "vacancy.md"),
        ("forbid.json", folder / "forbid.json"))}
    found["the kit's version"] = kit_version()
    followup = FOLLOWUP_FOLDER.search(folder.name)
    if followup:
        base = folder.name[:followup.start()]
        if not base or base in (".", ".."):
            raise Broken("invalid follow-up folder name")
        first = folder.with_name(base)
        try:
            (first / "application.json").lstat()
        except FileNotFoundError:
            found["the application it follows"] = "missing"  # original sent outside the kit
        else:
            found["the application it follows"] = package_digest(first, read_app(first))
    return found


def capture(folder, app):
    """Derive the displayed code and the diagnostic fields from the same reads."""
    digest = package_digest(folder, app)
    found = sources(folder)
    h = hashlib.sha256(digest.encode("ascii"))
    h.update(json.dumps(found, sort_keys=True).encode("utf-8"))
    return h.hexdigest(), {"package": digest[:16], "sources": {k: v[:16] for k, v in found.items()}}


def package_code(folder, app):
    return capture(folder, app)[0][:12]


def confirm(folder, expected):
    # The outbox lock serializes commands, not edits by other programs.
    if capture(folder, read_app(folder))[0] != expected:
        raise Broken("a file changed during the command - run check and show the package again")


def what_changed(record, now):
    names = []
    if isinstance(record.get("package"), str) and record["package"] != now["package"]:
        names.append("the package")
    old = record.get("sources") if isinstance(record.get("sources"), dict) else {}
    names += [name for name in sorted(set(old) | set(now["sources"]))
              if old and old.get(name) != now["sources"].get(name)]
    return f" ({', '.join(names)} changed)" if names else ""


def record_time(record, *, legacy=False):
    """Read the exact format we write. Old approvals can omit the offset."""
    local, offset = record.get("at"), record.get("utc_offset")
    if not isinstance(local, str) or len(local) != 19:
        return None
    if legacy and "utc_offset" not in record:
        offset = ""
    elif not isinstance(offset, str) or not offset:
        return None
    try:
        given = dt.datetime.fromisoformat(local + offset)
    except ValueError:
        return None
    return given if given.isoformat(timespec="seconds") == local + offset else None


def recorded_audit(log, code, now):
    """An absent record permits a manual hand-off. A damaged record does not."""
    blocked = log.get("no_go_codes", [])
    if not isinstance(blocked, list) or not all(isinstance(c, str) and re.fullmatch(r"[0-9a-f]{12}", c)
                                               for c in blocked):
        raise Broken("damaged no_go_codes in send-log.json")
    audit = log.get("audit", {})
    if "audit" in log:
        if (not isinstance(audit, dict) or audit.get("verdict") not in VERDICTS
                or not isinstance(audit.get("code"), str) or not re.fullmatch(r"[0-9a-f]{12}", audit["code"])
                or record_time(audit) is None
                or not isinstance(audit.get("package"), str) or not isinstance(audit.get("sources"), dict)
                or (audit["code"] == code and any(audit.get(k) != v for k, v in now.items()))):
            raise Broken("no GO from the audit for this package - damaged audit in send-log.json")
    if code in blocked:
        return {"code": code, "verdict": "NO-GO"}
    return audit


def remember_verdict(log, code, verdict):
    # Carry forward a refusal written before no_go_codes existed. Never revive an old GO.
    blocked = set(log.get("no_go_codes", []))
    previous = log.get("audit", {})
    if previous.get("verdict") == "NO-GO":
        blocked.add(previous["code"])
    if verdict == "NO-GO":
        blocked.add(code)
    else:
        blocked.discard(code)
    if blocked:
        log["no_go_codes"] = sorted(blocked)
    else:
        log.pop("no_go_codes", None)


def stands_whole(address, text):
    """Whether the text holds the address itself, not a longer one around it: jobs@contoso.example is neither in
    hr-jobs@contoso.example nor in jobs@contoso.example.org. A new sentence right after it ("...example.Write us") and
    the marks of Markdown are no part of it; in "Jobs@Contoso.Com.Au" the end is one."""
    return any(not (re.search(r"\.[A-Z][a-z]*$", m[0]) and re.match(r"\.[A-Z][a-z]{1,3}\b", text[m.end():]))
               for m in re.finditer(rf"(?<![A-Za-z0-9])(?<![A-Za-z0-9][_.+&'!#$%?^`{{}}~-])(?i:{re.escape(address)})"
                                    r"(?!-?[A-Za-z0-9]|\.(?![A-Z][a-z]+\b)[A-Za-z0-9])", text))


def names_company(name, text):
    """Whether the text names the company in any of its spellings: accents, umlauts written out, "&" or "and", capitals.
    In small letters only a name that is written so: "target" is a word. A name of two or three characters: as it
    stands."""
    signs = "|".join(sorted(JOINING, key=len, reverse=True))
    for table in (LETTERS, UMLAUTS):
        both = {**table, **{ord(chr(c).upper()): new.capitalize() for c, new in table.items()}, ord("ß"): "ss"}
        mine, where = (unaccented(t.translate(both)) for t in (name, text))
        words = re.findall(r"[^\W_]+|[&+]", mine)
        joins = [0 < n < len(words) - 1 and (w in "&+" or w.casefold() in JOINING) for n, w in enumerate(words)]
        # A sign that the name writes itself is its own, also glued in: "Contoso-andToys". Another one has to stand alone.
        body = r"[\W_]{0,3}".join((rf"(?:[&+]|\b(?:{signs})\b" + (rf"|{re.escape(w)})" if w not in "&+" else ")")) if j else re.escape(w)
                                  for w, j in zip(words, joins))
        flags = 0 if len("".join(words)) <= 3 else re.I
        for hit in re.finditer(rf"(?<!\w){body}(?!\w)", where, flags) if words else ():
            one_word_there = len(words) > 1 and len(hit.group()) >= GLUED and hit.group().isalnum()          # "www.contosoandtoys.example"
            if hit.group() != hit.group().lower() or mine == mine.lower() or one_word_there:
                return True
    return False


BOARDS = re.compile(r"(?:^|\.)(?:linkedin\.com|indeed\.[a-z.]+|djinni\.co|dou\.ua)$", re.I)          # their own sites say nothing about who hires


def sites_in(text):
    """What the links and addresses of a text lead to, each in the form of an address: "x@careers.contoso.example" for a page there, and
    "contoso" for the page of a company at a service that many employers use ("boards.ats.example/contoso/jobs/1")."""
    out, text = [], text[:200_000].strip()
    whole = re.sub(r"(?<![\w.@/:-])(?=(?:[\w-]{1,63}\.){1,9}[^\W\d_]{2,20}(?![\w-]))", "https://", text)          # "careers.contoso.example"
    for host, *path in re.findall(r"(?i)\b(?:https?://|www\.)([\w-]+(?:\.[\w-]+)+)(?::\d+)?(?:/([\w%-]+))?(?:/([\w%-]+))?(?:/([\w%-]+))?", whole):
        out += [] if BOARDS.search(host) else [f"x@{host}"]
        at = next((n + 1 for n, part in enumerate(path[:2]) if part.casefold() in ("company", "companies", "c", "o", "cmp", "pages", "recruiting")), 0)
        out += [unquote(part) for part in (path[:1] if at == 2 else []) + path[at:at + 1] if len(part) > 2]
    return list(dict.fromkeys(out + [f"x@{mail.rsplit('@', 1)[1]}" for mail in MAIL_SEEN.findall(text)]))


def on_a_site_of(name, text, company):
    """The first page or address in a text that stands on a site of the employer `name`; "" when there is none. company: the vacancy's, as
    for is_employer()."""
    for site in sites_in(text):
        if ADDRESS.fullmatch(site) and (is_employer(name, site, company) or is_employer(without_front(name), site, company)
                                        or sign_in_domain(name, site) and not is_employer(company, site)):
            return site.removeprefix("x@")
        words = site.replace("-", " ")
        if not ADDRESS.fullmatch(site) and site.casefold() not in DEPARTMENTS and len(company_key(name)) > 2 and (
                same_name(name, words) or over_the_joint(words, name) and looks_like(name, words)):
            return site
    return ""


def pieces_behind(text):
    """The names behind the first one of a field: "Contoso" in "Northwind Recruiting (Contoso)" and "Product Designer at Contoso". Split in three
    ways, for a name can hold one of the rarer signs and words itself: "Q by Contoso", "Q\u2022Contoso", "Q + Contoso"."""
    text, out = html.unescape(text[:600]), []
    for between in (r"[(),;|/@\[\]:]|\s(?:at|for|via|c/o|bei|f\u00fcr|chez|pour|en|\u0432|\u0443|\u0434\u043b\u044f)\s|\s[-\u2013\u2014]\s",
                    r"[(),;|/@\[\]:\u00b7\u2022>\u2192\"\u00ab\u00bb\u201e\u201c\u201d]|\s(?:at|for|via|c/o|with|client|on behalf of|bei|f\u00fcr|im auftrag von|chez|pour|en"
                    r"|\u0432|\u0443|\u0434\u043b\u044f)\s|\s[-\u2013\u2014]\s",
                    r"[(),;|/@\[\]{}:=\n\u00b7\u2022\u2219\u25cf>\u2192\"\u00ab\u00bb\u201e\u201c\u201d\u201a]|(?<!\w)['\u2018\u2019]|['\u2018\u2019](?!\w)|['\u2019]s\b|\s\+\s|(?<=\w{3})\+(?=\w{3})"
                    r"|\s(?:at|for|via|c/o|by|with|clients?|on behalf of|i\.\s?a\.|bei|f\u00fcr(?: die)?|im auftrag (?:von|der)|kunde|chez|pour|en|\u0432|\u0443|\u0434\u043b\u044f)\s"
                    r"|\s[-\u2013\u2014\u2015](?:\s|(?=\w))"):
        out += [part.strip(" _*") for part in re.split(between, text, flags=re.I)[1:] if part and len(part.strip(" _*")) > 1]
    return list(dict.fromkeys(out))


def from_the_posting(source, vacancy, recipient, running, groups):
    """Notes on what the saved posting and the fields say about who gets the application: an address that does not stand in the
    posting, and a name that must not get this - an agency passes an application on to its client."""
    notes, body, company = [], norm(source), str(vacancy.get("company") or "")
    fields = [("company field", company), ("job title", str(vacancy.get("title") or "")), ("recipient's field", str(recipient.get("name") or "")),
              ("link of the vacancy", unquote(str(vacancy.get("url") or "")))]
    address = recipient.get("address", "")
    if body.strip() and EMAIL.fullmatch(address) and not stands_whole(address, body):
        notes.append(f"{address} does not stand in the saved posting (vacancy.md) - compare it letter by letter with its "
                     f"source: {recipient.get('source', '').strip() or 'none is given'}")
    for name in running:
        bare = norm(without_legal_form(name))
        site = "" if same_name(name, company) else on_a_site_of(name, body, company)
        if len(bare) > 1 and not same_name(name, company) and (names_company(bare, body) or site):
            notes.append(f"the posting names {bare}{f' ({site})' if site and not names_company(bare, body) else ''}, the current employer - it may be "
                         "where the application ends up: ask the user before anything goes out")
            continue
        first, *more = [w for w in re.findall(r"[^\W_]+", bare) if w.casefold() not in NOT_A_NAME] or [""]        # "Contoso" for "Contoso Europe"; and
        if (more and len(first) >= GLUED_WHOLE and first[0].isupper() and not same_name(name, company)
                and names_company(first, body) and not re.search(rf"(?<![\w.@#/-]){re.escape(first.lower())}(?![\w@/-]|\.\w)", body)):         # "digital" is a word, "#contoso" is none
            notes.append(f'the posting names "{first}", which can be {bare}, the current employer - it may be where the application ends up: ask the user '
                         "before anything goes out")
    for part in dict.fromkeys(p for group, terms in groups.items() if group != "claim" for t in terms for p in bare_parts(t)):
        if company and same_name(part, company):
            notes.append(f"{company} is a name from the disclosure rules - stop and ask the user whether it may receive this")
        elif forbidden(part, body):
            notes.append(f"the posting names {part}, a name from the disclosure rules - if it is the client behind the "
                         "posting, ask the user before anything goes out")
        else:
            notes += [f"the {label} names {part}, a name from the disclosure rules - if it is the client behind the vacancy, ask the user before "
                      "anything goes out" for label, text in fields if forbidden(part, norm(text))][:1]
    return notes


def check(folder, app):
    """Return (problems, notes). Problems block approval and sending; notes are shown to the user."""
    problems, notes = [], []
    vacancy, recipient = app.get("vacancy") or {}, app.get("recipient") or {}
    channel = app.get("channel")
    for field in ("title", "company", "key"):
        if not vacancy.get(field, "").strip():
            problems.append(f"vacancy.{field} is empty")
    if not vacancy.get("url", "").strip() and not vacancy.get("key", "").startswith("other:"):
        problems.append("vacancy.url is empty (allowed only for an other:... key; never make a link up)")
    if channel not in CHANNELS:
        problems.append(f"channel must be one of {', '.join(CHANNELS)}")
    address, sender = recipient.get("address", ""), app.get("from") or ""
    if channel == "gmail":
        if not EMAIL.fullmatch(address):
            problems.append('recipient.address must be exactly one plain e-mail address (one with other signs goes by the channel "manual")')
        if not EMAIL.fullmatch(sender):
            problems.append('"from" must be the Gmail address the message is sent from')
        if not (app.get("subject") or "").strip():
            problems.append("subject is empty")
        if EMAIL.fullmatch(address) and company_key(vacancy.get("company"))[:4] not in address.split("@")[1].lower():
            notes.append(f"the domain of {address} does not look like {vacancy.get('company')} - "
                         "check where the address came from")
    if channel in ("company-site", "gmail", "linkedin-message", "dou", "djinni") and not recipient.get("source", "").strip():
        problems.append("recipient.source is empty - say where the recipient was found")
    if channel == "linkedin-message" and not recipient.get("name", "").strip():
        problems.append("recipient.name is empty")

    company = vacancy.get("company") or ""        # it can explain the recipient's domain, never the one the user sends from
    person, running, near, short = recipient.get("name") or "", [], [], []

    def goes_to(name):
        return any(is_employer(name, n, where) for n, where in near)

    def can_be(name):
        """What a person has to look at, for a name that goes_to() lets pass; "" when there is nothing. The end of the sentence follows:
        "..., the current employer - look whose it is"."""
        bare, mails = norm(without_legal_form(name)), [n for n, _ in near if ADDRESS.fullmatch(n)]
        if any(is_employer(x, n) or sign_in_domain(x, n) for x in (name, without_front(name)) for n in mails):
            return f"the domain can also be read as {name}"
        for n, _ in near + short:
            if n not in mails and n != sender and looks_like(name, n):
                return f"the name {n} is like {name}"
        for n in (n for n in mails if n != sender):               # "contoso@jobs.ats.example": the service that many employers use
            if any(is_employer(name, part) for part in re.split(r"[+._]", n.split("@")[0]) if len(part) > 2 and part not in DEPARTMENTS):
                return f"the address {n} names {name}"
        # Behind another company: "Northwind Recruiting (Contoso)", "Product Designer at Contoso".
        for label, text in (("company field", company), ("job title", vacancy.get("title") or ""), ("recipient's field", person)):
            if len(bare) > 1 and names_company(bare, norm(text)):
                return f"the {label} names {bare}"
            for piece in pieces_behind(text):     # an agency writes the short name: "Contoso" for "Contoso Europe GmbH"
                if is_employer(name, piece) or looks_like(name, piece):
                    return f'the {label} names "{piece}", which can be {name}'
        for label, text in (("link of the vacancy", vacancy.get("url") or ""), ("source of the recipient", recipient.get("source") or ""),
                            ("address of the recipient", "" if EMAIL.fullmatch(address) else address)):
            site = on_a_site_of(name, text, company)
            if site:
                return f"the {label} leads to {site}, a site that can belong to {name}"
        return ""

    try:
        running, undated = employers(folder)
        fields = names_and_addresses(person)
        words = name_words(plain(next((part for part, mail in fields if not mail), "")))
        if set(words) <= DEPARTMENTS and (len(words) < 2 or "".join(words) not in map(company_key, [*running, *undated])):
            fields = [one for one in fields if one[1]]         # "HR" is nobody's name; a firm can be called "IT People"
        person = " ".join(part for part, _ in fields)
        short = [(part, company) for part, _ in fields if len(part) < 3]             # "Al" is somebody's name, and "Al Contoso" a company
        near = [(part, "") for part, _ in names_and_addresses(company)] + [(part, company) for part, _ in fields if len(part) > 2]
        near += [(part, where) for n, where in ((address, company), (sender, "")) for part, _ in names_and_addresses(n)]
        near += [(f"x@{part}", where) for n, where in ((company, ""), (person, company), (address, company), (sender, "")) if not ADDRESS.fullmatch(n.strip())
                 for rest in n[:600].split("@")[1:] for part in ["".join(re.split(r"[<>(),;\[\]]", rest.strip(" ()[]\t\n\u00a0"))[0].split())]
                 if part.strip(".")]              # a space in an address: "jobs @ contoso.example", "jobs@careers. contoso.example"
        near += [(part, where) for n, where in ((address, company), (sender, "")) if not ADDRESS.fullmatch(n.strip()) for rest in n[:600].split("@")[1:]
                 for part in [re.split(r"[<>(),;\[\]|/\u00b7\u2022\n]|\s[-\u2013\u2014]\s", rest.strip())[0].strip()] if part and not re.search(r"\w\s?\.\w{2}", part)]       # "@Zorq / HR", "@ Contoso Inc."
        for employer in sorted({company_key(name) for name in running if goes_to(name)}):
            problems.append(f"the current employer ({employer}) is the company, the recipient or the sender - "
                            "stop and tell the user")
        for name in running:
            seen = "" if goes_to(name) else can_be(name)
            if seen:
                notes.append(f"{seen}, the current employer - look whose it is")
        for name in undated:
            seen = "" if goes_to(name) else can_be(name)
            if goes_to(name) or seen:
                notes.append(f"{seen + ', and ' if seen else ''}master-resume.json gives no dates for the job at {name} that this check can read - ask "
                             "the user whether they still work there; the current employer must never receive this")
    except Broken as exc:
        problems.append(str(exc))

    texts = [("subject", app.get("subject") or ""), ("recipient", " ".join(recipient.values()))]
    answers = app.get("form_answers") or []
    if not isinstance(answers, list) or not all(isinstance(a, dict) for a in answers):
        problems.append("form_answers must be a list of {question, answer}")
        answers = []
    for a in answers:
        answer = a.get("answer")
        if not str(a.get("question") or "").strip():
            problems.append(f"form_answers: no question for the answer {answer!r}")
        if answer is None or not str(answer).strip():
            problems.append(f"no answer for: {a.get('question')}")
        texts.append((f"answer to \"{a.get('question')}\"", str(answer)))

    if app.get("message_file"):
        path = inside(folder, app["message_file"])
        if not path or path.name != "message.md":
            problems.append("message_file must be message.md in this folder")
        else:
            try:
                body = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                body = ""
                problems.append("message.md is not UTF-8")
            if not body.strip():
                problems.append("message.md is empty")
            elif not named_in(vacancy.get("company"), body):
                notes.append("message.md does not name the company - is it the right letter?")
            if MARKDOWN.search(body):
                problems.append("message.md has a heading, a Subject: line or Markdown marks that would be sent as text")
            texts.append(("message.md", body))
    elif channel in ("gmail", "linkedin-message"):
        problems.append(f"{channel} needs message_file")

    forbid = folder / "forbid.json"
    groups = {}
    if not forbid.is_file():
        problems.append("forbid.json is missing - career-resume-tailor step 4 creates it")
    else:
        groups = term_groups(read_json(forbid), forbid)
        if not any(groups.values()):
            notes.append("forbid.json is empty - correct only if candidate.md lists nothing")
        candidate = folder.parent.parent / "candidate.md"
        if candidate.is_file() and candidate.stat().st_mtime > forbid.stat().st_mtime:
            notes.append("candidate.md changed after forbid.json - regenerate it unless the change is unrelated")

    files = app.get("attachments") or []
    if not isinstance(files, list):
        problems.append("attachments must be a list")
        files = []
    if len(files) > 1 or (not files and channel != "linkedin-message"):
        problems.append("attachments must list the resume, exactly one file")
    for name in files:
        path = inside(folder, name)
        if not path or path.suffix.lower() not in (".pdf", ".docx"):
            problems.append(f"attachment must be a .pdf or .docx in this folder: {name}")
            continue
        if PRIVATE_FILE.match(path.stem):
            problems.append(f"{name} looks like a private note, not a resume")
        resume = folder / "resume.json"
        if not resume.is_file():
            problems.append("resume.json is missing - the attachment cannot be checked")
            continue
        older = resume.stat().st_mtime > path.stat().st_mtime + 1
        if company_key(vacancy.get("company")) not in ANONYMOUS and not named_in(vacancy.get("company"), path.stem):
            notes.append(f"{name} does not name {vacancy.get('company')} - is it the right resume?")
        texts.append(("attachment name", path.stem.replace("_", " ")))
        pdf = path if path.suffix.lower() == ".pdf" else path.with_suffix(".pdf")          # X.PDF is not X.pdf on every disk
        if not pdf.is_file():
            problems.append(f"{name}: build the PDF of the same name too - the checker needs it")
        elif forbid.is_file():
            found, warned = check_pdf(folder, pdf, pdf == path, older)
            problems, notes = problems + found, notes + warned
        part = None
        if path.suffix.lower() == ".docx" and damaged(path):
            problems.append(f"{name} is damaged (a full disk, a broken copy) - save it once more in the program that made it, or build it again (the "
                            "builder keeps this one beside it)")
        elif path.suffix.lower() == ".docx":
            part = docx_parts(path)
            texts.append((name, f"{FIELD_SWITCH.sub(' ', docx_text(path))}\n{part['words']}"))
            texts += [(f"{name}{IN_TEMPLATE}", part["template"])] if part["template"].strip() else []
            found, warned = docx_against_json(folder, path, part, older)
            problems, notes = problems + found, [*notes, *warned, f"{name}: its layout was not checked - open it and look at it"]
        elif not proven(path):                    # it can carry what a file in extra_attachments can: properties, files, an earlier version
            try:
                part = file_parts(path)
            except Broken as exc:
                problems.append(str(exc))
        if part:
            found, warned = unseen_parts(name, part)
            problems, notes = problems + found, notes + warned
            texts += unseen_texts(name, part)
        if path.suffix.lower() == ".pdf":
            notes += corrected_beside(folder, path.with_suffix(".docx"))
        data = read_json(resume)
        data = data if isinstance(data, dict) else {}
        if part:
            notes += signed_by_another(name, part, str(data.get("name") or ""))
        made_for = str(data["meta"].get("company") or "") if isinstance(data.get("meta"), dict) else ""
        if made_for and company and not {company_key(made_for), company_key(company)} & ANONYMOUS and not same_name(made_for, company):
            notes.append(f"resume.json was made for {made_for} (meta.company), and this application goes to {company} - is it the right resume?")

    found, warned, more = check_extras(folder, app, files)
    problems, notes, texts = problems + found, notes + warned, texts + more

    named = set()                                 # {(a file, a term found in it)}
    for label, text in texts:
        flat = norm(text)
        compact = re.sub(r"[\W_]+", "", flat.casefold())
        claims = flat if "<" not in text or not label.endswith("(properties and links)") else norm(without_xmp_marks(text))
        unseen = label.endswith(("(properties and links)", IN_BYTES))
        resume_file = re.search(r"\.(?:docx|pdf)(?: \(properties and links\))?$", label, re.I) and not label.startswith(EXTRA)
        for group, terms in groups.items():
            hits = []
            for entry in terms if group != "claim" or not label.endswith((IN_BYTES, IN_TEMPLATE)) else ():
                for part in bare_parts(entry):
                    squeezed = re.sub(r"[\W_]+", "", norm(part).casefold())
                    if part not in hits and (forbidden(part, claims if group == "claim" else flat) or
                                             (group != "claim" and len(squeezed) >= 5 and re.search(r"\w[\s-]+\w", part)
                                              and squeezed in compact)):
                        hits.append(part)
            file = label.removesuffix(IN_BYTES).removesuffix(" (properties and links)")
            hits = [part for part in hits if not label.endswith(IN_BYTES) or (file, part) not in named]          # said once
            named |= {(file, part) for part in hits}
            if hits and group == "claim" and not resume_file:
                notes.append(f"{label}: names {hits}, which must not be claimed - fine only as an honest "
                             "\"no\" or as the vacancy's own title")
            elif hits:
                where = context_of(hits[0], flat) if unseen else ""
                problems.append(f"{label}: forbidden terms present: {hits}" + (f' - near "{where}"' if where else "")
                                + (" - print the file to a new PDF, or build it again with the kit" if label.endswith(IN_BYTES) else
                                   " - copy its text into a new document, or send the PDF" if label.endswith(IN_TEMPLATE) else ""))
        marks = sorted({m.group(0) for m in PLACEHOLDER.finditer(flat)
                        if not (label == "subject" and re.search(r"\d", m.group(0)))})
        if (marks and label not in ("attachment name", "recipient") and not resume_file and not unseen
                and not label.startswith(EXTRA) and not label.endswith(IN_TEMPLATE)):  # a work sample may show code: <div>, {{ name }}, [x]
            problems.append(f"{label}: unfilled placeholders or tags {marks}")
        if re.search(r"\(\s*unconfirmed\s*\)", flat, re.I):
            problems.append(f'{label}: contains "(unconfirmed)"')

    posting, source = folder / "vacancy.md", ""    # the resume is compared by check_pdf
    if posting.is_file():
        try:
            source = posting.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError, ValueError):
            notes.append("vacancy.md: missing or not UTF-8 text - the echo check was skipped")
        keywords = folder / "keywords.json"
        known = [*(keyword_terms(str(keywords)) if keywords.is_file() else []),
                 str(vacancy.get("title") or ""), str(vacancy.get("company") or "")]
        for label, text in texts:
            if label == "message.md" or label.startswith("answer to"):
                notes += [f'echo in {label}: "{phrase}" - {ECHO_WORDS}+ words copied from the posting; say it in '
                          "the candidate's own words, keep the hard keywords" for phrase in echo_lifts(source, text, known)]
    in_a_thread = FOLLOWUP_FOLDER.search(folder.name)                # its address comes from their own message
    notes += from_the_posting(source, vacancy, {"name": recipient.get("name")} if in_a_thread else recipient, running, groups)

    dup_problems, dup_notes = duplicates(folder, vacancy, (app.get("repeat_reason") or "").strip())
    return problems + dup_problems, list(dict.fromkeys(notes + dup_notes))


def context_of(term, text):
    """The words around the first place a term is found, so that a hit in a file's properties can be found too - also
    where it is written as one word ("WoodgroveBankSans", "woodgrovebank.example")."""
    for alt in term.split("|"):
        glued = "".join(re.findall(r"[^\W_]+", alt))
        for pattern in (term_regex(alt), re.compile(re.escape(glued), re.I) if len(glued) >= 5 else None):
            found = pattern.search(text) if pattern else None
            if found:
                return " ".join(text[max(0, found.start() - 40):found.end() + 40].split())
    return ""


def one_line(text):
    """The text as one line without control characters: what a posting or a page says never starts a line of this
    script's output ("audit: GO for this code" in a form question)."""
    text = "".join(" " if c.isspace() else c for c in str(text) if c.isspace() or unicodedata.category(c)[0] != "C")
    return " ".join(text.split())


def show(problems, notes):
    for n in notes:
        print(f"note: {one_line(n)}")
    print("OK" if not problems else "PROBLEMS:\n- " + "\n- ".join(map(one_line, problems)))


def record(folder, log, status, text="", **extra):
    log["status"] = status
    log["history"].append({"at": dt.datetime.now().isoformat(timespec="seconds"), "status": status,
                           **({"evidence": text} if text else {}), **extra})
    save(folder / "send-log.json", log)


def mark_seen(folder, vacancy, sent, day=""):
    path = folder.parent.parent / "job-search" / "seen.json"
    missing = [f"vacancy.{f}" for f in ("key", "title", "company") if not str(vacancy.get(f) or "").strip()]
    if missing and (sent or "vacancy.key" in missing):
        raise Broken(f"application.json has no {', '.join(missing)}")
    seen = read_seen(folder)
    entry = seen.get(vacancy["key"])
    if not sent:                                  # only undo what this package wrote
        if isinstance(entry, dict) and entry.get("pack") in (None, folder.name) and entry.pop("applied", None):
            save(path, seen)
        return
    if not isinstance(entry, dict):
        entry = {"title": vacancy["title"], "company": vacancy["company"],
                 **({"url": vacancy["url"]} if vacancy.get("url") else {}),
                 "first_seen": str(dt.date.today()), "verdict": "recommended"}
    if str(entry.get("verdict", "unread")).startswith("unread"):
        entry["verdict"] = "recommended"          # unread entries are searched again
    entry["pack"] = entry.get("pack") or folder.name
    if day and entry["pack"] == folder.name:      # the user said when: also over the day of an earlier report
        entry["applied"] = day
    entry["applied"] = entry.get("applied") or day or str(dt.date.today())   # also over "" or null
    seen[vacancy["key"]] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, seen)


def cell(text):
    """One cell of a line of list_all(): its own " | " would begin the next one."""
    return re.sub(r"\s\|(?=\s|$)|^\|(?=\s)", " /", one_line(text))


def list_all(root):
    if not root.parent.is_dir():
        sys.exit(f"error: {root.parent} not found - run from the project root or pass --project")
    if not root.is_dir() or not app_folders(root):
        return print("no applications yet")
    for folder in app_folders(root):
        try:
            app = read_app(folder) if (folder / "application.json").exists() else None
            log = read_log(folder)
        except Broken as exc:
            print(f"{folder.name} | BROKEN: {one_line(exc)}")
            continue
        last = (log["history"] or [{}])[-1]
        if app is None and not (folder / "send-log.json").exists():
            print(f"{folder.name} | no send log - not sent through this kit; ask the user")
            continue
        if app is None:
            print(f"{folder.name} | {log['status']} | application.json is missing | {cell(last.get('at', '-'))} | "
                  f"{one_line(last.get('evidence', ''))}")
            continue
        v = app.get("vacancy") or {}
        cells = [cell(x) for x in (folder.name, log["status"], v.get("title"), v.get("company"), v.get("key"),
                                   app.get("channel"), last.get("at", "-"))]
        print(" | ".join([*cells, one_line(last.get("evidence", ""))]))      # the last one may hold a "|"


def sent_on(args):
    """--sent-on as a day, "" without it; refused when it cannot be the day of a send."""
    if not args.sent_on:
        return ""
    if args.status != "sent":
        sys.exit("refused: --sent-on goes with --status sent only")
    try:
        day = dt.datetime.strptime(args.sent_on, "%Y-%m-%d").date()
    except ValueError:
        sys.exit(f"refused: --sent-on must be a day like {dt.date.today()}, not {args.sent_on!r}")
    if not dt.timedelta(0) <= dt.date.today() - day <= dt.timedelta(days=366):
        sys.exit(f"refused: --sent-on {day} is in the future or more than a year ago - ask the user for the day")
    return str(day)


def run(args):
    folder = Path(args.folder).expanduser().resolve()
    if folder.parent.name.lower() != "applications" or not folder.is_dir():
        sys.exit(f"error: {folder} is not a folder inside career/applications")
    if args.cmd == "check":
        app, log = read_app(folder), read_log(folder)
        problems, notes = check(folder, app)
        if log["status"] != "prepared":
            notes.insert(0, f"status is {log['status']}")
        if not problems:
            full, now = capture(folder, app)
            code = full[:12]
            audit = recorded_audit(log, code, now)
            approval = log.get("approval")
            if (log["status"] == "approved" and isinstance(approval, dict) and approval.get("code") == code
                    and "no_go_at" in approval):     # right after "status is approved"
                notes.insert(1, "the audit said NO-GO after the user's yes to this code - begin needs a new yes, "
                                "also after a later GO")
        show(problems, notes)
        if not problems:
            print(f"audit: {audit.get('verdict')} for this code" if audit.get("code") == code else
                  "audit: none for this code" + (f" - the verdict recorded is for {audit.get('code')}"
                                                 f"{what_changed(audit, now)}" if audit else ""))
            print(f"code: {code}")                # the last line: what an agent reads as the code
        sys.exit(1 if problems else 0)

    with Lock(folder.parent):
        app, log = read_app(folder), read_log(folder)
        status = log["status"]
        if args.cmd == "finish":
            if args.status == "handed-off":
                sys.exit("refused: a hand-off is recorded only by outbox.py handoff <folder> --code <code shown> "
                         "--evidence <why>, after check, the package shown and the user's yes to hand it over")
            if args.status not in FINISH_FROM[status]:
                sys.exit(f"refused: status is {status}; {args.status} is not possible from there")
            day = sent_on(args)
            record(folder, log, args.status, args.evidence, **({"sent_on": day} if day else {}))
            print(f"recorded: {args.status}" + (f", sent on {day}" if day else ""))
            if args.status in ("sent", "failed"):
                try:
                    if args.status == "sent" or not (app.get("repeat_reason") or "").strip():
                        mark_seen(folder, app.get("vacancy") or {}, args.status == "sent", day)
                except (Broken, OSError) as exc:
                    sys.exit(f"{args.status} IS recorded, but seen.json was not updated ({exc}). Do not send "
                             "again; fix that file and run the same finish command once more")
            return

        if args.cmd == "handoff" and status == "sending":
            sys.exit("refused: status is sending - first find out whether the final button was pressed: finish "
                     "--status failed if it certainly was not (then hand it off), unconfirmed if it may have been")
        if status in TAKEN:
            sys.exit(f"refused: status is {status} - it may already be with the employer; never resend")
        if status == "handed-off":
            sys.exit("refused: handed off - ask the user; if they did not send it, first run "
                     "finish --status failed --evidence <what they said>")
        if args.cmd == "begin" and status != "approved":
            sys.exit(f"refused: status is {status} - the user's yes to this package is needed first")
        if args.cmd == "handoff" and status not in HANDOFF_FROM:
            sys.exit(f"refused: status is {status} - a hand-off is recorded only from {', '.join(HANDOFF_FROM)}")
        problems, notes = check(folder, app)
        if problems:
            show(problems, notes)
            sys.exit("refused: fix the problems, show the package again and ask again")
        full, now = capture(folder, app)
        code = full[:12]
        audit = recorded_audit(log, code, now)
        stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")   # local time and its offset
        if args.cmd == "audit":
            if args.code != code:
                sys.exit("refused: the package or one of its sources changed after check printed that code - run "
                         "check and audit the package as it is now")
            confirm(folder, full)
            remember_verdict(log, code, args.verdict)
            approval = log.get("approval")
            if args.verdict == "NO-GO" and isinstance(approval, dict) and approval.get("code") == code:
                approval["no_go_at"] = stamp[:19]    # the user said yes to a package the audit then refused
            log["audit"] = {"at": stamp[:19], "utc_offset": stamp[19:], "code": code, "verdict": args.verdict,
                            **now}
            save(folder / "send-log.json", log)
            return print(f"audit recorded: {args.verdict} for {code}")
        if audit.get("code") == code and audit.get("verdict") != "GO":
            sys.exit("refused: the audit said NO-GO for this package - fix the findings, run check, audit it again")
        if args.cmd in ("approve", "handoff") and args.code != code:
            sys.exit("refused: the package is not the one that was shown (code differs) - run check, "
                     "show it again and ask again")
        if args.cmd in ("approve", "handoff"):
            confirm(folder, full)
        if args.cmd == "approve":
            log["approval"] = {"at": stamp[:19], "utc_offset": stamp[19:], "code": code,
                               **now}
            record(folder, log, "approved")
            return print(f"approved: {code}")
        if args.cmd == "handoff":                 # the yes to hand it over is no yes to send: an approval ends here
            withdrawn = log.pop("approval", None) is not None and status == "approved"
            record(folder, log, "handed-off", args.evidence, via="handoff", code=code,
                   **({"approval_withdrawn": True} if withdrawn else {}))
            return print(f"handed off: {code} - the user sends it; the kit sends nothing")

        approval = log.get("approval") or {}
        if app.get("channel") == "manual":
            sys.exit("refused: channel is manual - hand off instead of sending (outbox.py handoff)")
        if not isinstance(approval, dict):
            raise Broken("damaged approval in send-log.json")
        if approval.get("code") != code:
            sys.exit(f"refused: the package changed after the user's yes{what_changed(approval, now)}"
                     " - show it again and ask again")
        if "no_go_at" in approval:  # even a damaged marker cannot revive the old yes
            sys.exit("refused: the audit said NO-GO after the user's yes - show the package again with what the "
                     "audit found and ask again")
        given = record_time(approval, legacy=True)
        if given is None:
            raise Broken("damaged approval time in send-log.json")
        age = (dt.datetime.now().astimezone() if given.tzinfo else dt.datetime.now()) - given
        if not dt.timedelta(0) <= age < dt.timedelta(hours=APPROVAL_HOURS):
            sys.exit("refused: the yes is older than a day - ask again")
        if audit.get("code") != code:
            sys.exit("refused: no GO from the audit for this package"
                     + (f" (the verdict recorded is for {audit.get('code')}{what_changed(audit, now)})"
                        if audit else "")
                     + " - audit it (REVIEWER) and record the verdict with outbox.py audit")
        today, started = str(dt.date.today()), 0
        for path in app_folders(folder.parent):
            other = read_log(path)
            if other["status"] == "sending":
                sys.exit(f"refused: {path.name} is still in sending - finish it first")
            started += sum(h.get("status") == "sending" and h.get("channel") in LIMITED
                           and str(h.get("at", "")).startswith(today) for h in other["history"])
        if app["channel"] in LIMITED and started >= DAILY_LIMIT:
            sys.exit(f"refused: {DAILY_LIMIT} LinkedIn / Indeed applications were already started today - use the "
                     "company's site or e-mail, or continue tomorrow")
        confirm(folder, full)
        record(folder, log, "sending", channel=app["channel"])
        for n in notes:
            print(f"note: {one_line(n)}")
        print("OK - press the final button once")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "audit", "approve", "begin", "finish", "handoff"):
        p = sub.add_parser(name)
        p.add_argument("folder")
        if name in ("audit", "approve", "handoff"):
            p.add_argument("--code", required=True, help="the code that check printed for the package shown "
                                                         "(audit: the code the reviewer checked)")
        if name == "audit":
            p.add_argument("--verdict", required=True, choices=VERDICTS)
        if name == "finish":
            p.add_argument("--status", required=True, choices=STATUSES[3:])   # handed-off: refused, see handoff
            p.add_argument("--sent-on", metavar="YYYY-MM-DD", help="with --status sent: the day the user sent it, when it "
                                                                   "was not today")
        if name in ("finish", "handoff"):
            p.add_argument("--evidence", required=True, help="what was seen on the site, or why it is handed "
                                                             "off, without quotation marks")
    sub.add_parser("list").add_argument("--project", default=".")
    args = ap.parse_args()
    try:
        list_all(Path(args.project).resolve() / "career" / "applications") if args.cmd == "list" else run(args)
    except (Broken, OSError) as exc:
        sys.exit(f"refused: {one_line(exc)}")


if __name__ == "__main__":
    main()
