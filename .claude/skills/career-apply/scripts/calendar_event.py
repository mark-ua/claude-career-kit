#!/usr/bin/env python3
"""Write one calendar event (an interview, a call) as an .ics file and, on request, open it
with the computer's default calendar app.

Usage (from the project root; standard library only, so python3 / py -3 works too):
    python .claude/skills/career-apply/scripts/calendar_event.py <folder>
        --title "Interview: Pastry Chef at Northwind Bakery"
        --start "2027-03-15 14:00" --tz Europe/Lisbon [--minutes 60]
        [--description TEXT] [--location TEXT] [--user-tz Europe/Madrid]
        [--remind-at 09:00] [--remind-before 30] [--open]

<folder>      where the file goes: the application's folder. The file is
              calendar-<date>-<hhmm>-<id>.ics (the start in UTC); the same event written
              again replaces it, also when --start is given in another zone.
--start       the local time as the invitation gives it (YYYY-MM-DD HH:MM).
--tz          the zone of --start: an IANA name (Europe/Lisbon, America/New_York), UTC, or
              a fixed offset (+01:00, UTC-05:00; a bare negative one as --tz=-05:00) - an
              offset ignores daylight saving, so use it only when the invitation gives one.
              Abbreviations (EST, CET) and Etc/ names are refused: use the city's zone. On
              Windows IANA names need the tzdata package; without it pass the offset of
              that day.
--user-tz     the user's own zone (IANA name of their city): the start is also printed in
              it, and --remind-at needs it.
--remind-at   a reminder at this time (HH:MM) on the morning of that day in --user-tz. A
              time not before the start becomes 60 minutes before, and the output says so.
--remind-before  a reminder this many minutes before the start.
--open        open the file with the default calendar app: open (macOS), os.startfile
              (Windows), xdg-open (Linux). The app shows the event to add; some add it
              straight to their default calendar, so run this only after the user's yes.

Run it without --open first: the printed lines (with the title, location and description
as written) are the preview to show the user. The event
is written in UTC (RFC 5545: DTSTART/DTEND with "Z"), so every calendar shows it in its own
zone and no VTIMEZONE block is needed. The UID comes from the folder name, the title and
the start, so writing the same event again gives the same file and UID (calendars that
follow UIDs update it instead of adding a copy). A start in the past is refused.
Exit code 0 = written, 2 = bad input or the file could not be written.
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

sys.dont_write_bytecode = True                    # no __pycache__ inside the skill folders

UTC = dt.timezone.utc
OFFSET = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?$", re.I)
START = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}$")
CLOCK = re.compile(r"^(\d{1,2}):(\d{2})$")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")      # not allowed in TEXT (tab and line breaks are)
PRODID = "-//career-kit//calendar_event//EN"
MAX_MINUTES = 24 * 60


class BadInput(ValueError):
    pass


def now():
    return dt.datetime.now(UTC)


def zone(name):
    """A tzinfo from an IANA name, UTC / Z, or a fixed offset such as +01:00 or UTC-5."""
    name = (name or "").strip()
    if name.upper() in ("UTC", "GMT", "Z"):
        return UTC
    m = OFFSET.match(name)
    if m:
        sign, hours, minutes = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        if minutes > 59 or hours * 60 + minutes > 14 * 60:
            raise BadInput(f"time zone {name!r}: offset out of range")
        delta = dt.timedelta(hours=hours, minutes=minutes)
        return dt.timezone(-delta if sign == "-" else delta)
    if "/" not in name or name.lower().startswith("etc/"):
        raise BadInput(f"time zone {name!r}: abbreviations and Etc/ names are ambiguous - use the "
                       "city's zone (America/New_York) or the offset the invitation gives (+01:00)")
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    except ImportError:                           # Python < 3.9
        raise BadInput(f"time zone {name!r}: this Python has no zoneinfo; pass a UTC offset such as +01:00")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        hint = " (Windows: the tzdata package is missing - pass the UTC offset of that day)" if os.name == "nt" else ""
        raise BadInput(f"time zone {name!r} is not known here{hint}")


def local_time(text, tz):
    """'2027-03-15 14:00' in tz -> an aware datetime. Refuses times that a clock change skips
    or repeats, because the invitation's meaning is then unclear."""
    text = text.strip()
    if not START.match(text):
        raise BadInput(f"start {text!r}: use YYYY-MM-DD HH:MM, the zone goes to --tz")
    try:
        naive = dt.datetime.fromisoformat(text.replace("T", " "))
    except ValueError:
        raise BadInput(f"start {text!r}: not a real date or time")
    first, second = naive.replace(tzinfo=tz, fold=0), naive.replace(tzinfo=tz, fold=1)
    if first.utcoffset() != second.utcoffset():
        if first.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != naive:
            raise BadInput(f"{text} does not exist in {tz} (clocks go forward); check the invitation")
        raise BadInput(f"{text} happens twice in {tz} (clocks go back); pass the UTC offset instead")
    return first


def escape(text):
    """RFC 5545 TEXT: backslash, semicolon, comma and line breaks escaped."""
    text = CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    """Split a content line into parts of at most 75 octets (UTF-8), never inside a
    character; every part after the first starts with one space (RFC 5545, 3.1)."""
    parts, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > 75:
            parts.append(current)
            current, size = " ", 1
        current += ch
        size += n
    parts.append(current)
    return "\r\n".join(parts)


