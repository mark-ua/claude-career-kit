"""What the guard does when the records around a package are not what it wrote, or change while it runs.

Found in an independent review of the 2.16 preview, each reproduced on synthetic packages, most through the
commands themselves; read errors and edits made during a command are put in place with mock:

- a NO-GO was lost when another version of the package was audited in between (A, then B, then A again): the refused
  version could be approved and handed off. NO-GO codes are now kept until an audit of the same code says GO;
- a file saved while a command ran (application.json after check, candidate.md during begin's scan of the other logs)
  went unnoticed: the command now reads the package and its sources again and compares the whole SHA-256 before it
  writes;
- a GO that audit did not write (fields missing, a snapshot that does not match its code) counted, and an audit record
  that was no object counted as no audit at all;
- an unreadable source, a kit.json without a version and an unreadable file of the application a follow-up follows
  still gave a code; a follow-up folder without a name before "_followup" and an approval time that is no date ended in
  a traceback.

A second review added the classes Rereview and DamagedLog: a send log changed by hand could still
reach sending through a no_go_at set to null or a time that is not in the form the commands write.
"""
import contextlib
import datetime as dt
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_outbox as base
import test_outbox_compat as compat
from _kit import load, run


class Integrity(base.OutboxCase):
    def before(self, folder):
        path = folder / "send-log.json"
        return path.read_bytes() if path.exists() else None

    def rejected(self, folder, before, result):
        self.refused(result)
        self.assertEqual(before, self.before(folder), "the refusal changed the log")

    def inside_cli(self, module, *args):
        output = io.StringIO()
        rc = 0
        with mock.patch.object(sys, "argv", ["outbox.py", *map(str, args)]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                module.main()
            except SystemExit as error:
                rc = error.code if isinstance(error.code, int) else 1
                print(str(error), file=output)
        return rc, output.getvalue()

    def back_to_a(self):
        folder = self.package()
        path = folder / "message.md"
        a = path.read_bytes()
        shown = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=shown))
        self.refused(self.handoff(folder, code=shown))
        path.write_bytes(a + b"PS: This is a different draft.\n")
        b = self.code(folder)
        self.assertNotEqual(b, shown)
        self.ok(self.audit(folder, "GO", code=b))
        path.write_bytes(a)
        self.assertEqual(self.code(folder), shown)
        return folder, shown

    def test_no_go_survives_other_code_handoff(self):
        folder, shown = self.back_to_a()
        self.rejected(folder, self.before(folder), self.handoff(folder, code=shown))
        self.assertIn("audit: NO-GO for this code", self.ok(self.outbox("check", folder)).stdout)
        self.ok(self.audit(folder, "GO", code=shown))
        self.ok(self.handoff(folder, code=shown))

    def test_no_go_survives_other_code_approve(self):
        folder, shown = self.back_to_a()
        self.rejected(folder, self.before(folder), self.outbox("approve", folder, "--code", shown))

    def test_malformed_current_go_is_not_enough(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["audit"] = {"code": log["approval"]["code"], "verdict": "GO"}
        base.write_json(folder / "send-log.json", log)
        self.rejected(folder, self.before(folder), self.begin(folder))

    def test_wrong_snapshot_is_not_a_go(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["audit"]["sources"]["candidate.md"] = "a" * 16
        base.write_json(folder / "send-log.json", log)
        self.rejected(folder, self.before(folder), self.begin(folder))

    def test_corrupt_audit_is_not_an_unaudited_handoff(self):
        folder = self.package()
        code = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=code))
        log = self.log(folder)
        log["audit"] = ["NO-GO"]
        base.write_json(folder / "send-log.json", log)
        self.rejected(folder, self.before(folder), self.handoff(folder, code=code))

    def test_malformed_approval_has_a_controlled_refusal(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["approval"]["at"] = "bad date"
        base.write_json(folder / "send-log.json", log)
        self.rejected(folder, self.before(folder), self.begin(folder))

    def test_audit_locks_and_cannot_reorder_the_last_verdict(self):
        folder = self.package()
        code = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=code))
        (self.apps / ".outbox.lock").touch()
        self.rejected(folder, self.before(folder), self.audit(folder, "GO", code=code))

    def test_unreadable_candidate_gives_no_code(self):
        folder = self.package()
        module = load(base.OUTBOX, "review_source_io")
        candidate = self.career / "candidate.md"
        read_bytes = Path.read_bytes

        def fail(path):
            if path == candidate:
                raise PermissionError("synthetic read error")
            return read_bytes(path)

        with mock.patch.object(Path, "read_bytes", fail):
            rc, text = self.inside_cli(module, "check", folder)
        self.assertEqual(rc, 1, text)
        self.assertNotIn("code: ", text)
        self.assertIsNone(self.before(folder))

    def test_unreadable_original_message_gives_no_followup_code(self):
        original = self.package()
        self.sent(original)
        folder = self.package(base.FOLDER + "_followup2", repeat_reason="Requested by the user")
        module = load(base.OUTBOX, "review_original_io")
        read_bytes = Path.read_bytes

        def fail(path):
            if path == original / "message.md":
                raise PermissionError("synthetic read error")
            return read_bytes(path)

        with mock.patch.object(Path, "read_bytes", fail):
            rc, text = self.inside_cli(module, "check", folder)
        self.assertEqual(rc, 1, text)
        self.assertNotIn("code: ", text)

    def test_blank_parent_name_does_not_crash(self):
        folder = self.package("_followup")
        self.refused(self.outbox("check", folder))

    def test_corrupt_kit_version_gives_no_code(self):
        folder = self.package()
        module = load(base.OUTBOX, "review_manifest")
        module.KIT_JSON = self.root / "kit.json"
        module.KIT_JSON.write_text("{", encoding="utf-8")
        rc, text = self.inside_cli(module, "check", folder)
        self.assertEqual(rc, 1, text)
        self.assertNotIn("code: ", text)

    def test_candidate_saved_during_begin_scan(self):
        folder = self.package()
        self.approve(folder)
        before = self.before(folder)
        module = load(base.OUTBOX, "review_scan")
        read_log = module.read_log
        edits = []

        def edit_on_second_read(path):
            log = read_log(path)
            if path == folder:
                edits.append(path)
                if len(edits) == 2:  # the daily limit scan, before the sending record
                    (self.career / "candidate.md").write_bytes(b"# Candidate\nNew information.\n")
            return log

        with mock.patch.object(module, "read_log", edit_on_second_read):
            rc, text = self.inside_cli(module, "begin", folder)
        self.assertGreaterEqual(len(edits), 2)
        self.assertEqual(rc, 1, text)
        self.assertEqual(self.before(folder), before)

    def test_application_saved_during_handoff_check(self):
        folder = self.package()
        code = self.code(folder)
        module = load(base.OUTBOX, "review_app")
        check = module.check

        def edit_after_check(path, app):
            result = check(path, app)
            self.edit(path, lambda data: data["recipient"].update(name="Other recipient"))
            return result

        with mock.patch.object(module, "check", edit_after_check):
            rc, text = self.inside_cli(module, "handoff", folder, "--code", code, "--evidence", "test")
        self.assertEqual(rc, 1, text)
        self.assertIsNone(self.before(folder))

    def test_handoff_after_candidate_only_change_preserves_approval_log(self):
        folder = self.package()
        self.approve(folder)
        shown = self.code(folder)
        (self.career / "candidate.md").write_bytes(b"# Candidate\nNew information.\n")
        self.rejected(folder, self.before(folder), self.handoff(folder, code=shown))
        self.assertEqual(self.status(folder), "approved")

    def test_unaudited_external_followup_is_still_possible(self):
        folder = self.package(base.FOLDER + "_followup2", repeat_reason="User sent the original outside the kit")
        self.ok(self.handoff(folder))
        self.refused(self.begin(folder))

    def test_new_yes_is_needed_if_the_user_did_not_send_by_hand(self):
        folder = self.package()
        self.approve(folder)
        self.ok(self.handoff(folder))
        self.ok(self.finish(folder, "failed", "user reports no send"))
        self.refused(self.begin(folder))
        self.approve(folder)
        self.ok(self.begin(folder))  # only records sending in a disposable local log

    def test_do_not_revive_a_go_for_a_previous_draft(self):
        folder = self.package()
        self.approve(folder)
        path = folder / "message.md"
        a = path.read_bytes()
        path.write_bytes(a + b"PS: Another draft.\n")
        self.ok(self.audit(folder, "GO"))
        path.write_bytes(a)
        self.rejected(folder, self.before(folder), self.begin(folder))

    def test_a_2_15_writer_preserves_a_refusal_for_another_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = compat.old_kit(Path(tmp))
            if missing:
                compat.skip_or_fail(self, missing)
            folder = self.package()
            path = folder / "message.md"
            a = path.read_bytes()
            code = self.code(folder)
            self.ok(self.audit(folder, "NO-GO", code=code))
            path.write_bytes(a + b"PS: Corrected draft.\n")
            self.approve(folder)
            self.ok(run(Path(tmp) / compat.FILES[0], "finish", folder, "--status", "failed",
                        "--evidence", "test: no attempt", cwd=self.root))
            self.assertEqual(self.status(folder), "failed")
            path.write_bytes(a)
            self.rejected(folder, self.before(folder), self.handoff(folder, code=code))

    def test_keywords_change_the_echo_note_but_not_the_code(self):
        phrase = "shape the future of our billing console together with engineers"
        folder = self.package(message=f"At Northwind I want to {phrase}.\n")
        (folder / "vacancy.md").write_text(f"You will {phrase}.\n", encoding="utf-8")
        code = self.code(folder)
        self.assertIn("echo in message.md", self.ok(self.outbox("check", folder)).stdout)
        base.write_json(folder / "keywords.json", {"must": [phrase]})
        self.assertNotIn("echo in message.md", self.ok(self.outbox("check", folder)).stdout)
        self.assertEqual(self.code(folder), code)


