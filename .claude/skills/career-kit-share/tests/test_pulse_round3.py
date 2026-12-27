"""pulse.py after the round-2 merge: the sources it reads against what the documents name, its fetch() against
hosts that are slow, chunked, compressed or mislabelled, the Pulse and Watch list entries as candidate.md writes
them, the keys against what history.py prints, and an hourly run that one bad source must not hold or stop.

The helpers (the runner with fixtures, the local http.server, the fixtures of references/sources.md) are the
ones of test_pulse.py; hosts that break the HTTP framing itself are raw sockets on 127.0.0.1."""
import json
import re
import socket
import subprocess
import threading
import time
import unittest

import test_pulse as base
from _kit import SKILLS, run

PULSE = base.PULSE
SKILL_MD = SKILLS / "career-job-hunt" / "SKILL.md"
SOURCES_MD = SKILLS / "career-job-hunt" / "references" / "sources.md"
BOARD_LIST_MD = SKILLS / "career-job-hunt" / "references" / "board-list.md"
RSS_1251 = base.rss([{"title": "Дизайнер", "link": "http://jobs.example/1", "pubDate": base.rfc822(1)}]).replace(
    'encoding="UTF-8"', 'encoding="windows-1251"').encode("cp1251")
STUB_ANSWER = "    if isinstance(answer, dict):\n"
# test_pulse's runner, plus one more kind of fixture: {"forward": "http://127.0.0.1:..."} is read by the script's own
# fetch() from that local address - so that a board's API address can lead to a local host.
FORWARDING_RUNNER = base.RUNNER.replace(STUB_ANSWER, '    if isinstance(answer, dict) and "forward" in answer:\n'
                                                     '        return REAL(answer["forward"], headers, *more, **options)\n'
                                        + STUB_ANSWER, 1)
if FORWARDING_RUNNER == base.RUNNER:                     # loud here, not hidden inside an expected failure
    raise RuntimeError("test_pulse.RUNNER changed: the forwarding fixture cannot be added")


class RawHost:
    """A host on 127.0.0.1 that answers every connection with handler(conn, stop) - for answers that
    http.server cannot give (headers or chunks that drip). stop is set when the test ends."""

    def __init__(self, handler):
        self.handler, self.stop = handler, threading.Event()
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(8)
        self.server.settimeout(0.2)
        self.url = f"http://127.0.0.1:{self.server.getsockname()[1]}"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.server.accept()
            except OSError:
                continue
            threading.Thread(target=self.answer, args=(conn,), daemon=True).start()

    def answer(self, conn):
        with conn:
            try:
                conn.settimeout(30)
                conn.recv(65536)
                self.handler(conn, self.stop)
            except OSError:
                pass

    def close(self):
        self.stop.set()
        self.server.close()


def drip_headers(conn, stop):
    """The status line, then one byte of a header every 0.2 s, without end."""
    conn.sendall(b"HTTP/1.1 200 OK\r\nX-Slow: ")
    while not stop.wait(0.2):
        conn.sendall(b"a")


def drip_after(start, byte):
    """A chunked answer that begins with the bytes of start, then sends the byte every 0.2 s, without end - in the
    middle of a chunk-size line or of a trailer, where read1() waits for the line's end."""
    def handler(conn, stop):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/rss+xml\r\nTransfer-Encoding: chunked\r\n"
                     b"Connection: close\r\n\r\n" + start)
        while not stop.wait(0.2):
            conn.sendall(byte)
    return handler


def delayed(body, delay):
    """A whole answer, sent after delay seconds."""
    def handler(conn, stop):
        if not stop.wait(delay):
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
                         b"Connection: close\r\n\r\n" % len(body) + body)
    return handler


def chunked(pieces, pause=0.0, content_type="application/rss+xml; charset=windows-1251"):
    """A handler that sends the pieces as chunks (Transfer-Encoding: chunked), pause seconds apart."""
    def handler(conn, stop):
        conn.sendall(f"HTTP/1.1 200 OK\r\nContent-Type: {content_type}\r\nTransfer-Encoding: chunked\r\n"
                     "Connection: close\r\n\r\n".encode("ascii"))
        for piece in pieces:
            if pause and stop.wait(pause):
                return
            conn.sendall(b"%x\r\n" % len(piece) + piece + b"\r\n")
        conn.sendall(b"0\r\n\r\n")
    return handler


