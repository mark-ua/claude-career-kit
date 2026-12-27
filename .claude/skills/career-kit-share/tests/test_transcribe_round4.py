"""transcribe.py, round 4 review: the order of the talk when whisper's times are a little early,
output of an earlier run, broken bytes, speech left in the temp folder, other people's files.

whisper-cli is replaced by a stand-in that writes what the real tool writes (`-oj -of <prefix>`)
or fails the way it fails. No model is needed or loaded, and no audio is recorded. Every run
gets its own temp folder, so no test looks into or cleans the real one."""
import array
import contextlib
import io
import json
import math
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from _kit import child_env, load, run, script

TRANSCRIBE = script("career-interview-notes", "transcribe.py")
RATE = 16000
STAND_IN = r'''
import json, os, sys, time
args = sys.argv[1:]
prefix, language = args[args.index("-of") + 1], args[args.index("-l") + 1]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as f:
    f.write(language + "\n")
mode = os.environ.get("STUB_MODE", "")
if mode == "unknown language":                  # whisper-cli 1.9: the usage text, exit code 0, no file
    sys.stderr.write("whisper_lang_id: unknown language '%s'\nerror: unknown language '%s'\n\n"
                     "usage: whisper-cli [options] file0 file1 ...\n\noptions:\n" % (language, language))
    sys.stderr.write("  -x N, --an-option N   [0] what it does\n" * 40)
    sys.exit(0)
if mode == "wait":                              # tells the test that whisper works now, then goes on working
    open(os.environ["STUB_LOG"] + ".working", "w").close()
    time.sleep(120)
if mode == "corrected meanwhile":               # somebody puts the old text right while whisper works
    with open(os.environ["STUB_LOG"] + ".path", encoding="utf-8") as f:
        path = f.read()
    with open(path, "ab") as f:
        f.write(b"Put right by hand.\n")
segments = json.loads(os.environ.get("STUB_SEGMENTS", "{}")).get(os.path.basename(prefix), [])
raw = json.dumps({"result": {"language": "en"},
                  "transcription": [{"offsets": {"from": a, "to": b}, "text": " " + text} for a, b, text in segments]},
                 ensure_ascii=False).encode("utf-8")
raw = raw.replace(b"<half>", b"\xd1").replace(b"<tab>", b"\t")
if mode == "cut":
    raw = raw[:len(raw) // 2]
with open(prefix + ".json", "wb") as f:
    f.write(raw)
if mode == "another run":                       # one that works beside this one writes its own text into the output folder
    with open(os.environ["STUB_LOG"] + ".path", encoding="utf-8") as f:
        path = f.read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(raw.replace(b"Both sides here.", b"Another call."))
'''


def install(folder, name, source):
    """Put a stand-in program called <name> into <folder>, runnable on this system."""
    code = folder / f"{name}_stand_in.py"
    code.write_bytes(source.encode("utf-8"))
    if os.name == "nt":
        (folder / f"{name}.cmd").write_bytes(f'@"{sys.executable}" "{code}" %*\r\n'.encode("utf-8"))
    else:
        launcher = folder / name
        launcher.write_bytes(f'#!/bin/sh\nexec "{sys.executable}" "{code}" "$@"\n'.encode("utf-8"))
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


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin, self.temp = self.root / "bin", self.root / "temp"
        self.bin.mkdir()
        self.temp.mkdir()
        install(self.bin, "whisper-cli", STAND_IN)
        self.model = self.root / "ggml-test.bin"
        self.model.write_bytes(b"not a model")
        self.log = self.root / "whisper-runs.txt"
        self.rec = self.root / "interviews" / "2026-01-15-technical"
        self.rec.mkdir(parents=True)

    def env(self, segments=None, mode=""):
        return child_env(CAREER_KIT_CACHE=self.root / "cache", PATH=self.bin, STUB_LOG=self.log, STUB_MODE=mode,
                         STUB_SEGMENTS=json.dumps(segments or {}), TMPDIR=self.temp, TEMP=self.temp, TMP=self.temp)

    def transcribe(self, *args, segments=None, mode=""):
        return run(TRANSCRIBE, *args, "--model", self.model, cwd=self.root, env=self.env(segments, mode))

    def record(self, mic=((1, 3), (60, 62)), system=((30, 32),), seconds=65):
        write_wav(self.rec / "mic.wav", track(seconds, mic))
        write_wav(self.rec / "system.wav", track(seconds, system))

    def whisper_runs(self):
        return self.log.read_text(encoding="utf-8").split() if self.log.exists() else []

    def assertRefused(self, done, *texts):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        for text in texts:
            self.assertIn(text, done.stderr)


