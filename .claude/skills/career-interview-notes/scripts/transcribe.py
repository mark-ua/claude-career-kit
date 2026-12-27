#!/usr/bin/env python3
"""Turns a recorded interview into a transcript with speakers, locally, with whisper.cpp.

Usage (from the project root):
    python3 transcribe.py <recording dir> [--out <dir>] [--language auto|en|de|es|...] [--model <ggml .bin>]
    python3 transcribe.py --mixed <audio file> --out <dir> [--language ...]

<recording dir> is what recorder.py wrote: mic.wav (the user) and system.wav (the other
side), both 16 kHz mono. --mixed takes one file from another recorder (Zoom, OBS, a phone):
no speaker labels then; a non-WAV or non-16 kHz file is converted with ffmpeg when it is
installed.

Output in the recording dir, or in --out: transcript.md (one line per utterance, "[hh:mm:ss] Me:"
/ "Interviewer:"), transcript.json (the same with milliseconds) and whisper/ (raw whisper
output). Nothing leaves the machine: the model runs here.

Silence is cut out of each channel before whisper sees it (an energy-based voice detector),
because whisper invents text on long silences; the timestamps are mapped back afterwards.
The time of a line is the time of its first words. The copy of the speech that whisper reads
lies in the system's temp folder and is removed when the run ends or is stopped; what a killed
run left there is removed by a later run, after a day.

A second run on the same recording replaces its transcript, as long as nobody has touched it.
A transcript that was corrected by hand, that is from another recording or from a version before
2.19 (it does not say which), or a file of that name that this script did not write is never
written over: the run stops before whisper starts, names the file and asks for --out <new folder>.
transcript.json holds the SHA-256 of each audio file and of the text that was written.

A recorder that was killed leaves mic.wav and system.wav without their final length (and no
meta.json): they are read by their size, so the audio that reached the disk is not lost.

Needs whisper-cli (`brew install whisper.cpp`) and a model in ~/.cache/career-kit/whisper
(or CAREER_KIT_CACHE/whisper, or --model). Exit code 0 = fine, 1 = failed.
"""
import argparse
import array
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

try:
    import fcntl
except ImportError:                               # Windows, where the kit's recorder does not run
    fcntl = None

sys.dont_write_bytecode = True
for _stream in (sys.stdout, sys.stderr):          # Windows consoles and pipes are often cp1252
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass


def cache_folder():
    """CAREER_KIT_CACHE as an absolute path (recorder.py does the same); an empty value counts as not set."""
    value = os.environ.get("CAREER_KIT_CACHE", "")
    if value.strip():
        return Path(os.path.abspath(os.path.expanduser(value)))
    return Path.home() / ".cache" / "career-kit"


CACHE = cache_folder()
MODELS = CACHE / "whisper"
MODEL_NAMES = ("ggml-large-v3-turbo.bin", "ggml-large-v3-turbo-q5_0.bin", "ggml-medium.bin", "ggml-small.bin")
RATE = 16000
WAV_HEADER = 44                   # bytes of the plain header the kit's recorder writes
RECORDER_FORMAT = struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)   # PCM, mono, 16 kHz, 16 bit
CHUNK_ID = re.compile(rb"[A-Za-z_][A-Za-z0-9_ ]{3}")
FRAME = int(RATE * 0.03)          # 30 ms analysis frames
PAD = 0.35                        # seconds kept around speech
MERGE_GAP = 0.8                   # speech regions closer than this become one
MIN_REGION = 0.15                 # a shorter burst is a click; a "yes" or a "no" is longer
JOIN_SILENCE = 0.7                # silence put between regions in the condensed file
EARLY = 0.4                       # whisper may end a segment, and start the next, this much before the speech ends
CHANGED = "was changed after this script wrote it, so it may hold corrections"
TEMP_PREFIXES = ("career-kit-speech-", "career-kit-audio-")         # folders in the system's temp folder
TEMP_NAME = re.compile("(?:" + "|".join(TEMP_PREFIXES) + r")[a-z0-9_]{8}")      # as tempfile names them
LEFT_BEHIND = 24 * 3600           # seconds; a run does not take a day, so an older folder is nobody's
# Country codes that are taken for language codes. Only codes that whisper does not know are here:
# "ca", "si" or "be" are languages for it (Catalan, Sinhala, Belarusian).
NOT_A_LANGUAGE = {
    "ua": "uk (Ukrainian)", "us": "en (English)", "gb": "en (English)", "ie": "en (English)", "nz": "en (English)",
    "cz": "cs (Czech)", "jp": "ja (Japanese)", "cn": "zh (Chinese)", "tw": "zh (Chinese)", "hk": "zh (Chinese)",
    "dk": "da (Danish)", "se": "sv (Swedish)", "gr": "el (Greek)", "kr": "ko (Korean)", "at": "de (German)",
    "ch": "de (German), fr (French) or it (Italian)", "ee": "et (Estonian)", "rs": "sr (Serbian)", "il": "h" "e (Hebrew)",
    "ir": "fa (Persian)", "vn": "vi (Vietnamese)", "by": "be (Belarusian) or ru (Russian)", "ge": "ka (Georgian)",
    "kz": "kk (Kazakh) or ru (Russian)", "mx": "es (Spanish)"}


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def stopped(signum, _frame):
    """SIGTERM and SIGHUP (the Terminal window is closed) end Python at once and leave the copies of the
    speech in the temp folder: an exit unwinds the `with` blocks, which remove them and stop whisper."""
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)       # a second signal must not cut the cleaning short
    try:
        print("error: stopped from outside - when there is no line \"written:\" above, run it again", file=sys.stderr)
    except (OSError, RuntimeError):               # the terminal is gone, or it was printing just now
        pass
    sys.exit(128 + signum)


