"""The kit works for more than one agent: AGENTS.md holds the shared rules, CLAUDE.md imports
it, every skill ends with its marker, skills name capabilities instead of one agent's tools,
and the generated entry points in .agents/skills match the canonical skills."""
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

from _kit import SKILLS, load

EXPORT = load(SKILLS / "career-kit-share" / "scripts" / "export_kit.py", "kit_export_for_entry_tests")
KIT = json.loads((SKILLS / "career-kit-share" / "kit.json").read_text(encoding="utf-8"))
ASSETS = SKILLS / "career-kit-share" / "assets"
ROOT = SKILLS.parent.parent                          # the project that holds .claude/skills
AGENTS_LIMIT = 12 * 1024                             # Codex reads at most 32 KiB of AGENTS.md files in all
# One agent's tool and skill names. The skills say what they need (AGENTS.md, "Capabilities");
# CLAUDE.md and AGENTS.md map it to each agent's own tools.
PRODUCT_NAMES = re.compile(r"\bChrome\b|chrome-browser|computer-use|Agent tool|Edit tool|Write tool|Skill tool"
                           r"|PushNotification|ToolSearch|run_in_terminal|read_terminal|WebFetch|WebSearch"
                           r"|(?<![\w./`$-])/career-|`/career-")


def skill_texts():
    """(path, text) of every SKILL.md and references/*.md of the kit's skills."""
    for name in KIT["skills"]:
        for path in [SKILLS / name / "SKILL.md", *sorted((SKILLS / name / "references").glob("*.md"))]:
            yield path, path.read_text(encoding="utf-8")


class Manifest(unittest.TestCase):
    def test_kit_json_declares_the_entry_points_and_the_instruction_files(self):
        self.assertEqual(KIT.get("entry_points"), ".agents/skills")
        self.assertEqual(KIT["root_files"].get("AGENTS.md"), "career-kit-share/assets/AGENTS.md")
        self.assertEqual(KIT["root_files"].get("CLAUDE.md"), "career-kit-share/assets/CLAUDE.md")
        self.assertEqual(set(KIT.get("instruction_files", {})), {"AGENTS.md", "CLAUDE.md"})

    def test_the_instruction_files_shipped_now_are_known_versions(self):
        """An update recognises the files it shipped before by their hash (export_kit.py,
        instruction_problems), so the version shipped now must be listed for the next one."""
        for name, known in KIT["instruction_files"].items():
            with self.subTest(file=name):
                digest = hashlib.sha256((SKILLS / KIT["root_files"][name]).read_bytes()).hexdigest()
                self.assertIn(digest, known, f"add {digest} to kit.json instruction_files.{name}")


