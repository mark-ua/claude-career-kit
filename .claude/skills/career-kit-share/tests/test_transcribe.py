"""transcribe.py: two recorded tracks become one dialogue with the right speakers and times.

whisper-cli is replaced by a small stand-in that writes the JSON the real tool writes
(`-oj -of <prefix>`), with the segments a test asks for; no model is needed or loaded."""
import array
import contextlib
import io
import json
import math
import os
import stat
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from _kit import child_env, load, run, script

TRANSCRIBE = script("career-interview-notes", "transcribe.py")
RATE = 16000
STAND_IN = r'''
import json, os, sys
args = sys.argv[1:]
prefix = args[args.index("-of") + 1]
name = os.path.basename(prefix)
segments = json.loads(os.environ.get("STUB_SEGMENTS", "{}")).get(name, [])
with open(os.path.join(os.environ["STUB_ARGS"], name + ".args.json"), "w", encoding="utf-8") as f:
    json.dump(args, f)
if os.environ.get("STUB_FAIL"):
    sys.stderr.write("stand-in: model could not be loaded\n")
    sys.exit(3)
with open(prefix + ".json", "w", encoding="utf-8") as f:
    json.dump({"result": {"language": args[args.index("-l") + 1].replace("auto", "en")},
               "transcription": [{"offsets": {"from": a, "to": b}, "text": " " + text} for a, b, text in segments]},
              f, ensure_ascii=False)
'''
FFMPEG_STAND_IN = r'''
import os, sys, wave
target = sys.argv[-1]
with open(os.environ["STUB_FFMPEG_LOG"], "w", encoding="utf-8") as f:
    f.write(target)
with wave.open(target, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    w.writeframes(b"\x00\x00" * 16000)
'''


def install(folder, name, source):
    """Put a stand-in program called <name> into <folder>, runnable on this system."""
    code = folder / f"{name}_stand_in.py"
    code.write_text(source, encoding="utf-8")
    if os.name == "nt":
        (folder / f"{name}.cmd").write_text(f'@"{sys.executable}" "{code}" %*\r\n', encoding="utf-8")
    else:
        launcher = folder / name
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{code}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)


def track(seconds, speech=()):
    """Silence with a tone wherever somebody "speaks": speech is [(from_s, to_s)]."""
    data = array.array("h", bytes(int(seconds * RATE) * 2))
    for start, end in speech:
        for i in range(int(start * RATE), int(end * RATE)):
            data[i] = int(9000 * math.sin(i * 2 * math.pi * 220 / RATE))
    return data


def write_wav(path, samples):
    data = array.array("h", samples)
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


