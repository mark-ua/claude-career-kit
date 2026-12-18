"""outbox.py, the guard after the 2.11.0 merge: who never receives an application, a yes that is
not used, and old send logs.

The projects are built as in test_outbox.py (a LinkedIn message to the poster, no resume file),
with made-up people and companies; dates are counted from today.

A test with an "Until 2.11.0" comment pins down a defect found in the review of the merged kit
and fixed; the comment says what happened before.
"""
import datetime as dt
import unittest

import test_outbox as base
from _kit import load
from test_outbox import OUTBOX, master_with, write_json


class CurrentEmployer(base.OutboxCase):
    def employer(self, company, dates="Mar 2021 - Present", job=0):
        write_json(self.career / "master-resume.json", master_with(company, dates, job))

    def test_a_legal_form_after_the_name_does_not_hide_the_current_employer(self):
        """A running job at "Contoso SA", "Contoso GmbH" or "Contoso LLC" is refused as the hiring company "Contoso Europe"."""
        missed = []
        for number, employer in enumerate(("Contoso SA", "Contoso GmbH", "Contoso LLC", "Contoso Ltd")):
            self.employer(employer)
            result = self.outbox("check", self.other(number, company="Contoso Europe"))
            if result.returncode != 1 or "the current employer (contoso)" not in result.stdout:
                missed.append(employer)
        self.assertEqual(missed, [])

    # Until 2.11.0: company_key() dropped only the legal forms it knew as one word (ltd, sa, gmbh, llc,
    # ...). Written with dots or as several words - "Contoso S.A.", "Fabrikam Sp. z o.o.", "Fabrikam
    # B.V.", "GmbH & Co. KG", "Pty Ltd" - the legal form stayed in the employer's key ("contososa",
    # "fabrikamspzoo", "fabrikambv"), and a vacancy of "Contoso Europe" passed check while the job at
    # that employer was still running (the same vacancy was refused for "Contoso SA" or "Contoso Ltd").
    def test_a_legal_form_with_dots_or_several_words_does_not_hide_the_current_employer(self):
        """A running job at "Contoso S.A.", "Fabrikam Sp. z o.o.", "Fabrikam B.V." or "... KG" is refused as "<name> Europe"."""
        missed = []
        for number, (employer, company) in enumerate((("Contoso S.A.", "Contoso Europe"),
                                                      ("Fabrikam Sp. z o.o.", "Fabrikam Portugal"),
                                                      ("Fabrikam B.V.", "Fabrikam Group"),
                                                      ("Fabrikam GmbH & Co. KG", "Fabrikam Europe"),
                                                      ("Contoso Pty Ltd", "Contoso Group"),
                                                      ("Contoso N.V.", "Contoso Benelux"),
                                                      ("Contoso S.p.A.", "Contoso Italia"))):
            self.employer(employer)
            result = self.outbox("check", self.other(number, company=company))
            if "the current employer" not in result.stdout:
                missed.append(employer)
        self.assertEqual(missed, [])

    def test_a_legal_form_is_read_at_the_end_of_a_name_only(self):
        """company_key(): "S.A." is "SA", "Sp. z o.o." one form; KG, Pty, N.V. ... count at the end of a name, not before it."""
        company_key = load(OUTBOX).company_key
        for name in ("Contoso S.A.", "Contoso S.A", "Contoso Sp. z o.o.", "Contoso sp.z o.o.", "Contoso B.V.",
                     "Contoso GmbH & Co. KG", "Contoso Pty Ltd", "Contoso LLP", "Contoso, L.L.C.", "Contoso s.r.o."):
            with self.subTest(name=name):
                self.assertEqual(company_key(name), "contoso")
        for name, key in (("KG Contoso", "kgcontoso"), ("Sas Contoso", "sascontoso"), ("Generation Z", "generationz"),
                          ("SP Zoo", "spzoo"), ("т.о.в. Нортвінд", "нортвінд")):
            with self.subTest(name=name):
                self.assertEqual(company_key(name), key)

    def test_a_name_that_starts_like_a_legal_form_is_found_in_folders_and_letters(self):
        """For "Sas Contoso" an earlier folder without a send log is a note, and a message naming it gets no "does not name" note."""
        (self.apps / "2026-01-02_sas-contoso_ux").mkdir()
        notes = self.notes(self.ok(self.outbox("check", self.other(1, company="Sas Contoso"))))
        self.assertIn("earlier folder for this company without a send log: 2026-01-02_sas-contoso_ux - ask the user "
                      "whether an application was sent", notes)
        self.assertNotIn("message.md does not name the company - is it the right letter?", notes)

    # Until 2.11.0: still_running() took any dates with two years for a job that is over, also when the
    # end was still ahead ("Jan 2026 - Jun 2028": a fixed-term contract, a notice period; "2026–28"
    # likewise), so check let an application to that employer through.
    def test_a_job_that_ends_in_a_later_year_is_still_running(self):
        """A job whose end year is still ahead is running: its employer is refused as the hiring company."""
        year = dt.date.today().year
        for number, dates in enumerate((f"Jan {year - 1} – Jun {year + 2}", f"{year - 1}–{(year + 2) % 100:02d}")):
            with self.subTest(dates=dates):
                self.employer("Fabrikam Ltd", dates)
                self.refused(self.outbox("check", self.other(number, company="Fabrikam")), "the current employer (fabrikam)")

    def test_a_job_that_ended_in_an_earlier_year_is_over(self):
        """A job whose end year is past is over, written with four or two digits: its employer may receive an application."""
        year = dt.date.today().year
        for number, dates in enumerate((f"Jan {year - 3} – Feb {year - 1}", f"{year - 3}–{(year - 1) % 100:02d}")):
            with self.subTest(dates=dates):
                self.employer("Tailspin Toys", dates, job=1)
                result = self.ok(self.outbox("check", self.other(number, company="Tailspin Toys")))
                self.assertNotIn("current employer", result.stdout)

    # Until 2.11.0: still_running() compared years only, so a job ending later in the current year
    # ("Jan 2025 - Dec 2026" in March 2026) counted as over, and its employer could receive an application.
    def test_a_job_that_ends_later_this_year_is_still_running(self):
        """An end later this year, an end year alone that is this year, and a later end in brackets all run."""
        today = dt.date.today()
        months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
        cases = (f"Jan {today.year - 1} – Dec {today.year}", f"01/{today.year - 1} - 12/{today.year}",
                 f"{today.year - 1} – {today.year}", f"{today.year - 1}–{today.year % 100:02d}",
                 f"Mar {today.year - 1} – {months[today.month - 1]} {today.year}",
                 f"{today.year - 3} – {today.year - 1} (contract until March {today.year + 1})")
        for number, dates in enumerate(cases):
            with self.subTest(dates=dates):
                self.employer("Fabrikam Ltd", dates)
                self.refused(self.outbox("check", self.other(number, company="Fabrikam")), "the current employer (fabrikam)")

    def test_a_job_that_ended_earlier_this_year_is_over(self):
        """An end month this year that has passed ends the job, written with a name or with digits."""
        today = dt.date.today()
        if today.month == 1:
            self.skipTest("no month of this year has passed yet")
        months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
        cases = (f"Mar {today.year - 2} – {months[today.month - 2]} {today.year}",
                 f"{today.year - 2} - {today.month - 1:02d}/{today.year}",
                 f"{today.year - 2} - {today.month - 1:02d}/{today.year % 100:02d}")
        for number, dates in enumerate(cases):
            with self.subTest(dates=dates):
                self.employer("Tailspin Toys", dates, job=1)
                result = self.ok(self.outbox("check", self.other(number, company="Tailspin Toys")))
                self.assertNotIn("current employer", result.stdout)

    # Until 2.11.0: is_employer() kept the top-level domain out of the comparison with the employer's
    # first word, but not out of the one added in 2.11.0, employer.startswith(label) for labels of 5+
    # letters: for a running job at "Cloud Contoso" or "Digital Fabrikam" a recipient at
    # jobs@northwind.cloud or pat@litware.digital was refused as the current employer - a refusal
    # nothing can override.
    def test_a_long_top_level_domain_never_makes_an_address_the_employers(self):
        """A top-level domain such as .cloud or .digital never makes an address the current employer's."""
        refused = []
        for number, (employer, address) in enumerate((("Cloud Contoso", "jobs@northwind.cloud"),
                                                      ("Digital Fabrikam", "pat@litware.digital"))):
            self.employer(employer)
            folder = self.other(number, recipient={"name": "Pat Poster", "address": address,
                                                   "source": "the company's site"})
            if "the current employer" in self.outbox("check", folder).stdout:
                refused.append(employer)
        self.assertEqual(refused, [])

    def test_the_domain_of_an_employer_with_a_long_first_word_is_refused(self):
        """An address on the employer's own domain (cloud.example for "Cloud Contoso") is refused."""
        self.employer("Cloud Contoso")
        folder = self.other(1, recipient={"name": "Pat Poster", "address": "talent@cloud.example",
                                          "source": "the company's site"})
        self.refused(self.outbox("check", folder), "the current employer (cloudcontoso)")

    def test_a_handle_without_a_domain_is_compared_whole(self):
        """A recipient written as a handle without a dot ("@cloudcontoso_hr") is still compared with the employer."""
        self.employer("Cloud Contoso")
        folder = self.other(1, recipient={"name": "@cloudcontoso_hr", "address": "", "source": "the posting"})
        self.refused(self.outbox("check", folder), "the current employer (cloudcontoso)")


