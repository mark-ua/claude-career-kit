#!/usr/bin/env python3
"""Tell Claude when a career-kit skill changed on disk after this session loaded it.

Claude Code runs this script as a hook, on UserPromptSubmit and on SessionStart. It reads
the hook's JSON from stdin, opens the session transcript named there, and for every kit
skill compares its text (SKILL.md and references/*.md) with the moment the session last
invoked that skill - through the Skill tool or a typed `/career-...` command. When a
skill's text changed after its last invocation, the script prints one short notice and
Claude Code adds it to the conversation, so Claude re-invokes the skill and follows the
new text. Otherwise it prints nothing and adds nothing to the conversation.

Why: Claude Code reloads edited skills for *new* invocations, but the copy of a skill that
was invoked earlier stays in the conversation as it was, and compaction restores that old
copy. After `git pull` or an unzip over the kit, an open session would keep following the
old rules without noticing.

How a change is told: by the files' modification times, and by their content. Each run
remembers a hash of every skill text it saw (in the per-session cache), so a file written
anew with the same text (an unzip over the kit, a `touch`) is no change when that text was
already there before the invocation, and a file whose text differs from what the previous
run saw after the invocation is a change even when the archive gave it an old date. A
change found either way is reported on every prompt until the skill is invoked again. What
is missed: a change made in the very turn that invoked the skill, between two runs.

Guarantees:
- it never blocks a prompt: the exit code is always 0, and any error only makes it silent;
- it reads the hook's JSON as UTF-8, whatever the code page of a Windows console is;
- it reads nothing but skill names and timestamps from the transcript (plus a hash of its
  first line, to tell transcripts apart), and it writes only a small cache (transcript
  offset, those timestamps, and hashes of the kit's own skill texts) under the system temp
  folder, so a long transcript is scanned once, not on every prompt;
- a false alarm is cheap: re-invoking a skill whose text did not really change only adds
  an "already loaded" note.

Hook configuration, in `.claude/settings.json` of the kit folder (the kit ships it) or in
the user's own settings. Claude Code runs the command in sh, or in Git Bash on Windows;
`py -3` is the fallback where `python3` is not on the path. A hook that ends with code 2 blocks
the prompt, and any other error shows on every prompt, so the command does nothing when this
script is not there, is silent when there is no Python, and always ends with 0:

    {
      "hooks": {
        "UserPromptSubmit": [{"hooks": [{"type": "command", "timeout": 10,
          "command": "f=\\"$CLAUDE_PROJECT_DIR/.claude/skills/career-kit-share/scripts/kit_freshness.py\\"; [ -n \\"$KIT_FRESHNESS_DEBUG\\" ] || exec 2>/dev/null; [ -f \\"$f\\" ] && { python3 \\"$f\\" || py -3 \\"$f\\"; }; exit 0"}]}],
        "SessionStart": [{"matcher": "compact|resume", "hooks": [{"type": "command", "timeout": 10,
          "command": "f=\\"$CLAUDE_PROJECT_DIR/.claude/skills/career-kit-share/scripts/kit_freshness.py\\"; [ -n \\"$KIT_FRESHNESS_DEBUG\\" ] || exec 2>/dev/null; [ -f \\"$f\\" ] && { python3 \\"$f\\" || py -3 \\"$f\\"; }; exit 0"}]}]
      }
    }

Manual run, for a look at what it would say:
    python3 kit_freshness.py --transcript <session.jsonl> --project <kit folder> --debug < /dev/null
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):          # Windows consoles are often cp1252/cp866
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

COMMAND_RE = re.compile(r"<command-name>/?([A-Za-z0-9_.:-]+)</command-name>")
SLACK_SECONDS = 1.0     # the transcript clock and file mtimes are not the same clock
PROBE_LINES = 50        # how far into the transcript to look for its first timestamp
HEAD_BYTES = 512        # the transcript's first line (up to this much) identifies it in the cache
MAX_NAMED_FILES = 3     # files named per skill in the notice
MAX_NOTICE = 1500       # characters; Claude Code caps hook output at 10,000


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Tell Claude when a career-kit skill changed on disk after "
                                                 "this session loaded it (a Claude Code hook).")
    parser.add_argument("--transcript", help="the session transcript (default: transcript_path from the hook input)")
    parser.add_argument("--project", help="the kit folder (default: $CLAUDE_PROJECT_DIR, then cwd from the hook input)")
    parser.add_argument("--skills", help="the skills folder (default: <project>/.claude/skills)")
    parser.add_argument("--cache-dir", help="where the per-session scan cache lives (default: the system temp folder)")
    parser.add_argument("--no-cache", action="store_true",
                        help="scan the whole transcript every time and judge by file dates only")
    parser.add_argument("--debug", action="store_true", help="say on stderr what was decided (also KIT_FRESHNESS_DEBUG=1)")
    args = parser.parse_args(argv)
    if os.environ.get("KIT_FRESHNESS_DEBUG"):
        args.debug = True
    return args


def log(args, message):
    if args.debug:
        print(f"kit_freshness: {message}", file=sys.stderr)


def read_hook_input():
    """The JSON Claude Code pipes into a hook; {} when there is none or it is not JSON. It is UTF-8;
    read as text it would be decoded with the console's code page, and a path with Cyrillic or
    accented letters would name no file."""
    stream = sys.stdin
    if stream is None or stream.closed:
        return {}
    try:
        if stream.isatty():
            return {}
        raw = getattr(stream, "buffer", stream).read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8-sig", "replace")
    except (OSError, ValueError):
        return {}
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def parse_timestamp(value):
    """Epoch seconds from the transcript's ISO 8601 timestamp, or None. Python 3.10's
    fromisoformat takes no 'Z', so it is spelled out first."""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def skill_name(raw):
    """`career-apply`, `/career-apply`, `plugin:career-apply` -> `career-apply`; None when empty."""
    if not isinstance(raw, str):
        return None
    words = raw.strip().lstrip("/").split()
    if not words:
        return None
    return words[0].rsplit(":", 1)[-1] or None


def kit_skills(skills_dir: Path):
    """The kit's skills as (name, folder): the list in kit.json, else every career-* folder."""
    names = None
    kit_file = skills_dir / "career-kit-share" / "kit.json"
    try:
        listed = json.loads(kit_file.read_text(encoding="utf-8")).get("skills")
        if isinstance(listed, list):
            names = [n for n in listed if isinstance(n, str)]
    except (OSError, ValueError, AttributeError):
        names = None
    if names is None:
        names = sorted(p.name for p in skills_dir.glob("career-*") if p.is_dir())
    return [(name, skills_dir / name) for name in names if (skills_dir / name / "SKILL.md").is_file()]


