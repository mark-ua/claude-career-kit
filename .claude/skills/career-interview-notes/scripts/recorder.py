#!/usr/bin/env python3
"""Records an interview call on macOS: the microphone (the user) and the system audio (the
other side) into two 16 kHz WAV files, so the transcript knows who said what without any
voice training. Wraps interview_recorder.swift (a Core Audio process tap for the system
audio - no screen access - and AVAudioEngine for the microphone; macOS 14.2 or newer).

Usage (from the project root):
    python3 recorder.py setup                      build the recorder, check whisper and the model
    python3 recorder.py test [--seconds 6] [--say]  short recording into the cache; reports levels
    python3 recorder.py mics                       list microphones (uid, name)
    python3 recorder.py start --out <dir> [--mic <uid>] [--via-terminal]
    python3 recorder.py command --out <dir> [--mic <uid>]   print the start command for a terminal
    python3 recorder.py status --out <dir>
    python3 recorder.py stop --out <dir>

Files in <dir>: mic.wav, system.wav, meta.json (on stop), status.json (every 5 s while
recording), recorder.log, recorder.pid. The binary is built into ~/.cache/career-kit/bin
(override with CAREER_KIT_CACHE), not into the kit or career/ - a synced Documents folder
should not get binaries or models.

A recording cannot be repeated, so it is never written over: start refuses a folder that
holds a finished recording or any audio. A recorder that was killed leaves no meta.json,
but its audio stays in mic.wav and system.wav and transcribe.py reads it.

Permissions: macOS asks once for Microphone and for "System Audio Recording Only", and
grants them to the app that launches the recorder - the Claude desktop app when Claude
starts it, the terminal when the user runs the printed command there (`--via-terminal`
opens Terminal with it). status and stop work either way.

Exit code 0 = fine, 1 = something is missing or failed (the message says what to do).
Nothing here sends anything anywhere; the recording stays on this machine.
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True


def cache_folder():
    """CAREER_KIT_CACHE as an absolute path, because the start line is run in another folder and quotes
    a tilde (transcribe.py does the same); an empty value counts as not set."""
    value = os.environ.get("CAREER_KIT_CACHE", "")
    if value.strip():
        return Path(os.path.abspath(os.path.expanduser(value)))
    return Path.home() / ".cache" / "career-kit"


CACHE = cache_folder()
BIN = CACHE / "bin" / "interview-recorder"
BUILT_FROM = CACHE / "bin" / "interview-recorder.source-sha256"    # the source the binary was built from
SRC = Path(__file__).resolve().parent / "interview_recorder.swift"
MODELS = CACHE / "whisper"
MODEL_NAMES = ("ggml-large-v3-turbo.bin", "ggml-large-v3-turbo-q5_0.bin", "ggml-medium.bin", "ggml-small.bin")
MIN_MACOS = (14, 2)
RATE = 16000
AUDIO = ("mic.wav", "system.wav")
WAV_HEADER = 44                                   # bytes; a file of this size holds no audio
STATUS_EVERY = 5                                  # seconds between two status.json updates
PERMISSION_HINT = ("System Settings > Privacy & Security: Microphone, and Screen & System Audio Recording > "
                   "\"System Audio Recording Only\" - for the app that launched the recorder")


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def macos_version():
    if platform.system() != "Darwin":
        return None
    try:
        parts = [int(p) for p in platform.mac_ver()[0].split(".")[:2]]
        return tuple(parts + [0] * (2 - len(parts)))
    except (ValueError, IndexError):
        return None


def swiftc():
    path = shutil.which("swiftc")
    if path:
        return [path]
    try:
        out = subprocess.run(["xcrun", "--find", "swiftc"], capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return [out.stdout.strip()]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def require_macos():
    ver = macos_version()
    if ver is None:
        fail("the recorder runs on macOS only; on another system record the call with the meeting "
             "tool or OBS and give the file(s) to transcribe.py")
    if ver < MIN_MACOS:
        fail(f"macOS {MIN_MACOS[0]}.{MIN_MACOS[1]} or newer is needed for separate microphone and system audio "
             f"(this is macOS {ver[0]}.{ver[1]})")


def ensure_built(verbose=True):
    """Compiles the recorder when the binary is missing or was built from another source. File
    times cannot tell: a kit unpacked from a zip keeps the zip's times, older than a binary
    built before the update."""
    require_macos()
    digest = hashlib.sha256(SRC.read_bytes()).hexdigest()
    try:
        built = BUILT_FROM.read_text(encoding="utf-8").strip()
    except OSError:
        built = ""
    if BIN.exists() and built == digest:
        return
    compiler = swiftc()
    if not compiler:
        fail("swiftc not found: install the Command Line Tools with `xcode-select --install` "
             "(or Xcode), then run setup again")
    BIN.parent.mkdir(parents=True, exist_ok=True)
    if verbose:
        print(f"building {BIN} ...")
    run = subprocess.run(compiler + ["-O", "-swift-version", "5", "-parse-as-library", "-o", str(BIN), str(SRC)],
                         capture_output=True, text=True, timeout=600)
    if run.returncode != 0:
        fail("the recorder did not compile:\n" + (run.stderr or run.stdout))
    BUILT_FROM.write_text(digest + "\n", encoding="utf-8")
    if verbose:
        print("built.")


def whisper_cli():
    for name in ("whisper-cli", "whisper-cpp"):
        path = shutil.which(name)
        if path:
            return path
    return None


def model_path():
    if not MODELS.exists():
        return None
    for name in MODEL_NAMES:
        p = MODELS / name
        if p.exists() and p.stat().st_size > 10_000_000:
            return p
    for p in sorted(MODELS.glob("ggml-*.bin")):
        if p.stat().st_size > 10_000_000:
            return p
    return None


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    if os.name == "nt" or pid <= 0:               # on Windows os.kill(pid, 0) would end that process
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def is_recorder(pid):
    """True when <pid> is an interview recorder and not another program that got the number."""
    try:
        run = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return run.returncode == 0 and BIN.name[:16] in run.stdout       # ps may cut the name to 16 characters


def running_pid(out):
    """The pid of the recorder that writes into <out>, or None. recorder.pid outlives a recorder
    that was killed, and after a restart its number can belong to another program: that one is
    never taken for a recorder, and so never signalled."""
    try:
        pid = int((out / "recorder.pid").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return pid if pid_alive(pid) and is_recorder(pid) else None


def has_audio(out):
    """True when mic.wav or system.wav in <out> holds more than a header."""
    for name in AUDIO:
        try:
            if (out / name).stat().st_size > WAV_HEADER:
                return True
        except OSError:
            pass
    return False


def unfinished(out):
    return (f"the recorder is not running and did not finish this recording (no meta.json). What it "
            f"captured is in {out / AUDIO[0]} and {AUDIO[1]}: transcribe.py reads them as they are")


def status_age(status):
    """Seconds since the recorder last wrote status.json, or None when that cannot be told."""
    try:
        import datetime as dt
        stamp = dt.datetime.fromisoformat(str(status["updated"]).replace("Z", "+00:00"))
        return (dt.datetime.now(dt.timezone.utc) - stamp).total_seconds()
    except (KeyError, ValueError, TypeError):
        return None


def track_warnings(meta):
    """What a finished recording's meta.json says went wrong. An "error" is a file that could not be
    written: the recorder stopped there. A track much shorter than the recording means that part of its audio did not arrive: it
    stopped (a sound device that changed), or the Mac slept - the recorder's clock stops during
    a sleep, so a sleep is not filled with silence and only shows as a shorter track."""
    lines = []
    if meta.get("error"):
        lines.append(f"warning: the recorder stopped by itself, it could not write any further ({meta['error']}). What "
                     f"was said before is in {AUDIO[0]} and {AUDIO[1]}, the rest of the call is missing - tell the user, "
                     "and free space on the disk before recording again")
    try:
        total = float(meta.get("seconds") or 0)
    except (TypeError, ValueError):
        return lines
    for key, label in (("mic", "microphone"), ("system", "system audio")):
        part = meta.get(key) if isinstance(meta.get(key), dict) else {}
        try:
            got = int(part.get("frames", 0)) / RATE
        except (TypeError, ValueError):
            continue
        if total >= 30 and got < total - min(total * 0.1 + 5, 30):
            lines.append(f"warning: the {label} track is {got:.0f} s of a {total:.0f} s recording - part of its "
                         "audio did not arrive (the Mac slept, or a sound device changed?), and the times after "
                         "that point are early by as much. Listen to it before relying on the transcript")
    return lines


def levels_report(meta_or_status, said=False):
    mic = float(meta_or_status.get("mic_peak", 0))
    sysa = float(meta_or_status.get("system_peak", 0))
    lines = [f"mic peak {mic:.2f}", f"system peak {sysa:.2f}"]
    if mic < 0.02:
        lines.append("the microphone is silent: check the Microphone permission for the app that runs "
                     "this tool (System Settings > Privacy & Security > Microphone) and the input device "
                     "(`recorder.py mics`)")
    if said and sysa < 0.01:
        lines.append("no system audio was captured: check Screen & System Audio Recording for the app that "
                     "runs this tool, and that the sound goes to the speakers or headphones, not to a muted device")
    return lines


def cmd_setup(args):
    ensure_built()
    problems = []
    print(f"recorder: {BIN}")
    cli = whisper_cli()
    print(f"whisper-cli: {cli or 'not found'}")
    if not cli:
        problems.append("install whisper.cpp: `brew install whisper.cpp` (macOS), or build it from "
                        "https://github.com/ggml-org/whisper.cpp")
    model = model_path()
    print(f"model: {model or 'not found'}")
    if not model:
        problems.append(f"download a model into {MODELS} - for example "
                        "ggml-large-v3-turbo-q5_0.bin (about 570 MB) or ggml-large-v3-turbo.bin (about 1.6 GB) "
                        "from https://huggingface.co/ggerganov/whisper.cpp/tree/main - and tell the user first: "
                        "it is a download")
    if problems:
        print("\nto do:")
        for p in problems:
            print(f"- {p}")
        sys.exit(1)
    print("\nready: run `recorder.py test --say` once to grant the permissions and check the levels")


def cmd_mics(args):
    ensure_built(verbose=False)
    run = subprocess.run([str(BIN), "--list-mics"], capture_output=True, text=True, timeout=30)
    print(run.stdout.strip() or "(no microphones found)")
    if run.returncode != 0:
        print(run.stderr, file=sys.stderr)
        sys.exit(1)


def cmd_test(args):
    ensure_built(verbose=False)
    out = CACHE / "test" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(BIN), "--out", str(out), "--seconds", str(args.seconds)]
    if args.mic:
        cmd += ["--mic", args.mic]
    print(f"recording {args.seconds} s into {out} - say a few words" + (" (a test sentence will be played)" if args.say else ""))
    with open(out / "recorder.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=log)
        say = None
        if args.say:
            time.sleep(1.5)
            try:
                say = subprocess.Popen(["say", "-r", "170", "This is the system audio test for the interview recorder. One, two, three."])
            except OSError:
                print("`say` is not available; skipping the system audio test")
        try:
            proc.wait(timeout=args.seconds + 30)
        except subprocess.TimeoutExpired:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=15)
        if say:
            say.wait(timeout=30)
    log_text = (out / "recorder.log").read_text(encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print(log_text, file=sys.stderr)
        fail("the test recording failed (see the log above); grant the permissions it names and run the test again")
    meta = read_json(out / "meta.json") or {}
    status = read_json(out / "status.json") or {}
    mic_s = int(meta.get("mic", {}).get("frames", 0)) / RATE
    sys_s = int(meta.get("system", {}).get("frames", 0)) / RATE
    print(f"recorded: mic {mic_s:.1f} s ({meta.get('mic', {}).get('device', '?')}, {meta.get('mic', {}).get('input', '?')}), "
          f"system {sys_s:.1f} s ({meta.get('system', {}).get('input', '?')})")
    for line in levels_report(status, said=args.say):
        print(line)
    if mic_s < args.seconds * 0.5:
        fail("the microphone stream delivered almost nothing - permission or device problem (see above)")
    if sys_s < args.seconds * 0.5:
        fail("the system audio stream delivered almost nothing - permission problem (see above)")
    print(f"files kept for listening: {out}")


def shell_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def start_command(out, mic=None):
    """The shell command that starts the recorder for <out>, for a terminal."""
    cmd = f"{shell_quote(BIN)} --out {shell_quote(out)}"
    if mic:
        cmd += f" --mic {shell_quote(mic)}"
    return cmd + f" 2>&1 | tee -a {shell_quote(out / 'recorder.log')}"


def check_new_folder(out):
    """Refuses a folder that holds a recording; clears what a start that failed left there."""
    if running_pid(out):
        fail(f"a recorder is already running for {out} (recorder.pid)")
    if (out / "meta.json").exists():
        fail(f"{out / 'meta.json'} exists - this folder already holds a finished recording; use a new folder")
    if has_audio(out):
        fail(f"{out} already holds audio (mic.wav / system.wav) of a recording that did not finish cleanly - "
             "it is never written over; use a new folder, and transcribe.py reads the old one as it is")
    import fcntl                                  # not on Windows; start has checked for macOS before
    for name in AUDIO:                            # a recorder that is still starting locks its files first
        try:
            with open(out / name, "rb") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail(f"a recorder that is still starting holds {out / name} (a permission dialog may be waiting, "
                 "perhaps in Terminal) - let it start, or close it, before starting again")
        except OSError:
            pass
    for name in (*AUDIO, "recorder.pid", "status.json", "stop"):      # empty leftovers of a failed start
        try:
            (out / name).unlink()
        except OSError:
            pass


def wait_for_start(out, proc, seconds, hint):
    deadline = time.time() + seconds
    while time.time() < deadline:
        time.sleep(1)
        if proc is not None and proc.poll() is not None:
            print((out / "recorder.log").read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
            fail("the recorder stopped at once (see the log above). " + hint)
        if (out / "recorder.pid").exists():
            return
    if proc is not None:                          # it would start recording once the dialog is answered
        proc.terminate()                          # (its signal handlers come later: SIGTERM ends it here)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        fail(f"the recorder did not report a start within {seconds} s and was stopped, so nothing records - "
             f"look at {out / 'recorder.log'}; a permission dialog may have been waiting. " + hint)
    fail(f"the recorder did not report a start within {seconds} s - look at {out / 'recorder.log'}; "
         "a permission dialog may be waiting. " + hint)


def cmd_command(args):
    ensure_built(verbose=False)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    print(start_command(out, args.mic))


def cmd_start(args):
    require_macos()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    check_new_folder(out)
    ensure_built(verbose=False)
    if args.via_terminal:
        if platform.system() != "Darwin":
            fail("--via-terminal opens Terminal.app and works on macOS only")
        script = out / "start.command"
        script.write_text("#!/bin/zsh\n# started by career-interview-notes; closing this window stops the recording\n"
                          + start_command(out, args.mic) + "\n", encoding="utf-8")
        script.chmod(0o755)
        run = subprocess.run(["open", "-a", "Terminal", str(script)], capture_output=True, text=True)
        if run.returncode != 0:
            fail("could not open Terminal: " + run.stderr.strip())
        print("Terminal opened with the recorder; macOS may ask for Microphone and System Audio Recording for Terminal")
        wait_for_start(out, None, 120, "In Terminal, allow what macOS asks for and run the command again if it stopped.")
        print(f"recording started into {out} (owned by the Terminal window; `stop` works from here)")
    else:
        cmd = [str(BIN), "--out", str(out)]
        if args.mic:
            cmd += ["--mic", args.mic]
        with open(out / "recorder.log", "a", encoding="utf-8") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=log, start_new_session=True)
        wait_for_start(out, proc, 45, f"Either grant it ({PERMISSION_HINT}) or start from a terminal: "
                       "`recorder.py start --via-terminal ...` or paste the line from `recorder.py command ...`.")
        print(f"recording started (pid {proc.pid}) into {out}")
    print("check the levels in about 10 s with: recorder.py status --out <dir>")


def cmd_status(args):
    require_macos()
    out = Path(args.out).resolve()
    pid = running_pid(out)
    status = read_json(out / "status.json")
    if pid is None:
        meta = read_json(out / "meta.json")
        if isinstance(meta, dict):
            print(f"not running; recording finished: {meta.get('seconds')} s, stopped by {meta.get('stopped_by')}")
            for line in track_warnings(meta):
                print(line)
            return
        if has_audio(out):
            fail(unfinished(out))
        fail("no recorder is running for this folder and no recording is finished there")
    if not isinstance(status, dict):
        print(f"running (pid {pid}), no status yet")
        return
    el = int(status.get("elapsed_seconds", 0))
    print(f"running (pid {pid}): {el // 60:02d}:{el % 60:02d} recorded")
    for line in levels_report(status):
        print(line)
    age = status_age(status)
    if age is not None and age > 4 * STATUS_EVERY:
        print(f"warning: the recorder last reported {int(age)} s ago (it does so every {STATUS_EVERY} s) - "
              "it may be stuck, or the Mac slept; the levels above are that old")


def cmd_stop(args):
    require_macos()
    out = Path(args.out).resolve()
    pid = running_pid(out)
    if pid is None:
        meta = read_json(out / "meta.json")
        if isinstance(meta, dict):
            print(f"already stopped: {meta.get('seconds')} s")
            for line in track_warnings(meta):
                print(line)
            return
        if has_audio(out):
            fail(unfinished(out))
        fail("no recorder is running for this folder")
    (out / "stop").touch()
    deadline = time.time() + 20
    while time.time() < deadline and pid_alive(pid):
        time.sleep(0.5)
    if pid_alive(pid):
        os.kill(pid, signal.SIGINT)
        deadline = time.time() + 15
        while time.time() < deadline and pid_alive(pid):
            time.sleep(0.5)
    if pid_alive(pid):
        fail("the recorder did not stop; stop it by hand: kill " + str(pid))
    meta = read_json(out / "meta.json")
    if not isinstance(meta, dict):
        fail(f"the recorder stopped without writing meta.json - look at {out / 'recorder.log'}. What it captured "
             f"is in {AUDIO[0]} and {AUDIO[1]}: transcribe.py reads them as they are")
    print(f"stopped: {meta.get('seconds', '?')} s; mic {int(meta.get('mic', {}).get('frames', 0)) / RATE:.0f} s, "
          f"system {int(meta.get('system', {}).get('frames', 0)) / RATE:.0f} s -> {out}")
    for line in track_warnings(meta):
        print(line)
    print("next: transcribe.py " + str(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("mics")
    t = sub.add_parser("test")
    t.add_argument("--seconds", type=int, default=6)
    t.add_argument("--say", action="store_true", help="play a sentence through the speakers to test system audio")
    t.add_argument("--mic")
    s = sub.add_parser("start")
    s.add_argument("--out", required=True)
    s.add_argument("--mic")
    s.add_argument("--via-terminal", action="store_true", help="open Terminal.app with the start command (permissions go to Terminal)")
    c = sub.add_parser("command")
    c.add_argument("--out", required=True)
    c.add_argument("--mic")
    for name in ("status", "stop"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
    args = ap.parse_args()
    {"setup": cmd_setup, "mics": cmd_mics, "test": cmd_test, "start": cmd_start, "command": cmd_command,
     "status": cmd_status, "stop": cmd_stop}[args.cmd](args)


if __name__ == "__main__":
    main()