def stamp(moment):
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def duration(delta):
    """A positive timedelta -> '-PT5H30M' (an alarm before the start)."""
    hours, minutes = divmod(int(delta.total_seconds() // 60), 60)
    return "-PT" + (f"{hours}H" if hours else "") + (f"{minutes}M" if minutes or not hours else "")


def morning_trigger(start, at, user_tz):
    """How long before start 'at' (HH:MM) falls on the start's day in user_tz.
    Returns (timedelta, note); a time not before the start falls back to 60 minutes."""
    m = CLOCK.match(at.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise BadInput(f"--remind-at {at!r}: use HH:MM")
    day = start.astimezone(user_tz).date()
    try:
        when = local_time(f"{day} {int(m.group(1)):02d}:{m.group(2)}", user_tz)
    except BadInput:
        raise BadInput(f"--remind-at {at}: a clock change skips or repeats it on {day}; pick another time")
    before = start.astimezone(UTC) - when.astimezone(UTC)    # real time, also across a clock change
    if before <= dt.timedelta(0):
        return dt.timedelta(minutes=60), f"{at} is not before the start, so 60 minutes before"
    late = " - already passed, so it will not ring" if when.astimezone(UTC) <= now() else ""
    return before, f"{when.strftime('%Y-%m-%d %H:%M')} {user_tz}{late}"


def build(title, start, minutes, uid, description="", location="", alarms=(), stamp_at=None):
    """The .ics text with CRLF line ends. alarms: timedeltas before the start."""
    if not CONTROL.sub("", title).strip():
        raise BadInput("--title is empty")
    if not 0 < minutes <= MAX_MINUTES:
        raise BadInput(f"--minutes must be 1-{MAX_MINUTES}")
    end = start.astimezone(UTC) + dt.timedelta(minutes=minutes)   # real minutes, not wall clock
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN",
             "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp(stamp_at or now())}",
             f"DTSTART:{stamp(start)}", f"DTEND:{stamp(end)}", f"SUMMARY:{escape(title.strip())}"]
    if description.strip():
        lines.append(f"DESCRIPTION:{escape(description.strip())}")
    if location.strip():
        lines.append(f"LOCATION:{escape(location.strip())}")
    lines += ["STATUS:CONFIRMED", "TRANSP:OPAQUE"]
    for before in alarms:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(title.strip())}",
                  f"TRIGGER:{duration(before)}", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "".join(fold(line) + "\r\n" for line in lines)


def make_uid(folder, title, start):
    seed = f"{Path(folder).resolve().name}|{title.strip()}|{stamp(start)}"
    return hashlib.sha256(seed.encode("utf-8", "surrogatepass")).hexdigest()[:32] + "@career-kit"


def open_file(path):
    """Hand the file to the default calendar app. Returns how it was opened."""
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=True)
        return "open"
    if os.name == "nt":
        os.startfile(str(path))                   # the user's own file, their default app
        return "os.startfile"
    subprocess.run(["xdg-open", str(path)], check=True)
    return "xdg-open"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write an interview or call as an .ics file and open it.")
    ap.add_argument("folder")
    ap.add_argument("--title", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--tz", required=True)
    ap.add_argument("--minutes", type=int, default=60)
    ap.add_argument("--description", default="")
    ap.add_argument("--location", default="")
    ap.add_argument("--user-tz")
    ap.add_argument("--remind-at")
    ap.add_argument("--remind-before", type=int)
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args(argv)
    try:
        tz = zone(args.tz)
        start = local_time(args.start, tz)
        if start.astimezone(UTC) < now():
            raise BadInput(f"{args.start} {args.tz} is in the past - check the date and the year")
        mine = zone(args.user_tz) if args.user_tz else None
        alarms, notes = [], []
        if args.remind_at:
            if mine is None:
                raise BadInput("--remind-at needs --user-tz (the user's own zone)")
            before, note = morning_trigger(start, args.remind_at, mine)
            alarms.append(before)
            notes.append(f"reminder: {note}")
        if args.remind_before is not None:
            if not 0 < args.remind_before <= MAX_MINUTES:
                raise BadInput(f"--remind-before must be 1-{MAX_MINUTES}")
            alarms.append(dt.timedelta(minutes=args.remind_before))
            notes.append(f"reminder: {args.remind_before} minutes before")
        folder = Path(args.folder)
        if not folder.is_dir():
            raise BadInput(f"{folder} is not a folder")
        uid = make_uid(folder, args.title, start)
        data = build(args.title, start, args.minutes, uid, args.description, args.location,
                     alarms).encode("utf-8")
        path = folder / f"calendar-{start.astimezone(UTC).strftime('%Y-%m-%d-%H%M')}-{uid[:6]}.ics"
        path.write_bytes(data)
    except BadInput as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except UnicodeEncodeError:
        print("error: the title, description or location holds characters that cannot be written", file=sys.stderr)
        return 2
    except OverflowError:
        print("error: the date is out of range", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: could not write the file ({exc})", file=sys.stderr)
        return 2
    print(f"written: {path}")
    for label, value in (("title", args.title), ("location", args.location), ("description", args.description)):
        if value.strip():
            print(f"{label}: {CONTROL.sub('', value.strip())}")
    print(f"start: {start.strftime('%Y-%m-%d %H:%M')} {args.tz} = {start.astimezone(UTC).strftime('%Y-%m-%d %H:%M')} UTC, "
          f"{args.minutes} minutes")
    if mine is not None:
        print(f"start in {args.user_tz}: {start.astimezone(mine).strftime('%Y-%m-%d %H:%M')}")
    if any(isinstance(z, dt.timezone) and z is not UTC for z in (tz, mine)):
        print("note: a fixed offset ignores daylight saving - check it is the offset of that day")
    for note in notes:
        print(note)
    if len(alarms) > 1:
        print("note: Outlook keeps only the first reminder")
    if args.open:
        try:
            print(f"opened with: {open_file(path)} - the calendar app shows the event")
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"could not open it ({exc}); the user can open or import the file by hand")
    return 0


if __name__ == "__main__":
    sys.exit(main())