class RoundCase(base.PulseCase):

    def host(self, handler):
        host = RawHost(handler)
        self.addCleanup(host.close)
        return host

    def new_titles(self, output):
        return sorted(cells[2] for cells in base.tagged(output, "NEW"))


# ---------------------------------------------------------------- the systems the documents name

class Systems(unittest.TestCase):

    def setUp(self):
        self.pulse = base.load_pulse()

    def test_board_list_md_names_exactly_the_systems_the_script_reads(self):
        """references/board-list.md (until 2.16 a part of SKILL.md, "Board-list run"): the systems it says the
        script reads are SYSTEMS, no more and no fewer; SKILL.md sends the run to that file."""
        self.assertIn("read `references/board-list.md` completely", " ".join(SKILL_MD.read_text(encoding="utf-8").split()))
        text = " ".join(BOARD_LIST_MD.read_text(encoding="utf-8").split())
        found = re.search(r"The script reads (.+?) boards \(endpoints", text)
        self.assertIsNotNone(found, "the sentence 'The script reads ... boards (endpoints' is gone from board-list.md")
        named = {name.strip().lower().replace(" ", "") for name in re.split(r",|\band\b", found.group(1)) if name.strip()}
        self.assertEqual(named, set(self.pulse.SYSTEMS))

    def test_every_system_has_an_endpoint_row_in_sources_md(self):
        """references/sources.md, "Watch list": every system the script reads has a row in the endpoint table."""
        rows = {line.split("|")[1].strip().lower().replace(" ", "")
                for line in SOURCES_MD.read_text(encoding="utf-8").splitlines() if line.startswith("| ")}
        self.assertEqual(sorted(set(self.pulse.SYSTEMS) - rows), [])

    def test_docstring_names_the_text_of_every_system(self):
        """The script's docstring says for every system it reads whether its cards carry the posting text."""
        doc = " ".join(self.pulse.__doc__.split())
        found = re.search(r"\(RSS and Himalayas descriptions; (.+?) details; (.+?) give none\)", doc)
        self.assertIsNotNone(found, doc)
        named = {name.strip().lower() for part in found.groups() for name in re.split(r",|\band\b", part) if name.strip()}
        self.assertEqual(named, set(self.pulse.SYSTEMS))

    def test_every_system_is_answered_by_its_reader(self):
        """Every name in SYSTEMS has its own reader in board_jobs(): none falls through to "not read by the pulse"."""
        for system in self.pulse.SYSTEMS:
            with self.subTest(system=system):
                asked = []

                def fetch(url, headers=None):
                    asked.append(url)
                    raise OSError("stop here")
                self.pulse.fetch = fetch
                with self.assertRaises(OSError):
                    self.pulse.board_jobs(system, "northwind")
                self.assertEqual(len(asked), 1)


# ---------------------------------------------------------------- one bad source

class BadSources(RoundCase):

    def test_every_system_with_a_broken_answer_is_one_attention_line(self):
        """A board of any system that answers in another shape is one attention line; the others are read; exit 0."""
        pulse = base.load_pulse()
        endpoints = {}
        for system in pulse.SYSTEMS:                     # the list address of each system, as its reader asks for it
            def fetch(url, headers=None, system=system):
                endpoints[system] = url
                raise OSError("stop here")
            pulse.fetch = fetch
            try:
                pulse.board_jobs(system, f"broken{system}")
            except OSError:
                pass
        shape = json.dumps({key: [1, None, "x"] for key in ("jobs", "offers", "jobAdDetails", "content", "result", "items", "data")})
        self.fixtures = {url: shape for url in endpoints.values()}
        self.fixtures.update(base.ashby())
        lines = [f"broken{system} | {system} `broken{system}` | x" for system in pulse.SYSTEMS] + ["northwind | Ashby `northwind` | x"]
        self.write_candidate(base.candidate(lines))
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(base.keys(output), ["web:northwind/a1b2"])
        for system in pulse.SYSTEMS:
            with self.subTest(system=system):
                self.assertEqual(len([line for line in base.attention(output)
                                      if line.startswith(f"attention: board broken{system} (")]), 1, output)
        self.assertNotIn("Traceback", output)


# ---------------------------------------------------------------- fetch() against 127.0.0.1