def skill_texts(skill_dir: Path):
    """The files whose text Claude keeps in the conversation: SKILL.md and references/*.md."""
    files = [skill_dir / "SKILL.md"]
    references = skill_dir / "references"
    if references.is_dir():
        files.extend(p for p in sorted(references.rglob("*.md")) if p.is_file())
    return [p for p in files if mtime(p) is not None]


def mtime(path: Path):
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def digests(files, folder: Path):
    """{relative path: sha1 of the content} of a skill's texts; a file that cannot be read is left out."""
    out = {}
    for path in files:
        try:
            out[path.relative_to(folder).as_posix()] = hashlib.sha1(path.read_bytes(), usedforsecurity=False).hexdigest()
        except OSError:
            continue
    return out


def first_timestamp(transcript: Path):
    """When the session began: the first timestamp in the transcript, or None."""
    with transcript.open("rb") as handle:
        for _ in range(PROBE_LINES):
            line = handle.readline()
            if not line:
                break
            if b'"timestamp"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            moment = parse_timestamp(entry.get("timestamp")) if isinstance(entry, dict) else None
            if moment is not None:
                return moment
    return None


def transcript_head(transcript: Path):
    """Identifies the transcript in the cache: its first line, which an append-only file never changes."""
    with transcript.open("rb") as handle:
        return hashlib.sha1(handle.readline()[:HEAD_BYTES], usedforsecurity=False).hexdigest()


def entry_invocations(line: bytes):
    """(skill, epoch) for every kit skill this transcript line invokes in the main conversation."""
    try:
        entry = json.loads(line)
    except ValueError:
        return []
    if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant") or entry.get("isSidechain"):
        return []
    moment = parse_timestamp(entry.get("timestamp"))
    if moment is None:
        return []
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    found = []
    if entry["type"] == "assistant":
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") == "Skill":
                tool_input = item.get("input")
                name = skill_name(tool_input.get("skill")) if isinstance(tool_input, dict) else None
                if name:
                    found.append((name, moment))
    else:
        if isinstance(content, str):
            texts = [content]
        elif isinstance(content, list):
            texts = [item.get("text") for item in content if isinstance(item, dict) and item.get("type") == "text"]
        else:
            texts = []
        for text in texts:
            for match in COMMAND_RE.finditer(text or ""):
                name = skill_name(match.group(1))
                if name:
                    found.append((name, moment))
    return found


