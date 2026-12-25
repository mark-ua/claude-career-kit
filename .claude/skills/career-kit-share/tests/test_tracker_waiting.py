"""tracker.py, "Waiting for an answer": the quiet:, stale:, due: and note: lines on sent applications.

The projects are built as in test_tracker.py; every date is counted back from today."""
import unittest

import test_tracker as base
from test_tracker import FOLDER, KEY, day, lines, moment, row, table


class Waiting(base.TrackerCase):
    def waiting(self, ago, channel="gmail", due=None, args=(), followed_up=None):
        """(quiet lines, stale lines, result) for one application sent `ago` days back."""
        p = base.Project(self)
        p.sent(ago, channel)
        if followed_up is not None:
            p.entries[KEY]["followed_up"] = followed_up
            p.save_seen()
        if due is not None:
            self.ok(p.sync())
            p.set_cells(KEY, step="look again", due=due)
        result = self.ok(p.sync(*args))
        return lines(result, "quiet:"), lines(result, "stale:"), result

    def test_quiet_after_exactly_ten_days(self):
        """No line after 9 days without an answer; a quiet: line after exactly 10."""
        self.assertEqual(self.waiting(9)[:2], ([], []))
        quiet, stale, _ = self.waiting(10)
        self.assertEqual(quiet, [f"quiet: {KEY}: no answer for 10 days since {day(10)} (follow-ups: 0 of 2) - offer a follow-up"])
        self.assertEqual(stale, [])

    def test_stale_after_exactly_forty_five_days(self):
        """44 days after the application the line is still quiet:; from exactly 45 days it is stale:."""
        quiet, stale, _ = self.waiting(44)
        self.assertEqual((len(quiet), stale), (1, []))
        quiet, stale, _ = self.waiting(45)
        self.assertEqual(quiet, [])
        self.assertEqual(stale, [f"stale: {KEY}: no answer 45 days after the application of {day(45)} (follow-ups: 0) "
                                 "- offer to close it as no answer"])

    def test_a_bounce_and_a_new_send_count_from_the_new_send(self):
        """A package that bounced and went out again from the same folder waits from the second send: the
        quiet: line does not count from the day of the send that failed (an independent review of 2.18)."""
        p = base.Project(self)
        history = (base.sent_history(13) + [{"at": f"{day(13)}T10:00:00", "status": "failed", "reason": "bounced"}]
                   + base.sent_history(0))
        p.folder(FOLDER, KEY, "gmail", status="sent", history=history)
        p.seen(KEY, first_seen=day(14), applied=day(0), pack=FOLDER)
        result = self.ok(p.sync())
        self.assertEqual((lines(result, "quiet:"), lines(result, "stale:")), ([], []))
        p.folder(FOLDER, KEY, "gmail", status="sent", history=base.sent_history(13))   # no bounce: 13 days of quiet
        self.assertEqual(len(lines(self.ok(p.sync()), "quiet:")), 1)
        later = [{"at": f"{day(0)}T09:06:00", "status": "sent", "evidence": "user reported"}]   # no "sending" after it
        p.folder(FOLDER, KEY, "gmail", status="sent", history=base.sent_history(13) + history[3:4] + later)
        self.assertEqual(lines(self.ok(p.sync()), "quiet:"), [])

    def test_quiet_and_stale_options_move_the_limits(self):
        """--quiet and --stale set the two limits in days."""
        self.assertEqual(self.waiting(2, args=("--quiet", "3"))[:2], ([], []))
        self.assertEqual(len(self.waiting(3, args=("--quiet", "3"))[0]), 1)
        quiet, stale, _ = self.waiting(19, args=("--stale", "20"))
        self.assertEqual((len(quiet), len(stale)), (1, 0))
        quiet, stale, _ = self.waiting(20, args=("--stale", "20"))
        self.assertEqual((len(quiet), len(stale)), (0, 1))

    def test_check_prints_the_same_waiting_lines(self):
        """check counts like sync; quiet: and stale: alone do not make it exit 1."""
        p = base.Project(self)
        p.sent(12)
        self.ok(p.sync())
        result = self.ok(p.check())
        self.assertEqual(len(lines(result, "quiet:")), 1)

    def test_a_due_date_ahead_silences_quiet_and_stale(self):
        """A Due date still ahead silences both lines; on that day they come back, with a due: line."""
        self.assertEqual(self.waiting(12, due=day(-1))[:2], ([], []))
        self.assertEqual(self.waiting(50, due=day(-1))[:2], ([], []))
        quiet, stale, result = self.waiting(12, due=day(0))
        self.assertEqual((len(quiet), len(stale)), (1, 0))
        self.assertEqual(lines(result, "due:"), [f"due: {KEY}: look again ({day(0)})"])
        quiet, stale, _ = self.waiting(50, due=day(0))
        self.assertEqual((len(quiet), len(stale)), (0, 1))

    def marked(self, ago, step):
        """(quiet lines, stale lines) for one application sent `ago` days back whose Next step reads `step`."""
        p = base.Project(self)
        p.sent(ago)
        self.ok(p.sync())
        p.set_cells(KEY, step=step)
        result = self.ok(p.sync())
        return lines(result, "quiet:"), lines(result, "stale:")

    def test_no_follow_up_as_the_next_step_silences_quiet(self):
        """The user's own mark: Next step is the words "no follow-up" - alone, or followed by a note after a
        comma or after a hyphen, hyphens or a dash with spaces around them; quotation marks around the words
        do not count. No follow-up is offered for that row, with or without a Due date."""
        for step in ("no follow-up", "No follow-up", "no followup", "no follow up", "NO FOLLOW-UPS, they said two weeks",
                     "no follow-up - the user decided", "**no follow-up**", "no follow-up.", "no follow-up, see the call",
                     "no follow-up – asked Ravi for a referral", "no follow-up — wait for the contact",
                     "no follow-up -- asked Ravi", "no follow-up − asked Ravi", '"no follow-up"',
                     "“no follow-up”, wait for Ravi", "no follow-up --- asked Ravi", "‘no follow-up’", "„no follow-up“"):
            with self.subTest(step=step):
                self.assertEqual(self.marked(12, step), ([], []))

    def test_other_words_about_a_follow_up_silence_nothing(self):
        """A sentence that only holds the words, or goes on after them, keeps the line: "no follow-up yet"
        says that one is still due."""
        for step in ("-", "follow-up sent by hand", "ask whether a follow-up is welcome", "piano follow-up", "no-reply mailbox",
                     "keine Nachfrage", "no follow-up yet - draft one", "no follow-up sent so far", "wait - no follow-up",
                     "there was no follow-up", "no follow-up needed", "no follow-up (yet)", "no follow-up? ask the user",
                     "no follow-up-email sent yet", "no follow-up: none was sent", "2026-01-15: no follow-up",
                     "no follow-up until Ravi answers", "no follow-up (referral)", "no follow-up–yet", "wait – no follow-up",
                     "no follow-up –yet", "no follow-up– yet", "~~no follow-up~~", "no follow-up ---- yet"):
            with self.subTest(step=step):
                quiet, stale = self.marked(12, step)
                self.assertEqual((len(quiet), stale), (1, []))

    def test_no_follow_up_does_not_stop_the_offer_to_close(self):
        """The mark silences the follow-up, not the end: a stale row is still offered for closing."""
        quiet, stale = self.marked(45, "no follow-up")
        self.assertEqual((quiet, len(stale)), ([], 1))

    def test_a_due_date_in_another_form_is_reported_and_silences_nothing(self):
        """Due is YYYY-MM-DD or "-": another form is reported and the clock keeps running."""
        for due in ("15.01.2027", "tomorrow", f"{day(-400)[:4]}-02-30", f"{day(-3)} 10:00"):
            with self.subTest(due=due):
                quiet, _, result = self.waiting(12, due=due)
                self.assertEqual(len(quiet), 1)
                self.assertEqual(lines(result, "attention:"), [f'attention: {KEY}: Due must be YYYY-MM-DD or -, not "{due}"'])

    def test_due_lines(self):
        """due: lists the rows whose Due is today or past, not dates ahead and not rows in the closed table."""
        p = base.Project(self)
        p.write(table(active=row("other:a", "prepared", step="send it", due=day(1)) + row("other:b", "prepared", step="later", due=day(-1)),
                      found=row("other:c", "found", step="decide", due=day(0)),
                      closed=row("other:d", "skipped", step="old", due=day(9))))
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "due:"), [f"due: other:a: send it ({day(1)})", f"due: other:c: decide ({day(0)})"])

    def test_form_only_applications_get_no_quiet_line(self):
        """Sent only through a form (company site, Indeed, Easy Apply, DOU): no quiet: line, only stale: later."""
        for channel in ("company-site", "indeed", "linkedin-easy-apply", "dou"):
            with self.subTest(channel=channel):
                self.assertEqual(self.waiting(12, channel)[:2], ([], []))
                quiet, stale, _ = self.waiting(46, channel)
                self.assertEqual((len(quiet), len(stale)), (0, 1))
        for channel in ("gmail", "linkedin-message", "djinni", "manual"):
            with self.subTest(channel=channel):
                self.assertEqual(len(self.waiting(12, channel)[0]), 1)

    # Until 2.11.0 (the validation of the merged kit): an Indeed or DOU application is handed off to the
    # user by default (channel "manual") and goes through that board's form, but only the board channels
    # counted as forms, so every such application got quiet: follow-up offers with no thread to write in.
    def test_a_handed_off_indeed_or_dou_application_is_a_form(self):
        """A manual hand-off of an Indeed or DOU vacancy gets no quiet: line; one of another board does."""
        for key, expected in (("indeed:0a1b2c3d4e5f6a7b", 0), ("dou:380001", 0), ("djinni:900001", 1),
                              ("other:northwind-design", 1)):
            with self.subTest(key=key):
                p = base.Project(self)
                p.sent(12, "manual", key=key)
                self.assertEqual(len(lines(self.ok(p.sync()), "quiet:")), expected)

    def test_a_follow_up_through_a_thread_lifts_the_form_rule(self):
        """An application sent through a form and followed up by e-mail has a thread: quiet: is offered again."""
        p = base.Project(self)
        p.sent(25, "company-site")
        p.sent(11, name=FOLDER + "_followup", repeat="follow-up")
        self.assertEqual(len(lines(self.ok(p.sync()), "quiet:")), 1)

    def test_only_sent_rows_wait_for_an_answer(self):
        """A row the user moved on from sent (replied, interview, rejected, closed) gets neither quiet: nor stale:."""
        for status in ("replied", "interview", "rejected", "closed"):
            with self.subTest(status=status):
                p = base.Project(self)
                p.sent(50)
                self.ok(p.sync())
                p.set_cells(KEY, status=status)
                result = self.ok(p.sync())
                self.assertEqual(lines(result, "quiet:") + lines(result, "stale:"), [])

    def test_an_application_recorded_only_in_seen_json_waits_too(self):
        """An "applied" date in seen.json is the first contact."""
        p = base.Project(self)
        p.seen(first_seen=day(20), applied=day(11))
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:"),
                         [f"quiet: {KEY}: no answer for 11 days since {day(11)} (follow-ups: 0 of 2) - offer a follow-up"])

    def test_a_sent_follow_up_folder_counts_as_a_contact(self):
        """The wait restarts at a sent follow-up package, which is counted in the quiet: line."""
        p = base.Project(self)
        p.sent(25)
        p.sent(5, name=FOLDER + "_followup", repeat="follow-up")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:") + lines(result, "stale:"), [])
        p = base.Project(self)
        p.sent(25)
        p.sent(12, name=FOLDER + "_followup", repeat="follow-up")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:"),
                         [f"quiet: {KEY}: no answer for 12 days since {day(12)} (follow-ups: 1 of 2) - offer a follow-up"])

    def test_two_follow_ups_without_an_answer_are_stale_never_a_third(self):
        """After two follow-ups no further quiet: line comes; once the wait is over the row is stale:."""
        p = base.Project(self)
        p.sent(31)
        p.sent(20, name=FOLDER + "_followup", repeat="follow-up")
        p.sent(9, name=FOLDER + "_followup2", repeat="follow-up")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:") + lines(result, "stale:"), [])
        p = base.Project(self)
        p.sent(32)
        p.sent(21, name=FOLDER + "_followup", repeat="follow-up")
        p.sent(10, name=FOLDER + "_followup2", repeat="follow-up")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:"), [])
        self.assertEqual(len(lines(result, "stale:")), 1)
        self.assertIn("(follow-ups: 2)", lines(result, "stale:")[0])

    def test_two_packages_on_one_day_are_one_contact(self):
        """Contacts are counted one a day: a message sent the same day as the application is no follow-up."""
        p = base.Project(self)
        p.sent(12)
        p.sent(12, "linkedin-message", name=FOLDER + "_followup", repeat="a line to the recruiter")
        result = self.ok(p.sync())
        self.assertIn("(follow-ups: 0 of 2)", lines(result, "quiet:")[0])

    def test_follow_ups_the_user_sent_by_hand_count(self):
        """Dates under "followed_up" in seen.json are contacts, as a list or as one text; typos are ignored."""
        quiet, _, _ = self.waiting(25, followed_up=[day(12)])
        self.assertEqual(quiet, [f"quiet: {KEY}: no answer for 12 days since {day(12)} (follow-ups: 1 of 2) - offer a follow-up"])
        self.assertEqual(self.waiting(25, followed_up=[day(4)])[:2], ([], []))
        for both in ([day(22), day(11)], f"{day(22)}, {day(11)}"):
            with self.subTest(followed_up=both):
                quiet, stale, _ = self.waiting(35, followed_up=both)
                self.assertEqual(quiet, [])
                self.assertIn("(follow-ups: 2)", stale[0])
        quiet, _, _ = self.waiting(25, followed_up=[f"{day(0)[:4]}-13-45", day(-3), "soon", "1999-12-31"])
        self.assertIn("(follow-ups: 0 of 2)", quiet[0])

    def test_a_follow_up_on_its_way_gets_a_note_instead_of_an_offer(self):
        """A follow-up folder that is sending, unconfirmed, handed off or approved within a day gives note:, not quiet:."""
        for status in ("sending", "unconfirmed", "handed-off", "approved"):
            with self.subTest(status=status):
                p = base.Project(self)
                p.sent(12)
                p.folder(FOLDER + "_followup", status=status, repeat="follow-up", approval={"at": moment(2), "code": "abc123"})
                result = self.ok(p.sync())
                self.assertEqual(lines(result, "quiet:"), [])
                self.assertEqual(lines(result, "note:"),
                                 [f"note: {KEY}: the follow-up {FOLDER}_followup is {status} - settle it (ask the user; "
                                  "sent or failed) before another one is offered"])

    def test_a_day_in_due_does_not_hide_a_follow_up_on_its_way(self):
        """Due holds a day that is still ahead: no follow-up and no closing is offered before it. What became of
        a follow-up that is on its way is another question - its note stays, for each state of the folder, with
        an answer in seen.json and without one, in check and in sync (found in a second review of the 2.18
        preview). A settled folder gives no note."""
        for status in ("sending", "unconfirmed", "handed-off", "approved"):
            for answer in (None, "interview"):
                with self.subTest(status=status, reached=answer):
                    p = base.Project(self)
                    p.sent(50)
                    p.folder(FOLDER + "_followup", status=status, repeat="follow-up", approval={"at": moment(2), "code": "abc123"})
                    self.ok(p.sync())                         # the row is in the tracker now
                    if answer:
                        p.entries[KEY]["reached"] = answer
                        p.save_seen()
                    p.set_cells(KEY, step="wait", due=day(-3))
                    for result in (p.check(), p.sync()):
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertEqual(lines(result, "quiet:") + lines(result, "stale:"), [])
                        self.assertEqual(lines(result, "note:"),
                                         [f"note: {KEY}: the follow-up {FOLDER}_followup is {status} - settle it (ask the "
                                          "user; sent or failed) before another one is offered"])
        p = base.Project(self)
        p.sent(50)
        p.folder(FOLDER + "_followup", status="handed-off", repeat="follow-up")
        self.ok(p.sync())
        p.set_cells(KEY, step="wait", due=day(-3))
        self.assertEqual(len(lines(self.ok(p.sync()), "note:")), 1)
        p.folder(FOLDER + "_followup", status="failed", repeat="follow-up")    # settled: the day in Due is all that counts
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "note:") + lines(result, "quiet:") + lines(result, "stale:"), [])

    def test_a_follow_up_on_its_way_is_noted_on_a_row_without_a_dated_contact(self):
        """"applied" in seen.json is a word and no date: the row has no contact to count the days from, so no
        follow-up and no closing is offered for it. A follow-up folder that is on its way gets its note all the
        same - until 2.18 the note needed a dated contact."""
        p = base.Project(self)
        p.seen(first_seen=day(20), applied="yes")
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, base.STATUS), "sent")
        self.assertEqual(lines(result, "quiet:") + lines(result, "stale:") + lines(result, "note:"), [])
        followup = f"{day(1)}_northwind_design_followup"
        p.folder(followup, status="handed-off", repeat="follow-up")
        for result in (p.check(), p.sync()):
            self.assertEqual(lines(result, "quiet:") + lines(result, "stale:"), [])
            self.assertEqual(lines(result, "note:"), [f"note: {KEY}: the follow-up {followup} is handed-off - settle it (ask the "
                                                      "user; sent or failed) before another one is offered"])

    def test_an_approval_older_than_a_day_no_longer_holds_the_row_back(self):
        """A follow-up approved more than a day ago is a draft again: the quiet: line returns, no note:."""
        p = base.Project(self)
        p.sent(12)
        p.folder(FOLDER + "_followup", status="approved", repeat="follow-up", approval={"at": moment(25), "code": "abc123"})
        result = self.ok(p.sync())
        self.assertEqual(len(lines(result, "quiet:")), 1)
        self.assertEqual(lines(result, "note:"), [])

    def test_a_failed_or_only_prepared_follow_up_is_no_contact(self):
        """A follow-up that failed or was never sent neither counts nor holds the row back."""
        for status in (None, "failed"):
            with self.subTest(status=status):
                p = base.Project(self)
                p.sent(12)
                p.folder(FOLDER + "_followup", status=status, repeat="follow-up")
                result = self.ok(p.sync())
                self.assertIn("(follow-ups: 0 of 2)", lines(result, "quiet:")[0])
                self.assertEqual(lines(result, "note:"), [])

    def test_a_follow_up_on_its_way_holds_back_the_stale_line(self):
        """A follow-up that is sending, unconfirmed, handed off or approved within a day gets its note: also on a 45+ day old application."""
        # Until 2.11.0: silence() returned the stale: line before it looked at the follow-up on its way, so a
        # row whose application was 45+ days old got "offer to close it as no answer" and no note:, and for a
        # handed-off or approved follow-up no line mentioned that follow-up at all.
        for status in ("sending", "unconfirmed", "handed-off", "approved"):
            with self.subTest(status=status):
                p = base.Project(self)
                p.sent(46)
                p.folder(FOLDER + "_followup", status=status, repeat="follow-up", approval={"at": moment(2), "code": "abc123"})
                result = self.ok(p.sync())
                self.assertEqual(lines(result, "note:"),
                                 [f"note: {KEY}: the follow-up {FOLDER}_followup is {status} - settle it (ask the user; "
                                  "sent or failed) before another one is offered"])
                self.assertEqual(lines(result, "stale:") + lines(result, "quiet:"), [])

    def test_a_settled_follow_up_lets_the_stale_line_come(self):
        """Once the follow-up is recorded as failed, or its yes is over a day old, a 45+ day old row gets its stale: line."""
        for status, hours in (("failed", 2), ("approved", 25)):
            with self.subTest(status=status):
                p = base.Project(self)
                p.sent(46)
                p.folder(FOLDER + "_followup", status=status, repeat="follow-up", approval={"at": moment(hours), "code": "abc123"})
                result = self.ok(p.sync())
                self.assertEqual(lines(result, "note:"), [])
                self.assertEqual(len(lines(result, f"stale: {KEY}: no answer 46 days after the application of {day(46)}")), 1)

    def test_a_follow_up_of_an_application_sent_without_the_kit_leaves_the_row_sent(self):
        """An application recorded only in seen.json stays sent while its follow-up package is unconfirmed or sending."""
        # Until 2.11.0: collect() gave the vacancy the status of the follow-up folder ("unconfirmed" or
        # "sending"), because "applied" in seen.json did not override those two, so sync printed "seen.json says
        # applied <date>, the send log says unconfirmed" and "the tracker says sent, the records say unconfirmed
        # - ask the user, then correct the wrong one", and a new row was added as unconfirmed.
        for status in ("unconfirmed", "sending"):
            with self.subTest(status=status):
                p = base.Project(self)
                p.seen(first_seen=day(20), applied=day(12))
                self.ok(p.sync())
                followup = f"{day(1)}_northwind_design_followup"
                p.folder(followup, status=status, repeat="follow-up")
                result = self.ok(p.sync())
                self.assertEqual(p.cell(KEY, base.STATUS), "sent")
                self.assertEqual(len(lines(result, f"note: {KEY}: the follow-up {followup} is {status}")), 1)
                self.assertEqual(lines(result, "attention:"),
                                 [f"attention: {followup}: {status} - look whether it went out; never resend before that"])
                p.tracker.unlink()
                self.ok(p.sync())
                self.assertEqual(p.cell(KEY, base.STATUS), "sent")

    def test_an_open_application_package_is_not_covered_by_seen_json(self):
        """An application package (not a follow-up) still sending or unconfirmed is not made sent by an applied date in seen.json."""
        p = base.Project(self)
        p.seen(first_seen=day(20), applied=day(12))
        p.folder(status="unconfirmed")
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, base.STATUS), "unconfirmed")
        self.assertEqual(lines(result, "attention:"),
                         [f"attention: {KEY}: seen.json says applied {day(12)}, the send log says unconfirmed",
                          f"attention: {FOLDER}: unconfirmed - look whether it went out; never resend before that"])

    def test_the_same_follow_up_of_a_kit_application_is_not_a_conflict(self):
        """An unconfirmed follow-up of an application the kit sent leaves the row sent, with a note and a warning."""
        p = base.Project(self)
        p.sent(12)
        self.ok(p.sync())
        p.folder(FOLDER + "_followup", status="unconfirmed", repeat="follow-up")
        result = self.ok(p.sync())
        self.assertEqual(p.cell(KEY, base.STATUS), "sent")
        self.assertEqual(len(lines(result, "note:")), 1)
        self.assertEqual(lines(result, "attention:"),
                         [f"attention: {FOLDER}_followup: unconfirmed - look whether it went out; never resend before that"])


if __name__ == "__main__":
    unittest.main()
