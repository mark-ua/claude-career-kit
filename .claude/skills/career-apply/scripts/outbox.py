#!/usr/bin/env python3
"""Guard and log for outgoing job applications. It never sends anything itself.

Usage (from the project root, with the kit's venv interpreter):
    python outbox.py check   FOLDER                   prints the problems, notes and package code
    python outbox.py audit   FOLDER --code CODE --verdict GO|NO-GO   the reviewer's verdict on that code
    python outbox.py approve FOLDER --code CODE       after the user said yes to exactly that package
    python outbox.py begin   FOLDER                   right before the final button; refuses if unsafe
    python outbox.py finish  FOLDER --status sent|failed|unconfirmed --evidence TEXT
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
Status, approval, the audit's verdict and history are kept in send-log.json, which only this
script writes. Its "schema" is 1 or absent; a log with a newer or any other schema is refused,
never rewritten. Fields added later to schema 1 ("audit", "package" and "sources" in "approval",
"via", "code" and "approval_withdrawn" in a hand-off's history entry) are only added: an older kit
reads such a log. "no_go_codes" keeps every NO-GO until an audit of the same code says GO, also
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
import datetime as dt
import errno
import hashlib
import html
import io
import json
import os
import re
import stat
import subprocess
import sys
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
    from check_resume import (ECHO_WORDS, LEGAL, LEGAL_AFTER, LEGAL_WORDS, bare_parts, echo_lifts, forbidden,
                              keyword_terms, norm, rejoined, term_groups, term_regex)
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
EMAIL = re.compile(r"(?<![A-Za-z0-9_.+-])[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")   # one start per run
FOLLOWUP_FOLDER = re.compile(r"_follow[-_]?up\d*$", re.I)       # a message on top of an application (tracker.py: the same)
MESSAGE_CHANNELS = ("gmail", "linkedin-message", "manual")      # a thread that takes a file besides the resume
EXTRA = "extra attachment "                                     # the label of such a file in the checks below
# Where a file came from on this computer, as it can stay in the file's properties or links: a file: link or a network
# share (smb://, afp://, \\server\share), a home folder (/Users/jane, /home/jane, C:\Users\jane, /mnt/c/Users/jane, ~/),
# a disk (/Volumes/Work, /media/jane, /run/media/jane) or a Windows drive (D:\Clients\..., C:/Projects/...). A path counts
# only at the start of a word or after "." (../Users/jane), so a web address (example.com/home/jobs) is none.
LOCAL_PATH = re.compile(r"(?<![\w.+-])(?i:file|smb|afp|nfs|cifs):/+[^\s\"'<>]*"
                        r"|(?<![^\s\"'(<>\[=,;.])(?:(?:/mnt/[a-z]|/run|[A-Za-z]:)?[\\/](?i:users|home|documents and settings"
                        r"|volumes|media)[\\/][^\\/\s\"'<>]+|[A-Za-z]:[\\/][^\s\"'<>]+|~[\\/][^\s\"'<>]+"
                        r"|\\\\[^\\\s\"'<>]+\\[^\s\"'<>]*)")
EMAIL_SEEN = re.compile(r"(?<![A-Za-z0-9_.+-])[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
                        r"(?![A-Za-z0-9-])")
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
               r"|OriginalDocumentID|documentID|instanceID|DocumentAncestors|format|ColorMode|ICCProfile|Make|Model"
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
DOTTED = re.compile(r"(?<!\w)\w(?:\.\w)+\.?(?!\w)")                    # S.A., B.V., L.L.C. are SA, BV, LLC
ANONYMOUS = {"", "confidential", "anonymous", "stealth", "stealthstartup", "undisclosed"}
FILLER = {"company", "employer", "client", "mode", "startup"}   # "Confidential Company", "Stealth Mode": still hidden
PRESENT = re.compile(r"present|présent|current|now\b|today|\bdate\b|ongoing|heute|aujourd|actual|настоящ|наст\."
                     r"|сейчас|тепер|нині|сьогодн|[-–—+]\s*$", re.I)
SINCE = re.compile(r"\s*(?:since|from|seit|depuis|desde|з|із|від|с|от)\s", re.I)
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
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
        try:
            marker = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            sys.exit(self.taken())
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
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def title_key(text):
    return " ".join(re.sub(r"[^\w#+]+", " ", re.sub(r"\([^)]*\)", " ", plain(text))).split())


def company_key(name):
    text = DOTTED.sub(lambda m: m.group(0).replace(".", ""), LEGAL_WORDS.sub(" ", plain(name)))
    words = re.sub(r"[\W_]+", " ", text).split()
    hidden = [w for w in words if w in ANONYMOUS]
    if hidden and set(words) <= ANONYMOUS | FILLER | NOT_A_NAME:
        return hidden[0]                          # a hidden employer, whatever words go with it
    kept = [w for w in words if w not in NOT_A_NAME]
    while len(kept) > 1 and kept[-1] in AFTER_NAME:   # "Fabrikam GmbH & Co. KG", "Contoso Pty Ltd"
        kept.pop()
    return "".join(kept) or "".join(words)


def alike(a, b):
    """The same company, or one name starts with the other ("Northwind", "Northwind Europe")."""
    if a in ANONYMOUS or b in ANONYMOUS:
        return False
    return a == b or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)))


def company_keys(name):
    """The name without legal words and "the", and the name with all its words: a board slug glues them
    ("Northwind Ltd" and "northwindltd", "The Northwind" and "thenorthwind")."""
    words = re.sub(r"[\W_]+", " ", plain(name)).split()
    return {company_key(name), "".join(words)}


def same_name(a, b):
    """alike() for two company names as written."""
    if company_key(a) in ANONYMOUS or company_key(b) in ANONYMOUS:
        return False
    return any(alike(x, y) for x in company_keys(a) for y in company_keys(b))


def split_url(vacancy):
    try:
        return urlsplit(str(vacancy.get("url") or "").strip())
    except ValueError:                            # not a usable link
        return urlsplit("")


def job_ids(vacancy):
    """Identities of one job: the board's own ID from the link or key."""
    ids = set()
    key = plain(vacancy.get("key")).strip()
    if key and ":~" not in key:
        ids.add(key)
    parts = split_url(vacancy)
    host, query = parts.netloc.lower(), dict(parse_qsl(parts.query))
    if re.search(r"(^|\.)linkedin\.com$", host):
        m = re.search(r"/jobs/view/(?:[^/]*?-)?(\d{6,})/?$", parts.path)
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