def scan_invocations(transcript: Path, offset: int, last: dict):
    """Read the transcript from `offset`; return (last invocation per skill, new offset).

    An unfinished last line (still being written) is left for the next run."""
    with transcript.open("rb") as handle:
        handle.seek(offset)
        position = offset
        while True:
            line = handle.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                break
            position += len(line)
            if b'"Skill"' not in line and b"<command-name>" not in line:
                continue
            for name, moment in entry_invocations(line):
                if moment > last.get(name, 0.0):
                    last[name] = moment
    return last, position


def cache_file(args, session_id, transcript: Path):
    folder = Path(args.cache_dir) if args.cache_dir else Path(tempfile.gettempdir()) / "career-kit-freshness"
    key = re.sub(r"[^A-Za-z0-9_-]", "", str(session_id or ""))[:64]
    if not key:
        key = hashlib.sha1(str(transcript).encode("utf-8", "replace"), usedforsecurity=False).hexdigest()[:16]
    return folder / f"{key}.json"


def own_folder(folder: Path):
    """True when the cache folder is there and no other account can write to it. In a temp folder that several people
    share, somebody else may have made a folder of this name first, and what stands in it would reach the notice."""
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not hasattr(os, "getuid"):             # Windows: every user has a temp folder of their own
            return True
        info = os.lstat(folder)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022


