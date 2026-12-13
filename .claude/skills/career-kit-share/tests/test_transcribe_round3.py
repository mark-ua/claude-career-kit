"""transcribe.py, round 3 review: the times of the lines, the voice detector, what a run
leaves in the recording folder, and output on consoles and locales that are not UTF-8.

whisper-cli is replaced by a stand-in that does what the real tool does with `-oj -of
<prefix>`: it writes the JSON file and prints each segment on stdout as UTF-8 text. No model
is needed or loaded, and no audio is recorded."""
import array
import json
import math
import os
import stat
import subprocess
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
segments = json.loads(os.environ.get("STUB_SEGMENTS", "{}")).get(os.path.basename(prefix), [])
with open(prefix + ".json", "w", encoding="utf-8") as f:
    json.dump({"result": {"language": "en"},
               "transcription": [{"offsets": {"from": a, "to": b}, "text": " " + text} for a, b, text in segments]},
              f, ensure_ascii=False)
for a, b, text in segments:                     # whisper-cli prints the results, also with -np
    sys.stdout.buffer.write(f"[{a} --> {b}]   {text}\n".encode("utf-8"))
'''
CYRILLIC_LINE = "Скажіть, будь ласка, як ви будуєте дизайн-систему? И ще одне питання."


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


def track(seconds, speech=(), amplitude=9000):
    """Silence with a tone wherever somebody "speaks": speech is [(from_s, to_s)] or
    [(from_s, to_s, amplitude)]."""
    data = array.array("h", bytes(int(seconds * RATE) * 2))
    for part in speech:
        start, end, amp = part if len(part) == 3 else (*part, amplitude)
        for i in range(int(start * RATE), int(end * RATE)):
            data[i] = int(amp * math.sin(i * 2 * math.pi * 220 / RATE))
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


class TranscribeCase(unittest.TestCase):
    folder_name = "2026-01-15-technical"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        install(self.bin, "whisper-cli", STAND_IN)
        self.model = self.root / "ggml-test.bin"
        self.model.write_bytes(b"not a model")
        self.rec = self.root / "interviews" / self.folder_name
        self.rec.mkdir(parents=True)

    def env(self, segments=None, **extra):
        return child_env(CAREER_KIT_CACHE=self.root / "cache", PATH=self.bin,
                         STUB_SEGMENTS=json.dumps(segments or {}), **extra)

    def transcribe(self, *args, env):
        return run(TRANSCRIBE, *args, "--model", self.model, cwd=self.root, env=env)

    def record(self, mic=((1, 3), (60, 62)), system=((30, 32),), seconds=65):
        write_wav(self.rec / "mic.wav", track(seconds, mic))
        write_wav(self.rec / "system.wav", track(seconds, system))

    def lines(self):
        text = (self.rec / "transcript.md").read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line.startswith("**[")]


class LineTimes(TranscribeCase):
    def test_whisper_output_is_parsed_from_its_json_and_not_from_stdout(self):
        """The stand-in also prints its segments, as whisper-cli does; the transcript comes from the JSON."""
        self.record()
        done = self.transcribe(self.rec, env=self.env({"mic": [[400, 2400, "Hello."]], "system": [[300, 2500, "Hi."]]}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines(), ["**[00:00:01] Me:** Hello.", "**[00:00:29] Interviewer:** Hi."])

    # Until 2.11.0: whisper.cpp writes contiguous segments - the next one starts where the last one
    # ended - so after a cut the next segment usually starts at the end of the speech before it,
    # inside the 0.35 s margin (PAD) kept after that speech. original_time() gave a start to the
    # next chunk only in the last 0.05 s of a chunk, so the answer said at 0:59 was dated 0:03
    # and printed BEFORE the question asked at 0:29 (transcript.md is sorted by time). The
    # docstring promises "The time of a line is the time of its first words".
    def test_a_segment_that_starts_where_the_last_one_ended_gets_the_time_of_its_words(self):
        """Contiguous whisper segments across a cut: each line gets the time of its own words."""
        self.record()
        done = self.transcribe(self.rec, env=self.env({
            "mic": [[400, 2400, "Hello, thanks for the call."], [2400, 5400, "I would start with the users."]],
            "system": [[300, 2500, "How would you approach it?"]]}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines(), ["**[00:00:01] Me:** Hello, thanks for the call.",
                                        "**[00:00:29] Interviewer:** How would you approach it?",
                                        "**[00:00:59] Me:** I would start with the users."])

    # Until 2.11.0: the other side of the same cut - a segment that ends where the next one starts,
    # in the margin before the next chunk's speech, got an end in that next chunk: here the
    # greeting said at 0:01 ended, in transcript.json, at 0:59 (the time of the next answer).
    def test_a_segment_that_ends_where_the_next_speech_starts_keeps_its_own_end(self):
        """In transcript.json a line ends with its own words, not inside the speech that follows the cut."""
        self.record()
        done = self.transcribe(self.rec, env=self.env({
            "mic": [[400, 3700, "Hello, thanks for the call."], [3700, 5400, "I would start with the users."]],
            "system": [[300, 2500, "How would you approach it?"]]}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lines()[-1], "**[00:00:59] Me:** I would start with the users.")
        greeting = json.loads((self.rec / "transcript.json").read_text(encoding="utf-8"))["utterances"][0]
        self.assertEqual(greeting["text"], "Hello, thanks for the call.")
        self.assertLess(greeting["end_ms"], 4000)          # the greeting is spoken from 0:01 to 0:03


class VoiceDetector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load(TRANSCRIBE, "kit_transcribe_round3")

    def test_speech_of_two_levels_with_pauses_is_kept(self):
        """Two speakers at different levels with ordinary pauses (a quarter of the time): both kept."""
        parts, t = [], 0.0
        while t + 5.4 <= 54:
            parts += [(t, t + 2, 9000), (t + 2.7, t + 4.7, 2000)]
            t += 5.4
        regions = self.module.speech_regions(track(54, parts))
        for start, end, _ in parts:
            with self.subTest(speech=(start, end)):
                self.assertTrue(any(s <= start and e >= end for s, e in regions), regions)

    # Until 2.11.0: speech_regions() took the 20th percentile of the frame levels as the room noise
    # and kept only frames 9 dB above it. When speech fills more than 80 % of a track - a mixed
    # recording (--mixed: Zoom, OBS, a phone) of a lively call, where the other side is quieter -
    # that "noise floor" was the quieter speaker's level, and all of that speaker's words were cut
    # out before whisper saw them (a track that is speech from start to end gave no region at
    # all). The docstring promises that silence is cut out, not speech.
    def test_a_quieter_speaker_in_a_mixed_track_is_kept(self):
        """A loud and a 13 dB quieter speaker with short pauses (mixed track): both are kept."""
        parts, t = [], 0.0
        while t + 4.4 <= 44:
            parts += [(t, t + 2, 9000), (t + 2.2, t + 4.2, 2000)]
            t += 4.4
        regions = self.module.speech_regions(track(44, parts))
        for start, end, _ in parts:
            with self.subTest(speech=(start, end)):
                self.assertTrue(any(s <= start and e >= end for s, e in regions), regions)

    def test_a_track_that_is_speech_from_start_to_end_is_kept_whole(self):
        """Speech without a pause is one region over the whole track, not nothing."""
        regions = self.module.speech_regions(track(20, [(0, 20, 3000)]))
        self.assertEqual(len(regions), 1, regions)
        self.assertLessEqual(regions[0][0], 0.05)
        self.assertGreaterEqual(regions[0][1], 19.95)


class NotUtf8(TranscribeCase):
    folder_name = "2026-01-15-Контосо"

    # Until 2.11.0: transcribe.py printed to stdout in the console's encoding. On a Windows console
    # or pipe with cp1252 the last line - "written: <folder>/transcript.md" - raised
    # UnicodeEncodeError when the folder name held letters outside cp1252 (folder names may use
    # any letters). The transcript was already written, but the run ended with a traceback and
    # exit code 1, so it looked failed and got repeated.
    def test_a_non_ascii_folder_is_printed_on_a_cp1252_console(self):
        """A recording folder with Cyrillic letters: exit code 0 and no traceback on a cp1252 console."""
        self.record()
        env = self.env({"mic": [[400, 2400, "Hello."]], "system": [[300, 2500, "Hi."]]},
                       PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        done = self.transcribe(self.rec, env=env)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Контосо", done.stdout)


class CodePage(TranscribeCase):
    # Until 2.11.0: run_whisper() read whisper-cli's output with subprocess.run(text=True) and no
    # encoding, so it was decoded with the locale's code page. whisper-cli prints every segment
    # it recognises on stdout as UTF-8 (also with -np); with cp1252 (Windows) or cp1251 a
    # Cyrillic transcript has bytes those code pages do not define ("с" holds 0x81, "И" 0x98),
    # and the run ended in UnicodeDecodeError after whisper's minutes of work. transcribe.py is
    # the documented route on Windows (SKILL.md: "transcribe.py --mixed").
    def test_whisper_output_is_read_as_utf8_whatever_the_code_page(self):
        """A Cyrillic transcript on a system whose code page is not UTF-8 is written, not a traceback."""
        env = self.env({"mic": [[400, 2400, CYRILLIC_LINE]], "system": []}, PYTHONUTF8="0")
        env.pop("PYTHONIOENCODING", None)
        if os.name != "nt":
            env["LC_ALL"] = "ru_RU.CP1251"
        probe = subprocess.run([sys.executable, "-B", "-c",
                                "import io, sys; io.TextIOWrapper(io.BytesIO(sys.stdin.buffer.read())).read()"],
                               input=CYRILLIC_LINE.encode("utf-8"), capture_output=True, env=env)
        if probe.returncode == 0:
            self.skipTest("this system decodes UTF-8 by default here, so the code page cannot be shown")
        self.record(mic=((1, 3),), system=())
        done = self.transcribe(self.rec, env=env)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(CYRILLIC_LINE, (self.rec / "transcript.md").read_text(encoding="utf-8"))


class Leftovers(TranscribeCase):
    # Until 2.11.0: transcribe_channel() wrote the speech of each track, cut together, to
    # whisper/<track>-speech.wav and left it there: after a run the recording folder held a
    # second copy of everything that was said, on both sides. The documents call whisper/ "raw
    # whisper output" (transcribe.py docstring; SKILL.md, Outputs), and SKILL.md offers
    # "deleting the `.wav` files; the transcript stays" - deleting mic.wav and system.wav as the
    # Outputs table names them left the interview's speech on disk (and in a synced cloud folder).
    def test_no_copy_of_the_speech_stays_in_the_recording_folder(self):
        """After a run the only audio in the recording folder is mic.wav and system.wav."""
        self.record()
        done = self.transcribe(self.rec, env=self.env({"mic": [[400, 2400, "Hello."]], "system": [[300, 2500, "Hi."]]}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(p.relative_to(self.rec).as_posix() for p in self.rec.rglob("*.wav")),
                         ["mic.wav", "system.wav"])
        self.assertTrue((self.rec / "whisper" / "mic.json").is_file())        # whisper's own output stays


class Heading(TranscribeCase):
    # Until 2.11.0: the heading of transcript.md showed meta.json "started" - written by the recorder
    # in UTC ("2026-01-15T08:20:30Z") - cut to "2026-01-15 08:20", which dropped the "Z": a call at
    # 09:20 in Berlin was headed 08:20 with nothing saying UTC, while the notes written from the
    # transcript open with "<HH:MM>-<HH:MM> (<zone>)" (notes-format.md).
    def test_the_start_in_the_heading_says_it_is_utc(self):
        """The start time in the transcript's heading says which time zone it is in."""
        self.record()
        (self.rec / "meta.json").write_text(json.dumps({"started": "2026-01-15T08:20:30Z"}), encoding="utf-8")
        done = self.transcribe(self.rec, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)
        heading = (self.rec / "transcript.md").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(heading, "# Transcript - 2026-01-15 08:20 UTC")

    def test_a_recording_without_a_start_time_has_a_plain_heading(self):
        """No meta.json, or no "started" in it: the heading is "# Transcript" alone."""
        self.record()
        (self.rec / "meta.json").write_text(json.dumps({"started": None}), encoding="utf-8")
        done = self.transcribe(self.rec, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.rec / "transcript.md").read_text(encoding="utf-8").splitlines()[0], "# Transcript")


if __name__ == "__main__":
    unittest.main()