def clean_up_when_stopped():
    for name in ("SIGTERM", "SIGHUP"):            # Windows has no SIGHUP
        if hasattr(signal, name) and signal.getsignal(getattr(signal, name)) != signal.SIG_IGN:    # nohup stays nohup
            signal.signal(getattr(signal, name), stopped)


def remove_leftovers():
    """Removes the copies of speech that a run which was killed left in the temp folder: folders with
    this script's own names that belong to this user and are older than a day."""
    try:
        entries = list(os.scandir(tempfile.gettempdir()))
    except OSError:
        return
    for entry in entries:
        if not TEMP_NAME.fullmatch(entry.name):
            continue
        try:
            info = os.lstat(entry.path)
            if (not stat.S_ISDIR(info.st_mode) or time.time() - info.st_mtime < LEFT_BEHIND
                    or (hasattr(os, "getuid") and info.st_uid != os.getuid())):
                continue
            shutil.rmtree(entry.path)
            print(f"note: removed {entry.path} - speech that an earlier run left behind when it was killed")
        except OSError as exc:
            print(f"note: {entry.path} holds speech of an earlier run and cannot be removed ({exc}) - "
                  "remove it by hand")


def whisper_cli():
    for name in ("whisper-cli", "whisper-cpp"):
        path = shutil.which(name)
        if path:
            return path
    return None


def find_model(explicit):
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            fail(f"model not found: {p}")
        return p
    if MODELS.exists():
        for name in MODEL_NAMES:
            p = MODELS / name
            if p.is_file() and p.stat().st_size > 10_000_000:
                return p
        for p in sorted(MODELS.glob("ggml-*.bin")):
            if p.stat().st_size > 10_000_000:
                return p
    fail(f"no whisper model in {MODELS}: download one (for example ggml-large-v3-turbo-q5_0.bin from "
         "https://huggingface.co/ggerganov/whisper.cpp/tree/main) or pass --model")


def samples_from(raw):
    data = array.array("h")
    data.frombytes(raw[:len(raw) - len(raw) % 2])
    if sys.byteorder == "big":
        data.byteswap()
    return data


