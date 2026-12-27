"""The recorder, round 4 review: a file that cannot be written any further, a microphone that is not
on the first channel, and a cache folder that is empty, relative or written with a tilde.

Nothing here records. The Swift tests take the recorder's own source without its Core Audio part:
the two classes that open devices are replaced by feeders of made-up samples, and the build is
refused when any capture call is left in the text. A write that fails comes from a limit on the
size of a file (RLIMIT_FSIZE), which gives the same error path as a full disk."""
import array
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from _kit import child_env, load, run, script

RECORDER = script("career-interview-notes", "recorder.py")
SWIFT = script("career-interview-notes", "interview_recorder.swift")
MAC = sys.platform == "darwin"
CAPTURE = ("AVCapture", "AVAudioEngine", "inputNode", "installTap", "AudioHardware", "AudioDevice", "AudioUnit")
FEEDERS = r'''
func noDialog() async -> Bool { true }

/// <value>(channel) times a tone, as one buffer of 100 ms at 48 kHz.
func tone(_ channels: Int, interleaved: Bool = false, _ value: (Int) -> Float) -> AVAudioPCMBuffer {
    let format: AVAudioFormat
    if channels > 2 {
        let layout = AVAudioChannelLayout(layoutTag: kAudioChannelLayoutTag_DiscreteInOrder | UInt32(channels))!
        format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 48000, interleaved: interleaved,
                               channelLayout: layout)
    } else {
        format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 48000,
                               channels: AVAudioChannelCount(channels), interleaved: interleaved)!
    }
    let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 4800)!
    buffer.frameLength = 4800
    for i in 0..<4800 {
        let v = 0.3 * Float(sin(Double(i) * 2 * Double.pi * 200 / 48000))
        for c in 0..<channels {
            if interleaved { buffer.floatChannelData![0][i * channels + c] = v * value(c) }
            else { buffer.floatChannelData![c][i] = v * value(c) }
        }
    }
    return buffer
}

/// Gives a track 100 ms of made-up sound every <pause> microseconds, the way a device would.
final class Feeder {
    let track: Track, pause: UInt32
    var on = true
    let queue = DispatchQueue(label: "feeder")
    init(_ track: Track, _ variable: String) {
        self.track = track
        pause = UInt32(ProcessInfo.processInfo.environment[variable] ?? "") ?? 2000
    }
    func start() {
        let first = hostSeconds(mach_absolute_time())
        queue.async { [self] in
            var k = 0
            while on { track.append(tone(1) { _ in 1 }, pts: first + Double(k) * 0.1); k += 1; usleep(pause) }
        }
    }
    func stop() { on = false; queue.sync { } }
}

final class Microphone {
    let feeder: Feeder, deviceName = "made-up"
    init(track: Track) { feeder = Feeder(track, "MIC_PAUSE") }
    func start(deviceUID: String?) throws { feeder.start() }
    func stop() { feeder.stop() }
}

final class SystemTap {
    let feeder: Feeder, outputName = "made-up"
    init(track: Track) { feeder = Feeder(track, "SYSTEM_PAUSE") }
    func start(queue: DispatchQueue) throws { feeder.start() }
    func stop() { feeder.stop() }
}

@main
struct Driver {
    static func main() async {
        signal(SIGXFSZ, SIG_IGN)                  // a write past the limit is an error, not the end of the process
        let args = CommandLine.arguments
        guard args[1] == "channels" else { await Main.main(); return }
        let track = try! Track(name: "mic", url: URL(fileURLWithPath: args[2]))
        track.setOrigin(1000)
        for k in 0..<20 {
            let buffer: AVAudioPCMBuffer
            switch args[3] {
            case "one": buffer = tone(1) { _ in 1 }
            case "both": buffer = tone(2) { _ in 1 }
            case "first of two": buffer = tone(2) { $0 == 0 ? 1 : 0 }
            case "second of two": buffer = tone(2) { $0 == 1 ? 1 : 0.0005 }
            case "second of two, interleaved": buffer = tone(2, interleaved: true) { $0 == 1 ? 1 : 0 }
            case "opposite polarity": buffer = tone(2) { $0 == 0 ? 1 : -1 }
            case "third of four": buffer = tone(4) { $0 == 2 ? 1 : 0 }
            case "eighth of eight": buffer = tone(8) { $0 == 7 ? 1 : 0 }
            case "moved from the first to the second": buffer = tone(2) { ($0 == 0) == (k < 10) ? 1 : 0 }
            default: exit(64)
            }
            track.append(buffer, pts: 1000 + Double(k) * 0.1)
        }
        track.finish()
    }
}
'''


def samples(path):
    with wave.open(str(path), "rb") as w:
        data = array.array("h", w.readframes(w.getnframes()))
        return data, w.getnframes()


