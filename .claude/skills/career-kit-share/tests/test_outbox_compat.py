"""A send log written by this kit stays readable by the kit before it (2.15.0), in both directions of an update.

2.16 adds fields to schema 1 and no status: "audit" and "no_go_codes"; "package", "sources" and "no_go_at" in
"approval"; "via", "code" and "approval_withdrawn" in a hand-off's history entry. These tests run the real outbox.py
of 2.15.0, taken from the repository's history (commit 72571eb), on logs that 2.16 wrote:

- 2.15 lists them and records sent or failed, and the fields of 2.16 are still there afterwards;
- a package approved by 2.16 is refused by 2.15's begin (the code differs), so going back to 2.15 never sends a package
  whose sources 2.15 cannot compare. README asks for no package approved, sending or unconfirmed before going back.

They are skipped where the history is missing: a ZIP copy, a shallow clone, the kit's source folder. On a CI (the
variable CI is "true", as on GitHub, whose workflow fetches the whole history) a missing reference fails instead.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_outbox as base
from _kit import SKILLS, run
from test_outbox import read_json

RELEASE = "72571eb73de46711c894166738d295d9a9b481e2"   # v2.15.0
FILES = (".claude/skills/career-apply/scripts/outbox.py", ".claude/skills/career-resume-tailor/scripts/check_resume.py")


def old_kit(target):
    """outbox.py and check_resume.py of 2.15.0 under target/.claude/skills, or the reason they are missing."""
    try:
        top = subprocess.run(["git", "-C", str(SKILLS), "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=30)
    except OSError:
        return "git is not installed"
    if top.returncode:
        return "the kit is not a git clone"
    for name in FILES:
        shown = subprocess.run(["git", "-C", top.stdout.strip(), "show", f"{RELEASE}:{name}"], capture_output=True,
                               timeout=30)
        if shown.returncode:
            return f"commit {RELEASE[:7]} (v2.15.0) is not in this clone"
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(shown.stdout)
    return None


def skip_or_fail(case, reason):
    """Skip a test that needs 2.15.0 from the history; on a CI, where the history must be there, fail it."""
    if os.environ.get("CI", "").lower() == "true":
        case.fail(f"the reference 2.15.0 cannot be read on this CI: {reason}")
    case.skipTest(reason)


class OlderKit(base.OutboxCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old = Path(cls.tmp.name).resolve()
        cls.missing = old_kit(cls.old)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        if self.missing:
            skip_or_fail(self, self.missing)
        super().setUp()

    def old_outbox(self, *args):
        return run(self.old / FILES[0], *args, cwd=self.root)

    def test_2_15_lists_and_settles_a_hand_off_of_2_16(self):
        folder = self.package()
        self.ok(self.audit(folder, "GO"))
        self.ok(self.handoff(folder, "login wall"))
        listed = self.ok(self.old_outbox("list")).stdout
        self.assertIn(f"{folder.name} | handed-off |", listed)
        self.ok(self.old_outbox("finish", folder, "--status", "sent", "--evidence", "user reported"))
        log = self.log(folder)
        self.assertEqual(log["status"], "sent")
        self.assertEqual(log["history"][-2]["via"], "handoff")
        self.assertEqual(log["audit"]["verdict"], "GO")
        self.assertIn(f"{folder.name} | sent |", self.ok(self.outbox("list")).stdout)

    def test_2_15_records_failed_on_an_approved_package_of_2_16_and_keeps_its_fields(self):
        folder = self.package()
        self.approve(folder)
        self.ok(self.old_outbox("finish", folder, "--status", "failed", "--evidence", "it will not go out"))
        log = self.log(folder)
        self.assertEqual(log["status"], "failed")
        self.assertEqual(sorted(log["approval"]), ["at", "code", "package", "sources", "utc_offset"])
        self.ok(self.handoff(folder, "shown again"))       # 2.16 goes on from what 2.15 wrote
        self.assertEqual(self.status(folder), "handed-off")

    def test_2_15_never_sends_a_package_approved_by_2_16(self):
        folder = self.package()
        self.approve(folder)
        before = (folder / "send-log.json").read_bytes()
        self.refused(self.old_outbox("begin", folder), "the package changed after the user's yes")
        self.assertEqual((folder / "send-log.json").read_bytes(), before)

    def test_2_16_never_sends_a_package_approved_by_2_15(self):
        folder = self.package()
        shown = self.ok(self.old_outbox("check", folder)).stdout
        old_code = re.search(r"^code: ([0-9a-f]{12})$", shown, re.M).group(1)
        self.ok(self.old_outbox("approve", folder, "--code", old_code))
        self.refused(self.begin(folder), "the package changed after the user's yes - show it again and ask again")
        self.assertEqual(read_json(folder / "send-log.json")["status"], "approved")


if __name__ == "__main__":
    unittest.main()
