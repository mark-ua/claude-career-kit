"""tracker.py and history.py: what nothing else would bring back - a hand-off whose user never said whether it was sent,
an answered row without a day, a wish in Next step in the user's own words, the day of a send reported later - and a
history that answers for a search of thousands of old entries. The projects are those of test_tracker.py."""
import datetime as dt
import random
import time
import unittest

import test_tracker as base
from _kit import load, script
from test_tracker import FOLDER, KEY, day, lines, moment, row, table

TRACKER = load(base.TRACKER, "kit_tracker_reminders")
HISTORY = load(script("career-apply", "history.py"), "kit_history_reminders")
OTHER = "other:litware-planner"


class HandedOff(base.TrackerCase):
    def handed(self, ago, **over):
        p = base.Project(self)
        p.seen()
        p.folder(status="handed-off", channel="manual", history=[{"at": f"{day(ago)}T09:00:00", "status": "handed-off", "via": "handoff"}])
        self.ok(p.sync())
        if over:
            p.set_cells(KEY, **over)
        return p

    def test_a_hand_off_nobody_settled_is_asked_about(self):
        """It counted nowhere and no line named it again, after weeks too."""
        p = self.handed(35)
        note, = lines(self.ok(p.sync()), "note:")
        self.assertIn(f"{KEY}: handed off 35 days ago - ask the user whether they sent it, and when", note)
        self.assertIn(f"outbox.py finish {FOLDER} --status sent --sent-on <day>, or --status failed", note)
        self.assertEqual(lines(self.ok(self.handed(1).sync()), "note:"), [])          # they may still be at it
        self.assertEqual(len(lines(self.ok(self.handed(2).sync()), "note:")), 1)
        self.assertEqual(lines(self.ok(self.handed(5).sync("--settle", "7")), "note:"), [])

    def test_it_is_silent_once_somebody_said_what_became_of_it(self):
        later = self.handed(20, step="they send it on Friday", due=day(-3))
        self.assertEqual(lines(self.ok(later.sync()), "note:"), [])
        closed = self.handed(20, status="closed")
        self.assertEqual(lines(closed.sync(), "note:"), [])
        known = self.handed(20)
        known.seen(applied=day(19))
        self.assertEqual(lines(known.sync(), "note:"), [])

    def test_an_old_day_in_due_does_not_hide_it(self):
        p = self.handed(20, step="ask them", due=day(4))
        self.assertEqual(len(lines(self.ok(p.sync()), "note:")), 1)


class Answered(base.TrackerCase):
    def test_answered_rows_without_a_day_are_named_in_one_line(self):
        p = base.Project(self)
        p.seen(applied=day(40), outcome="they wrote back", reached="interview")
        p.seen(OTHER, title="Planner", company="Litware", applied=day(30), outcome="a task", reached="test-task")
        p.seen("other:adatum-barista", title="Barista", company="Adatum", applied=day(30), outcome="yes", reached="offer")
        p.tracker.write_text(table(active=row(status="interview") + row(OTHER, "test-task", vacancy="Planner · Litware")
                                   + row("other:adatum-barista", "offer", due=day(-2), vacancy="Barista · Adatum")), encoding="utf-8")
        note, = lines(self.ok(p.sync()), "note:")
        self.assertIn(f"without a day in Due, so nothing brings them back: {KEY} (interview), {OTHER} (test-task) - write", note)

    def test_a_wish_in_the_users_own_words_is_quoted(self):
        """"no follow-up" is read in English only: the line quotes what Next step says, in any language."""
        wish = "\u043d\u0435 \u043d\u0430\u0433\u0430\u0434\u0443\u0432\u0430\u0442\u0438, \u0447\u0435\u043a\u0430\u044e \u043d\u0430 \u0420\u0430\u0432\u0456"
        p = base.Project(self)
        p.sent(12)
        self.ok(p.sync())
        self.assertTrue(lines(self.ok(p.sync()), "quiet:")[0].endswith("- offer a follow-up"))
        p.set_cells(KEY, step=wish)
        self.assertTrue(lines(self.ok(p.sync()), "quiet:")[0].endswith(f'- offer a follow-up (its Next step: "{wish}")'))