class Rereview(base.OutboxCase):
    """The second review: a NO-GO after the yes, several NO-GO codes at once, 2.15 writing such a
    log, a hand-off after a new GO, a missing or odd file of the application a follow-up follows, and the second
    reading before a write in audit and approve."""
    def must_not_write(self, folder, *args, words=()):
        path = folder / "send-log.json"
        before = path.read_bytes() if path.exists() else None
        result = self.outbox(args[0], folder, *args[1:])
        self.refused(result, *words)
        self.assertEqual(before, path.read_bytes() if path.exists() else None)
        return result

    def refused_after_yes(self, folder):
        code = self.code(folder)
        self.ok(self.outbox("approve", folder, "--code", code))
        self.ok(self.audit(folder, "NO-GO", code=code))
        log = self.log(folder)
        self.assertEqual(log["approval"]["no_go_at"], log["audit"]["at"])
        self.assertEqual(log["no_go_codes"], [code])
        self.assertEqual(log["status"], "approved")
        self.assertEqual([h["status"] for h in log["history"]], ["approved"])
        return code

    def test_first_conditional_go_and_no_go_after_yes(self):
        folder = self.package()
        code = self.refused_after_yes(folder)
        self.must_not_write(folder, "begin", words=("NO-GO",))
        self.must_not_write(folder, "approve", "--code", code, words=("NO-GO",))
        self.must_not_write(folder, "handoff", "--code", code, "--evidence", "test", words=("NO-GO",))
        for _ in range(2):
            self.ok(self.audit(folder, "GO", code=code))
            self.assertNotIn("no_go_codes", self.log(folder))
            self.must_not_write(folder, "begin", words=("NO-GO after the user's yes",))
        self.ok(self.outbox("approve", folder, "--code", code))
        self.assertNotIn("no_go_at", self.log(folder)["approval"])
        self.ok(self.begin(folder))

    def test_clean_conditional_yes_remains_usable(self):
        folder = self.package()
        code = self.code(folder)
        self.ok(self.outbox("approve", folder, "--code", code))
        approval = self.log(folder)["approval"]
        self.must_not_write(folder, "begin", words=("no GO",))
        self.ok(self.audit(folder, "GO", code=code))
        self.assertEqual(approval, self.log(folder)["approval"])
        self.ok(self.begin(folder))

    def test_multiple_rejections_kept_separately(self):
        folder = self.package()
        path = folder / "message.md"
        a = path.read_bytes()
        code_a = self.refused_after_yes(folder)
        path.write_bytes(a + b"More information.\n")
        code_b = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=code_b))
        self.assertEqual(set(self.log(folder)["no_go_codes"]), {code_a, code_b})
        path.write_bytes(a)
        self.ok(self.audit(folder, "GO", code=code_a))
        self.assertEqual(self.log(folder)["no_go_codes"], [code_b])
        self.must_not_write(folder, "begin", words=("NO-GO after the user's yes",))
        path.write_bytes(a + b"More information.\n")
        self.must_not_write(folder, "handoff", "--code", code_b, "--evidence", "test", words=("NO-GO",))

    def test_other_code_does_not_revoke_yes_for_unchanged_draft(self):
        folder = self.package()
        path = folder / "message.md"
        a = path.read_bytes()
        code_a = self.code(folder)
        self.ok(self.outbox("approve", folder, "--code", code_a))
        path.write_bytes(a + b"Another draft.\n")
        self.ok(self.audit(folder, "NO-GO"))
        self.assertNotIn("no_go_at", self.log(folder)["approval"])
        path.write_bytes(a)
        self.must_not_write(folder, "begin", words=("no GO",))
        self.ok(self.audit(folder, "GO", code=code_a))
        self.ok(self.begin(folder))

    def test_old_finish_preserves_both_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            reason = compat.old_kit(Path(tmp))
            if reason:
                compat.skip_or_fail(self, reason)
            folder = self.package()
            code = self.refused_after_yes(folder)
            before = self.log(folder)
            self.ok(run(Path(tmp) / compat.FILES[0], "finish", folder, "--status", "failed",
                        "--evidence", "test: not sent", cwd=self.root))
            after = self.log(folder)
            self.assertEqual(after["status"], "failed")
            for key in ("audit", "approval", "no_go_codes"):
                self.assertEqual(after[key], before[key])
            self.must_not_write(folder, "handoff", "--code", code, "--evidence", "test", words=("NO-GO",))

    def test_handoff_after_new_go_explicitly_withdraws_approval(self):
        folder = self.package()
        code = self.refused_after_yes(folder)
        self.ok(self.audit(folder, "GO", code=code))
        self.ok(self.handoff(folder, "new consent to hand off", code))
        log = self.log(folder)
        self.assertNotIn("approval", log)
        self.assertTrue(log["history"][-1]["approval_withdrawn"])
        self.must_not_write(folder, "begin", words=("handed off",))

    def follow(self):
        original = self.package()
        self.sent(original)
        follow = self.package(base.FOLDER + "_followup2", repeat_reason="user requested another message")
        return original, follow

    def test_missing_original_message_blocks_all_writes_and_recovers(self):
        original, follow = self.follow()
        code = self.code(follow)
        self.approve(follow)
        letter = original / "message.md"
        saved = letter.read_bytes()
        letter.unlink()
        for command in [("check",), ("audit", "--code", code, "--verdict", "GO"),
                        ("approve", "--code", code), ("handoff", "--code", code, "--evidence", "test"),
                        ("begin",)]:
            with self.subTest(command=command[0]):
                result = self.must_not_write(follow, *command, words=(original.name, "message.md", "restore it"))
                self.assertNotIn("code: ", result.stdout)
        letter.write_bytes(saved)
        self.assertEqual(self.code(follow), code)
        self.ok(self.begin(follow))

    def test_original_attachment_is_a_directory(self):
        original, follow = self.follow()
        self.edit(original, lambda app: app.update(attachments=["Original.pdf"]))
        (original / "Original.pdf").mkdir()
        self.must_not_write(follow, "check", words=(original.name, "Original.pdf", "restore it"))

    def test_unavailable_extra_file(self):
        original, follow = self.follow()
        self.edit(original, lambda app: app.update(extra_attachments=["Project-01.pdf"]))
        self.must_not_write(follow, "check", words=(original.name, "Project-01.pdf", "restore it"))

    def test_original_message_is_a_symlink(self):
        original, follow = self.follow()
        path = original / "message.md"
        path.rename(original / "saved.md")
        try:
            path.symlink_to("saved.md")
        except OSError:
            self.skipTest("no symlink support")
        self.must_not_write(follow, "check", words=(original.name, "message.md", "restore it"))

    def test_external_followup_is_not_blocked(self):
        folder = self.package(base.FOLDER + "_followup", repeat_reason="original was external")
        self.ok(self.handoff(folder))
        self.assertEqual(self.status(folder), "handed-off")

    def compare_before_write(self, command):
        folder = self.package()
        code = self.code(folder)
        module = load(base.OUTBOX, "review_second_capture")
        capture = module.capture
        calls = []

        def change_after_first_read(path, app):
            result = capture(path, app)
            calls.append(result[0])
            if len(calls) == 1:
                (self.career / "candidate.md").write_text("Different profile\n", encoding="utf-8")
            return result

        args = ["outbox.py", command, str(folder), "--code", code]
        if command == "audit":
            args.extend(["--verdict", "GO"])
        with mock.patch.object(module, "capture", change_after_first_read), \
             mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            module.main()
        self.assertIn("changed during", str(error.exception))
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        self.assertFalse((folder / "send-log.json").exists())

    def test_audit_rechecks_sources_before_write(self):
        self.compare_before_write("audit")

    def test_approve_rechecks_sources_before_write(self):
        self.compare_before_write("approve")