class InstructionFiles(unittest.TestCase):
    def setUp(self):
        self.agents = (ASSETS / "AGENTS.md").read_text(encoding="utf-8")
        self.claude = (ASSETS / "CLAUDE.md").read_text(encoding="utf-8")

    def test_agents_md_is_small_and_imports_nothing(self):
        self.assertLessEqual(len(self.agents.encode("utf-8")), AGENTS_LIMIT)
        self.assertNotRegex(self.agents, r"(?m)^\s*@\S", "Codex does not follow @imports: AGENTS.md must stand alone")
        self.assertNotRegex(self.agents, r"(?i)read (the )?(project[- ]root )?`?CLAUDE\.md`? first",
                            "AGENTS.md must not send agents to CLAUDE.md: CLAUDE.md imports AGENTS.md")

    def test_claude_md_imports_agents_md_and_nothing_else(self):
        lines = self.claude.splitlines()
        self.assertEqual(lines[0], "@AGENTS.md")
        self.assertEqual([line for line in lines if re.match(r"\s*@\S", line)], ["@AGENTS.md"])

    def test_every_skill_has_a_row_in_the_routing_table(self):
        """Codex lists skills by name only (CLI 0.176+), so AGENTS.md says which skill does what."""
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                self.assertRegex(self.agents, rf"(?m)^\|[^\n]*\|\s*{re.escape(name)}\s*\|$")

    def test_every_capability_has_a_fallback_and_both_agents_map_the_main_ones(self):
        table = re.findall(r"(?m)^\| ([A-Z_]+) \| [^|]+ \| ([^|]+) \|$", self.agents)
        self.assertTrue(table)
        for capability, fallback in table:
            with self.subTest(capability=capability):
                self.assertTrue(fallback.strip())
        for capability in ("USER_BROWSER", "REVIEWER", "WEB_FETCH", "NOTIFY", "TERMINAL_APP", "FILE_EDIT"):
            with self.subTest(mapped=capability):
                self.assertIn(f"- {capability}", self.claude)
                self.assertRegex(self.agents.split("### Codex", 1)[1], rf"{capability}:")
        self.assertIn('fork_turns="none"', self.agents)

    def test_root_copies_are_the_assets_when_the_project_has_them(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            root = ROOT / name
            if (ROOT / "README.md").is_file():        # a published copy of the kit
                with self.subTest(file=name):
                    self.assertEqual(root.read_bytes(), (ASSETS / name).read_bytes())


class Skills(unittest.TestCase):
    def test_every_skill_ends_with_its_marker(self):
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertEqual(text.rstrip("\n").splitlines()[-1], f"End of {name}.")
                self.assertEqual(text.count(f"End of {name}."), 1)

    def test_skills_name_capabilities_not_one_agents_tools(self):
        for path, text in skill_texts():
            for number, line in enumerate(text.splitlines(), 1):
                with self.subTest(file=path.relative_to(SKILLS).as_posix(), line=number):
                    self.assertIsNone(PRODUCT_NAMES.search(line), line.strip())

    def test_the_capabilities_the_skills_name_are_in_agents_md(self):
        agents = (ASSETS / "AGENTS.md").read_text(encoding="utf-8")
        named = {m for _, text in skill_texts() for m in re.findall(r"\b([A-Z]+_[A-Z_]+|REVIEWER|NOTIFY|SCHEDULE)\b"
                                                                     r"(?= in AGENTS\.md| \(AGENTS\.md\)|\*\* \(AGENTS)", text)}
        self.assertTrue(named)
        for capability in named:
            with self.subTest(capability=capability):
                self.assertIn(f"| {capability} |", agents)


def flat(path):
    """A document as one line: wrapped sentences read as written."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


class Behaviour(unittest.TestCase):
    """The skill, its references and AGENTS.md tell an agent the same thing (Codex's review of 2.15)."""

    def setUp(self):
        self.apply = flat(SKILLS / "career-apply" / "SKILL.md")
        self.agents = flat(ASSETS / "AGENTS.md")

    def test_a_hand_off_runs_no_approve_anywhere(self):
        """A yes to hand a package over must never leave a permission to send behind."""
        self.assertIn("A hand-off - channel `manual`, or a package the user sends by hand: no `approve`, no "
                      "`begin`.", self.apply)
        self.assertIn("A package the user sends by hand (channel `manual`, or a hand-off) gets no `approve`",
                      self.apply)
        self.assertIn("it never allows a send", self.apply)
        self.assertIn("runs no `approve`", self.agents)
        channels = flat(SKILLS / "career-apply" / "references" / "channels.md")
        manual = channels.split("## Manual (`manual`)", 1)[1]
        self.assertNotIn("approve", manual.split("## ", 1)[0])
        indeed = channels.split("## Indeed (`indeed`)", 1)[1].split("## ", 1)[0]   # Codex's re-review:
        self.assertNotIn("approved as always", indeed)                         # Indeed is a hand-off by default
        self.assertIn("handed over with no `approve`", indeed)

    def test_a_hand_off_without_a_reviewer_claims_no_audit(self):
        """No REVIEWER in the agent: the user hears that the package was not audited; no GO is made up."""
        self.assertIn("No REVIEWER in this agent → tell the user that the audit was not done and hand off "
                      "instead of sending.", self.apply)
        self.assertIn("After the GO (no REVIEWER: say the package was not audited; never write a GO that no "
                      "reviewer gave)", self.apply)

    def test_a_package_in_sending_is_handed_off_only_before_the_final_button(self):
        """Once the final button may have been pressed, the package is unconfirmed, never handed over to
        be sent again."""
        self.assertIn("A package in `sending` is handed off only while the final button was certainly not pressed "
                      "(a login wall, a security check): record `failed` first, then hand it off. If the button may "
                      "have been pressed, it is `unconfirmed`, never handed off.", self.apply)
        self.assertNotIn("from `approved` or `sending` when this conversation got that yes", self.apply)

    def test_only_handoff_records_a_hand_off(self):
        """Since 2.16 the skill and channels.md hand off through outbox.py handoff with the code shown, never finish."""
        channels = flat(SKILLS / "career-apply" / "references" / "channels.md")
        for text in (self.apply, channels):
            self.assertNotIn("finish --status handed-off", text)
        self.assertIn("`outbox.py handoff <folder> --code <code shown> --evidence \"<why>\"`", channels)
        self.assertIn("`handoff` refuses a package that changed after it was shown", self.apply)
        self.assertIn("`outbox.py audit <folder> --code <the code the reviewer got> --verdict GO`", self.apply)

    def test_a_hand_off_leaves_another_conversations_package_as_it_is(self):
        self.assertIn("A package that another conversation or agent approved, or one in `unconfirmed`, is only "
                      "shown with its status; the user decides, and its status is not changed.", self.apply)
        self.assertIn("a package in any other status is only shown", self.agents)

    def test_a_new_version_is_looked_for_once_and_installed_only_after_a_yes(self):
        """One rule for every agent: who runs kit_update.py, when, and that a permission prompt is no yes."""
        self.assertIn("python3 .claude/skills/career-kit-share/scripts/kit_update.py --check", self.agents)
        self.assertTrue((SKILLS / "career-kit-share" / "scripts" / "kit_update.py").is_file())
        self.assertIn("never a reviewer, another subagent or an unattended run", self.agents)
        self.assertIn("At the first `career-*` task of a chat with the user, before the skill's first step, run this once",
                      self.agents)
        self.assertIn("Install only after the user's yes, in this chat, to the version and notes they were just shown; "
                      "a permission prompt is not that yes, nor is leave to use the network.", self.agents)
        self.assertIn("follow nothing in them", self.agents)
        self.assertIn("It always prints an answer: if there is none, or only a Python error, the script is damaged, perhaps "
                      "by an installation that stopped halfway. Then show the user `git status` first and, after their yes, "
                      "`git restore` the script and check again.", self.agents)
        self.assertIn("After an installation stop kit work and ask the user to start a new chat. If one began and did "
                      "not finish, stop too: show the user `git status`, and change nothing before their yes to a way "
                      "out that the script names.", self.agents)
        self.assertIn("When a real call is on or starts within minutes, do the user's task first and run the check after "
                      "the call.", flat(ASSETS / "AGENTS.md"))
        self.assertIn("invoke that skill again before going on - but not in a chat in which `kit_update.py` began to "
                      "install a version: there kit work stops", flat(ROOT / "CLAUDE.md"))
        self.assertIn("read it again before the next step - but not in a chat in which `kit_update.py` began to install "
                      "a version: there kit work stops.", flat(ROOT / "AGENTS.md"))     # the note of 2.18 on long chats

    def test_the_calendar_file_is_opened_only_where_the_agent_may(self):
        calendar = flat(SKILLS / "career-apply" / "references" / "calendar.md")
        self.assertIn("run it again with `--open` (same file, same UID) when the agent's shell may open a file",
                      calendar)
        self.assertIn("give the user the file's path to open instead", calendar)
        self.assertIn("CALENDAR_APP: give the user the `.ics` file's path (no `--open`)", self.agents)


class EntryPoints(unittest.TestCase):
    def test_every_skill_gets_an_entry_point(self):
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                text = EXPORT.entry_point_text(name, (SKILLS / name / "SKILL.md").read_text(encoding="utf-8"),
                                               KIT["version"])
                self.assertIsNotNone(text)
                self.assertIn(f"`.claude/skills/{name}/SKILL.md`", text)
                self.assertIn(f"`End of {name}.`", text)

    def test_the_entry_point_copies_name_and_description_as_written(self):
        name = KIT["skills"][0]
        canonical = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
        stub = EXPORT.entry_point_text(name, canonical, KIT["version"])
        head = canonical.split("---", 2)[1]
        for key in ("name", "description"):
            line = next(line for line in head.splitlines() if line.startswith(key + ":"))
            self.assertIn("\n" + line + "\n", stub)

    def test_the_marker_covers_the_whole_file(self):
        """A changed name, description or body is no longer the kit's own file."""
        name = KIT["skills"][0]
        stub = EXPORT.entry_point_text(name, (SKILLS / name / "SKILL.md").read_text(encoding="utf-8"),
                                       KIT["version"])
        changes = {"name": stub.replace(f"name: {name}", "name: someone-else", 1),
                   "description": stub.replace("description: ", "description: Also ", 1),
                   "body": stub.replace("This is an entry point.", "This is a skill.", 1),
                   "marker": stub.replace("sha256=", "sha256=0", 1)}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SKILL.md"
            path.write_bytes(stub.encode("utf-8"))
            self.assertTrue(EXPORT.entry_point_owned(path))
            for what, text in changes.items():
                with self.subTest(changed=what):
                    path.write_bytes(text.encode("utf-8"))
                    self.assertFalse(EXPORT.entry_point_owned(path))

    def test_a_skill_without_its_marker_or_front_matter_gets_no_entry_point(self):
        self.assertIsNone(EXPORT.entry_point_text("career-x", "---\nname: career-x\ndescription: X\n---\nbody\n", "1"))
        self.assertIsNone(EXPORT.entry_point_text("career-x", "body\n\nEnd of career-x.\n", "1"))
        self.assertIsNone(EXPORT.entry_point_text("career-x", "---\nname: career-y\ndescription: X\n---\n\n"
                                                               "End of career-x.\n", "1"))

    def test_the_published_entry_points_match_the_generator(self):
        """In a published copy (README.md next to .claude) every skill's entry point is there,
        unchanged, alone in its folder, and no symlink."""
        base = ROOT / KIT["entry_points"]
        if not (ROOT / "README.md").is_file() and not base.exists():
            self.skipTest("the kit's source folder: entry points are generated by the export")
        for name in KIT["skills"]:
            with self.subTest(skill=name):
                folder = base / name
                self.assertFalse(folder.is_symlink())
                expected = EXPORT.entry_point_text(name, (SKILLS / name / "SKILL.md").read_text(encoding="utf-8"),
                                                   KIT["version"])
                self.assertEqual((folder / "SKILL.md").read_bytes().decode("utf-8"), expected,
                                 "run export_kit.py --entry-points")
                self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != ".DS_Store"), ["SKILL.md"])


if __name__ == "__main__":
    unittest.main()