def duplicates(folder, vacancy, repeat):
    problems, notes = [], []
    hard = notes if repeat else problems
    for path in app_folders(folder.parent):
        if path == folder:
            continue
        if not (path / "application.json").exists() and not (path / "send-log.json").exists():
            mine, slug = company_key(vacancy.get("company")), company_key(path.name)
            if mine not in ANONYMOUS and len(mine) >= 3 and mine in slug:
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
        return False
    rest = text[years[0].end():].strip(" .,")
    month = re.fullmatch(r"-(?:0[1-9]|1[0-2])", rest)                     # "2021-03", "2011-12": a month, no end
    end = None if month else re.search(r"([./'’]?)(?<!\d)(\d{2})$", rest)   # "2019 - 05/21", "2017-21", "2017–21"
    ended = bool(end) and (bool(end.group(1)) or end.group(2) >= years[0].group()[2:])
    if ended:                                     # a two-digit end year: running while it has not passed
        digits = re.search(r"(?<!\d)(\d{2})[\s.,]*$", text)
        return end_not_passed(text, int(years[0].group()[:2] + end.group(2)), digits.span(1), today)
    return bool(SINCE.match(text)) or bool(rest)


def current_employers(folder):
    """(key, first word of the name) of each employer whose job is still running."""
    master = read_json(folder.parent.parent / "master-resume.json")
    jobs = master.get("experience", []) if isinstance(master, dict) else []
    names = {part for j in jobs if isinstance(j, dict) and still_running(str(j.get("dates") or ""))
             for part in re.split(r"[/|]", re.sub(r"\([^)]*\)", " ", str(j.get("company", ""))))}
    return {(company_key(n), next((w for w in re.sub(r"[\W_]+", " ", plain(n)).split() if w not in NOT_A_NAME), ""))
            for n in names if company_key(n) not in ANONYMOUS}