class Hosts(RoundCase):

    def test_chunked_answer_in_the_declared_charset(self):
        """A chunked answer is read whole and decoded in the charset of its Content-Type."""
        host = self.host(chunked([RSS_1251[i:i + 50] for i in range(0, len(RSS_1251), 50)]))
        self.write_candidate(base.candidate(feeds=[f"{host.url}/feed"], watch=False))
        output = self.ok("--no-state", stub=False)
        self.assertEqual(self.new_titles(output), ["Дизайнер"])
        self.assertEqual(base.attention(output), [])

    def test_answer_that_comes_in_pieces_within_the_deadline(self):
        """An answer whose chunks come with pauses, all within DEADLINE, is read whole."""
        host = self.host(chunked([RSS_1251[i:i + 80] for i in range(0, len(RSS_1251), 80)], pause=0.1))
        pulse = base.load_pulse()
        pulse.TIMEOUT, pulse.DEADLINE = 2, 10
        self.assertIn("Дизайнер", pulse.fetch(f"{host.url}/feed"))

    def test_chunked_answer_that_drips_ends_at_the_deadline(self):
        """A chunked answer that drips one byte per chunk is given up after DEADLINE seconds."""
        host = self.host(chunked([RSS_1251[i:i + 1] for i in range(len(RSS_1251))], pause=0.1))
        pulse = base.load_pulse()
        pulse.TIMEOUT, pulse.DEADLINE = 2, 1
        start = time.monotonic()
        with self.assertRaises(OSError):                               # TimeoutError is an OSError
            pulse.fetch(f"{host.url}/feed")
        self.assertLess(time.monotonic() - start, 4)

    def test_utf8_answer_with_a_wrong_label_is_read_as_utf8(self):
        """A feed that is UTF-8 but labelled windows-1251 in its Content-Type is read as UTF-8, end to end."""
        body = base.rss([{"title": "Дизайнер", "link": "http://jobs.example/1", "pubDate": base.rfc822(1)}]).encode("utf-8")
        site = self.site([("/feed", {"body": body, "headers": {"Content-Type": "application/rss+xml; charset=windows-1251"}})])
        self.write_candidate(base.candidate(feeds=[f"{site.url}/feed"], watch=False))
        self.assertEqual(self.new_titles(self.ok("--no-state", stub=False)), ["Дизайнер"])

    # Until 2.11.0: fetch() checked DEADLINE only between pieces of the body; urlopen() read the status line and the
    # headers with no limit but TIMEOUT per byte, and main() waited for every source - and for every job text - with
    # no timeout. A host that sent its headers one byte at a time (each within TIMEOUT) held the request, and with it
    # the whole hourly pulse and every other feed and board, as long as it liked; a scheduler that killed the run got
    # no output at all. With TIMEOUT=2 and DEADLINE=1 the run was still waiting after 15 s.
    def test_hosts_that_drip_their_headers_do_not_hold_the_run(self):
        """A feed host or a job-text host that sends its headers one byte at a time is given up; the run ends and reads the rest."""
        slow = self.host(drip_headers)
        good = self.site([("/feed", {"body": base.rss([{"title": "Product Designer", "link": "http://jobs.example/1",
                                                        "pubDate": base.rfc822(1)}]).encode("utf-8")})])
        self.write_candidate(base.candidate(["fabrikam | Greenhouse `fabrikam` | x"], feeds=[f"{slow.url}/jobs.rss", f"{good.url}/feed"]))
        self.fixtures = base.greenhouse()
        self.fixtures["https://boards-api.greenhouse.io/v1/boards/fabrikam/jobs/5002"] = {"forward": f"{slow.url}/jobs/5002"}
        self.runner.write_text(FORWARDING_RUNNER, encoding="utf-8")
        start = time.monotonic()
        try:
            done = run(self.runner, "--no-state", cwd=self.root, env=self.env(constants={"TIMEOUT": 2, "DEADLINE": 1}),
                       timeout=15)
        except subprocess.TimeoutExpired:
            self.fail(f"the run was still waiting for the dripping host after {time.monotonic() - start:.0f} s")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertEqual(base.keys(done.stdout), ["feed:http://jobs.example/1", "web:fabrikam/5001", "web:fabrikam/5002"])
        self.assertEqual(len([line for line in base.attention(done.stdout) if f"feed {slow.url}/jobs.rss" in line]), 1, done.stdout)
        self.assertEqual(len([line for line in base.attention(done.stdout) if "no text for web:fabrikam/5002" in line]), 1,
                         done.stdout)

    # Until 2.11.0: read1() reads a chunk-size line or a trailer line to its end, with no limit but TIMEOUT per byte;
    # a chunked answer whose next chunk-size line or whose trailer dripped held fetch() past DEADLINE as long as the
    # host liked (with TIMEOUT=2 and DEADLINE=1, a line that dripped for 8 s held it 8 s; one that never ended, for good).
    def test_chunk_lines_and_trailers_that_drip_end_at_the_deadline(self):
        """A chunked answer whose chunk-size line or trailer drips is given up after DEADLINE (+ TIMEOUT) seconds."""
        pulse = base.load_pulse()
        pulse.TIMEOUT, pulse.DEADLINE = 2, 1
        for name, handler in (("chunk-size line", drip_after(b"5\r\nhello\r\n", b"0")),
                              ("trailer", drip_after(b"5\r\nhello\r\n0\r\nX-Trailer: ", b"a"))):
            with self.subTest(drips=name):
                host = self.host(handler)
                start = time.monotonic()
                with self.assertRaises(OSError):                       # TimeoutError is an OSError
                    pulse.fetch(f"{host.url}/feed")
                self.assertLess(time.monotonic() - start, 6)

    def test_deadline_is_for_each_request_not_for_the_run(self):
        """A long boards file whose hosts each answer in a moment is read whole, also when the run takes longer than DEADLINE + TIMEOUT."""
        body = json.dumps({"jobs": [{"id": "j1", "title": "Product Designer", "jobUrl": "https://jobs.ashbyhq.com/x/j1",
                                     "location": "Remote", "descriptionPlain": "Text."}]}).encode("utf-8")
        host = self.host(delayed(body, 0.4))
        names = [f"company{n:02d}" for n in range(72)]
        self.fixtures = {f"https://api.ashbyhq.com/posting-api/job-board/{name}": {"forward": f"{host.url}/{name}"}
                         for name in names}
        self.runner.write_text(FORWARDING_RUNNER, encoding="utf-8")
        listed = self.tmp / "boards.json"
        listed.write_text(json.dumps([{"name": name, "system": "ashby", "slug": name} for name in names]), encoding="utf-8")
        start = time.monotonic()
        output = self.ok("--boards", listed, "--no-feeds", "--no-state", constants={"TIMEOUT": 2, "DEADLINE": 2})
        self.assertGreater(time.monotonic() - start, 4)                 # 72 boards, 6 at a time, 0.4 s each
        self.assertEqual(base.attention(output), [])
        self.assertEqual(base.keys(output), [f"web:{name}/j1" for name in names])