def read_recorder_file(path):
    """Samples of a file in the plain layout of the kit's recorder, read by the file's size and
    not by the length in its header - or None when the file is something else. A recorder that
    was killed leaves a header with the length of its last update (older builds: 44 zero bytes)
    and the audio behind it; nothing of that audio may be lost."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            head = f.read(WAV_HEADER)
            blank = size > WAV_HEADER and head == bytes(WAV_HEADER)
            plain = (len(head) == WAV_HEADER and head[:4] == b"RIFF" and head[8:16] == b"WAVEfmt "
                     and head[16:36] == RECORDER_FORMAT and head[36:40] == b"data")
            if not (blank or plain):
                return None
            declared = struct.unpack("<I", head[40:44])[0]
            if plain and 0 < declared < size - WAV_HEADER:
                f.seek(WAV_HEADER + declared + declared % 2)
                if CHUNK_ID.fullmatch(f.read(4)):  # another chunk after the audio ("LIST", "cue "): a file
                    return None                   # that some other program finished, not a cut-off recording
                f.seek(WAV_HEADER)
            data = samples_from(f.read())
    except OSError as exc:
        fail(f"cannot read {path}: {exc}")
    if blank or declared != size - WAV_HEADER:
        print(f"note: {path.name} was not closed by the recorder (it was killed, or it is still running) - "
              f"read by its size, {len(data) / RATE:.0f} s; the last seconds of the call may be missing")
    return data


def read_wav(path, converted=False):
    """16 kHz mono 16-bit samples as array('h'); converts other formats with ffmpeg if present."""
    path = Path(path)
    data = read_recorder_file(path)
    if data is not None:
        return data
    try:
        with wave.open(str(path), "rb") as w:
            if w.getnchannels() == 1 and w.getframerate() == RATE and w.getsampwidth() == 2:
                return samples_from(w.readframes(w.getnframes()))
    except (wave.Error, EOFError, OSError):       # not a WAV that this module reads: ffmpeg may know it
        pass
    if converted:
        fail(f"ffmpeg did not produce a 16 kHz mono 16-bit WAV from the audio ({path.name})")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        fail(f"{path.name} is not a 16 kHz mono 16-bit WAV and ffmpeg is not installed to convert it "
             "(`brew install ffmpeg`)")
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIXES[1]) as tmp:      # the copy does not outlive this run
        target = Path(tmp) / "converted.wav"
        run = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                              "-sample_fmt", "s16", str(target)], capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if run.returncode != 0:
            fail(f"ffmpeg could not convert {path.name}: {run.stderr.strip()}")
        return read_wav(target, converted=True)


def write_wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def frame_db(samples):
    """RMS level of each 30 ms frame in dBFS."""
    out = []
    n = len(samples)
    for i in range(0, n, FRAME):
        chunk = samples[i:i + FRAME]
        if not chunk:
            break
        acc = 0
        for v in chunk:
            acc += v * v
        rms = math.sqrt(acc / len(chunk)) / 32768
        out.append(20 * math.log10(rms) if rms > 1e-9 else -180.0)
    return out


def speech_regions(samples):
    """[(start_s, end_s)] of likely speech, padded and merged."""
    db = frame_db(samples)
    if not db:
        return []
    quiet = sorted(db)
    floor = quiet[max(0, int(len(quiet) * 0.2))]           # the 20th percentile is the room noise, but
    threshold = min(max(floor + 9.0, -48.0), -40.0)        # where speech fills a track, -40 dBFS is speech
    step = FRAME / RATE
    regions = []
    start = None
    for i, level in enumerate(db):
        if level > threshold:
            if start is None:
                start = i * step
            end = (i + 1) * step
        elif start is not None:
            regions.append((start, end))
            start = None
    if start is not None:
        regions.append((start, end))
    total = len(samples) / RATE
    merged = []
    for s, e in regions:
        s, e = s - PAD, e + PAD
        if merged and s - merged[-1][1] < MERGE_GAP:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    # Each region carries PAD twice; it is cut to the track only after its length was checked, or a
    # "yes" in the first or last moment of the track would count as a click.
    return [(max(0.0, s), min(total, e)) for s, e in merged if e - s >= MIN_REGION + 2 * PAD]


def condense(samples, regions):
    """Speech only, with short silences between regions. Returns (samples, chunk map)."""
    out = array.array("h")
    gap = array.array("h", bytes(int(JOIN_SILENCE * RATE) * 2))
    chunks = []                                    # (condensed_start_s, condensed_end_s, original_start_s)
    for s, e in regions:
        if out:
            out.extend(gap)
        cs = len(out) / RATE
        out.extend(samples[int(s * RATE):int(e * RATE)])
        chunks.append((cs, len(out) / RATE, s))
    return out, chunks


def last_words(run):
    """What a whisper-cli that wrote no result said last, without the option list it prints."""
    said = [line.rstrip() for line in re.split(r"(?m)^usage: ", run.stderr)[0].splitlines() if line.strip()]
    said = said or [line.rstrip() for line in run.stdout.splitlines() if line.strip()]
    return "\n".join(said[-6:]) or "(it said nothing)"


def read_result(path, wav_name):
    """The JSON that whisper-cli wrote. It can cut a letter of a non-Latin text in the middle, which
    leaves bytes that are not UTF-8: only those letters are lost, not the transcription."""
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        data = json.loads(text, strict=False)                # a bare control character in the text is no reason to stop
        broken = text.count("\ufffd") - raw.count("\ufffd".encode("utf-8"))
        if broken:
            print(f"note: {broken} place(s) in whisper's text for {wav_name} hold half a letter - they show as "
                  "\ufffd in the transcript; read the word from its context")
        return data
    except (OSError, ValueError) as exc:
        fail(f"cannot read whisper output for {wav_name}: {exc}")


def run_whisper(cli, model, wav, prefix, language, threads, log):
    cmd = [cli, "-m", str(model), "-f", str(wav), "-l", language, "-t", str(threads), "-oj", "-of", str(prefix), "-np"]
    log.write(" ".join(cmd) + "\n")
    result = Path(str(prefix) + ".json")
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")   # its text is UTF-8
    log.write(run.stdout + run.stderr + "\n")
    if run.returncode != 0:
        fail(f"whisper-cli failed on {wav.name}:\n{run.stderr.strip() or run.stdout.strip()}")
    if not result.is_file():
        fail(f"whisper-cli wrote no result for {wav.name} (language {language}, model {Path(model).name}). It said:\n"
             f"{last_words(run)}\nCheck the language (a whisper code such as en, de or uk, or auto) and the model, "
             "then run again")
    data = read_result(result, wav.name)
    segments = []
    for seg in data.get("transcription", []):
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        offs = seg.get("offsets") or {}
        segments.append((int(offs.get("from", 0)), int(offs.get("to", 0)), text))
    return segments, (data.get("result") or {}).get("language", language)


def original_time(t, chunks, start):
    """A time on the condensed track as a time of the recording. Each chunk is speech with a
    margin (PAD) on both sides. A start in the margin after a chunk's speech or in the silence
    put between two chunks belongs to the chunk that follows - its words are there (whisper
    starts a segment where the last one ended); an end in that silence or in the margin before
    a chunk's speech belongs to the chunk before."""
    if not chunks:
        return t
    if start:
        for cs, ce, orig in chunks:
            if t < ce - PAD:                      # the first chunk whose speech has not ended yet
                return orig + max(0.0, t - cs)
    else:
        for cs, ce, orig in reversed(chunks):
            if t > cs + PAD:                      # the last chunk whose speech has begun
                return orig + min(t, ce) - cs
    cs, ce, orig = chunks[-1 if start else 0]     # the last or first chunk may touch the track's edge: no margin there
    return orig + max(0.0, min(t, ce) - cs)


