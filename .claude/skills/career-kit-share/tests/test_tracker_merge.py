"""tracker.py with what outbox.py writes and decides since 2.11.0: the time of the yes with its
offset, and company names of hidden employers and with Cyrillic legal forms.

The projects are built as in test_tracker.py; where outbox.py must accept a package, it is a
LinkedIn message as in test_outbox.py. Every date is counted from today.

A test with an "Until 2.11.0" comment pins down a defect found in the review of the merged kit
and fixed; the comment says what happened before.
"""
import datetime as dt
import json
import re
import unittest

import test_tracker as base
from _kit import run, script
from test_tracker import FOLDER, day, lines, moment, sent_history

OUTBOX = script("career-apply", "outbox.py")
KEY = "linkedin:4000000001"
URL = "https://www.linkedin.com/jobs/view/4000000001/"


def offset_text(delta):
    """A UTC offset as isoformat() writes it: +HH:MM or -HH:MM."""
    minutes = int(delta.total_seconds()) // 60
    sign, minutes = ("-" if minutes < 0 else "+"), abs(minutes)
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


class Project(base.Project):
    """A tracker project that outbox.py can also work in: master resume, LinkedIn message packages."""

    def __init__(self, case):
        super().__init__(case)
        (self.root / "career" / "master-resume.json").write_text(
            json.dumps({"name": "Jane Roe", "experience": []}), encoding="utf-8")

    def message(self, name, repeat=None, status=None, history=None, approval=None):
        """A LinkedIn message to the poster about the vacancy KEY, with a send log when a status is given."""
        path = self.apps / name
        path.mkdir()
        app = {"vacancy": {"key": KEY, "title": "Product Designer", "company": "Northwind", "url": URL},
               "channel": "linkedin-message", "from": "Jane Roe",
               "recipient": {"name": "Pat Poster", "address": "", "source": "the posting, Meet the hiring team"},
               "message_file": "message.md", "attachments": [], "form_answers": []}
        if repeat:
            app["repeat_reason"] = repeat
        (path / "application.json").write_text(json.dumps(app, indent=2), encoding="utf-8")
        (path / "message.md").write_bytes(b"Hello Pat,\n\nA short question about the Product Designer role at Northwind."
                                          b"\n\nJane Roe\n")
        (path / "forbid.json").write_text("[]", encoding="utf-8")
        if status:
            log = {"status": status, "history": history or [{"at": moment(2), "status": status}]}
            if approval:
                log["approval"] = approval
            (path / "send-log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
        return path

    def outbox(self, *args):
        return run(OUTBOX, *args, cwd=self.root)


class TheTimeOfTheYes(base.TrackerCase):
    def application_waiting(self, ago=12):
        """A LinkedIn message sent `ago` days back without an answer, recorded as outbox.py records it."""
        p = Project(self)
        p.message(FOLDER, status="sent", history=sent_history(ago, "linkedin-message"))
        p.seen(KEY, url=URL, first_seen=day(ago + 1), applied=day(ago), pack=FOLDER)
        return p

    def test_a_follow_up_approved_by_outbox_holds_the_row_back(self):
        """A follow-up approved by outbox.py just now gives the note: line, not a quiet: offer."""
        p = self.application_waiting()
        follow = p.message(FOLDER + "_followup", repeat="the user asked for a follow-up")
        code = re.search(r"^code: (\w+)$", p.outbox("check", follow).stdout, re.M).group(1)
        self.ok(p.outbox("approve", follow, "--code", code))
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "quiet:"), [])
        self.assertEqual(lines(result, "note:"), [f"note: {KEY}: the follow-up {FOLDER}_followup is approved - settle "
                                                  "it (ask the user; sent or failed) before another one is offered"])

    def test_a_yes_in_either_format_expires_after_a_day(self):
        """A follow-up approved 25 hours ago no longer holds the row back, with or without utc_offset."""
        local = dt.datetime.now().astimezone().utcoffset()
        for number, offset in enumerate((None, offset_text(local))):
            with self.subTest(utc_offset=offset):
                p = self.application_waiting()
                approval = {"at": moment(25), "code": "abc123", **({"utc_offset": offset} if offset else {})}
                p.message(FOLDER + "_followup", repeat="follow-up", status="approved", approval=approval)
                result = self.ok(p.sync())
                self.assertEqual(len(lines(result, "quiet:")), 1)
                self.assertEqual(lines(result, "note:"), [])

    def approved_further_east(self, p, hours):
        """A follow-up approved by outbox.py `hours` ago in real time, on a computer two hours further east."""
        follow = p.message(FOLDER + "_followup", repeat="the user asked for a follow-up")
        code = re.search(r"^code: (\w+)$", p.outbox("check", follow).stdout, re.M).group(1)
        self.ok(p.outbox("audit", follow, "--code", code, "--verdict", "GO"))
        self.ok(p.outbox("approve", follow, "--code", code))
        east = dt.datetime.now().astimezone().utcoffset() + dt.timedelta(hours=2)
        given = (dt.datetime.now(dt.timezone.utc) + east - dt.timedelta(hours=hours)).replace(tzinfo=None)
        log = json.loads((follow / "send-log.json").read_text(encoding="utf-8"))
        log["approval"].update(at=given.isoformat(timespec="seconds"), utc_offset=offset_text(east))
        (follow / "send-log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
        return follow

    # Until 2.11.0: outbox.py came to keep the yes as local time plus "utc_offset" and to count its day
    # in real time, also when the computer's zone changed after the yes (a trip, a zone setting, the
    # spring clock change), but tracker.py's expired() still read "at" alone as the local time of now:
    # a yes given an hour ago two hours further east counted as given in the future, so expired, and
    # sync offered a new follow-up ("quiet:") while outbox.py begin accepted the approved one.
    def test_a_fresh_yes_from_another_time_zone_holds_the_row_back(self):
        """A follow-up approved an hour ago in another time zone holds the row back as outbox.py still accepts it."""
        p = self.application_waiting()
        follow = self.approved_further_east(p, 1)
        result = self.ok(p.sync())
        self.ok(p.outbox("begin", follow))                 # outbox.py: the yes is an hour old
        self.assertEqual(lines(result, "quiet:"), [])
        self.assertEqual(len(lines(result, f"note: {KEY}: the follow-up {FOLDER}_followup is approved")), 1)

    # Until 2.11.0: the same way, a yes given 25 hours ago two hours further east counted as 23 hours old
    # in tracker.py, so the expired follow-up held the row back while outbox.py begin refused it.
    def test_an_old_yes_from_another_time_zone_has_expired(self):
        """A follow-up approved 25 hours ago in another time zone no longer holds the row back, as outbox.py refuses it."""
        p = self.application_waiting()
        follow = self.approved_further_east(p, 25)
        result = self.ok(p.sync())
        begin = p.outbox("begin", follow)
        self.assertEqual((begin.returncode, begin.stderr.strip()), (1, "refused: the yes is older than a day - ask again"))
        self.assertEqual((lines(result, "note:"), len(lines(result, "quiet:"))), ([], 1))

    def test_a_follow_up_on_its_way_is_settled_with_finish(self):
        """A handed-off follow-up the user did not send is recorded as failed; the row then waits for a follow-up again."""
        p = self.application_waiting()
        follow = p.message(FOLDER + "_followup", repeat="the user asked for a follow-up")
        code = re.search(r"^code: (\w+)$", p.outbox("check", follow).stdout, re.M).group(1)
        self.ok(p.outbox("handoff", follow, "--code", code, "--evidence", "the user pastes it in the chat"))
        self.assertEqual(len(lines(self.ok(p.sync()), "note:")), 1)
        self.ok(p.outbox("finish", follow, "--status", "failed", "--evidence", "the user did not send it"))
        result = self.ok(p.sync())
        self.assertEqual((lines(result, "note:"), len(lines(result, "quiet:"))), ([], 1))

    # Until 2.11.0: outbox.py refused failed from approved ("refused: status is approved; failed is not
    # possible from there"), although sync's note: line says "settle it (ask the user; sent or failed)"
    # and SKILL.md "ask the user, record `sent` or `failed`, then go on": a follow-up the user decided not
    # to send, or one that begin refused (the daily LinkedIn limit), held the row back until its yes expired.
    def test_an_approved_follow_up_the_user_did_not_send_is_settled_as_failed(self):
        """An approved follow-up the user did not send is recorded as failed, as the note: line asks."""
        p = self.application_waiting()
        follow = p.message(FOLDER + "_followup", repeat="the user asked for a follow-up")
        code = re.search(r"^code: (\w+)$", p.outbox("check", follow).stdout, re.M).group(1)
        self.ok(p.outbox("approve", follow, "--code", code))
        self.assertIn("settle it (ask the user; sent or failed)", lines(self.ok(p.sync()), "note:")[0])
        self.ok(p.outbox("finish", follow, "--status", "failed", "--evidence", "the user did not send it"))
        result = self.ok(p.sync())
        self.assertEqual((lines(result, "note:"), len(lines(result, "quiet:"))), ([], 1))


class CompanyNames(base.TrackerCase):
    def test_hidden_employers_with_one_title_get_a_row_each(self):
        """Two found vacancies of hidden employers ("Confidential Company", "Stealth Mode") with one title get a row each."""
        for company in ("Confidential Company", "Stealth Mode"):
            with self.subTest(company=company):
                p = base.Project(self)
                p.seen("indeed:aaaa0001", title="Design Lead", company=company,
                       url="https://www.indeed.com/viewjob?jk=aaaa0001")
                p.seen("djinni:2001", title="Design Lead", company=company, url="https://djinni.co/jobs/2001-design-lead/")
                result = self.ok(p.sync())
                self.assertEqual((p.cell("indeed:aaaa0001", base.STATUS), p.cell("djinni:2001", base.STATUS)),
                                 ("found", "found"))
                self.assertEqual(lines(result, "note:"), [])

    def test_a_cyrillic_legal_form_in_front_names_the_same_job(self):
        """A found vacancy whose company differs from a sent application's only by ПрАТ in front gets no row of its own."""
        p = base.Project(self)
        title = "Продуктовий дизайнер"
        p.folder(FOLDER, "djinni:3001", "djinni", status="sent", history=sent_history(5, "djinni"), title=title,
                 company="ПрАТ «Нортвінд»")
        p.seen("djinni:3001", title=title, company="ПрАТ «Нортвінд»", first_seen=day(6), applied=day(5), pack=FOLDER)
        p.seen("dou:3002", title=title, company="Нортвінд", url="https://jobs.dou.ua/companies/x/vacancies/3002/")
        result = self.ok(p.sync())
        self.assertEqual(lines(result, "note:"), ["note: dou:3002 gets no row - the same job as djinni:3001"])
        self.assertNotIn("dou:3002", p.rows())


if __name__ == "__main__":
    unittest.main()
