"""The recorder's WAV writer protects a recording: a killed recorder leaves a file that
opens, a recording is never written over, and two recorders never share a file.

The writer is taken out of interview_recorder.swift and compiled with a small driver, so
the real code is tested without touching a microphone. macOS with swiftc only."""
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from _kit import script

SOURCE = script("career-interview-notes", "interview_recorder.swift")
DRIVER = r'''
@main
struct Driver {
    static func main() {
        let args = CommandLine.arguments
        let url = URL(fileURLWithPath: args[2])
        do {
            let w = try WavWriter(url: url, rate: 16000)
            switch args[1] {
            case "killed":                          // 1000 frames, an update, 500 more, then no close
                w.write(Data(count: 2000)); w.checkpoint(); w.write(Data(repeating: 1, count: 1000))
                kill(getpid(), SIGKILL)
            case "closed":
                w.write(Data(count: 2000)); w.checkpoint(); w.write(Data(repeating: 1, count: 1000))
                w.silence(frames: 10); w.close()
            case "discarded":
                w.discard()
            case "held":                            // keeps the file until a line arrives
                print("holding"); fflush(stdout)
                _ = readLine()
                w.close()
            default:
                exit(64)
            }
        } catch {
            FileHandle.standardError.write("\(error)\n".data(using: .utf8)!)
            exit(4)
        }
    }
}
'''


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS with swiftc")
class WavWriter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        source = SOURCE.read_text(encoding="utf-8")
        writer = source[source.index("struct RecorderError"):source.index("/// One audio source")]
        driver = Path(cls.folder.name) / "driver.swift"
        driver.write_text("import Foundation\n\n" + writer + DRIVER, encoding="utf-8")
        cls.binary = Path(cls.folder.name) / "driver"
        build = subprocess.run(["swiftc", "-swift-version", "5", "-parse-as-library", "-o", str(cls.binary),
                                str(driver)], capture_output=True, text=True, timeout=900)
        if build.returncode != 0:
            cls.folder.cleanup()
            raise AssertionError("the WAV writer did not compile:\n" + build.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wav = Path(self.tmp.name) / "mic.wav"

    def drive(self, mode):
        return subprocess.run([str(self.binary), mode, str(self.wav)], capture_output=True, text=True, timeout=60)

    def frames(self):
        with wave.open(str(self.wav), "rb") as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth()), (1, 16000, 2))
            return w.getnframes()

    def test_a_killed_recorder_leaves_a_file_that_opens(self):
        """After kill -9 the header holds the length of the last update and all audio is on disk."""
        run = self.drive("killed")
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(self.frames(), 1000)
        self.assertEqual(self.wav.stat().st_size, 44 + 3000)

    def test_a_closed_file_has_its_full_length(self):
        """close() writes the final length: every frame, silence included."""
        self.assertEqual(self.drive("closed").returncode, 0)
        self.assertEqual(self.frames(), 1510)
        self.assertEqual(self.wav.stat().st_size, 44 + 3020)

    def test_a_recording_is_never_written_over(self):
        """A file that holds audio is refused and stays byte for byte what it was."""
        self.assertEqual(self.drive("closed").returncode, 0)
        before = self.wav.read_bytes()
        for mode in ("closed", "discarded", "killed"):
            with self.subTest(mode=mode):
                run = self.drive(mode)
                self.assertEqual(run.returncode, 4)
                self.assertIn("already holds a recording", run.stderr)
                self.assertEqual(self.wav.read_bytes(), before)

    def test_what_a_failed_start_left_is_used_again(self):
        """A file with a header and no audio is not a recording: the next start takes it."""
        self.wav.write_bytes(bytes(44))
        self.assertEqual(self.drive("closed").returncode, 0)
        self.assertEqual(self.frames(), 1510)

    def test_a_failed_start_removes_its_empty_file(self):
        """discard() leaves nothing in the way of the next try."""
        self.assertEqual(self.drive("discarded").returncode, 0)
        self.assertFalse(self.wav.exists())

    def test_two_recorders_cannot_share_a_file(self):
        """While one writer holds the file, a second one is refused and changes nothing."""
        first = subprocess.Popen([str(self.binary), "held", str(self.wav)], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(first.stdout.readline().strip(), "holding")
            second = self.drive("closed")
            self.assertEqual(second.returncode, 4)
            self.assertIn("another recorder", second.stderr)
        finally:
            out, err = first.communicate("\n", timeout=60)
        self.assertEqual(first.returncode, 0, err)
        self.assertEqual(self.frames(), 0)


if __name__ == "__main__":
    unittest.main()