def starts_late(segments, k, chunks, taken):
    """The chunk that holds the words of segment <k> when whisper started it a little before the
    end of the speech in the chunk before, or None when its start can stand. Whisper's times are
    off by some 0.1-0.3 s and its segments touch, so an answer after a cut may begin with the
    last moment of the speech before the cut. <taken> says which chunks have a line already."""
    start, end = segments[k][0] / 1000, segments[k][1] / 1000
    for i, (cs, ce, _) in enumerate(chunks[:-1]):
        tail = ce - PAD - start                   # speech of this chunk that the segment covers
        if tail <= 0:
            continue
        if tail > EARLY or not (i in taken or start - (cs + PAD) > tail):
            return None                           # more than a moment, or this chunk's own first words
        nxt, nxt_end, _ = chunks[i + 1]
        if end - (nxt + PAD) > tail:              # a line of this chunk may itself end a moment too late
            return i + 1                          # it covers more of the next chunk's speech than of this one's
        # An answer as short as "Yes." can end early too, before its speech is reached - unless the
        # segment after this one is the line of that chunk.
        after = segments[k + 1] if k + 1 < len(segments) else None
        last = i + 2 >= len(chunks)
        theirs = after is not None and (last or after[1] / 1000 <= chunks[i + 2][0])
        return i + 1 if end > nxt_end - PAD - EARLY and not theirs else None
    return None