class HiddenEmployer(base.OutboxCase):
    # Until 2.11.0 (the review of the merged kit): a hidden employer is matched by ID only, and the same
    # title at "Confidential Company" on a second board passed check with no word, where 2.10.0 had at
    # least refused it as a repeat. Now it is let through with a note that asks the user.
    def test_the_same_title_at_a_hidden_employer_gets_a_note(self):
        """A sent package with the same title at a hidden employer gives a note, not a refusal."""
        first = self.package("2026-02-01_hidden_product-designer", key="djinni:700001", title="Senior Product Designer",
                             company="Confidential Company", url="https://djinni.co/jobs/700001-senior-product-designer/")
        self.sent(first)
        second = self.other(1, key="linkedin:4100000101", title="Senior Product Designer", company="Confidential Company",
                            url="https://www.linkedin.com/jobs/view/4100000101/")
        result = self.ok(self.outbox("check", second))
        self.assertIn("2026-02-01_hidden_product-designer: the same title at a hidden employer (sent)", result.stdout)
        self.assertIn("ask the user whether it is the same job", result.stdout)

    def test_a_recorded_application_with_the_same_title_at_a_hidden_employer_gets_a_note(self):
        """An application known only from seen.json, same title, both employers hidden: a note too."""
        write_json(self.seen_path, {"dou:900001": {"title": "Senior Product Designer", "company": "Stealth Startup",
                                                   "applied": "2026-01-10"}})
        second = self.other(2, title="Senior Product Designer", company="Undisclosed")
        result = self.ok(self.outbox("check", second))
        self.assertIn("the same title at a hidden employer - seen.json dou:900001", result.stdout)

    def test_another_title_at_a_hidden_employer_gets_no_note(self):
        """A different title at a hidden employer is another job: no note."""
        write_json(self.seen_path, {"dou:900002": {"title": "Motion Designer", "company": "Confidential",
                                                   "applied": "2026-01-10"}})
        result = self.ok(self.outbox("check", self.other(3, title="Senior Product Designer", company="Confidential")))
        self.assertNotIn("hidden employer", result.stdout)