class Days(unittest.TestCase):
    def test_the_day_the_user_named_counts(self):
        """A hand-off sent on one day and reported on another; a day named later puts an earlier report right."""
        handed, told = {"at": "2026-01-10T09:00:00", "status": "handed-off"}, {"at": "2026-01-19T09:00:00", "status": "sent"}
        self.assertEqual(TRACKER.sent_day([handed, told]), "2026-01-19")
        self.assertEqual(TRACKER.sent_day([handed, {**told, "sent_on": "2026-01-12"}]), "2026-01-12")
        self.assertEqual(TRACKER.sent_day([handed, told, {**told, "sent_on": "2026-01-12"}]), "2026-01-12")
        self.assertEqual(TRACKER.sent_day([handed, {**told, "sent_on": "soon"}]), "2026-01-19")

    def test_a_damaged_approval_is_an_old_one(self):
        """An approval that is no object ended the sync with a traceback."""
        for approval in ("yes", ["2026-01-10T09:00:00"], {"at": 5, "utc_offset": ["+02:00"]}, None):
            with self.subTest(approval=approval):
                self.assertTrue(TRACKER.expired({"status": "approved", "approval": approval}))
        fresh = {"at": moment(1), "utc_offset": ""}
        self.assertFalse(TRACKER.expired({"status": "approved", "approval": fresh}))


class LongHistory(unittest.TestCase):
    """match() with an index of seen.json against the plain walk through every entry that it replaces."""
    TITLES = ("Pastry Chef", "Barkeeper", "Barista (m/f/d)", "Barista", "Head Chef - Remote", "Waiter")
    FIRMS = ("Fabrikam", "Adatum", "Litware", "Contoso & Sons", "Proseware", "Tailspin Toys", "Confidential", "")

    def entries(self, count, seed):
        pick = random.Random(seed)
        out = {}
        for n in range(count):
            key = pick.choice((f"djinni:{7000 + n}", f"linkedin:{4100000000 + n}", f"web:c{n}/{n}", f"other:~x{n}"))
            url = {"d": f"https://djinni.co/jobs/{7000 + n}-x/", "l": f"https://www.linkedin.com/jobs/view/{4100000000 + n}/"}.get(
                key[0], f"https://jobs.example/{n % 40}")
            out[key.casefold()] = (key, {"title": pick.choice(self.TITLES), "company": pick.choice(self.FIRMS) + pick.choice(("", " GmbH", f" {n % 9}")),
                                         "url": url, "verdict": pick.choice(("recommended", "excluded: far away", "unread: budget", "needs-checking"))})
        return out

    @staticmethod
    def walk(vacancy, entries):
        """What the index must find: the entries that share an ID, and those that are the same job."""
        ids = HISTORY.job_ids(vacancy)
        return ([k for k, e in entries.values() if ids & HISTORY.job_ids({"key": k, "url": e.get("url")})],
                [k for k, e in entries.values() if HISTORY.same_job(vacancy, {"key": k, **{f: e.get(f) for f in ("title", "company", "url")}})])

    def test_the_index_finds_what_a_walk_through_all_entries_finds(self):
        entries = self.entries(700, 11)
        index, pick, found = HISTORY.Seen(entries), random.Random(12), 0
        for n in range(160):
            key, entry = pick.choice(list(entries.values()))
            vacancy = {"key": pick.choice((key, f"dou:{n}", "")), "title": pick.choice((entry["title"], "Florist")),
                       "company": pick.choice((entry["company"], "Fabrikam")), "url": pick.choice((entry["url"], ""))}
            by_id, same = self.walk(vacancy, entries)
            self.assertEqual([k for k, _ in index.with_ids(HISTORY.job_ids(vacancy))], by_id)
            self.assertEqual([k for k, e in index.alike(vacancy) if HISTORY.same_job(
                vacancy, {"key": k, **{f: e.get(f) for f in ("title", "company", "url")}})], same)
            found += bool(same)
        self.assertGreater(found, 40)

    def test_a_search_of_months_is_answered_in_seconds(self):
        """A hundred new cards against ten thousand entries took minutes, longer than pulse.py waits for the answer."""
        entries = self.entries(10_000, 21)
        cards = [{"key": f"dou:{n}", "title": f"Florist {n}", "company": f"Relecloud {n}", "url": ""} for n in range(100)]
        begun, index = time.process_time(), HISTORY.Seen(entries)
        self.assertEqual({HISTORY.match(card, [], entries, index)[0] for card in cards}, {"new"})
        self.assertLess(time.process_time() - begun, 40)      # about one second here


if __name__ == "__main__":
    unittest.main()
