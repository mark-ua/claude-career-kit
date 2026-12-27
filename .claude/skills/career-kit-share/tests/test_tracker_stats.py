"""tracker.py stats: how the applications fared, per channel, per source and in total; it writes nothing.

The projects are built as in test_tracker.py; every date is counted back from today."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_tracker as base
from _kit import child_env, run
from test_tracker import FOLDER, KEY, RULE, TEMPLATE, TRACKER, day, row, sent_history, table

COUNTS = "sent {}, answered {} ({}), interviews {}, offers {}, rejected {}"


def line(group, sent, answered, rate, interviews=0, offers=0, rejected=0):
    return f"{group}: " + COUNTS.format(sent, answered, rate, interviews, offers, rejected)


class StatsCase(base.TrackerCase):
    def stats(self, p, *args, fit=False):
        """The counts of a run that must end with exit code 0, without its notes (see Unrecorded). The lines per
        band of the Fit column are left out unless `fit` is true: every made-up vacancy has the score 80, so they
        repeat the total."""
        shown = [x for x in self.ok(p.run("stats", *args)).stdout.splitlines() if not x.startswith("note: ")]
        return shown if fit else [x for x in shown if not x.startswith("fit ")]

    def applied(self, p, key, ago, channel="gmail", title="Product Designer", company="Northwind", folder=None):
        """A vacancy sent through the kit `ago` days back, as outbox.py leaves it (send log and seen.json)."""
        folder = folder or f"{day(ago)}_{company.lower()}_{title.split()[0].lower()}"
        p.folder(folder, key, channel, status="sent", history=sent_history(ago, channel), title=title, company=company)
        p.seen(key, title=title, company=company, first_seen=day(ago + 1), applied=day(ago), pack=folder)
        return folder


class Stats(StatsCase):
    def test_counts_per_channel_per_source_and_in_total(self):
        """One line per channel, one per source (most sent first, then by name) and a total; only sent rows count."""
        p = base.Project(self)
        self.applied(p, "djinni:101", 30, "gmail", "Designer", "Contoso")
        self.applied(p, KEY, 50, "gmail")
        self.applied(p, "other:fabrikam-lead", 25, "company-site", "Design Lead", "Fabrikam")
        p.seen("linkedin:103", title="UX Researcher", company="Tailspin", first_seen=day(21), applied=day(20))
        self.applied(p, "indeed:107", 15, "indeed", "UX Designer", "Adatum")
        p.seen("dou:105", title="UI Designer", company="Litware", first_seen=day(1))
        p.folder("2026-01-10_wingtip_visual", "other:wingtip-visual", title="Visual Designer", company="Wingtip")
        p.folder("2026-01-11_proseware_manager", "other:proseware-manager", "gmail", status="unconfirmed",
                 title="Design Manager", company="Proseware")
        p.folder("2026-01-12_lucerne_intern", "djinni:110", "manual", status="handed-off", title="Design Intern",
                 company="Lucerne")
        p.seen("indeed:108", title="Support Engineer", company="Woodgrove", first_seen=day(2))
        p.seen("djinni:109", title="Game Artist", company="Margie", first_seen=day(2))
        self.ok(p.sync())
        p.set_cells("djinni:101", status="interview")
        p.set_cells(KEY, status="closed", progress=f"{day(1)}: no answer")
        p.set_cells("linkedin:103", status="rejected")
        p.set_cells("indeed:107", status="offer")
        p.set_cells("indeed:108", status="skipped")
        p.set_cells("djinni:109", status="closed")
        self.assertEqual(self.stats(p), [
            line("channel gmail", 2, 1, "50%", interviews=1),
            line("channel company-site", 1, 0, "0%"),
            line("channel indeed", 1, 1, "100%", interviews=1, offers=1),
            line("channel seen.json", 1, 1, "100%", rejected=1),
            line("source other", 2, 0, "0%"),
            line("source djinni", 1, 1, "100%", interviews=1),
            line("source indeed", 1, 1, "100%", interviews=1, offers=1),
            line("source linkedin", 1, 1, "100%", rejected=1),
            line("total", 5, 3, "60%", interviews=2, offers=1, rejected=1)])

    def test_answered_rate_and_interviews(self):
        """answered is replied, interview, test-task, offer, rejected; the rate is answered / sent in whole percent."""
        p = base.Project(self)
        for n in range(21):
            p.seen(f"djinni:{n}", title=f"Designer {n}", company=f"Contoso {n}", first_seen=day(31), applied=day(30))
        self.ok(p.sync())
        for n, status in enumerate(("interview", "Test task", "rejected", "rejected", "rejected")):
            p.set_cells(f"djinni:{n}", status=status)
        self.assertEqual(self.stats(p), [line("channel seen.json", 21, 5, "24%", interviews=2, rejected=3),
                                         line("source djinni", 21, 5, "24%", interviews=2, rejected=3),
                                         line("total", 21, 5, "24%", interviews=2, rejected=3)])
        p.set_cells("djinni:5", status="replied")
        p.set_cells("djinni:6", status="offer")
        self.assertIn(line("total", 21, 7, "33%", interviews=3, offers=1, rejected=3), self.stats(p))

    def test_nothing_sent_gives_only_the_total_with_a_dash(self):
        """Without a sent row the rate is "-" and there is no channel or source line."""
        p = base.Project(self)
        p.seen("dou:1", title="UI Designer", company="Litware", first_seen=day(1))
        p.folder()
        self.assertEqual(self.stats(p), [line("total", 0, 0, "-")])
        p = base.Project(self, applications=False)
        self.assertEqual(self.stats(p), [line("total", 0, 0, "-")])

    def test_closed_counts_only_with_a_recorded_send(self):
        """A closed row is sent when a send log says sent or seen.json has "applied"; closed before applying is not."""
        p = base.Project(self)
        self.applied(p, "djinni:1", 50, "djinni", "Designer", "Contoso")
        p.seen("linkedin:2", title="UX Researcher", company="Tailspin", first_seen=day(61), applied=day(60))
        p.folder("2026-01-09_wingtip_visual", "other:wingtip-visual", "gmail", status="sent", history=sent_history(55),
                 title="Visual Designer", company="Wingtip")   # seen.json was not updated: the send log alone
        p.folder("2026-01-11_proseware_manager", "other:proseware-manager", "gmail", status="unconfirmed",
                 title="Design Manager", company="Proseware")
        p.seen("dou:3", title="UI Designer", company="Litware", first_seen=day(1))
        self.ok(p.sync())
        for key in ("djinni:1", "linkedin:2", "other:wingtip-visual", "other:proseware-manager", "dou:3"):
            p.set_cells(key, status="closed")
        self.assertEqual(self.stats(p)[-1], line("total", 3, 0, "0%"))

    def test_the_channel_is_that_of_the_application_not_of_a_follow_up(self):
        """The channel is the application's own: a follow-up does not change it; seen.json when the kit did not send it."""
        p = base.Project(self)
        p.sent(30, "linkedin-easy-apply")
        p.sent(12, "gmail", name=FOLDER + "_followup", repeat="follow-up")
        p.seen("djinni:2", title="Designer", company="Contoso", first_seen=day(41), applied=day(40))
        p.folder(f"{day(20)}_contoso_designer_followup", "djinni:2", "djinni", status="sent",
                 history=sent_history(20, "djinni"), repeat="follow-up", title="Designer", company="Contoso")
        p.seen("other:fabrikam-lead", title="Design Lead", company="Fabrikam", first_seen=day(61), applied=day(60))
        p.folder(f"{day(30)}_fabrikam_lead", "other:fabrikam-lead", "gmail", status="sent", history=sent_history(30),
                 repeat="the user applied on the site first", title="Design Lead", company="Fabrikam")
        # The company wrote first; the reply went out through the kit, whose finish wrote "applied".
        p.seen("dou:4", title="UI Designer", company="Litware", first_seen=day(9), outcome=f"{day(8)}: they wrote",
               applied=day(5), pack=f"{day(5)}_litware_ui_followup")
        p.folder(f"{day(5)}_litware_ui_followup", "dou:4", "gmail", status="sent", history=sent_history(5),
                 repeat="the reply the company asked for", title="UI Designer", company="Litware")
        self.assertEqual(self.stats(p)[:2], [line("channel seen.json", 3, 1, "33%"),
                                             line("channel linkedin-easy-apply", 1, 0, "0%")])

    def test_an_answer_known_only_from_seen_json(self):
        """The company wrote first and nothing went out yet: the replied row counts under channel seen.json."""
        p = base.Project(self)
        p.seen(first_seen=day(30), outcome=f"{day(3)}: the recruiter wrote")
        self.assertEqual(self.stats(p), [line("channel seen.json", 1, 1, "100%"), line("source other", 1, 1, "100%"),
                                         line("total", 1, 1, "100%")])

    def test_a_send_the_kit_did_not_record_has_the_channel_of_its_package_or_unknown(self):
        """A row the user moved past sent: a handed-off package gives its channel, a row with no record gives "unknown"."""
        p = base.Project(self)
        p.folder(status="handed-off", channel="manual")
        self.ok(p.sync())
        p.set_cells(KEY, status="replied")
        p.write(p.text().replace(RULE + "\n", RULE + "\n" + row("djinni:9", "sent", vacancy="Designer · Contoso"), 1))
        self.assertEqual(self.stats(p), [line("channel manual", 1, 1, "100%"), line("channel unknown", 1, 0, "0%"),
                                         line("source djinni", 1, 0, "0%"), line("source other", 1, 1, "100%"),
                                         line("total", 2, 1, "50%")])

    def test_the_source_is_the_key_before_the_colon(self):
        """The source is the vacancy key before ":" in lower case; an ID without one (a folder name) is "unknown"."""
        p = base.Project(self)
        p.write(table(active="| **LinkedIn:77** | Design · Contoso | 80 | sent | - | - | - | - |\n"
                      + row("2026-01-12_contoso_lead", "interview", vacancy="Lead · Contoso")
                      + row("web:northwind.example-design", "sent", vacancy="Design · Northwind")))
        self.assertEqual([x for x in self.stats(p) if x.startswith("source ")],
                         [line("source linkedin", 1, 0, "0%"), line("source unknown", 1, 1, "100%", interviews=1),
                          line("source web", 1, 0, "0%")])

    def test_rows_are_counted_as_sync_would_leave_them(self):
        """A send recorded after the last sync and an application with no row yet are counted; tracker.md stays as it is."""
        p = base.Project(self)
        p.folder()
        p.seen(KEY, first_seen=day(3))
        self.ok(p.sync())
        before = p.tracker.read_bytes()
        p.sent(1)
        p.seen("djinni:2", title="Designer", company="Contoso", first_seen=day(5), applied=day(4))
        self.assertEqual(self.stats(p)[-1], line("total", 2, 0, "0%"))
        self.assertEqual(p.tracker.read_bytes(), before)

    def test_a_vacancy_counts_once(self):
        """Two rows with one ID (which sync reports) count as one application."""
        p = base.Project(self)
        p.sent(3)
        p.write(table(active=row(progress="one") + row(status="replied", progress="two")))
        self.assertTrue(self.stats(p)[-1].startswith("total: sent 1, "))

    def test_stats_writes_nothing(self):
        """stats changes no file and leaves no tracker.md, lock or temporary file behind, also while a sync holds the lock."""
        p = base.Project(self)
        self.applied(p, KEY, 12)
        p.seen("djinni:2", title="Designer", company="Contoso", first_seen=day(1))
        before = p.snapshot()
        self.assertEqual(self.stats(p)[-1], line("total", 1, 0, "0%"))
        self.assertEqual(p.snapshot(), before)
        self.ok(p.sync())
        p.folder(FOLDER + "_followup", status="unconfirmed", repeat="follow-up")
        (p.apps / ".tracker.lock").write_text("", encoding="utf-8")
        before = p.snapshot()
        self.ok(p.run("stats"))
        self.assertEqual(p.snapshot(), before)

    def test_sync_and_check_print_no_stats(self):
        """The stats lines come only from stats: sync and check print their own report and total."""
        p = base.Project(self)
        self.applied(p, KEY, 12)
        for result in (p.check(), self.ok(p.sync()), self.ok(p.check())):
            self.assertNotRegex(result.stdout, r"(?m)^(channel |source |fit |total: sent \d+, answered)")
            self.assertIn("total: sent 1\n", result.stdout)

    def test_project_option(self):
        """--project names the project root when the working directory is another folder."""
        p = base.Project(self)
        self.applied(p, KEY, 12)
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        result = self.ok(p.run("stats", "--project", p.root, cwd=elsewhere.name))
        self.assertEqual(result.stdout.splitlines()[-1], line("total", 1, 0, "0%"))
        self.assertEqual(list(Path(elsewhere.name).iterdir()), [])

    def test_stats_refuses_as_check_does(self):
        """A tracker check refuses, or a broken seen.json, gives exit code 1 and the same refused: line; nothing changes."""
        cases = {"another format": ("# My applications\n\n| Company | Role |\n|---|---|\n"
                                    "| Northwind | Design |\n").encode("utf-8"),
                 "empty": b"",
                 "not UTF-8": "# Трекер\n".encode("cp1251") + TEMPLATE.read_bytes()}
        for name, data in cases.items():
            with self.subTest(tracker=name):
                p = base.Project(self)
                p.seen("djinni:2", title="Designer", company="Contoso", applied=day(3))
                p.tracker.write_bytes(data)
                check, stats = p.check(), p.run("stats")
                self.refused(stats, "refused:")
                self.assertEqual((stats.returncode, stats.stdout, stats.stderr), (check.returncode, check.stdout, check.stderr))
                self.assertEqual(p.tracker.read_bytes(), data)
        p = base.Project(self)
        (p.search / "seen.json").write_text("{ not json", encoding="utf-8")
        self.assertTrue(self.refused(p.run("stats"), "seen.json").stderr.startswith("refused: "))
        self.assertFalse(p.tracker.exists())

    def test_outside_a_project_is_an_error(self):
        """Without a career/ folder stats stops with exit code 1 like check."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        result = run(TRACKER, "stats", cwd=tmp.name)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not found", result.stderr)
        self.assertEqual(list(Path(tmp.name).iterdir()), [])

    def test_the_standard_library_is_enough(self):
        """stats runs without site-packages, as without the kit's venv."""
        p = base.Project(self)
        self.applied(p, KEY, 12)
        result = subprocess.run([sys.executable, "-B", "-S", str(TRACKER), "stats"], cwd=str(p.root),
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                env=child_env(), timeout=180)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], line("total", 1, 0, "0%"))