class ApprovedNotSent(base.OutboxCase):
    def test_an_approved_package_that_will_not_go_out_is_recorded_as_failed(self):
        """finish --status failed after approve (nothing pressed) is recorded and spends the yes: begin needs a new one."""
        folder = self.package()
        self.approve(folder)
        self.assertIn("recorded: failed", self.ok(self.finish(folder, "failed", "the user did not want it sent")).stdout)
        self.assertEqual([entry["status"] for entry in self.log(folder)["history"]], ["approved", "failed"])
        self.refused(self.begin(folder), "the user's yes to this package is needed first")
        self.approve(folder)
        self.ok(self.begin(folder))


class OldSendLogs(base.OutboxCase):
    def test_a_yes_recorded_before_2_11_is_valid_for_a_day(self):
        """A yes stored without "utc_offset" (send logs of 2.10) is read as local time: valid for a day, then refused."""
        for number, (hours, accepted) in enumerate(((1, True), (25, False))):
            with self.subTest(hours=hours):
                folder = self.other(number)
                self.approve(folder)
                log = self.log(folder)
                given = dt.datetime.now() - dt.timedelta(hours=hours)
                log["approval"] = {"at": given.isoformat(timespec="seconds"), "code": log["approval"]["code"]}
                write_json(folder / "send-log.json", log)
                if accepted:
                    self.ok(self.begin(folder))
                else:
                    self.refused(self.begin(folder), "the yes is older than a day")

    def test_the_yes_keeps_its_offset_apart_from_the_local_time(self):
        """approve writes "at" as local time (YYYY-MM-DDTHH:MM:SS) and "utc_offset" as +HH:MM or -HH:MM."""
        folder = self.package()
        self.approve(folder)
        approval = self.log(folder)["approval"]
        self.assertEqual(sorted(approval), ["at", "code", "package", "sources", "utc_offset"])
        self.assertRegex(approval["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
        self.assertRegex(approval["utc_offset"], r"^[+-]\d{2}:\d{2}(:\d{2})?$")
        given = dt.datetime.fromisoformat(approval["at"] + approval["utc_offset"])
        self.assertLess(abs(dt.datetime.now(dt.timezone.utc) - given), dt.timedelta(minutes=5))

    def test_list_shows_old_and_new_send_logs_alike(self):
        """list prints a package approved under 2.10 (no utc_offset) like one approved now."""
        old, new = self.other(1), self.other(2)
        self.approve(old)
        self.approve(new)
        log = self.log(old)
        log["approval"].pop("utc_offset")
        write_json(old / "send-log.json", log)
        lines = self.ok(self.outbox("list")).stdout.splitlines()
        self.assertEqual(len(lines), 2, lines)
        for folder, line in zip((old, new), lines):
            self.assertTrue(line.startswith(f"{folder.name} | approved | "), line)


if __name__ == "__main__":
    unittest.main()
