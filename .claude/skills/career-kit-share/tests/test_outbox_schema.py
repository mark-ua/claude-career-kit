"""A send log written by a later kit (a "schema" this version does not know) is refused and
left as it is: by outbox.py, by tracker.py and by history.py. Going back to an older kit
must never let it send or rewrite a package that a newer kit already handled."""
import unittest

import test_outbox as base
from _kit import child_env, run, script
from test_outbox import read_json, write_json

TRACKER = script("career-apply", "tracker.py")
HISTORY = script("career-apply", "history.py")


class NewerSchema(base.OutboxCase):
    def newer(self, folder, schema=2, status="approved"):
        log = {"schema": schema, "status": status, "history": [{"at": "2026-12-20T10:00:00", "status": status}]}
        write_json(folder / "send-log.json", log)
        return (folder / "send-log.json").read_bytes()

    def test_outbox_refuses_and_changes_nothing(self):
        folder = self.package()
        before = self.newer(folder)
        for args in (("begin", folder), ("approve", folder, "--code", "0123456789ab"),
                     ("finish", folder, "--status", "failed", "--evidence", "test")):
            with self.subTest(command=args[0]):
                result = self.outbox(*args)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("written by a newer version of the kit", result.stdout + result.stderr)
                self.assertEqual((folder / "send-log.json").read_bytes(), before)

    def test_list_shows_the_package_as_broken(self):
        folder = self.package()
        self.newer(folder)
        result = self.outbox("list")
        self.assertIn("BROKEN", result.stdout)
        self.assertIn("newer version of the kit", result.stdout)

    def test_tracker_and_history_report_it_and_leave_it(self):
        folder = self.package()
        before = self.newer(folder, status="sent")
        result = run(TRACKER, "sync", cwd=self.root, env=child_env())
        self.assertIn("newer version of the kit", result.stdout + result.stderr)
        self.assertEqual((folder / "send-log.json").read_bytes(), before)
        result = run(HISTORY, "list", cwd=self.root, env=child_env())
        self.assertIn("attention:", result.stdout)
        self.assertIn("newer version of the kit", result.stdout)
        self.assertEqual((folder / "send-log.json").read_bytes(), before)

    def test_a_log_without_a_schema_or_with_schema_1_works_as_before(self):
        folder = self.package()
        write_json(folder / "send-log.json", {"schema": 1, "status": "prepared", "history": []})
        self.assertEqual(self.outbox("list").returncode, 0)
        self.approve(folder)
        self.assertEqual(read_json(folder / "send-log.json")["status"], "approved")

    def test_any_other_schema_is_refused(self):
        """Only 1 (or no "schema" at all) is this version's format: 0, a negative number, a string,
        a float, true or null are refused as well, and the log is left as it is."""
        folder = self.package()
        for schema in (0, -1, "1", "2", 1.0, 1.5, True, None):
            with self.subTest(schema=schema):
                write_json(folder / "send-log.json", {"schema": schema, "status": "approved", "history": []})
                before = (folder / "send-log.json").read_bytes()
                result = self.outbox("begin", folder)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("unknown schema", result.stdout + result.stderr)
                self.assertEqual((folder / "send-log.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
