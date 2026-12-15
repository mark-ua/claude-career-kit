"""The "Search regions" field of candidate.md: the template carries it, the default list is
spelled the same in every kit file that names it, every default region has a section in
career-job-hunt's regions.md, and the line changes nothing in what pulse.py reads from
candidate.md (its Pulse and Watch list entries), wherever and in whatever shape it stands."""
import re
import tempfile
import unittest
from pathlib import Path

from _kit import SKILLS, load, script

PULSE = script("career-job-hunt", "pulse.py")
TEMPLATE = SKILLS / "career-setup" / "assets" / "candidate.template.md"
REGIONS_MD = SKILLS / "career-job-hunt" / "references" / "regions.md"
DEFAULT = re.compile(r"Ukraine,\s+USA,\s+Europe,\s+UK\s+and\s+Ireland,\s+Canada\s+and\s+Australia,\s+Japan\s+and\s+China")
HUNT_SKILL = SKILLS / "career-job-hunt" / "SKILL.md"
DEFAULT_REGIONS = ["Ukraine", "USA", "Europe", "UK and Ireland", "Canada and Australia", "Japan and China"]
NAMES_THE_DEFAULT = [
    TEMPLATE,
    SKILLS / "career-setup" / "SKILL.md",
    SKILLS / "career-job-hunt" / "SKILL.md",
    REGIONS_MD,
    SKILLS / "career-kit-share" / "assets" / "README.md",
    SKILLS / "career-kit-share" / "assets" / "CHANGELOG.md",
]

FEED = "https://feeds.example/design.rss"
WATCH = ["- Watch list (design teams worth watching): Title words: Designer, UX. Key `web:<name>/<job id>`.",
         "  - acme | Greenhouse `acme` | hires designers",
         "  - northwind | Ashby `northwind-labs` |"]
PULSE_LINE = f"- Pulse: Feeds: `{FEED}`. Skip titles with: Intern, Junior. Notify from score 80."
SHAPES = {
    "one line": ["- Search regions (most important first): Ukraine, USA, Europe, UK and Ireland, "
                 "Canada and Australia, Japan and China"],
    "bracket notes": ["- Search regions: Portugal, Europe (Spain first), Worldwide remote, UK and Ireland"],
    "wrapped": ["- Search regions (countries or regions to search, most important first): Portugal,",
                "  Europe (Spain first), Worldwide remote, UK and Ireland, USA"],
    "sub-bullets": ["- Search regions:", "  - Ukraine", "  - USA", "  - Europe (Spain first)"],
    "bold label": ["* **Search regions:** Ukraine, Europe"],
}


def candidate(extra=(), where="above"):
    """A candidate.md with a Watch list and a Pulse entry; `extra` lines stand above both,
    between them or below them."""
    lines = ["# Candidate profile", "", "## Identity", "- Name: Jane Roe", "", "## Search preferences",
             "- Work format (remote / hybrid / on-site; relocation): remote"]
    extra = list(extra)
    if where == "above":
        lines += extra + WATCH + [PULSE_LINE]
    elif where == "between":
        lines += WATCH + extra + [PULSE_LINE]
    else:
        lines += WATCH + [PULSE_LINE] + extra
    lines += ["", "## Applications", "- Send e-mails from (address; never a work account): jane.roe@example.com", ""]
    return "\n".join(lines)


