"""calendar_event.py: one interview as an RFC 5545 .ics file in UTC, with reminders in the user's zone.

No test passes --open (it hands the file to the computer's calendar app). Every start lies
weeks ahead of today; clock changes are looked up in the zone data, not assumed."""
import datetime as dt
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _kit import child_env, run, script

CALENDAR = script("career-apply", "calendar_event.py")
UTC = dt.timezone.utc
DAY = dt.date.today() + dt.timedelta(days=40)
START = f"{DAY} 14:00"
TITLE = "Interview: Pastry Chef at Northwind Bakery"

try:                                                   # Windows has IANA zones only with the tzdata package
    from zoneinfo import ZoneInfo
    LISBON, MADRID = ZoneInfo("Europe/Lisbon"), ZoneInfo("Europe/Madrid")
except Exception:
    LISBON = MADRID = None
needs_zones = unittest.skipUnless(LISBON, "no IANA time zone data here (tzdata is missing)")

# Runs main() with every way of starting another program replaced by a stop.
NO_LAUNCH = r'''
import importlib.util, os, subprocess, sys, webbrowser
def launched(*args, **kwargs):
    print("LAUNCHED", args)
    raise SystemExit(99)
for name in ("run", "Popen", "call", "check_call", "check_output"):
    setattr(subprocess, name, launched)
for name in ("system", "popen", "startfile", "execv", "execvp", "spawnv", "spawnl", "spawnlp", "posix_spawn"):
    if hasattr(os, name):
        setattr(os, name, launched)
webbrowser.open = launched
spec = importlib.util.spec_from_file_location("calendar_under_test", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.open_file = launched
sys.exit(module.main(sys.argv[2:]))
'''


def unescape(text):
    """RFC 5545 TEXT back to plain text."""
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), text)


