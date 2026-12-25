"""tracker.py: one tracker.md kept in step with the send logs and seen.json, the user's text kept.

Every test builds its own project (career/job-search/seen.json, career/applications/<folder>/
with application.json and send-log.json as outbox.py writes them) and runs the script there.
Dates are counted back from today; nothing here depends on the machine's zone or locale."""
import datetime as dt
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from _kit import SKILLS, away_from_midnight, child_env, run, script

TRACKER = script("career-apply", "tracker.py")
TEMPLATE = SKILLS / "career-apply" / "assets" / "tracker.template.md"
HEADER = "| ID | Vacancy | Fit | Status | Application | Progress | Next step | Due |"
RULE = "|---|---|---|---|---|---|---|---|"
KEY = "other:northwind-design"
FOLDER = "2026-01-15_northwind_design"
ID, VACANCY, FIT, STATUS, APPLICATION, PROGRESS, NEXT, DUE = range(8)

# Runs the script's main() with a second writer that saves tracker.md while sync is working.
MEANWHILE = r'''
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("tracker_under_test", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
real = module.synchronise
def synchronise(tracker, root, *args, **kwargs):
    result = real(tracker, root, *args, **kwargs)
    path = Path(root) / "tracker.md"
    path.write_bytes(path.read_bytes() + b"\nsaved by the user meanwhile\n")
    return result
module.synchronise = synchronise
sys.argv = [sys.argv[1], "sync"]
module.main()
'''


def day(ago):
    """The ISO date `ago` days before today (a negative number: ahead)."""
    return (dt.date.today() - dt.timedelta(days=ago)).isoformat()


def moment(hours_ago):
    return (dt.datetime.now() - dt.timedelta(hours=hours_ago)).isoformat(timespec="seconds")


def sent_history(ago, channel="gmail"):
    """The history outbox.py leaves for a package sent `ago` days back."""
    return [{"at": f"{day(ago)}T09:00:00", "status": "approved"},
            {"at": f"{day(ago)}T09:05:00", "status": "sending", "channel": channel},
            {"at": f"{day(ago)}T09:06:00", "status": "sent", "evidence": "Sent folder"}]


def cells(line):
    """The cells of a table line; an escaped pipe stays inside its cell."""
    text = line.strip()
    text = text[1:] if text.startswith("|") else text
    text = text[:-1] if text.endswith("|") and not text.endswith("\\|") else text
    return [c.strip() for c in re.split(r"(?<!\\)\|", text)]


def table(active="", found="", closed=""):
    """A tracker in the kit's format with the given row lines (each ends with a line break)."""
    return ("# Applications tracker\n\n## In progress\n\n<!-- tracker:active -->\n\n" + HEADER + "\n" + RULE + "\n" + active
            + "\n## Found, waiting for a decision\n\n<!-- tracker:found -->\n\n" + HEADER + "\n" + RULE + "\n" + found
            + "\n## Closed\n\n<!-- tracker:closed -->\n\n" + HEADER + "\n" + RULE + "\n" + closed)


def row(key=KEY, status="sent", application="-", progress="-", step="-", due="-", vacancy="Product Designer · Northwind"):
    return f"| `{key}` | {vacancy} | 80 | {status} | {application} | {progress} | {step} | {due} |\n"


def lines(result, prefix):
    return [line for line in result.stdout.splitlines() if line.startswith(prefix)]