class Template(unittest.TestCase):
    def test_template_has_one_search_regions_line_under_search_preferences(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        section = text[text.index("## Search preferences"):text.index("## Applications")]
        lines = [line for line in section.splitlines() if line.startswith("- Search regions")]
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].endswith(":"), lines[0])            # a field to fill, not a value
        self.assertRegex(lines[0], DEFAULT)

    def test_the_comment_after_the_field_stays_inert_for_the_pulse_tests(self):
        """It is not the optional-entries comment (test_pulse_round3 extracts that one by its first words)
        and holds no line that looks like an example entry."""
        text = TEMPLATE.read_text(encoding="utf-8")
        start = text.index("- Search regions")
        comment = text[text.index("<!--", start):text.index("-->", start) + 3]
        self.assertFalse(comment.startswith("<!-- Optional"))
        self.assertFalse(any(re.match(r"     (  )?- ", line) for line in comment.splitlines()), comment)

    def test_default_list_is_spelled_the_same_everywhere(self):
        for path in NAMES_THE_DEFAULT:
            with self.subTest(file=path.relative_to(SKILLS).as_posix()):
                self.assertRegex(path.read_text(encoding="utf-8"), DEFAULT)

    def test_every_default_region_has_a_full_section_in_regions_md(self):
        """Each default region has a section that names its LinkedIn location (a geoId), Indeed, a table of
        national boards, the remote-board filters and the words that open or close a posting."""
        text = REGIONS_MD.read_text(encoding="utf-8")
        sections = {m.group(1): m.group(2) for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.M | re.S)}
        for region in DEFAULT_REGIONS + ["Worldwide remote", "Any other entry"]:
            with self.subTest(region=region):
                self.assertIn(region, sections)
        for region in DEFAULT_REGIONS:
            body = sections[region]
            with self.subTest(region=region):
                for marker in ("LinkedIn", "Indeed", "| Board |", "Remote boards", "Open here when"):
                    self.assertIn(marker, body)
                self.assertRegex(body, r"LinkedIn:.*?`\d{8,9}`")           # a geoId value

    def test_region_tables_give_key_prefixes_that_are_not_the_kits_own(self):
        """Every national board's key prefix in the tables of regions.md (written `key `x:<id>`` or
        `keys `x:<id>`, `y:<id>``) is lowercase letters and none of the prefixes the kit already uses."""
        rows = "\n".join(line for line in REGIONS_MD.read_text(encoding="utf-8").splitlines() if line.startswith("|"))
        prefixes = set(re.findall(r"`([a-z]+):<", rows))
        self.assertGreater(len(prefixes), 40)
        taken = {"linkedin", "indeed", "dou", "djinni", "web", "other", "tg", "feed", "hn", "himalayas", "him",
                 "jobicy", "remotive", "workingnomads", "landingjobs", "arbeitnow", "startupjobs",
                 "remotefirstjobs", "remoteyeah", "euremotejobs", "freehire", "rr"}
        self.assertEqual(prefixes & taken, set())

    def test_report_template_has_a_region_column(self):
        """The report template in career-job-hunt's SKILL.md: header, rule and example row have the same
        number of cells, and the header has a Region column."""
        lines = HUNT_SKILL.read_text(encoding="utf-8").splitlines()
        header = next(line for line in lines if line.startswith("| # |"))
        rule = lines[lines.index(header) + 1]
        example = lines[lines.index(header) + 2]
        self.assertTrue(rule.startswith("|---"))
        self.assertTrue(example.startswith("| 1 |"))
        self.assertEqual(header.count("|"), rule.count("|"))
        self.assertEqual(header.count("|"), example.count("|"))
        self.assertIn("| Region |", header)


class Reading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pulse = load(PULSE, "kit_pulse_regions")
        cls.folder = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def config(self, text):
        path = Path(self.folder.name) / "candidate.md"
        path.write_text(text, encoding="utf-8")
        feeds, skip, titles, boards, problems, notes = self.pulse.read_config(path)
        return feeds, skip.pattern if skip else None, titles.pattern if titles else None, boards, problems, notes

    def test_regions_line_changes_nothing_pulse_reads(self):
        plain = self.config(candidate())
        self.assertEqual(plain[0], [FEED])
        self.assertEqual([b["name"] for b in plain[3]], ["acme", "northwind"])
        self.assertEqual(plain[4], [])
        for shape, lines in SHAPES.items():
            for where in ("above", "between", "below"):
                with self.subTest(shape=shape, where=where):
                    self.assertEqual(self.config(candidate(lines, where)), plain)

    def test_regions_sub_bullets_next_to_a_numbered_watch_list(self):
        numbered = ["- Watch list (why these): Title words: Designer, UX. Key `web:<name>/<job id>`.",
                    "  1. acme | Greenhouse `acme` |", "  2. northwind | Ashby `northwind-labs` |"]
        text = candidate().replace("\n".join(WATCH), "\n".join(SHAPES["sub-bullets"] + numbered))
        feeds, _, _, boards, problems, _ = self.config(text)
        self.assertEqual(feeds, [FEED])
        self.assertEqual([b["name"] for b in boards], ["acme", "northwind"])
        self.assertEqual(problems, [])

    def test_template_as_shipped_gives_only_the_two_known_messages(self):
        feeds, _, _, boards, problems, notes = self.config(TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual((feeds, boards), ([], []))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("no '- Pulse' entry", problems[0])
        self.assertEqual(len(notes), 1, notes)
        self.assertIn("no Watch list", notes[0])


if __name__ == "__main__":
    unittest.main()