class Bands(StatsCase):
    """One line per band of the Fit column, so that the user sees whether a higher score brings more answers."""

    def scored(self, p, scores, statuses=()):
        """One applied vacancy per score (None: no score); `statuses` are set on the first rows by hand."""
        for n, score in enumerate(scores):
            p.seen(f"djinni:{n}", title=f"Designer {n}", company=f"Contoso {n}", first_seen=day(31), applied=day(30),
                   score=score)
        self.ok(p.sync())
        for n, status in enumerate(statuses):
            p.set_cells(f"djinni:{n}", status=status)

    def test_one_line_per_band_between_the_sources_and_the_total(self):
        """The bands are those of the labels in scoring.md, best first, then the rows without a score; together
        they count every row of the total."""
        p = base.Project(self)
        self.scored(p, (91, 85, 84, 70, 69, 55, 54, 0, 36, None, None),
                    ("interview", "sent", "rejected", "offer", "replied", "sent", "sent", "sent", "sent", "rejected"))
        self.assertEqual(self.stats(p, fit=True), [
            line("channel seen.json", 11, 5, "45%", interviews=2, offers=1, rejected=2),
            line("source djinni", 11, 5, "45%", interviews=2, offers=1, rejected=2),
            line("fit 85-100", 2, 1, "50%", interviews=1),
            line("fit 70-84", 2, 2, "100%", interviews=1, offers=1, rejected=1),
            line("fit 55-69", 2, 1, "50%"),
            line("fit below 55", 3, 0, "0%"),
            line("fit unknown", 2, 1, "50%", rejected=1),
            line("total", 11, 5, "45%", interviews=2, offers=1, rejected=2)])

    def test_no_band_lines_when_no_counted_row_has_a_score(self):
        """Without a score there is nothing to compare: no fit line at all, not even "fit unknown"."""
        p = base.Project(self)
        self.scored(p, (None, None), ("replied",))
        p.seen("dou:7", title="UI Designer", company="Litware", first_seen=day(1), score=90)   # found, not sent
        self.assertEqual(self.stats(p, fit=True), [line("channel seen.json", 2, 1, "50%"), line("source djinni", 2, 1, "50%"),
                                                   line("total", 2, 1, "50%")])

    def test_a_band_without_rows_has_no_line(self):
        p = base.Project(self)
        self.scored(p, (90, 60))
        self.assertEqual([x.split(":")[0] for x in self.stats(p, fit=True) if x.startswith("fit ")], ["fit 85-100", "fit 55-69"])

    def test_the_fit_cell_is_read_as_the_user_left_it(self):
        """The score is the number the cell starts with, 0-100, also in bold or with words after it; anything
        else is "unknown"."""
        cells = {"86 · strong": "fit 85-100", "**72**": "fit 70-84", "100": "fit 85-100", "55/100": "fit 55-69",
                 "69.5": "fit 55-69", "7": "fit below 55", "~60": "fit 55-69", "101": "fit unknown",
                 "1000": "fit unknown", "strong": "fit unknown", "about 80": "fit unknown", "-": "fit unknown", "": "fit unknown"}
        rows = "".join(f"| `other:n{n}` | Designer · Contoso {n} | {cell} | sent | - | - | - | - |\n"
                       for n, cell in enumerate(cells))
        p = base.Project(self)
        p.write(table(active=rows))
        counts = {x.split(":")[0]: int(x.split("sent ")[1].split(",")[0]) for x in self.stats(p, fit=True) if x.startswith("fit ")}
        expected = {}
        for band in cells.values():
            expected[band] = expected.get(band, 0) + 1
        self.assertEqual(counts, expected)