def is_employer(employer, text, first=""):
    """A company name, or an address on the company's domain, that belongs to the employer. `first` is the first
    word of its name, often the whole domain: coho.example for "Coho Winery". The top-level domain is never
    compared: .it, .dev, .cloud, .global belong to no employer."""
    if "@" in text:
        labels = [re.sub(r"[\W_]+", "", x) for x in plain(text).rsplit("@", 1)[1].split(".")]
        labels = labels[:-1] or labels            # without the top-level domain, when there is one
        if len(first) >= 3 and first in labels:
            return True
        return any(x == employer or (min(len(x), len(employer)) >= 5 and (x.startswith(employer) or employer.startswith(x)))
                   for x in labels)               # fabrikamsystems.example, and fabrikam.example too
    words = re.sub(r"[\W_]+", " ", plain(text)).split()
    return bool(words) and (alike(employer, company_key(text)) or words[0] == employer)


def docx_text(path, fields=True):
    """The words of a DOCX: the body, headers, footers, footnotes, endnotes and comments, deleted
    revisions included (they stay in the file). fields=False leaves out field codes (HYPERLINK ..., INCLUDEPICTURE ...)."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = [z.read(n).decode("utf-8") for n in z.namelist()
                   if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml", n)]
    except Exception as exc:                      # a damaged or encrypted zip raises many kinds of errors
        raise Broken(f"{path.name} cannot be read as DOCX: {exc}") from exc
    return ooxml_text("\n".join(xml), fields)


def ooxml_text(xml, fields=True, spaced=False):
    """The text of WordprocessingML: runs joined as Word shows them, a line per paragraph. spaced: every tag is a
    space (chart and diagram parts, where each value stands alone)."""
    if not fields:
        xml = re.sub(r"<w:instrText\b[^>]*>.*?</w:instrText>", " ", xml, flags=re.S)
    text = re.sub(r"<w:(?:br|tab)\b[^>]*>", " ", re.sub(r"</w:p>", "\n", xml))
    return html.unescape(re.sub(r"<[^>]+>", " " if spaced else "", text))


def xmp_packets(text):
    """The XMP packets in a text or in a file's bytes read as Latin-1 - a picture keeps its own, with the paths and
    the author of the program that made it - and nothing else of the bytes around them."""
    return re.findall(r"<\?xpacket begin.*?<\?xpacket end[^>]*>|<x:xmpmeta\b.*?</x:xmpmeta>", text, re.S)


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
            if "word/document.xml" not in names:
                raise Broken(f"{path.name} cannot be read as DOCX: it has no word/document.xml")
            parts = {n: z.read(n).decode("utf-8", "replace") for n in names
                     if re.fullmatch(r"docProps/[^/]+\.xml|customXml/[^/]+\.xml|word/.+\.xml|(?:.*/)?_rels/[^/]*\.rels", n)}
            pictures = [packet for n in names if n.startswith("word/media/")
                        for packet in xmp_packets(z.read(n).decode("latin-1"))]
    except Broken:
        raise
    except Exception as exc:
        raise Broken(f"{path.name} cannot be read as DOCX: {exc}") from exc
    properties, links = list(pictures), []
    for name, xml in parts.items():
        if name.endswith(".rels"):
            links += [html.unescape(target) for tag in re.findall(r"<Relationship\b[^>]*>", xml)
                      if re.search(r"TargetMode=[\"']External", tag) for target in re.findall(r"\bTarget=[\"']([^\"']*)", tag)]
        elif not name.startswith("word/"):
            properties.append(html.unescape(xml))
        else:
            found = [value for _, value in DOCX_ATTRS.findall(xml)]
            found += [value for tags, attrs in DOCX_TAGS for tag in tags.findall(xml) for _, value in attrs.findall(tag)]
            fields = re.findall(r"<w:instrText\b[^>]*>(.*?)</w:instrText>", xml, re.S)   # a field code in pieces
            found += fields
            properties += [html.unescape(value) for value in found if value.strip()]
            simple = [value for _, value in re.findall(r"\bw:instr=([\"'])(.*?)\1", xml, re.S)]
            codes = html.unescape(" ".join(simple) + " " + "".join(fields))
            links += re.findall(r'HYPERLINK\s+(?:\\\w\s+)*"([^"]+)"', codes)   # a field's link, shown as its text
            if name == "word/comments.xml":
                properties.append(ooxml_text(xml))          # read with the words too; an address in a note is checked
            elif name == "word/glossary/document.xml":
                words += "\n" + ooxml_text(xml)
            elif re.fullmatch(r"word/(?:charts/chart|diagrams/data)\d*\.xml", name):
                words += "\n" + ooxml_text(xml, spaced=True)
    seen = "\n".join(ooxml_text(re.sub(r"<w:delText\b[^>]*>.*?</w:delText>", " ", xml, flags=re.S), fields=False)
                     for name, xml in parts.items() if re.fullmatch(r"word/(?:document|header\d*|footer\d*|footnotes"
                                                                    r"|endnotes)\.xml", name))
    return {"words": words, "seen": seen, "properties": properties, "links": links, "pages": None, "raw": "",
            "embedded": [n for n in names if n.startswith("word/embeddings/") and not n.endswith("/")],
            "comments": bool(re.search(r"<w:comment\b", parts.get("word/comments.xml", ""))),
            "changes": bool(re.search(r"<w:(?:ins|del)\b", parts.get("word/document.xml", "")))}


def pdf_targets(item, out, depth=0):
    """Where a PDF action leads - a web address, or a file for /GoToR, /Launch, /SubmitForm and the like - following
    /Next, a /Win launch and a file specification."""
    item = item.get_object() if hasattr(item, "get_object") else item
    if depth > 20 or item is None:
        return
    if isinstance(item, (str, bytes)):
        out.append(item.decode("latin-1") if isinstance(item, bytes) else str(item))
    elif isinstance(item, list):
        for part in item:
            pdf_targets(part, out, depth + 1)
    elif isinstance(item, dict):
        for key in ("/URI", "/F", "/UF", "/DOS", "/Mac", "/Unix", "/Win", "/Next"):
            if item.get(key) is not None:
                pdf_targets(item[key], out, depth + 1)


def pdf_actions(triggers, out):
    """pdf_targets() of each action in an /AA dictionary (the actions on opening, closing, printing ...)."""
    triggers = triggers.get_object() if hasattr(triggers, "get_object") else triggers
    for action in (triggers.values() if isinstance(triggers, dict) else []):
        pdf_targets(action, out)


def pdf_unescape(text):
    """PDF literal-string escapes undone: \\100 is "@", \\( is "(", \\\\ is one backslash."""
    def one(match):
        code = match.group(1)
        if code[0] in "01234567":
            return chr(int(code, 8) & 0xFF)
        return {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}.get(code, code)
    return re.sub(r"\\([0-7]{1,3}|.)", one, text, flags=re.S)


def pdf_raw(data):
    """A PDF as it lies on disk, without its streams (page content, pictures, fonts) but with the XMP packets in them
    (a picture's own included), literal strings unescaped: an update appends new properties and leaves the old ones
    in the file, where a reader no longer shows them."""
    kept = []

    def drop(match):
        if "xmpmeta" in match.group(1) or "xpacket" in match.group(1):
            kept.extend(xmp_packets(match.group(1)))
        return " "
    rest = re.sub(r"(?<!end)stream\r?\n(.*?)endstream", drop, data.decode("latin-1"), flags=re.S)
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


def pdf_meta(reader):
    """(properties, links, embedded, comments, unread) of a parsed PDF: the document information, the XMP packet, the
    text and authors of comments on its pages, bookmarks, the descriptions of its pictures; where links and actions
    lead; files embedded or attached to a page; whether it carries comments; whether its structure was too large to
    read every picture description."""
    properties = [f"{str(key).lstrip('/')}: {value.get_object() if hasattr(value, 'get_object') else value}"
                  for key, value in (reader.metadata or {}).items()]
    root = reader.trailer["/Root"].get_object()
    xmp = root.get("/Metadata")
    if xmp is not None:
        properties.append(xmp.get_object().get_data().decode("utf-8", "replace"))
    links, embedded, comments = [], list(reader.attachments), False
    for page in reader.pages:
        annots = page.get("/Annots")
        annots = annots.get_object() if annots is not None else []
        for ref in annots if isinstance(annots, list) else []:
            note = ref.get_object() if hasattr(ref, "get_object") else ref
            if not isinstance(note, dict):        # a null entry
                continue
            kind = note.get("/Subtype")
            for key in ("/Contents", "/RC", "/Subj") + (() if kind in ("/Link", "/Widget") else ("/T",)):
                value = note.get(key)
                value = value.get_object() if hasattr(value, "get_object") else value
                if isinstance(value, (str, bytes)) and str(value).strip():
                    properties.append(value.decode("latin-1") if isinstance(value, bytes) else str(value))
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

    def titles(items):
        for item in items:
            if isinstance(item, list):
                titles(item)
            elif getattr(item, "title", None):
                properties.append(str(item.title))
    titles(reader.outline)
    unread = pdf_tree_texts(root.get("/StructTreeRoot"), properties)
    return properties, [unquote(link) for link in links], embedded, comments, unread   # "acme%20bank" is "acme bank"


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
        properties, links, embedded, comments, unread = pdf_meta(reader)
        data = path.read_bytes()
        for end in [m.end() for m in re.finditer(rb"%%EOF", data)][:-1][:30]:     # earlier versions
            try:
                earlier = PdfReader(io.BytesIO(data[:end]))
                old = pdf_meta(earlier) if not earlier.is_encrypted else ([], [], [], False, False)
            except Exception:                     # the first part of a linearized file is no whole PDF
                continue
            properties += old[0]
            links += old[1]
            embedded += [name for name in old[2] if name not in embedded]
        return {"words": words, "seen": words, "properties": properties, "links": links, "pages": len(reader.pages),
                "raw": pdf_raw(data), "embedded": embedded, "comments": comments, "changes": False, "unread": unread}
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
        words, properties, links, raw = part["words"], part["properties"], part["links"], part["raw"]
        if any(re.search(rf"(?:^Title: |<dc:title>){re.escape(n)} - Resume", t, re.M) for n in who for t in properties):
            problems.append(f"{name} {again}")
            continue
        if looks_like_resume(words, who):
            notes.append(f"{name} looks like a resume or holds one (your name with Experience and Education "
                         "headings) - a resume goes in attachments; if it is a work sample with an About page, the "
                         "audit checks that page against the master resume")
        shown = list(dict.fromkeys(m.group(0) for m in LOCAL_PATH.finditer(words)))
        visible = set(EMAIL_SEEN.findall(part["seen"])) | {m for link in links for m in EMAIL_SEEN.findall(link)}
        paths = list(dict.fromkeys([m.group(0) for t in properties + links for m in LOCAL_PATH.finditer(t)]
                                   + [m.group(0) for m in LOCAL_PATH.finditer(raw) if m.group(0) not in shown]))
        mails = [m for m in dict.fromkeys([m for t in properties for m in EMAIL_SEEN.findall(t)]   # not react@18.2.0
                                          + EMAIL_SEEN.findall(raw))
                 if m not in visible and not NOT_A_MAIL.search(m)]   # what the page shows, placeholders, file names
        if paths:
            problems.append(f"{name}: a local path in its properties or links {paths[:3]} - clear the document "
                            "properties, save its pictures again without their metadata, or export it again")
        if mails:
            problems.append(f"{name}: an e-mail address in its properties or comments {mails[:3]} - clear the "
                            "document properties (author, last modified by) and comments, or export it again")
        if part["embedded"]:
            problems.append(f"{name} has files embedded in it {part['embedded'][:3]} - save it again without them"
                            + (", or send it as a PDF" if part["pages"] is None else ""))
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
        texts.append((f"{EXTRA}{name} (properties and links)",       # each part on its own: no cut runs into the next
                      "\n".join([*(TOOL_STRINGS.sub(" ", part) for part in properties + [raw]), *links])))
    if app.get("channel") == "gmail" and total > 25_000_000:
        notes.append(f"the files come to {total / 1_000_000:.0f} MB - Gmail sends more than 25 MB as a Drive link, "
                     "not as attachments; send fewer or smaller files")
    return problems, notes, texts


def check_pdf(folder, pdf):
    """Run the resume checker now; an old result says nothing about this file.
    Returns (problems, warnings); warnings (long-dash dates, phrases copied from vacancy.md into
    the resume) are shown to the user and the auditor, they do not block."""
    cmd = [sys.executable, "-B", str(CHECKER), str(pdf), "--resume", str(folder / "resume.json"), "--master",
           str(folder.parent.parent / "master-resume.json"), "--forbid", str(folder / "forbid.json"), "--json"]
    if (folder / "vacancy.md").is_file():
        cmd += ["--vacancy", str(folder / "vacancy.md")]
        if keyword_terms(str(folder / "keywords.json")):   # a broken file would stop the checker
            cmd += ["--keywords", str(folder / "keywords.json")]
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        report = json.loads(run.stdout)
        return ([f"{pdf.name}: {p}" for p in report["problems"]],
                [f"{pdf.name}: {w}" if w.startswith("date") else w for w in report.get("warnings", [])])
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
            problems.append("recipient.address must be exactly one plain e-mail address")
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

    try:
        for employer, first in sorted(current_employers(folder)):
            near = [vacancy.get("company"), recipient.get("name"), address, sender]
            if any(is_employer(employer, n, first) for n in near if n):
                problems.append(f"the current employer ({employer}) is the company, the recipient or the sender - "
                                "stop and tell the user")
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
            elif company_key(vacancy.get("company")) not in company_key(body):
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
        if resume.stat().st_mtime > path.stat().st_mtime + 1:
            problems.append(f"{name} is older than resume.json - rebuild it")
        mine = company_key(vacancy.get("company"))
        if mine not in ANONYMOUS and mine not in company_key(path.stem):
            notes.append(f"{name} does not name {vacancy.get('company')} - is it the right resume?")
        texts.append(("attachment name", path.stem.replace("_", " ")))
        pdf = path.with_suffix(".pdf")
        if not pdf.is_file():
            problems.append(f"{name}: build the PDF of the same name too - the checker needs it")
        elif forbid.is_file():
            found, warned = check_pdf(folder, pdf)
            problems, notes = problems + found, notes + warned
        if path.suffix.lower() == ".docx":
            texts.append((name, docx_text(path)))
            notes.append(f"{name}: only its words were checked - open it and look at it")

    found, warned, more = check_extras(folder, app, files)
    problems, notes, texts = problems + found, notes + warned, texts + more

    for label, text in texts:
        flat = norm(text)
        compact = re.sub(r"[\W_]+", "", flat.casefold())
        resume_file = label.lower().endswith(".docx") and not label.startswith(EXTRA)
        for group, terms in groups.items():
            hits = []
            for entry in terms:
                for part in bare_parts(entry):
                    squeezed = re.sub(r"[\W_]+", "", norm(part).casefold())
                    if part not in hits and (forbidden(part, flat) or
                                             (group == "disclosure" and len(squeezed) >= 5 and re.search(r"\w[\s-]+\w", part)
                                              and squeezed in compact)):
                        hits.append(part)
            if hits and group == "claim" and not resume_file:
                notes.append(f"{label}: names {hits}, which must not be claimed - fine only as an honest "
                             "\"no\" or as the vacancy's own title")
            elif hits:
                where = context_of(hits[0], flat) if label.endswith("(properties and links)") else ""
                problems.append(f"{label}: forbidden terms present: {hits}" + (f' - near "{where}"' if where else ""))
        marks = sorted({m.group(0) for m in PLACEHOLDER.finditer(flat)
                        if not (label == "subject" and re.search(r"\d", m.group(0)))})
        if (marks and label not in ("attachment name", "recipient") and not resume_file
                and not label.startswith(EXTRA)):  # a work sample may show code: <div>, {{ name }}, [x]
            problems.append(f"{label}: unfilled placeholders or tags {marks}")
        if re.search(r"\(\s*unconfirmed\s*\)", flat, re.I):
            problems.append(f'{label}: contains "(unconfirmed)"')

    posting = folder / "vacancy.md"                # the resume is compared by check_pdf
    if posting.is_file():
        try:
            source = posting.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError, ValueError):
            source = ""
            notes.append("vacancy.md: missing or not UTF-8 text - the echo check was skipped")
        keywords = folder / "keywords.json"
        known = [*(keyword_terms(str(keywords)) if keywords.is_file() else []),
                 str(vacancy.get("title") or ""), str(vacancy.get("company") or "")]
        for label, text in texts:
            if label == "message.md" or label.startswith("answer to"):
                notes += [f'echo in {label}: "{phrase}" - {ECHO_WORDS}+ words copied from the posting; say it in '
                          "the candidate's own words, keep the hard keywords" for phrase in echo_lifts(source, text, known)]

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


def show(problems, notes):
    for n in notes:
        print(f"note: {n}")
    print("OK" if not problems else "PROBLEMS:\n- " + "\n- ".join(problems))


def record(folder, log, status, text="", **extra):
    log["status"] = status
    log["history"].append({"at": dt.datetime.now().isoformat(timespec="seconds"), "status": status,
                           **({"evidence": text} if text else {}), **extra})
    save(folder / "send-log.json", log)


def mark_seen(folder, vacancy, sent):
    path = folder.parent.parent / "job-search" / "seen.json"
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
    entry["applied"] = entry.get("applied") or str(dt.date.today())   # also over "" or null
    entry["pack"] = entry.get("pack") or folder.name
    seen[vacancy["key"]] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, seen)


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
            print(f"{folder.name} | BROKEN: {exc}")
            continue
        last = (log["history"] or [{}])[-1]
        if app is None and not (folder / "send-log.json").exists():
            print(f"{folder.name} | no send log - not sent through this kit; ask the user")
            continue
        if app is None:
            print(f"{folder.name} | {log['status']} | application.json is missing | {last.get('at', '-')} | "
                  f"{last.get('evidence', '')}")
            continue
        v = app.get("vacancy") or {}
        print(" | ".join(str(x) for x in (folder.name, log["status"], v.get("title"), v.get("company"), v.get("key"),
                                          app.get("channel"), last.get("at", "-"), last.get("evidence", ""))))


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
            record(folder, log, args.status, args.evidence)
            print(f"recorded: {args.status}")
            if args.status in ("sent", "failed"):
                try:
                    if args.status == "sent" or not (app.get("repeat_reason") or "").strip():
                        mark_seen(folder, app.get("vacancy") or {}, args.status == "sent")
                except (Broken, OSError, KeyError) as exc:
                    sys.exit(f"{args.status} IS recorded, but seen.json was not updated ({exc}). Do not send "
                             "again; fix seen.json and run the same finish command once more")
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
            print(f"note: {n}")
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
        if name in ("finish", "handoff"):
            p.add_argument("--evidence", required=True, help="what was seen on the site, or why it is handed "
                                                             "off, without quotation marks")
    sub.add_parser("list").add_argument("--project", default=".")
    args = ap.parse_args()
    try:
        list_all(Path(args.project).resolve() / "career" / "applications") if args.cmd == "list" else run(args)
    except (Broken, OSError) as exc:
        sys.exit(f"refused: {exc}")


if __name__ == "__main__":
    main()
