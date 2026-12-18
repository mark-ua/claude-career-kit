"""A hand-off gives the user the materials and never a permission to send.

Since 2.16 `handed-off` is reached only through `outbox.py handoff <folder> --code <code shown>`, which checks the
package under the lock as approve does: a package changed after it was shown is refused, from every status. `finish
--status handed-off` is refused from every status and changes nothing. From `approved` the hand-off ends the yes to
send; from `sending` it waits until it is known that the final button was not pressed (`failed`).

Until 2.16 (found in the review of 2.15 by Codex and reproduced on v2.15.0): `finish --status handed-off` compared no
code, so a package approved, recorded as `failed` and changed afterwards was handed off with a text the user had never
seen. A run cut off between the user's yes to hand over a `prepared` package and the record leaves nothing that `begin`
accepts; one cut off before handing over an `approved` package keeps that yes, which the skill never uses in another
conversation.
"""
import unittest

import test_outbox as base
from test_outbox import read_json

EVERY_STATUS = ("prepared", "approved", "sending", "sent", "failed", "unconfirmed", "handed-off")


class HandOff(base.OutboxCase):
    def reach(self, status):
        """A package of its own brought to `status` the way the kit gets there; returns the folder."""
        folder = self.other(EVERY_STATUS.index(status))
        if status in ("approved", "sending", "sent", "failed", "unconfirmed"):
            self.approve(folder)
        if status in ("sending", "sent", "unconfirmed"):
            self.ok(self.begin(folder))
        if status in ("sent", "failed", "unconfirmed"):
            self.ok(self.finish(folder, status))
        if status == "handed-off":
            self.ok(self.handoff(folder))
        self.assertEqual(self.status(folder), status)
        return folder

    def snapshot(self, folder):
        path = folder / "send-log.json"
        return path.read_bytes() if path.exists() else None

    def test_a_hand_off_cut_off_before_it_is_recorded_cannot_be_sent(self):
        folder = self.package()                       # linkedin-message: a channel the kit sends through
        self.assertFalse((folder / "send-log.json").exists(), "the hand-off wrote nothing before handoff")
        self.refused(self.begin(folder), "the user's yes to this package is needed first")

    def test_a_hand_off_goes_straight_from_prepared_and_closes_the_package(self):
        folder = self.package()
        code = self.code(folder)
        self.assertIn(f"handed off: {code}", self.ok(self.handoff(folder, "the user sends it", code=code)).stdout)
        log = read_json(folder / "send-log.json")
        self.assertEqual(log["status"], "handed-off")
        self.assertNotIn("approval", log)
        self.assertEqual({k: log["history"][-1][k] for k in ("status", "evidence", "via", "code")},
                         {"status": "handed-off", "evidence": "the user sends it", "via": "handoff", "code": code})
        self.refused(self.begin(folder), "handed off")
        self.refused(self.outbox("approve", folder, "--code", code), "handed off")

    def test_finish_never_records_a_hand_off(self):
        """finish --status handed-off is refused from every status and leaves the send log as it was."""
        for status in sorted(EVERY_STATUS, key=lambda s: s == "sending"):   # one package in sending at a time
            with self.subTest(status=status):
                folder = self.reach(status)
                before = self.snapshot(folder)
                self.refused(self.finish(folder, "handed-off", "the user sends it"),
                             "a hand-off is recorded only by outbox.py handoff")
                self.assertEqual(self.snapshot(folder), before)

    def test_a_package_changed_after_it_was_shown_is_not_handed_off(self):
        """From prepared, approved and failed: the code shown before a change is refused and nothing is written."""
        for status in ("prepared", "approved", "failed"):
            with self.subTest(status=status):
                folder = self.reach(status)
                shown = self.code(folder)
                with (folder / "message.md").open("ab") as out:
                    out.write(b"\nA sentence the user never saw.\n")
                self.assertNotEqual(shown, self.code(folder))
                before = self.snapshot(folder)
                self.refused(self.handoff(folder, "training", code=shown), "code differs")
                self.assertEqual(self.snapshot(folder), before)
                self.assertEqual(self.status(folder), status)

    def test_the_case_found_in_2_15_needs_the_new_code(self):
        """Approved, failed, changed: neither finish nor the old code hands it off; the code of the package as it is
        now, after it was shown again, does."""
        folder = self.package()
        shown = self.code(folder)
        self.approve(folder)
        self.ok(self.finish(folder, "failed", "it will not go out"))
        with (folder / "message.md").open("ab") as out:
            out.write(b"\nA sentence the user never saw.\n")
        self.refused(self.finish(folder, "handed-off", "training"), "only by outbox.py handoff")
        self.refused(self.handoff(folder, "training", code=shown), "code differs")
        self.assertEqual([h["status"] for h in self.log(folder)["history"]], ["approved", "failed"])
        self.ok(self.handoff(folder, "shown again, the user takes it"))
        self.assertEqual([h["status"] for h in self.log(folder)["history"]], ["approved", "failed", "handed-off"])

    def test_a_hand_off_from_approved_ends_the_yes_to_send(self):
        folder = self.package()
        self.approve(folder)
        self.ok(self.handoff(folder, "login wall"))
        log = self.log(folder)
        self.assertNotIn("approval", log)
        self.assertIs(log["history"][-1].get("approval_withdrawn"), True)
        self.refused(self.begin(folder), "handed off")

    def test_a_package_in_sending_is_settled_first(self):
        """sending: the hand-off is refused until finish says what happened; failed can then be handed off."""
        folder = self.reach("sending")
        before = self.snapshot(folder)
        self.refused(self.handoff(folder, "login wall"), "status is sending",
                     "finish --status failed if it certainly was not")
        self.assertEqual(self.snapshot(folder), before)
        self.ok(self.finish(folder, "failed", "a login wall before the final button"))
        self.ok(self.handoff(folder, "login wall"))
        self.assertEqual(self.status(folder), "handed-off")

    def test_nothing_that_may_be_with_the_employer_is_handed_off(self):
        for status, word in (("sent", "never resend"), ("unconfirmed", "never resend"),
                             ("handed-off", "handed off - ask the user")):
            with self.subTest(status=status):
                folder = self.reach(status)
                before = self.snapshot(folder)
                self.refused(self.handoff(folder, code="0" * 12), word)   # refused before any code is compared
                self.assertEqual(self.snapshot(folder), before)

    def test_a_hand_off_needs_no_audit_but_never_follows_a_no_go(self):
        """Without a reviewer the package is handed off unaudited (the user is told); a NO-GO for the same code stops it
        until a later audit of that code says GO."""
        folder = self.package()
        code = self.code(folder)
        self.ok(self.audit(folder, "NO-GO", code=code))
        before = self.snapshot(folder)
        self.refused(self.handoff(folder, code=code), "the audit said NO-GO for this package")
        self.assertEqual(self.snapshot(folder), before)
        self.ok(self.audit(folder, "GO", code=code))
        self.ok(self.handoff(folder, code=code))

    def test_an_approve_would_have_left_a_send_permission(self):
        """Why a hand-off runs no approve: an approved and audited package of a send channel can begin."""
        folder = self.package()
        self.approve(folder)
        self.ok(self.begin(folder))


if __name__ == "__main__":
    unittest.main()