class Stages(StatsCase):
    """A row that is rejected or closed now keeps the stage it got to, when seen.json says so."""

    def test_a_rejected_row_keeps_its_interview(self):
        """Without "reached" a rejection after two interviews counts as no interview at all."""
        p = base.Project(self)
        self.applied(p, KEY, 30)
        self.applied(p, "djinni:2", 30, title="Designer", company="Contoso")
        self.ok(p.sync())
        p.set_cells(KEY, status="rejected")
        p.set_cells("djinni:2", status="rejected")
        self.assertEqual(self.stats(p)[-1], line("total", 2, 2, "100%", rejected=2))
        p.entries[KEY]["reached"] = "interview"
        p.save_seen()
        self.assertEqual(self.stats(p)[-1], line("total", 2, 2, "100%", interviews=1, rejected=2))
        p.entries["djinni:2"]["reached"] = "offer"
        p.save_seen()
        self.assertEqual(self.stats(p)[-1], line("total", 2, 2, "100%", interviews=2, offers=1, rejected=2))

    def test_a_closed_row_counts_as_answered_when_it_reached_a_stage(self):
        """Closed with no answer stays unanswered; "reached" says that a person answered or how far it went.
        An "outcome" text alone proves nothing: it may read "no answer, closed"."""
        p = base.Project(self)
        for n in range(4):
            self.applied(p, f"djinni:{n}", 40, title=f"Designer {n}", company=f"Contoso {n}")
        self.ok(p.sync())
        for n in range(4):
            p.set_cells(f"djinni:{n}", status="closed")
        self.assertEqual(self.stats(p)[-1], line("total", 4, 0, "0%"))
        p.entries["djinni:1"]["outcome"] = f"{day(20)}: no answer, closed without a follow-up"
        p.entries["djinni:2"]["reached"] = "replied"
        p.entries["djinni:3"]["reached"] = "test-task"
        p.save_seen()
        self.assertEqual(self.stats(p)[-1], line("total", 4, 2, "50%", interviews=1))

    def test_a_closed_row_without_a_recorded_send_counts_only_with_a_stage(self):
        """The company wrote first, the talk ended, the row was closed: with "reached" it is one application and
        one answer. A row closed before applying is no application, whatever its "outcome" text says."""
        p = base.Project(self)
        p.seen(first_seen=day(30), outcome=f"{day(20)}: the recruiter wrote", reached="replied")
        p.seen("dou:3", title="UI Designer", company="Litware", first_seen=day(9))
        p.seen("dou:4", title="UX Designer", company="Fabrikam", first_seen=day(9),
               outcome=f"{day(5)}: closed before applying, the posting is gone")
        self.ok(p.sync())
        for key in (KEY, "dou:3", "dou:4"):
            p.set_cells(key, status="closed")
        self.assertEqual(self.stats(p), [line("channel seen.json", 1, 1, "100%"), line("source other", 1, 1, "100%"),
                                         line("total", 1, 1, "100%")])

    def test_reached_is_read_like_a_status_and_anything_else_is_ignored(self):
        """Only the four stages count, in any letter case and with a space or an underscore; another word,
        a number or a list says nothing - a row closed with it stays unanswered."""
        p = base.Project(self)
        values = ("Test task", "INTERVIEW", "test_task", "hired", "sent", "rejected", "closed", "yes", "-", 5, None,
                  ["offer"], "")
        for n, value in enumerate(values):
            self.applied(p, f"djinni:{n}", 50, title=f"Designer {n}", company=f"Contoso {n}")
            if value is not None:
                p.entries[f"djinni:{n}"]["reached"] = value
        p.save_seen()
        self.ok(p.sync())
        for n in range(len(values)):
            p.set_cells(f"djinni:{n}", status="closed")
        self.assertEqual(self.stats(p)[-1], line("total", len(values), 3, "23%", interviews=3))

    def test_reached_counts_on_a_row_that_is_still_open(self):
        """The stage reached is kept for every row, not only for a rejected or closed one: a row that went
        back to replied after an interview keeps the interview."""
        p = base.Project(self)
        self.applied(p, KEY, 20)
        p.entries[KEY]["reached"] = "interview"
        p.save_seen()
        self.ok(p.sync())
        p.set_cells(KEY, status="replied")
        self.assertEqual(self.stats(p)[-1], line("total", 1, 1, "100%", interviews=1))

    def test_a_stage_that_the_row_does_not_show_is_reported(self):
        """seen.json says the application reached an interview, the row still says sent: sync and check say
        so, and no follow-up or closing is offered for a row that was answered - neither after 12 days nor
        after 50. A row past that point is left alone."""
        p = base.Project(self)
        p.sent(12)
        self.applied(p, "djinni:2", 50, title="Designer", company="Contoso")
        waiting = [x.split(":")[0] for x in self.ok(p.sync()).stdout.splitlines() if x.startswith(("quiet:", "stale:"))]
        self.assertEqual(sorted(waiting), ["quiet", "stale"])                 # without "reached" both rows wait
        p.entries[KEY]["reached"] = "interview"
        p.entries["djinni:2"]["reached"] = "replied"
        p.save_seen()
        result = self.ok(p.sync())
        self.assertEqual([x for x in result.stdout.splitlines() if x.startswith(("quiet:", "stale:"))], [])
        self.assertEqual(sorted(x for x in result.stdout.splitlines() if x.startswith("attention:")),
                         [f"attention: djinni:2: sent, but seen.json says it reached replied - set the status that fits",
                          f"attention: {KEY}: sent, but seen.json says it reached interview - set the status that fits"])
        p.set_cells(KEY, status="rejected")
        p.set_cells("djinni:2", status="closed")
        self.assertEqual([x for x in self.ok(p.sync()).stdout.splitlines() if x.startswith("attention:")], [])

    def test_an_answer_does_not_settle_a_message_that_is_still_out(self):
        """A follow-up was handed over, and nobody said what became of it. Then seen.json records an answer
        while the row still says sent: the note about that follow-up stays, in check and in sync, next to the
        attention line - and neither a follow-up nor closing is offered, also for a row that old."""
        for ago in (14, 50):
            with self.subTest(days=ago):
                p = base.Project(self)
                p.sent(ago)
                p.folder(FOLDER + "_followup", status="handed-off", repeat="follow-up")
                notes = base.lines(p.sync(), "note:")
                self.assertEqual(len(notes), 1)
                self.assertIn(f"the follow-up {FOLDER}_followup is handed-off - settle it", notes[0])
                p.entries[KEY]["reached"] = "interview"
                p.save_seen()
                for result in (p.check(), p.sync()):
                    self.assertEqual(base.lines(result, "note:"), notes)
                    self.assertEqual(base.lines(result, "attention:"),
                                     [f"attention: {KEY}: sent, but seen.json says it reached interview - set the status that fits"])
                    self.assertEqual(base.lines(result, "quiet:") + base.lines(result, "stale:"), [])
                p.set_cells(KEY, status="interview")          # the row says so now: that message is none of this script's lines
                self.assertEqual(base.lines(p.sync(), "attention:"), [])

    def test_the_stage_of_the_row_and_the_stage_reached_add_up(self):
        """An open row counts by where it is now; "reached" never takes a stage away."""
        p = base.Project(self)
        self.applied(p, KEY, 20)
        p.entries[KEY]["reached"] = "replied"
        p.save_seen()
        self.ok(p.sync())
        p.set_cells(KEY, status="offer")
        self.assertEqual(self.stats(p)[-1], line("total", 1, 1, "100%", interviews=1, offers=1))