# ---------------------------------------------------------------- candidate.md as the template writes it

class Entries(RoundCase):

    def test_template_examples_once_activated(self):
        """The template's own example entries, moved out of the comment and un-indented, give its boards, title words, feed and skip word."""
        template = base.TEMPLATE.read_text(encoding="utf-8")
        comment = template[template.index("<!-- Optional"):template.index("-->", template.index("<!-- Optional")) + 3]
        examples = [line[5:] for line in comment.splitlines() if re.match(r"     (  )?- ", line)]
        self.assertEqual(len(examples), 4, examples)                     # Watch list, two boards, Pulse
        feed = re.search(r"`(https://[^`]+)`", examples[-1]).group(1)
        self.write_candidate(template.replace(comment, "\n".join(examples)))
        self.fixtures = {
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs": json.dumps({"jobs": [
                {"id": 1, "title": "Product Designer", "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/1",
                 "location": {"name": "Remote"}},
                {"id": 2, "title": "Accountant", "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/2",
                 "location": {"name": "Remote"}}]}),
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1": json.dumps({"content": "&lt;p&gt;Design.&lt;/p&gt;"}),
            **base.ashby_titles(["UX Researcher", "UI Intern", "Driver"], slug="northwind-labs"),
            feed: base.rss([{"title": title, "link": f"https://jobs.dou.ua/companies/contoso/vacancies/30000{n}/",
                             "pubDate": base.rfc822(2)} for n, title in enumerate(["Designer в Contoso", "Design Intern в Contoso"])])}
        output = self.ok("--no-state")
        self.assertEqual(base.keys(output), ["dou:300000", "web:acme/1", "web:northwind/j0"])
        self.assertEqual(base.attention(output) + base.notes(output), [])

    # Until 2.11.0: word_list() looked for "<label>:" with the colon right after the label, so a label written in bold
    # with the colon after the bold - "**Skip titles with**: Intern" or "**Title words**: Designer" - was not found: the skip
    # words were silently empty (interns came back as NEW every hour), and the watch list was reported as having no
    # 'Title words' and none of its boards was read.
    def test_bold_labels_with_the_colon_after_the_bold(self):
        """'**Title words**: ...' and '**Skip titles with**: ...' are read like the same labels without bold."""
        feed = "https://feeds.example/jobs.rss"
        text = base.candidate(["northwind | Ashby `northwind` | x"], [feed], title_words="Designer, UX", skip="Intern")
        text = (text.replace("- Watch list (design teams worth watching): Title words:", "- **Watch list**: **Title words**:")
                .replace("- Pulse: Feeds:", "- **Pulse**: Feeds:").replace("Skip titles with:", "**Skip titles with**:"))
        self.write_candidate(text)
        self.fixtures = {**base.ashby_titles(["Product Designer", "UX Intern"]),
                         feed: base.rss([{"title": title, "link": f"https://feeds.example/{n}", "pubDate": base.rfc822(1)}
                                         for n, title in enumerate(["Designer", "Intern Designer"])])}
        output = self.ok("--no-state")
        self.assertEqual(base.attention(output), [])
        self.assertEqual(self.new_titles(output), ["Designer", "Product Designer"])

    # Until 2.11.0: pattern() put (?<!\w) before every title word, also before one that starts with a dot, so ".NET"
    # never matched inside "ASP.NET" or "VB.NET" (the letter before the dot is a word character): with "Title words:
    # .NET, C++" the jobs "ASP.NET Developer" and "Senior VB.NET Engineer" were dropped without a word.
    def test_title_word_with_a_leading_dot_finds_longer_names(self):
        """The title word '.NET' keeps 'ASP.NET Developer' and 'VB.NET Engineer' as it keeps '.NET Developer'."""
        self.write_candidate(base.candidate(["northwind | Ashby `northwind` | x"], title_words=".NET, C++"))
        self.fixtures = base.ashby_titles(["ASP.NET Developer", "Senior VB.NET Engineer", ".NET Developer", "C++ Developer",
                                           "Office Manager", "Network Engineer"])
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(self.new_titles(output),
                         sorted([".NET Developer", "ASP.NET Developer", "C++ Developer", "Senior VB.NET Engineer"]))

    def test_title_words_are_whole_words_on_the_sides_that_are_letters(self):
        """A title word is a whole word on each side that is a letter or digit, not on a side that is a sign; empty words count for nothing."""
        pulse = base.load_pulse()
        found = pulse.pattern([".NET", "F#", "C++", "UX", " ", ""])
        titles = ["ASP.NET Developer", "F#/.NET Engineer", "Senior C++ Developer", "Lead UX (remote)", "UX-Designer",
                  "Network Engineer", "UXPin Consultant", "C Developer", "Embedded C Engineer"]
        self.assertEqual([title for title in titles if found.search(title)],
                         ["ASP.NET Developer", "F#/.NET Engineer", "Senior C++ Developer", "Lead UX (remote)", "UX-Designer"])
        self.assertIsNone(pulse.pattern(["", "  "]))

    # Until 2.11.0: a watch-list board of a system the script reads but without its slug in backticks ("acme |
    # Greenhouse acme | x") got the note "acme: greenhouse board - left to the full runs", which reads as if the pulse
    # did not read Greenhouse boards at all; the missing backticks were not named.
    def test_board_of_a_read_system_without_a_slug_says_so(self):
        """A watch-list board of a system the script reads, written without its slug in backticks, is a note that names the missing slug."""
        self.write_candidate(base.candidate(["acme | Greenhouse acme | x", "bluebird | Workday `bluebird/wd3/careers` | x",
                                             "northwind | Ashby `northwind` | x"]))
        self.fixtures = base.ashby()
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(base.keys(output), ["web:northwind/a1b2"])
        self.assertEqual(base.notes(output), ["note: acme: greenhouse board without a slug in backticks - left to the full runs",
                                              "note: bluebird: workday board - left to the full runs"])


