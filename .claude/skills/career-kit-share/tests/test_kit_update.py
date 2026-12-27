"""kit_update.py: the daily question for a new version and the installation after the user's yes.

No test uses the network: the official repository is a small made-up one in a temporary folder, and GitHub's answer is
a function of the test. Each test works on its own copy of a clone with a made-up career/.
"""
import contextlib
import datetime as dt
import errno
import http.client
import io
import json
import os
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_outbox
from _kit import SKILLS, child_env, load, script

U = load(script("career-kit-share", "kit_update.py"), "kit_update_under_test")
NOTES = "## Changed\n\n- The kit now does one more thing."
CHANGED = "The lock file for applications was changed, or could not be checked, during the last look."
BORN = hasattr(os.stat_result, "st_birthtime")        # the system tells when a file was made: macOS, not Linux


def git(folder, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    done = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c",
                           "core.autocrlf=false", "-c", "protocol.file.allow=always", "-c",
                           "init.defaultRefFormat=files", *args], cwd=folder, env=env,
                          check=True, capture_output=True, text=True, encoding="utf-8")
    return done.stdout.strip()


def write(folder, name, text):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def link(test, path, target):
    """A symbolic link, or a skipped test where the system lets a program make none (Windows)."""
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        test.skipTest("no symbolic links here")


def with_id(info, ino, born=None):
    """What the system says of a file, with another ID, and with another creation time if one is given."""
    return os.stat_result((info.st_mode, ino) + tuple(info)[2:10],
                          {"st_birthtime": born or info.st_birthtime} if BORN else {})


@contextlib.contextmanager
def in_time(seconds=60):
    """Fail and do not wait for ever (POSIX): a pipe that is opened the plain way waits for its other end. Long
    enough for a slow machine: the time only passes when the command does wait."""
    class Late(BaseException):                        # no Exception: the script turns those into an answer
        pass

    def late(*_):
        raise Late("something at the lock file's place held the command up")
    before = signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def publish(repo, number, tag=True):
    """Commit a small whole kit of that version, and tag it."""
    skills = ["career-kit-share", "career-demo"]
    write(repo, U.MANIFEST, json.dumps({"name": "career-kit", "version": number, "skills": skills,
                                        "entry_points": ".agents/skills", "root_files": {"README.md": "x"}}))
    for name in ("AGENTS.md", "CLAUDE.md", "README.md", ".claude/settings.json"):
        write(repo, name, f"version {number}\n")
    for skill in skills:
        for base in (".claude", ".agents"):
            write(repo, f"{base}/skills/{skill}/SKILL.md", f"{skill} {number}\n")
    write(repo, ".gitignore", "career/*\n!career/.gitkeep\n*.local\n")
    write(repo, ".gitattributes", "* text=auto eol=lf\n")     # as in the kit: also with core.autocrlf (Git for Windows)
    write(repo, "career/.gitkeep", "")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", number)
    if tag:
        git(repo, "tag", f"v{number}")


class UpdateCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name).resolve()
        repo = cls.template / "official"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        publish(repo, "2.9.9")
        git(cls.template, "clone", "-q", "--no-local", str(repo), "kit")
        write(repo, "new.txt", "a new file\n")
        publish(repo, "2.10.0")

    def setUp(self):
        U.LOADED.clear()                              # outbox.py as the test before this one loaded it, and perhaps
        tmp = tempfile.TemporaryDirectory()           # changed it, is not this test's: only main() empties this
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.repo, self.kit = base / "official", base / "my kit"
        shutil.copytree(self.template / "official", self.repo)
        shutil.copytree(self.template / "kit", self.kit)
        address = self.repo.as_posix()
        git(self.kit, "remote", "set-url", "origin", address)
        self.private = write(self.kit, "career/candidate.md", "made-up private text\n")
        self.published = {"id": 7, "tag": "v2.10.0", "notes": NOTES}
        self.github = mock.Mock(side_effect=lambda tag=None: dict(self.published))
        env = {k: v for k, v in os.environ.items() if not k.startswith("CODEX_")}   # Codex may run these tests
        for patch in (mock.patch.object(U, "HTTPS", address), mock.patch.object(U, "ORIGINS", {address}),
                      mock.patch.object(U, "release", self.github), mock.patch.dict(os.environ, env, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.old = git(self.kit, "rev-parse", "HEAD")

    def tearDown(self):
        self.assertEqual(self.private.read_bytes(), b"made-up private text\n", "career/ is never changed")

    def run_kit(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = U.main(["--project", str(self.kit), *args])
        self.assertEqual(result, code, out.getvalue())
        return json.loads(out.getvalue())

    def offer(self, can_install=None):
        answer = self.run_kit("--check")
        self.assertEqual(answer["state"], "available", answer)
        if can_install is not None:
            self.assertEqual(answer["can_install"], can_install, answer.get("why_not"))
        return answer

    def install(self, answer, code=0):
        return self.run_kit("--install", answer["version"], "--offer", answer["offer"], code=code)

    def refused(self, answer, word):
        result = self.install(answer, code=1)
        self.assertEqual(result["state"], "refused")
        self.assertIn(word, result["reason"])
        self.assertEqual(git(self.kit, "rev-parse", "HEAD"), self.old, "nothing was installed")
        self.assertFalse(git(self.kit, "for-each-ref", "refs/kit-update/"))
        return result

    def state(self, **change):
        path = self.kit / "career" / ".kit-update.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if change:
            path.write_text(json.dumps({**data, **change}), encoding="utf-8")
        return data

    def ago(self, **delta):
        when = dt.datetime.now(dt.timezone.utc) - dt.timedelta(**delta)
        self.state(last_request=when.isoformat(timespec="seconds"))

    def application(self, status, name="2026-01-10_northwind_designer", history=()):
        return write(self.kit, f"career/applications/{name}/send-log.json",
                     json.dumps({"status": status, "history": list(history)}))

    def nothing_written(self, *args):
        """The command asked no network and left no state file."""
        self.assertEqual(self.run_kit(*args)["state"], "quiet")
        self.github.assert_not_called()
        self.assertFalse((self.kit / "career" / ".kit-update.json").exists())


class Check(UpdateCase):
    def test_a_new_version_is_shown_whole_and_nothing_is_changed(self):
        answer = self.offer()
        self.assertEqual((answer["installed"], answer["version"], answer["notes"], answer["can_install"]),
                         ("v2.9.9", "v2.10.0", NOTES, True))
        self.assertEqual(answer["commit"], git(self.repo, "rev-parse", "v2.10.0"))
        self.assertTrue(answer["page"].endswith("/releases/tag/v2.10.0"))
        self.assertIn("ask: install v2.10.0 now? Only after a yes to this question in this chat run kit_update.py "
                      f"--install v2.10.0 --offer {answer['offer']}; allow it five minutes. End your message with the "
                      "question and wait for the answer: their task comes after it. Not now: go on with their task. Only "
                      "if they ask to skip this version: run kit_update.py --skip v2.10.0.", answer["do"])
        self.assertEqual(git(self.kit, "rev-parse", "HEAD"), self.old)
        self.assertEqual(git(self.kit, "tag"), "v2.9.9", "the user's tags stay as they are")
        self.assertFalse(git(self.kit, "status", "--porcelain"), "the state file is ignored by git")

    def test_github_is_asked_once_in_24_hours_whichever_agent_runs_it(self):
        self.offer()
        self.ago(hours=23, minutes=59)
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.github.call_count, 1)
        self.ago(hours=24)
        self.offer()
        self.ago(hours=-3)                            # the clock was set back since
        self.offer()

    def test_a_failed_request_is_not_repeated_all_day(self):
        self.github.side_effect = urllib.error.URLError("offline")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.github.call_count, 1)
        self.assertEqual(self.run_kit("--check", "--now")["state"], "unknown")

    def test_the_user_can_ask_at_any_time(self):
        self.offer()
        self.assertEqual(self.run_kit("--check", "--now")["state"], "available")
        self.published["tag"] = "v2.9.9"
        self.assertEqual(self.run_kit("--check", "--now")["state"], "current")

    def test_the_latest_or_a_later_version_is_quiet(self):
        for tag in ("v2.9.9", "v2.9.1", "v1.20.0"):
            with self.subTest(tag=tag):
                self.ago(days=2)
                self.published["tag"] = tag
                self.assertEqual(self.run_kit("--check")["state"], "quiet")

    def test_later_skip_and_the_switch(self):
        self.run_kit("--later")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.run_kit("--disable")
        self.ago(days=3)
        self.assertEqual(self.run_kit("--check")["reason"], "switched off")
        self.github.assert_not_called()
        self.run_kit("--enable")
        self.offer()
        self.run_kit("--skip", "v2.10.0")
        self.ago(days=3)
        self.assertEqual(self.run_kit("--check")["reason"], "the user skipped this version")
        publish(self.repo, "2.11.0")
        self.ago(days=3)
        self.published.update(id=8, tag="v2.11.0")
        self.assertEqual(self.offer()["version"], "v2.11.0", "a newer version is offered again")

    def test_a_copy_that_is_no_clone_never_asks_the_network(self):
        """An unpacked ZIP and the kit's source have no .git; a fork has another origin."""
        git(self.kit, "remote", "set-url", "origin", "https://example.invalid/fork.git")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        shutil.rmtree(self.kit / ".git", onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.run_kit("--check", "--now")["state"], "manual")
        self.github.assert_not_called()
        self.assertFalse((self.kit / "career" / ".kit-update.json").exists())

    def test_a_copy_that_is_no_clone_and_cannot_be_read_is_told_as_that(self):
        git(self.kit, "remote", "set-url", "origin", "https://example.invalid/fork.git")
        (self.kit / U.MANIFEST).write_text('{"name": "career-kit", "version": "two"}', encoding="utf-8")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        reason = self.run_kit("--check", "--now", code=1)["reason"]
        self.assertIn("kit.json cannot be read", reason)
        self.assertIn("the kit you downloaded", reason)
        self.assertNotIn("git status", reason, "a copy from a ZIP has no git to ask")
        self.github.assert_not_called()

    def test_a_release_whose_commit_github_does_not_give_is_not_told(self):
        """The release is known and the commit of its tag is not: nothing is offered, the day's request is
        spent on it, and a question from the user asks again."""
        with mock.patch.object(U, "commit_of", side_effect=U.Stop("GitHub did not answer.")):
            self.assertEqual(self.run_kit("--check")["state"], "quiet")
            self.assertEqual(self.run_kit("--check", "--now")["state"], "unknown")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.github.call_count, 2, "not asked again that day")
        self.assertEqual(self.run_kit("--check", "--now")["state"], "available")

    def test_codex_without_network_asks_for_permission_first(self):
        """The sandbox would fail the request and use up the day: nothing is asked and no time is kept."""
        with mock.patch.dict(os.environ, {"CODEX_SANDBOX_NETWORK_DISABLED": "1"}):
            told = self.run_kit("--check")
            self.assertEqual((told["state"], told["reason"]), ("needs-permission", "Commands have no network here."))
            self.assertIn("That permission is no yes to an installation. If it is declined, or the answer is the same "
                          "there, tell the user the reason, run kit_update.py --later and go on", told["do"])
            self.assertEqual(self.run_kit("--install", "v2.10.0", "--offer", "x"), told)
            self.assertEqual(self.state(), {})
            self.run_kit("--later")                   # the user declined
            self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.github.assert_not_called()

    def test_what_stands_in_the_way_is_told_with_the_notice(self):
        self.application("approved")
        answer = self.offer(can_install=False)
        self.assertIn("approved, sending or unconfirmed", answer["why_not"])
        self.assertIn("outbox.py list shows it", answer["why_not"])
        self.assertNotIn("dot", answer["why_not"])
        self.assertNotIn("--install", answer["do"])
        self.application("sent")
        write(self.kit, "AGENTS.md", "my own rules\n")
        self.assertIn("were changed", self.run_kit("--check", "--now")["why_not"])

    def test_notes_that_cannot_be_shown_whole_are_not_installed(self):
        for notes, word in (("", "no notes"), ("x" * (U.NOTES_LIMIT + 1), "too long")):
            with self.subTest(word=word):
                self.published["notes"] = notes
                answer = self.run_kit("--check", "--now")
                self.assertEqual((answer["can_install"], answer["notes"]), (False, ""))
                self.assertIn(word, answer["why_not"])
        self.published["notes"] = "\n" * 5 + "x" * (U.NOTES_LIMIT - 5)
        self.assertLess(len(json.dumps(self.run_kit("--check", "--now"))), 15_000, "a longer output is cut by some tools")

    def test_a_new_major_version_is_only_told(self):
        publish(self.repo, "3.0.0")
        self.published["tag"] = "v3.0.0"
        answer = self.offer(can_install=False)
        self.assertIn("major", answer["why_not"])
        self.refused(answer, "major")

    def test_a_damaged_state_file_asks_nothing_until_enable(self):
        for text in ("{", "[]", '{"enabled": "no"}', '{"enabled": 1}', "[" * 200_000):   # the last: nested too deep
            with self.subTest(text=text[:20]):
                write(self.kit, "career/.kit-update.json", text)
                self.assertEqual(self.run_kit("--check")["state"], "quiet")
                self.assertIn("damaged", self.run_kit("--later", code=1)["reason"])
        self.github.assert_not_called()
        self.run_kit("--enable")
        self.offer()

    def test_a_folder_that_cannot_be_checked_still_tells_of_the_version(self):
        """The day's request is used up by then: without the notice the user would hear nothing until tomorrow."""
        write(self.kit, "career/applications", "a file where a folder should be")
        self.assertIn("cannot be checked", self.offer(can_install=False)["why_not"])
        for failure in (subprocess.TimeoutExpired("git", 8), RuntimeError("anything else")):
            with mock.patch.object(U, "checkout", side_effect=failure):
                shown = self.run_kit("--check", "--now")
            self.assertEqual((shown["state"], shown["can_install"], shown["offer"]), ("available", False, ""))
            self.assertEqual("RuntimeError" in shown["why_not"], isinstance(failure, RuntimeError), "its class, no more")
            self.assertNotIn("anything else", shown["why_not"])

    def test_a_kit_that_cannot_be_read_is_not_githubs_fault(self):
        """It is told as that, and the day's request is not spent on it."""
        manifest = self.kit / U.MANIFEST
        good = manifest.read_bytes()
        for text in ("{", '{"name": "career-kit", "version": "two"}', "[" * 200_000):
            with self.subTest(text=text[:20]):
                manifest.write_text(text, encoding="utf-8")
                self.assertEqual(self.run_kit("--check")["state"], "quiet")
                reason = self.run_kit("--check", "--now", code=1)["reason"]
                self.assertEqual(reason,
                                 "The kit's own kit.json cannot be read. Look at the kit folder with git status.")
        self.github.assert_not_called()
        self.assertEqual(self.state(), {})
        manifest.write_bytes(good)
        self.offer()

    def test_an_error_nobody_foresaw_is_still_one_answer(self):
        """Never a traceback in the agent's hands: the daily check is quiet, a question gets a reason."""
        with mock.patch.object(U, "read_state", side_effect=RuntimeError("anything")):
            self.assertEqual(self.run_kit("--check")["state"], "quiet")
            asked = self.run_kit("--check", "--now", code=1)
            self.assertEqual(asked["state"], "refused")
            self.assertIn("RuntimeError", asked["reason"])
            self.assertNotIn("anything", asked["reason"])
            self.assertEqual(self.run_kit("--later", code=1)["state"], "refused")
        with mock.patch.object(Path, "expanduser", side_effect=RuntimeError("no home folder")):
            self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.github.side_effect = KeyError("anything")
        self.assertEqual(self.run_kit("--check", "--now")["state"], "unknown")
        self.github.assert_called_once()

    def test_the_word_worktree_in_the_path_is_no_second_worktree(self):
        moved = self.kit.with_name("my worktree copy")
        self.kit.rename(moved)
        self.kit, self.private = moved, moved / "career/candidate.md"
        self.offer(can_install=True)