class Unrecorded(StatsCase):
    """Ended rows whose stage nobody recorded make the numbers too low: stats names them above the counts."""
    HOW = 'but seen.json has no stage in "reached" (look it up or ask, never guess; "sent" only when '
    REJECTED = "note: rejected, counted as no interview, " + HOW + "the no was the only answer): "
    CLOSED = "note: closed with an outcome, counted as unanswered, " + HOW + "no person answered): "

    def project(self, **statuses):
        """One vacancy sent 40 days ago per status: djinni:<name>."""
        p = base.Project(self)
        for n, name in enumerate(statuses):
            self.applied(p, f"djinni:{name}", 40, title=f"Designer {n}", company=f"Contoso {n}")
        self.ok(p.sync())
        for name, status in statuses.items():
            p.set_cells(f"djinni:{name}", status=status)
        return p

    def notes(self, p):
        return base.lines(self.ok(p.run("stats")), "note:")

    def test_ended_rows_without_a_stage_are_named_above_the_counts(self):
        """Every rejected row, and a closed one with an outcome; an open row and one closed in silence are not."""
        p = self.project(a="rejected", b="rejected", c="closed", d="closed", e="replied", f="sent")
        p.entries["djinni:c"]["outcome"] = f"{day(20)}: a call, then the role was frozen"
        p.save_seen()
        shown = self.ok(p.run("stats")).stdout.splitlines()
        self.assertEqual(sorted(shown[0].removeprefix(self.REJECTED).split(", ")), ["djinni:a", "djinni:b"])
        self.assertEqual(shown[1], self.CLOSED + "djinni:c")
        self.assertEqual(len(self.notes(p)), 2)
        self.assertEqual(shown[-1], line("total", 6, 3, "50%", rejected=2))

    def test_a_recorded_stage_settles_the_note_and_changes_the_counts(self):
        """The stage that the user remembers is written once: the row is counted by it and not named again."""
        p = self.project(a="rejected", c="closed")
        p.entries["djinni:a"]["reached"] = "interview"
        p.entries["djinni:c"].update(outcome=f"{day(20)}: a call", reached="replied")
        p.save_seen()
        self.assertEqual(self.notes(p), [])
        self.assertEqual(self.stats(p)[-1], line("total", 2, 2, "100%", interviews=1, rejected=1))

    def test_sent_says_that_it_got_no_further(self):
        """"reached": "sent" settles the note in any letter case, and changes no number."""
        for value in ("sent", "Sent", " SENT "):
            with self.subTest(value=value):
                p = self.project(a="rejected", c="closed")
                p.entries["djinni:c"]["outcome"] = f"{day(20)}: no answer, closed"
                p.save_seen()
                before = self.stats(p)
                self.assertEqual(len(self.notes(p)), 2)
                for name in "ac":
                    p.entries[f"djinni:{name}"]["reached"] = value
                p.save_seen()
                self.assertEqual(self.notes(p), [])
                self.assertEqual(self.stats(p), before)

    def test_a_word_that_is_no_stage_does_not_settle_the_note(self):
        """A typo or another type must not hide a row for good."""
        for value in ("hired", "yes", "unknown", "none", "applied", "sent-test", "-", "", 5, None, ["interview"]):
            with self.subTest(value=value):
                p = self.project(a="rejected")
                p.entries["djinni:a"]["reached"] = value
                p.save_seen()
                self.assertEqual(self.notes(p), [self.REJECTED + "djinni:a"])

    def test_sent_is_no_stage_of_its_own(self):
        """"sent" neither turns a row closed before applying into an application nor asks for another status."""
        p = self.project(a="sent")
        p.seen("dou:4", title="UX Designer", company="Fabrikam", first_seen=day(3), reached="sent")
        self.ok(p.sync())
        p.set_cells("dou:4", status="closed")
        p.entries["djinni:a"]["reached"] = "sent"
        p.save_seen()
        self.assertEqual(self.stats(p)[-1], line("total", 1, 0, "0%"))
        self.assertEqual(self.notes(p), [])
        self.assertEqual(base.lines(p.check(), "attention:"), [])

    def test_a_row_opened_again_must_not_keep_sent(self):
        """Closed in silence with "sent", then the company came back: closed once more with that word, the interview
        would be lost without a note. So sync and check ask for the stage while the row still shows it."""
        p = self.project(a="closed")
        p.entries["djinni:a"]["reached"] = "sent"
        p.save_seen()
        self.assertEqual(base.lines(p.sync(), "attention:"), [])
        for status in ("replied", "interview", "test-task", "offer"):
            with self.subTest(status=status):
                p.set_cells("djinni:a", status=status)
                for result in (p.check(), p.sync()):
                    self.assertEqual(base.lines(result, "attention:"),
                                     [f'attention: djinni:a: {status}, but seen.json still has "reached": "sent" - '
                                      f"write {status} there"])
        p.entries["djinni:a"]["reached"] = "offer"
        p.save_seen()
        self.assertEqual(base.lines(p.sync(), "attention:"), [])

    def test_every_row_is_named_as_the_tracker_writes_it(self):
        """However many there are, in their own letter case: the agent looks each one up by this ID."""
        p = base.Project(self)
        keys = [f"web:Contoso-{n}/Senior-Designer" for n in range(60)]
        for n, key in enumerate(keys):
            p.seen(key, title=f"Designer {n}", company=f"Contoso {n}", first_seen=day(31), applied=day(30))
        p.write(table(closed="\n".join(row(key, status="rejected") for key in keys)))
        self.ok(p.sync())
        notes = self.notes(p)
        self.assertEqual(len(notes), 1)
        self.assertEqual(sorted(notes[0].removeprefix(self.REJECTED).split(", ")), sorted(keys))

    def test_a_send_log_alone_is_enough(self):
        """The send is known only from the application's folder: seen.json has no entry, or one without "applied"."""
        p = base.Project(self)
        for name, key, title in (("a", "djinni:a", "Designer"), ("c", "djinni:c", "Illustrator")):
            p.folder(f"{day(40)}_{name}", key, status="sent", history=sent_history(40), title=title, company=f"Contoso {name}")
        p.seen("djinni:c", title="Illustrator", company="Contoso c", first_seen=day(41), outcome=f"{day(20)}: a call")
        self.ok(p.sync())
        p.set_cells("djinni:a", status="rejected")
        p.set_cells("djinni:c", status="closed")
        self.assertEqual(self.notes(p), [self.REJECTED + "djinni:a", self.CLOSED + "djinni:c"])

    def test_a_row_without_an_id_is_counted_and_not_named(self):
        """There is no entry to write the stage to; sync asks for the ID."""
        p = base.Project(self)
        p.write(table(closed=row("", status="rejected")))
        shown = self.ok(p.run("stats")).stdout.splitlines()
        self.assertEqual(shown[-1], line("total", 1, 1, "100%", rejected=1))
        self.assertEqual(self.notes(p), [])

    def test_a_row_that_is_not_counted_is_not_named(self):
        """Closed before applying: no application, so no number is too low because of it."""
        p = base.Project(self)
        p.seen("dou:4", title="UX Designer", company="Fabrikam", first_seen=day(3),
               outcome=f"{day(2)}: closed before applying, the posting is gone")
        self.ok(p.sync())
        p.set_cells("dou:4", status="closed")
        self.assertEqual(self.notes(p), [])

    def test_sync_and_check_do_not_repeat_it(self):
        """They run many times a day, also unattended: the note belongs to the numbers."""
        p = self.project(a="rejected")
        self.assertEqual(len(self.notes(p)), 1)
        for result in (p.sync(), p.check()):
            self.assertEqual(base.lines(result, "note:"), [])
        self.assertEqual(p.check().returncode, 0)