class OrderOfTheTalk(Case):
    """Until 2.18.0 a segment that whisper started at, or up to 0.3 s before, the end of a stretch of
    speech got the time of that end, so an answer stood before its question."""

    TALK = [("system", 0.5, 9, "Tell me about your last project."),
            ("mic", 11, 20, "I led the new booking flow."),
            ("system", 22, 58, "How did you know that it worked?"),
            ("mic", 60, 60.45, "Yes."),
            ("system", 62, 74, "When could you start?"),
            ("mic", 76, 88, "We measured the time before and after."),
            ("system", 90, 90.5, "Good."),
            ("mic", 92, 97, "I can start in March.")]

    @classmethod
    def setUpClass(cls):
        cls.module = load(TRANSCRIBE, "kit_transcribe_round4")

    def segments(self, early_ms):
        """What whisper gives for TALK: segments that touch, every boundary <early_ms> before the speech ends."""
        out = {}
        for name in ("mic", "system"):
            parts = [(s, e, text) for who, s, e, text in self.TALK if who == name]
            samples = track(100, [(s, e) for s, e, _ in parts])
            write_wav(self.rec / f"{name}.wav", samples)
            _, chunks = self.module.condense(samples, self.module.speech_regions(samples))
            self.assertEqual(len(chunks), len(parts))
            before, out[name] = 0, []
            for (cs, _, orig), (_, end, text) in zip(chunks, parts):
                stop = int(round((cs + end - orig) * 1000)) - early_ms
                out[name].append([before, stop, text])
                before = stop
        return out

    def test_an_answer_stands_after_its_question(self):
        """Boundaries from 0.1 s late to 0.3 s early, a "Yes." among the answers: the talk keeps its order and times."""
        for early in (-100, 0, 100, 200, 300):
            with self.subTest(early_ms=early):
                done = self.transcribe(self.rec, segments=self.segments(early))
                self.assertEqual(done.returncode, 0, done.stderr)
                lines = json.loads((self.rec / "transcript.json").read_text(encoding="utf-8"))["utterances"]
                self.assertEqual([u["text"] for u in lines], [text for _, _, _, text in self.TALK])
                for line, (_, start, _, _) in zip(lines, self.TALK):
                    self.assertAlmostEqual(line["start_ms"] / 1000, start, delta=0.6)
                    self.assertLessEqual(line["start_ms"], line["end_ms"])

    def test_a_segment_that_belongs_to_the_stretch_before_stays_there(self):
        """The last words before a cut, a segment that spans a cut, and one that is the first line of its
        own short stretch keep their time."""
        chunks = [(0.0, 2.7, 10.0), (3.4, 6.1, 100.0)]              # condensed start, end; start in the recording
        cases = {"the last word, ended where the speech ends": [(400, 2050, "a"), (2050, 2350, "b"), (2350, 5700, "c")],
                 "the last word, ended in the silence": [(400, 2100, "a"), (2100, 3000, "b"), (3000, 5700, "c")],
                 "words on both sides of the cut": [(400, 1000, "a"), (1000, 4470, "b"), (4470, 5700, "c")]}
        for name, segments in cases.items():
            with self.subTest(case=name):
                starts = [start for start, _, _ in self.module.map_back(segments, chunks)]
                self.assertEqual(starts[1], 10000 + segments[1][0])
        short_first = [(0.0, 1.0, 10.0), (1.7, 6.1, 100.0)]          # 0.3 s of speech, a cut, 3.7 s of speech
        self.assertEqual(self.module.map_back([(350, 5700, "Yes. I would.")], short_first)[0][0], 10350)

    def test_a_short_answer_whose_line_ends_late_keeps_its_time(self):
        """"Yes." at 0:15 and the next speech at 1:00: a line that ends a moment after that speech began in
        whisper's audio is still the answer of 0:15, also when it is the only line of its stretch."""
        chunks = [(0.0, 5.0, 11.35), (5.7, 9.7, 59.65)]              # speech from 11.7 to 16.0 s, and from 60 s on
        for segments in ([(350, 4250, "I read it."), (4250, 6100, "Yes."), (6100, 9350, "Later words.")],
                         [(4350, 6100, "Yes."), (6100, 9350, "Later words.")]):
            with self.subTest(first=segments[0][2]):
                mapped = {text: start for start, _, text in self.module.map_back(segments, chunks)}
                self.assertLess(mapped["Yes."], 16000)
                self.assertGreaterEqual(mapped["Later words."], 59650)
        one_word = [(0.0, 1.0, 14.65), (1.7, 6.0, 59.65)]            # 0.3 s of speech between two silences
        for end in (2000, 2100, 2300):
            with self.subTest(alone_until=end):
                mapped = self.module.map_back([(350, end, "Yes."), (end, 5650, "Later words.")], one_word)
                self.assertEqual(mapped[0][0], 15000)

    def test_times_of_one_track_never_go_back(self):
        """Whatever the boundaries are, each line of a track starts no earlier than the line before it."""
        chunks, at, orig = [], 0.0, 1.0
        for length in (0.9, 3.1, 1.0, 0.9, 5.3, 1.3):                # stretches with their margins
            chunks.append((at, at + length, orig))
            at, orig = at + length + 0.7, orig + length + 9
        for step in range(130, 1500, 70):
            for shift in range(0, step, 35):
                times = list(range(shift, int(at * 1000), step))
                mapped = self.module.map_back([(a, b, "x") for a, b in zip(times, times[1:])], chunks)
                starts = [start for start, _, _ in mapped]
                self.assertEqual(starts, sorted(starts), (step, shift))
                self.assertTrue(all(start <= end for start, end, _ in mapped), (step, shift))


class OldOutput(Case):
    # Until 2.18.0: whisper-cli answers a language code it does not know with its usage text and exit
    # code 0 and writes nothing; transcribe.py then read whisper/mic.json of the run before and
    # reported success, with the old text in transcript.md.
    def test_a_run_that_wrote_nothing_is_a_failure(self):
        """Whisper wrote no file: exit code 1 with whisper's own words, not the text of the run before, which stays."""
        self.record()
        first = self.transcribe(self.rec, segments={"mic": [[400, 2400, "An earlier guess."]], "system": []})
        self.assertEqual(first.returncode, 0, first.stderr)
        before = {p: p.read_bytes() for p in self.rec.rglob("*.json")}
        done = self.transcribe(self.rec, "--language", "xq", mode="unknown language")
        self.assertRefused(done, "wrote no result", "error: unknown language 'xq'", "run again")
        self.assertNotIn("--an-option", done.stderr)               # not the option list
        self.assertNotIn("written:", done.stdout)
        self.assertEqual({p: p.read_bytes() for p in self.rec.rglob("*.json")}, before)
        again = self.transcribe(self.rec, segments={"mic": [[400, 2400, "The right words."]], "system": []})
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("The right words.", (self.rec / "transcript.md").read_text(encoding="utf-8"))

    def test_a_country_code_is_answered_with_the_language_code(self):
        """--language ua, cz, JP: refused before whisper runs, with the code that is meant."""
        self.record()
        for code, meant in (("ua", "uk (Ukrainian)"), ("cz", "cs (Czech)"), ("JP", "ja (Japanese)"),
                            ("se", "sv (Swedish)"), ("us", "en (English)")):
            with self.subTest(code=code):
                self.assertRefused(self.transcribe(self.rec, "--language", code), meant)
        self.assertEqual(self.whisper_runs(), [])

    def test_codes_that_are_languages_go_to_whisper(self):
        """uk, ca, be and si name languages as well as countries: whisper gets them."""
        self.record()
        for code in ("uk", "ca", "be", "si"):
            self.assertEqual(self.transcribe(self.rec, "--language", code).returncode, 0)
        self.assertEqual(sorted(set(self.whisper_runs())), ["be", "ca", "si", "uk"])