def map_back(segments, chunks):
    """Condensed-time segments to original time: [(start_ms, end_ms, text)]. The starts of one
    track never go back: whisper gives its segments in the order in which they were said."""
    out = []
    taken = set()                                 # the chunks that have a line
    before = 0.0
    for k, (start_ms, end_ms, text) in enumerate(segments):
        moved = starts_late(segments, k, chunks, taken)
        begin = start_ms / 1000 if moved is None else max(start_ms / 1000, chunks[moved][0])
        start = before = max(before, original_time(begin, chunks, True))
        end = max(start, original_time(end_ms / 1000, chunks, False))
        taken.update(i for i, (cs, ce, orig) in enumerate(chunks) if orig <= end and start < orig + ce - cs)
        out.append((int(round(start * 1000)), int(round(end * 1000)), text))
    return out


def still_recorded(path):
    """Whether the kit's recorder still writes this file: it holds a lock on it until it ends, however it ends."""
    try:
        with open(path, "rb") as f:
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)      # let go when the file is closed
    except BlockingIOError:
        return True
    except OSError:                               # a disk without locks; a file that cannot be read is named later
        pass
    return False


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def digest_of(path):
    """The same, or None when there is no such file."""
    try:
        return sha256_of(path)
    except FileNotFoundError:
        return None


def recording_of(channels):
    """What transcript.json says about where its text comes from: every recording folder has a mic.wav and a
    system.wav, so a file is known by its content. It may be moved or renamed."""
    try:
        return [{"file": path.name, "sha256": sha256_of(path)} for _, _, path in channels]
    except OSError as exc:
        fail(f"cannot read the audio: {exc}")


def as_written(data):
    """The text of a transcript.json, without what it says about itself."""
    return json.dumps({k: v for k, v in data.items() if k != "written"}, ensure_ascii=False, indent=1).encode("utf-8")


def not_ours(data, source):
    """Why the file that holds <data> (a transcript.json) stays as it is, or None when it is an earlier transcript of
    <source> and nobody has changed it since."""
    if not isinstance(data, dict) or not isinstance(data.get("utterances"), list):
        return "was not written by this script"
    made_from, written = data.get("source"), data.get("written")
    if not isinstance(made_from, list) or not isinstance(written, dict):
        return ("comes from a version before 2.19: it does not say which recording it is from, or whether somebody has "
                "corrected it")
    if [isinstance(m, dict) and m.get("sha256") for m in made_from] != [s["sha256"] for s in source]:
        return "is the transcript of another recording"
    if written.get("transcript.json") != hashlib.sha256(as_written(data)).hexdigest():
        return CHANGED
    return None


def foreign_file(out, channels, source, seen=None):
    """The first file in <out> that this run would write over or add to and that is not from an earlier
    run on the same recording, or that was changed since: (path, what it is), or None. <seen> gets the SHA-256 of
    each text that was looked at and may be replaced, for put()."""
    def text_of(path):
        return path.read_text(encoding="utf-8", errors="replace")

    data, seen = None, {} if seen is None else seen
    path = out / "transcript.json"
    try:
        if path.exists():
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8", errors="replace"))
            why = not_ours(data, source)
            if why:
                return path, why
            seen[path] = hashlib.sha256(raw).hexdigest()
        path = out / "transcript.md"
        if path.exists():
            if data is None:
                return path, "has no transcript.json that says it is from this recording"
            seen[path] = sha256_of(path)
            if data["written"].get("transcript.md") != seen[path]:
                return path, CHANGED
        path = out / "transcribe.log"
        if path.exists() and not re.match(r"\s*(== .* model .* language |$)", text_of(path)):
            return path, "is not a log of this script"
        path = out / "whisper"
        if path.exists() and not path.is_dir():
            return path, "is a file, and whisper's output needs a folder of that name"
        for name, _, _ in channels:
            path = out / "whisper" / f"{name}.json"
            text = text_of(path) if path.exists() else ""
            if text and '"transcription"' not in text and '"systeminfo"' not in text:
                return path, "is not whisper's output"
    except (OSError, ValueError) as exc:
        return path, f"cannot be read ({exc})"
    return None


class Edited(Exception):
    """Somebody has saved the file with this path in the moment in which this script replaces it."""