class State(UpdateCase):
    """career/.kit-update.json and .kit-update.lock: what is written, where, and by whom."""

    def holder(self, then):
        """Another process that takes the lock, says so and goes on with `then`."""
        code = ("import sys, os\nfrom pathlib import Path\nfrom test_kit_update import U\n"
                f"held = U.lock(Path(sys.argv[1]))\nheld.__enter__()\nprint('held', flush=True)\n{then}")
        child = subprocess.Popen([sys.executable, "-B", "-c", code, str(self.kit)], cwd=Path(__file__).parent,
                                 env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.communicate)
        self.assertEqual(child.stdout.readline().strip(), "held")
        return child

    def test_one_command_at_a_time_however_long_it_takes(self):
        child = self.holder("sys.stdin.read()")
        os.utime(self.kit / "career" / ".kit-update.lock", (0, 0))   # the file's age says nothing about its owner
        self.nothing_written("--check")
        self.assertIn("is running", self.run_kit("--check", "--now", code=1)["reason"])
        child.communicate()
        self.offer()

    @unittest.skipUnless(os.name == "posix", "flock is asked only there")
    def test_a_disk_without_file_locks_is_told_as_that(self):
        """An NFS share that is mounted without them, for example. Nobody has to look for another command there."""
        import fcntl
        for number, word in ((errno.EAGAIN, "is running"), (errno.EACCES, "is running"),
                             (errno.ENOTSUP, "gives no file lock"), (errno.ENOLCK, "gives no file lock")):
            with self.subTest(number=number), mock.patch.object(fcntl, "flock", side_effect=OSError(number, "no lock")):
                self.assertIn(word, self.run_kit("--check", "--now", code=1)["reason"])
                self.nothing_written("--check")

    def test_a_command_that_was_killed_is_in_nobodys_way(self):
        self.holder("os._exit(9)").wait()
        self.offer()

    def test_a_check_in_another_chat_cannot_replace_the_offer_meanwhile(self):
        answer = self.offer()
        with U.lock(self.kit):
            self.assertEqual(self.run_kit("--check", "--now", code=1)["state"], "refused")
        self.assertEqual(self.state()["offer"]["code"], answer["offer"])

    def test_nothing_is_written_through_a_link(self):
        career, outside = self.kit / "career", self.kit.parent / "elsewhere"
        other = write(self.kit.parent, "other.json", '{"enabled": true}')
        link(self, career / ".kit-update.json", other)
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertTrue((career / ".kit-update.json").is_symlink())
        (career / ".kit-update.json").unlink()
        career.rename(outside)
        link(self, career, outside)
        self.nothing_written("--check")
        self.assertIn("link", self.run_kit("--check", "--now", code=1)["reason"])
        self.assertFalse((outside / ".kit-update.lock").exists())
        self.assertEqual(other.read_bytes(), b'{"enabled": true}')

    def test_nothing_is_written_where_git_would_see_it(self):
        write(self.kit, ".gitignore", "*.local\n")
        self.nothing_written("--check")
        git(self.kit, "checkout", "-q", ".gitignore")
        mine = write(self.kit, "career/.kit-update.json", "{}\n")
        git(self.kit, "add", "-f", "career/.kit-update.json")
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(mine.read_bytes(), b"{}\n")
        self.github.assert_not_called()

    def test_the_state_file_is_looked_at_again_before_every_write(self):
        """It became a link while GitHub was asked: the link and what it leads to stay, and the user still
        hears of the version today - without a code, because the offer was not kept."""
        state = self.kit / "career" / ".kit-update.json"
        other = write(self.kit.parent, "another.json", '{"enabled": false}')
        link(self, self.kit.parent / "a link", other)     # a skip from meanwhile() would be taken for GitHub's answer

        def meanwhile(tag=None):
            state.unlink()
            link(self, state, other)
            return dict(self.published)
        self.github.side_effect = meanwhile
        answer = self.offer(can_install=False)
        self.assertEqual((answer["offer"], answer["version"]), ("", "v2.10.0"))
        self.assertIn("could not be saved", answer["why_not"])
        self.assertNotIn("--install", answer["do"])
        self.assertTrue(state.is_symlink())
        self.assertEqual(other.read_text(encoding="utf-8"), '{"enabled": false}')

    def test_a_state_file_that_is_open_elsewhere_for_a_moment_costs_nothing(self):
        """Windows: a virus scanner looks into the file right after it was written."""
        replace, sleep, failed, waited = os.replace, time.sleep, [], []

        def busy(source, target):
            if len(failed) < 5 and Path(target).name == ".kit-update.json":
                failed.append(target)
                raise PermissionError("open elsewhere")
            return replace(source, target)

        def pause(seconds):                           # subprocess waits with it too, for less
            waited.append(seconds) if seconds == 0.3 else sleep(seconds)
        with mock.patch.object(U.os, "replace", busy), mock.patch.object(U.time, "sleep", pause):
            self.offer(can_install=True)
        self.assertEqual((len(failed), len(waited)), (5, 5))
        self.assertEqual(self.state()["offer"]["tag"], "v2.10.0")

    def test_the_note_of_an_installation_is_on_the_disk_before_git_changes_a_file(self):
        """A power cut right after the first file would take a note that is only in the system's memory. A disk that
        does not know the call is no reason to stop."""
        answer, sync, run, seen = self.offer(can_install=True), os.fsync, U.git, []
        career = self.kit / "career"

        def synced(descriptor):
            seen.extend("note" for path in career.glob(".kit-update.json.*")
                        if os.path.samestat(path.stat(), os.fstat(descriptor)) and b"began" in path.read_bytes())
            return sync(descriptor)

        def asked(root, *args, **kw):
            seen.extend(["merge"] if args[0] == "merge" else [])
            return run(root, *args, **kw)
        with mock.patch.object(U.os, "fsync", synced), mock.patch.object(U, "git", asked):
            self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual(seen, ["note", "merge"])
        with mock.patch.object(U.os, "fsync", side_effect=OSError(errno.EINVAL, "no such call here")):
            self.assertEqual(self.run_kit("--check", "--now")["state"], "current")

    def test_a_disk_that_says_only_at_the_sync_that_it_is_full_keeps_the_old_state(self):
        """A network disk may say it once, and not again when the file is closed: the new file is empty then."""
        self.run_kit("--skip", "v2.10.0")
        career, before = self.kit / "career", self.state()
        for code in (errno.ENOSPC, errno.EIO, getattr(errno, "EDQUOT", errno.ENOSPC)):
            with self.subTest(code=code), mock.patch.object(U.os, "fsync", side_effect=OSError(code, "no room")):
                self.assertEqual(self.run_kit("--disable", code=1)["state"], "refused")
                self.assertEqual(self.state(), before)
                self.assertEqual([path.name for path in career.glob(".kit-update.json.*")], [])

    def test_a_version_is_told_today_even_when_only_the_offer_cannot_be_saved(self):
        """The day's request is spent by then: silence would hide the version until tomorrow."""
        state, replace = self.kit / "career" / ".kit-update.json", os.replace

        def second_write_fails(source, target):
            if Path(target) == state and "offer" in json.loads(Path(source).read_text(encoding="utf-8")):
                raise PermissionError("open elsewhere")
            return replace(source, target)
        with mock.patch.object(U.os, "replace", second_write_fails):
            answer = self.offer(can_install=False)
        self.assertEqual(answer["offer"], "")
        self.assertIn("could not be saved", answer["why_not"])
        self.assertNotIn("offer", self.state())
        self.assertFalse(list((self.kit / "career").glob("*.tmp")))
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(self.github.call_count, 1)

    def test_an_offer_that_is_in_place_is_not_told_as_lost(self):
        """Nothing of the temporary name is touched once the state file is in place. A failure there made the
        answer say "not saved" of an offer that --install then took."""
        unlink = Path.unlink

        def nothing_there(this, *args, **kw):
            if this.name.startswith(".kit-update.json.") and not this.exists():
                raise PermissionError("nothing to remove")
            return unlink(this, *args, **kw)
        with mock.patch.object(Path, "unlink", nothing_there):
            answer = self.offer(can_install=True)
        self.assertEqual(self.state()["offer"]["code"], answer["offer"])

    def test_half_a_character_in_the_state_file_stops_nothing(self):
        """A damaged file may hold half of a character that JSON reads and UTF-8 cannot write. It is written
        back as the escape it was: the check goes on asking, and an installation says what it did."""
        self.run_kit("--later")
        self.state(extra=chr(0xD800), last_request="2020-01-01T00:00:00+00:00")
        answer = self.offer(can_install=True)
        self.state(extra=chr(0xD800))
        self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual(self.state()["extra"], chr(0xD800))
        self.assertNotIn("offer", self.state())

    def test_files_of_another_stay(self):
        lock = write(self.kit, "career/.kit-update.lock", "not the kit's")
        os.utime(lock, (0, 0))
        self.nothing_written("--check")
        self.assertEqual(lock.read_bytes(), b"not the kit's")
        lock.unlink()
        pending = write(self.kit, f"career/.kit-update.json.{os.getpid()}.tmp", "pending")
        self.offer()
        self.assertEqual(pending.read_bytes(), b"pending")
        self.assertEqual(sorted(p.name for p in (self.kit / "career").glob(".kit-update*")),
                         [".kit-update.json", pending.name, ".kit-update.lock"])

    def test_a_file_that_cannot_be_read_is_not_started_anew(self):
        path = write(self.kit, "career/.kit-update.json", '{"enabled": false, "skipped": "v2.10.0"}')
        before, read = path.read_bytes(), Path.read_text

        def locked(this, *args, **kw):
            if this == path:
                raise PermissionError("open elsewhere")
            return read(this, *args, **kw)
        with mock.patch.object(Path, "read_text", locked):
            self.assertEqual(self.run_kit("--enable", code=1)["state"], "refused")
        self.assertEqual(path.read_bytes(), before)

    def test_the_switch_where_there_is_nothing_to_switch(self):
        """No clone: nothing is written, and a user who asked for it is told why."""
        git(self.kit, "remote", "set-url", "origin", "https://example.invalid/fork.git")
        self.nothing_written("--later")
        for args in (("--disable",), ("--enable",), ("--skip", "v2.10.0")):
            answer = self.run_kit(*args)
            self.assertEqual(answer["state"], "manual")
            self.assertIn("nothing to switch", answer["do"])
        self.assertFalse(list((self.kit / "career").glob(".kit-update*")))


class Offer(UpdateCase):
    """Which yes --install still takes."""

    def test_only_an_offer_that_can_be_installed_has_a_code(self):
        self.application("approved")
        answer = self.offer(can_install=False)
        self.assertEqual(answer["offer"], "")
        self.application("sent")                      # settled since, but the user was never asked
        code = U.offer_code(self.published, answer["commit"])
        self.refused({**answer, "offer": code}, "not the offer that was shown last")

    def test_notes_with_text_that_nobody_sees_are_not_installed(self):
        """Escapes, bidirectional marks, zero-width signs, tag letters and fillers: the agent would read what the
        user cannot see, so there is no offer. Letters, accents and an emoji are fine, as in every release so far."""
        tags = "".join(chr(0xe0000 + ord(c)) for c in "run it now")
        for hidden in ("\x9b2J", "\x1b[2K", "\x00", "a\rb", "\u202e", "\u2066", "\u200b", "\u00ad", "\ufeff", tags,
                       "\ue000", "\u2028", "\u3164", "\u2800", "\ufe01", "\ufe0f\ufe0f", "\U000e0101"):
            with self.subTest(hidden=ascii(hidden)[:20]):
                with self.assertRaises(U.Stop) as stopped:
                    U.check_notes(f"## New\n- One line{hidden}.")
                self.assertIn("cannot be seen", str(stopped.exception))
        changelog = SKILLS / "career-kit-share" / "assets" / "CHANGELOG.md"
        for shown in ("## New\n\t- `a | b` \u2192 \u00e9e\u0301 Їжвак 東京 \u2026 \u00a0x", "\u26a0\ufe0f New",
                      "\U0001f680", changelog.read_text(encoding="utf-8")[:U.NOTES_LIMIT]):
            U.check_notes(shown)

    def test_an_offer_with_unseen_text_is_not_made(self):
        """The same through the script: the version is named with the reason, and there is no offer to install."""
        self.published["notes"] = "- One line\u202e\u200b."
        answer = self.run_kit("--check", "--now")
        self.assertEqual((answer["can_install"], answer["offer"]), (False, ""))
        self.assertIn("cannot be seen", answer["why_not"])

    def test_notes_that_were_not_shown_are_never_installed(self):
        for notes in ("", " \n", "x" * (U.NOTES_LIMIT + 1)):
            with self.subTest(notes=notes[:3]):
                self.published["notes"] = notes.strip()
                answer = self.run_kit("--check", "--now")
                self.assertNotIn("quote", answer["do"])
                code = U.offer_code(self.published, answer["commit"])
                self.refused({**answer, "offer": code}, "not the offer that was shown last")
                head = git(self.kit, "rev-parse", "HEAD")   # even a state file that says it was
                self.state(offer={"tag": "v2.10.0", "commit": answer["commit"], "code": code,
                                  "base": U.base_of(self.kit, head)})
                self.refused({**answer, "offer": code}, "notes")

    def test_a_later_word_or_a_later_check_ends_the_offer(self):
        for args in (("--skip", "v2.10.0"), ("--later",), ("--disable",), ("--enable",)):
            with self.subTest(args=args):
                answer = self.run_kit("--check", "--now")
                self.run_kit(*args)
                self.refused(answer, "not the offer that was shown last")
        answer = self.run_kit("--check", "--now")
        self.published.update(id=6, tag="v2.9.9")     # withdrawn, and out again later
        self.assertEqual(self.run_kit("--check", "--now")["state"], "current")
        self.published.update(id=7, tag="v2.10.0")
        self.refused(answer, "not the offer that was shown last")

    def test_the_same_version_shown_again_has_the_same_code(self):
        """A yes in one chat still counts when another chat looked at the same version since."""
        answer = self.offer()
        self.assertEqual(self.run_kit("--check", "--now")["offer"], answer["offer"])
        self.install(answer)

    def test_an_offer_does_not_move_with_career(self):
        """The choices do: the user's "no checks" holds in the new folder too."""
        answer, first = self.offer(), self.kit
        self.kit = first.with_name("second kit")
        shutil.copytree(first, self.kit)
        self.refused(answer, "folder or its commit changed")
        self.run_kit("--disable")
        self.ago(days=3)
        self.assertEqual(self.run_kit("--check")["reason"], "switched off")

    def test_a_commit_of_the_users_own_since_the_check_ends_it_before_the_download(self):
        answer = self.offer()
        git(self.kit, "commit", "-q", "--allow-empty", "-m", "mine")
        self.old = git(self.kit, "rev-parse", "HEAD")
        with mock.patch.object(U, "download", side_effect=AssertionError("no download")):
            self.refused(answer, "folder or its commit changed")