class Project:
    """A made-up project: career/job-search/seen.json and career/applications/."""

    def __init__(self, case, applications=True):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.search = self.root / "career" / "job-search"
        self.search.mkdir(parents=True)
        self.apps = self.root / "career" / "applications"
        if applications:
            self.apps.mkdir()
        self.tracker = self.apps / "tracker.md"
        self.entries = {}

    def seen(self, key=KEY, **fields):
        """Add or replace one seen.json entry (None leaves a field out) and save the file."""
        entry = {"title": "Product Designer", "company": "Northwind", "url": "https://northwind.example/jobs/1",
                 "first_seen": day(1), "verdict": "recommended", "score": 80}
        entry.update(fields)
        self.entries[key] = {k: v for k, v in entry.items() if v is not None}
        self.save_seen()

    def save_seen(self):
        (self.search / "seen.json").write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8")

    def folder(self, name=FOLDER, key=KEY, channel="gmail", status=None, history=None, approval=None, repeat=None,
               title="Product Designer", company="Northwind", application=True):
        """An application folder as outbox.py knows it; without a status it has no send log (prepared)."""
        path = self.apps / name
        path.mkdir(exist_ok=True)
        if application:
            app = {"vacancy": {"key": key, "title": title, "company": company, "url": "https://northwind.example/jobs/1"},
                   "channel": channel, "from": "jane.roe@example.com",
                   "recipient": {"name": "", "address": "jobs@northwind.example", "source": "the posting"},
                   "subject": "Application: Product Designer - Jane Roe", "message_file": "message.md",
                   "attachments": ["Jane_Roe_Designer_Northwind.pdf"], "form_answers": []}
            if repeat:
                app["repeat_reason"] = repeat
            (path / "application.json").write_text(json.dumps(app, indent=2), encoding="utf-8")
        if status or history:
            history = history or [{"at": moment(2), "status": status}]
            log = {"status": status or history[-1]["status"], "history": history}
            if approval:
                log["approval"] = approval
            (path / "send-log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
        return path

    def sent(self, ago, channel="gmail", name=FOLDER, key=KEY, repeat=None):
        """A package that went out `ago` days back, recorded as outbox.py does (send log and seen.json)."""
        self.folder(name, key, channel, status="sent", history=sent_history(ago, channel), repeat=repeat)
        entry = self.entries.get(key)
        if entry is None:
            self.seen(key, first_seen=day(ago + 1), applied=day(ago), pack=name)
        else:
            entry.setdefault("applied", day(ago))
            entry.setdefault("pack", name)
            self.save_seen()

    def run(self, command, *args, env=None, cwd=None):
        return run(TRACKER, command, *args, cwd=cwd or self.root, env=env)

    def sync(self, *args):
        return self.run("sync", *args)

    def check(self, *args):
        return self.run("check", *args)

    def text(self):
        return self.tracker.read_bytes().decode("utf-8")

    def write(self, text):
        self.tracker.write_bytes(text.encode("utf-8"))

    def rows(self):
        """{ID as written: [cells, ...]} for every table line whose first cell is a backticked ID."""
        found = {}
        for line in self.text().splitlines():
            match = re.match(r"\s*\|?\s*`([^`]+)`\s*\|", line)
            if match:
                found.setdefault(match.group(1), []).append(cells(line))
        return found

    def cell(self, key, column):
        rows = self.rows()[key]
        if len(rows) != 1:
            raise AssertionError(f"{key}: {len(rows)} rows")
        return rows[0][column]

    def section(self, key):
        """The tracker: line above the row with this ID (active, found or closed)."""
        current = None
        for line in self.text().splitlines():
            mark = re.fullmatch(r"\s*<!--\s*tracker:(\w+)\s*-->\s*", line)
            if mark:
                current = mark.group(1)
            elif line.startswith("#"):
                current = None
            elif re.match(rf"\s*\|\s*`{re.escape(key)}`\s*\|", line):
                return current
        return "no row"

    def set_cells(self, key, **changes):
        """Edit one row by hand: status, application, progress, step, due."""
        index = {"status": STATUS, "application": APPLICATION, "progress": PROGRESS, "step": NEXT, "due": DUE}
        text = self.text().split("\n")
        for number, line in enumerate(text):
            if re.match(rf"\s*\|\s*`{re.escape(key)}`\s*\|", line):
                parts = cells(line)
                for name, value in changes.items():
                    parts[index[name]] = value
                text[number] = "| " + " | ".join(parts) + " |"
        self.write("\n".join(text))

    def snapshot(self):
        """Every file and folder of the project with its bytes."""
        return {p.relative_to(self.root).as_posix(): (p.read_bytes() if p.is_file() else None)
                for p in sorted(self.root.rglob("*"))}


class TrackerCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        away_from_midnight()

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def refused(self, result, *words):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        for word in words:
            self.assertIn(word, result.stdout + result.stderr)
        return result


class Commands(TrackerCase):
    def test_sync_creates_the_tracker_from_the_template(self):
        """sync creates tracker.md from the kit's template and leaves no temporary or lock file behind."""
        p = Project(self)
        result = self.ok(p.sync())
        self.assertIn("created: tracker.md", result.stdout)
        self.assertEqual(p.text(), TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(sorted(x.name for x in p.apps.iterdir()), ["tracker.md"])
        self.assertEqual(lines(result, "total:"), ["total: no rows"])

    def test_a_package_in_a_hidden_folder_has_its_row(self):
        """As in outbox.py list. A folder with a dot that holds no application is a program's own."""
        p = Project(self)
        p.seen()
        p.folder(".northwind", status="sending")
        (p.apps / ".sync").mkdir()
        self.ok(p.sync())
        self.assertIn(".northwind", p.cell(KEY, APPLICATION))
        self.assertNotIn(".sync", p.text())

    def test_sync_creates_the_applications_folder(self):
        """sync works in a project that has career/ but no applications folder yet."""
        p = Project(self, applications=False)
        self.ok(p.sync())
        self.assertTrue(p.tracker.is_file())

    def test_check_writes_nothing_and_says_what_sync_would_do(self):
        """check prints what sync would change, exits 1 and leaves every file as it is."""
        p = Project(self, applications=False)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        before = p.snapshot()
        result = p.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("to do by sync - created: tracker.md", result.stdout)
        self.assertIn("to do by sync - added: djinni:222 (found)", result.stdout)
        self.assertEqual(p.snapshot(), before)

    def test_check_leaves_an_out_of_date_tracker_untouched(self):
        """check changes neither tracker.md nor the send logs nor seen.json, byte for byte."""
        p = Project(self)
        self.ok(p.sync())
        p.sent(12)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        p.folder(FOLDER + "_followup", status="unconfirmed", repeat="follow-up")
        before = p.snapshot()
        result = p.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(p.snapshot(), before)

    def test_check_reports_like_sync_and_exits_0_once_in_step(self):
        """check prints the lines sync prints; after sync it has nothing to do and exits 0."""
        p = Project(self)
        p.sent(12)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        would = p.check()
        done = self.ok(p.sync())
        self.assertEqual([x.replace("to do by sync - ", "") for x in would.stdout.splitlines()], done.stdout.splitlines())
        again = self.ok(p.check())
        self.assertEqual(lines(again, "to do by sync"), [])
        self.assertEqual(lines(again, "quiet:"), lines(done, "quiet:"))

    def test_a_second_sync_changes_nothing(self):
        """With nothing new, sync reports no change and does not write the file again."""
        p = Project(self)
        p.sent(3)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        self.ok(p.sync())
        first = p.tracker.read_bytes()
        old = time.time() - 3600
        os.utime(p.tracker, (old, old))
        second = self.ok(p.sync())
        self.assertEqual(p.tracker.read_bytes(), first)
        self.assertEqual(int(p.tracker.stat().st_mtime), int(old))
        self.assertEqual([x for x in second.stdout.splitlines() if not x.startswith("total:")], [])

    def test_outside_a_project_is_an_error(self):
        """Without a career/ folder both commands stop with exit code 1 and create nothing."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for command in ("sync", "check"):
            with self.subTest(command=command):
                result = run(TRACKER, command, cwd=tmp.name)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("not found", result.stderr)
        self.assertEqual(list(Path(tmp.name).iterdir()), [])

    def test_project_option(self):
        """--project names the project root when the working directory is another folder."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        self.ok(p.run("sync", "--project", p.root, cwd=elsewhere.name))
        self.assertIn("djinni:222", p.rows())
        self.assertEqual(list(Path(elsewhere.name).iterdir()), [])

    def test_a_project_path_with_spaces_and_non_ascii_letters(self):
        """A project folder named with spaces, an apostrophe and Cyrillic letters works like any other."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "Jane Roe's кар'єра"
        (root / "career" / "job-search").mkdir(parents=True)
        (root / "career" / "job-search" / "seen.json").write_text(json.dumps(
            {"djinni:222": {"title": "Design Lead", "company": "Contoso", "first_seen": day(1), "verdict": "recommended"}}),
            encoding="utf-8")
        self.ok(run(TRACKER, "sync", "--project", root, cwd=tmp.name))
        self.assertIn("`djinni:222`", (root / "career" / "applications" / "tracker.md").read_text(encoding="utf-8"))

    def test_the_standard_library_is_enough(self):
        """sync and check need no extra packages: they run without site-packages, as without the kit's venv."""
        p = Project(self)
        p.sent(12)
        for command in ("check", "sync"):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, "-B", "-S", str(TRACKER), command], cwd=str(p.root),
                                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                                        env=child_env(), timeout=180)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn("quiet:", result.stdout)
        self.assertIn(f"`{KEY}`", p.text())

    def test_a_tracker_in_another_format_can_be_set_aside(self):
        """After the user's yes the old file becomes tracker-old.md; sync then builds a new tracker and never touches it."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso", first_seen=day(60))
        old = ("# My applications\n\n| Company | Role | Status |\n|---|---|---|\n"
               "| Contoso | Design Lead | thinking |\n").encode("utf-8")
        p.tracker.write_bytes(old)
        self.refused(p.sync(), "tracker-old.md")
        p.tracker.rename(p.apps / "tracker-old.md")
        self.ok(p.sync("--days", "90"))
        self.assertEqual((p.apps / "tracker-old.md").read_bytes(), old)
        self.assertEqual(p.cell("djinni:222", STATUS), "found")


class Rows(TrackerCase):
    def test_a_row_for_every_application_folder_with_its_send_log_status(self):
        """Each application folder gets one row in the active table, Status as its send log says."""
        p = Project(self)
        for status in ("approved", "sending", "sent", "failed", "unconfirmed", "handed-off"):
            p.folder(f"2026-01-10_{status}_co", f"other:{status}-co", status=status, title="Designer", company=f"{status} Co")
        p.folder("2026-01-10_prepared_co", "other:prepared-co", title="Designer", company="Prepared Co")
        self.ok(p.sync())
        for status in ("prepared", "approved", "sending", "sent", "failed", "unconfirmed", "handed-off"):
            with self.subTest(status=status):
                self.assertEqual(p.cell(f"other:{status}-co", STATUS), status)
                self.assertEqual(p.section(f"other:{status}-co"), "active")
                self.assertIn(f"[files](2026-01-10_{status}_co/)", p.cell(f"other:{status}-co", APPLICATION))

    def test_found_rows_for_the_vacancies_of_the_last_seven_days(self):
        """recommended and needs-checking vacancies first seen up to 7 days ago get a found row, best fit first."""
        p = Project(self)
        p.seen("dou:1", title="Recent", company="Contoso", first_seen=day(0), score=71)
        p.seen("dou:7", title="Edge", company="Fabrikam", first_seen=day(7), verdict="needs-checking", score=88.5)
        p.seen("dou:8", title="Old", company="Tailspin", first_seen=day(8))
        p.seen("dou:9", title="Excluded", company="Adatum", first_seen=day(0), verdict="excluded: location")
        p.seen("dou:10", title="Unread", company="Litware", first_seen=day(0), verdict="unread: budget")
        self.ok(p.sync())
        self.assertEqual(list(p.rows()), ["dou:7", "dou:1"])
        self.assertEqual((p.section("dou:1"), p.cell("dou:1", STATUS)), ("found", "found"))
        self.assertEqual(p.cell("dou:7", FIT), "88.5")
        self.assertEqual(p.cell("dou:1", VACANCY), "[Recent](https://northwind.example/jobs/1) · Contoso")

    def test_days_option_looks_further_back(self):
        """--days widens the window for found vacancies; --days 0 keeps only today's."""
        p = Project(self)
        p.seen("dou:8", title="Old", company="Tailspin", first_seen=day(8))
        p.seen("dou:0", title="New", company="Contoso", first_seen=day(0))
        p.seen("dou:1", title="Yesterday", company="Fabrikam", first_seen=day(1))
        today_only = p.check("--days", "0").stdout
        self.assertIn("to do by sync - added: dou:0 (found)", today_only)
        self.assertNotIn("dou:1", today_only)
        p.entries.pop("dou:1")
        p.save_seen()
        self.ok(p.sync())
        self.assertEqual(list(p.rows()), ["dou:0"])
        self.ok(p.sync("--days", "8"))
        self.assertEqual(sorted(p.rows()), ["dou:0", "dou:8"])

    def test_text_from_a_posting_cannot_break_the_table(self):
        """A title or company with pipes, brackets, backticks, tags or a line break becomes one safe cell."""
        p = Project(self)
        p.seen("dou:1", title="Design | Lead [remote] `x`\nsecond line", company="Con|toso <b>",
               url="https://contoso.example/jobs/1?a=(b)|c")
        self.ok(p.sync())
        self.assertEqual(len(p.rows()["dou:1"][0]), 8)
        self.assertEqual(self.ok(p.check()).stdout.strip(), "total: found 1")

    def test_rows_go_under_the_heading_of_their_status(self):
        """Each row moves to the table of its status: found, in progress or closed, with its notes."""
        p = Project(self)
        p.write(table(active=row("other:a", "found") + row("other:b", "rejected", progress="2026-01-20: no"),
                      found=row("other:c", "interview") + row("other:d", "skipped", progress="too far"),
                      closed=row("other:e", "replied")))
        p.seen("other:a", first_seen=day(40))
        for key in "bce":
            p.seen(f"other:{key}", first_seen=day(40), applied=day(30), outcome="2026-01-20: an answer")
        result = self.ok(p.sync())
        self.assertEqual({key: p.section(key) for key in p.rows()},
                         {"other:a": "found", "other:b": "closed", "other:c": "active", "other:d": "closed",
                          "other:e": "active"})
        self.assertEqual(len(lines(result, "moved:")), 5)
        self.assertEqual(p.cell("other:d", PROGRESS), "too far")

    def test_status_follows_the_send_log_up_to_sent(self):
        """A found row becomes prepared, approved and sent as the records move on; Application names the files."""
        p = Project(self)
        p.seen(first_seen=day(2))
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "found")
        p.folder()
        self.assertIn(f"status: {KEY} found -> prepared", self.ok(p.sync()).stdout)
        self.assertEqual(p.section(KEY), "active")
        p.folder(status="approved", approval={"at": moment(1), "code": "abc123"})
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "approved")
        p.sent(0)
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "sent")
        self.assertEqual(p.cell(KEY, APPLICATION), f"{day(0)} gmail [files]({FOLDER}/)")

    def test_a_failed_send_is_shown_and_a_bounce_after_sent_too(self):
        """A failed package sets Status failed, also on a row that said sent before."""
        p = Project(self)
        p.sent(5)
        self.ok(p.sync())
        history = sent_history(5) + [{"at": f"{day(4)}T10:00:00", "status": "failed", "evidence": "bounce"}]
        p.folder(status="failed", history=history)
        del p.entries[KEY]["applied"]
        p.save_seen()
        result = self.ok(p.sync())
        self.assertIn(f"status: {KEY} sent -> failed", result.stdout)
        self.assertEqual(p.cell(KEY, STATUS), "failed")

    def test_a_status_set_by_hand_after_sending_is_kept(self):
        """replied, interview, test-task, offer, rejected and closed on a sent application are never overwritten."""
        for status in ("replied", "interview", "Test task", "offer", "rejected", "closed"):
            with self.subTest(status=status):
                p = Project(self)
                p.sent(5)
                p.write(table(active=row(status=status, progress="2026-01-20: news", step="wait", due=day(-5))))
                result = self.ok(p.sync())
                self.assertEqual(p.cell(KEY, STATUS), status)
                self.assertEqual(p.cell(KEY, PROGRESS), "2026-01-20: news")
                self.assertEqual(lines(result, "attention:"), [])

    def test_skipped_and_closed_by_hand_stay_before_a_send(self):
        """skipped or closed on a vacancy that has only a prepared or failed pack stays as the user set it."""
        for status in ("skipped", "closed"):
            for log in (None, "failed", "approved"):
                with self.subTest(status=status, log=log):
                    p = Project(self)
                    p.folder(status=log, approval={"at": moment(1), "code": "abc123"})
                    p.write(table(closed=row(status=status, progress="not for me")))
                    result = self.ok(p.sync())
                    self.assertEqual(p.cell(KEY, STATUS), status)
                    self.assertEqual(lines(result, "attention:"), [])

    def test_a_row_that_says_more_than_the_records_is_reported_not_overwritten(self):
        """A row saying interview without a recorded send stays and gets an attention line; check exits 1."""
        p = Project(self)
        p.folder()
        p.write(table(active=row(status="interview", progress="call on Monday")))
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "interview")
        self.assertEqual(len(lines(result, f"attention: {KEY}: the tracker says interview, the records say prepared")), 1)
        self.assertEqual(p.check().returncode, 1)

    def test_a_sent_row_without_any_record_is_reported(self):
        """A row that says sent while nothing is recorded gets an attention line and is left as it is."""
        p = Project(self)
        text = table(active=row("other:by-hand", status="sent", progress="sent it myself"))
        p.write(text)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), text)
        self.assertEqual(len(lines(result, "attention: other:by-hand: sent, but no application is recorded")), 1)

    def test_the_application_cell_is_refreshed_only_when_the_script_wrote_it(self):
        """An Application cell sync wrote is refreshed; one the user edited is kept and reported."""
        p = Project(self)
        p.sent(3)
        p.write(table(active=row(application=f"gmail [files]({FOLDER}/)")))
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, APPLICATION), f"{day(3)} gmail [files]({FOLDER}/)")
        p.set_cells(KEY, application="sent through a friend")
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, APPLICATION), "sent through a friend")
        self.assertEqual(len(lines(result, f"attention: {KEY}: Application was edited by hand")), 1)

    def test_one_row_per_vacancy_whatever_the_number_of_packages(self):
        """An application and its follow-up folder share one row; Application lists both."""
        p = Project(self)
        p.sent(15)
        p.sent(3, name=FOLDER + "_followup", repeat="follow-up")
        self.ok(p.sync())
        self.assertEqual(list(p.rows()), [KEY])
        self.assertEqual(p.cell(KEY, APPLICATION), f"{day(15)} gmail [files]({FOLDER}/); {day(3)} gmail [files]({FOLDER}_followup/)")

    def test_a_folder_without_a_send_log_gets_an_unknown_row(self):
        """A folder with neither application.json nor a send log is added as unknown, with a question for the user."""
        p = Project(self)
        (p.apps / "2026-01-12_contoso_lead").mkdir()
        result = self.ok(p.sync())
        self.assertEqual(p.cell("2026-01-12_contoso_lead", STATUS), "unknown")
        self.assertEqual(len(lines(result, "attention: 2026-01-12_contoso_lead: no send log")), 1)

    def test_prepared_set_by_hand_in_place_of_unknown_stays(self):
        """An unknown row the user marks prepared (never sent) keeps that status and is no longer asked about."""
        p = Project(self)
        (p.apps / "2026-01-12_contoso_lead").mkdir()
        self.ok(p.sync())
        p.set_cells("2026-01-12_contoso_lead", status="prepared", progress="never sent")
        result = self.ok(p.sync())
        self.assertEqual(p.cell("2026-01-12_contoso_lead", STATUS), "prepared")
        self.assertEqual(lines(result, "attention:"), [])

    def test_a_skipped_vacancy_picked_again_goes_back_to_found(self):
        """A skipped row the user sets back to found returns to the found table, once, with its notes."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        self.ok(p.sync())
        p.set_cells("djinni:222", status="skipped", progress="too far")
        self.ok(p.sync())
        self.assertEqual(p.section("djinni:222"), "closed")
        p.set_cells("djinni:222", status="found", progress="picked after all")
        result = self.ok(p.sync())
        self.assertEqual((p.section("djinni:222"), p.cell("djinni:222", PROGRESS)), ("found", "picked after all"))
        self.assertEqual(lines(result, "added:"), [])

    def test_a_pack_recorded_in_seen_json_turns_found_into_prepared(self):
        """A found vacancy whose pack folder seen.json names becomes prepared (career-resume-tailor's pack)."""
        p = Project(self)
        p.seen(first_seen=day(2), pack=FOLDER)
        p.write(table(found=row(status="found")))
        (p.apps / FOLDER).mkdir()
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "prepared")
        self.assertEqual(p.cell(KEY, APPLICATION), f"[files]({FOLDER}/)")

    def test_a_row_named_after_its_folder_gets_the_vacancy_key(self):
        """When a folder's vacancy key becomes known, its row keeps the notes and takes the key as ID."""
        p = Project(self)
        (p.apps / FOLDER).mkdir()
        self.ok(p.sync())
        p.set_cells(FOLDER, progress="my note", step="ask Jane")
        p.folder()
        result = self.ok(p.sync())
        self.assertIn(f"id: {FOLDER} -> {KEY}", result.stdout)
        self.assertEqual(list(p.rows()), [KEY])
        self.assertEqual(p.rows()[KEY][0][STATUS:DUE], ["prepared", f"gmail [files]({FOLDER}/)", "my note", "ask Jane"])

    def test_an_application_recorded_only_in_seen_json(self):
        """An "applied" date in seen.json without a folder gives a sent row with "applied <date>"."""
        p = Project(self)
        p.seen(first_seen=day(30), applied=day(4))
        self.ok(p.sync())
        self.assertEqual(p.rows()[KEY][0][STATUS:PROGRESS], ["sent", f"applied {day(4)}"])
        self.assertEqual(p.section(KEY), "active")

    def test_an_outcome_in_seen_json_is_shown(self):
        """A vacancy with an outcome in seen.json is added as replied, the outcome in Progress as one safe cell."""
        p = Project(self)
        p.seen(first_seen=day(30), outcome="2026-01-20: the recruiter wrote | wants a call")
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "replied")
        self.assertEqual(p.cell(KEY, PROGRESS), "2026-01-20: the recruiter wrote \\| wants a call")
        self.assertEqual(len(lines(result, f"attention: {KEY}: added as replied")), 1)

    def test_the_same_job_on_another_board_gets_no_second_row(self):
        """A vacancy that is the same job as one already shown gets a note instead of a row."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso", score=75, url="https://djinni.co/jobs/222-design-lead/")
        p.seen("dou:999", title="Design Lead", company="Contoso Ltd", score=60,
               url="https://jobs.dou.ua/companies/contoso/vacancies/999/")
        result = self.ok(p.sync())
        self.assertEqual(list(p.rows()), ["djinni:222"])
        self.assertEqual(lines(result, "note:"), ["note: dou:999 gets no row - the same job as djinni:222"])

    def test_a_found_row_that_seen_json_now_excludes_is_reported(self):
        """A found row whose vacancy was excluded later stays, with an attention line."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        self.ok(p.sync())
        p.seen("djinni:222", title="Design Lead", company="Contoso", verdict="excluded: location")
        result = self.ok(p.sync())
        self.assertEqual(p.cell("djinni:222", STATUS), "found")
        self.assertEqual(lines(result, "attention:"), ["attention: djinni:222: found, but seen.json says excluded: location"])

    def test_sending_and_unconfirmed_packages_are_reported(self):
        """A package left in sending or unconfirmed gets an attention line that warns against resending."""
        for status in ("sending", "unconfirmed"):
            with self.subTest(status=status):
                p = Project(self)
                p.folder(status=status)
                result = self.ok(p.sync())
                self.assertEqual(lines(result, "attention:"),
                                 [f"attention: {FOLDER}: {status} - look whether it went out; never resend before that"])

    def test_an_unconfirmed_package_the_user_gave_up_on_is_quiet(self):
        """A row the user set to closed over an unconfirmed package gets no further attention line."""
        p = Project(self)
        p.folder(status="unconfirmed")
        self.ok(p.sync())
        p.set_cells(KEY, status="closed", progress="gave up")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "attention:"), [])
        self.assertEqual(p.section(KEY), "closed")

    def test_a_folder_that_cannot_be_read_is_reported_and_its_row_left_alone(self):
        """A damaged send log is reported; the vacancy's row is neither changed nor doubled."""
        p = Project(self)
        p.sent(3)
        self.ok(p.sync())
        before = p.tracker.read_bytes()
        (p.apps / FOLDER / "send-log.json").write_text("{ damaged", encoding="utf-8")
        result = self.ok(p.sync())
        self.assertEqual(p.tracker.read_bytes(), before)
        self.assertEqual(len(lines(result, f"attention: {FOLDER}:")), 1)


