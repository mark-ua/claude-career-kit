"""recorder.py: what it says and does around a recording, without ever starting one.

No test here can record: the scripts get a PATH without swiftc and an empty cache folder,
so even a start that got past its checks would stop at "swiftc not found"."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from _kit import child_env, load, run, script

RECORDER = script("career-interview-notes", "recorder.py")
MAC = sys.platform == "darwin"


def write_wav(path, frames):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x01\x02" * frames)


class Recorder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "interviews" / "2026-01-15-technical"
        self.out.mkdir(parents=True)
        # /bin has ps and no swiftc: nothing can be built, so nothing can be recorded.
        self.env = child_env(CAREER_KIT_CACHE=self.root / "cache", PATH="/bin" if MAC else os.environ.get("PATH", ""))

    def recorder(self, *args):
        return run(RECORDER, *args, cwd=self.root, env=self.env)

    @unittest.skipIf(MAC, "the other systems")
    def test_other_systems_are_told_that_the_recorder_is_for_macos(self):
        """On Windows and Linux every recorder command ends with exit code 1 and one clear line."""
        for args in (["setup"], ["mics"], ["start", "--out", self.out], ["status", "--out", self.out],
                     ["stop", "--out", self.out]):
            with self.subTest(command=args[0]):
                done = self.recorder(*args)
                self.assertEqual(done.returncode, 1)
                self.assertIn("macOS only", done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    @unittest.skipUnless(MAC, "macOS")
    def test_status_and_stop_without_a_recorder(self):
        """An empty folder: nothing runs and nothing is finished - exit code 1, no traceback."""
        for command in ("status", "stop"):
            with self.subTest(command=command):
                done = self.recorder(command, "--out", self.out)
                self.assertEqual(done.returncode, 1)
                self.assertIn("no recorder is running", done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    @unittest.skipUnless(MAC, "macOS")
    def test_a_stale_pid_of_another_program_is_not_a_recorder(self):
        """recorder.pid that names another live program: status does not say "running" and stop
        does not signal that program."""
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        (self.out / "recorder.pid").write_text(str(other.pid), encoding="utf-8")
        (self.out / "status.json").write_text(json.dumps({"elapsed_seconds": 75, "mic_peak": 0.4, "system_peak": 0.3}),
                                              encoding="utf-8")
        status = self.recorder("status", "--out", self.out)
        self.assertEqual(status.returncode, 1)
        self.assertNotIn("running (pid", status.stdout)
        stop = self.recorder("stop", "--out", self.out)
        self.assertEqual(stop.returncode, 1)
        self.assertIsNone(other.poll(), "stop signalled a program that is not the recorder")
        self.assertFalse((self.out / "stop").exists())

    @unittest.skipUnless(MAC, "macOS")
    def test_a_finished_recording_is_reported_with_short_tracks(self):
        """After a clean stop, status and stop say so; a track far shorter than the call gets a warning."""
        meta = {"seconds": 100, "stopped_by": "request", "mic": {"frames": 1600000}, "system": {"frames": 320000}}
        (self.out / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        status = self.recorder("status", "--out", self.out)
        self.assertEqual(status.returncode, 0)
        self.assertIn("recording finished: 100 s", status.stdout)
        self.assertIn("warning: the system audio track is 20 s of a 100 s recording", status.stdout)
        self.assertNotIn("microphone track", status.stdout)
        stop = self.recorder("stop", "--out", self.out)
        self.assertEqual(stop.returncode, 0)
        self.assertIn("already stopped", stop.stdout)

    @unittest.skipUnless(MAC, "macOS")
    def test_a_killed_recording_is_named_and_never_written_over(self):
        """Audio without meta.json: status says where the audio is, and start refuses the folder."""
        write_wav(self.out / "mic.wav", 16000)
        before = (self.out / "mic.wav").read_bytes()
        status = self.recorder("status", "--out", self.out)
        self.assertEqual(status.returncode, 1)
        self.assertIn("did not finish this recording", status.stderr)
        self.assertIn("transcribe.py", status.stderr)
        start = self.recorder("start", "--out", self.out)
        self.assertEqual(start.returncode, 1)
        self.assertIn("already holds audio", start.stderr)
        self.assertEqual((self.out / "mic.wav").read_bytes(), before)

    @unittest.skipUnless(MAC, "macOS")
    def test_start_refuses_a_folder_with_a_finished_recording(self):
        """meta.json alone (the audio was deleted after the notes) still protects the folder."""
        (self.out / "meta.json").write_text("{}", encoding="utf-8")
        start = self.recorder("start", "--out", self.out)
        self.assertEqual(start.returncode, 1)
        self.assertIn("already holds a finished recording", start.stderr)

    @unittest.skipUnless(MAC, "macOS")
    def test_what_a_failed_start_left_is_cleared(self):
        """Header-only files and a dead recorder.pid do not block the next start: they are removed
        (the start then stops here only because this test hides swiftc)."""
        for name in ("mic.wav", "system.wav"):
            (self.out / name).write_bytes(bytes(44))
        (self.out / "recorder.pid").write_text("999999", encoding="utf-8")
        (self.out / "status.json").write_text("{}", encoding="utf-8")
        start = self.recorder("start", "--out", self.out)
        self.assertEqual(start.returncode, 1)
        self.assertIn("swiftc not found", start.stderr)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [])


class RecorderFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(RECORDER)

    def test_the_start_line_is_safe_to_paste(self):
        """`command` quotes the folder and the microphone, whatever characters they hold."""
        out = Path("/tmp/it's here/2026-01-15 technical")
        line = self.module.start_command(out, mic="Built-in $MIC; rm -rf")
        words = shlex.split(line.split(" 2>&1 ")[0])
        self.assertEqual(words[1:], ["--out", str(out), "--mic", "Built-in $MIC; rm -rf"])
        self.assertEqual(shlex.split(line.split(" | tee -a ")[1]), [str(out / "recorder.log")])

    def test_track_warnings(self):
        """Tracks about as long as the call are fine; short calls and odd values raise nothing."""
        warn = self.module.track_warnings
        self.assertEqual(warn({"seconds": 3600, "mic": {"frames": 3600 * 16000}, "system": {"frames": 3590 * 16000}}), [])
        self.assertEqual(len(warn({"seconds": 3600, "mic": {"frames": 600 * 16000}, "system": {"frames": 3600 * 16000}})), 1)
        self.assertEqual(warn({"seconds": 6, "mic": {"frames": 0}, "system": {"frames": 0}}), [])
        self.assertEqual(warn({"seconds": "?", "mic": None}), [])

    def test_status_age(self):
        """The age of status.json is read from its UTC stamp; a missing or broken stamp gives None."""
        import datetime as dt
        age = self.module.status_age
        stamp = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertAlmostEqual(age({"updated": stamp}), 90, delta=5)
        self.assertIsNone(age({}))
        self.assertIsNone(age({"updated": "yesterday"}))

    def test_a_pid_is_never_probed_on_windows(self):
        """os.kill(pid, 0) ends the process on Windows, so there a pid is never "alive"."""
        if os.name != "nt":
            self.skipTest("Windows")
        self.assertFalse(self.module.pid_alive(os.getpid()))


if __name__ == "__main__":
    unittest.main()