def load_cache(path: Path, transcript: Path, head: str):
    """What earlier runs of this session found, or None when the cache is missing, foreign or damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("transcript") != str(transcript) or data.get("head") != head:
        return None
    offset, last, texts = data.get("offset"), data.get("last"), data.get("texts", {})
    if not isinstance(offset, int) or offset < 0 or not isinstance(last, dict) or not isinstance(texts, dict):
        return None
    try:
        if offset > transcript.stat().st_size:
            return None
    except OSError:
        return None
    seen = {}
    for name, record in texts.items():
        if (isinstance(name, str) and isinstance(record, dict) and isinstance(record.get("files"), dict)
                and all(isinstance(k, str) and isinstance(v, str) for k, v in record["files"].items())
                and isinstance(record.get("first"), (int, float)) and isinstance(record.get("last"), (int, float))):
            seen[name] = {"files": dict(record["files"]), "first": float(record["first"]), "last": float(record["last"])}
            pending = record.get("pending")
            if (isinstance(pending, dict) and isinstance(pending.get("files"), list)
                    and isinstance(pending.get("invoked"), (int, float))):
                seen[name]["pending"] = {"files": [f if re.fullmatch(r"[\w./-]+", f) else "another file"
                                                   for f in pending["files"] if isinstance(f, str)],
                                         "invoked": float(pending["invoked"])}
    return {"offset": offset, "texts": seen,
            "last": {k: float(v) for k, v in last.items() if isinstance(k, str) and isinstance(v, (int, float))}}


def save_cache(path: Path, transcript: Path, head: str, offset: int, last: dict, texts: dict):
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = path.with_name(path.name + f".{os.getpid()}.tmp")
        temp.write_text(json.dumps({"transcript": str(transcript), "head": head, "offset": offset, "last": last,
                                    "texts": texts}), encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        pass


def remember(seen: dict, current: dict, now: float):
    """The skill texts as this run saw them: the same record seen again, or a new one when the text changed."""
    out = {}
    for name, files in current.items():
        old = seen.get(name)
        if old and old["files"] == files:
            out[name] = {"files": files, "first": old["first"], "last": now}
        else:
            out[name] = {"files": files, "first": now, "last": now}
    return out


def changed_files(folder: Path, files, current: dict, old, invoked: float):
    """The skill's text files that changed after the session invoked it at `invoked` (epoch seconds).

    Judged by modification times, corrected by the content earlier runs saw (`old`: files, first and
    last time seen): the same text as before the invocation is no change, whatever its date; a text
    that differs from what the last run saw after the invocation is a change, whatever its date, and
    so is a reference file that disappeared."""
    by_date = [p.relative_to(folder).as_posix() for p in files if (mtime(p) or 0.0) > invoked + SLACK_SECONDS]
    if old is None:
        return by_date
    if old["files"] == current:
        return [] if old["first"] <= invoked + SLACK_SECONDS else by_date
    if invoked <= old["last"] + SLACK_SECONDS:
        differing = {rel for rel, digest in current.items() if old["files"].get(rel) != digest}
        removed = {rel for rel in old["files"] if rel not in current}
        return sorted(set(by_date) | differing | removed)
    return by_date


def still_pending(old, current: dict, invoked: float):
    """The files an earlier run judged changed, when that verdict still stands: the text is as it was
    then, and the skill has not been invoked since. Keeps the notice alive over prompts spent on other
    things and over a compaction, until the skill is really re-read."""
    pending = old.get("pending") if old else None
    if pending and old["files"] == current and invoked <= pending["invoked"] + SLACK_SECONDS:
        return pending["files"]
    return []


def notice(stale):
    """One short paragraph for Claude; `stale` is [(skill, [changed files])]."""
    parts = []
    for name, files in stale:
        shown = ", ".join(files[:MAX_NAMED_FILES])
        if len(files) > MAX_NAMED_FILES:
            shown += f" and {len(files) - MAX_NAMED_FILES} more"
        parts.append(f"{name} ({shown})")
    if len(stale) == 1:
        text = (f"Career kit: the skill {parts[0]} changed on disk after this session last loaded it, so the copy "
                "in your context is out of date. Before following its rules, invoke the Skill tool for it again "
                "and follow only the newest copy.")
    else:
        text = (f"Career kit: the skills {'; '.join(parts)} changed on disk after this session last loaded them, "
                "so the copies in your context are out of date. Before following their rules, invoke the Skill "
                "tool for each of them again and follow only the newest copies.")
    if len(text) > MAX_NOTICE:
        text = text[: MAX_NOTICE - 3] + "..."
    return text


def run(args):
    data = read_hook_input()
    transcript = Path(args.transcript or data.get("transcript_path") or "")
    project = args.project or os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
    skills_dir = Path(args.skills) if args.skills else Path(project) / ".claude" / "skills"
    if not transcript.is_file():
        log(args, f"no transcript at {transcript!s}; nothing to compare")
        return 0
    if not skills_dir.is_dir():
        log(args, f"no skills folder at {skills_dir}; nothing to compare")
        return 0

    skills = kit_skills(skills_dir)
    texts = {name: skill_texts(folder) for name, folder in skills}
    newest = max((mtime(p) for files in texts.values() for p in files), default=None)
    if newest is None:
        log(args, "no kit skills found")
        return 0
    current = {name: digests(texts[name], folder) for name, folder in skills}

    now = time.time()
    head = transcript_head(transcript)
    cache_path = None if args.no_cache else cache_file(args, data.get("session_id"), transcript)
    if cache_path and not own_folder(cache_path.parent):
        log(args, f"{cache_path.parent} cannot be used, or another account can write to it; working without a cache")
        cache_path = None
    cache = load_cache(cache_path, transcript, head) if cache_path else None
    seen = cache["texts"] if cache else {}
    offset, last = (cache["offset"], dict(cache["last"])) if cache else (0, {})
    text_changed = sorted(name for name, files in current.items() if name in seen and seen[name]["files"] != files)
    pending = sorted(name for name, record in seen.items() if record.get("pending"))

    started = first_timestamp(transcript)
    if started is not None and newest <= started + SLACK_SECONDS and not text_changed and not pending:
        log(args, "no skill text is newer than the session start; transcript not scanned")
        if cache_path:
            save_cache(cache_path, transcript, head, offset, last, remember(seen, current, now))
        return 0

    last, offset = scan_invocations(transcript, offset, last)
    records = remember(seen, current, now)
    stale = []
    for name, folder in skills:
        invoked = last.get(name)
        if invoked is None:
            continue
        old = seen.get(name)
        changed = sorted(set(changed_files(folder, texts[name], current[name], old, invoked))
                         | set(still_pending(old, current[name], invoked)))
        if changed:
            stale.append((name, changed))
            records[name]["pending"] = {"files": changed, "invoked": invoked}
    if cache_path:
        save_cache(cache_path, transcript, head, offset, last, records)
    log(args, f"invoked: {sorted(last)}; text changed since last run: {text_changed}; "
              f"pending before: {pending}; stale: {[n for n, _ in stale]}")
    if stale:
        print(notice(stale))
    return 0


def main(argv=None):
    try:
        args = parse_args(argv)
    except SystemExit:               # an unknown option: a hook must never break the session
        return 0
    try:
        return run(args)
    except Exception as exc:         # same here: any error only makes the hook silent
        log(args, f"error, staying silent: {exc!r}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