class UserText(TrackerCase):
    USER = ("# Трекер заявок\n\nВступ | з рискою, `код` і [посилання](https://example.com/a).\n\n## В роботі\n\n"
            "<!-- tracker:active -->\n\n"
            "| ID | Вакансія | Fit | Статус | Заявка | Прогрес | Наступний крок | Термін |\n|:---|---|---:|---|---|---|---|---|\n"
            "| `other:northwind-design` | [Product Designer](https://northwind.example/jobs/1) · Northwind | 80 | interview | - "
            "| 2026-01-20: дзвінок з HR \\| Jane Roe; [нотатки](notes.md) | підготуватись | DUE |\n"
            "\nВільний текст після таблиці.\n* пункт | з рискою\n\n## Знайдено\n\n<!-- tracker:found -->\n\n"
            "| ID | Вакансія | Fit | Статус | Заявка | Прогрес | Наступний крок | Термін |\n|---|---|---|---|---|---|---|---|\n"
            "|   `djinni:222`   |   Design Lead · Contoso   |   71.5   |   found   |   -   |   подумати   |   -   |   -   |\n"
            "\n## Закрито\n\n<!-- tracker:closed -->\n\n"
            "| ID | Вакансія | Fit | Статус | Заявка | Прогрес | Наступний крок | Термін |\n|---|---|---|---|---|---|---|---|\n"
            "\n## Мої нотатки\n\n| Компанія | Контакт |\n|---|---|\n| Contoso | Jane Roe |\n\nКінець.\n").replace("DUE", day(-3))

    def project(self):
        p = Project(self)
        p.sent(5)
        p.seen("djinni:222", title="Design Lead", company="Contoso", first_seen=day(3))
        p.seen("dou:333", title="New one", company="Fabrikam", first_seen=day(1), score=90, url=None)
        return p

    def expected(self, eol="\n"):
        """USER after sync: one Application cell filled in, one found row added, nothing else."""
        text = self.USER.replace("| interview | - |", f"| interview | {day(5)} gmail [files]({FOLDER}/) |")
        mine = "|   `djinni:222`   |   Design Lead · Contoso   |   71.5   |   found   |   -   |   подумати   |   -   |   -   |\n"
        text = text.replace(mine, mine + "| `dou:333` | New one · Fabrikam | 90 | found | - | - | - | - |\n")
        return text.replace("\n", eol)

    def test_everything_the_user_wrote_stays(self):
        """Progress, Next step, Due, a hand-set status, translated headings, free text, escaped pipes and links survive."""
        p = self.project()
        p.write(self.USER)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), self.expected())
        self.assertEqual(lines(result, "attention:"), [])

    def test_crlf_line_ends_are_kept(self):
        """A tracker saved with CRLF line ends keeps them, also in the rows sync writes."""
        p = self.project()
        p.write(self.USER.replace("\n", "\r\n"))
        self.ok(p.sync())
        self.assertEqual(p.text(), self.expected("\r\n"))

    def test_a_bom_is_kept(self):
        """A tracker saved with a UTF-8 byte order mark is read and written back with it."""
        p = self.project()
        p.tracker.write_bytes(b"\xef\xbb\xbf" + self.USER.replace("\n", "\r\n").encode("utf-8"))
        self.ok(p.sync())
        self.assertEqual(p.tracker.read_bytes(), b"\xef\xbb\xbf" + self.expected("\r\n").encode("utf-8"))

    def test_a_file_without_a_final_line_break(self):
        """A tracker whose last row has no line break still gets its new rows on lines of their own."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso", url=None, score=70)
        p.write(table(closed=row("other:past", "skipped", progress="2025-11-02: no")).rstrip("\n"))
        self.ok(p.sync())
        new = "| `djinni:222` | Design Lead · Contoso | 70 | found | - | - | - | - |\n"
        self.assertEqual(p.text(), table(found=new, closed=row("other:past", "skipped", progress="2025-11-02: no")))

    def test_rows_the_records_do_not_know_are_never_deleted(self):
        """A row stays when its vacancy has left seen.json and its folder is gone."""
        p = Project(self)
        text = table(active=row("other:gone", "prepared", progress="keep me"), found=row("dou:old", "found", step="decide"),
                     closed=row("other:past", "skipped", progress="2025-11-02: no"))
        p.write(text)
        self.ok(p.sync())
        self.ok(p.sync())
        self.assertEqual(p.text(), text)

    def test_rows_are_never_doubled(self):
        """Repeated runs keep one row per vacancy, also for an ID in another case, in bold or without backticks."""
        p = Project(self)
        p.sent(3)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        p.write(table(active=f"| **{KEY.upper()}** | Design · Northwind | 80 | sent | - | my note | - | - |\n",
                      found="| djinni:222 | Design Lead · Contoso | 70 | found | - | - | - | - |\n"))
        for _ in range(3):
            result = self.ok(p.sync())
            self.assertEqual(lines(result, "added:"), [])
        ids = [cells(x)[ID] for x in p.text().splitlines() if x.startswith("| ") and cells(x)[ID] != "ID" and "---" not in x]
        self.assertEqual(ids, [f"**{KEY.upper()}**", "djinni:222"])

    def test_a_cell_with_an_unescaped_pipe_is_reported_and_the_row_left_alone(self):
        """A row with too many columns is not touched; the report says how to write the pipe."""
        p = Project(self)
        p.sent(3)
        text = table(active=row(application="-", progress="call | notes"))
        p.write(text)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), text)
        self.assertEqual(len(lines(result, f"attention: {KEY}: 9 columns instead of 8")), 1)

    def test_two_rows_with_one_id_are_reported_and_left_alone(self):
        """Doubled IDs are reported; neither row is changed and no third one is added."""
        p = Project(self)
        p.sent(3)
        text = table(active=row(progress="one") + row(progress="two"))
        p.write(text)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), text)
        self.assertEqual(lines(result, "attention:"), [f"attention: {KEY}: 2 rows with this ID"])

    def test_an_unknown_status_is_reported_and_the_row_left_alone(self):
        """A status that is not one of the kit's English words is reported; the row is not changed."""
        p = Project(self)
        p.sent(3)
        text = table(active=row(status="на розгляді", progress="x"))
        p.write(text)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), text)
        self.assertEqual(len(lines(result, f"attention: {KEY}: unknown status")), 1)

    def test_a_row_outside_the_three_tables_is_reported_not_doubled(self):
        """A row moved into the user's own section is reported and gets no second row."""
        p = Project(self)
        p.sent(3)
        text = table() + "\n## Mine\n\n" + HEADER + "\n" + RULE + "\n" + row(progress="moved here")
        p.write(text)
        result = self.ok(p.sync())
        self.assertEqual(p.text(), text)
        self.assertEqual(len(lines(result, f"attention: {KEY}: its row is outside the three tables")), 1)

    def test_a_blank_line_inside_a_table_is_reported(self):
        """Rows after a blank line are still kept in step, and the break is reported."""
        p = Project(self)
        p.sent(3)
        p.write(table(active=row("other:first", "prepared") + "\n" + row(status="approved", progress="below the gap")))
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, STATUS), "sent")
        self.assertEqual(p.cell(KEY, PROGRESS), "below the gap")
        self.assertEqual(len(lines(result, f"attention: {KEY}: something above this row breaks the table")), 1)

    def test_very_long_cells_are_kept(self):
        """A Progress cell of several thousand characters comes back unchanged when the row is rewritten."""
        p = Project(self)
        p.sent(3)
        long = ("нотатка " * 800).strip()
        p.write(table(active=row(progress=long)))
        self.ok(p.sync())
        self.assertEqual(p.cell(KEY, PROGRESS), long)
        self.assertEqual(p.cell(KEY, APPLICATION), f"{day(3)} gmail [files]({FOLDER}/)")

    def test_a_long_posting_title_is_shortened(self):
        """A title from a posting is cut to one readable cell; the row still has its eight columns."""
        p = Project(self)
        p.seen("dou:1", title="Senior " * 100, company="Contoso")
        self.ok(p.sync())
        vacancy = p.cell("dou:1", VACANCY)
        self.assertLess(len(vacancy), 300)
        self.assertIn("…", vacancy)