# ---------------------------------------------------------------- the boards file

class BoardsFile(RoundCase):

    def boards(self, data, *args):
        path = self.tmp / "boards.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return self.ok("--boards", path, "--no-feeds", "--no-state", *args)

    # Until 2.11.0: main() turned the boards file's title_words and skip_words into patterns with str(w) and did not
    # drop empty words (word_list() does, for candidate.md). An empty skip word was an empty alternative that matched
    # between any two non-word characters, so "skip_words": ["Intern", ""] dropped "Senior Designer (Remote)", "Product
    # Designer - Payments" and titles like "C++ Developer" without a word; an empty title word kept "Driver (Night shift)".
    def test_empty_words_in_the_boards_file_are_ignored(self):
        """Empty or blank strings among the boards file's title_words or skip_words count for nothing, as in candidate.md."""
        self.fixtures = base.ashby_titles(["Senior Designer (Remote)", "Product Designer - Payments", "Designer Intern",
                                           "Driver (Night shift)"])
        board = [{"name": "northwind", "system": "ashby", "slug": "northwind"}]
        output = self.boards({"title_words": ["Designer"], "skip_words": ["Intern", "", " "], "boards": board})
        self.assertEqual(self.new_titles(output), ["Product Designer - Payments", "Senior Designer (Remote)"])
        output = self.boards({"title_words": ["Designer", ""], "boards": board})
        self.assertNotIn("Driver (Night shift)", self.new_titles(output))

    def test_boards_file_with_only_blank_title_words_takes_the_watch_lists(self):
        """A boards file whose title_words are all blank has no title words of its own: the watch list's apply."""
        self.fixtures = base.ashby_titles(["Product Designer", "Driver", "UX Researcher"])
        output = self.boards({"title_words": ["", "  "], "boards": [{"name": "northwind", "system": "ashby", "slug": "northwind"}]})
        self.assertEqual(self.new_titles(output), ["Product Designer", "UX Researcher"])   # candidate.md: "Designer, UX"
        self.assertEqual(base.attention(output), [])

    # Until 2.11.0: a boards-file entry that was not an object or had no "name" was dropped by the list comprehension
    # in main() before the note about boards left out was built: it was never read and no line named it. An entry
    # whose name was blank was read under the key "web:/<job id>".
    def test_board_without_a_name_is_named_in_a_note(self):
        """A board of the boards file that has no name, a blank one, or is not an object is named in one note and not read."""
        self.fixtures = {**base.lever(), **base.ashby(), **base.ashby("tailspin")}
        output = self.boards([{"system": "lever", "slug": "contoso"}, "fabrikam-greenhouse",
                              {"name": " ", "system": "ashby", "slug": "tailspin"},
                              {"name": "northwind", "system": "ashby", "slug": "northwind"}])
        self.assertEqual(base.keys(output), ["web:northwind/a1b2"])
        self.assertEqual(self.requested(), ["https://api.ashbyhq.com/posting-api/job-board/northwind"])
        left = [line for line in base.notes(output) if "without a name" in line]
        self.assertEqual(len(left), 1, output)
        self.assertTrue(left[0].startswith("note: 3 board(s) without a name were left out: "), left[0])
        for entry in ('"slug": "contoso"', '"fabrikam-greenhouse"', '"slug": "tailspin"'):
            with self.subTest(entry=entry):
                self.assertIn(entry, left[0])
        self.assertIn("boards (boards.json): 1 boards", base.summary(output))