class Transcribe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        install(self.bin, "whisper-cli", STAND_IN)
        self.model = self.root / "ggml-test.bin"
        self.model.write_bytes(b"not a model")
        self.rec = self.root / "interviews" / "2026-01-15-technical"
        self.rec.mkdir(parents=True)

    def transcribe(self, *args, segments=None, path=None, **env):
        env = child_env(CAREER_KIT_CACHE=self.root / "cache", PATH=path if path is not None else self.bin,
                        STUB_SEGMENTS=json.dumps(segments or {}), STUB_ARGS=self.bin, **env)
        return run(TRANSCRIBE, *args, "--model", self.model, cwd=self.root, env=env)

    def record(self, mic=((1, 3), (60, 62)), system=((30, 32),), seconds=65):
        write_wav(self.rec / "mic.wav", track(seconds, mic))
        write_wav(self.rec / "system.wav", track(seconds, system))

    def lines(self):
        text = (self.rec / "transcript.md").read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line.startswith("**[")]

    def test_two_tracks_become_one_dialogue_in_time_order(self):
        """Each line carries its speaker by track and the time of the recording, silence included."""
        self.record()
        done = self.transcribe(self.rec, segments={
            "mic": [[400, 2400, "Hello, thanks for the call."], [3450, 5400, "I would start with the users."]],
            "system": [[300, 2500, "How would you approach it?"]]})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines(), ["**[00:00:01] Me:** Hello, thanks for the call.",
                                        "**[00:00:29] Interviewer:** How would you approach it?",
                                        "**[00:00:59] Me:** I would start with the users."])
        data = json.loads((self.rec / "transcript.json").read_text(encoding="utf-8"))
        self.assertEqual([u["speaker"] for u in data["utterances"]], ["Me", "Interviewer", "Me"])
        self.assertEqual(data["duration_seconds"], 65)
        self.assertTrue(all(u["start_ms"] <= u["end_ms"] for u in data["utterances"]))

    def test_a_line_that_starts_in_the_cut_silence_gets_the_time_of_its_words(self):
        """Whisper may start a segment inside the pause that replaced a long silence: the line then
        belongs to the speech that follows, not to the end of the speech before."""
        self.record()
        done = self.transcribe(self.rec, segments={"mic": [[3000, 5400, "After a long pause."]], "system": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines(), ["**[00:00:59] Me:** After a long pause."])

    def test_silent_tracks_give_an_empty_transcript(self):
        """A recording without speech is said to be empty; whisper is not run on silence."""
        self.record(mic=(), system=())
        done = self.transcribe(self.rec)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("(0 utterances)", done.stdout)
        self.assertEqual(self.lines(), [])
        self.assertFalse(list(self.bin.glob("*.args.json")))

    def test_the_language_goes_to_whisper(self):
        """--language is passed on; without it whisper is asked to detect the language."""
        self.record()
        self.assertEqual(self.transcribe(self.rec, "--language", "de").returncode, 0)
        args = json.loads((self.bin / "mic.args.json").read_text(encoding="utf-8"))
        self.assertEqual(args[args.index("-l") + 1], "de")
        self.assertEqual(self.transcribe(self.rec).returncode, 0)
        args = json.loads((self.bin / "system.args.json").read_text(encoding="utf-8"))
        self.assertEqual(args[args.index("-l") + 1], "auto")

    def test_text_in_any_script_is_kept(self):
        """The transcript files are UTF-8, whatever the console is."""
        self.record()
        done = self.transcribe(self.rec, segments={"mic": [[400, 2400, "Grüße, 你好, дякую"]], "system": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines(), ["**[00:00:01] Me:** Grüße, 你好, дякую"])

    def test_one_mixed_file_has_no_speaker_labels(self):
        """--mixed: one track, plain lines, and the heading does not claim speakers by channel."""
        call = self.root / "call.wav"
        write_wav(call, track(10, [(1, 3)]))
        done = self.transcribe("--mixed", call, "--out", self.rec, segments={"mixed": [[400, 2400, "Both sides here."]]})
        self.assertEqual(done.returncode, 0, done.stderr)
        text = (self.rec / "transcript.md").read_text(encoding="utf-8")
        self.assertIn("[00:00:01] Both sides here.", text.splitlines())
        self.assertIn("one mixed track", text)
        self.assertNotIn("microphone = Me", text)

    def test_what_is_missing_is_said_in_one_line(self):
        """No whisper-cli, no recording, a whisper that fails: exit code 1 and a message, no traceback."""
        self.record()
        cases = {"whisper-cli not found": self.transcribe(self.rec, path=self.root / "empty"),
                 "has no mic.wav and system.wav": self.transcribe(self.root / "nowhere"),
                 "whisper-cli failed on": self.transcribe(self.rec, STUB_FAIL="1")}
        for message, done in cases.items():
            with self.subTest(message=message):
                self.assertEqual(done.returncode, 1)
                self.assertIn(message, done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    def test_another_format_needs_ffmpeg(self):
        """A file that is not 16 kHz mono WAV is converted with ffmpeg; without ffmpeg that is said."""
        call = self.root / "call.m4a"
        call.write_bytes(b"\x00\x00\x00\x20ftypM4A " + bytes(200))
        done = self.transcribe("--mixed", call, "--out", self.rec)
        self.assertEqual(done.returncode, 1)
        self.assertIn("ffmpeg is not installed", done.stderr)

    def test_the_converted_copy_does_not_stay_behind(self):
        """The copy that ffmpeg makes of a call lives in a temporary folder that is gone afterwards."""
        install(self.bin, "ffmpeg", FFMPEG_STAND_IN)
        call = self.root / "call.m4a"
        call.write_bytes(b"\x00\x00\x00\x20ftypM4A " + bytes(200))
        log = self.root / "ffmpeg-target.txt"
        done = self.transcribe("--mixed", call, "--out", self.rec, STUB_FFMPEG_LOG=log)
        self.assertEqual(done.returncode, 0, done.stderr)
        target = Path(log.read_text(encoding="utf-8"))
        self.assertFalse(target.exists())
        self.assertFalse(target.parent.exists())

    def test_a_killed_recording_is_read_to_its_last_byte(self):
        """mic.wav without a final header and system.wav with an old length (the recorder was
        killed) are read by their size, and the user is told."""
        self.record()
        mic, system = self.rec / "mic.wav", self.rec / "system.wav"
        raw = mic.read_bytes()
        mic.write_bytes(bytes(44) + raw[44:])                      # a build that wrote the header on close only
        raw = system.read_bytes()
        system.write_bytes(raw[:40] + struct.pack("<I", 10 * RATE * 2) + raw[44:])   # the length of an early update
        done = self.transcribe(self.rec, segments={"mic": [[3450, 5400, "Late answer."]],
                                                   "system": [[300, 2500, "Late question."]]})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("note: mic.wav was not closed by the recorder", done.stdout)
        self.assertIn("note: system.wav was not closed by the recorder", done.stdout)
        self.assertEqual(self.lines(), ["**[00:00:29] Interviewer:** Late question.", "**[00:00:59] Me:** Late answer."])


class TranscribeFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(TRANSCRIBE)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wav = Path(self.tmp.name) / "call.wav"

    def test_a_file_that_another_program_finished_is_not_a_cut_recording(self):
        """A plain 16 kHz WAV with a chunk after its audio is left to the wave module: the chunk is not audio."""
        write_wav(self.wav, track(1, [(0.2, 0.8)]))
        with open(self.wav, "ab") as f:
            f.write(b"LIST" + struct.pack("<I", 12) + b"INFOISFT" + struct.pack("<I", 0))
        self.assertIsNone(self.module.read_recorder_file(self.wav))
        self.assertEqual(len(self.module.read_wav(self.wav)), RATE)

    def test_an_empty_or_broken_wav_is_not_a_traceback(self):
        """A file of zero bytes or of noise ends with the ffmpeg message, not with an exception."""
        saved = os.environ.get("PATH")
        os.environ["PATH"] = self.tmp.name
        self.addCleanup(lambda: os.environ.__setitem__("PATH", saved) if saved is not None else os.environ.pop("PATH"))
        for content in (b"", b"RIFF", os.urandom(300)):
            with self.subTest(size=len(content)):
                self.wav.write_bytes(content)
                with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
                    self.module.read_wav(self.wav)
                self.assertEqual(stop.exception.code, 1)

    def test_times_are_mapped_through_the_cuts(self):
        """Condensed time to recording time: inside a chunk, in the pause before one, after the last."""
        chunks = [(0.0, 2.7, 10.0), (3.4, 6.1, 100.0)]              # condensed start, end; start in the recording
        at = self.module.original_time
        self.assertAlmostEqual(at(1.0, chunks, True), 11.0)
        self.assertAlmostEqual(at(3.0, chunks, True), 100.0)       # a start in the pause: the words that follow
        self.assertAlmostEqual(at(3.0, chunks, False), 12.7)       # an end in the pause: the words before
        self.assertAlmostEqual(at(4.0, chunks, True), 100.6)
        self.assertAlmostEqual(at(9.0, chunks, True), 102.7)
        self.assertAlmostEqual(at(9.0, chunks, False), 102.7)
        self.assertEqual(self.module.map_back([(1000, 4000, "across a cut")], chunks), [(11000, 100600, "across a cut")])
        self.assertEqual(self.module.map_back([(500, 900, "no cuts")], []), [(500, 900, "no cuts")])

    def test_speech_is_found_between_silences(self):
        """The voice detector keeps the tone with a margin and drops the silence and a short click."""
        samples = track(20, [(2, 4), (10, 10.05), (15, 17)])
        regions = self.module.speech_regions(samples)
        self.assertEqual(len(regions), 2)
        for (start, end), (speech_from, speech_to) in zip(regions, [(2, 4), (15, 17)]):
            self.assertLessEqual(start, speech_from)
            self.assertGreaterEqual(end, speech_to)
            self.assertLess(end - start, speech_to - speech_from + 1.0)
        self.assertEqual(self.module.speech_regions(track(5)), [])
        self.assertEqual(self.module.speech_regions(array.array("h")), [])


if __name__ == "__main__":
    unittest.main()