class Refusals(TrackerCase):
    def refuses_unchanged(self, data, *words):
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        p.tracker.write_bytes(data)
        for command in ("check", "sync"):
            with self.subTest(command=command):
                self.refused(p.run(command), "refused:", *words)
                self.assertEqual(p.tracker.read_bytes(), data)
                self.assertEqual(sorted(x.name for x in p.apps.iterdir()), ["tracker.md"])

    def test_a_tracker_in_another_format_is_refused_and_not_changed(self):
        """A tracker without the three tracker: lines is refused and the file is not touched."""
        self.refuses_unchanged(
            "# My applications\n\n| Company | Role | Status |\n|---|---|---|\n| Northwind | Design | sent |\n".encode("utf-8"),
            "not in the kit's format", "tracker-old.md")

    def test_a_missing_marker_is_refused(self):
        """A tracker that lost one of the three tracker: lines is refused and not changed."""
        text = TEMPLATE.read_text(encoding="utf-8").replace("<!-- tracker:closed -->", "")
        self.refuses_unchanged(text.encode("utf-8"), "<!-- tracker:closed -->")

    def test_an_extra_column_is_refused(self):
        """A table with a ninth column is refused and not changed."""
        text = TEMPLATE.read_text(encoding="utf-8").replace("| Due |", "| Due | Salary |").replace(RULE, RULE + "---|")
        self.refuses_unchanged(text.encode("utf-8"), "no table with 8 columns")

    def test_a_doubled_marker_is_refused(self):
        """Two tracker: lines of the same name are refused and nothing is changed."""
        text = TEMPLATE.read_text(encoding="utf-8") + "\n<!-- tracker:closed -->\n\n" + HEADER + "\n" + RULE + "\n"
        self.refuses_unchanged(text.encode("utf-8"), "two tracker:closed lines")

    def test_an_empty_tracker_is_refused(self):
        """An empty tracker.md is not silently replaced by a new one."""
        self.refuses_unchanged(b"", "tracker.md is empty")

    def test_a_tracker_that_is_not_utf8_is_refused(self):
        """A tracker saved in another encoding is refused, not rewritten."""
        self.refuses_unchanged("# Трекер\n".encode("cp1251") + TEMPLATE.read_bytes(), "not UTF-8")

    def test_broken_seen_json_is_refused(self):
        """With an unreadable seen.json sync refuses and leaves the tracker alone."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        self.ok(p.sync())
        before = p.tracker.read_bytes()
        (p.search / "seen.json").write_text("{ not json", encoding="utf-8")
        self.refused(p.sync(), "refused:", "seen.json")
        self.assertEqual(p.tracker.read_bytes(), before)

    def test_a_second_sync_is_refused_while_one_is_running(self):
        """A fresh .tracker.lock stops sync; check needs no lock; a lock left by a crash is cleared."""
        p = Project(self)
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        lock = p.apps / ".tracker.lock"
        lock.write_text("", encoding="utf-8")
        self.refused(p.sync(), "another tracker sync is running")
        self.assertFalse(p.tracker.exists())
        self.assertIn("to do by sync - added: djinni:222 (found)", p.check().stdout)
        old = time.time() - 3600
        os.utime(lock, (old, old))
        self.ok(p.sync())
        self.assertIn("djinni:222", p.rows())
        self.assertFalse(lock.exists())

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write a read-only file")
    def test_a_read_only_tracker_is_refused(self):
        """A read-only tracker.md is reported, not replaced by a new file."""
        p = Project(self)
        self.ok(p.sync())
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        before = p.tracker.read_bytes()
        os.chmod(p.tracker, stat.S_IREAD)
        self.addCleanup(os.chmod, p.tracker, stat.S_IREAD | stat.S_IWRITE)
        self.refused(p.sync(), "read-only")
        self.assertEqual(p.tracker.read_bytes(), before)
        self.assertEqual(sorted(x.name for x in p.apps.iterdir()), ["tracker.md"])

    def test_a_tracker_saved_by_somebody_else_meanwhile_is_not_overwritten(self):
        """If tracker.md changes while sync works, nothing is written and the other change stays."""
        p = Project(self)
        self.ok(p.sync())
        p.seen("djinni:222", title="Design Lead", company="Contoso")
        wrapper = p.root / "meanwhile.py"
        wrapper.write_text(MEANWHILE, encoding="utf-8")
        result = run(wrapper, TRACKER, cwd=p.root)
        self.refused(result, "changed by somebody else")
        self.assertTrue(p.text().endswith("\nsaved by the user meanwhile\n"))
        self.assertNotIn("djinni:222", p.text())
        self.assertEqual(sorted(x.name for x in p.apps.iterdir()), ["tracker.md"])

    def test_quiet_and_stale_must_be_at_least_one_day(self):
        """--quiet 0 and --stale 0 are refused with a one-line error."""
        p = Project(self)
        for option in ("--quiet", "--stale"):
            with self.subTest(option=option):
                result = p.check(option, "0")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("must be 1 or more", result.stderr)


class Console(TrackerCase):
    CP1252 = {"PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}

    def test_non_ascii_text_on_a_cp1252_console(self):
        """Lines with Cyrillic text and an emoji are printed without a crash when the console is cp1252."""
        p = Project(self)
        key = "other:контосо-ux"
        p.seen(key, title="Дизайнер — UX 🚀", company="Контосо", first_seen=day(20), applied=day(12))
        self.ok(p.sync())
        p.set_cells(key, step="подзвонити рекрутерці", due=day(0))
        for command in ("check", "sync"):
            with self.subTest(command=command):
                result = self.ok(p.run(command, env=child_env(**self.CP1252)))
                self.assertIn(f"due: {key}: подзвонити рекрутерці ({day(0)})", result.stdout)
                self.assertIn(f"quiet: {key}: no answer for 12 days", result.stdout)

    def test_a_refusal_with_non_ascii_text_on_a_cp1252_console(self):
        """A refusal is one "refused:" line, not a traceback, on a cp1252 console."""
        p = Project(self)
        p.write("# Мій список 🚀\n\n- Контосо\n")
        result = self.refused(p.run("sync", env=child_env(**self.CP1252)))
        self.assertTrue(result.stderr.startswith("refused: "), result.stderr)


if __name__ == "__main__":
    unittest.main()
