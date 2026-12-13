"""recorder.py, round 3 review: what a start that fails or overlaps another start leaves
behind, when the recorder is built again, and what a killed recorder leaves for transcribe.py.

Nothing here records. The "recorder" in the start tests is a Python process that sleeps or
holds two empty WAV headers the way interview_recorder.swift holds its files (an exclusive
flock taken before macOS asks for permissions); recorder.py's functions are called
directly, and its clock is replaced so that a 45-second wait takes no time. The killed
recording comes from the recorder's own WAV writer, compiled with a small driver that
writes made-up samples, as in test_recorder_wav_writer."""
import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from _kit import child_env, load, run, script

RECORDER = script("career-interview-notes", "recorder.py")
SWIFT = script("career-interview-notes", "interview_recorder.swift")
TRANSCRIBE = script("career-interview-notes", "transcribe.py")
MAC = sys.platform == "darwin"
KILLED_DRIVER = r'''
@main
struct Driver {
    static func main() {
        do {
            let w = try WavWriter(url: URL(fileURLWithPath: CommandLine.arguments[1]), rate: 16000)
            w.write(Data(repeating: 3, count: 32000)); w.checkpoint()      // 1 s, then the 5-second update
            w.write(Data(repeating: 5, count: 48000))                       // 1.5 s more, then kill -9
            kill(getpid(), SIGKILL)
        } catch {
            exit(4)
        }
    }
}
'''
HOLDER = r'''
import fcntl, os, sys
held = []
for name in ("mic.wav", "system.wav"):
    fd = os.open(os.path.join(sys.argv[1], name), os.O_WRONLY | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.write(fd, bytes(44))
    held.append(fd)
print("holding", flush=True)
sys.stdin.readline()
'''


class FastClock:
    """Stands in for the time module inside recorder.py: sleep() moves the clock on at once."""

    def __init__(self):
        self.now = time.time()

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def strftime(self, *args):
        return time.strftime(*args)


@unittest.skipUnless(MAC, "the recorder runs on macOS")
class Starts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(RECORDER, "kit_recorder_round3")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "interviews" / "2026-01-15-technical"
        self.out.mkdir(parents=True)
        (self.out / "recorder.log").write_text("", encoding="utf-8")

    def sleeper(self):
        """A process that stands for a recorder still waiting at macOS's permission dialog."""
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        return proc

    def test_a_recorder_that_stops_at_once_is_reported_with_its_log(self):
        """A recorder that exits before it reports a start: exit code 1 and the log is shown."""
        (self.out / "recorder.log").write_text("cannot start: no microphone access\n", encoding="utf-8")
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        err = io.StringIO()
        with mock.patch.object(self.module, "time", FastClock()), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stop:
                self.module.wait_for_start(self.out, gone, 45, "grant it")
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("no microphone access", err.getvalue())
        self.assertIn("the recorder stopped at once", err.getvalue())

    def test_a_reported_start_returns(self):
        """recorder.pid appears: the start is reported and the recorder keeps running."""
        proc = self.sleeper()
        (self.out / "recorder.pid").write_text(str(proc.pid), encoding="utf-8")
        with mock.patch.object(self.module, "time", FastClock()):
            self.module.wait_for_start(self.out, proc, 45, "grant it")
        self.assertIsNone(proc.poll())

    # Until 2.11.0: when the recorder did not report a start within 45 s (wait_for_start: "a
    # permission dialog may be waiting"), recorder.py exited with code 1 but left the recorder
    # it launched running in its own session. That recorder held mic.wav and system.wav and
    # started recording as soon as the dialog was allowed - a recording that Claude was told
    # had failed, and that nobody stopped. SKILL.md, Start step 3: "A start that failed (a
    # permission that was not granted yet) leaves nothing behind".
    def test_a_start_that_times_out_stops_its_recorder(self):
        """After "did not report a start within 45 s" no recorder from that start is left running."""
        proc = self.sleeper()
        err = io.StringIO()
        with mock.patch.object(self.module, "time", FastClock()), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stop:
                self.module.wait_for_start(self.out, proc, 45, "grant it")
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("did not report a start within 45 s and was stopped", err.getvalue())
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.fail("the recorder of a start reported as failed is still running")

    # Until 2.11.0: check_new_folder() took header-only mic.wav / system.wav without a live
    # recorder.pid for "empty leftovers of a failed start" and deleted them. A recorder that is
    # still starting - waiting at the permission dialog, for example in Terminal after
    # `--via-terminal` - holds exactly such files (it locks them before it asks for permissions
    # and writes recorder.pid only after). A second `start` then deleted them and launched a
    # second recorder: once permissions were granted both recorded, the first into deleted
    # files, and the first of them to see the shared `stop` file removed it, so the other could
    # go on recording after `stop` said "stopped". interview_recorder.swift promises that "two
    # recorders cannot write to the same files".
    def test_files_held_by_a_starting_recorder_are_kept_and_the_start_refused(self):
        """A start refuses a folder whose header-only files are held by a recorder that is starting."""
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(self.out)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)

        def release():
            try:
                holder.communicate("\n", timeout=30)
            except subprocess.TimeoutExpired:
                holder.kill()
                holder.communicate()
        self.addCleanup(release)
        self.assertEqual(holder.stdout.readline().strip(), "holding")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stop:
                self.module.check_new_folder(self.out)
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("a recorder that is still starting holds", err.getvalue())
        self.assertTrue((self.out / "mic.wav").exists())
        self.assertTrue((self.out / "system.wav").exists())

    def test_header_only_files_that_nobody_holds_are_cleared(self):
        """What a start that failed and ended left (header-only files, nobody holds them) is removed."""
        for name in ("mic.wav", "system.wav"):
            (self.out / name).write_bytes(bytes(44))
        self.module.check_new_folder(self.out)
        self.assertFalse((self.out / "mic.wav").exists())
        self.assertFalse((self.out / "system.wav").exists())