# ---------------------------------------------------------------- keys against history.py

class KeysWithKitHistory(RoundCase):
    real_history = True

    def test_odd_characters_in_board_names_are_matched(self):
        """Keys with tabs, no-break and ideographic spaces, bidi and zero-width marks, a BOM or half an emoji are all answered by history.py."""
        names = ["North\twind", "North　wind", "North  wind", "‏Northwind", "North﻿wind",
                 "North‍wind", "North\ud83dwind", "North\x7fwind"]
        self.fixtures = base.ashby()
        # the number tells the cards apart: since 2.19 the cards file holds the cleaned keys, which are alike without it
        boards = [{"name": f"{name} {n}", "system": "ashby", "slug": "northwind"} for n, name in enumerate(names)]
        (self.tmp / "boards.json").write_text(json.dumps(boards), encoding="utf-8")
        output = self.ok("--boards", self.tmp / "boards.json", "--no-feeds", "--no-state", "--cards", self.cards_file)
        self.assertNotIn("HISTORY FAILED", output)
        self.assertEqual(base.attention(output), [])
        self.assertEqual(len(json.loads(self.cards_file.read_text(encoding="utf-8"))), len(names))
        self.assertEqual({card["history"] for card in self.cards().values()}, {"new"})


if __name__ == "__main__":
    unittest.main()