class Via(StatsCase):
    """How an application really travelled, when the user said so: "via" in the vacancy's seen.json entry."""

    def test_via_names_the_channel(self):
        p = base.Project(self)
        self.applied(p, KEY, 30, "company-site")
        p.seen("djinni:2", title="Designer", company="Contoso", first_seen=day(31), applied=day(30), via="Referral")
        p.seen("dou:3", title="UI Designer", company="Litware", first_seen=day(31), applied=day(30),
               via="recruiter wrote first")
        p.seen("dou:4", title="UX Designer", company="Fabrikam", first_seen=day(31), applied=day(30), via="  ")
        self.assertEqual([x for x in self.stats(p) if x.startswith("channel ")],
                         [line("channel company-site", 1, 0, "0%"), line("channel recruiter-wrote-first", 1, 0, "0%"),
                          line("channel referral", 1, 0, "0%"), line("channel seen.json", 1, 0, "0%")])

    def test_rows_where_they_wrote_first_stay_out_of_the_fit_lines(self):
        """A recruiter who wrote first is an answer by definition: such rows have their own channel line and
        count in the total, but the fit lines show only what the user chose to send."""
        p = base.Project(self)
        for n in range(4):
            p.seen(f"djinni:{n}", title=f"Designer {n}", company=f"Contoso {n}", first_seen=day(31), applied=day(30))
        for n in range(4, 7):
            p.seen(f"djinni:{n}", title=f"Designer {n}", company=f"Fabrikam {n}", first_seen=day(31), applied=day(30),
                   via="inbound")
        p.seen("djinni:7", title="Designer 7", company="Litware", first_seen=day(31), applied=day(30), via="referral")
        self.ok(p.sync())
        for n in (4, 5, 6, 7):
            p.set_cells(f"djinni:{n}", status="replied")
        shown = self.stats(p, fit=True)
        self.assertEqual([x for x in shown if not x.startswith("source ")], [
            line("channel seen.json", 4, 0, "0%"), line("channel inbound", 3, 3, "100%"),
            line("channel referral", 1, 1, "100%"), line("fit 70-84", 5, 1, "20%"), line("total", 8, 4, "50%")])

    def test_via_wins_over_the_channel_of_the_package(self):
        """The form was filled in through the kit, but a colleague passed the resume on: the user's word counts."""
        p = base.Project(self)
        self.applied(p, KEY, 30, "company-site")
        p.entries[KEY]["via"] = "referral"
        p.save_seen()
        self.assertEqual(self.stats(p)[0], line("channel referral", 1, 0, "0%"))

    def test_only_a_text_names_the_channel(self):
        """true, a number or a list in "via" is not a name: the channel is found as without it."""
        p = base.Project(self)
        for n, value in enumerate((True, 7, ["referral"], {"how": "referral"}, None)):
            p.seen(f"djinni:{n}", title=f"Designer {n}", company=f"Contoso {n}", first_seen=day(31), applied=day(30), via=value)
        self.assertEqual([x for x in self.stats(p) if x.startswith("channel ")], [line("channel seen.json", 5, 0, "0%")])

    def test_via_is_one_safe_word_group(self):
        """Letters of any alphabet stay; signs and line breaks become hyphens; a long text is cut."""
        p = base.Project(self)
        p.seen("djinni:1", applied=day(30), via="ярмарок вакансій")
        p.seen("djinni:2", title="Designer", company="Contoso", applied=day(30), via="a | b\nchannel x: sent 9")
        p.seen("djinni:3", title="Lead", company="Fabrikam", applied=day(30), via="x" * 80)
        channels = [x.split(":")[0] for x in self.stats(p) if x.startswith("channel ")]
        self.assertEqual(sorted(channels), sorted(["channel ярмарок-вакансій", "channel a-b-channel-x-sent-9", "channel " + "x" * 30]))


if __name__ == "__main__":
    unittest.main()