class Install(UpdateCase):
    def test_the_yes_installs_exactly_the_commit_that_was_shown(self):
        answer = self.offer()
        done = self.install(answer)
        self.assertEqual((done["state"], done["from"], done["version"], done["previous_commit"]),
                         ("installed", "v2.9.9", "v2.10.0", self.old[:12]))
        self.assertIn("start a new chat", done["do"])
        self.assertNotIn("Also tell them", done["do"], "no word of a lock or a cache that gave no trouble")
        self.assertEqual(git(self.kit, "rev-parse", "HEAD"), answer["commit"])
        self.assertFalse(git(self.kit, "status", "--porcelain"))
        self.assertFalse(git(self.kit, "for-each-ref", "refs/kit-update/"))
        self.assertEqual(git(self.kit, "tag"), "v2.9.9")
        self.assertNotIn("offer", self.state())
        self.assertIn("not the offer", self.install(answer, code=1)["reason"], "one yes, one installation")

    def test_an_offer_that_was_not_shown_is_refused(self):
        self.refused({"version": "v2.10.0", "offer": "0" * 16}, "not the offer that was shown last")
        answer = self.offer()
        self.refused({**answer, "offer": "0" * 16}, "not the offer that was shown last")
        self.refused({**answer, "version": "v2.11.0"}, "not the offer that was shown last")

    def test_a_release_changed_after_it_was_shown_is_refused(self):
        answer = self.offer()
        self.published["notes"] += "\n- One more line."
        self.refused(answer, "changed after it was shown")
        self.published.update(notes=NOTES, id=9)      # deleted and published again
        self.refused(answer, "changed after it was shown")
        self.published["id"] = 7
        write(self.repo, "new.txt", "another file\n")
        git(self.repo, "commit", "-qam", "later")
        git(self.repo, "tag", "-f", "v2.10.0")        # the tag moved
        self.refused(answer, "changed after it was shown")

    def test_a_withdrawn_release_is_refused(self):
        answer = self.offer()
        self.github.side_effect = urllib.error.HTTPError("u", 404, "gone", None, None)
        self.refused(answer, "no longer published")

    def test_a_still_newer_release_does_not_take_the_place_of_the_one_shown(self):
        answer = self.offer()
        publish(self.repo, "2.11.0")
        self.assertEqual(self.install(answer)["version"], "v2.10.0")
        self.github.assert_called_with("v2.10.0")

    def test_changes_between_the_offer_and_the_yes_stop_it(self):
        answer = self.offer()
        mine = write(self.kit, "AGENTS.md", "my own rules\n")
        self.refused(answer, "were changed")
        git(self.kit, "add", "AGENTS.md")
        self.refused(answer, "were changed")
        self.assertEqual(mine.read_bytes(), b"my own rules\n")
        git(self.kit, "reset", "-q", "--hard")
        for status in ("approved", "sending", "unconfirmed"):
            self.application(status)
            self.refused(answer, "Settle it first")
        self.application("handed-off")
        busy = write(self.kit, "career/applications/.outbox.lock", "")
        self.refused(answer, "application command is running")
        busy.unlink()
        write(self.kit, "career/applications/2026-01-11_contoso/send-log.json", "{")
        self.refused(answer, "cannot be read")

    def test_the_folder_is_checked_again_after_the_download(self):
        answer, download = self.offer(), U.download

        def edit_meanwhile(root, tag):
            commit = download(root, tag)
            write(self.kit, "CLAUDE.md", "edited during the download\n")
            return commit
        with mock.patch.object(U, "download", edit_meanwhile):
            self.refused(answer, "were changed")

    def test_a_tag_moved_between_the_question_and_the_download_is_refused(self):
        answer, asked = self.offer(), U.commit_of

        def move_after(root, tag):
            commit = asked(root, tag)
            write(self.repo, "new.txt", "another file\n")
            git(self.repo, "commit", "-qam", "later")
            git(self.repo, "tag", "-f", tag)
            return commit
        with mock.patch.object(U, "commit_of", move_after):
            self.refused(answer, "changed after it was shown")

    def test_only_a_plain_clone_on_main(self):
        answer = self.offer()
        git(self.kit, "switch", "-qc", "mine")
        self.refused(answer, "not on the branch main")
        git(self.kit, "switch", "-q", "main")
        for mark in ("MERGE_HEAD", "index.lock", "HEAD.lock", "refs/heads/main.lock", "shallow"):
            with self.subTest(mark=mark):
                path = write(self.kit, f".git/{mark}", self.old + "\n" if mark == "shallow" else "")
                result = self.install(answer, code=1)
                self.assertRegex(result["reason"], "not finished|shallow|git check failed")
                path.unlink()
        run = U.git
        for name, word in (("Main", "Another worktree"), ("mainline", "")):     # one place for both where case is ignored
            listed = f"worktree /a\nbranch refs/heads/main\n\nworktree /b\nbranch refs/heads/{name}\n"
            with self.subTest(name=name), mock.patch.object(
                    U, "git", lambda root, *args, **kw: listed if args[0] == "worktree" else run(root, *args, **kw)):
                self.assertIn(word, self.run_kit("--check", "--now").get("why_not", ""))
        answer = self.run_kit("--check", "--now")
        side = self.kit.parent / "side"               # as an agent makes one for a session of its own, and leaves it
        git(self.kit, "worktree", "add", "-q", "--force", str(side), "main")
        self.refused(answer, "Another worktree of this clone is on the branch main too")
        git(side, "switch", "-qc", "side")
        self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual((git(side, "rev-parse", "HEAD"), git(side, "status", "--porcelain")), (self.old, ""),
                         "the other worktree is as it was")

    def test_a_git_that_is_too_old_is_told_with_the_notice(self):
        run = U.git
        for said, enough in (("git version 2.30.9", False), ("git version 2.9.5", False), ("git version 2.31.0", True),
                             ("git version 2.56.1.windows.2", True), ("git version 3.0.0", True), ("git version next", True)):
            with self.subTest(said=said), mock.patch.object(
                    U, "git", lambda root, *args, **kw: said if args == ("version",) else run(root, *args, **kw)):
                answer = self.run_kit("--check", "--now")
                self.assertEqual(answer["can_install"], enough, answer.get("why_not"))
                if not enough:
                    self.assertEqual(answer["why_not"], "Installing needs Git 2.31 or newer.")

    def test_after_it_the_clone_looks_as_after_git_pull(self):
        """Else git status says that main is ahead of origin/main, and advises a push."""
        self.assertEqual(self.install(self.offer(can_install=True))["state"], "installed")
        self.assertEqual(git(self.kit, "status", "--short", "--branch"), "## main...origin/main")
        publish(self.repo, "2.11.0")
        self.published.update(id=8, tag="v2.11.0")
        answer = self.run_kit("--check", "--now")
        publish(self.repo, "2.12.0")
        git(self.kit, "fetch", "-q", "origin")        # the user looked at a later one meanwhile: that stays
        seen = git(self.kit, "rev-parse", "origin/main")
        self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual(git(self.kit, "rev-parse", "origin/main"), seen)
        self.assertEqual(git(self.kit, "status", "--short", "--branch"), "## main...origin/main [behind 1]")

    def test_where_origin_main_cannot_be_moved_the_version_is_installed_all_the_same(self):
        answer, run = self.offer(can_install=True), U.git

        def closed(root, *args, **kw):
            if args[:2] == ("update-ref", "refs/remotes/origin/main"):
                raise U.subprocess.TimeoutExpired("git", 8)
            return run(root, *args, **kw)
        with mock.patch.object(U, "git", closed):
            told = self.install(answer)
        self.assertEqual(told["state"], "installed")
        self.assertNotIn("Also tell them", told["do"])
        self.assertNotIn("offer", self.state())

    def test_commits_of_the_users_own_are_never_merged(self):
        write(self.kit, "README.md", "mine\n")
        git(self.kit, "commit", "-qam", "mine")
        self.old = git(self.kit, "rev-parse", "HEAD")
        self.refused(self.offer(), "commits of its own")

    def test_a_file_of_the_user_is_never_overwritten(self):
        mine = write(self.kit, "new.txt", "mine")
        self.refused(self.offer(), "A file that git does not know")
        write(self.kit, ".git/info/exclude", "new.txt\n")
        self.refused(self.run_kit("--check", "--now"), "A file that git does not know")
        self.assertEqual(mine.read_bytes(), b"mine")

    def test_a_file_of_the_user_in_the_place_of_a_new_folder_is_named_as_that(self):
        """Before git is asked. A file of the kit that became a folder is no such file."""
        write(self.repo, "docs/sub/guide.md", "a guide\n")
        publish(self.repo, "2.11.0")
        self.published.update(id=8, tag="v2.11.0")
        for name in ("docs", "docs/sub"):
            mine = write(self.kit, name, "mine")
            with self.subTest(name=name), mock.patch.object(U, "hold_outbox", side_effect=AssertionError("too late")):
                self.refused(self.run_kit("--check", "--now"),
                             "A file that git does not know is where the release puts a new one")
                self.assertEqual(mine.read_bytes(), b"mine")
            mine.unlink()
        self.assertEqual(self.install(self.run_kit("--check", "--now"))["state"], "installed")
        write(self.repo, "MORE", "a guide\n")
        publish(self.repo, "2.12.0")
        self.published.update(id=9, tag="v2.12.0")
        self.assertEqual(self.install(self.run_kit("--check", "--now"))["state"], "installed")
        (self.repo / "MORE").unlink()                 # where the disk ignores case, that name leads to the same place
        write(self.repo, "more/deep/guide.md", "a guide\n")
        publish(self.repo, "2.13.0")
        self.published.update(id=10, tag="v2.13.0")
        self.assertEqual(self.install(self.run_kit("--check", "--now"))["state"], "installed")
        self.assertEqual((self.kit / "more/deep/guide.md").read_bytes(), b"a guide\n")

    def test_a_release_that_is_not_whole_or_reaches_too_far(self):
        def broken(name, change, word):
            with self.subTest(name=name):
                git(self.repo, "reset", "-q", "--hard", "v2.10.0")
                publish(self.repo, "2.11.0", tag=False)
                change()
                git(self.repo, "add", "-A")
                git(self.repo, "commit", "-q", "--amend", "--no-edit")
                git(self.repo, "tag", "-f", "v2.11.0")
                self.published.update(id=8, tag="v2.11.0")
                self.refused(self.run_kit("--check", "--now"), word)
        broken("an entry point is missing", lambda: (self.repo / ".agents/skills/career-demo/SKILL.md").unlink(),
               "not complete")
        broken("career/ holds a file", lambda: (write(self.repo, "career/candidate.md", "theirs"),
                                                 git(self.repo, "add", "-f", "career/candidate.md")), "belongs to you")
        broken("career/ is no longer ignored", lambda: write(self.repo, ".gitignore", "dist/\n"), "kept out of git")
        broken("kit.json names another version",
               lambda: write(self.repo, U.MANIFEST, (self.repo / U.MANIFEST).read_text().replace("2.11.0", "2.12.0")),
               "different versions")

    def test_a_tag_outside_main_is_refused(self):
        git(self.repo, "switch", "-qc", "side")
        publish(self.repo, "2.11.0")
        git(self.repo, "switch", "-q", "main")
        self.published.update(id=8, tag="v2.11.0")
        self.refused(self.offer(), "not on the kit's main")

    def test_an_annotated_tag_is_followed_to_its_commit(self):
        publish(self.repo, "2.11.0", tag=False)
        git(self.repo, "tag", "-a", "-m", "a message", "v2.11.0")
        self.published.update(id=8, tag="v2.11.0")
        answer = self.offer()
        self.assertEqual(answer["commit"], git(self.repo, "rev-parse", "v2.11.0^{commit}"))
        self.install(answer)

    def test_the_new_version_is_told_even_when_the_cache_cannot_be_written_after_it(self):
        answer, replace = self.offer(), os.replace

        def full(source, target):
            if Path(target).name == ".kit-update.json" and git(self.kit, "rev-parse", "HEAD") == answer["commit"]:
                raise PermissionError("open elsewhere")
            return replace(source, target)
        with mock.patch.object(U.os, "replace", full):
            done = self.install(answer)
        self.assertEqual((done["state"], done["version"]), ("installed", "v2.10.0"))
        self.assertIn("start a new chat", done["do"])
        self.assertIn("cache", done["do"])
        self.assertEqual(git(self.kit, "rev-parse", "HEAD"), answer["commit"])
        self.assertFalse(list((self.kit / "career").glob("*.tmp")))

    def test_no_failure_of_the_cache_after_the_new_version_says_nothing_was_installed(self):
        """Not only a full disk: a git check of the state file that fails, or a text that cannot be written."""
        for failure in (U.Stop("git does not ignore it"), subprocess.TimeoutExpired("git", 8), ValueError("text"),
                        UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed"), RuntimeError("else")):
            with self.subTest(failure=type(failure).__name__):
                self.setUp()
                answer, save, calls = self.offer(), U.save_state, []

                def after_the_merge(root, state):
                    calls.append(state)
                    if "offer" not in state and git(self.kit, "rev-parse", "HEAD") == answer["commit"]:
                        raise failure
                    return save(root, state)
                with mock.patch.object(U, "save_state", after_the_merge):
                    done = self.install(answer)
                self.assertEqual((done["state"], done["version"]), ("installed", "v2.10.0"))
                self.assertIn("start a new chat", done["do"])
                self.assertIn("cache", done["do"])
                self.assertTrue(calls)

    def test_a_failure_while_files_change_is_told_as_unfinished(self):
        """Whatever fails then: "Nothing was installed" is never said of files that may have changed."""
        for failure in (U.Stop("git failed"), RuntimeError("anything else")):
            with self.subTest(failure=type(failure).__name__):
                self.setUp()
                answer, run = self.offer(), U.git

                def fail(root, *args, **kw):
                    if args[0] == "merge":
                        write(self.kit, "AGENTS.md", "half")
                        raise failure
                    return run(root, *args, **kw)
                with mock.patch.object(U, "git", fail):
                    result = self.install(answer, code=1)
                self.assertIn(f"The version before was commit {self.old[:12]}", result["reason"])
                self.assertIn("Show them git status", result["do"])
                self.assertNotIn("Nothing was installed", result["do"])

    def test_where_git_changed_nothing_nothing_was_installed(self):
        """git can say no before it changes a file: a rule of the user's, another git program, a full disk."""
        answer = self.offer(can_install=True)
        git(self.kit, "config", "merge.verifySignatures", "true")
        self.assertIn("Nothing was installed", self.refused(answer, "Git changed nothing.")["do"])
        self.assertNotIn("began", self.state(), "a change of the user's that comes later is theirs")
        git(self.kit, "config", "--unset", "merge.verifySignatures")
        self.assertEqual(self.install(answer)["state"], "installed", "the same yes still counts")

    def test_the_merge_prints_nothing(self):
        """git's own words need not be UTF-8 where it speaks another language, and nobody reads them: a merge
        that went through is not told as unfinished for what it printed."""
        answer, run, printed = self.offer(), subprocess.run, []

        def watched(command, **kw):
            done = run(command, **kw)
            if "merge" in command:
                printed.append(done.stdout)
            return done
        with mock.patch.object(U.subprocess, "run", watched):
            self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual(printed, [b""])

    def test_a_git_lock_that_comes_right_after_the_merge_is_not_taken_for_a_success(self):
        """Another git client took .git/index.lock when the merge was through. The new version is in place and
        cannot be seen to be: the answer is "not finished" with the commit before, and the other's file stays."""
        answer, run = self.offer(can_install=True), U.git
        theirs = self.kit / ".git" / "index.lock"

        def and_then_a_lock(root, *args, **kw):
            value = run(root, *args, **kw)
            if args[0] == "merge":
                theirs.write_bytes(b"another git client")
            return value
        with mock.patch.object(U, "git", and_then_a_lock):
            result = self.install(answer, code=1)
        self.assertEqual(result["state"], "refused")
        self.assertIn(f"The version before was commit {self.old[:12]}.", result["reason"])
        self.assertNotIn("lock file", result["reason"], "the lock for applications came off as it should")
        self.assertIn("Show them git status", result["do"])
        self.assertEqual(theirs.read_bytes(), b"another git client")
        self.assertNotEqual(git(self.kit, "rev-parse", "HEAD"), self.old)

    def test_a_merge_whose_end_was_not_seen_is_unfinished_whatever_follows(self):
        """git did move the folder, but nothing told us so - and then the lock would not come off either."""
        for too in (False, True):
            with self.subTest(the_release_fails_too=too):
                self.setUp()
                answer, run, release = self.offer(), U.git, U.Hold.release

                def lost(root, *args, **kw):
                    value = run(root, *args, **kw)
                    if args[0] == "merge":
                        raise RuntimeError("the end of git merge was not seen")
                    return value

                def late(hold):
                    release(hold)
                    raise RuntimeError("a detail nobody may see")
                with mock.patch.object(U, "git", lost), mock.patch.object(U.Hold, "release", late if too else release):
                    result = self.install(answer, code=1)
                self.assertEqual(git(self.kit, "rev-parse", "HEAD"), answer["commit"])
                self.assertEqual(result["reason"], f"The installation did not finish. The version before was commit "
                                                   f"{self.old[:12]}.", "and no word of a lock that came off")
                self.assertIn("Show them git status", result["do"])
                self.assertNotIn("Nothing was installed", result["do"])

    def test_what_fails_after_the_new_version_is_in_place_does_not_undo_it(self):
        """The lock for applications that will not come off, or the end of the script's own lock."""
        for place in ("the lock for applications", "the script's own lock"):
            with self.subTest(place=place):
                self.setUp()
                answer, release, lock = self.offer(), U.Hold.release, U.lock

                def late(hold):
                    release(hold)
                    raise RuntimeError("a detail nobody may see")

                @contextlib.contextmanager
                def last(root):
                    with lock(root):
                        yield
                    raise RuntimeError("a detail nobody may see")
                patch = mock.patch.object(U.Hold, "release", late) if "applications" in place \
                    else mock.patch.object(U, "lock", last)
                with patch:
                    done = self.install(answer)
                self.assertEqual((done["state"], done["version"]), ("installed", "v2.10.0"))
                self.assertEqual(git(self.kit, "rev-parse", "HEAD"), answer["commit"])
                self.assertIn("start a new chat", done["do"])
                self.assertIn("did not all finish", done["do"])
                self.assertNotIn("detail", json.dumps(done))

    def test_changed_packages_are_named(self):
        publish(self.repo, "2.11.0", tag=False)
        write(self.repo, ".claude/skills/career-demo/scripts/requirements.txt", "pypdf\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--amend", "--no-edit")
        git(self.repo, "tag", "v2.11.0")
        self.published.update(id=8, tag="v2.11.0")
        done = self.install(self.offer())
        self.assertTrue(done["packages_changed"])
        self.assertIn("career-setup", done["do"])


class Around(UpdateCase):
    """The computer around the kit: a sandbox, git's settings, an installation whose end nobody saw."""

    @unittest.skipUnless(os.name == "posix" and os.geteuid(), "only there the permissions stop this user")
    def test_a_place_that_cannot_be_written_is_found_before_git_changes_a_file(self):
        """Codex's sandbox keeps .git, and Claude Code's keeps .claude/skills or one settings file: git merge would
        stop halfway there. The place is named, and the same yes still counts for the same command outside the sandbox."""
        answer, opened = self.offer(can_install=True), os.open

        def asked(place):
            told = self.install(answer, code=mock.ANY)
            self.assertEqual(told["state"], "needs-permission", (place, told))
            self.assertIn(f"may not write {place}, so nothing was installed.", told["reason"])
            self.assertIn("once more outside the sandbox: ask for permission", told["do"])
            self.assertEqual(git(self.kit, "rev-parse", "HEAD"), self.old)
            self.assertFalse(git(self.kit, "status", "--porcelain"))
            self.assertNotIn("began", self.state())
        for place in (".git", ".git/logs/HEAD", ".claude/skills/career-demo", ".agents/skills/career-demo", "."):
            path = self.kit / place
            mode = path.stat().st_mode
            path.chmod(mode & ~0o222)
            try:
                asked("the kit folder" if place == "." else place)
            finally:
                path.chmod(mode)
        for place in (".claude/settings.json", ".git/index", ".git/refs/heads/main"):     # one file that a sandbox keeps
            def kept(path, flags, *more, **kw):
                if Path(path) == self.kit / place and flags & os.O_WRONLY:
                    raise OSError(errno.EROFS, "a sandbox keeps it")     # Linux; elsewhere EPERM
                return opened(path, flags, *more, **kw)
            with mock.patch.object(U.os, "open", kept):
                asked(place)
        (self.kit / "README.md").chmod(0o444)         # git replaces a file that is only marked read-only
        self.assertEqual(self.install(answer)["state"], "installed")

    @unittest.skipUnless(os.name == "posix" and os.geteuid(), "only there the permissions stop this user")
    def test_where_no_place_is_said_to_be_closed_git_goes_through(self):
        """Each file and folder of .git in turn, with main's logs and before there are any: git writes the index, main
        and the logs after all the files, and would leave the new files with the old main."""
        new, found = self.offer(can_install=True)["commit"], set()
        git(self.kit, "fetch", "-q", "--no-tags", str(self.repo), "main")
        names = git(self.kit, "diff", "--name-only", self.old, new).splitlines()
        for logs in (True, False):
            for path in sorted((self.kit / ".git").rglob("*")):
                if not logs:
                    for log in U.LOGS:
                        (self.kit / log).unlink(missing_ok=True)
                name = path.relative_to(self.kit).as_posix()
                if not path.exists() or name.startswith(".git/objects/") or path.suffix == ".sample":
                    continue
                with self.subTest(closed=name, logs=logs):
                    mode = path.stat().st_mode
                    path.chmod(mode & ~0o222)
                    try:
                        place = U.closed(self.kit, names)
                        if not place:
                            git(self.kit, "merge", "-q", "--ff-only", new)
                    finally:
                        path.chmod(mode)
                    git(self.kit, "reset", "-q", "--hard", self.old)
                    found |= {place} - {""}
        self.assertEqual(found, {".git/refs/heads", ".git/logs", ".git/logs/refs/heads", *U.LOGS})

    def test_without_the_note_for_a_later_chat_no_file_changes(self):
        """A disk that is full by then: a plain refusal, not half a kit that no later chat hears of."""
        answer = self.offer(can_install=True)
        with mock.patch.object(U.os, "replace", side_effect=OSError(errno.ENOSPC, "no room")):
            self.assertIn("Nothing was installed", self.refused(answer, "cannot be used")["do"])
        self.assertFalse(git(self.kit, "status", "--porcelain"))

    def half(self, name=U.MANIFEST, text=None):
        """The state after git merge was cut off: this file is as in the new version, or has that text, or is gone;
        HEAD has not moved."""
        answer, run = self.offer(can_install=True), U.git

        def cut_off(root, *args, **kw):
            if args[0] != "merge":
                return run(root, *args, **kw)
            if text is None:
                git(self.kit, "restore", "--source", args[-1], "--worktree", "--", name, "new.txt")
            elif text == "gone":
                (self.kit / name).unlink()
            else:
                write(self.kit, name, text)
            raise U.Stop("the disk is full")
        with mock.patch.object(U, "git", cut_off):
            result = self.install(answer, code=1)
        self.assertIn("did not finish", result["reason"])
        self.assertEqual(result["do"], "Tell the user the reason. " + U.way_out(self.old, answer["commit"]))
        self.assertIn("last_request", self.state(), "the note comes to what was kept")
        return answer

    def test_an_installation_that_stopped_halfway_is_told_to_the_next_chat(self):
        """Also within the 24 hours, without a request, when the check is switched off, and with the marker that a killed
        installation leaves. What it costs is said before the ways out. Both of them work, and nothing of the new
        version is left on the way back."""
        answer = self.half("AGENTS.md")
        marker = write(self.kit, U.MARKER, f"{U.OURS} {'0' * 32}")
        self.run_kit("--disable")
        for args in (("--check",), ("--check", "--now"), ("--install", "v2.10.0", "--offer", answer["offer"])):
            told = self.run_kit(*args)
            self.assertEqual(told["state"], "unfinished")
            cost, ways = told["do"].split("Only after their answer, ")
            self.assertIn("ask: finish it, or go back?", cost)
            self.assertIn("changes of their own to files of the kit are lost", cost)
            self.assertIn("untracked or ignored", cost)
            self.assertTrue(told["do"].startswith("Stop kit work. "))
            self.assertIn("let them back up what they want to keep", cost)
            self.assertIn(f".git/refs/heads/main.lock or {U.MARKER} goes first): to finish, git reset --hard "
                          f"{answer['commit']}; to go back, the same command and then git reset --hard {self.old}. Then run "
                          "kit_update.py --check, before anything of theirs is put back, and ask them to start a new chat.",
                          ways)
        self.assertEqual(self.github.call_count, 2, "the offer and the installation, nothing since")
        marker.unlink()
        git(self.kit, "reset", "--hard", answer["commit"])
        write(self.kit, "README.md", "mine\n")        # finished: what the user changes from now on is theirs
        self.assertEqual(self.run_kit("--check", "--now")["state"], "current")
        self.assertNotIn("began", self.state())
        git(self.kit, "reset", "--hard", self.old)
        self.assertFalse(git(self.kit, "status", "--porcelain"), "nothing of the new version is left")
        self.assertEqual(self.install(self.run_kit("--check", "--now"))["state"], "installed")

    def test_where_the_new_version_is_gone_only_the_way_back_is_named(self):
        """git gc throws away what no branch holds: git reset --hard with that commit would do nothing. What only the
        new version has stays on the way back, and is told as what stops a later installation."""
        answer = self.half("AGENTS.md")
        git(self.kit, "gc", "--quiet", "--prune=now")
        gone = subprocess.run(["git", "cat-file", "-e", answer["commit"]], cwd=self.kit, capture_output=True).returncode
        self.assertTrue(gone, "git gc has thrown it away")
        told = self.run_kit("--check")
        self.assertEqual(told, {"state": "unfinished", "do": U.way_out(self.old, answer["commit"], there=False)})
        self.assertNotIn(answer["commit"], told["do"])
        for words in ("Stop kit work. ", "so there is one way: back. Show them git status and ask: go back?",
                      "changes of their own to files of the kit are lost; let them back up what they want to keep. Only after "
                      f"their yes, and once no git and no application command runs (", f"{U.MARKER} goes first): git reset "
                      f"--hard {self.old}. Files that only the new version has stay, and stop a later installation: show "
                      "git status -uall and ask which of them to delete, files of their own can be among them.",
                      "Then run kit_update.py --check, before anything of theirs is put back"):
            self.assertIn(words, told["do"])
        git(self.kit, "reset", "--hard", self.old)
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertEqual(git(self.kit, "status", "--porcelain"), "?? new.txt")
        self.refused(self.run_kit("--check", "--now"), "A file that git does not know is where the release puts a new one")
        (self.kit / "new.txt").unlink()
        self.assertEqual(self.install(self.run_kit("--check", "--now"))["state"], "installed")

    def test_a_git_that_does_not_answer_does_not_say_that_the_new_version_is_gone(self):
        answer, run = self.half(), U.git
        for error in (U.subprocess.TimeoutExpired("git", 8), OSError(errno.EAGAIN, "no more processes")):
            def slow(root, *args, **kw):
                if args[-1].endswith("^{commit}"):
                    raise error
                return run(root, *args, **kw)
            with self.subTest(error=type(error)), mock.patch.object(U, "git", slow):
                self.assertEqual(self.run_kit("--check")["do"], U.way_out(self.old, answer["commit"]))

    def test_an_old_note_is_not_written_back_by_a_refusal(self):
        """It was finished or taken back before, and --install is the first command that hears of it."""
        answer = self.offer(can_install=True)
        self.state(began=[self.old, answer["commit"]])
        with mock.patch.object(U.Hold, "age", return_value=U.HOLD):
            self.refused(answer, "took too long")
        self.assertNotIn("began", self.state())

    def test_a_change_of_the_users_is_not_taken_for_gits(self):
        """The last look says no, and in that moment the user saves a file of the kit. Git was not asked: there is nothing
        to finish, now or in a later chat."""
        def saved(hold):
            write(self.kit, "README.md", "mine\n")
            return U.HOLD
        with mock.patch.object(U.Hold, "age", saved):
            self.assertIn("Nothing was installed", self.refused(self.offer(can_install=True), "took too long")["do"])
        self.assertEqual((self.kit / "README.md").read_bytes(), b"mine\n")
        self.assertNotIn("began", self.state())
        self.assertIn("were changed", self.run_kit("--check", "--now")["why_not"])

    def test_a_merge_that_did_not_start_is_unfinished_only_if_a_file_changed(self):
        """One that was ended after its time can leave .git/index.lock: the ways out name it, so it is always told."""
        run, late = U.subprocess.run, U.subprocess.TimeoutExpired("git", 60)
        for error in (OSError(errno.EAGAIN, "no more processes"), late):
            for changed in (False, True):
                def cut_off(command, **kw):
                    if "merge" not in command:
                        return run(command, **kw)
                    if changed:
                        write(self.kit, "README.md", "half")
                    raise error
                self.setUp()
                answer = self.offer(can_install=True)
                with self.subTest(error=type(error), changed=changed), mock.patch.object(U.subprocess, "run", cut_off):
                    told = self.install(answer, code=1)
                    half = changed or error is late
                    self.assertEqual("did not finish" in told["reason"], half)
                    self.assertEqual("Nothing was installed" in told["do"], not half)
                    self.assertEqual("began" in self.state(), half)

    def test_a_lock_file_that_cannot_be_written_is_opened_to_read_it(self):
        """The permissions, a sandbox and a disk that is mounted to read only say it in three ways. Any other error is one."""
        self.half()
        opened = os.open
        for code, heard in ((errno.EACCES, True), (errno.EPERM, True), (errno.EROFS, True), (errno.EMFILE, False)):
            def closed(path, flags, *args, **kw):
                if Path(path).name == U.LOCK and flags & os.O_RDWR:
                    raise OSError(code, "not for writing")
                return opened(path, flags, *args, **kw)
            with self.subTest(code=code), mock.patch.object(U.os, "open", closed):
                self.assertEqual(self.run_kit("--check")["state"], "unfinished" if heard else "quiet")

    @unittest.skipUnless(os.name == "posix" and os.geteuid(), "only there the permissions stop this user")
    def test_a_session_that_may_only_read_hears_of_it_too(self):
        """Unless another command holds the lock: then an installation may be at work. Of anything else it stays quiet:
        nothing can be kept, so Codex would ask for its permission in every chat."""
        import fcntl

        def only_read():
            career = self.kit / "career"
            for path, mode in ((career / U.LOCK, 0o444), (career / U.STATE, 0o444), (career, 0o555)):
                self.addCleanup(path.chmod, path.stat().st_mode & 0o777)
                path.chmod(mode)
            return career / U.LOCK
        answer = self.half()
        lock = only_read()
        told = self.run_kit("--check")
        self.assertEqual(told["state"], "unfinished")
        self.assertEqual(told["do"], U.way_out(self.old, answer["commit"]) + " This session may only read: that --check, too, "
                         "needs the permission that git gets, or the kit is called unfinished again later.")
        with open(lock, "rb") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertEqual(self.run_kit("--check")["reason"], "Another check or installation is running.")
        self.setUp()
        self.offer()
        self.ago(days=2)
        only_read()
        self.github.reset_mock()
        for sandbox in ({}, {"CODEX_SANDBOX_NETWORK_DISABLED": "1"}):
            with self.subTest(sandbox=sandbox), mock.patch.dict(os.environ, sandbox):
                self.assertEqual(self.run_kit("--check"), U.quiet(U.UNUSABLE))
                self.assertEqual(self.run_kit("--check", "--now", code=1)["reason"], U.UNUSABLE)
        self.github.assert_not_called()

    @unittest.skipUnless(os.name == "posix" and os.geteuid(), "only there the permissions stop this user")
    def test_a_pipe_in_the_place_of_the_lock_file_holds_nothing_up(self):
        lock = self.kit / "career" / U.LOCK
        os.mkfifo(lock, 0o444)
        with in_time():
            self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertTrue(stat.S_ISFIFO(lock.lstat().st_mode))

    def test_whatever_git_had_done_to_the_first_file_it_is_told(self):
        """Also when no file is whole yet, and when the kit's own kit.json cannot be read."""
        for name, text in ((U.MANIFEST, None), (U.MANIFEST, ""), (U.MANIFEST, "{"), (U.MANIFEST, "gone"), (".gitignore", "gone")):
            with self.subTest(text=text):
                self.setUp()
                self.half(name, text)
                self.assertEqual(self.run_kit("--check")["state"], "unfinished")

    def test_on_another_branch_the_way_out_begins_with_main(self):
        """git reset --hard would move that branch."""
        answer = self.half()
        git(self.kit, "switch", "-q", "-c", "mine")
        told = self.run_kit("--check")
        self.assertEqual(told["state"], "unfinished")
        self.assertIn("After their yes, git switch main and run kit_update.py --check --now again", told["do"])
        self.assertNotIn("reset", told["do"])
        git(self.kit, "switch", "-q", "main")
        self.assertIn(f"git reset --hard {answer['commit']}", self.run_kit("--check", "--now")["do"])

    def test_only_an_installation_that_git_began_is_unfinished(self):
        """Refused at its last look it leaves no note: what the user changes after that is theirs. A note that is no pair
        of commits says nothing. Where git had changed nothing the next check drops the note, and the new version need
        not be there any more (git gc)."""
        answer = self.offer(can_install=True)
        for age, word in ((None, "was changed"), (U.HOLD, "took too long")):
            with self.subTest(age=age), mock.patch.object(U.Hold, "age", return_value=age):
                self.refused(answer, word)
                self.assertNotIn("began", self.state())
        write(self.kit, "mine.txt", "untracked\n")     # is no change of the kit's files, here or below
        write(self.kit, "AGENTS.md", "my own rules\n")
        for began in ("x", [self.old], [self.old, "HEAD; rm"], [self.old, 7], {"a": 1}, ["0" * 40, "1" * 40]):
            with self.subTest(began=began):
                self.state(began=began)
                self.assertIn("were changed", self.run_kit("--check", "--now")["why_not"])
        git(self.kit, "restore", "AGENTS.md")
        self.state(began=[self.old, "0" * 40])
        self.assertEqual(self.run_kit("--check")["state"], "quiet")
        self.assertNotIn("began", self.state())
        self.assertTrue(self.run_kit("--check", "--now")["can_install"])

    def test_a_rule_for_all_of_github_does_not_move_the_kits_address(self):
        """git config url."git@github.com:".insteadOf "https://github.com/", usual with SSH. Both for a clone of the
        page's address and for the longer one that the kit asks (here with a slash, there with .git). A rule for this
        very repository still counts: that folder follows another one on purpose."""
        page = self.repo.as_posix()
        git(self.kit, "config", "url.git@example.invalid:.insteadOf", self.repo.parent.as_posix() + "/")
        with mock.patch.object(U, "PAGE", page), mock.patch.object(U, "HTTPS", page + "/"), \
                mock.patch.object(U, "ORIGINS", {page, page + "/"}):
            self.install(self.offer(can_install=True))
            git(self.kit, "config", "url.https://example.invalid/fork.git.insteadOf", page)
            self.assertIn("not a clone", self.run_kit("--check")["reason"])

    def test_the_versions_between_are_named(self):
        """Also one that the user skipped; a later one, another major version and other tags are not."""
        self.assertNotIn("also brings", self.offer()["do"])
        self.run_kit("--skip", "v2.10.0")
        for number in ("2.10.1", "2.11.0", "2.12.0"):
            publish(self.repo, number)
        for tag in ("v2.10.10", "v2.10.9", "v2.10.0-rc1", "vNext", "v1.9.9", "v3.0.0"):
            git(self.repo, "tag", tag, "v2.11.0")
        self.published.update(id=8, tag="v2.11.0")
        self.assertIn("also brings v2.10.0 (which they skipped), v2.10.1, v2.10.9, v2.10.10, with the notes at "
                      f"{U.PAGE}/releases. Then ask", self.run_kit("--check", "--now")["do"])

    def test_a_git_that_does_not_answer_is_not_no_clone(self):
        """Git is not found, refuses the folder, or is too late with the first or the second question: no advice to
        unpack a ZIP over a clone, and no "nothing to switch"."""
        late = subprocess.TimeoutExpired("git", 8)
        for place, name, answers, word in (
                (U.subprocess, "run", [FileNotFoundError("git")], "Git could not be asked"),
                (U.subprocess, "run", [mock.Mock(returncode=128, stdout=b"")], "Git could not be asked"),
                (U.subprocess, "run", [late], "Git could not be asked"), (U, "git", [str(self.kit), late], "cannot be used")):
            with self.subTest(answers=answers), mock.patch.object(place, name, side_effect=answers * 3):
                self.assertEqual(self.run_kit("--check")["state"], "quiet")
                for args in (("--check", "--now"), ("--disable",)):
                    self.assertIn(word, self.run_kit(*args, code=1)["reason"])
        git(self.kit, "remote", "remove", "origin")   # an unpacked ZIP with a git init of the user's own
        self.assertEqual(self.run_kit("--check", "--now")["state"], "manual")

    def test_an_empty_tag_is_no_version_and_switches_nothing_off(self):
        for args in (("--skip", ""), ("--install", "", "--offer", "x")):
            with self.subTest(args=args):
                self.assertIn("not a stable", self.run_kit(*args, code=1)["reason"])
        self.offer()

    def test_a_version_that_cannot_be_installed_can_be_skipped_too(self):
        write(self.kit, "README.md", "mine\n")
        self.assertIn("Only if they ask to hear no more of this version: run kit_update.py --skip v2.10.0",
                      self.offer(can_install=False)["do"])

    def test_why_github_could_not_be_asked_is_told_to_a_user_who_asks(self):
        """A cause that stays - a Python without certificates - must not look like a bad day of GitHub's."""
        for error, word in ((urllib.error.URLError(ssl.SSLCertVerificationError(1, "no issuer")), "(SSLCertVerificationError)"),
                            (urllib.error.HTTPError("x", 403, "rate limit", {}, None), "(HTTPError 403)"),
                            (TimeoutError(), "(TimeoutError)"), (U.Stop("GitHub shows no stable release."), "no stable release")):
            with self.subTest(word=word):
                self.github.side_effect = error
                told = self.run_kit("--check", "--now")
                self.assertEqual(told["state"], "unknown")
                self.assertIn(word, told["reason"])

    def test_every_call_of_git_is_made_as_it_should(self):
        """No variable, language, password helper or redirect of the user's or of a server's, a limit for each call,
        and a merge that neither overwrites an ignored file nor puts changes aside."""
        answer, run, calls = self.offer(can_install=True), U.subprocess.run, []

        def seen(command, **kw):
            calls.append((command, kw))
            return run(command, **kw)
        with mock.patch.dict(os.environ, {"GIT_DIR": "/nowhere", "LANGUAGE": "uk:en", "LC_ALL": "uk_UA.UTF-8"}), \
                mock.patch.object(U.subprocess, "run", seen):
            self.assertEqual(self.install(answer)["state"], "installed")
        for command, kw in calls:
            with self.subTest(command=command):
                self.assertFalse([name for name in kw["env"] if name.startswith("GIT_") and name not in
                                  ("GIT_TERMINAL_PROMPT", "GIT_OPTIONAL_LOCKS", "GIT_NO_REPLACE_OBJECTS")])
                self.assertEqual((kw["env"]["LC_ALL"], kw["env"]["LANGUAGE"]), ("C", ""))
                self.assertLessEqual(kw["timeout"], 60)
                if "fetch" in command or U.HTTPS in command and "--get-url" not in command:
                    self.assertLessEqual({"http.followRedirects=false", "credential.helper=", "http.lowSpeedLimit=1",
                                          f"http.lowSpeedTime={kw['timeout'] - 2}"}, set(command))
        [merge] = [command for command, _ in calls if "merge" in command]
        self.assertLessEqual({"--ff-only", "--no-overwrite-ignore", "--no-autostash"}, set(merge))

    def test_places_of_the_users_that_a_release_must_not_touch(self):
        """A kit file that is hidden from git status, a folder of the user's with the name of a new skill, and two
        names that are one on a disk that ignores case."""
        git(self.kit, "update-index", "--assume-unchanged", "README.md")
        self.assertIn("hidden from git status", self.offer(can_install=False)["why_not"])
        git(self.kit, "update-index", "--no-assume-unchanged", "README.md")
        folder = self.kit / ".agents" / "skills" / "career-new"
        folder.mkdir()
        for change, word in ((self.add_a_skill, "name of a new skill"), (self.two_names, "names that clash")):
            with self.subTest(word=word):
                git(self.repo, "reset", "-q", "--hard", "v2.10.0")
                publish(self.repo, "2.11.0", tag=False)
                change()
                git(self.repo, "commit", "-q", "--amend", "--no-edit")
                git(self.repo, "tag", "-f", "v2.11.0")
                self.published.update(id=8, tag="v2.11.0")
                self.refused(self.run_kit("--check", "--now"), word)

    def add_a_skill(self):
        data = json.loads((self.repo / U.MANIFEST).read_text(encoding="utf-8"))
        write(self.repo, U.MANIFEST, json.dumps({**data, "skills": [*data["skills"], "career-new"]}))
        for base in (".claude", ".agents"):
            write(self.repo, f"{base}/skills/career-new/SKILL.md", "new\n")
        git(self.repo, "add", "-A")

    def two_names(self):
        """Put into git's index by hand: this disk may not keep both."""
        blob = git(self.repo, "rev-parse", "HEAD:README.md")
        for name in ("docs/GUIDE.md", "docs/Guide.md"):
            git(self.repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")


class Applications(UpdateCase):
    """An application and an installation never overlap, and outbox.py says what a sound log is."""

    def test_a_log_outbox_calls_broken_stops_it(self):
        answer = self.offer()
        path = self.application("sent", history=[None])
        self.refused(answer, "cannot be read")
        for text in ('{"status": "sent", "history": [], "schema": 2}', '{"status": "lost", "history": []}', "[]"):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                self.refused(answer, "cannot be read")

    def test_a_log_that_cannot_be_reached_is_not_a_missing_one(self):
        answer = self.offer()
        path = self.application("sent")
        path.unlink()
        link(self, path, path.with_name("gone.json"))
        self.assertIn("link", self.refused(answer, "cannot be read")["reason"])

    def test_a_linked_folder_is_an_application_as_it_is_for_outbox(self):
        outside = write(self.kit.parent, "elsewhere/send-log.json", '{"status": "sent", "history": []}')
        (self.kit / "career" / "applications").mkdir()
        link(self, self.kit / "career" / "applications" / "2026-01-10_northwind_designer", outside.parent)
        answer = self.offer(can_install=True)
        outside.write_text('{"status": "approved", "history": []}', encoding="utf-8")
        self.refused(answer, "Settle it first")

    def test_a_yes_older_than_a_day_still_stops_it(self):
        answer = self.offer()
        path = self.application("approved")
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "approval": {"at": "2020-01-01T12:00:00", "utc_offset": "+00:00"}}),
                        encoding="utf-8")
        self.refused(answer, "Settle it first")

    def test_an_application_that_changes_during_the_download_stops_it(self):
        answer, download = self.offer(), U.download

        def meanwhile(root, tag):
            commit = download(root, tag)
            self.application("unconfirmed")
            return commit
        with mock.patch.object(U, "download", meanwhile), \
                mock.patch.object(U, "hold_outbox", side_effect=AssertionError("no lock for what cannot go on")):
            self.refused(answer, "Settle it first")

    def test_an_approval_right_before_the_lock_stops_it(self):
        answer, hold = self.offer(), U.hold_outbox

        def just_before(root):
            self.application("approved")
            return hold(root)
        with mock.patch.object(U, "hold_outbox", just_before):
            self.refused(answer, "Settle it first")

    def test_an_approval_waits_until_the_new_version_is_in_place(self):
        """The real outbox.py approve, between the last look at the logs and the first changed file."""
        box = test_outbox.OutboxCase()
        box.setUp()
        self.addCleanup(box.doCleanups)
        box.root, box.career, box.apps = self.kit, self.kit / "career", self.kit / "career" / "applications"
        box.apps.mkdir()
        test_outbox.write_json(box.career / "master-resume.json", test_outbox.MASTER)
        folder = box.package()
        code, answer, run, tried = box.code(folder), self.offer(), U.git, []

        def approve_first(root, *args, **kw):
            if args[0] == "merge":
                tried.append(box.outbox("approve", folder, "--code", code))
            return run(root, *args, **kw)
        with mock.patch.object(U, "git", approve_first):
            self.install(answer)
        self.assertEqual(len(tried), 1)
        box.refused(tried[0], "a new version of the kit is being installed", str(box.apps / ".outbox.lock"))
        if sys.platform != "win32":
            self.assertIn("If no installation is running any more, run kit_update.py --check first", tried[0].stderr)
            self.assertNotIn("delete", tried[0].stderr)
        self.assertFalse((folder / "send-log.json").exists())
        self.assertFalse((box.apps / ".outbox.lock").exists())
        self.assertEqual(box.outbox("approve", folder, "--code", code).returncode, 0, "afterwards it works")

    def real_outbox(self, here=True):
        """test_outbox's helpers: in the kit's own career/ (here) or in a project of their own."""
        box = test_outbox.OutboxCase()
        box.setUp()
        self.addCleanup(box.doCleanups)
        if here:
            box.root, box.career, box.apps = self.kit, self.kit / "career", self.kit / "career" / "applications"
            test_outbox.write_json(box.career / "master-resume.json", test_outbox.MASTER)
        return box

    def install_while(self, answer, meanwhile, code=0):
        """--install with `meanwhile()` run right before git changes the first file; what it returned."""
        run, done = U.git, []

        def at_the_merge(root, *args, **kw):
            if args[0] == "merge":
                done.append(meanwhile())
            return run(root, *args, **kw)
        with mock.patch.object(U, "git", at_the_merge):
            result = self.install(answer, code=code)
        return result, done

    def test_an_approved_package_in_a_hidden_folder_stops_it(self):
        """outbox.py approves a folder whose name starts with a dot when it is given its path."""
        box = self.real_outbox()
        box.apps.mkdir()
        answer = self.offer(can_install=True)
        folder = box.package(name=".northwind")
        box.ok(box.outbox("approve", folder, "--code", box.code(folder)))
        self.assertEqual(box.status(folder), "approved")
        self.refused(answer, "Settle it first. outbox.py list shows it.")
        self.assertIn(".northwind | approved", box.ok(box.outbox("list")).stdout)
        self.assertFalse(self.run_kit("--check", "--now")["can_install"])

    def test_a_log_that_cannot_be_read_in_a_hidden_folder_stops_it(self):
        log = self.application("sent", name=".archive")
        log.write_text("{", encoding="utf-8")
        why = self.offer(can_install=False)["why_not"]
        self.assertEqual(why, U.UNREADABLE)
        log.unlink()
        link(self, log, write(self.kit.parent, "elsewhere/send-log.json", '{"status": "sent", "history": []}'))
        why = self.run_kit("--check", "--now")["why_not"]
        self.assertEqual(why, U.LINKED_LOG)

    def test_a_settled_hidden_package_and_a_second_name_for_a_folder_stop_nothing(self):
        """A link to a folder in the same applications folder shares its lock."""
        target = self.application("sent", name=".archive").parent
        link(self, target.parent / "2026-01-10_northwind_designer", target)
        self.assertEqual(self.install(self.offer(can_install=True))["state"], "installed")
        self.assertFalse((target.parent / ".outbox.lock").exists())

    def test_a_link_into_another_applications_folder_stops_it(self):
        """outbox.py resolves the link and takes the lock of the other folder, so our lock does not keep
        its approve out: the same approve that is refused in the test above goes through here."""
        box = self.real_outbox(here=False)
        folder = box.package()
        local = self.kit / "career" / "applications"
        local.mkdir()
        answer = self.offer(can_install=True)
        alias = local / folder.name
        link(self, alias, folder)
        self.refused(answer, "another lock")
        shown = self.run_kit("--check", "--now")
        self.assertEqual((shown["can_install"], shown["offer"]), (False, ""))
        self.assertIn("another lock", shown["why_not"])
        box.ok(box.outbox("approve", alias, "--code", box.code(alias)))      # it does write there, under its own lock
        self.assertEqual(box.status(folder), "approved")
        self.assertFalse((local / ".outbox.lock").exists())

    def test_a_link_to_nowhere_is_not_a_missing_application(self):
        answer = self.offer(can_install=True)
        local, gone = self.kit / "career" / "applications", self.kit.parent / "unplugged"
        local.mkdir()
        gone.mkdir()
        link(self, local / "2026-01-10_northwind_designer", gone)
        gone.rmdir()
        self.refused(answer, "cannot be checked")

    def test_a_linked_send_log_stops_it_wherever_it_leads(self):
        """Also a link to a sound log: the folder it lies in may have another lock."""
        answer = self.offer(can_install=True)
        log = self.application("sent")
        outside = self.kit.parent / "other" / "applications" / "package" / "send-log.json"
        outside.parent.mkdir(parents=True)
        log.rename(outside)
        link(self, log, outside)
        self.assertIn("link", self.refused(answer, "cannot be read")["reason"])
        self.assertTrue(log.is_symlink())

    def test_the_first_application_cannot_be_approved_while_the_version_comes_in(self):
        """No applications folder at the last look: the installation makes it for the lock."""
        box = self.real_outbox()
        self.assertFalse(box.apps.exists())
        answer = self.offer(can_install=True)

        def first():
            self.assertTrue((box.apps / ".outbox.lock").exists())
            folder = box.package()
            return folder, box.outbox("approve", folder, "--code", box.code(folder))
        done, tried = self.install_while(answer, first)
        self.assertEqual(done["state"], "installed")
        folder, result = tried[0]
        box.refused(result, "a new version of the kit is being installed")
        self.assertFalse((folder / "send-log.json").exists())
        self.assertTrue(folder.is_dir(), "what came into the folder meanwhile stays")
        self.assertFalse((box.apps / ".outbox.lock").exists())

    def test_the_folder_made_for_the_lock_is_taken_away_again(self):
        local = self.kit / "career" / "applications"
        self.assertEqual(self.install(self.offer(can_install=True))["state"], "installed")
        self.assertFalse(local.exists())
        self.setUp()
        answer = self.offer(can_install=True)
        with mock.patch.object(U, "checkout", side_effect=[self.old, U.Stop("It changed under the lock.")]):
            result = self.refused(answer, "It changed under the lock.")
        self.assertEqual(result["reason"], "It changed under the lock.", "no word of a lock file that is gone")
        self.assertFalse((self.kit / "career" / "applications").exists(), "also after a refusal under the lock")

    def test_a_marker_that_turns_up_after_the_look_is_never_removed(self):
        """Between the look for a marker and outbox.py's own lock: an old file restored by a backup may belong
        to a command that still runs. outbox.py's other commands would take it for a crashed run's."""
        answer, hold = self.offer(can_install=True), U.hold_outbox
        marker = self.kit / "career" / "applications" / ".outbox.lock"
        marker.parent.mkdir()

        def restored(root):
            marker.write_bytes(b"somebody's")
            os.utime(marker, (0, 0))
            return hold(root)
        with mock.patch.object(U, "hold_outbox", restored):
            self.refused(answer, "was cut off")
        self.assertEqual(marker.read_bytes(), b"somebody's")

    def test_a_folder_that_is_gone_under_the_lock_stops_it(self):
        """The folder went, and the marker in it: nobody is kept out any more."""
        for there_before in (False, True):
            with self.subTest(there_before=there_before):
                self.setUp()
                local = self.kit / "career" / "applications"
                if there_before:
                    local.mkdir()
                answer, check = self.offer(can_install=True), U.check_outbox

                def gone(root, held=False):
                    if held:
                        shutil.rmtree(local)
                    return check(root, held)
                with mock.patch.object(U, "check_outbox", gone):
                    self.refused(answer, "cannot be checked")
                self.assertFalse(local.exists())

    def test_a_file_in_the_place_of_the_folder_stops_it(self):
        answer, hold = self.offer(can_install=True), U.hold_outbox
        local = self.kit / "career" / "applications"

        def replaced(root):
            local.write_bytes(b"not a folder")
            return hold(root)
        with mock.patch.object(U, "hold_outbox", replaced):
            self.refused(answer, "cannot be checked")
        self.assertEqual(local.read_bytes(), b"not a folder")
        self.assertFalse(self.run_kit("--check", "--now")["can_install"])

    def test_another_name_for_the_same_folder_is_not_another_folder(self):
        """Only a folder with a lock of its own is refused, not the same folder under a second name."""
        first = self.application("sent").parent
        link(self, first.with_name("second"), first)
        other = self.kit.parent / "another name"
        link(self, other, self.kit / "career")
        found = U.outbox().writable_folders(other / "applications")
        self.assertEqual([path.name for path in found], [first.name, "second"])

    def test_a_send_log_nested_too_deep_gives_one_answer(self):
        answer = self.offer(can_install=True)
        self.application("sent").write_text("[" * 200_000, encoding="utf-8")
        self.refused(answer, "cannot be read")
        shown = self.run_kit("--check", "--now")
        self.assertEqual((shown["can_install"], shown["why_not"]), (False, U.UNREADABLE))

    def test_outbox_is_loaded_once_for_a_command_and_leaves_nothing_behind(self):
        self.application("sent")
        answer, find, loaded = self.offer(can_install=True), U.importlib.util.spec_from_file_location, []

        def counted(name, path, *args, **kw):
            loaded.append(Path(path))
            return find(name, path, *args, **kw)
        before = sys.path[:]
        with mock.patch.object(U.importlib.util, "spec_from_file_location", counted):
            self.assertEqual(self.install(answer)["state"], "installed")
        self.assertEqual(loaded, [U.OUTBOX])
        self.assertEqual(sys.path, before)

    def test_a_file_that_is_not_this_versions_outbox_gives_one_answer(self):
        """An empty or older outbox.py: one JSON with the reason, no traceback - with or without applications."""
        for with_application in (False, True):
            with self.subTest(with_application=with_application):
                self.setUp()
                if with_application:
                    self.application("sent")
                for text in ("", "def read_log(folder): return {}\nclass Lock: pass\nBroken = 'no class'\n",
                             "import sys\nsys.exit('refused')\n", "print('noise')\nraise RuntimeError('x')\n"):
                    module, said = write(self.kit.parent, "not_outbox.py", text), io.StringIO()
                    with mock.patch.object(U, "OUTBOX", module), contextlib.redirect_stderr(said):
                        answer = self.run_kit("--check", "--now")     # what the file prints is not in our JSON
                    self.assertEqual((answer["state"], answer["can_install"], answer["offer"]), ("available", False, ""))
                    self.assertIn("does not load", answer["why_not"])
                    self.assertEqual("noise" in said.getvalue(), "noise" in text)
        parts = {"writable_folders": "def writable_folders(root): return []\n", "read_log": "def read_log(folder): return {}\n",
                 "read_marker": "def read_marker(path): return b''\n", "Lock": "class Lock: pass\n",
                 "Broken": "class Broken(Exception): pass\n"}
        for missing in ("nothing", *parts):       # each part that is used has to be there
            with self.subTest(missing=missing):
                text = "".join(part for name, part in parts.items() if name != missing)
                with mock.patch.object(U, "OUTBOX", write(self.kit.parent, f"without_{missing}.py", text)):
                    if missing == "nothing":
                        U.outbox()
                    else:
                        self.assertRaisesRegex(U.Stop, "does not load", U.outbox)

    def test_without_outbox_nothing_is_installed_even_with_no_application(self):
        """The lock is outbox.py's own: without the script nobody is kept out."""
        answer = self.offer(can_install=True)
        self.assertFalse((self.kit / "career" / "applications").exists())
        with mock.patch.object(U, "OUTBOX", self.kit / "no-such.py"):
            self.refused(answer, "does not load")
        self.assertFalse((self.kit / "career" / "applications").exists())

    def test_a_long_look_under_the_lock_ends_before_a_file_changes(self):
        """outbox.py's other commands take a marker older than ten minutes for a crashed run's. So the age of
        ours at the first changed file has a limit that leaves room for the merge and the looks after it: with
        all the time that git may take there, and half a minute more, outbox.py's lock still keeps the others
        out. The age is read as they read it, from the file's own time: a slow look, a computer that slept and a
        disk with a slow clock count. A clock that is ahead, a server's for example, makes the marker younger,
        and that is no reason to stop."""
        limits, run = [], U.subprocess.run
        folder = self.kit / "career" / "applications"

        def timed(command, **kw):
            limits.append((command, kw["timeout"]))
            return run(command, **kw)
        with mock.patch.object(U.subprocess, "run", timed):
            self.install(self.offer(can_install=True))
        merge = next(n for n, (command, _) in enumerate(limits) if "merge" in command)
        longest = time.time() - U.HOLD - sum(limit for _, limit in limits[merge:]) - 30
        os.utime(write(folder, ".outbox.lock", ""), (longest, longest))
        with self.assertRaises(SystemExit, msg="an ordinary command takes the lock of an installation that still runs"):
            U.outbox().Lock(folder).__enter__()
        for seconds, state, kept in ((U.HOLD, "refused", True), (U.HOLD - 30, "installed", True),
                                     (-3600, "installed", True), (U.HOLD, "refused", False)):
            with self.subTest(seconds=seconds, kept=kept):      # kept open, or its path is asked for its time as on Windows
                self.setUp()
                answer, check, box = self.offer(can_install=True), U.check_outbox, U.outbox()
                box.Lock.by_id = box.Lock.by_id and kept
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def look(root, held=False):
                    if held:
                        then = time.time() - seconds
                        os.utime(marker, (then, then))
                    return check(root, held)
                with mock.patch.object(U, "check_outbox", look), mock.patch.object(U, "outbox", return_value=box):
                    result = self.install(answer, code=int(state == "refused"))
                self.assertEqual(result["state"], state)
                if state == "refused":
                    self.assertIn("took too long", result["reason"])
                    self.assertEqual(git(self.kit, "rev-parse", "HEAD"), self.old)
                self.assertFalse(marker.parent.exists())

    def test_the_lock_of_an_ordinary_command_is_as_it_was(self):
        """Empty, and removed at the end whatever lies at its place: only a marker with a text looks at itself."""
        folder = self.kit / "career" / "applications"
        folder.mkdir()
        lock = U.outbox().Lock(folder)
        with lock:
            self.assertEqual((folder / ".outbox.lock").read_bytes(), b"")
            self.assertIsNone(lock.held)
            (folder / ".outbox.lock").write_bytes(b"changed by hand")
        self.assertFalse((folder / ".outbox.lock").exists())
        self.assertFalse(lock.displaced)
        with contextlib.redirect_stdout(io.StringIO()) as said, lock:
            (folder / ".outbox.lock").unlink()
        self.assertEqual(said.getvalue(), "", "a file that is gone is in nobody's way")
        more = mock.Mock(side_effect=AssertionError("a call that the lock of 2.16.0 did not make"))
        with mock.patch.multiple(os, write=more, fsync=more, fstat=more, read=more, lstat=more), lock:
            pass

    def test_a_marker_that_cannot_be_written_whole_is_taken_away_again(self):
        """A full disk at the first byte or after four, or a write that goes nowhere: the folder is left as it
        was. A marker with half a text would keep every later try out."""
        for how in ("at once", "after four bytes", "nowhere", "at the sync"):      # the last: how a network disk says it
            with self.subTest(how=how):
                self.setUp()
                answer, write_fd, fsync, close_fd, open_fd = self.offer(can_install=True), os.write, os.fsync, os.close, os.open
                marker, ours, calls, still_open = self.kit / "career" / "applications" / ".outbox.lock", [], [], []

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        still_open.append(fd)
                    return fd

                def full(fd, data):
                    if data.startswith(b"kit_update.py "):
                        ours.append(fd)
                    if fd not in ours or how == "at the sync":
                        return write_fd(fd, data)
                    calls.append(data)
                    if how == "nowhere":
                        self.assertLess(len(calls), 5, "a write that goes nowhere has to end")
                        return 0
                    if how == "after four bytes" and len(calls) == 1:
                        return write_fd(fd, data[:4])
                    raise OSError(errno.ENOSPC, "no space left on device")

                def synced(fd):
                    fsync(fd)
                    if fd in ours and not calls:      # told once: a second sync would find nothing left to write
                        calls.append(fd)
                        raise OSError(errno.ENOSPC, "the server has no room for it")

                def close(fd):
                    close_fd(fd)
                    if fd in still_open:
                        still_open.remove(fd)
                with mock.patch.object(os, "write", full), mock.patch.object(os, "fsync", synced), \
                        mock.patch.object(os, "close", close), mock.patch.object(os, "open", opened):
                    self.refused(answer, "could not be made")
                self.assertTrue(ours, "the text was tried")
                self.assertEqual(still_open, [], "and no descriptor stays open")
                self.assertFalse(marker.parent.exists(), "neither the marker nor the folder made for it")
                self.assertTrue(self.run_kit("--check", "--now")["can_install"])

    def test_a_disk_that_knows_no_sync_gets_the_new_version_too(self):
        """Some shared folders refuse the call itself. That says nothing about the text, and the text is read again
        before git changes a file."""
        for number in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP):
            with self.subTest(number=number):
                self.setUp()
                answer = self.offer(can_install=True)
                with mock.patch.object(os, "fsync", side_effect=OSError(number, "not on this disk")) as asked:
                    self.assertEqual(self.install(answer)["state"], "installed")
                self.assertTrue(asked.called)

    def test_a_folder_that_takes_no_lock_file_is_told_as_that(self):
        answer, open_fd = self.offer(can_install=True), os.open

        def read_only(path, flags, *args, **kw):
            if Path(path).name == ".outbox.lock":
                raise PermissionError(errno.EACCES, "a read-only folder")
            return open_fd(path, flags, *args, **kw)
        with mock.patch.object(os, "open", read_only):
            self.refused(answer, "could not be made")
        self.assertFalse((self.kit / "career" / "applications").exists())

    def test_a_marker_that_the_system_cannot_describe_is_a_lock_all_the_same(self):
        """os.fstat fails for it on some disks. The installation goes on as it did before the marker had a text:
        only a text that failed could not be taken away again there."""
        answer, open_fd, fstat, markers = self.offer(can_install=True), os.open, os.fstat, []
        marker = self.kit / "career" / "applications" / ".outbox.lock"

        def opened(path, flags, *args, **kw):
            fd = open_fd(path, flags, *args, **kw)
            if Path(path).name == ".outbox.lock":
                markers.append(fd)
            return fd

        def no_file_id(fd, *args, **kw):
            if fd in markers:
                raise OSError(errno.EINVAL, "no file ID on this disk")
            return fstat(fd, *args, **kw)
        with mock.patch.object(os, "open", opened), mock.patch.object(os, "fstat", no_file_id):
            done, seen = self.install_while(answer, marker.read_bytes)
        self.assertEqual(done["state"], "installed")
        self.assertTrue(markers)
        self.assertRegex(seen[0].decode("ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z")
        self.assertFalse(marker.parent.exists())

    def test_a_disk_that_numbers_a_file_only_with_its_first_byte(self):
        """FAT and exFAT under macOS: an empty file has one ID and gets another with its first byte. A marker that is
        kept open is asked again each time. Where its ID is only noted down (Windows), that has to happen when
        the writing is over: noted at the making, a marker whose text failed after some bytes would stay."""
        for how, kept in [(how, kept) for how in ("whole", "after four bytes") for kept in (True, False)]:
            with self.subTest(how=how, kept=kept):    # kept open, or its ID noted down as on Windows
                self.setUp()
                answer, open_fd, fstat, write_fd = self.offer(can_install=True), os.open, os.fstat, os.write
                marker, ours, loader = self.kit / "career" / "applications" / ".outbox.lock", [], U.outbox
                known = os.name == "posix" and kept   # a copy is known for another file there

                def outbox():
                    box = loader()
                    if not kept:
                        box.Lock.by_id = False
                    return box

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        ours.append(fd)
                    return fd

                def numbered(fd, *args, **kw):
                    info = fstat(fd, *args, **kw)     # what such a disk says of a file without a byte
                    return with_id(info, 2 ** 64 - 10) if fd in ours and not info.st_size else info

                def full(fd, data):
                    if how == "after four bytes" and fd in ours and len(data) > 4:
                        write_fd(fd, data[:4])
                        raise OSError(errno.ENOSPC, "no space left on device")
                    return write_fd(fd, data)
                with mock.patch.object(os, "open", opened), mock.patch.object(os, "fstat", numbered), \
                        mock.patch.object(os, "write", full), mock.patch.object(U, "outbox", outbox):
                    if how == "whole":
                        done, _ = self.install_while(answer, lambda: self.put_a_copy(marker))
                        self.assertEqual(done["state"], "installed")
                        self.assertEqual(done["do"].endswith(U.LOST), known, "the copy is known there")
                        self.assertEqual(marker.exists(), known)
                    else:
                        self.refused(answer, "could not be made")
                        self.assertFalse(marker.parent.exists(), "neither the marker nor the folder made for it")

    def test_a_marker_text_that_goes_out_in_pieces_is_whole(self):
        answer, write_fd, pieces = self.offer(can_install=True), os.write, []
        marker = self.kit / "career" / "applications" / ".outbox.lock"

        def in_pieces(fd, data):
            if data.startswith(b"kit_update.py ") or pieces and fd == pieces[0][0]:
                pieces.append((fd, data[:7]))
                return write_fd(fd, data[:7])
            return write_fd(fd, data)
        with mock.patch.object(os, "write", in_pieces):
            done, seen = self.install_while(answer, marker.read_bytes)
        self.assertEqual(done["state"], "installed")
        self.assertGreater(len(pieces), 3)
        self.assertEqual(seen, [b"".join(piece for _, piece in pieces)])
        self.assertRegex(seen[0].decode("ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z")
        self.assertFalse(marker.parent.exists())

    @unittest.skipIf(os.name == "nt", "a file that is open is not replaced there")
    def test_a_marker_that_failed_takes_no_other_file_with_it(self):
        """What lies at the marker's place when its text fails is another command's, made in that very moment:
        the file is known by itself, not by its place or by what it says."""
        answer, write_fd = self.offer(can_install=True), os.write
        marker = self.kit / "career" / "applications" / ".outbox.lock"

        def replaced(fd, data):
            if data.startswith(b"kit_update.py "):
                marker.unlink()
                marker.write_bytes(b"")               # as outbox.py makes it
                raise OSError(errno.ENOSPC, "no space left on device")
            return write_fd(fd, data)
        with mock.patch.object(os, "write", replaced):
            self.refused(answer, "could not be made")
        self.assertEqual(marker.read_bytes(), b"")

    def test_where_the_id_is_only_noted_down_it_still_tells_another_file(self):
        """Windows, after a text that failed: the ID of the file that was made is all there is."""
        folder = self.kit / "career" / "applications"
        lock, mine = U.outbox().Lock(folder), write(folder, ".outbox.lock", "")
        lock.by_id, made, other = False, os.stat(mine), write(folder, "other", "")
        self.assertTrue(lock.made_here(made))
        os.replace(other, mine)
        self.assertFalse(lock.made_here(made))

    def test_a_marker_that_another_command_took_just_before_the_exit_stays(self):
        """outbox.py's own exit looks at what the marker says right before it removes it. A computer that slept
        just there, and a command that then took the old marker for a crashed run's, loses nothing."""
        self.application("sent")
        answer, release, peers = self.offer(can_install=True), U.Hold.release, []
        marker = self.kit / "career" / "applications" / ".outbox.lock"

        def slept(hold):
            lock = type(hold.guard)
            leave = lock.__exit__

            def just_before(guard, *args):
                if guard is hold.guard and not peers:
                    os.utime(marker, (0, 0))          # as old as a crashed run's
                    peers.append(lock(marker.parent))
                    peers[0].__enter__()              # outbox.py's own recovery takes it
                return leave(guard, *args)
            with mock.patch.object(lock, "__exit__", just_before):
                return release(hold)
        with mock.patch.object(U.Hold, "release", slept):
            done = self.install(answer)
        self.assertEqual(done["state"], "installed")
        self.assertTrue(peers)
        self.assertEqual(marker.read_bytes(), b"", "the other command's marker stays")
        self.assertIn("lock file for applications was changed", done["do"])

    def test_a_refusal_names_a_lock_file_that_stays(self):
        """Before git changed anything: the refusal also says what will be in the way of the next try - whether
        it was a reason of our own, a git check that took too long, or an error nobody foresaw."""
        for failure, words in ((U.Stop("It changed under the lock."), ["It changed under the lock."]),
                               (subprocess.TimeoutExpired("git", 8), ["cannot be used."]),
                               (RuntimeError("a detail nobody may see"), ["cannot be used.", "RuntimeError"])):
            with self.subTest(failure=type(failure).__name__):
                self.setUp()
                answer, unlink = self.offer(can_install=True), Path.unlink
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def open_elsewhere(this, *args, **kw):
                    if this == marker:
                        raise PermissionError("open elsewhere")
                    return unlink(this, *args, **kw)
                with mock.patch.object(Path, "unlink", open_elsewhere), contextlib.redirect_stderr(io.StringIO()), \
                        mock.patch.object(U, "checkout", side_effect=[self.old, failure]):
                    result = self.refused(answer, ".outbox.lock could not be checked or removed either")
                for word in words:
                    self.assertIn(word, result["reason"])
                self.assertEqual("RuntimeError" in result["reason"], isinstance(failure, RuntimeError))
                self.assertNotIn("detail", json.dumps(result))
                self.assertTrue(marker.exists())
                self.assertIn("installation of a new version", self.run_kit("--check", "--now")["why_not"])

    def test_not_finished_also_says_what_became_of_the_lock(self):
        """git may have changed files, and the lock was another command's by the end, or would not come off."""
        cases = [("another's", "lock file for applications was changed"),
                 ("stuck", ".outbox.lock could not be checked or removed either")]
        if os.name == "posix":                        # there a copy of the marker is known for another file
            cases.append(("a copy", "lock file for applications was changed"))
        for became, word in cases:
            with self.subTest(became=became):
                self.setUp()
                self.application("sent")
                answer, run, unlink = self.offer(can_install=True), U.git, Path.unlink
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def end_not_seen(root, *args, **kw):
                    value = run(root, *args, **kw)
                    if args[0] == "merge":
                        if became == "another's":
                            marker.unlink()
                            marker.write_bytes(b"")       # as outbox.py makes it
                        elif became == "a copy":
                            self.put_a_copy(marker)
                        raise subprocess.TimeoutExpired("git", 60)
                    return value

                def open_elsewhere(this, *args, **kw):
                    if became == "stuck" and this == marker:
                        raise PermissionError("open elsewhere")
                    return unlink(this, *args, **kw)
                with mock.patch.object(U, "git", end_not_seen), mock.patch.object(Path, "unlink", open_elsewhere), \
                        contextlib.redirect_stderr(io.StringIO()):
                    result = self.install(answer, code=1)
                self.assertIn(f"The version before was commit {self.old[:12]}.", result["reason"])
                self.assertIn(word, result["reason"])
                self.assertIn("Show them git status", result["do"])
                self.assertEqual(marker.read_bytes()[:14], b"" if became == "another's" else b"kit_update.py ")

    def test_a_folder_that_is_no_folder_at_the_end_is_a_lost_lock(self):
        """Nothing is there that could not be removed: the lock is gone with the folder."""
        answer = self.offer(can_install=True)
        local = self.kit / "career" / "applications"

        def replaced():
            shutil.rmtree(local)
            local.write_bytes(b"not a folder")
        done, _ = self.install_while(answer, replaced)
        self.assertEqual(done["state"], "installed")
        self.assertIn("lock file for applications was changed", done["do"])
        self.assertNotIn("could not be", done["do"])
        self.assertEqual(local.read_bytes(), b"not a folder")

    def test_a_lock_that_is_taken_away_during_the_last_look_stops_it(self):
        """outbox.py's own message tells a user to delete the lock file when no command runs. And a file that
        is still the one we made, with another text in it, is no lock of ours either. The look at the lock file
        is the very last one: it sees what happened while the clone and the send logs were looked at."""
        for how in ("gone while the logs are looked at", "gone while the clone is looked at",
                    "the same file says something else"):
            with self.subTest(how=how):
                self.setUp()
                answer, check, checkout = self.offer(can_install=True), U.check_outbox, U.checkout
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def clone(root):
                    result = checkout(root)
                    if how.endswith("clone is looked at") and marker.exists():    # the look under the lock
                        marker.unlink()
                    return result

                def look(root, held=False):
                    result = check(root, held)
                    if held and how.endswith("logs are looked at"):
                        marker.unlink()
                    elif held and how.startswith("the same file"):
                        marker.write_bytes(b"put back by hand")       # written into the file that is there
                    return result
                with mock.patch.object(U, "check_outbox", look), mock.patch.object(U, "checkout", clone):
                    result = self.refused(answer, "was changed")
                self.assertEqual(result["reason"], CHANGED,
                                 "no more of the lock than that: nothing was changed while it was away")
                self.assertEqual(marker.exists(), how.startswith("the same file"), "a file that is not ours stays")

    def test_only_the_installations_own_lock_file_is_removed(self):
        """Ours was deleted while git changed the files. What lies there at the end - a command's marker,
        nothing, or the marker of another installation - stays as it is, and the answer says that the lock
        did not hold. So does the file we made once it says something else: the text counts, not the file alone."""
        other = b"kit_update.py " + b"f" * 32
        for theirs, how in ((b"", "a new file"), (None, "a new file"), (other, "a new file"), (other, "the same file")):
            with self.subTest(theirs=theirs, how=how):
                self.setUp()
                self.application("sent")
                answer = self.offer(can_install=True)
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def taken_away():
                    self.assertTrue(marker.read_text(encoding="ascii").startswith("kit_update.py "))
                    if how == "a new file":
                        marker.unlink()
                    if theirs is not None:
                        marker.write_bytes(theirs)        # as outbox.py makes it; or written into the file we made
                done, _ = self.install_while(answer, taken_away)
                self.assertEqual(done["state"], "installed")
                self.assertIn("lock file for applications was changed", done["do"])
                self.assertEqual(marker.read_bytes() if marker.exists() else None, theirs)

    def put_a_copy(self, marker, how="moved over it"):
        """A copy at the marker's place, as a restore or a sync program puts one: it says what the marker says
        and has its time, and it is another file. Moved over the marker, so that the place is never empty - or
        written anew after the marker was deleted, when a disk may give it the marker's own ID (FAT, ext4)."""
        copy, info, text = marker.with_name(".outbox.lock.restored"), marker.stat(), marker.read_bytes()
        if how == "moved over it":
            copy.write_bytes(text)
            for attempt in range(6):
                try:
                    os.replace(copy, marker)
                    break
                except PermissionError:           # Windows: a scanner has one of the two open for a moment
                    if attempt == 5:
                        raise
                    time.sleep(0.3)
        else:
            marker.unlink()
            marker.write_bytes(text)
        os.utime(marker, ns=(info.st_atime_ns, info.st_mtime_ns))

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_copy_of_the_lock_file_before_git_changes_a_file_stops_it(self):
        """It says what ours says, so only the file itself tells. The installation stops, the copy stays, and
        the next look names it as a lock file that an installation may have left."""
        for how in ("moved over it", "written anew after a delete"):
            with self.subTest(how=how):
                self.setUp()
                answer, check = self.offer(can_install=True), U.check_outbox
                marker = self.kit / "career" / "applications" / ".outbox.lock"

                def look(root, held=False):
                    result = check(root, held)
                    if held:
                        self.put_a_copy(marker, how)
                    return result
                with mock.patch.object(U, "check_outbox", look):
                    result = self.refused(answer, "was changed")
                self.assertEqual(result["reason"], CHANGED)
                self.assertRegex(marker.read_text(encoding="ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z")
                self.assertEqual(self.run_kit("--check", "--now")["why_not"], U.CUT)

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_copy_of_the_lock_file_while_files_change_stays_and_is_told(self):
        """Whatever put it there, the file we made is gone. The copy is not ours to remove, and the answer says
        that the lock did not hold - not that a file could not be removed."""
        for how in ("moved over it", "written anew after a delete"):
            with self.subTest(how=how):
                self.setUp()
                self.application("sent")
                answer = self.offer(can_install=True)
                marker = self.kit / "career" / "applications" / ".outbox.lock"
                done, _ = self.install_while(answer, lambda: self.put_a_copy(marker, how))
                self.assertEqual(done["state"], "installed")
                self.assertTrue(done["do"].endswith(U.LOST), done["do"])
                self.assertNotIn("could not be", done["do"])
                self.assertRegex(marker.read_text(encoding="ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z")

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_the_lock_file_is_kept_open_for_as_long_as_the_lock_is_held(self):
        """That is what makes its ID its own: a disk gives the ID of a deleted file to the next one. From the
        making of the marker until the lock is given back there is a descriptor of that very file open at
        every moment - also after a refusal, and when a copy takes its place as soon as the text is out: what
        is kept is the marker, not the copy. At the end none is open."""
        for how in ("an installation", "a refusal", "a copy right after the text"):
            with self.subTest(how=how):
                self.setUp()
                answer, hold_outbox = self.offer(can_install=True), U.hold_outbox
                open_fd, close_fd, fsync = os.open, os.close, os.fsync
                marker, holds, seen = self.kit / "career" / "applications" / ".outbox.lock", [], []
                made, still_open, how_many = [], [], []       # descriptors of the file that was made, as they come and go

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        if flags & os.O_CREAT:
                            made.append(os.fstat(fd))
                        if os.path.samestat(os.fstat(fd), made[0]):
                            still_open.append(fd)
                            how_many.append(len(still_open))
                    return fd

                def closed(fd):
                    close_fd(fd)
                    if fd in still_open:
                        still_open.remove(fd)
                        how_many.append(len(still_open))

                def synced(fd):
                    fsync(fd)
                    if fd in still_open and how.startswith("a copy"):
                        self.put_a_copy(marker)

                @contextlib.contextmanager
                def watched(root):
                    with hold_outbox(root) as hold:
                        holds.append(hold)
                        kept = os.fstat(hold.guard.held)
                        seen.append([os.path.samestat(kept, made[0]), os.path.samestat(kept, marker.lstat())])
                        if how == "a refusal":
                            raise U.Stop("It changed under the lock.")
                        yield hold
                with mock.patch.object(U, "hold_outbox", watched), mock.patch.object(os, "close", closed), \
                        mock.patch.object(os, "fsync", synced), mock.patch.object(os, "open", opened):
                    result = self.install(answer, code=int(how != "an installation"))
                self.assertEqual(result["state"], "installed" if how == "an installation" else "refused")
                self.assertEqual(seen, [[True, not how.startswith("a copy")]], "the file that was made, wherever it lies")
                self.assertIsNone(holds[0].guard.held)
                self.assertNotIn("Also tell them", result.get("do", ""))
                if how.startswith("a copy"):
                    self.assertIn("was changed", result["reason"])
                    self.assertEqual(git(self.kit, "rev-parse", "HEAD"), self.old)
                    self.assertEqual(marker.read_bytes(), holds[0].text.encode("ascii"), "the copy stays")
                else:
                    self.assertFalse(marker.parent.exists(), "the installer removed its own marker")
                self.assertNotIn(0, how_many[:-1], "never a moment without an open marker")
                self.assertEqual(how_many[-1], 0, "and none is left open")

    def a_socket_at(self, path):
        """A socket file at `path`. Its name may be too long for the system, so it is made under a short one."""
        short = self.kit.parent / "s"
        with socket.socket(socket.AF_UNIX) as made:
            made.bind(str(short))
        os.replace(short, path)

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_file_that_takes_the_place_while_the_lock_is_taken_stops_it(self):
        """A restore or sync program can put its copy there as soon as the text is out - or take the marker away
        then and put the copy a moment later, with nothing, a link, a socket or no folder at the place
        meanwhile; or put a copy that nobody can read until it gets its rights. The copy is never taken for
        the marker. Nor does a pipe there hold the command up. The installation stops, what lies there stays,
        and no descriptor stays open. One case of each kind, through the whole command; LockUnderFire has
        every moment."""
        cases = {                                     # what happens when the text is out, and what comes under the lock
            "a copy moved over it": ("copy", None), "a copy written anew": ("anew", None),
            "deleted, a copy later": ("gone", "anew"), "a link, a copy later": ("link", "anew"),
            "a socket, a copy later": ("socket", "anew"), "no folder, the folder and a copy later": ("no folder", "folder"),
            "a pipe": ("pipe", None), "a link to a pipe": ("link to a pipe", None), "a folder": ("folder", None)}
        if os.geteuid():                              # root reads a file of mode 0
            cases["a copy without rights, its rights later"] = ("no rights", "rights")
        left = {"pipe": stat.S_ISFIFO, "link to a pipe": stat.S_ISLNK, "folder": stat.S_ISDIR}
        for how, (what, later) in cases.items():
            with self.subTest(how=how):
                self.setUp()
                answer, check = self.offer(can_install=True), U.check_outbox
                open_fd, close_fd, fsync = os.open, os.close, os.fsync
                marker, made, text, still_open = self.kit / "career" / "applications" / ".outbox.lock", [], [], []
                away = marker.parent.with_name("applications.away")

                def put(what):
                    if what == "copy":
                        return self.put_a_copy(marker)
                    if what == "no rights":
                        self.put_a_copy(marker)
                        return os.chmod(marker, 0)
                    if what == "rights":
                        return os.chmod(marker, 0o600)
                    if what == "no folder":
                        os.rename(marker.parent, away)
                        return marker.parent.write_bytes(b"no folder")
                    if what == "folder" and later:        # the folder comes back, with a copy in the marker's place
                        marker.parent.unlink()
                        os.rename(away, marker.parent)
                        return self.put_a_copy(marker)
                    marker.unlink(missing_ok=True)
                    if what == "anew":
                        marker.write_bytes(text[0])
                    elif what == "link":
                        marker.symlink_to(write(self.kit.parent, "a-copy-elsewhere", text[0].decode("ascii")))
                    elif what == "socket":
                        self.a_socket_at(marker)
                    elif what == "pipe":
                        os.mkfifo(marker)
                    elif what == "link to a pipe":
                        os.mkfifo(self.kit.parent / "a-pipe-elsewhere")
                        marker.symlink_to(self.kit.parent / "a-pipe-elsewhere")
                    elif what == "folder":
                        marker.mkdir()

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        still_open.append(fd)
                        if flags & os.O_CREAT:
                            made.append(fd)
                    return fd

                def synced(fd):
                    fsync(fd)
                    if fd in made and not text:
                        text.append(marker.read_bytes())
                        put(what)

                def close(fd):
                    if fd in still_open:
                        still_open.remove(fd)
                    return close_fd(fd)

                def look(root, held=False):
                    if held and later:
                        put(later)                    # a moment later: the lock seems to be held by now
                    return check(root, held)
                with mock.patch.object(os, "open", opened), mock.patch.object(os, "close", close), \
                        mock.patch.object(os, "fsync", synced), mock.patch.object(U, "check_outbox", look), in_time():
                    result = self.refused(answer, "was changed")
                self.assertEqual(result["reason"], CHANGED)
                self.assertEqual(still_open, [], "no descriptor stays open")
                if what in left and not later:
                    self.assertTrue(left[what](os.lstat(marker).st_mode), "what took the marker's place stays")
                    self.assertEqual(self.run_kit("--check", "--now")["why_not"], U.BUSY)
                else:
                    self.assertEqual(marker.read_bytes(), text[0], "the copy stays")
                    self.assertEqual(self.run_kit("--check", "--now")["why_not"], U.CUT)

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_the_id_of_the_marker_never_goes_to_another_file_while_it_counts(self):
        """FAT under macOS, ext4: a file that is made right after a delete gets the ID of the deleted one - unless
        somebody still has the deleted file open. Made up here for any disk: the marker is deleted and
        another file written in its place as soon as the descriptor that made it is closed - which must not
        come before the marker is given back - and else under the lock. A copy would count as the marker with
        that ID, and after a text that failed another installation's marker would be taken away."""
        other = b"kit_update.py " + b"f" * 32
        for how in ("a copy", "another installation's when the text failed"):
            with self.subTest(how=how):
                self.setUp()
                answer, check, write_fd = self.offer(can_install=True), U.check_outbox, os.write
                open_fd, close_fd, fstat, lstat = os.open, os.close, os.fstat, Path.lstat
                marker, put, ids = self.kit / "career" / "applications" / ".outbox.lock", [], {}
                made, open_now = [], []               # the file that was made, and its descriptors

                def replace():
                    put.append(marker.read_bytes() if how == "a copy" else other)
                    marker.unlink()
                    marker.write_bytes(put[0])
                    if not open_now:                  # nobody has the old file open: its ID goes to the new one
                        ids[lstat(marker).st_dev, lstat(marker).st_ino] = made[0]

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        if flags & os.O_CREAT:
                            made.append(fstat(fd))
                        if os.path.samestat(fstat(fd), made[0]):
                            open_now.append(fd)
                    return fd

                def closed(fd):
                    close_fd(fd)
                    if fd in open_now:
                        first = fd == open_now[0]
                        open_now.remove(fd)
                        if first and not put and marker.exists():
                            replace()

                def shown(info):                      # made in the same moment, too: FAT tells that in steps of two seconds
                    old = ids.get((info.st_dev, info.st_ino))
                    return with_id(info, old.st_ino, getattr(old, "st_birthtime", None)) if old else info

                def full(fd, data):
                    if how != "a copy" and data.startswith(b"kit_update.py "):
                        write_fd(fd, data[:4])
                        raise OSError(errno.ENOSPC, "no space left on device")
                    return write_fd(fd, data)

                def look(root, held=False):
                    if held and not put:
                        replace()
                    return check(root, held)
                with mock.patch.object(os, "open", opened), mock.patch.object(os, "close", closed), \
                        mock.patch.object(os, "fstat", lambda fd, *args, **kw: shown(fstat(fd, *args, **kw))), \
                        mock.patch.object(Path, "lstat", lambda this, *args, **kw: shown(lstat(this, *args, **kw))), \
                        mock.patch.object(os, "write", full), mock.patch.object(U, "check_outbox", look):
                    self.refused(answer, "was changed" if how == "a copy" else "could not be made")
                self.assertTrue(put or how != "a copy")
                self.assertEqual(marker.exists(), bool(put), "the file that is not the installation's stays")

    def test_each_test_gets_outbox_as_nobody_changed_it(self):
        """A test may change the outbox.py it loaded - Lock.by_id = False, as on Windows. kit_update keeps that
        module for one command, and only main() would load it anew: setUp does it for the next test."""
        box = U.outbox()
        self.setUp()
        self.assertIsNot(U.outbox(), box)

    def test_a_stop_by_the_user_while_the_marker_is_written_leaves_nothing_open(self):
        """Ctrl-C is no failed text: nothing is taken away. But the marker that is kept open is closed, and an
        error of that closing does not take the place of the user's stop."""
        folder, open_fd, close_fd, still_open = self.kit / "career" / "applications", os.open, os.close, []
        folder.mkdir()
        lock = U.outbox().Lock(folder)

        def opened(path, flags, *args, **kw):
            fd = open_fd(path, flags, *args, **kw)
            if Path(path).name == ".outbox.lock":
                still_open.append(fd)
            return fd

        def close(fd):
            close_fd(fd)
            if fd in still_open:
                still_open.remove(fd)
                if lock.by_id:                        # elsewhere it is closed as a marker always was
                    raise OSError(errno.EIO, "an error at the closing")
        with mock.patch.object(os, "open", opened), mock.patch.object(os, "close", close), \
                mock.patch.object(os, "write", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            lock.__enter__(recover=False, text="kit_update.py " + "0" * 32)
        self.assertEqual(still_open, [])
        self.assertIsNone(lock.held)
        self.assertEqual((folder / ".outbox.lock").read_bytes(), b"")

    def test_the_reader_of_a_lock_file_waits_for_nothing_and_follows_no_link(self):
        """What lies at a marker's place can change between the look at it and the reading. A text is read up
        to one byte more than a marker may have. On POSIX a folder, a pipe, a socket or a link there says
        nothing: the pipe is not waited for, and the link is not followed to another file's text. A plain
        file that cannot be read is an error, as it was."""
        read, folder = U.outbox().read_marker, self.kit.parent / "reader"
        small, long = write(folder, "small", "kit_update.py " + "0" * 32), write(folder, "long", "x" * 100)
        self.assertEqual(read(small), small.read_bytes())
        self.assertEqual(read(long), b"x" * 65)
        with self.assertRaises(FileNotFoundError):
            read(folder / "none")
        if os.name == "posix":
            (folder / "folder").mkdir()
            (folder / "link").symlink_to(small)
            os.mkfifo(folder / "pipe")
            self.a_socket_at(folder / "socket")
            with in_time():
                self.assertEqual({name: read(folder / name) for name in ("folder", "link", "pipe", "socket")},
                                 dict.fromkeys(("folder", "link", "pipe", "socket"), b""))
            with self.assertRaises(FileNotFoundError):
                read(folder / "none" / "deeper")
            ends = [os.open(folder / "pipe", way | os.O_NONBLOCK) for way in (os.O_RDONLY, os.O_WRONLY)]
            self.addCleanup(lambda: [os.close(end) for end in ends])
            os.write(ends[1], small.read_bytes())
            with mock.patch.object(os, "fstat", side_effect=OSError(errno.EINVAL, "not on this disk")):
                self.assertEqual(read(small), small.read_bytes(), "a disk that does not describe an open file")
                self.assertEqual(read(folder / "pipe"), b"", "what waits in a pipe is somebody else's")
            self.assertEqual(os.read(ends[0], 65), small.read_bytes(), "and still waits there")
            if os.geteuid():                          # root reads a file of mode 0
                os.chmod(small, 0)
                with self.assertRaises(PermissionError):
                    read(small)

    @unittest.skipUnless(os.name == "posix" and os.geteuid(), "there a file of mode 0 cannot be read by its own user")
    def test_a_lock_file_that_cannot_be_read_is_told_by_whose_it_is(self):
        """While git changes the files, or right before the exit reads the text, the marker gets mode 0, or a
        copy with mode 0 takes its place. The installation's own marker that it cannot read is not checked:
        it stays, and the answer says so. A copy is another file, read or not: the lock did not hold, and
        that is what the answer says."""
        words = {"its own marker": "could not be checked or removed",
                 "a copy": "lock file for applications was changed"}
        for what, when in [(what, when) for what in words for when in ("while files change", "at the reading")]:
            with self.subTest(what=what, when=when):
                word = words[what]
                self.setUp()
                self.application("sent")
                answer, box = self.offer(can_install=True), U.outbox()
                marker, read = self.kit / "career" / "applications" / ".outbox.lock", box.read_marker
                merged, now = [], []

                def closed():
                    now.append(True)
                    if what == "a copy":
                        self.put_a_copy(marker)
                    os.chmod(marker, 0)

                def reading(path):
                    if merged and not now:
                        closed()
                    return read(path)
                meanwhile = closed if when == "while files change" else lambda: merged.append(True)
                with mock.patch.object(U, "outbox", return_value=box), mock.patch.object(box, "read_marker", reading), \
                        contextlib.redirect_stderr(io.StringIO()) as said:
                    done, _ = self.install_while(answer, meanwhile)
                self.assertEqual(now, [True])
                self.assertEqual(done["state"], "installed")
                self.assertIn(word, done["do"])
                self.assertEqual("could not be" in done["do"], what == "its own marker")
                self.assertNotIn("note: delete", said.getvalue())
                os.chmod(marker, 0o600)
                self.assertRegex(marker.read_text(encoding="ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z", "it stays")

    @unittest.skipUnless(os.name == "posix", "a pipe, and an opening that does not wait for one")
    def test_a_pipe_a_folder_or_a_link_at_the_lock_files_place_holds_nothing_up(self):
        """Right after the look at the marker and before its text is read, something else takes its place. A
        pipe that is opened the plain way waits for its other end for ever; a link leads to another file's
        text - here a copy of the marker's own, on a disk where only the text counts. Neither happens. It is
        a lock file that changed: a refusal at the last look, the sentence about the lost lock at the end.
        What lies there stays."""
        kinds = {"a pipe": stat.S_ISFIFO, "a folder": stat.S_ISDIR, "a link to a copy": stat.S_ISLNK}
        for what, when in [(what, when) for what in kinds for when in ("at the last look", "at the end")]:
            with self.subTest(what=what, when=when):
                self.setUp()
                self.application("sent")
                answer, loader, check, lstat = self.offer(can_install=True), U.outbox, U.check_outbox, Path.lstat
                marker, now, came = self.kit / "career" / "applications" / ".outbox.lock", [], []

                def outbox():
                    box = loader()
                    if what == "a link to a copy":
                        box.Lock.by_id = False        # the text alone: only the reader keeps the link's text out
                    return box

                def look(root, held=False):
                    result = check(root, held)
                    if held and when == "at the last look":
                        now.append(True)
                    return result

                def looked_at(this, *args, **kw):
                    info = lstat(this, *args, **kw)
                    if this == marker and now and not came:
                        came.append(marker.read_bytes())
                        marker.unlink()
                        if what == "a pipe":
                            os.mkfifo(marker)
                        elif what == "a folder":
                            marker.mkdir()
                        else:
                            marker.symlink_to(write(self.kit.parent, "a-copy-of-the-marker", came[0].decode("ascii")))
                    return info
                with mock.patch.object(U, "outbox", outbox), mock.patch.object(U, "check_outbox", look), \
                        mock.patch.object(Path, "lstat", looked_at), in_time():
                    if when == "at the last look":
                        result = self.refused(answer, "was changed")
                        self.assertEqual(result["reason"], CHANGED)
                    else:
                        done, _ = self.install_while(answer, lambda: now.append(True))
                        self.assertEqual(done["state"], "installed")
                        self.assertTrue(done["do"].endswith(U.LOST), done["do"])
                        self.assertNotIn("could not be", done["do"])
                self.assertRegex(came[0].decode("ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z", "ours when it was looked at")
                self.assertTrue(kinds[what](os.lstat(marker).st_mode), "it stays")

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_file_that_comes_while_the_lock_is_given_back_stays(self):
        """outbox.py's exit reads what the marker says and then removes it. Another command's marker that took
        the place right after the read is seen all the same: the file is asked for once more after it."""
        self.application("sent")
        answer, box = self.offer(can_install=True), U.outbox()
        read = box.read_marker
        marker, merged, came = self.kit / "career" / "applications" / ".outbox.lock", [], []

        def and_then_another(this, *args, **kw):
            data = read(this, *args, **kw)
            if this == marker and merged and not came:
                came.append(data)
                other = marker.with_name(".outbox.lock.other")
                other.write_bytes(b"")                # as outbox.py makes it
                os.replace(other, marker)
            return data
        with mock.patch.object(U, "outbox", return_value=box), mock.patch.object(box, "read_marker", and_then_another):
            done, _ = self.install_while(answer, lambda: merged.append(True))
        self.assertEqual(done["state"], "installed")
        self.assertRegex(came[0].decode("ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z", "ours was read")
        self.assertEqual(marker.read_bytes(), b"", "the other command's marker stays")
        self.assertTrue(done["do"].endswith(U.LOST), done["do"])

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_lock_file_that_goes_right_after_it_was_read_is_a_changed_one(self):
        """Between the look at what the marker says and the look at which file it is: the answer is the one
        for a lock file that changed, not an error of the disk."""
        answer, check, box = self.offer(can_install=True), U.check_outbox, U.outbox()
        read = box.read_marker
        marker, looked = self.kit / "career" / "applications" / ".outbox.lock", []

        def look(root, held=False):
            result = check(root, held)
            if held:
                looked.append(True)
            return result

        def and_then_gone(this, *args, **kw):
            data = read(this, *args, **kw)
            if this == marker and looked == [True]:
                looked.append(data)
                marker.unlink()
            return data
        with mock.patch.object(U, "check_outbox", look), \
                mock.patch.object(U, "outbox", return_value=box), mock.patch.object(box, "read_marker", and_then_gone):
            result = self.refused(answer, "was changed")
        self.assertEqual(result["reason"], CHANGED)
        self.assertRegex(looked[1].decode("ascii"), r"\Akit_update\.py [0-9a-f]{32}\Z", "it was ours when it was read")
        self.assertFalse(marker.parent.exists())

    def test_where_the_system_tells_no_file_from_another_the_text_alone_counts(self):
        """Windows, and a system that does not describe an open file: a copy of the marker cannot be told from
        it there. It counts as ours - it goes at the end, and nothing is said - and an installation goes on as
        anywhere."""
        for how, copy in [(how, copy) for how in ("not asked", "the open file has no ID") for copy in (True, False)]:
            with self.subTest(how=how, copy=copy):
                self.setUp()
                self.application("sent")
                answer, loader, open_fd, fstat = self.offer(can_install=True), U.outbox, os.open, os.fstat
                marker, ours = self.kit / "career" / "applications" / ".outbox.lock", []

                def outbox():
                    box = loader()
                    if how == "not asked":
                        box.Lock.by_id = False        # as it is on Windows
                    return box

                def opened(path, flags, *args, **kw):
                    fd = open_fd(path, flags, *args, **kw)
                    if Path(path).name == ".outbox.lock":
                        ours.append(fd)
                    return fd

                def described(fd, *args, **kw):
                    if fd in ours and how == "the open file has no ID":
                        raise OSError(errno.EINVAL, "no file ID on this disk")
                    return fstat(fd, *args, **kw)
                with mock.patch.object(U, "outbox", outbox), mock.patch.object(os, "open", opened), \
                        mock.patch.object(os, "fstat", described):
                    done, _ = self.install_while(answer, lambda: self.put_a_copy(marker) if copy else None)
                self.assertEqual(done["state"], "installed")
                self.assertNotIn("Also tell them", done["do"])
                self.assertFalse(marker.exists(), "the copy goes as the marker would")

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_disk_that_shows_a_path_another_id_than_the_open_file_gets_no_new_version(self):
        """Made up: nobody has seen such a disk. Nothing shows there that the file at the path is the marker, so
        the installation stops before git changes a file. The marker stays, and the next check names it."""
        self.application("sent")
        answer, open_fd, fstat, ours = self.offer(can_install=True), os.open, os.fstat, []

        def opened(path, flags, *args, **kw):
            fd = open_fd(path, flags, *args, **kw)
            if Path(path).name == ".outbox.lock":
                ours.append(fd)
            return fd

        def described(fd, *args, **kw):
            info = fstat(fd, *args, **kw)             # far off: the next file may have the next ID
            return with_id(info, info.st_ino + 1_000_000) if fd in ours else info
        with mock.patch.object(os, "open", opened), mock.patch.object(os, "fstat", described):
            self.refused(answer, "was changed")
        self.assertTrue(ours)
        self.assertEqual(self.run_kit("--check", "--now")["why_not"], U.CUT)

    @unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
    def test_a_marker_that_comes_back_for_a_moment_does_not_speak_for_a_copy(self):
        """A copy lies there whenever the path is looked at, and the marker itself whenever it is opened: programs
        that put things back while others restore them. However often that is, it is the copy that lies there
        in the end: a changed lock before git changes a file, a lost one at the exit, and the copy stays."""
        for when in ("age", "release"):
            with self.subTest(when=when):
                self.setUp()
                self.application("sent")
                answer, look, open_fd = self.offer(can_install=True), getattr(U.Hold, when), os.open
                marker, came = self.kit / "career" / "applications" / ".outbox.lock", []
                copy, away = marker.with_name("copy"), marker.with_name("away")

                def opened(path, flags, *args, **kw):
                    if path != marker:
                        return open_fd(path, flags, *args, **kw)
                    os.replace(marker, copy)
                    os.replace(away, marker)
                    try:
                        return open_fd(path, flags, *args, **kw)
                    finally:
                        os.replace(marker, away)
                        os.replace(copy, marker)

                def looked(hold):
                    if came:
                        return look(hold)
                    came.append(marker.read_bytes())
                    os.replace(marker, away)
                    marker.write_bytes(came[0])
                    with mock.patch.object(os, "open", opened):
                        return look(hold)
                with mock.patch.object(U.Hold, when, looked):
                    if when == "age":
                        self.refused(answer, "was changed")
                    else:
                        done = self.install(answer)
                        self.assertEqual((done["state"], done["do"].endswith(U.LOST)), ("installed", True))
                self.assertEqual((marker.read_bytes(), away.read_bytes()), (came[0], came[0]), "both files are still there")

    def test_a_lock_file_that_cannot_be_removed_is_told(self):
        """Also when, after that, it cannot even be read any more: outbox.py's exit says that it stayed."""
        for then_unreadable in (False, True):
            with self.subTest(then_unreadable=then_unreadable):
                self.setUp()
                self.application("sent")
                answer, unlink, box = self.offer(can_install=True), Path.unlink, U.outbox()
                read = box.read_marker
                marker, tried = self.kit / "career" / "applications" / ".outbox.lock", []

                def open_elsewhere(this, *args, **kw):
                    if this == marker:
                        tried.append(True)
                        raise PermissionError("open elsewhere")
                    return unlink(this, *args, **kw)

                def unreadable(this, *args, **kw):
                    if this == marker and tried and then_unreadable:
                        raise PermissionError("open elsewhere")
                    return read(this, *args, **kw)
                with mock.patch.object(Path, "unlink", open_elsewhere), \
                        mock.patch.object(U, "outbox", return_value=box), mock.patch.object(box, "read_marker", unreadable), \
                        contextlib.redirect_stderr(io.StringIO()) as said:
                    done = self.install(answer)       # one JSON all the same: outbox.py's note goes elsewhere
                self.assertEqual(done["state"], "installed")
                self.assertIn("could not be checked or removed", done["do"])
                self.assertIn("note: delete", said.getvalue())
                self.assertTrue(marker.read_text(encoding="ascii").startswith("kit_update.py "))

    def test_a_removal_that_failed_is_not_tried_again_on_another_file(self):
        """By then somebody has deleted the marker, and another command has made its own: that one stays."""
        self.application("sent")
        answer, unlink = self.offer(can_install=True), Path.unlink
        marker, tried = self.kit / "career" / "applications" / ".outbox.lock", []

        def open_elsewhere(this, *args, **kw):
            if this == marker and not tried:
                tried.append(True)
                unlink(this)
                this.write_bytes(b"")                 # as outbox.py makes it
                raise PermissionError("open elsewhere")
            return unlink(this, *args, **kw)
        with mock.patch.object(Path, "unlink", open_elsewhere), contextlib.redirect_stderr(io.StringIO()):
            done = self.install(answer)
        self.assertEqual((done["state"], tried), ("installed", [True]))
        self.assertEqual(marker.read_bytes(), b"", "the other command's marker stays")

    def test_a_lock_file_that_cannot_be_looked_at_at_the_end_is_told(self):
        """Whose it is then is not known: it stays, the answer does not pass over it, and outbox.py's note
        "delete ..." is not printed for a file that may be another command's. The second lstat is the last look:
        there is one only where the marker is kept open."""
        for call, first in (("read_marker", 1), ("lstat", 1), ("lstat", 2)):
            if (call, first) == ("lstat", 2) and os.name != "posix":
                continue
            with self.subTest(call=call, first=first):
                self.setUp()
                self.application("sent")
                answer, box = self.offer(can_install=True), U.outbox()
                target = Path if call == "lstat" else box
                real = getattr(target, call)
                marker, merged = self.kit / "career" / "applications" / ".outbox.lock", []

                def open_elsewhere(this, *args, **kw):
                    if this == marker and merged:
                        merged.append(True)
                        if len(merged) > first:
                            raise PermissionError("open elsewhere")
                    return real(this, *args, **kw)
                with mock.patch.object(U, "outbox", return_value=box), \
                        mock.patch.object(target, call, open_elsewhere), contextlib.redirect_stderr(io.StringIO()) as said:
                    done, _ = self.install_while(answer, lambda: merged.append(True))
                self.assertEqual(done["state"], "installed")
                self.assertIn("could not be checked or removed", done["do"])
                self.assertNotIn("note: delete", said.getvalue())
                self.assertTrue(os.path.lexists(marker))

    def test_a_lock_whose_exit_fails_some_other_way_is_told_too(self):
        """Whatever outbox.py's exit does: a marker that is still ours afterwards is not passed over."""
        self.application("sent")
        answer, release = self.offer(can_install=True), U.Hold.release
        marker = self.kit / "career" / "applications" / ".outbox.lock"

        def broken(hold):
            with mock.patch.object(type(hold.guard), "__exit__", side_effect=RuntimeError("a detail nobody may see")):
                return release(hold)
        with mock.patch.object(U.Hold, "release", broken):
            done = self.install(answer)
        self.assertEqual(done["state"], "installed")
        self.assertIn("could not be checked or removed", done["do"])
        self.assertNotIn("detail", json.dumps(done))
        self.assertTrue(marker.read_text(encoding="ascii").startswith("kit_update.py "))

    def test_a_lock_file_that_lies_there_is_told_before_any_offer(self):
        """A cut-off installation's own marker is told as that, with the file to delete: for a user without
        applications no outbox.py command comes that would clear it after ten minutes."""
        marker, own = write(self.kit, "career/applications/.outbox.lock", ""), "kit_update.py " + "0123abcd" * 4
        for text, why in (("", U.BUSY), (own, U.CUT), (own[:-1], U.BUSY), (own + "\n", U.BUSY), (own.upper(), U.BUSY),
                          ("kit_update.py.old put here by hand", U.BUSY), ("\xff\xfe" * 9, U.BUSY)):
            with self.subTest(text=text):
                marker.write_bytes(text.encode("latin-1"))
                shown = self.run_kit("--check", "--now")
                self.assertEqual((shown["state"], shown["can_install"], shown["offer"]), ("available", False, ""))
                self.assertEqual(shown["why_not"], why, "only the exact form is an installation's")
                self.assertEqual(marker.read_bytes(), text.encode("latin-1"))
        self.assertIn("installation of a new version was cut off", U.CUT)
        self.assertIn("career/applications/.outbox.lock", U.CUT)
        self.assertIn("was cut off", U.BUSY)
        marker.unlink()
        self.assertTrue(self.run_kit("--check", "--now")["can_install"])

    def test_a_link_in_a_circle_gives_one_answer(self):
        """Before Python 3.13 a path in a circle is a RuntimeError, not an OSError."""
        local = self.kit / "career" / "applications"
        local.mkdir()
        entry = local / "2026-01-10_northwind_designer"
        link(self, entry, entry)
        answer = self.offer(can_install=False)
        self.assertIn("leads nowhere or in a circle", answer["why_not"])
        entry.unlink()
        local.rmdir()
        link(self, local, local)
        shown = self.run_kit("--check", "--now")
        self.assertEqual((shown["state"], shown["can_install"], shown["offer"]), ("available", False, ""))
        self.assertIn("link", shown["why_not"])

    def test_the_other_folder_may_spell_its_name_with_a_capital(self):
        """outbox.py takes a folder in Applications as it takes one in applications."""
        other = self.kit.parent / "other" / "Applications" / "2026-01-10_northwind_designer"
        other.mkdir(parents=True)
        local = self.kit / "career" / "applications"
        local.mkdir()
        link(self, local / other.name, other)
        self.assertIn("another lock", self.offer(can_install=False)["why_not"])

    def test_a_read_log_that_answers_nonsense_gives_one_answer(self):
        self.application("sent")
        for nonsense in ("{}", "[]", "None"):
            with self.subTest(nonsense=nonsense):
                stub = write(self.kit.parent, "odd_outbox.py",
                             "class Broken(Exception): pass\nclass Lock:\n    def __init__(self, root): pass\n"
                             "def writable_folders(root): return sorted(p for p in root.iterdir() if p.is_dir())\n"
                             "def read_marker(path): raise AssertionError(\"no marker in this fixture\")\n"
                             f"def read_log(folder): return {nonsense}\n")
                with mock.patch.object(U, "OUTBOX", stub):
                    shown = self.run_kit("--check", "--now")
                self.assertEqual((shown["can_install"], shown["why_not"]), (False, U.UNREADABLE))

    def test_a_lock_of_outbox_is_never_removed_however_old(self):
        answer = self.offer()
        busy = write(self.kit, "career/applications/.outbox.lock", "")
        os.utime(busy, (0, 0))
        self.refused(answer, "was cut off")
        self.assertTrue(busy.exists())

    def test_without_outbox_nothing_is_installed(self):
        """Also with an outbox.py from before this version: the two scripts come as a pair, and that one has no
        reader for a lock file."""
        answer = self.offer()
        self.application("sent")
        with mock.patch.object(U, "OUTBOX", self.kit / "no-such.py"):
            self.refused(answer, "does not load")
        older = write(self.kit.parent, "older_outbox.py",
                      "class Broken(Exception): pass\nclass Lock:\n    def __init__(self, root): pass\n"
                      "def writable_folders(root): return []\ndef read_log(folder): return {}\n")
        with mock.patch.object(U, "OUTBOX", older):
            self.refused(answer, "does not load")


@unittest.skipUnless(os.name == "posix", "only there the system is asked which file it is")
class LockUnderFire(unittest.TestCase):
    """While an installation takes outbox.py's lock, looks at it and gives it back, another program can do anything
    at the marker's path, between any two calls. Here it does: after every single call on the marker one event,
    while the lock is taken also two, and in a look every row of files that its calls can find there. There is
    no list of what each has to give, only one rule: what lies at the path when it is asked for the last time
    counts as the marker if, and only if, it is the file that was made.

    The test knows that file by a descriptor of its own. That keeps the file alive, so what a disk does with the ID
    of a deleted file is not seen here: Applications has a disk that gives it away. Cases that break the rule are
    collected, and a test tells the first ten of them.

    macOS has two disks more: FAT, where a file that is emptied while it is open gives its ID to the next one, and
    a network share without IDs, where whatever lies at one path has the same. Only the creation time tells there."""
    EVENTS = {
        "a copy moved over it": "copy", "deleted, and a copy written": "gone copy", "deleted": "gone",
        "moved away, and a copy written": "away copy", "moved away, and a link to it left there": "away link-to-it",
        "moved back": "back", "a link to a copy": "gone link", "a pipe": "gone pipe", "a folder": "gone folder",
        "another command's marker": "gone empty", "a copy without rights": "copy no-rights", "its rights taken": "no-rights",
        "rights given": "rights", "no applications folder": "no-folder", "the applications folder back": "folder-back",
        "a second name": "second-name", **({"emptied, and a copy that gets its ID": "heir"} if BORN else {})}
    AGAIN = {"written again in place": "again"}       # with what it says: harmless, and on some disks a new ID
    DISKS = ("", "a closing that reports an error", "another ID for a path", "an open file is found by its name",
             *(["an ID made from the name"] if BORN else []))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        U.LOADED.clear()
        self.base, self.runs, self.box, self.wrong = Path(tmp.name), 0, U.outbox(), []
        self.real = {name: getattr(os, name) for name in ("open", "close", "write", "read", "fsync", "fstat", "lstat", "stat",
                                                          "dup", "replace")}
        self.lstat, self.unlink = Path.lstat, Path.unlink

    def tearDown(self):
        self.assertFalse(self.wrong, "\n".join([f"{len(self.wrong)} cases, the first are:"] + self.wrong[:10]))

    @contextlib.contextmanager
    def case(self, **what):
        try:
            yield
        except AssertionError as failed:
            calls = " ".join(f"{n}:{name}" for n, name in enumerate(self.names, 1))
            self.wrong.append(f"{what}: {str(failed).splitlines()[0][:200]} (calls: {calls})")

    # ---- what the other program does

    def happen(self, event):
        marker, away, folder = self.marker, self.folder.parent / "away", self.folder
        for step in {**self.EVENTS, **self.AGAIN}[event].split():
            there = os.path.lexists(marker)
            if step == "copy":
                if marker.is_dir():
                    marker.rmdir()
                (folder.parent / "copy").write_bytes(self.text)
                if folder.is_dir():
                    os.replace(folder.parent / "copy", marker)
            elif step == "gone" and there:
                (marker.rmdir if marker.is_dir() and not marker.is_symlink() else lambda: os.unlink(marker))()
            elif step == "away" and there and not away.exists():
                os.replace(marker, away)
            elif step == "back" and away.exists() and folder.is_dir() and not marker.is_dir():
                os.replace(away, marker)
            elif step in ("no-rights", "rights") and there and not marker.is_symlink():
                os.chmod(marker, 0 if step == "no-rights" else 0o700 if marker.is_dir() else 0o600)
            elif step == "second-name" and marker.is_file() and not marker.is_symlink():
                os.link(marker, folder.parent / f"second name {len(self.names)}")
            elif step == "no-folder" and folder.is_dir():
                os.rename(folder, folder.parent / "folder away")
                folder.write_bytes(b"")
            elif step == "folder-back" and folder.is_file():
                os.unlink(folder)
                os.rename(folder.parent / "folder away", folder)
            elif step == "again" and there:
                info, data = self.real["lstat"](marker), marker.read_bytes()
                with open(marker, "wb") as stream:    # cp over it: the same file, emptied and written
                    stream.write(data)
                key = info.st_dev, info.st_ino        # another ID each time
                self.ids[key] = self.ids.get(key, info.st_ino) + 1_000_000
            elif step == "heir" and folder.is_dir() and not marker.is_dir():
                (folder.parent / "copy").write_bytes(self.text)
                own, copy = self.real["fstat"](self.own), self.real["lstat"](folder.parent / "copy")
                key = own.st_dev, own.st_ino
                self.ids[copy.st_dev, copy.st_ino] = self.ids.get(key, own.st_ino)
                self.ids[key] = self.ids.get(key, own.st_ino) + 1_000_000
                os.replace(folder.parent / "copy", marker)
            elif step in ("link-to-it", "link", "pipe", "folder", "empty") and folder.is_dir() and not there:
                if step == "link":
                    (folder.parent / "elsewhere").write_bytes(self.text)
                {"link-to-it": lambda: marker.symlink_to(away), "pipe": lambda: os.mkfifo(marker), "folder": marker.mkdir,
                 "link": lambda: marker.symlink_to(folder.parent / "elsewhere"),
                 "empty": lambda: marker.write_bytes(b"")}[step]()

    def next_file(self):
        """With a row: the file that this call finds at the path, whatever the call before found there. They are
        renamed to it and away from it. One that was removed does not come back."""
        if self.row is None or self.taken is not None:
            return
        file, self.asks = self.row[min(self.asks, len(self.row) - 1)], self.asks + 1
        if file != self.state:
            if self.state != "nothing":
                self.real["replace"](self.marker, self.folder.parent / self.state)
            if file != "nothing":
                self.real["replace"](self.folder.parent / file, self.marker)
            self.state = file

    # ---- every call on the marker, and the disk

    def after(self, mine, name):
        """Every call on the marker comes by here when it is done, however it went."""
        if not mine or self.busy:
            return
        self.names.append(name)
        self.busy = True
        try:
            for event in self.plan.get(len(self.names), ()):
                self.happen(event)
                self.last, self.when = len(self.names), self.when | {self.phase}
                self.another = os.path.lexists(self.marker) and not self.is_the_marker()
        except Exception as slip:                     # a slip of this test: the code under test must not swallow it
            self.slip = slip
        finally:
            self.busy = False

    def hooks(self):
        def on_path(name, real):
            def asked(path, *args, **kw):
                if self.busy:                         # one look may be more than one of these calls inside
                    return real(path, *args, **kw)
                mine = self.at_the_marker(path)
                try:
                    if mine:
                        self.next_file()
                        self.asked = self.is_the_marker()     # what the path is asked for the last time is what counts
                        self.one_error(name)
                    self.busy = True
                    return self.shown(real(path, *args, **kw))
                finally:
                    self.busy = False
                    self.after(mine, name)
            return asked

        def opened(path, flags, *args, **kw):
            mine = self.at_the_marker(path) and not self.busy
            try:
                if mine and self.own is not None:
                    self.next_file()
                    self.one_error("open")
                fd = self.real["open"](path, flags, *args, **kw)
                if mine:
                    self.open_now.append(fd)
                    if flags & os.O_CREAT:
                        self.own, self.wrote = self.real["dup"](fd), fd     # its own: the test knows the file by this one
                    self.asked = os.path.samestat(self.real["fstat"](self.own), self.real["fstat"](fd))
                return fd
            finally:
                self.after(mine, "open")

        def on_descriptor(name):
            def called(fd, *args, **kw):
                mine = fd in self.open_now
                try:
                    if mine and name == "write" and isinstance(self.room, int):
                        self.real["write"](fd, args[0][:self.room])
                        raise OSError(errno.ENOSPC, "no space left on device")
                    if mine and name != "close":
                        self.one_error(name)
                    if mine and name == "fstat":
                        if self.disk == "no answer about an open file":
                            raise OSError(errno.EINVAL, self.disk)
                        if self.disk == "an open file is found by its name" and not self.lies_there(fd):
                            raise OSError((errno.ENOENT, errno.ESTALE)[self.runs % 2], "it has no name any more")
                    value = self.real[name](fd, *args, **kw)
                    if mine and name == "close":
                        self.one_error(name)
                    if fd == self.wrote and (name, self.room) == ("fsync", "at the sync"):
                        raise OSError(errno.EIO, "the server has no room for it")
                    if fd == self.wrote and (name, self.disk) == ("close", "a closing that reports an error"):
                        raise OSError(errno.EIO, self.disk)
                    return self.shown(value, by=fd) if name == "fstat" else value
                finally:
                    if mine and name == "close":
                        self.open_now.remove(fd)
                    self.after(mine, name)
            return called

        def removed(this, *args, **kw):
            if this == self.marker:
                self.taken = self.asked
                self.window = self.last == len(self.names)    # an event between the last look and this: the one that is told
            return self.unlink(this, *args, **kw)
        return [mock.patch.object(Path, "lstat", on_path("lstat", self.lstat)), mock.patch.object(Path, "unlink", removed),
                mock.patch.object(os, "open", opened),
                *(mock.patch.object(os, name, on_path(name, self.real[name])) for name in ("lstat", "stat")),
                *(mock.patch.object(os, name, on_descriptor(name)) for name in ("close", "write", "read", "fsync", "fstat"))]

    def one_error(self, name):
        """`error`: this one call fails, once."""
        if self.error == len(self.names) + 1:
            raise OSError(errno.EIO, f"{name} fails once")

    def shown(self, info, by=None):
        """What the disk says of a file: its ID, the one it has since it was written again or another file was
        emptied, for an open file always another one than for its path, or one and the same for all."""
        ino = self.ids.get((info.st_dev, info.st_ino), info.st_ino)
        if by is not None and self.disk == "another ID for a path":
            ino += 500_000_000
        if self.disk == "an ID made from the name":
            ino = 4711
        # a creation time of its own for each file, some earlier and some later: the real disk may keep whole seconds
        return info if ino == info.st_ino else with_id(info, ino, 1.8e9 + info.st_ino * 7919 % 10 ** 6 / 10 ** 6)

    def at_the_marker(self, path):
        """However the path is written."""
        return not isinstance(path, int) and os.fspath(path) == str(self.marker)

    def lies_there(self, fd):
        try:
            return os.path.samestat(self.real["fstat"](fd), self.real["lstat"](self.marker))
        except (FileNotFoundError, NotADirectoryError):
            return False

    def is_the_marker(self):
        return self.own is not None and self.lies_there(self.own)

    # ---- one lock

    def new(self, plan, room=None, disk="", error=None):
        """plan: {number of the call: the events after it}. room: how many bytes of the text the disk takes before it
        is full, "at the sync" when only that says so. disk: one of DISKS. error: the number of a call that fails."""
        self.runs += 1
        self.folder = self.base / str(self.runs) / "applications"
        self.folder.mkdir(parents=True)
        hold = U.Hold(self.box.Lock(self.folder))
        self.marker, self.text = hold.guard.path, hold.text.encode("ascii")
        self.plan, self.room, self.disk, self.error = plan, room, disk, error
        self.names, self.last, self.busy, self.window, self.slip = [], 0, False, False, None
        self.phase, self.when, self.another = "taking", set(), False
        self.open_now, self.own, self.wrote, self.asked, self.taken, self.ids = [], None, None, None, None, {}
        self.row, self.asks, self.state, self.before = None, 0, "the marker", self.descriptors()
        return hold

    @contextlib.contextmanager
    def watched(self):
        patches = self.hooks()
        for patch in patches:
            patch.start()
        try:
            with in_time(), contextlib.redirect_stderr(io.StringIO()):     # outbox.py's "note: delete ..."
                yield
        finally:
            for patch in reversed(patches):
                patch.stop()
            if self.slip:                             # no OSError: take() reads one as a lock that was not taken
                raise RuntimeError("a slip of this test") from self.slip

    def descriptors(self):
        """All files that this process has open, however they were opened: a duplicate counts too."""
        found = set()
        for fd in map(int, os.listdir("/dev/fd")):
            with contextlib.suppress(OSError):        # the one of this very list is closed again
                self.real["fstat"](fd)
                found.add(fd)
        return found

    def all_closed(self):
        left = self.descriptors() - self.before - {self.own}
        for fd in left | {self.own}:
            self.real["close"](fd)
        self.assertFalse(left, "a descriptor stays open")

    def take(self, plan, **how):
        """Take the lock with these events, and check the rule once the other program is done: a plain, readable file
        lies at the path, a copy if nothing plain does. Gives the number of calls of the taking."""
        hold = self.new(plan, **how)
        try:
            with self.watched():
                hold.guard.__enter__(recover=False, text=hold.text)
            taken = True
        except OSError:
            taken = False
        try:
            if taken:
                self.assertFalse(isinstance(self.room, int), "a text that did not arrive counts as a lock")
                for event in ("the applications folder back", "rights given"):
                    self.happen(event)
                if not self.marker.is_file() or self.marker.is_symlink():
                    self.happen("deleted, and a copy written")
                its_own, there = self.is_the_marker(), os.lstat(self.marker)
                self.assertEqual(hold.age() is not None, its_own, "it counts only if it is the file that was made")
                hold.release()
                stays = os.path.lexists(self.marker) and os.path.samestat(there, os.lstat(self.marker))
                self.assertEqual((stays, hold.note), (False, "") if its_own else (True, U.LOST))
            elif not self.window:
                told = self.disk != "another ID for a path"       # there nothing shows that it is its own
                self.assertFalse(self.is_the_marker() and told, "a marker with half a text goes")
                self.assertTrue(os.path.lexists(self.marker) or not self.another, "another file stays")
        finally:
            self.all_closed()
        return len(self.names)

    def test_one_event_after_any_call_of_the_taking(self):
        for disk in self.DISKS:
            calls = self.take({}, disk=disk)
            self.assertEqual(self.names, ["open", "write", "fsync", "fstat"], "no question at the path while it is taken")
            for event in self.EVENTS:
                for at in range(1, calls + 5):        # an event can make the taking longer
                    with self.case(disk=disk, event=event, at=at):
                        self.take({at: [event]}, disk=disk)

    def test_two_events_after_any_two_calls_of_the_taking(self):
        """A program that needs two steps for its copy, or two programs."""
        first = ("deleted", "a link to a copy", "a copy without rights", "its rights taken", "a copy moved over it",
                 "moved away, and a copy written", "moved away, and a link to it left there")
        second = ("a copy moved over it", "deleted", "moved back", "rights given")
        calls = self.take({})
        for one, two in [(one, two) for one in first for two in second]:
            for at in range(1, calls + 3):
                for then in range(at, calls + 3):
                    with self.case(first=one, at=at, second=two, then=then):
                        self.take({at: [one, two]} if then == at else {at: [one], then: [two]})

    def test_one_event_while_the_text_fails(self):
        """What is taken away then is the marker, never the file that took its place."""
        for room, disk in [(room, disk) for room in (0, 4, "at the sync") for disk in self.DISKS]:
            with self.case(room=room, disk=disk, event="none"):
                self.take({}, room=room, disk=disk)
                self.assertEqual(os.path.lexists(self.marker), disk == "another ID for a path")
            calls = len(self.names)
            for event in self.EVENTS:
                for at in range(1, calls + 3):
                    with self.case(room=room, disk=disk, event=event, at=at):
                        self.take({at: [event]}, room=room, disk=disk)

    def test_a_text_that_fails_where_the_system_says_nothing_about_an_open_file(self):
        """Nothing tells the marker from another file there, so nothing is taken away: not the file that took its
        place, and the marker neither."""
        for event in self.EVENTS:
            for at in range(1, 9):
                with self.case(event=event, at=at):
                    hold = self.new({at: [event]}, room=4, disk="no answer about an open file")
                    with self.watched(), self.assertRaises(OSError):
                        hold.guard.__enter__(recover=False, text=hold.text)
                    self.assertIsNone(self.taken, "something was taken away")
                    self.all_closed()

    def test_one_error_of_any_call_of_the_taking(self):
        """An error says nothing about the disk. Nobody around: the lock is taken, or it is not and the half marker
        goes. A copy moved over the marker later: it never counts."""
        calls = self.take({})
        for error in range(2, calls + 6):
            for plan in ({}, *({at: ["a copy moved over it"]} for at in range(1, calls + 3))):
                with self.case(error=error, plan=plan):
                    self.take(plan, error=error)
            with self.case(error=error, plan="a copy at the end"):
                hold = self.new({}, error=error)
                try:
                    with self.watched():
                        hold.guard.__enter__(recover=False, text=hold.text)
                except OSError:
                    self.all_closed()
                    continue
                self.happen("a copy moved over it")
                try:
                    self.assertIsNone(hold.age(), "a copy counts after an error of the taking")
                    hold.release()
                    self.assertEqual((hold.note, self.marker.exists()), (U.LOST, True))
                finally:
                    self.all_closed()

    def test_one_event_after_any_call_of_the_last_look_and_of_the_exit(self):
        """The same rule there. Its own marker without rights is the one thing more: it counts for the file it is,
        but nobody can read what it says - before the merge that is a changed lock, at the exit it is told as one
        that could not be checked. On a disk with another ID for a path nothing shows that it is its own: it does
        not count, it stays, and it is told as a lost lock."""
        first = self.take({})                         # the last call of the taking
        for event, disk in [(event, disk) for event in self.EVENTS for disk in self.DISKS]:
            self.when, reached = set(), set()
            for at in range(first, 60):
                with self.case(event=event, disk=disk, at=at):
                    hold = self.new({at: [event]}, disk=disk)
                    with self.watched():
                        hold.guard.__enter__(recover=False, text=hold.text)
                        self.phase = "last look"
                        counts = hold.age() is not None
                        self.assertTrue(self.asked or not counts, "another file counts at the last look")
                        self.assertTrue(self.is_the_marker() or not counts or self.last == len(self.names),
                                        "a call after the path was asked for the last time")
                        fits = disk != "another ID for a path"
                        if self.is_the_marker() and os.access(self.marker, os.R_OK):
                            self.assertEqual(counts, fits, "the marker at the last look")
                        self.phase = "exit"
                        hold.release()
                    if self.taken is None:            # nothing was removed
                        self.assertEqual(hold.note, U.STUCK if self.is_the_marker() and fits else U.LOST)
                    else:
                        self.assertTrue(self.taken and fits, "another file lay there when the path was asked for the last time")
                        self.assertNotEqual(hold.note, U.LOST)
                        self.assertTrue(self.window or not self.another or os.path.lexists(self.marker))
                    self.all_closed()
                reached |= self.when
                if not self.last:
                    break                             # no such call any more
            self.assertLessEqual({"last look", "exit"}, reached)

    def test_time_that_passes_in_any_call_of_the_last_look_counts(self):
        """A computer that sleeps, a disk that waits: the age is that of the moment when the look is over. Kept open,
        and by the time of its path as on Windows."""
        for kept in (True, False):
            at, calls = self.take({}), 99
            while at <= calls:
                with self.case(kept=kept, at=at):
                    hold = self.new({})
                    hold.guard.by_id = kept
                    clock = SimpleNamespace(time=lambda: time.time() + (300 if len(self.names) >= at else 0))
                    with self.watched(), mock.patch.object(U, "time", clock):
                        hold.guard.__enter__(recover=False, text=hold.text)
                        age, calls = hold.age(), len(self.names)
                        hold.release()
                    self.assertGreaterEqual(age, 300)
                    self.all_closed()
                at += 1
            self.assertGreater(at, 9)

    def test_every_row_of_files_that_a_look_can_find_at_the_path(self):
        """Not one event or two, but all there can be: each call that asks the path finds one of these files there,
        whatever the call before found. "Its own" - an age, or a removal - holds only if the marker lay there when
        the path was asked for the last time; that there is still a gap between this and the removal is another
        matter. An age is the marker's own, however fresh the file is that lay there a moment before. And the
        marker counts and goes when it lies there all the time."""
        files = ("the marker", "a copy", "a copy without rights", "nothing")

        def play(look, row):
            hold = self.new({}, room=4 if look == "a text that fails" else None)
            for file, mode in ((files[1], 0o600), (files[2], 0)):
                (self.folder.parent / file).write_bytes(self.text)
                os.chmod(self.folder.parent / file, mode)
            with self.watched():
                self.row = row if look == "a text that fails" else None
                with contextlib.suppress(OSError):
                    hold.guard.__enter__(recover=False, text=hold.text)
                self.row = row
                if look == "the last look":
                    os.utime(self.marker, (time.time() - 3000,) * 2)      # a computer that slept
                    age = hold.age()
                    counts = age is not None
                    self.assertFalse(counts and age < 2990, "the age of another file")
                elif look == "the exit":
                    hold.release()
            if look != "the last look":
                counts = self.taken is not None
            asks, last = self.asks, self.asked if self.taken is None else self.taken
            if look == "the last look":
                hold.release()
            self.all_closed()
            if asks <= len(row):                      # else the look asks more often: this row was a beginning only
                self.assertTrue(last or not counts, "another file counts")
                self.assertTrue(counts or set(row) != {"the marker"}, "the marker does not count")
            return asks

        for look in ("a text that fails", "the last look", "the exit"):
            rows, played = [(file,) for file in files], 0
            while rows:
                row = rows.pop()
                with self.case(look=look, row=row):
                    if play(look, row) > len(row):
                        rows += [row + (file,) for file in files]
                    else:
                        played += 1
            self.assertGreater(played, 20)

    def test_a_marker_that_is_written_again_in_place_is_still_the_marker(self):
        """FAT and exFAT under macOS: a file's ID follows where its content lies, so a program that writes the
        marker again in place gives it a new ID, for its open descriptors and for its path alike: when it is
        emptied and when it is written. Made up here for any disk, after every two calls from the writing to
        the removal: also between two questions whose answers are compared. It is the same file all the time:
        it counts, and goes without a word. (cp empties a file twice, but its steps lie a millisecond apart, and
        the questions some microseconds; three changes between them would be a no, the safe side.)"""
        again, reached = ["written again in place"], set()
        for at in range(2, 60):                       # the second call writes the text
            for then in range(at, 60):
                with self.case(at=at, then=then):
                    hold = self.new({at: again * 2} if then == at else {at: again, then: again})
                    with self.watched():
                        hold.guard.__enter__(recover=False, text=hold.text)
                        self.phase = "last look"
                        self.assertIsNotNone(hold.age())
                        self.phase = "exit"
                        hold.release()
                    self.assertEqual((hold.note, self.marker.exists()), ("", False))
                    self.all_closed()
                reached |= self.when
                if self.last < then:
                    break                             # no such call any more
            if self.last < at:
                break
        self.assertEqual(reached, {"taking", "last look", "exit"})

    def test_an_id_that_the_marker_had_a_moment_ago_does_not_count(self):
        """It can be another file's by now. Here the path always shows the one that the marker had one question ago, or
        showed the marker's before the marker did, and another file since."""
        lock, says = self.box.Lock(self.base), lambda *ids: iter([SimpleNamespace(st_dev=1, st_ino=n) for n in ids])
        for shown in ((9, 1, 2, 3), (2, 9, 9, 9)):
            lock.held, marker, path = 0, says(1, 2, 3, 4), says(*shown)
            with mock.patch.object(lock, "describe", lambda fd: next(marker)), \
                    mock.patch.object(Path, "lstat", lambda this: next(path)):
                self.assertFalse(lock.same(), shown)

    def test_a_link_to_the_marker_is_not_the_marker(self):
        """Moved away with a link to it left in its place, as some tools do: what lies there is a link."""
        hold = self.new({})
        hold.guard.__enter__(recover=False, text=hold.text)
        self.assertTrue(hold.guard.same())
        os.replace(self.marker, self.folder.parent / "away")
        self.marker.symlink_to(self.folder.parent / "away")
        self.assertFalse(hold.guard.same())
        hold.release()
        self.assertEqual((hold.note, self.marker.is_symlink()), (U.LOST, True))


class GitHubAnswer(unittest.TestCase):
    """release(): what is sent and which answers count."""

    def ask(self, data, tag=None):
        opener = mock.Mock()
        opener.open.return_value = io.BytesIO(json.dumps(data).encode("utf-8"))
        with mock.patch.object(U.urllib.request, "build_opener", return_value=opener):
            return U.release(tag), opener.open.call_args.args[0]

    def test_the_addresses_of_the_kits_own_repository(self):
        """As git clone takes them, with and without .git; a fork is none of them."""
        for start in ("https://github.com/", "git@github.com:", "ssh://git@github.com/"):
            for end in ("", "/", ".git"):
                self.assertIn(f"{start}mark-ua/claude-career-kit{end}", U.ORIGINS)
            self.assertNotIn(f"{start}somebody/claude-career-kit.git", U.ORIGINS)

    def test_a_stable_release_and_nothing_about_the_user_in_the_request(self):
        good = {"id": 5, "tag_name": "v2.10.0", "draft": False, "prerelease": False, "body": " a\r\nb \r\n"}
        info, request = self.ask(good)
        self.assertEqual(info, {"id": 5, "tag": "v2.10.0", "notes": "a\nb"})
        self.assertEqual(request.full_url, f"{U.API}/latest")
        self.assertEqual(dict(request.header_items()), {"User-agent": "AI-Career-Kit-update",
                                                        "Accept": "application/vnd.github+json"})
        self.assertIsNone(request.data)
        self.assertEqual(self.ask(good, "v2.10.0")[1].full_url, f"{U.API}/tags/v2.10.0")
        for change in ({"draft": True}, {"prerelease": True}, {"id": None}, {"tag_name": "v2.10.0-rc1"},
                       {"tag_name": "../x"}, {"body": ["not text"]}):
            with self.subTest(change=change), self.assertRaises(U.Stop):
                self.ask({**good, **change})
        with self.assertRaises(U.Stop):
            self.ask(good, "v2.11.0")

    def test_no_redirect_is_followed_and_the_request_has_a_limit(self):
        opener = mock.Mock()
        opener.open.return_value = io.BytesIO(b"{}")
        with mock.patch.object(U.urllib.request, "build_opener", return_value=opener) as built, self.assertRaises(U.Stop):
            U.release()
        [handler] = built.call_args.args
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "https://example.invalid/"))
        self.assertLessEqual(opener.open.call_args.kwargs["timeout"], 5)

    def test_an_answer_cut_short_or_nested_without_end_is_no_answer(self):
        """Neither is an OSError or a ValueError: without a word of their own the script would end in a traceback."""
        opener = mock.Mock()
        opener.open.return_value.__enter__ = mock.Mock(return_value=mock.Mock(
            read=mock.Mock(side_effect=http.client.IncompleteRead(b"{"))))
        opener.open.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch.object(U.urllib.request, "build_opener", return_value=opener), self.assertRaises(U.Stop):
            U.release()
        opener = mock.Mock()
        opener.open.return_value = io.BytesIO(b"[" * 200_000)
        with mock.patch.object(U.urllib.request, "build_opener", return_value=opener), self.assertRaises(U.Stop):
            U.release()


if __name__ == "__main__":
    unittest.main()