class BrokenBytes(Case):
    # Until 2.18.0: one byte that is not UTF-8 in whisper's JSON ended the run with "cannot read
    # whisper output" after the whole transcription.
    def test_half_a_letter_costs_that_letter_only(self):
        """The transcript is written, the broken places are counted in a note, a real U+FFFD is not."""
        self.record()
        done = self.transcribe(self.rec, segments={
            "mic": [[400, 2400, "Вітаю всіх, дяку<half>, так<half>"], [3450, 5400, "Sign \ufffd stays."]],
            "system": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("note: 2 place(s) in whisper's text for mic-speech.wav hold half a letter", done.stdout)
        text = (self.rec / "transcript.md").read_text(encoding="utf-8")
        self.assertIn("Вітаю всіх, дяку\ufffd, так\ufffd", text)
        self.assertIn("Sign \ufffd stays.", text)

    def test_a_control_character_in_the_text_is_no_reason_to_stop(self):
        """A bare tab inside a text (not allowed in strict JSON) does not cost the transcription."""
        self.record()
        done = self.transcribe(self.rec, segments={"mic": [[400, 2400, "one<tab>two"]], "system": []})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("half a letter", done.stdout)

    def test_a_cut_off_file_stays_an_error(self):
        """JSON that ends in the middle: exit code 1 and no transcript."""
        self.record()
        done = self.transcribe(self.rec, segments={"mic": [[400, 2400, "Hello."]]}, mode="cut")
        self.assertRefused(done, "cannot read whisper output for mic-speech.wav")
        self.assertFalse((self.rec / "transcript.md").exists())


class SpeechInTheTempFolder(Case):
    # Until 2.18.0: SIGTERM and SIGHUP (the Terminal window is closed) ended the script at once, and
    # career-kit-speech-*/mic-speech.wav, the user's speech, stayed in the system's temp folder.
    @unittest.skipIf(os.name == "nt", "a process cannot get these signals on Windows")
    def test_a_stopped_run_leaves_no_speech(self):
        """SIGTERM and SIGHUP while whisper works: the temp folder is empty and whisper is stopped."""
        self.record()
        working = Path(str(self.log) + ".working")
        for name in ("SIGTERM", "SIGHUP"):
            if signal.getsignal(getattr(signal, name)) is signal.SIG_IGN:
                continue                          # the tests run under nohup, and so does the script
            with self.subTest(signal=name):
                working.unlink(missing_ok=True)
                command = [sys.executable, "-B", str(TRANSCRIBE), str(self.rec), "--model", str(self.model)]
                proc = subprocess.Popen(command, cwd=str(self.root), env=self.env(mode="wait"), text=True,
                                        encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(lambda p=proc: p.poll() is None and p.kill())
                deadline = time.monotonic() + 90
                while not working.exists() and time.monotonic() < deadline and proc.poll() is None:
                    time.sleep(0.05)
                self.assertTrue(working.exists(), "whisper's stand-in did not start")
                self.assertEqual(len(list(self.temp.rglob("*.wav"))), 1)
                number = getattr(signal, name)
                proc.send_signal(number)
                _, err = proc.communicate(timeout=60)        # whisper's stand-in would work for two minutes
                self.assertEqual(list(self.temp.iterdir()), [])
                self.assertEqual(proc.returncode, 128 + number)
                self.assertIn("stopped from outside", err)
                self.assertNotIn("Traceback", err)

    def old(self, name, days):
        folder = self.temp / name
        folder.mkdir()
        (folder / "mic-speech.wav").write_bytes(bytes(44))
        then = time.time() - days * 24 * 3600
        os.utime(folder, (then, then))
        return folder

    def test_what_a_killed_run_left_is_removed_after_a_day(self):
        """Folders with the script's own names, older than a day, go with a note; everything else stays."""
        gone = [self.old("career-kit-speech-ab12_xyz", 3), self.old("career-kit-audio-zzzz9999", 2)]
        kept = [self.old("career-kit-speech-cd34efgh", 0.3), self.old("career-kit-speech-notes of mine", 9),
                self.old("career-kit-test-ab12cdef", 9), self.old("other-ab12cdef", 9)]
        self.record()
        done = self.transcribe(self.rec)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([p.name for p in gone if p.exists()], [])
        self.assertEqual([p.name for p in kept if not p.exists()], [])
        self.assertEqual(done.stdout.count("note: removed "), 2)

    @unittest.skipIf(os.name == "nt", "links need a privilege on Windows")
    def test_a_link_in_the_temp_folder_is_not_followed(self):
        """A link with the script's name for a folder: neither the link nor what it points to is touched."""
        target = self.root / "my recordings"
        target.mkdir()
        (target / "call.wav").write_bytes(bytes(44))
        then = time.time() - 9 * 24 * 3600
        os.utime(target, (then, then))
        link = self.temp / "career-kit-speech-ab12cdef"
        link.symlink_to(target, target_is_directory=True)
        os.utime(link, (then, then), follow_symlinks=False)
        self.record()
        self.assertEqual(self.transcribe(self.rec).returncode, 0)
        self.assertTrue((target / "call.wav").exists())


class WithACall(Case):
    """The recording folder, and one mixed file in another folder."""
    def setUp(self):
        super().setUp()
        self.downloads = self.root / "Downloads"
        self.downloads.mkdir()
        self.call = self.downloads / "Fabrikam call.wav"
        write_wav(self.call, track(10, [(1, 3)]))

    def mixed(self, *args, text="Both sides here."):
        return self.transcribe("--mixed", *args, segments={"mixed": [[400, 2400, text]]})

    def files(self, folder):
        """{path: bytes} of every file in a folder."""
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class OtherFiles(WithACall):
    # Until 2.18.0: `--mixed <file>` without --out wrote transcript.md, transcript.json and
    # transcribe.log next to the file, over files of these names that it had not made, and a second
    # `--mixed` run into the same --out replaced the first transcript without a word.

    def test_a_file_that_it_did_not_write_stays_what_it_was(self):
        """transcript.md, transcript.json, transcribe.log or whisper/mixed.json of something else next to the
        audio: refused before whisper runs, --out is named, nothing is changed or added."""
        cases = {"transcript.md": "# Transcript of the Tailspin Toys webinar\n",
                 "transcript.json": '{"other": "document"}\n',
                 "transcribe.log": "a log of another program\n", "whisper/mixed.json": '{"a": "setting"}\n',
                 "whisper": "a file\n"}
        for name, text in cases.items():
            with self.subTest(file=name):
                path = self.downloads / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(text.encode("utf-8"))
                before = sorted(p.name for p in self.downloads.rglob("*"))
                self.assertRefused(self.mixed(self.call), path.name, "it is not written over", "--out <new folder>")
                self.assertEqual(path.read_bytes(), text.encode("utf-8"))
                self.assertEqual(sorted(p.name for p in self.downloads.rglob("*")), before)
                path.unlink()
                if path.parent != self.downloads:
                    path.parent.rmdir()
        self.assertEqual(self.whisper_runs(), [])
        self.assertEqual(self.mixed(self.call, "--out", self.root / "new").returncode, 0)

    def test_the_same_recording_can_be_run_again(self):
        """A second run on the same file replaces its own transcript, also when the file was moved or renamed."""
        self.assertEqual(self.mixed(self.call, text="First.").returncode, 0)
        done = self.mixed(self.call, text="Second.")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Second.", (self.downloads / "transcript.md").read_text(encoding="utf-8"))
        moved = self.root / "call of Thursday.wav"
        self.call.replace(moved)
        done = self.mixed(moved, "--out", self.downloads, text="Third.")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Third.", (self.downloads / "transcript.md").read_text(encoding="utf-8"))

    def test_a_run_that_failed_can_be_run_again(self):
        """What a failed first run leaves (transcribe.log, whisper/) does not stand in the way of the next."""
        failed = self.transcribe("--mixed", self.call, "--language", "xq", mode="unknown language")
        self.assertEqual(failed.returncode, 1)
        self.assertTrue((self.downloads / "transcribe.log").exists())
        done = self.mixed(self.call)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_second_recording_does_not_replace_the_first_transcript(self):
        """Another call of the same name and length into the same --out is refused; the first transcript stays."""
        out = self.root / "out"
        self.assertEqual(self.mixed(self.call, "--out", out).returncode, 0)
        before = (out / "transcript.md").read_bytes()
        other = self.root / "Fabrikam call.wav"
        write_wav(other, track(10, [(2, 4)]))
        done = self.mixed(other, "--out", out, text="Another call.")
        self.assertRefused(done, "is the transcript of another recording", "--out <new folder>")
        self.assertEqual((out / "transcript.md").read_bytes(), before)

    def test_a_transcript_of_an_older_version(self):
        """What 2.18.0 wrote says neither which recording it is from nor whether somebody has corrected it: it stays, for the
        two tracks of a folder and for a mixed file, and a new folder gets the new one."""
        self.record()
        for folder, names, again in ((self.rec, ("mic", "system"), lambda *out: self.transcribe(self.rec, *out)),
                                     (self.downloads, ("mixed",), lambda *out: self.mixed(self.call, *out))):
            with self.subTest(tracks=names):
                (folder / "transcript.json").write_bytes(json.dumps({
                    "started": "", "duration_seconds": 10, "model": "ggml-test.bin", "languages": dict.fromkeys(names, "en"),
                    "utterances": []}).encode("utf-8"))
                (folder / "transcript.md").write_bytes(b"# Transcript\n\nLength 0 min 10 s \xc2\xb7 model x\n\nPut right by hand.\n")
                before = self.files(folder)
                self.assertRefused(again(), "comes from a version before 2.19", "--out <new folder>")
                self.assertEqual(self.files(folder), before)
                self.assertEqual(again("--out", self.root / names[0]).returncode, 0)
                self.assertTrue((self.root / names[0] / "transcript.md").exists())
                self.assertEqual(self.files(folder), before)

    def test_a_recording_folder_that_holds_the_transcript_of_a_mixed_file(self):
        """A transcript of a mixed file, or a transcript.md from elsewhere, is not replaced by the two tracks'."""
        self.record()
        self.assertEqual(self.mixed(self.call, "--out", self.rec).returncode, 0)
        self.assertRefused(self.transcribe(self.rec), "is the transcript of another recording", "--out <new folder>")
        for name in ("transcript.json", "transcript.md"):
            (self.rec / name).unlink()
        (self.rec / "transcript.md").write_bytes(b"What the meeting tool wrote\n")
        self.assertRefused(self.transcribe(self.rec), "transcript.md", "--out <new folder>")

    def test_the_meta_json_of_another_program_costs_no_transcript(self):
        """A meta.json next to the audio that is a list, or whose start is a number, is left alone after whisper ran."""
        for content in (b"[1, 2]", b'{"started": 17}'):
            with self.subTest(content=content):
                (self.downloads / "meta.json").write_bytes(content)
                done = self.mixed(self.call)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((self.downloads / "transcript.md").read_text(encoding="utf-8").splitlines()[0],
                                 "# Transcript")


class CorrectedText(WithACall):
    # In the preview of 2.19.0 a second run on the same recording replaced a transcript.md that somebody had put right, and
    # any other pair of tracks in the folder counted as the same recording, since all are called mic.wav and system.wav.
    def both(self):
        """The two kinds of a run: (name, output folder, the run with a text for whisper and more arguments)."""
        self.record()
        return (("two tracks", self.rec, lambda text, *more, **kw: self.transcribe(
                    self.rec, *more, segments={"mic": [[400, 2400, text]]}, **kw)),
                ("one file", self.downloads, lambda text, *more, **kw: self.transcribe(
                    "--mixed", self.call, *more, segments={"mixed": [[400, 2400, text]]}, **kw)))

    def test_what_was_put_right_by_hand_stays(self):
        """A changed transcript.md or transcript.json: refused before whisper runs, every file is what it was, and the new
        transcript goes where --out says."""
        for kind, folder, again in self.both():
            self.assertEqual(again("First.").returncode, 0)
            clean = self.files(folder)
            for name, change in (("transcript.md", lambda b: b + b"\nPut right by hand.\n"),
                                 ("transcript.md", lambda b: b.replace(b"First.", b"The first.")),
                                 ("transcript.md", lambda b: b.replace(b"\n", b"\r\n")),
                                 ("transcript.json", lambda b: b.replace(b"First.", b"The first."))):
                with self.subTest(kind=kind, file=name):
                    (folder / name).write_bytes(change(clean[name]))
                    before, runs = self.files(folder), self.whisper_runs()
                    self.assertRefused(again("Second."), name, "was changed after this script wrote it", "--out <new folder>")
                    self.assertEqual((self.files(folder), self.whisper_runs()), (before, runs))
                    (folder / name).write_bytes(clean[name])
            (folder / "transcript.md").write_bytes(b"Put right by hand.\n")
            out = self.root / kind
            done = again("Second.", "--out", out)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("Second.", (out / "transcript.md").read_text(encoding="utf-8"))
            self.assertEqual((folder / "transcript.md").read_bytes(), b"Put right by hand.\n")

    def test_what_nobody_touched_is_replaced(self):
        """A second and a third run on the same recording, also when only the transcript.md was taken away."""
        for kind, folder, again in self.both():
            with self.subTest(kind=kind):
                for text in ("First.", "Second.", "Third."):
                    done = again(text)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertIn(text, (folder / "transcript.md").read_text(encoding="utf-8"))
                (folder / "transcript.md").unlink()
                self.assertEqual(again("Fourth.").returncode, 0)
                self.assertEqual([p.name for p in folder.iterdir() if p.name.endswith(".part")], [])

    def test_another_pair_of_tracks_in_the_folder_is_another_recording(self):
        """The same names, the same length, one track changed: the transcript of the first call stays."""
        self.record(mic=[(1, 3)], system=[(3, 5)], seconds=10)
        self.assertEqual(self.transcribe(self.rec, segments={"mic": [[50, 500, "Call one."]]}).returncode, 0)
        for track_name, speech in (("mic.wav", (2, 4)), ("system.wav", (5, 7))):
            with self.subTest(changed=track_name):
                old = (self.rec / track_name).read_bytes()
                write_wav(self.rec / track_name, track(10, [speech]))
                before = self.files(self.rec)
                self.assertRefused(self.transcribe(self.rec, segments={"mic": [[50, 500, "Call two."]]}),
                                   "is the transcript of another recording", "--out <new folder>")
                self.assertEqual(self.files(self.rec), before)
                (self.rec / track_name).write_bytes(old)

    def test_the_date_comes_from_the_recording_and_not_from_the_new_folder(self):
        """--out for two tracks: the recording folder stays as it is, and its meta.json says when the call was."""
        self.record()
        (self.rec / "meta.json").write_bytes(b'{"started": "2026-05-03T12:00:00Z"}')
        before, out = self.files(self.rec), self.root / "again"
        out.mkdir()
        (out / "meta.json").write_bytes(b'{"started": "2020-01-01T00:00:00Z"}')
        done = self.transcribe(self.rec, "--out", out)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.files(self.rec), before)
        self.assertEqual((out / "transcript.md").read_text(encoding="utf-8").splitlines()[0],
                         "# Transcript - 2026-05-03 12:00 UTC")

    def test_a_text_that_is_put_right_while_whisper_works_stays_too(self):
        """Whisper takes minutes, and the old transcript is there to read and to correct: the new one gets a folder."""
        for kind, folder, again in self.both():
            with self.subTest(kind=kind):
                self.assertEqual(again("First.").returncode, 0)
                Path(str(self.log) + ".path").write_text(str(folder / "transcript.md"), encoding="utf-8")
                done = again("Second.", mode="corrected meanwhile")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("goes into a folder of its own", done.stdout)
                old = (folder / "transcript.md").read_text(encoding="utf-8")
                self.assertTrue("First." in old and "Put right by hand." in old and "Second." not in old, old)
                new, = folder.glob("transcript-*/transcript.md")
                self.assertIn("Second.", new.read_text(encoding="utf-8"))
                self.assertIn(str(new), done.stdout)

    def pair(self, module):
        """An old pair in the recording folder, as put() gets it: ({path: old text}, {path: its SHA-256})."""
        old = {self.rec.resolve() / "transcript.md": b"old text\n", self.rec.resolve() / "transcript.json": b"{}"}
        for path in list(self.rec.resolve().iterdir()):
            path.unlink()
        for path, content in old.items():
            path.write_bytes(content)
            path.chmod(0o600)
        return old, {path: module.sha256_of(path) for path in old}

    def there(self):
        return {path: path.read_bytes() for path in self.rec.resolve().iterdir()}

    def test_a_file_that_cannot_be_written_costs_nothing_that_is_there(self):
        """A full disk, or a transcript.json that another program holds open: both files are what they were, nothing is left
        beside them, and so the next run finds them as this script wrote them."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_put")
        real, opened, made = {name: getattr(os, name) for name in ("replace", "rename", "link")}, open, os.open

        def broken(suffixes, error):              # the renaming of transcript.json, or of what gets this name, fails, and a new file too
            def patched(name):
                def call(source, target):
                    if "transcript.json" in (Path(source).name, Path(target).name) and Path(source).suffix in suffixes:
                        raise error
                    return real[name](source, target)
                return mock.patch.object(os, name, call)

            def make(path, flags, *more, **named):
                if Path(str(path)).name == "transcript.json" and flags & os.O_EXCL and suffixes != (".json",):
                    raise error
                return made(path, flags, *more, **named)
            return [*(patched(name) for name in real), mock.patch.object(os, "open", make)]

        class Full(io.BytesIO):
            def write(self, content):
                raise OSError(28, "No space left on device")

        def full(path, mode="r", **more):         # an empty file is made, and nothing goes into it
            f = opened(path, mode, **more)
            if ".transcript.json." not in Path(path).name or "w" not in mode:
                return f
            f.close()
            return Full()

        self.addCleanup(mock.patch.stopall)
        mock.patch.object(module.time, "sleep", lambda seconds: None).start()      # Windows: six tries
        for name, patches, words in (
                ("held", broken((".json",), PermissionError(13, "in use")), "in use"),
                ("only the last step", broken((".part",), PermissionError(13, "in use just now")), "in use just now"),
                ("full", [mock.patch.object(module, "open", full, create=True)], "No space left on device")):
            for text in (b"new", None):           # None: the same words as before, which are not this run's to take away
                with self.subTest(name=name, text=text), contextlib.ExitStack() as stack:
                    old, seen = self.pair(module)
                    for patch in patches:
                        stack.enter_context(patch)
                    path, why = module.put({path: text or old[path] for path in old}, seen)
                    self.assertEqual((path.name, words in why), ("transcript.json", True), why)
                    self.assertEqual(self.there(), old)
                    if os.name != "nt":
                        self.assertEqual({stat.S_IMODE(path.stat().st_mode) for path in old}, {0o600})
                    if text:                      # without the old texts it is the caller's: whisper's own output
                        with self.assertRaises(OSError):
                            module.put(dict.fromkeys(old, text))
                        self.assertEqual(self.there(), old)
        old, seen = self.pair(module)
        with contextlib.ExitStack() as stack, self.assertRaises(MemoryError):
            for patch in broken((".part",), MemoryError()):
                stack.enter_context(patch)
            module.put(dict.fromkeys(old, b"new"), seen)
        self.assertEqual(self.there(), old)
        with contextlib.redirect_stderr(io.StringIO()) as said, contextlib.ExitStack() as stack:      # nor can the old file come back
            for patch in broken((".part", ".old"), PermissionError(13, "in use for long")):
                stack.enter_context(patch)
            self.assertIn("in use for long", module.put(dict.fromkeys(old, b"new"), seen)[1])
        rest, = self.rec.resolve().glob(".transcript.json.*.old")      # it stays, and the message names it
        self.assertIn(f"{rest} is the old transcript.json", said.getvalue())
        self.assertEqual((rest.read_bytes(), (self.rec / "transcript.md").read_bytes()), (b"{}", b"old text\n"))
        old, seen = self.pair(module)             # there was no transcript.json: none is left behind
        gone = self.rec.resolve() / "transcript.json"
        gone.unlink()
        with contextlib.ExitStack() as stack:
            for patch in broken((".part",), PermissionError(13, "in use")):
                stack.enter_context(patch)
            self.assertIn("in use", module.put(dict.fromkeys(old, b"new"), {path: seen[path] for path in seen if path != gone})[1])
        self.assertEqual(self.there(), {path: old[path] for path in old if path != gone})

    def test_a_transcript_that_cannot_take_the_old_place_gets_a_folder(self):
        """Whisper may have worked for an hour, and the old file is locked, or the disk knows no rights: the words are kept."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_locked")
        self.assertEqual(self.mixed(self.call, text="First.").returncode, 0)
        before = self.files(self.downloads)
        replace = os.replace

        def locked(source, target):
            if Path(source).name in ("transcript.md", "mixed.json") and "transcript-" not in str(source):
                raise PermissionError(1, "Operation not permitted")
            return replace(source, target)

        def no_rights(source, target):
            raise PermissionError(1, "Operation not permitted")

        one_name = mock.patch.object(os, "link", mock.Mock(side_effect=OSError(45, "Operation not supported")))
        linked = os.link

        def only_the_second(source, target):      # transcript.md is a link to a file on a disk of another kind
            if ".md" in Path(source).name or ".md" in Path(target).name:
                raise OSError(45, "Operation not supported")
            return linked(source, target)
        for name, patch, folders in (("locked", mock.patch.object(os, "replace", locked), 1),
                                     *([("one name", one_name, 1), ("one of the two", mock.patch.object(os, "link", only_the_second), 1)] if os.name != "nt" else []),
                                     ("no rights", mock.patch.object(module.shutil, "copymode", no_rights), 0)):
            with self.subTest(name=name), contextlib.redirect_stdout(io.StringIO()) as said, patch, \
                    mock.patch.dict(os.environ, self.env({"mixed": [[400, 2400, "Second."]]})), \
                    mock.patch.multiple(module, clean_up_when_stopped=mock.DEFAULT, remove_leftovers=mock.DEFAULT), \
                    mock.patch.object(module.time, "sleep", lambda seconds: None), \
                    mock.patch.object(sys, "argv", [str(TRANSCRIBE), "--mixed", str(self.call), "--model", str(self.model)]):
                module.main()
            found = list(self.downloads.glob("transcript-*/transcript.md"))
            self.assertEqual(len(found), folders)
            self.assertIn("Second.", (found or [self.downloads / "transcript.md"])[0].read_text(encoding="utf-8"))
            if folders:
                self.assertIn("cannot be written ([Errno 1] Operation not permitted" if name == "locked" else
                              "cannot be replaced safely on this disk", said.getvalue())
                self.assertEqual((self.downloads / "transcript.md").read_bytes(), before["transcript.md"])
                shutil.rmtree(found[0].parent)

    def test_a_text_that_is_saved_at_any_moment_of_the_replacement_stays(self):
        """An editor writes into the file, puts a new one over it or renames the old one first - before every single call
        that the replacement makes to the system. vim on macOS writes into the file that it has open and makes an empty one
        when that has no name just then. In the preview of 2.19.0 a text that was saved after the last look at it went without
        a word. links=False: exFAT and some network drives have no link(), and there both files stay as they are."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_moments")
        real, opened = {name: getattr(os, name) for name in ("replace", "rename", "link", "unlink", "stat", "lstat", "open")}, open
        text = b"Put right by hand.\n"

        def into_it(path):
            path.write_bytes(text)

        def over_it(path):
            path.with_name("editor.tmp").write_bytes(text)
            real["replace"](path.with_name("editor.tmp"), path)

        def old_one_first(path):
            before = path.with_name("editor.bak")
            if path.exists():
                real["rename"](path, before)
            path.write_bytes(text)
            if before.exists():
                real["unlink"](before)

        def as_vim(path):
            held.seek(0)
            held.truncate()
            held.write(text)
            if not path.exists():
                path.touch()

        def run(save, path, moment, broken=False, links=True):
            """The answer and the number of calls of one replacement with a save before the call <moment>; broken: the new
            transcript.json cannot have its name, so that both old files have to come back."""
            count, busy = 0, False

            def tick():
                nonlocal count, busy
                if not busy:
                    count += 1
                    if count == moment:
                        busy = True
                        save(path)
                        busy = False

            def ticking(call):
                def ticked(*args, **more):
                    tick()
                    if broken and not busy and len(args) > 1 and "transcript.json" in (
                            Path(str(args[0])).name if call is real["open"] else "", str(args[0]).endswith(".part") and Path(str(args[1])).name):
                        raise PermissionError(13, "in use")
                    if call is real["link"] and not links:
                        raise OSError(45, "Operation not supported")
                    return call(*args, **more)
                return ticked

            with contextlib.ExitStack() as stack, contextlib.redirect_stderr(io.StringIO()):
                for name, call in real.items():
                    stack.enter_context(mock.patch.object(os, name, ticking(call)))
                stack.enter_context(mock.patch.object(module, "open", ticking(opened), create=True))
                stack.enter_context(mock.patch.object(module.time, "sleep", ticking(lambda seconds: None)))
                return module.put(dict.fromkeys(old, b"new"), seen), count

        for save in (into_it, over_it, old_one_first, *([as_vim] if os.name != "nt" else [])):
            for number, broken, links in ((0, False, True), (1, False, True), (0, True, True), (1, True, True),
                                          *([(0, False, False), (1, False, False)] if os.name != "nt" else [])):
                moment, calls = 1, 1
                while moment <= calls:
                    old, seen = self.pair(module)
                    path = list(old)[number]
                    # Only vim keeps the file open; on Windows such a file cannot be renamed at all.
                    with open(path, "r+b", buffering=0) if save.__name__ == "as_vim" else contextlib.nullcontext() as held:
                        changed, calls = run(save, path, moment, broken, links)
                    there = self.there()
                    late = save is as_vim and moment > calls - 6         # it writes when the last look is over: the docstring says so
                    if moment <= calls and not late:
                        with self.subTest(save=save.__name__, file=path.name, moment=moment, broken=broken, links=links):
                            self.assertEqual(there.pop(path), text)
                            other, = set(old) - {path}
                            self.assertEqual(there, {other: old[other] if changed else b"new"})
                            self.assertTrue(changed is None or changed == (path, module.CHANGED) or broken and "in use" in changed[1]
                                            or not links and "where a file has one name only" in changed[1], changed)
                    moment += 1
                self.assertGreater(moment, 8)
        old, seen = self.pair(module)
        self.assertEqual((module.put(dict.fromkeys(old, b"new"), seen), self.there()), (None, dict.fromkeys(old, b"new")))

    def test_a_file_that_is_gone_or_still_open_in_the_middle_of_the_replacement(self):
        """An editor that has just renamed the old text is in the middle of saving: nothing is written. What a program writes
        into the old file, which it had open all the time, gets its name back when it comes within a moment."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_open")
        old, seen = self.pair(module)
        path, other = old
        path.unlink()
        self.assertEqual(module.put(dict.fromkeys(old, b"new"), seen), (path, module.CHANGED))
        self.assertEqual(self.there(), {other: b"{}"})
        if os.name == "nt":                       # there a file that a program has open cannot be renamed
            return
        old, seen = self.pair(module)
        with open(path, "ab", buffering=0) as held, mock.patch.object(
                module.time, "sleep", lambda seconds: held.write(b"Put right by hand.\n")):
            self.assertEqual(module.put(dict.fromkeys(old, b"new"), seen), (path, module.CHANGED))
        self.assertEqual(self.there(), {path: b"old text\nPut right by hand.\n", other: b"{}"})
        old, seen = self.pair(module)                 # saved over the new text, from a window that still showed the old one
        with mock.patch.object(module.time, "sleep", lambda seconds: path.write_bytes(b"Put right by hand.\n")):
            self.assertEqual(module.put(dict.fromkeys(old, b"new"), seen), (path, module.CHANGED))
        self.assertEqual(self.there(), {path: b"Put right by hand.\n", other: b"{}"})

    def test_an_empty_file_in_the_place_of_the_old_text_gets_a_second(self):
        """vim leaves it empty, and the old text takes the place. A program that fills it a moment later keeps its text."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_empty")
        path, source, waits = self.downloads / "transcript.md", self.downloads / "lies aside", []
        for late in (None, 1, 19):
            with self.subTest(late=late):
                path.write_bytes(b"")
                source.write_bytes(b"old text\n")
                waits.clear()

                def wait(seconds):
                    waits.append(seconds)
                    if len(waits) == late:
                        path.write_bytes(b"Put right by hand.\n")

                with mock.patch.object(module.time, "sleep", wait):
                    if late:
                        self.assertRaises(module.Edited, module.settle_back, source, path)
                    else:
                        module.settle_back(source, path)
                self.assertEqual(path.read_bytes(), b"Put right by hand.\n" if late else b"old text\n")
        self.assertGreater(sum(waits), 0.9)

    def test_a_text_that_is_saved_after_the_last_look_stays_and_the_new_one_gets_a_folder(self):
        """The whole run, with a save between the second look at the old files and their replacement."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_whole_run")
        self.assertEqual(self.mixed(self.call, text="First.").returncode, 0)
        put = module.put
        for name in ("transcript.md", "transcript.json"):
            path = self.downloads / name
            before = self.files(self.downloads)
            corrected = before[name].replace(b"First.", b"Put right by hand.")

            def late(files, seen=None):
                if path in files:
                    path.write_bytes(corrected)
                return put(files, seen)

            with self.subTest(file=name), contextlib.redirect_stdout(io.StringIO()) as said, \
                    mock.patch.dict(os.environ, self.env({"mixed": [[400, 2400, "Second."]]})), mock.patch.object(module, "put", late), \
                    mock.patch.multiple(module, clean_up_when_stopped=mock.DEFAULT, remove_leftovers=mock.DEFAULT), \
                    mock.patch.object(sys, "argv", [str(TRANSCRIBE), "--mixed", str(self.call), "--model", str(self.model)]):
                module.main()
                new, = self.downloads.glob("transcript-*/transcript.md")
                self.assertIn("Second.", new.read_text(encoding="utf-8"))
                self.assertIn(f"written: {new}", said.getvalue())
                self.assertIn(f"note: {path} was changed after this script wrote it", said.getvalue())
                self.assertEqual({n: (self.downloads / n).read_bytes() for n in ("transcript.md", "transcript.json")},
                                 dict({n: before[n] for n in ("transcript.md", "transcript.json")}, **{name: corrected}))
            shutil.rmtree(new.parent)
            path.write_bytes(before[name])

    def test_a_stop_in_the_middle_of_the_replacement_waits_for_its_end(self):
        """The window is closed, or Ctrl-C pressed, between two renamings: both new files stand there, and then the run ends."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_stop")
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))   # a job in
        old, seen = self.pair(module)                                                    # the background ignores it
        replace = os.replace

        def stopped(source, target):
            signal.raise_signal(signal.SIGINT)
            return replace(source, target)

        with mock.patch.object(os, "replace", stopped), self.assertRaises(KeyboardInterrupt):
            module.put(dict.fromkeys(old, b"new"), seen)
        self.assertEqual(self.there(), dict.fromkeys(old, b"new"))
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)

    def test_a_stop_at_the_end_waits_for_the_line_that_names_the_transcript(self):
        """Without that line nobody knows that the transcript is there."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_stop_line")
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))
        put = module.put

        def stopped(files, seen=None):
            if any(path.name == "transcript.md" for path in files):
                signal.raise_signal(signal.SIGINT)
            return put(files, seen)

        with contextlib.redirect_stdout(io.StringIO()) as said, mock.patch.dict(os.environ, self.env({"mixed": [[400, 2400, "First."]]})), \
                mock.patch.multiple(module, put=stopped, clean_up_when_stopped=mock.DEFAULT, remove_leftovers=mock.DEFAULT), \
                mock.patch.object(sys, "argv", [str(TRANSCRIBE), "--mixed", str(self.call), "--model", str(self.model)]), \
                self.assertRaises(KeyboardInterrupt):
            module.main()
        self.assertIn(f"written: {self.downloads / 'transcript.md'}", said.getvalue())
        self.assertIn("First.", (self.downloads / "transcript.md").read_text(encoding="utf-8"))

    def test_a_disk_without_hard_links_gets_a_file_that_was_not_there(self):
        """exFAT has no link(), and rename() would write over a text that stands there. It needs no space on a full disk."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_no_links")
        path, source = self.downloads / "transcript.md", self.downloads / "new one"
        path.write_bytes(b"Put right by hand.\n")
        source.write_bytes(b"new")
        with mock.patch.object(os, "link", mock.Mock(side_effect=OSError(45, "Operation not supported"))):
            self.assertRaises(module.Edited, module.settle, source, path)
            self.assertEqual(path.read_bytes(), b"Put right by hand.\n")
            path.unlink()
            with mock.patch.object(module, "open", mock.Mock(side_effect=OSError(28, "No space left on device")), create=True):
                module.settle(source, path)
        self.assertEqual((path.read_bytes(), source.exists()), (b"new", False))

    @unittest.skipIf(os.name == "nt", "links need a privilege on Windows, and rights are others there")
    def test_a_link_stays_a_link_and_a_file_keeps_its_rights(self):
        """transcript.md in the user's own notes, with a link to it in the recording folder; readable by the user alone."""
        self.assertEqual(self.mixed(self.call, text="First.").returncode, 0)
        path, notes = self.downloads / "transcript.md", self.root / "my notes.md"
        path.replace(notes)
        notes.chmod(0o600)
        path.symlink_to(notes)
        self.assertEqual(self.mixed(self.call, text="Second.").returncode, 0)
        self.assertTrue(path.is_symlink())
        self.assertIn("Second.", notes.read_text(encoding="utf-8"))
        self.assertEqual(stat.S_IMODE(notes.stat().st_mode), 0o600)

    def test_a_run_beside_this_one_does_not_lend_its_words(self):
        """Two files in one folder transcribed at once: whisper's output is read from the run's own folder, not from
        whisper/mixed.json, where the other run writes too."""
        Path(str(self.log) + ".path").write_text(str(self.downloads / "whisper" / "mixed.json"), encoding="utf-8")
        done = self.transcribe("--mixed", self.call, segments={"mixed": [[400, 2400, "Both sides here."]]}, mode="another run")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Both sides here.", (self.downloads / "transcript.md").read_text(encoding="utf-8"))

    def test_a_folder_where_nothing_can_be_written_is_named(self):
        """--out is a file, or its log cannot be written: a sentence, not a traceback."""
        self.assertRefused(self.mixed(self.call, "--out", self.model), "no transcript can be written into", "--out <new folder>")
        out = self.root / "out"
        (out / "transcribe.log").mkdir(parents=True)
        self.assertRefused(self.mixed(self.call, "--out", out), "transcribe.log")

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "rights that Windows and root do not know")
    def test_a_folder_or_a_log_that_is_read_only_now_is_named_before_whisper_works(self):
        self.assertEqual(self.mixed(self.call).returncode, 0)
        runs = self.whisper_runs()
        for path, mode in ((self.downloads / "transcribe.log", 0o444), (self.downloads, 0o555)):
            with self.subTest(path=path.name):
                before = path.stat().st_mode
                path.chmod(mode)
                try:
                    self.assertRefused(self.mixed(self.call), "no transcript can be written into", "--out <new folder>")
                finally:
                    path.chmod(before)
        self.assertEqual(self.whisper_runs(), runs)

    @unittest.skipIf(os.name == "nt", "the recorder and its locks are not on Windows")
    def test_a_recorder_that_still_writes_is_stopped_first(self):
        """The transcript of half a call would be "the transcript of another recording" for the whole one. The recorder
        holds a lock on both files (interview_recorder.swift), which a sandboxed shell sees too."""
        import fcntl
        self.record()
        for name in ("mic.wav", "system.wav"):
            for args in ((self.rec,), ("--mixed", self.rec / "system.wav", "--out", self.root / "out")):
                with self.subTest(name=name, args=args[0]), open(self.rec / name, "rb+") as f:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    if args[0] == "--mixed" and name == "mic.wav":
                        continue
                    self.assertRefused(self.transcribe(*args), "the recorder still writes", name, "recorder.py stop --out")
        self.assertFalse((self.rec / "transcript.json").exists())
        self.assertEqual(self.whisper_runs(), [])
        with open(self.rec / "mic.wav", "rb") as f:       # another run looks at the file in the same moment: no recorder
            fcntl.flock(f, fcntl.LOCK_SH)
            self.assertEqual(self.transcribe(self.rec).returncode, 0)


