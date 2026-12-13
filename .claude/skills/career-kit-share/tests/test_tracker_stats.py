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


class Stats(base.TrackerCase):
    def stats(self, p, *args):
        """The stats lines of a run that must end with exit code 0."""
        return self.ok(p.run("stats", *args)).stdout.splitlines()

    def applied(self, p, key, ago, channel="gmail", title="Product Designer", company="Northwind", folder=None):
        """A vacancy sent through the kit `ago` days back, as outbox.py leaves it (send log and seen.json)."""
        folder = folder or f"{day(ago)}_{company.lower()}_{title.split()[0].lower()}"
        p.folder(folder, key, channel, status="sent", history=sent_history(ago, channel), title=title, company=company)
        p.seen(key, title=title, company=company, first_seen=day(ago + 1), applied=day(ago), pack=folder)
        return folder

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
            self.assertNotRegex(result.stdout, r"(?m)^(channel |source |total: sent \d+, answered)")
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


if __name__ == "__main__":
    unittest.main()