class DamagedLog(base.OutboxCase):
    """A send log changed by hand: a no_go_at set to null, a GO whose time or offset is not what audit writes, an
    approval with a null offset or a date only. Before the fix each of them let begin record sending."""
    def assert_stopped(self, folder, log):
        path = folder / "send-log.json"
        base.write_json(path, log)
        before = path.read_bytes()
        self.refused(self.begin(folder))
        self.assertEqual(path.read_bytes(), before)

    def test_null_no_go_marker_cannot_reactivate_old_consent(self):
        folder = self.package()
        self.approve(folder)
        self.ok(self.audit(folder, "NO-GO"))
        self.ok(self.audit(folder, "GO"))
        self.refused(self.begin(folder), "NO-GO after the user's yes")
        log = self.log(folder)
        self.assertTrue(log["approval"]["no_go_at"])
        log["approval"]["no_go_at"] = None
        self.assert_stopped(folder, log)

    def test_invalid_time_in_current_go(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["audit"]["at"] = "invalid"
        self.assert_stopped(folder, log)

    def test_bad_offset_in_current_go(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["audit"]["utc_offset"] = "invalid"
        self.assert_stopped(folder, log)

    def test_explicit_null_offset_is_not_a_legacy_approval(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        log["approval"]["utc_offset"] = None
        self.assert_stopped(folder, log)

    def test_date_only_is_not_a_time_of_approval(self):
        folder = self.package()
        self.approve(folder)
        log = self.log(folder)
        # A date followed by "+00:00" can be parsed as midnight *without* an offset.
        log["approval"]["at"] = dt.date.today().isoformat()
        log["approval"]["utc_offset"] = "+00:00"
        self.assert_stopped(folder, log)


if __name__ == "__main__":
    unittest.main()