@unittest.skipUnless(MAC and shutil.which("swiftc"), "needs macOS with swiftc")
class WithMadeUpSound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        source = SWIFT.read_text(encoding="utf-8")
        text = (source[:source.index("// MARK: - Core Audio helpers")]
                + source[source.index("func writeJSON("):source.index("func listMics()")]
                + source[source.index("@available(macOS 14.2, *)\n@main"):])
        for old, new in (("await AVCaptureDevice.requestAccess(for: .audio)", "await noDialog()"),
                         ("listMics(); ", ""), ("@main\nstruct Main", "struct Main")):
            assert text.count(old) == 1, f"the recorder's source has changed: {old}"
            text = text.replace(old, new)
        text += FEEDERS
        code = "\n".join(line.split("//")[0] for line in text.splitlines())
        assert not [word for word in CAPTURE if word in code], "a call that could open a device is left: not built"
        driver = Path(cls.folder.name) / "driver.swift"
        driver.write_bytes(text.encode("utf-8"))
        cls.binary = Path(cls.folder.name) / "driver"
        build = subprocess.run(["swiftc", "-swift-version", "5", "-parse-as-library", "-o", str(cls.binary),
                                str(driver)], capture_output=True, text=True, timeout=900)
        if build.returncode != 0:
            raise AssertionError("the recorder did not compile:\n" + build.stderr)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "2026-01-15-technical"
        self.out.mkdir()

    def record(self, limit=None, **pauses):
        """The recorder's main() with made-up sound; <limit>: no file may get longer than that."""
        import resource

        def set_limit():
            if limit:
                resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
        command = [str(self.binary), "--out", str(self.out), "--seconds", "2" if limit is None else "60"]
        return subprocess.run(command, capture_output=True, text=True, timeout=120, preexec_fn=set_limit,
                              env=child_env(**pauses))

    def assertClosed(self, name):
        """The file opens, and its header has the length of what is on the disk."""
        _, frames = samples(self.out / name)
        self.assertEqual(44 + 2 * frames, (self.out / name).stat().st_size)
        return frames

    # Until 2.18.0: FileHandle.write raised an Objective-C exception when a write failed (a full disk),
    # which ended the recorder at once: no meta.json, no word about the reason, both files with the
    # length of the last 5-second update, and the rest of the call lost for both tracks.
    def test_a_write_that_fails_ends_the_recording_in_the_normal_way(self):
        """A file cannot grow any more: both are closed with their length; status, meta.json and the log say why."""
        limit = 300_044
        done = self.record(limit=limit)
        self.assertEqual(done.returncode, 5, done.stderr[-800:])
        lengths = [self.assertClosed(name) for name in ("mic.wav", "system.wav")]
        self.assertIn(150_000, lengths)                     # what fits is kept, the part of the last buffer included
        meta = json.loads((self.out / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["stopped_by"], "write error")
        self.assertIn(".wav: ", meta["error"])
        self.assertEqual([meta["mic"]["frames"], meta["system"]["frames"]], lengths)
        self.assertEqual(json.loads((self.out / "status.json").read_text(encoding="utf-8"))["error"], meta["error"])
        self.assertEqual(done.stderr.count("could not be written any further"), 1)
        self.assertFalse((self.out / "recorder.pid").exists())

    def test_the_other_track_is_closed_too(self):
        """Only the microphone's file reaches the limit: the system track is shorter and complete."""
        done = self.record(limit=300_044, SYSTEM_PAUSE=100_000)
        self.assertEqual(done.returncode, 5, done.stderr[-800:])
        self.assertEqual(self.assertClosed("mic.wav"), 150_000)
        self.assertGreater(self.assertClosed("system.wav"), 0)
        meta = json.loads((self.out / "meta.json").read_text(encoding="utf-8"))
        self.assertIn("mic.wav: ", meta["error"])
        self.assertNotIn("system.wav: ", meta["error"])

    def test_an_ordinary_recording_has_no_error(self):
        """Without a failed write: exit code 0, stopped by the timer, no "error" anywhere."""
        done = self.record()
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        for name in ("mic.wav", "system.wav"):
            self.assertGreater(self.assertClosed(name), 16000)
        meta = json.loads((self.out / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["stopped_by"], "timer")
        self.assertNotIn("error", meta)

    # Until 2.18.0: of a stereo input only the first channel was kept, and of an input with more than
    # two nothing: a microphone on the second input of an audio interface recorded silence.
    def test_the_voice_is_kept_on_whatever_channel_it_is(self):
        """The voice has its full level (0.3) on any channel of 1, 2, 4 or 8, also with opposite polarity."""
        for case in ("one", "both", "first of two", "second of two", "second of two, interleaved", "opposite polarity",
                     "third of four", "eighth of eight"):
            with self.subTest(case=case):
                self.assertAlmostEqual(self.level(case, 0, 2), 0.3, delta=0.02)
                self.assertAlmostEqual(self.level(case, 0, 0.2), 0.3, delta=0.02)      # from the first moment on

    def test_a_voice_that_moves_to_another_channel_is_followed(self):
        """The microphone is moved from the first input to the second in the middle: its sound goes on at once."""
        case = "moved from the first to the second"
        self.assertAlmostEqual(self.level(case, 0, 0.9), 0.3, delta=0.02)
        self.assertAlmostEqual(self.level(case, 1.05, 1.2), 0.3, delta=0.02)

    def level(self, case, start, end):
        wav = self.out / "mic.wav"
        wav.unlink(missing_ok=True)
        done = subprocess.run([str(self.binary), "channels", str(wav), case], capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        data, _ = samples(wav)
        return max(abs(v) for v in data[int(start * 16000):int(end * 16000)]) / 32767


class ReportOfAWriteError(unittest.TestCase):
    META = {"seconds": 40, "stopped_by": "write error", "error": "mic.wav: no room on the disk",
            "mic": {"frames": 38 * 16000}, "system": {"frames": 38 * 16000}}

    def test_the_reason_is_a_warning(self):
        """An "error" in meta.json gives a warning with the reason, also for a recording of a few seconds."""
        warn = load(RECORDER, "kit_recorder_round4").track_warnings
        for meta in (self.META, {**self.META, "seconds": 3}, {"error": "mic.wav: no room on the disk"}):
            lines = warn(meta)
            self.assertEqual(len(lines), 1, lines)
            self.assertIn("mic.wav: no room on the disk", lines[0])
            self.assertIn("the rest of the call is missing", lines[0])

    @unittest.skipUnless(MAC, "the recorder runs on macOS")
    def test_status_and_stop_say_it(self):
        """status and stop on a recording that ended with a write error: finished, and why."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "meta.json").write_bytes(json.dumps(self.META).encode("utf-8"))
            for command in ("status", "stop"):
                done = run(RECORDER, command, "--out", tmp, cwd=tmp,
                           env=child_env(CAREER_KIT_CACHE=Path(tmp) / "cache"))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("warning: the recorder stopped by itself", done.stdout)


class CacheFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    # Until 2.18.0: an empty CAREER_KIT_CACHE was the current folder, so the binary was built into ./bin.
    def test_an_empty_variable_counts_as_not_set(self):
        """CAREER_KIT_CACHE empty, relative or with a tilde: always an absolute folder, the usual one when empty."""
        saved = os.environ.get("CAREER_KIT_CACHE")
        self.addCleanup(lambda: os.environ.pop("CAREER_KIT_CACHE", None) if saved is None
                        else os.environ.__setitem__("CAREER_KIT_CACHE", saved))
        home = Path(os.path.expanduser("~"))
        for value, expected in (("", home / ".cache" / "career-kit"), ("  ", home / ".cache" / "career-kit"),
                                ("kit cache", Path.cwd() / "kit cache"),
                                (os.path.join("~", "kit-cache"), home / "kit-cache"),
                                (str(self.root / "cache"), self.root / "cache")):
            with self.subTest(value=value):
                os.environ["CAREER_KIT_CACHE"] = value
                module = load(RECORDER, "kit_recorder_round4_cache")
                self.assertEqual(module.CACHE, expected)
                self.assertTrue(module.BIN.is_absolute() and module.MODELS.is_absolute())

    # Until 2.18.0: a relative or tilde path was printed into the Terminal line as it is, and the line
    # failed there: "no such file or directory: relcache/bin/interview-recorder".
    @unittest.skipUnless(MAC, "the recorder runs on macOS")
    def test_the_start_line_works_in_another_folder(self):
        """The printed line names the recorder by its full path, whatever way the cache folder was given."""
        home = self.root / "home"
        for value, folder in (("relcache", self.root / "relcache"), ("./rel/../relcache", self.root / "relcache"),
                              ("~/kit cache", home / "kit cache")):
            with self.subTest(value=value):
                binary = folder / "bin" / "interview-recorder"          # a stand-in that only prints
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.write_bytes(b"#!/bin/sh\necho stand-in\n")
                binary.chmod(0o755)
                (binary.parent / "interview-recorder.source-sha256").write_bytes(
                    hashlib.sha256(SWIFT.read_bytes()).hexdigest().encode("ascii"))
                done = run(RECORDER, "command", "--out", "interviews/2026-01-15", cwd=self.root,
                           env=child_env(CAREER_KIT_CACHE=value, HOME=home, PATH="/bin"))
                self.assertEqual(done.returncode, 0, done.stderr)
                named = Path(shlex.split(done.stdout.split(" 2>&1 ")[0])[0])
                self.assertTrue(named.is_absolute(), named)
                self.assertTrue(named.samefile(binary))


if __name__ == "__main__":
    unittest.main()