class TrackLengths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(RECORDER, "kit_recorder_round3_tracks")

    # Until 2.11.0: track_warnings() warned only when a track was short by more than a tenth of the
    # recording plus 5 s. Both tracks are timed with the host clock (mach_absolute_time), which
    # stops while the Mac sleeps, so a sleep is never filled with silence and only makes the
    # tracks shorter than the call: a 5-minute sleep in an hour-long call gave neither the gap nor
    # the warning that SKILL.md ("Stop, transcribe", step 1) tells Claude to look for.
    def test_a_sleep_of_minutes_in_a_long_call_is_named(self):
        """Tracks five minutes shorter than an hour-long call: a warning for each, naming the sleep."""
        frames = 3300 * 16000
        lines = self.module.track_warnings({"seconds": 3600, "mic": {"frames": frames}, "system": {"frames": frames}})
        self.assertEqual(len(lines), 2, lines)
        for line in lines:
            self.assertRegex(line, r"^warning: the (microphone|system audio) track is 3300 s of a 3600 s recording")
            self.assertIn("the Mac slept", line)

    def test_the_seconds_a_start_and_a_stop_take_are_no_warning(self):
        """Tracks a few seconds shorter than the call (the start and the stop) give no warning."""
        frames = 3597 * 16000
        self.assertEqual(self.module.track_warnings({"seconds": 3600, "mic": {"frames": frames},
                                                     "system": {"frames": frames}}), [])


@unittest.skipUnless(MAC, "the recorder runs on macOS")
class Build(unittest.TestCase):
    """The "binary" here is a shell script that prints a word: nothing is compiled or recorded.
    PATH is /bin, which has neither swiftc nor xcrun, so a build that starts stops at once."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binary = self.root / "cache" / "bin" / "interview-recorder"
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text("#!/bin/sh\necho an-earlier-build\n", encoding="utf-8")
        self.binary.chmod(0o755)
        later = SWIFT.stat().st_mtime + 3600
        os.utime(self.binary, (later, later))         # built after the source's file time
        self.env = child_env(CAREER_KIT_CACHE=self.root / "cache", PATH="/bin")

    # Until 2.11.0: ensure_built() compiled the recorder only when the binary was older than
    # interview_recorder.swift. A kit unpacked from a zip keeps the zip's file times, so after an
    # update the changed source could look older than the binary built before it, and the
    # earlier recorder went on being used.
    def test_a_binary_built_from_another_source_is_built_again(self):
        """A binary newer than the source, but not built from it, is not used: the recorder is built again."""
        done = run(RECORDER, "mics", cwd=self.root, env=self.env)
        self.assertNotIn("an-earlier-build", done.stdout)
        self.assertEqual(done.returncode, 1)
        self.assertIn("swiftc not found", done.stderr)

    def test_a_binary_built_from_this_source_is_used(self):
        """The binary built from this very source is used as it is."""
        (self.binary.parent / "interview-recorder.source-sha256").write_text(
            hashlib.sha256(SWIFT.read_bytes()).hexdigest() + "\n", encoding="utf-8")
        done = run(RECORDER, "mics", cwd=self.root, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("an-earlier-build", done.stdout)


@unittest.skipUnless(MAC and shutil.which("swiftc"), "needs macOS with swiftc")
class KilledRecording(unittest.TestCase):
    def test_what_a_killed_recorder_leaves_is_read_to_its_last_byte(self):
        """After kill -9 the WAV writer's file is read by transcribe.py to its last byte, past the last header update."""
        with tempfile.TemporaryDirectory() as tmp:
            source = SWIFT.read_text(encoding="utf-8")
            writer = source[source.index("struct RecorderError"):source.index("/// One audio source")]
            driver = Path(tmp) / "driver.swift"
            driver.write_text("import Foundation\n\n" + writer + KILLED_DRIVER, encoding="utf-8")
            binary = Path(tmp) / "driver"
            build = subprocess.run(["swiftc", "-swift-version", "5", "-parse-as-library", "-o", str(binary), str(driver)],
                                   capture_output=True, text=True, timeout=900)
            self.assertEqual(build.returncode, 0, build.stderr)
            wav = Path(tmp) / "mic.wav"
            self.assertNotEqual(subprocess.run([str(binary), str(wav)], timeout=60).returncode, 0)
            module = load(TRANSCRIBE, "kit_transcribe_for_recorder_round3")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                samples = module.read_recorder_file(wav)
            self.assertIsNotNone(samples, "transcribe.py did not recognise the recorder's own file")
            self.assertEqual(len(samples), 16000 + 24000)
            self.assertIn("note: mic.wav was not closed by the recorder", out.getvalue())


if __name__ == "__main__":
    unittest.main()