def remove(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:                               # Windows: a virus scanner looks at it just now
        pass


def rename(way, source, target):
    """os.replace() or os.rename(). On Windows a file that is open elsewhere for a moment is tried again."""
    for attempt in range(6 if os.name == "nt" else 1):
        if attempt:
            time.sleep(0.3)
        try:
            return way(source, target)
        except PermissionError as exc:
            held = exc
    raise held


def settle(source, path):
    """Give the file <source> the name <path>, unless a file is there: Edited. os.replace() would write over it."""
    if os.name != "nt":                           # there os.rename() refuses it
        try:
            os.link(source, path)
        except FileExistsError:
            raise Edited(path) from None
        except OSError:                           # exFAT, some network drives: a file has one name there; see put()
            if os.path.lexists(path):
                raise Edited(path) from None
        else:
            return remove(source)
    try:
        rename(os.rename, source, path)
    except FileExistsError:
        raise Edited(path) from None


def settle_back(source, path):
    """The same for a text that had this name before. An empty file there is no text: vim on macOS makes one when it does not
    find its file for a moment. It gets a second to become more."""
    for wait in [0.05] * 20 + [0]:
        try:
            return settle(source, path)
        except Edited:
            if digest_of(path) not in (None, hashlib.sha256(b"").hexdigest()):
                raise
        time.sleep(wait)
    rename(os.replace, source, path)


@contextlib.contextmanager
def unstopped():
    """Ctrl-C and a closed window (Windows has no signal for that one) take effect behind this block: nothing ends the run
    between two renamings."""
    waiting, before = [], {}
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            number = getattr(signal, name)
            before[number] = signal.signal(number, lambda got, _: waiting.append(got))
    try:
        yield
    finally:
        for number, handler in before.items():    # None: another library's own handler
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        for got in waiting:
            signal.raise_signal(got)


@unstopped()
def put(files, seen=None):
    """Write {path: bytes}: all of it beside the old files first, then into their place, so that a full disk costs nothing
    that is there. When one of them cannot be replaced (another program holds it open), the old files come back: the next run
    must find them as this script wrote them. A link stays a link, a file keeps its mode bits (not its Finder tags, nor a
    right for one person).

    <seen> holds the SHA-256 of the old texts that may go; without it any may go, and what cannot be written is an OSError.
    Somebody can save such a file after it was looked at. So it is looked at again when it lies aside, where an editor does not
    find it any more, and once more a moment after the new files have their names, for a program that had it open. If it has
    another text by then, or a new file stands in its place, nothing is written, the text of that person is where they saved
    it, and the answer is (path, why); the same when an old file cannot be replaced. No text is deleted that is neither this
    run's nor in <seen>: when it cannot have its name back, a line says where it is. What a program writes later still is lost
    when it has had the file open all the time, or emptied it and took more than a second to fill it again. A disk on which a file
    has one name only (exFAT, some network drives) knows no step that gives a name and never takes another file's, so there an old
    text stays as it is, and the answer says so."""
    run = os.urandom(4).hex()
    names = {path.resolve(): path for path in files}
    new, old, back = ({path: path.with_name(f".{path.name}.{run}.{end}") for path in names} for end in ("part", "old", "back"))
    aside, placed, left, now = [], [], {}, next(iter(names))

    def may_go(path, *known):
        try:
            return seen is None or digest_of(path) in (None, *known)
        except OSError:
            return False

    def look_again():
        for path, name in names.items():
            if not may_go(old[path], (seen or {}).get(name)):
                raise Edited(path)

    try:
        for now, name in names.items():
            with open(new[now], "wb") as f:
                f.write(files[name])
            if os.name != "nt":                   # there it would only be "read-only", and in the way
                with contextlib.suppress(OSError):         # no old file, or a disk without rights
                    shutil.copymode(now, new[now])
        if seen and os.name != "nt":
            for now in names:                     # one of them can be a link to a file on another disk
                try:
                    os.link(new[now], back[now])
                except OSError:
                    return names[now], "cannot be replaced safely on this disk, where a file has one name only"
                remove(back[now])
        for now, name in names.items():
            aside.append(now)
            try:
                rename(os.replace, now, old[now])
            except FileNotFoundError:
                if seen and name in seen:         # it was there: an editor that renames it first is in the middle of saving
                    raise Edited(now) from None
        look_again()
        for now in names:
            settle(new[now], now)
            placed.append(now)
        if seen and any(map(os.path.exists, old.values())):
            time.sleep(0.3)
            for path in placed:                   # saved over the new text in this moment: that text stays, the new one goes elsewhere
                if digest_of(path) != hashlib.sha256(files[names[path]]).hexdigest():
                    raise Edited(path)
            look_again()                          # last: what is written into an old file behind this look is gone with it
    except BaseException as exc:
        for path in aside:                        # a renaming needs no space
            mine, known = hashlib.sha256(files[names[path]]).hexdigest(), (seen or {}).get(names[path])
            try:
                if path in placed and digest_of(path) == mine:     # the new text goes again, unless somebody saves over it
                    rename(os.replace, path, back[path])
                    if digest_of(back[path]) == mine:
                        remove(back[path])
                    else:
                        settle_back(back[path], path)
                if old[path].exists():
                    settle_back(old[path], path)
            except (OSError, Edited) as why:      # Edited: what was saved just now stands there, and is the newest text
                for kept in (back[path], old[path]):
                    if isinstance(why, Edited) and may_go(kept, mine, known):
                        remove(kept)
                    elif kept.exists():
                        left[path] = kept
                        print(f"error: {kept} is the old {path.name}" + (
                            "" if may_go(kept, mine, known) else ", with what somebody has corrected in it: give it its name back, or compare it with the "
                            "file that has that name now"),
                            file=sys.stderr)
        if isinstance(exc, Edited):
            now = exc.args[0]
            return names[now], CHANGED + (f", and that text is in {left[now]} now" if now in left else "")
        if isinstance(exc, OSError) and seen is not None:
            return names[now], f"cannot be written ({exc})"
        raise
    finally:
        for part in new.values():
            remove(part)
    for kept in old.values():
        remove(kept)
    return None


def hms(ms):
    s = ms // 1000
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def transcribe_channel(name, label, wav_path, cli, model, language, threads, workdir, log):
    samples = read_wav(wav_path)
    duration = len(samples) / RATE
    regions = speech_regions(samples)
    speech = sum(e - s for s, e in regions)
    print(f"{name}: {duration / 60:.1f} min, speech about {speech / 60:.1f} min in {len(regions)} regions")
    if not regions:
        return [], None, duration
    condensed, chunks = condense(samples, regions)
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIXES[0]) as tmp:     # this copy of the speech
        cwav = Path(tmp) / f"{name}-speech.wav"                               # does not outlive the run
        write_wav(cwav, condensed)
        # whisper writes in there too: the text of an earlier run, or of one that works beside this one, must not pass
        # for the text of this recording
        segments, lang = run_whisper(cli, model, cwav, Path(tmp) / name, language, threads, log)
        try:
            put({workdir / f"{name}.json": (Path(tmp) / f"{name}.json").read_bytes()})
        except OSError as exc:                    # the transcript does not need it, and whisper may have worked for an hour
            print(f"note: whisper's own output cannot be kept ({exc})")
    print(f"{name}: whisper done in {time.time() - t0:.0f} s, language {lang}, {len(segments)} segments")
    return [(s, e, text, label) for s, e, text in map_back(segments, chunks)], lang, duration


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", nargs="?", help="folder with mic.wav and system.wav from recorder.py")
    ap.add_argument("--mixed", help="one audio file with both sides (no speaker labels)")
    ap.add_argument("--out", help="output folder (default: the recording folder, or next to the file of --mixed)")
    ap.add_argument("--language", default="auto", help="whisper language code or auto (default)")
    ap.add_argument("--model", help="path to a ggml whisper model")
    ap.add_argument("--threads", type=int, default=max(2, min(8, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--me", default="Me", help="label for the microphone side")
    ap.add_argument("--them", default="Interviewer", help="label for the system audio side")
    args = ap.parse_args()
    meant = NOT_A_LANGUAGE.get(args.language.strip().lower())
    if meant:
        fail(f"--language {args.language}: that is a country, not a language of whisper - use {meant}")

    clean_up_when_stopped()
    remove_leftovers()
    cli = whisper_cli()
    if not cli:
        fail("whisper-cli not found: `brew install whisper.cpp` (macOS) or build https://github.com/ggml-org/whisper.cpp")
    model = find_model(args.model)

    if args.mixed:
        src = Path(args.mixed).expanduser()
        if not src.is_file():
            fail(f"file not found: {src}")
        out = Path(args.out).expanduser() if args.out else src.parent
        channels = [("mixed", "", src)]
    elif args.recording:
        recording = Path(args.recording).expanduser()
        out = Path(args.out).expanduser() if args.out else recording
        mic, system = recording / "mic.wav", recording / "system.wav"
        if not mic.is_file() or not system.is_file():
            fail(f"{recording} has no mic.wav and system.wav (is the recorder still running? `recorder.py stop`)")
        channels = [("mic", args.me, mic), ("system", args.them, system)]
    else:
        ap.error("give a recording folder or --mixed <file>")

    for _, _, path in channels:
        if still_recorded(path):
            fail(f"the recorder still writes {path} - stop it first (`recorder.py stop --out {path.parent}`): a transcript of "
                 "half a call would stand in the way of the whole one")
    source = recording_of(channels)
    foreign = foreign_file(out, channels, source)
    if foreign:
        fail(f"{foreign[0]} {foreign[1]} - it is not written over. Give another folder: --out <new folder>")
    workdir = out / "whisper"
    try:
        workdir.mkdir(parents=True, exist_ok=True)
        open(out / "transcribe.log", "a", encoding="utf-8").close()
        probe = out / f".probe.{os.getpid()}.part"         # an old folder that is read-only now: said before whisper works
        with open(probe, "wb"):
            pass
        probe.unlink()
    except OSError as exc:
        fail(f"no transcript can be written into {out} ({exc}) - give another folder: --out <new folder>")
    meta = {}
    try:
        meta = json.loads(((out if args.mixed else recording) / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if not isinstance(meta, dict):                # some other program's meta.json next to a mixed file
        meta = {}

    lines = []
    languages = {}
    duration = 0.0
    with open(out / "transcribe.log", "a", encoding="utf-8") as log:
        log.write(f"\n== {time.strftime('%Y-%m-%d %H:%M:%S')} model {model.name} language {args.language}\n")
        for name, label, path in channels:
            segs, lang, dur = transcribe_channel(name, label, path, cli, model, args.language, args.threads, workdir, log)
            lines.extend(segs)
            languages[name] = lang
            duration = max(duration, dur)
    lines.sort(key=lambda x: (x[0], x[3]))

    started = meta.get("started")
    started = started if isinstance(started, str) else ""
    when = started and started[:16].replace("T", " ") + (" UTC" if started.endswith("Z") else "")   # the recorder's is UTC
    length = f"{int(duration // 60)} min {int(duration % 60)} s" if duration < 600 else f"{int(round(duration / 60))} min"
    speakers = ("one mixed track, speakers are not told apart" if args.mixed else
                "speakers by channel: microphone = " + args.me + ", system audio = " + args.them)
    header = [f"# Transcript{' - ' + when if when else ''}", "",
              f"Length {length} · model {model.name} · language " +
              (", ".join(f"{k}: {v}" for k, v in languages.items() if v) or "not detected") +
              " · " + speakers, ""]
    body = []
    last_label = None
    for s, e, text, label in lines:
        if label:
            if label != last_label and body:
                body.append("")
            body.append(f"**[{hms(s)}] {label}:** {text}")
        else:
            body.append(f"[{hms(s)}] {text}")
        last_label = label
    data = {"source": source, "started": started, "duration_seconds": int(duration), "model": model.name,
            "languages": languages,
            "utterances": [{"start_ms": s, "end_ms": e, "speaker": label or None, "text": text}
                           for s, e, text, label in lines]}
    markdown = ("\n".join(header + body).strip() + "\n").encode("utf-8")
    data["written"] = {"transcript.md": hashlib.sha256(markdown).hexdigest(),
                       "transcript.json": hashlib.sha256(as_written(data)).hexdigest()}
    texts = {"transcript.md": markdown, "transcript.json": json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")}
    with unstopped():                             # a stop waits for the line that says where the transcript is
        seen = {}
        changed = foreign_file(out, channels, source, seen) or put({out / name: text for name, text in texts.items()}, seen)
        if changed:                               # somebody corrected the old text while whisper worked, or saves it just now
            print(f"note: {changed[0]} {changed[1]} - the new transcript goes into a folder of its own")
            try:
                out = Path(tempfile.mkdtemp(prefix="transcript-", dir=out))
                put({out / name: text for name, text in texts.items()})
            except OSError as exc:
                with contextlib.suppress(OSError):
                    out.rmdir()                   # only an empty one
                fail(f"the transcript cannot be written ({exc}) - free some space, or run it again with another folder: --out "
                     "<new folder>")
        print(f"written: {out / 'transcript.md'} ({len(lines)} utterances)", flush=True)


if __name__ == "__main__":
    main()
