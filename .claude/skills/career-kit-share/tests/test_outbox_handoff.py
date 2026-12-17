"""A hand-off gives the user the materials and never a permission to send. career-apply runs
no `approve` for it, so a run cut off between the user's yes to hand it over and `finish`
leaves a package that `begin` still refuses - also when its channel is one the kit can send
through (a package another agent prepared). Found in Codex's review of 2.15 Preview: with an
`approve` in the hand-off, the interrupted package stayed approved for its send channel."""
import unittest

import test_outbox as base
from test_outbox import read_json


class HandOff(base.OutboxCase):
    def test_a_hand_off_cut_off_before_finish_cannot_be_sent(self):
        folder = self.package()                       # linkedin-message: a channel the kit sends through
        self.assertFalse((folder / "send-log.json").exists(), "the hand-off wrote nothing before finish")
        result = self.outbox("begin", folder)         # what a later run could try
        self.refused(result, "the user's yes to this package is needed first")

    def test_a_hand_off_goes_straight_from_prepared_and_closes_the_package(self):
        folder = self.package()
        self.ok(self.outbox("finish", folder, "--status", "handed-off", "--evidence", "the user sends it"))
        self.assertEqual(read_json(folder / "send-log.json")["status"], "handed-off")
        self.assertNotIn("approval", read_json(folder / "send-log.json"))
        self.refused(self.outbox("begin", folder), "handed off")
        self.refused(self.outbox("approve", folder, "--code", self.code(folder)), "handed off")

    def test_an_approve_would_have_left_a_send_permission(self):
        """Why the hand-off runs no approve: an approved package of a send channel can begin."""
        folder = self.package()
        self.approve(folder)
        self.ok(self.outbox("begin", folder))


if __name__ == "__main__":
    unittest.main()