def offset_text(delta):
    minutes = int(delta.total_seconds() // 60)
    return f"{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def clock_changes(zone, days=420):
    """[(UTC moment, offset before, offset after)] of the zone in the coming year."""
    moment = dt.datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + dt.timedelta(days=3)
    found, before = [], moment.astimezone(zone).utcoffset()
    for _ in range(days * 24):
        moment += dt.timedelta(hours=1)
        after = moment.astimezone(zone).utcoffset()
        if after != before:
            found.append((moment, before, after))
            before = after
    return found


class Event:
    """An .ics file: its physical lines as bytes and its unfolded content lines as text."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self.physical = self.data.split(b"\r\n")
        self.lines = self.data.decode("utf-8").replace("\r\n ", "").split("\r\n")

    def all(self, name):
        return [line[len(name) + 1:] for line in self.lines if line.startswith(name + ":")]

    def one(self, name):
        values = self.all(name)
        if len(values) != 1:
            raise AssertionError(f"{name}: {values}")
        return values[0]

    def triggers(self):
        """Minutes before the start of every alarm."""
        minutes = []
        for value in self.all("TRIGGER"):
            match = re.fullmatch(r"-PT(?:(\d+)H)?(?:(\d+)M)?", value)
            if not match or not (match.group(1) or match.group(2)):
                raise AssertionError(value)
            minutes.append(int(match.group(1) or 0) * 60 + int(match.group(2) or 0))
        return minutes


class CalendarCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "career" / "applications" / "2027-03-01_northwind_pastry-chef"
        self.folder.mkdir(parents=True)

    def run_script(self, *args, folder=None, env=None):
        self.assertNotIn("--open", args)           # never start the calendar app from a test
        return run(CALENDAR, folder or self.folder, *args, cwd=self.root, env=env)

    def files(self):
        return sorted(self.folder.glob("*.ics"))

    def written(self, *args, **options):
        """Run, expect exit code 0 and one new or replaced file; return (that file as an Event, the result)."""
        result = self.run_script(*args, **options)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        path = Path(re.search(r"^written: (.*)$", result.stdout, re.M).group(1))
        if not path.is_absolute():
            path = self.root / path
        return Event(path), result

    def refused(self, *args, word="", **options):
        """Run, expect exit code 2, an error line and no new file."""
        before = self.files()
        result = self.run_script(*args, **options)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(word, result.stderr)
        self.assertEqual(self.files(), before)
        return result

    def basic(self, *more, title=TITLE, start=START, tz="+01:00"):
        return ("--title", title, "--start", start, f"--tz={tz}", *more)


class File(CalendarCase):
    def test_one_event_in_utc_with_crlf_line_ends(self):
        """The file is calendar-<date>-<hhmm>-<id>.ics with CRLF lines, a UID, and DTSTART/DTEND in UTC."""
        event, result = self.written(*self.basic())
        self.assertRegex(event.path.name, rf"^calendar-{DAY}-1300-[0-9a-f]{{6}}\.ics$")         # the start in UTC
        self.assertEqual(event.path.parent, self.folder)
        self.assertTrue(event.data.endswith(b"END:VCALENDAR\r\n"))
        text = event.data.decode("utf-8")
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertNotIn("\r", text.replace("\r\n", ""))
        self.assertEqual(event.lines[:2], ["BEGIN:VCALENDAR", "VERSION:2.0"])
        self.assertTrue(event.one("PRODID"))
        self.assertEqual((text.count("BEGIN:VEVENT"), text.count("END:VEVENT")), (1, 1))
        self.assertRegex(event.one("UID"), r"^[0-9a-f]{32}@career-kit$")
        self.assertTrue(event.path.name.endswith(f"-{event.one('UID')[:6]}.ics"))
        self.assertRegex(event.one("DTSTAMP"), r"^\d{8}T\d{6}Z$")
        self.assertEqual(event.one("DTSTART"), f"{DAY:%Y%m%d}T130000Z")
        self.assertEqual(event.one("DTEND"), f"{DAY:%Y%m%d}T140000Z")
        self.assertEqual(event.one("SUMMARY"), TITLE)
        self.assertNotIn("TZID", text)
        self.assertNotIn("VTIMEZONE", text)
        self.assertNotIn("VALARM", text)
        self.assertIn(f"start: {START} +01:00 = {DAY} 13:00 UTC, 60 minutes", result.stdout)

    def test_minutes_set_the_end(self):
        """--minutes sets the length (60 by default, real minutes); 1 to 1440 are accepted, others refused."""
        event, _ = self.written(*self.basic("--minutes", "90"))
        self.assertEqual(event.one("DTEND"), f"{DAY:%Y%m%d}T143000Z")
        event, _ = self.written(*self.basic("--minutes", "1440"))
        self.assertEqual(event.one("DTEND"), f"{DAY + dt.timedelta(days=1):%Y%m%d}T130000Z")
        for file in self.files():
            file.unlink()
        for minutes in ("0", "-30", "1441"):
            with self.subTest(minutes=minutes):
                self.refused(*self.basic(f"--minutes={minutes}"), word="--minutes")

    def test_commas_semicolons_backslashes_and_line_breaks_are_escaped(self):
        """SUMMARY, DESCRIPTION and LOCATION are RFC 5545 TEXT: \\, \\; \\\\ and \\n; other control characters go."""
        title = "Interview: UX, Research; C:\\tools"
        description = "Panel: Jane Roe, CTO; 2 rounds\nBring: laptop\r\nRoom\\Floor 3\rlast\x07 line"
        location = "Northwind HQ, 5 Main St; floor 3\\B"
        event, result = self.written(*self.basic("--description", description, "--location", location, title=title))
        raw = event.data.decode("utf-8").replace("\r\n ", "")
        self.assertIn("SUMMARY:Interview: UX\\, Research\\; C:\\\\tools\r\n", raw)
        self.assertIn("LOCATION:Northwind HQ\\, 5 Main St\\; floor 3\\\\B\r\n", raw)
        self.assertIn("DESCRIPTION:Panel: Jane Roe\\, CTO\\; 2 rounds\\nBring: laptop\\nRoom\\\\Floor 3\\nlast line\r\n", raw)
        self.assertEqual(unescape(event.one("SUMMARY")), title)
        self.assertEqual(unescape(event.one("LOCATION")), location)
        self.assertEqual(unescape(event.one("DESCRIPTION")), "Panel: Jane Roe, CTO; 2 rounds\nBring: laptop\nRoom\\Floor 3\nlast line")
        self.assertIn(f"title: {title}\n", result.stdout)
        self.assertIn(f"location: {location}\n", result.stdout)

    def test_long_lines_are_folded_at_75_octets_between_characters(self):
        """Lines over 75 octets are folded with CRLF and a space, never inside a multi-byte UTF-8 character."""
        title = "Співбесіда: дизайнер UX/UI у «Нортвінд» 🚀 " + "дуже довга назва " * 9
        description = "é" * 200 + " 🙂" * 40 + " " + "x" * 150
        event, _ = self.written(*self.basic("--description", description, "--location", "Лісабон, вул. Квіткова, 1", title=title))
        self.assertGreater(len(event.physical), len(event.lines))
        for line in event.physical:
            self.assertLessEqual(len(line), 75)
            line.decode("utf-8")                  # every physical line holds whole characters
        folded = event.data.decode("utf-8").split("\r\n")
        start = folded.index(next(x for x in folded if x.startswith("SUMMARY:")))
        self.assertTrue(folded[start + 1].startswith(" "))
        self.assertEqual(unescape(event.one("SUMMARY")), title.strip())
        self.assertEqual(unescape(event.one("DESCRIPTION")), description)
        self.assertEqual(unescape(event.one("LOCATION")), "Лісабон, вул. Квіткова, 1")

    def test_a_line_of_exactly_75_octets_is_not_folded(self):
        """75 octets stay on one line; 76 are folded into 75 and a continuation."""
        for size, physical in ((75, 1), (76, 2)):
            with self.subTest(octets=size):
                title = "T" * (size - len("SUMMARY:"))
                event, _ = self.written(*self.basic(title=title))
                summary = [x for x in event.physical if x.startswith(b"SUMMARY:")]
                index = event.physical.index(summary[0])
                self.assertEqual(len(summary[0]), 75 if physical == 2 else size)
                self.assertEqual(event.physical[index + 1].startswith(b" "), physical == 2)

    def test_the_same_event_again_replaces_the_file_and_keeps_the_uid(self):
        """The same folder, title and start give the same file and UID, whatever else changed."""
        first, _ = self.written(*self.basic())
        relative = Path("career") / "applications" / self.folder.name
        second, _ = self.written(*self.basic("--description", "new text", "--remind-before", "15", "--minutes", "45",
                                             title=f"  {TITLE} "), folder=relative)
        self.assertEqual([f.name for f in self.files()], [first.path.name])
        self.assertEqual(second.one("UID"), first.one("UID"))
        self.assertEqual(second.all("DESCRIPTION"), ["new text", TITLE])      # the event's, then the alarm's
        self.assertEqual(second.triggers(), [15])
        self.assertEqual(second.one("DTEND"), f"{DAY:%Y%m%d}T134500Z")

    def test_another_title_start_or_folder_is_another_event(self):
        """The UID comes from the folder name, the title and the start: another one of them is another event."""
        first, _ = self.written(*self.basic())
        other_title, _ = self.written(*self.basic(title="Interview: second round"))
        other_start, _ = self.written(*self.basic(start=f"{DAY} 15:00"))
        other_folder = self.folder.with_name("2027-03-02_contoso_barista")
        other_folder.mkdir()
        elsewhere, _ = self.written(*self.basic(), folder=other_folder)
        self.assertEqual(len({e.one("UID") for e in (first, other_title, other_start, elsewhere)}), 4)
        self.assertEqual(len(self.files()), 3)
        self.assertEqual(len(list(other_folder.glob("*.ics"))), 1)

    def test_the_folder_must_exist(self):
        """A folder that does not exist, or a file in its place, is refused with exit code 2."""
        self.refused(*self.basic(), folder=self.root / "missing", word="is not a folder")
        note = self.root / "note.txt"
        note.write_text("x", encoding="utf-8")
        self.refused(*self.basic(), folder=note, word="is not a folder")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["career", "note.txt"])

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "needs a folder that cannot be written")
    def test_a_file_that_cannot_be_written_is_exit_code_2(self):
        """A folder without write access ends with exit code 2 and one error line, not a traceback."""
        os.chmod(self.folder, stat.S_IREAD | stat.S_IEXEC)
        self.addCleanup(os.chmod, self.folder, stat.S_IRWXU)
        result = self.run_script(*self.basic())
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("error: could not write the file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_an_empty_title_is_refused(self):
        """A title of spaces or control characters only is refused."""
        self.refused(*self.basic(title="   "), word="--title is empty")
        self.refused(*self.basic(title="\x07"), word="--title is empty")

    def test_nothing_is_started_without_open(self):
        """Without --open the script only writes the file and starts no program."""
        wrapper = self.root / "no_launch.py"
        wrapper.write_text(NO_LAUNCH, encoding="utf-8")
        result = run(wrapper, CALENDAR, self.folder, *self.basic("--remind-before", "30"), cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("LAUNCHED", result.stdout)
        self.assertNotIn("opened with", result.stdout)
        self.assertEqual(len(self.files()), 1)

    def test_the_standard_library_is_enough(self):
        """The script needs only the standard library: it runs without site-packages."""
        result = subprocess.run([sys.executable, "-B", "-S", str(CALENDAR), str(self.folder), *self.basic()],
                                cwd=str(self.root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                                env=child_env(), timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.files()), 1)

    def test_non_ascii_text_on_a_cp1252_console(self):
        """A title and location outside cp1252 are printed and written without a crash on a cp1252 console."""
        title = "Співбесіда: UX у Контосо 🚀"
        event, result = self.written(*self.basic("--location", "Лісабон", title=title),
                                     env=child_env(PYTHONUTF8="0", PYTHONIOENCODING="cp1252"))
        self.assertIn(f"title: {title}", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertEqual(event.one("SUMMARY"), title)
        self.assertEqual(event.one("LOCATION"), "Лісабон")

    def test_the_same_moment_given_in_another_zone_replaces_the_file(self):
        """The same folder, title and moment written again replaces the file, also when --start is given in another zone."""
        # Until 2.11.0: the file was named after --start as given (14:00 and 18:00 here) while the UID came from
        # the start in UTC, so the second run left a second file with the same UID beside the first.
        first, _ = self.written(*self.basic(start=f"{DAY} 14:00", tz="+01:00"))
        second, _ = self.written(*self.basic(start=f"{DAY} 18:00", tz="+05:00"))
        self.assertEqual(second.one("UID"), first.one("UID"))
        self.assertEqual([f.name for f in self.files()], [first.path.name])
        self.assertEqual(second.path, first.path)

    def test_the_file_name_gives_the_start_in_utc(self):
        """<date>-<hhmm> in the file name is the start in UTC, also when that is another day than in --tz."""
        event, _ = self.written(*self.basic(start=f"{DAY} 02:30", tz="+04:00"))
        before = DAY - dt.timedelta(days=1)
        self.assertRegex(event.path.name, rf"^calendar-{before}-2230-[0-9a-f]{{6}}\.ics$")
        self.assertEqual(event.one("DTSTART"), f"{before:%Y%m%d}T223000Z")


class Zones(CalendarCase):
    def test_fixed_offsets(self):
        """+01:00, UTC-05:00, a bare negative offset as --tz=-05:00, +0530 and GMT+4 are taken as given, with a note."""
        for tz, hour, minute in (("+01:00", 13, 0), ("UTC-05:00", 19, 0), ("-05:00", 19, 0), ("+0530", 8, 30), ("GMT+4", 10, 0)):
            with self.subTest(tz=tz):
                event, result = self.written(*self.basic(tz=tz))
                self.assertEqual(event.one("DTSTART"), f"{DAY:%Y%m%d}T{hour:02d}{minute:02d}00Z")
                self.assertIn("a fixed offset ignores daylight saving", result.stdout)

    def test_utc_names(self):
        """UTC, GMT and Z mean UTC and get no daylight-saving note."""
        for tz in ("UTC", "utc", "GMT", "Z"):
            with self.subTest(tz=tz):
                event, result = self.written(*self.basic(tz=tz))
                self.assertEqual(event.one("DTSTART"), f"{DAY:%Y%m%d}T140000Z")
                self.assertNotIn("daylight saving", result.stdout)

    def test_abbreviations_and_etc_names_are_refused(self):
        """EST, CET and Etc/ names are refused: the city's zone or the invitation's offset is needed."""
        for tz in ("EST", "CET", "PST", "AEST", "est", "EST5EDT", "Etc/GMT+5", "Etc/UTC", "etc/gmt-4", "Europe"):
            with self.subTest(tz=tz):
                self.refused(*self.basic(tz=tz), word="abbreviations and Etc/ names")

    def test_an_offset_out_of_range_is_refused(self):
        """An offset beyond 14 hours or with 60 or more minutes is refused."""
        for tz in ("+15", "UTC+14:30", "+05:60", "-23:00"):
            with self.subTest(tz=tz):
                self.refused(*self.basic(tz=tz), word="out of range")

    def test_an_unknown_zone_is_refused(self):
        """An IANA-looking name that is no zone is refused."""
        self.refused(*self.basic(tz="Europe/Nowhere"), word="is not known here")

    def test_a_start_in_the_past_is_refused(self):
        """A start before now is refused, whatever the zone."""
        for start in (f"{dt.date.today() - dt.timedelta(days=2)} 14:00", f"{dt.date.today().year - 1}-03-15 14:00"):
            for tz in ("UTC", "+14:00", "-12:00"):
                with self.subTest(start=start, tz=tz):
                    self.refused(*self.basic(start=start, tz=tz), word="is in the past")

    def test_a_start_in_another_form_is_refused(self):
        """--start is YYYY-MM-DD HH:MM in the zone of --tz: other forms and dates that do not exist are refused."""
        year = DAY.year + 1
        for start in (f"{year}-02-30 10:00", f"{year}-03-15 25:00", f"{year}-03-15", f"15.03.{year} 14:00",
                      f"{year}-03-15 14:00:00", f"{year}-3-15 14:00", f"{year}-03-15 9:00", f"{year}-03-15 14:00Z",
                      f"{year}-03-15 14:00+01:00", "tomorrow 10:00"):
            with self.subTest(start=start):
                self.refused(*self.basic(start=start), word="start ")

    def test_the_t_form_of_the_start_is_accepted(self):
        """YYYY-MM-DDTHH:MM is read like YYYY-MM-DD HH:MM."""
        event, _ = self.written(*self.basic(start=f"{DAY}T14:00"))
        self.assertEqual(event.one("DTSTART"), f"{DAY:%Y%m%d}T130000Z")

    @needs_zones
    def test_an_iana_zone(self):
        """A start in an IANA zone is converted to UTC with that day's offset and also shown in --user-tz."""
        local = dt.datetime.combine(DAY, dt.time(14, 0), tzinfo=LISBON)
        event, result = self.written(*self.basic("--user-tz", "Europe/Madrid", tz="Europe/Lisbon"))
        self.assertEqual(event.one("DTSTART"), local.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"))
        self.assertIn(f"start in Europe/Madrid: {local.astimezone(MADRID):%Y-%m-%d %H:%M}", result.stdout)
        self.assertNotIn("daylight saving", result.stdout)

    @needs_zones
    def test_a_start_that_a_clock_change_skips_or_repeats_is_refused(self):
        """A local time that does not exist or happens twice is refused; the offset of the invitation settles it."""
        changes = clock_changes(LISBON)
        forward = next(((t, a, b) for t, a, b in changes if b > a), None)
        back = next(((t, a, b) for t, a, b in changes if a > b), None)
        if not forward or not back:
            self.skipTest("Europe/Lisbon has no clock change in the coming year")
        skipped = (forward[0] + forward[1]).replace(tzinfo=None) + dt.timedelta(minutes=30)
        self.refused(*self.basic(start=f"{skipped:%Y-%m-%d %H:%M}", tz="Europe/Lisbon"), word="does not exist")
        repeated = (back[0] + back[2]).replace(tzinfo=None) + dt.timedelta(minutes=30)
        self.refused(*self.basic(start=f"{repeated:%Y-%m-%d %H:%M}", tz="Europe/Lisbon"), word="happens twice")
        event, _ = self.written(*self.basic(start=f"{repeated:%Y-%m-%d %H:%M}", tz=offset_text(back[1])))
        self.assertEqual(event.one("DTSTART"), (repeated - back[1]).strftime("%Y%m%dT%H%M%SZ"))

    @needs_zones
    def test_an_interview_on_the_day_the_clocks_change(self):
        """On the day of a clock change the start is right and the morning reminder counts real time."""
        forward = next(((t, a, b) for t, a, b in clock_changes(LISBON) if b > a), None)
        if not forward:
            self.skipTest("Europe/Lisbon has no clock change in the coming year")
        gap = (forward[0] + forward[1]).replace(tzinfo=None)
        day = gap.date()
        if not dt.time(1, 0) <= gap.time() <= dt.time(12, 0):
            self.skipTest("the clock change is not in the small hours")
        start = dt.datetime.combine(day, dt.time(14, 0), tzinfo=LISBON)
        remind = dt.datetime.combine(day, dt.time(0, 30), tzinfo=LISBON)
        real = start.astimezone(UTC) - remind.astimezone(UTC)
        self.assertEqual(dt.timedelta(hours=13, minutes=30) - real, forward[2] - forward[1])     # the day is shorter
        event, result = self.written(*self.basic("--user-tz", "Europe/Lisbon", "--remind-at", "00:30",
                                                 start=f"{day} 14:00", tz="Europe/Lisbon"))
        self.assertEqual(event.one("DTSTART"), start.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"))
        self.assertEqual(event.triggers(), [int(real.total_seconds() // 60)])
        self.assertIn(f"reminder: {day} 00:30 Europe/Lisbon", result.stdout)
        skipped = gap + dt.timedelta(minutes=30)
        self.refused(*self.basic("--user-tz", "Europe/Lisbon", "--remind-at", f"{skipped:%H:%M}", start=f"{day} 14:00",
                                 tz="Europe/Lisbon"), word="clock change")


class Reminders(CalendarCase):
    def alarm_lines(self, event):
        start = event.lines.index("BEGIN:VALARM")
        return event.lines[start:event.lines.index("END:VALARM") + 1]

    def test_the_morning_reminder_is_computed_in_the_users_zone(self):
        """--remind-at is a time on the morning of the interview in --user-tz, written as a trigger before the start."""
        event, result = self.written(*self.basic("--user-tz", "+04:00", "--remind-at", "09:00"))
        self.assertEqual(event.triggers(), [8 * 60])              # 14:00 +01:00 is 17:00 +04:00
        self.assertEqual(self.alarm_lines(event),
                         ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{TITLE}", "TRIGGER:-PT8H", "END:VALARM"])
        self.assertIn(f"start in +04:00: {DAY} 17:00", result.stdout)
        self.assertIn(f"reminder: {DAY} 09:00", result.stdout)
        self.assertLess(event.lines.index("END:VALARM"), event.lines.index("END:VEVENT"))

    def test_the_reminder_day_is_the_users_day(self):
        """An interview after midnight UTC that is the evening before for the user is reminded on that earlier morning."""
        event, result = self.written(*self.basic("--user-tz=-05:00", "--remind-at", "9:00", start=f"{DAY} 01:00", tz="UTC"))
        before = DAY - dt.timedelta(days=1)
        self.assertEqual(event.one("DTSTART"), f"{DAY:%Y%m%d}T010000Z")
        self.assertIn(f"start in -05:00: {before} 20:00", result.stdout)
        self.assertIn(f"reminder: {before} 09:00", result.stdout)
        self.assertEqual(event.triggers(), [11 * 60])

    def test_a_reminder_time_not_before_the_start_becomes_60_minutes(self):
        """--remind-at at or after the start falls back to 60 minutes before, and the output says so."""
        for remind in ("09:00", "08:00", "23:30"):
            with self.subTest(remind=remind):
                event, result = self.written(*self.basic("--user-tz", "+01:00", "--remind-at", remind, start=f"{DAY} 08:00"))
                self.assertEqual(event.triggers(), [60])
                self.assertIn(f"reminder: {remind} is not before the start, so 60 minutes before", result.stdout)
        event, _ = self.written(*self.basic("--user-tz", "+01:00", "--remind-at", "07:59", start=f"{DAY} 08:00"))
        self.assertEqual(event.triggers(), [1])

    def test_remind_at_needs_the_users_zone(self):
        """--remind-at without --user-tz is refused."""
        self.refused(*self.basic("--remind-at", "09:00"), word="--remind-at needs --user-tz")

    def test_a_reminder_time_in_another_form_is_refused(self):
        """--remind-at is HH:MM."""
        for remind in ("24:00", "09:60", "9am", "9", "09:00:00"):
            with self.subTest(remind=remind):
                self.refused(*self.basic("--user-tz", "+01:00", "--remind-at", remind), word="--remind-at")

    def test_an_abbreviation_as_the_users_zone_is_refused(self):
        """--user-tz follows the rules of --tz: an abbreviation is refused."""
        self.refused(*self.basic("--user-tz", "CET", "--remind-at", "09:00"), word="abbreviations")

    def test_remind_before(self):
        """--remind-before adds a reminder that many minutes before the start; 1 to 1440 are accepted."""
        event, result = self.written(*self.basic("--remind-before", "30"))
        self.assertEqual(event.triggers(), [30])
        self.assertIn("reminder: 30 minutes before", result.stdout)
        event, _ = self.written(*self.basic("--remind-before", "1440"))
        self.assertEqual(event.triggers(), [1440])
        for file in self.files():
            file.unlink()
        for minutes in ("0", "-10", "1441"):
            with self.subTest(minutes=minutes):
                self.refused(*self.basic(f"--remind-before={minutes}"), word="--remind-before")

    def test_two_reminders(self):
        """--remind-at and --remind-before together give two alarms and a note about Outlook."""
        event, result = self.written(*self.basic("--user-tz", "+01:00", "--remind-at", "09:00", "--remind-before", "30"))
        self.assertEqual(event.triggers(), [5 * 60, 30])
        self.assertEqual((event.lines.count("BEGIN:VALARM"), event.lines.count("END:VALARM")), (2, 2))
        self.assertIn("Outlook keeps only the first reminder", result.stdout)


if __name__ == "__main__":
    unittest.main()
