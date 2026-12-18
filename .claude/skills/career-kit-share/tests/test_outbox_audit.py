"""The audit's verdict and the user's yes stand for one version of the package and of what it rests on.

Since 2.16 the code that check prints covers the package (application.json and the files that go out) and its sources:
candidate.md, master-resume.json, the folder's resume.json, vacancy.md and forbid.json, the kit's version and, for a
message on top of an application, that application's package. `outbox.py audit` records the reviewer's verdict for the
code the reviewer was given, and refuses when the package or a source changed in the meantime; `begin` sends only a
code with a GO. A later verdict for the same code replaces the earlier one.

Until 2.16: the GO lived only in audit.md, which no script read, and the code stood for the package alone, so a GO and a
yes given before candidate.md or the posting changed still let the package go out.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import test_outbox as base
from _kit import load
from test_outbox import FOLDER, MASTER, OUTBOX, read_json, write_json


class Sources(base.OutboxCase):
    def append(self, path, text):
        path.write_bytes((path.read_bytes() if path.exists() else b"") + text.encode("utf-8"))

    def test_each_source_is_part_of_the_code(self):
        folder = self.package()
        changes = {
            "candidate.md": lambda: self.append(self.career / "candidate.md", "- Languages: Portuguese\n"),
            "master-resume.json": lambda: write_json(self.career / "master-resume.json",
                                                     {**MASTER, "summary": MASTER["summary"] + " Weekend sailor."}),
            "resume.json": lambda: write_json(folder / "resume.json", {**MASTER, "headline": "Product Designer"}),
            "vacancy.md": lambda: self.append(folder / "vacancy.md", "# Product Designer\n\nNorthwind.\n"),
            "forbid.json": lambda: write_json(folder / "forbid.json", {"claim": ["Kubernetes", "Svelte"],
                                                                         "disclosure": ["Woodgrove Bank"]}),
        }
        for name, change in changes.items():
            with self.subTest(source=name):
                before = self.code(folder)
                change()
                self.assertNotEqual(self.code(folder), before)

    def test_notes_and_records_around_the_package_are_not(self):
        folder = self.package()
        before = self.code(folder)
        write_json(folder / "keywords.json", {"must": ["Figma"]})
        for name in ("Northwind_Product-Designer_prep.en.md", "progress.md", "audit.md", "fit-analysis.md"):
            (folder / name).write_bytes(b"A private note.\n")
        write_json(self.seen_path, {"djinni:1": {"title": "UX Writer", "company": "Contoso", "verdict": "recommended"}})
        (self.apps / "tracker.md").write_bytes(b"# Applications\n")
        self.assertEqual(self.code(folder), before)

    def test_the_kit_version_is_part_of_the_code(self):
        module = load(OUTBOX, "kit_outbox_audit_version")
        folder = self.package()
        app = module.read_app(folder)
        current = module.package_code(folder, app)
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "kit.json"
            other.write_bytes(json.dumps({"version": "0.0.1"}).encode("utf-8"))
            module.KIT_JSON = other
            self.assertNotEqual(module.package_code(folder, app), current)

    def test_a_message_on_top_of_an_application_stands_on_that_package(self):
        first = self.package()
        follow = self.package(FOLDER + "_followup", repeat_reason="the user asked for a follow-up")
        before = self.code(follow)
        self.approve(first)
        self.ok(self.begin(first))
        self.ok(self.finish(first, "sent", "the sent bubble"))
        self.assertEqual(self.code(follow), before, "the first package's send log is no part of the code")
        self.append(first / "message.md", "PS: a line added after it was sent.\n")
        self.assertNotEqual(self.code(follow), before)


class Verdicts(base.OutboxCase):
    def test_only_the_candidate_changed_after_the_yes(self):
        """A change to candidate.md alone is a new package: begin names it; a new audit and a new yes send it."""
        folder = self.package()
        self.approve(folder)
        (self.career / "candidate.md").write_bytes(b"# Candidate profile\n\n- Name: Jane Roe\n- Languages: Portuguese\n")
        self.refused(self.begin(folder), "the package changed after the user's yes (candidate.md changed)")
        self.assertEqual(self.status(folder), "approved")
        self.approve(folder)
        self.ok(self.begin(folder))

    def test_a_verdict_for_an_earlier_version_is_not_recorded(self):
        """The reviewer got code A; candidate.md changed while it read: audit --code A is refused, nothing is written."""
        folder = self.package()
        given = self.code(folder)
        (self.career / "candidate.md").write_bytes(b"# Candidate profile\n\n- Name: Jane Roe\n- Sailing on weekends\n")
        self.refused(self.audit(folder, "GO", code=given), "changed after check printed that code")
        self.assertFalse((folder / "send-log.json").exists())

    def test_begin_needs_a_go_for_the_code_it_sends(self):
        folder = self.package()
        code = self.code(folder)
        self.ok(self.outbox("approve", folder, "--code", code))          # a yes before the audit
        self.refused(self.begin(folder), "no GO from the audit for this package - audit it")
        self.ok(self.audit(folder, "GO", code=code))
        self.ok(self.begin(folder))

    def test_a_go_for_an_earlier_version_says_what_changed(self):
        folder = self.package()
        old = self.code(folder)
        self.ok(self.audit(folder, "GO", code=old))
        write_json(folder / "forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Woodgrove Bank", "Contoso Pharma"]})
        self.ok(self.outbox("approve", folder, "--code", self.code(folder)))   # the yes to the new version
        self.refused(self.begin(folder), f"no GO from the audit for this package (the verdict recorded is for {old} "
                                         "(forbid.json changed))")

    def test_a_no_go_stops_approve_and_begin_until_a_later_go(self):
        folder = self.package()
        code = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=code))
        self.refused(self.outbox("approve", folder, "--code", code), "the audit said NO-GO for this package")
        self.ok(self.audit(folder, "GO", code=code))
        self.ok(self.outbox("approve", folder, "--code", code))
        self.ok(self.audit(folder, "NO-GO", code=code))                   # a later NO-GO replaces the GO
        self.refused(self.begin(folder), "the audit said NO-GO for this package")
        self.assertEqual(self.status(folder), "approved")
        self.ok(self.audit(folder, "GO", code=code))
        self.assertIn("note: the audit said NO-GO after the user's yes to this code - begin needs a new yes",
                      self.ok(self.outbox("check", folder)).stdout)
        self.refused(self.begin(folder), "the audit said NO-GO after the user's yes")   # what it found is shown again
        self.ok(self.outbox("approve", folder, "--code", code))
        self.ok(self.begin(folder))

    def test_the_note_about_a_new_yes_is_only_for_an_approved_package(self):
        """Once the package is sent (the user sent it by hand), check no longer asks for a new yes."""
        folder = self.package(repeat_reason="the user asked for a second message")
        code = self.code(folder)
        self.ok(self.outbox("approve", folder, "--code", code))
        self.ok(self.audit(folder, "NO-GO", code=code))
        self.ok(self.audit(folder, "GO", code=code))
        lines = self.ok(self.outbox("check", folder)).stdout.splitlines()
        self.assertEqual(lines[:2], ["note: status is approved", "note: the audit said NO-GO after the user's yes to "
                                     "this code - begin needs a new yes, also after a later GO"])
        self.ok(self.finish(folder, "sent", "the user sent it by hand"))
        shown = self.ok(self.outbox("check", folder)).stdout
        self.assertIn("note: status is sent", shown)
        self.assertNotIn("begin needs a new yes", shown)
        self.refused(self.begin(folder), "never resend")

    def test_a_no_go_for_another_version_stays_until_that_version_is_audited_again(self):
        """A NO-GO for version A survives a GO for version B: back at A, approve and handoff refuse, and check says
        NO-GO, until an audit of A says GO."""
        folder = self.package()
        text = (folder / "message.md").read_bytes()
        a = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=a))
        (folder / "message.md").write_bytes(text + b"PS: a second draft.\n")
        self.ok(self.audit(folder, "GO"))
        (folder / "message.md").write_bytes(text)
        self.assertEqual(self.code(folder), a)
        self.assertIn("audit: NO-GO for this code", self.ok(self.outbox("check", folder)).stdout)
        self.refused(self.outbox("approve", folder, "--code", a), "the audit said NO-GO for this package")
        self.refused(self.handoff(folder, code=a), "the audit said NO-GO for this package")
        self.ok(self.audit(folder, "GO", code=a))
        self.assertNotIn("no_go_codes", self.log(folder))
        self.ok(self.handoff(folder, code=a))

    def test_an_audit_changes_no_status(self):
        folder = self.package()
        code = self.code(folder)
        self.assertIn(f"audit recorded: GO for {code}", self.ok(self.audit(folder, "GO", code=code)).stdout)
        log = self.log(folder)
        self.assertEqual((log["status"], log["history"]), ("prepared", []))
        self.assertEqual({k: log["audit"][k] for k in ("code", "verdict")}, {"code": code, "verdict": "GO"})
        self.assertEqual(sorted(log["audit"]["sources"]), ["candidate.md", "forbid.json", "master-resume.json",
                                                           "resume.json", "the kit's version", "vacancy.md"])

    def test_check_tells_the_verdict_and_ends_with_the_code(self):
        folder = self.package()

        def shown():
            lines = self.ok(self.outbox("check", folder)).stdout.strip().splitlines()
            self.assertRegex(lines[-1], r"^code: [0-9a-f]{12}$")
            return lines[-2], lines[-1][6:]

        line, code = shown()
        self.assertEqual(line, "audit: none for this code")
        self.ok(self.audit(folder, "GO", code=code))
        self.assertEqual(shown()[0], "audit: GO for this code")
        (folder / "vacancy.md").write_bytes(b"# Product Designer\n")
        self.assertEqual(shown()[0], f"audit: none for this code - the verdict recorded is for {code} "
                                     "(vacancy.md changed)")

    def test_a_damaged_verdict_is_no_go(self):
        """An audit record that is not what audit writes counts as no verdict: begin refuses, without a traceback."""
        for damaged in ("GO", ["GO"], {"code": None, "verdict": "GO"}):
            with self.subTest(audit=damaged):
                folder = self.package()
                self.approve(folder)
                log = self.log(folder)
                log["audit"] = damaged
                write_json(folder / "send-log.json", log)
                self.refused(self.begin(folder), "no GO from the audit for this package")
                self.assertEqual(read_json(folder / "send-log.json")["status"], "approved")
                shutil.rmtree(folder)


if __name__ == "__main__":
    unittest.main()