class EdgesAndFolders(unittest.TestCase):
    # Until 2.18.0: a region was cut to the track before its length was checked against two margins, so
    # a word of less than half a second in the first or last moment of a track counted as a click.
    def test_a_short_word_at_the_edge_of_a_track_is_kept(self):
        """0.3 s of speech is kept at the start, in the middle and at the end; a click of 0.1 s is not."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_edges")
        for start, end in ((0, 0.3), (0.1, 0.4), (5, 5.3), (9.5, 9.8), (9.7, 10)):
            with self.subTest(word=(start, end)):
                regions = module.speech_regions(track(10, [(start, end)]))
                self.assertEqual(len(regions), 1, regions)
                self.assertTrue(0 <= regions[0][0] <= start and end <= regions[0][1] <= 10, regions)
        for start, end in ((0, 0.1), (5, 5.1), (9.9, 10)):
            self.assertEqual(module.speech_regions(track(10, [(start, end)])), [])

    def test_a_word_at_the_edge_gets_its_own_time(self):
        """The first and last word of a track have no margin on the outside: their times are still theirs."""
        module = load(TRANSCRIBE, "kit_transcribe_round4_edges")
        samples = track(10, [(0, 0.3), (9.7, 10)])
        _, chunks = module.condense(samples, module.speech_regions(samples))
        last = int(chunks[-1][1] * 1000)
        first, second = module.map_back([(0, 300, "Hi."), (last - 300, last, "Bye.")], chunks)
        self.assertEqual(first[:2], (0, 300))
        self.assertAlmostEqual(second[0], 9700, delta=5)
        self.assertAlmostEqual(second[1], 10000, delta=5)

    # Until 2.18.0: an empty CAREER_KIT_CACHE was the current folder: models were looked for in ./whisper.
    def test_an_empty_cache_variable_counts_as_not_set(self):
        """CAREER_KIT_CACHE empty, relative or with a tilde: always an absolute folder, the usual one when empty."""
        saved = os.environ.get("CAREER_KIT_CACHE")
        self.addCleanup(lambda: os.environ.pop("CAREER_KIT_CACHE", None) if saved is None
                        else os.environ.__setitem__("CAREER_KIT_CACHE", saved))
        home = Path(os.path.expanduser("~"))
        for value, expected in (("", home / ".cache" / "career-kit"), ("  ", home / ".cache" / "career-kit"),
                                ("kit cache", Path.cwd() / "kit cache"),
                                (os.path.join("~", "kit-cache"), home / "kit-cache")):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                os.environ["CAREER_KIT_CACHE"] = value
                self.assertEqual(load(TRANSCRIBE, "kit_transcribe_round4_cache").CACHE, expected)


if __name__ == "__main__":
    unittest.main()
