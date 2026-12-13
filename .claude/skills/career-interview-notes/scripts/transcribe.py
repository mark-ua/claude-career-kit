#!/usr/bin/env python3
"""Turns a recorded interview into a transcript with speakers, locally, with whisper.cpp.

Usage (from the project root):
    python3 transcribe.py <recording dir> [--language auto|en|de|es|...] [--model <ggml .bin>]
    python3 transcribe.py --mixed <audio file> --out <dir> [--language ...]

<recording dir> is what recorder.py wrote: mic.wav (the user) and system.wav (the other
side), both 16 kHz mono. --mixed takes one file from another recorder (Zoom, OBS, a phone):
no speaker labels then; a non-WAV or non-16 kHz file is converted with ffmpeg when it is
installed.

Output in the recording dir: transcript.md (one line per utterance, "[hh:mm:ss] Me:" /
"Interviewer:"), transcript.json (the same with milliseconds) and whisper/ (raw whisper
output). Nothing leaves the machine: the model runs here.

Silence is cut out of each channel before whisper sees it (an energy-based voice detector),
because whisper invents text on long silences; the timestamps are mapped back afterwards.
The time of a line is the time of its first words.

A recorder that was killed leaves mic.wav and system.wav without their final length (and no
meta.json): they are read by their size, so the audio that reached the disk is not lost.

Needs whisper-cli (`brew install whisper.cpp`) and a model in ~/.cache/career-kit/whisper
(or CAREER_KIT_CACHE/whisper, or --model). Exit code 0 = fine, 1 = failed.
"""
import argparse
import array
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.dont_write_bytecode = True
for _stream in (sys.stdout, sys.stderr):          # Windows consoles and pipes are often cp1252
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        pass

CACHE = Path(os.environ.get("CAREER_KIT_CACHE", Path.home() / ".cache" / "career-kit"))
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


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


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
    with tempfile.TemporaryDirectory(prefix="career-kit-audio-") as tmp:      # the copy does not outlive this run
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
        s, e = max(0.0, s - PAD), min(total, e + PAD)
        if merged and s - merged[-1][1] < MERGE_GAP:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(s, e) for s, e in merged if e - s >= MIN_REGION + 2 * PAD]      # each region carries PAD twice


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


def run_whisper(cli, model, wav, prefix, language, threads, log):
    cmd = [cli, "-m", str(model), "-f", str(wav), "-l", language, "-t", str(threads), "-oj", "-of", str(prefix), "-np"]
    log.write(" ".join(cmd) + "\n")
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")   # its text is UTF-8
    log.write(run.stdout + run.stderr + "\n")
    if run.returncode != 0:
        fail(f"whisper-cli failed on {wav.name}:\n{run.stderr.strip() or run.stdout.strip()}")
    try:
        data = json.loads(Path(str(prefix) + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"cannot read whisper output for {wav.name}: {exc}")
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
        return chunks[0][2]
    cs, ce, orig = chunks[-1]
    return orig + ce - cs


def map_back(segments, chunks):
    """Condensed-time segments to original time: [(start_ms, end_ms, text)]."""
    out = []
    for start_ms, end_ms, text in segments:
        start = original_time(start_ms / 1000, chunks, True)
        end = max(start, original_time(end_ms / 1000, chunks, False))
        out.append((int(round(start * 1000)), int(round(end * 1000)), text))
    return out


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
    with tempfile.TemporaryDirectory(prefix="career-kit-speech-") as tmp:     # this copy of the speech
        cwav = Path(tmp) / f"{name}-speech.wav"                               # does not outlive the run
        write_wav(cwav, condensed)
        segments, lang = run_whisper(cli, model, cwav, workdir / name, language, threads, log)
    print(f"{name}: whisper done in {time.time() - t0:.0f} s, language {lang}, {len(segments)} segments")
    return [(s, e, text, label) for s, e, text in map_back(segments, chunks)], lang, duration


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", nargs="?", help="folder with mic.wav and system.wav from recorder.py")
    ap.add_argument("--mixed", help="one audio file with both sides (no speaker labels)")
    ap.add_argument("--out", help="output folder for --mixed (default: next to the file)")
    ap.add_argument("--language", default="auto", help="whisper language code or auto (default)")
    ap.add_argument("--model", help="path to a ggml whisper model")
    ap.add_argument("--threads", type=int, default=max(2, min(8, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--me", default="Me", help="label for the microphone side")
    ap.add_argument("--them", default="Interviewer", help="label for the system audio side")
    args = ap.parse_args()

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
        out = Path(args.recording).expanduser()
        mic, system = out / "mic.wav", out / "system.wav"
        if not mic.is_file() or not system.is_file():
            fail(f"{out} has no mic.wav and system.wav (is the recorder still running? `recorder.py stop`)")
        channels = [("mic", args.me, mic), ("system", args.them, system)]
    else:
        ap.error("give a recording folder or --mixed <file>")

    out.mkdir(parents=True, exist_ok=True)
    workdir = out / "whisper"
    workdir.mkdir(exist_ok=True)
    meta = {}
    try:
        meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass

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

    started = meta.get("started", "")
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
    (out / "transcript.md").write_text("\n".join(header + body).strip() + "\n", encoding="utf-8")
    (out / "transcript.json").write_text(json.dumps({
        "started": started, "duration_seconds": int(duration), "model": model.name, "languages": languages,
        "utterances": [{"start_ms": s, "end_ms": e, "speaker": label or None, "text": text} for s, e, text, label in lines],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written: {out / 'transcript.md'} ({len(lines)} utterances)")


if __name__ == "__main__":
    main()
