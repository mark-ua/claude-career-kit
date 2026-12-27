"""check_resume.py: the gate before a resume is sent - what an ATS reads (text, headings, fonts, pages,
an e-mail, hidden text, the file size, letters spaced out), keyword coverage, phrases copied from the
posting, the matching rules of the truth checks (test_check_resume_truth.py runs those on built PDFs),
and that career-apply's outbox.py still reads the --json report.

Resumes are built with the kit's builder and the Vera fonts inside reportlab; "drawn" PDFs stand
for files made by another tool (an older builder, a scan, a PDF without an embedded font)."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from _kit import child_env, has, load, run, script

BUILD = script("career-resume-tailor", "build_resume.py")
CHECK = script("career-resume-tailor", "check_resume.py")
DASH = "\u2013"


def vera():
    """(regular, bold) of the Vera fonts inside reportlab, or None."""
    if not has("reportlab"):
        return None
    import reportlab
    folder = Path(reportlab.__file__).resolve().parent / "fonts"
    pair = (folder / "Vera.ttf", folder / "VeraBd.ttf")
    return pair if all(p.is_file() for p in pair) else None


FONTS = vera()
NEEDS_PDF = unittest.skipUnless(FONTS and has("pypdf", "pdfplumber", "pypdfium2"),
                                "needs reportlab (with its Vera fonts), pypdf, pdfplumber and pypdfium2")


def resume():
    """A made-up resume in the schema documented at the top of build_resume.py."""
    return copy.deepcopy({
        "meta": {"target_role": "Product Designer", "company": "Contoso", "page_size": "a4"},
        "name": "Jane Roe",
        "headline": "Product Designer | Design Systems | Figma, Prototyping",
        "contact": [{"text": "Springfield, Freedonia (UTC+1)"},
                    {"text": "jane.roe@example.com", "link": "mailto:jane.roe@example.com"},
                    {"text": "example.com/in/jane-roe", "link": "https://example.com/in/jane-roe/"}],
        "summary": "Product designer with 8 years in web and mobile apps. Built a Figma library of 400 components "
                   "that cut handoff time from 3 days to 4 hours.",
        "skills": [{"label": "Design", "items": "Figma, Prototyping, Design systems, User research, Usability testing"},
                   {"label": "Process", "items": "Discovery workshops, Journey mapping, Agile, Jira"}],
        "experience": [
            {"title": "Senior Product Designer", "company": "Northwind Traders", "location": "Springfield, Freedonia (Remote)",
             "dates": f"Mar 2021 {DASH} Present", "intro": "Design owner for a grocery delivery app used by 300 customers.",
             "bullets": ["Built a Figma library of 400 components that cut handoff time from 3 days to 4 hours.",
                         "Introduced monthly usability sessions that reduced support tickets by 35%."]},
            {"title": "Product Designer", "company": "Fabrikam", "location": "Springfield, Freedonia",
             "dates": f"Jun 2016 {DASH} Feb 2021", "bullets": ["Designed 150 checkout screens and wired them into a prototype."]}],
        "projects": [{"name": "Open icon kit", "dates": "2020", "description": "A small library of UI icons.",
                      "bullets": ["Published 12 reusable icon sets."]}],
        "education": [{"degree": "BSc, Computer Science", "school": "Freedonia State University", "dates": "2011 - 2015"}],
        "certifications": [{"name": "UX Design Professional", "issuer": "Proseware", "issued": "May 2019", "expires": "",
                            "credential_id": "CRED-0001", "url": "https://example.com/cert/0001", "skills": ["UX design"]}],
        "languages": "English (C1), Freedonian (native)"})


# A one-column resume as another tool would print it, one entry per line.
PLAIN = ["Jane Roe", "Product Designer | Design Systems | Figma, Prototyping",
         "Springfield, Freedonia | jane.roe@example.com | example.com/in/jane-roe",
         "SUMMARY", "Product designer with 8 years in web and mobile apps for grocery delivery.",
         "Built a Figma library of 400 components that cut handoff time from 3 days to 4 hours.",
         "SKILLS", "Design: Figma, Prototyping, Design systems, User research, Usability testing",
         "Process: Discovery workshops, Journey mapping, Agile, Jira",
         "PROFESSIONAL EXPERIENCE", "Senior Product Designer", "Northwind Traders | Springfield, Freedonia | Mar 2021 - Present",
         "• Built a Figma library of 400 components that cut handoff time from 3 days to 4 hours.",
         "Product Designer", "Fabrikam | Springfield, Freedonia | Jun 2016 - Feb 2021",
         "• Designed 150 checkout screens and wired them into a prototype.",
         "EDUCATION", "BSc, Computer Science", "Freedonia State University | 2011 - 2015"]
VACANCY = """# Product Designer - Contoso
- URL: https://example.com/jobs/123
- Found through: Contoso careers page via weekly newsletter digest
Salary: not stated

About the role
You will champion product quality across distributed payment services and mentor junior designers.
Work closely with cross functional teams to launch user friendly features every month.
"""


def draw_pdf(path, lines, builtin=None, keywords=None, paint=None):
    """A plain PDF with one text line per entry, in the embedded Vera font or a built-in font;
    paint(sheet, font) may draw more on the same page."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    name = builtin or "DrawnVera"
    if not builtin and name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(FONTS[0])))
    sheet = canvas.Canvas(str(path), pagesize=A4)
    if keywords:
        sheet.setKeywords(keywords)
    y = 800
    for line in lines:
        sheet.setFont(name, 10)
        sheet.drawString(50, y, line)
        y -= 15
    if paint:
        paint(sheet, name)
    sheet.save()
    return path


class Functions(unittest.TestCase):
    """The matching rules, read straight from the module (no PDF library needed)."""

    @classmethod
    def setUpClass(cls):
        cls.module = load(CHECK)

    def found(self, term, text, forbid=False):
        text = self.module.norm(text)
        return self.module.forbidden(term, text) if forbid else self.module.found(term, text)

    def test_spaces_hyphens_and_line_breaks_are_interchangeable(self):
        """"end-to-end" = "end to end"; a term may run over a line break or a non-breaking space."""
        for text in ("end to end design", "End-to-End design", "end-to-\nend design", "end\u00a0to end design"):
            with self.subTest(text=text):
                self.assertTrue(self.found("end-to-end design", text))

    def test_neighbours_keep_similar_terms_apart(self):
        """"Java" is not "JavaScript"; "C" is not "C++" and "F" is not "F#"; ".NET" may follow a word."""
        self.assertFalse(self.found("Java", "JavaScript and TypeScript"))
        self.assertFalse(self.found("C", "C++ and Objective-C++"))
        self.assertFalse(self.found("F", "F# and Elm"))
        self.assertTrue(self.found("C++", "Modern C++17 code"))
        self.assertTrue(self.found("F#", "F#, Elm"))
        self.assertTrue(self.found(".NET", "ASP.NET Core"))
        self.assertTrue(self.found("Vue.js", "screens in Vue.js."))

    def test_short_terms_are_case_sensitive(self):
        """Terms of up to 3 letters/digits match only as written and never touch "&"."""
        self.assertFalse(self.found("Go", "go-to-market and ready-to-go plans"))
        self.assertTrue(self.found("Go", "services in Go"))
        self.assertFalse(self.found("R", "R&D budget"))
        self.assertTrue(self.found("python", "Python and SQL"))

    def test_plurals_and_synonyms(self):
        """An English plural ending counts; "A|B" is one keyword found by either name."""
        self.assertTrue(self.found("design system", "Built design systems"))
        self.assertTrue(self.found("REST API", "REST APIs"))
        self.assertTrue(self.found("SEO|search engine optimization", "Search Engine Optimization"))
        self.assertTrue(self.found("Kubernetes|K8s", "ran K8s clusters"))
        self.assertFalse(self.found("AWS", "aws", forbid=True))
        self.assertTrue(self.found("Acme Bank", "Acme Banks", forbid=True))

    def test_forbid_entries_are_also_checked_by_their_bare_parts(self):
        """A note in brackets, after " - " or " # ", and a list are reduced to the names; "Inc." is not a name."""
        parts = self.module.bare_parts
        self.assertEqual(parts("Acme Bank (NDA client)"), ["Acme Bank (NDA client)", "Acme Bank"])
        self.assertEqual(parts("Globex - not claimable"), ["Globex - not claimable", "Globex"])
        self.assertEqual(parts("Initech # former client"), ["Initech # former client", "Initech"])
        self.assertEqual(parts("Acme, Inc."), ["Acme, Inc.", "Acme"])
        self.assertEqual(parts("Acme; Globex"), ["Acme; Globex", "Acme", "Globex"])
        self.assertEqual(parts("  "), [])

    def test_term_files_have_two_shapes(self):
        """A list (or one text) is the "must" group; an object holds named lists; anything else stops."""
        groups = self.module.term_groups
        self.assertEqual(groups(["Figma"], "k.json"), {"must": ["Figma"]})
        self.assertEqual(groups("Figma", "k.json"), {"must": ["Figma"]})
        self.assertEqual(groups({"claim": ["Kubernetes"], "disclosure": "Acme"}, "f.json"),
                         {"claim": ["Kubernetes"], "disclosure": ["Acme"]})
        for bad in ([1, 2], {"claim": {"x": 1}}, {"claim": None}, 5):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                groups(bad, "f.json")

    def test_five_shared_words_are_a_lift_four_are_not(self):
        """A run of 5 words from the posting is reported as written in the draft; 4 are not."""
        lifts = self.module.echo_lifts
        self.assertEqual(lifts(VACANCY, "I champion product quality across distributed teams."),
                         ["champion product quality across distributed"])
        self.assertEqual(lifts(VACANCY, "I champion product quality across teams."), [])
        self.assertEqual(lifts(VACANCY, "CHAMPION, product quality: across distributed!"),
                         ["CHAMPION, product quality: across distributed"])
        self.assertEqual(lifts(VACANCY, "champion product\nquality across distributed"),
                         ["champion product quality across distributed"])

    def test_known_terms_quotations_and_snapshot_notes_are_not_lifts(self):
        """Keywords, the role and the company, a short quotation and the snapshot's own notes do not count."""
        lifts = self.module.echo_lifts
        self.assertEqual(lifts(VACANCY, "Contoso careers page via weekly newsletter digest"), [])
        self.assertEqual(lifts(VACANCY, 'You said: "champion product quality across distributed payment services".'), [])
        self.assertEqual(lifts(VACANCY, "with cross functional teams to ship",
                               known=["cross functional teams", "ship"]), [])

    def test_long_dash_ranges_are_found(self):
        """Ranges joined by a Unicode dash are listed; hyphens and dashes in sentences are not."""
        dates = self.module.long_dash_dates
        self.assertEqual(dates(f"Northwind | Mar 2019 {DASH} Jun 2023\nEducation 2011{DASH}2015\nFabrikam | 2016 {DASH} Present"),
                         [f"Mar 2019 {DASH} Jun 2023", f"2011{DASH}2015", f"2016 {DASH} Present"])
        self.assertEqual(dates("Mar 2019 - Jun 2023\n2020 \u2014 now it serves 300 customers\nexample.com/2019\u20132020/"), [])

    def test_long_dash_ranges_with_other_month_names_are_found(self):
        """A year to a month and year in any language is a range ("Juni 2016 – Februar 2021"); a sentence is not."""
        dates = self.module.long_dash_dates
        self.assertEqual(dates(f"Fabrikam | Juni 2016 {DASH} Februar 2021\nNorthwind (juin 2016 {DASH} févr. 2021)\n"
                               f"Контосо, черв. 2016 {DASH} лют. 2021"),
                         [f"2016 {DASH} Februar 2021", f"2016 {DASH} févr. 2021", f"2016 {DASH} лют. 2021"])
        self.assertEqual(dates(f"Started in 2019 {chr(0x2014)} over 2021 the library grew.\nFounded 2019 {DASH} by 2021."), [])

    def test_hyphens_do_not_hide_a_lift(self):
        """A hyphen added or dropped does not hide a lift; the length counts the draft's words, a compound as one."""
        lifts = self.module.echo_lifts
        posting = ("# Product Designer - Contoso\n\nWork closely with cross functional teams to launch user friendly features.\n"
                   "Own end-to-end user research for payment services with state of the art tooling.\n")
        self.assertEqual(lifts(posting, "I work closely with cross-functional teams."), ["work closely with cross-functional teams"])
        self.assertEqual(lifts(posting, "Built end to end user research for payment services."),
                         ["end to end user research for payment services"])
        self.assertEqual(lifts(posting, "Chose state-of-the-art tooling."), [])
        self.assertEqual(lifts(posting, "Joined cross-functional teams to ship."), [])

    def test_words_broken_at_a_line_end_are_joined_for_the_forbid_search(self):
        """A word cut at a hyphen and a link, path or address cut anywhere are made whole; other lines keep a space."""
        self.assertEqual(self.module.rejoined("Designed Con-\ntoso systems\nsee example.com/janeroe/contos\no-payments and\nmore"),
                         "Designed Contoso systems see example.com/janeroe/contoso-payments and more")

    def test_lightness_of_a_fill(self):
        """Gray, RGB and CMYK fills are rated from 0 (black) to 1 (white); patterns and spot colours are not rated."""
        light = self.module.lightness
        self.assertEqual(light((1,), "DeviceGray"), 1)
        self.assertAlmostEqual(light((1, 1, 1), "DeviceRGB"), 1)
        self.assertAlmostEqual(light((0, 0, 0, 0), "DeviceCMYK"), 1)
        self.assertAlmostEqual(light((0, 0, 0, 1), "DeviceCMYK"), 0)
        self.assertLess(light((0.1, 0.1, 0.1), "DeviceRGB"), 0.2)
        for color, space in (((1,), "Separation"), (("P0",), "Pattern"), ((None,), "DeviceGray"), ((), "DeviceRGB")):
            with self.subTest(color=color, space=space):
                self.assertIsNone(light(color, space))

    def test_letters_spaced_out(self):
        """5+ single letters with spaces between them are letter-spaced text; 4 letters, initials and words are not."""
        spaced = [m.group(0) for m in self.module.SPACED.finditer("S U M M A R Y\nP R O F I L E text\nД О С В І Д")]
        self.assertEqual(spaced, ["S U M M A R Y", "P R O F I L E", "Д О С В І Д"])
        for text in ("U X Designer", "S K I L", "R, C, Go", "J. R. R. Tolkien", "1 2 3 4 5"):
            with self.subTest(text=text):
                self.assertFalse(self.module.SPACED.search(text))

    # Until 2.11.0: the punctuation of Chinese and Japanese text ("，", "。", "「」", "（）") counted as unusual
    # characters, so a resume in those languages, built with --font as the builder advises, could not pass.
    def test_chinese_and_japanese_punctuation_is_usual(self):
        """CJK punctuation passes the unusual-character rule; emoji and other symbols are still unusual."""
        odd = self.module.odd_characters
        self.assertEqual(odd("产品设计师，八年经验。负责设计系统（Figma）。「体験設計」、ジョン・スミス：！？"), [])
        self.assertEqual(odd("Cut onboarding drop-off ± 40% ✓ 🚀 ｜ ￥"), ["±", "✓", "｜", "￥", "🚀"])

    def test_master_comparison(self):
        """Title, employer and dates equal a master job; "original" and meta.original_name stand in for a translation."""
        compare, master = self.module.compare_with_master, resume()
        self.assertEqual(compare(resume(), master), [])
        for key, value in (("title", "Lead Product Designer"), ("company", "Northwind"), ("dates", f"Mar 2020 {DASH} Present")):
            with self.subTest(key=key):
                changed = resume()
                changed["experience"][0][key] = value
                problems = compare(changed, master)
                self.assertEqual(len(problems), 1)
                self.assertIn("does not match any job in the master resume", problems[0])
        translated = resume()
        translated["name"] = "Jane Roé"
        translated["meta"]["original_name"] = "Jane Roe"
        translated["experience"][0].update(title="Senior Produktdesignerin", dates="März 2021 - heute",
                                           original={"title": "Senior Product Designer", "company": "Northwind Traders",
                                                     "dates": f"Mar 2021 {DASH} Present"})
        self.assertEqual(compare(translated, master), [])
        translated["experience"][0]["original"]["dates"] = "Mar 2021 - Present"
        self.assertEqual(len(compare(translated, master)), 1)
        excluded = resume()
        excluded["experience"][1].update(title="CTO", include=False)
        self.assertEqual(compare(excluded, master), [])
        renamed = resume()
        renamed["name"] = "Jane Doe"
        self.assertEqual(compare(renamed, master), ["name differs from the master resume"])


class Project(unittest.TestCase):
    """A temporary project with one application folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "career" / "applications" / "2026-01-15_Contoso_Product-Designer"
        self.folder.mkdir(parents=True)
        self.count = 0

    def write(self, name, content):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        elif isinstance(content, str):
            path.write_text(content, encoding="utf-8")
        else:
            path.write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    def built(self, data=None, *args):
        """Build data (default: resume()) into a new PDF of the folder; resume.json is the last data built."""
        self.count += 1
        source = self.write("resume.json", resume() if data is None else data)
        pdf = self.folder / f"Jane_Roe_Product-Designer_Contoso_{self.count}.pdf"
        done = run(BUILD, source, pdf, "--font", *FONTS, *args, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        return pdf

    def check(self, pdf, *args, env=None):
        return run(CHECK, pdf, *args, cwd=self.root, env=env)

    def report(self, pdf, *args):
        """The --json report; its "ok" and the exit code must agree."""
        done = self.check(pdf, *args, "--json")
        self.assertTrue(done.stdout, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(done.returncode, 0 if report["ok"] else 1, done.stderr)
        return report

    def full(self, master=None):
        """The options of SKILL.md's check command, with a master and a forbid file of the folder."""
        self.write("master-resume.json", resume() if master is None else master)
        if not (self.folder / "forbid.json").exists():
            self.write("forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Acme Bank"]})
        return ["--resume", self.folder / "resume.json", "--master", self.folder / "master-resume.json",
                "--forbid", self.folder / "forbid.json"]


@NEEDS_PDF
class Check(Project):
    def test_a_clean_resume_passes(self):
        """The documented check command on a fresh build: both parsers, keywords, forbid, previews, then OK."""
        pdf = self.built()
        keywords = self.write("keywords.json", {"must": ["Figma", "Prototyping", "Kubernetes"], "nice": ["Jira"]})
        vacancy = self.write("vacancy.md", VACANCY)
        done = self.check(pdf, *self.full(), "--keywords", keywords, "--vacancy", vacancy, "--preview", self.folder / "preview")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-1], "OK")
        self.assertTrue(lines[0].startswith("pages: 1  size: "))
        self.assertTrue([x for x in lines if x.startswith("[pypdf] chars=") and "sections_in_order=True unreadable=0 odd_chars=[]" in x])
        self.assertTrue([x for x in lines if x.startswith("[pdfplumber] chars=")])
        self.assertIn("keywords[must]: 2/3 (67%)  missing: ['Kubernetes']", lines)
        self.assertIn("keywords[nice]: 1/1 (100%)  missing: []", lines)
        self.assertIn("forbidden terms found: []", lines)
        self.assertIn(f"previews: {self.folder / 'preview'}", lines)
        self.assertTrue((self.folder / "preview" / "page_1.png").is_file())
        extracted = pdf.with_suffix(".extracted.txt").read_text(encoding="utf-8")
        self.assertIn("Northwind Traders | Springfield, Freedonia (Remote) | Mar 2021 - Present", extracted)

    def test_the_json_report(self):
        """--json prints one object with the pages, metadata, both parsers, problems, warnings and "ok"."""
        report = self.report(self.built(), *self.full())
        self.assertEqual(report["pages"], 1)
        self.assertEqual(report["metadata"]["Title"], "Jane Roe - Resume - Product Designer")
        self.assertEqual(set(report["parsers"]), {"pypdf", "pdfplumber"})
        for parser in report["parsers"].values():
            self.assertEqual(parser["sections"], ["summary", "skills", "experience", "projects", "education",
                                                  "certifications", "languages"])
            self.assertTrue(parser["sections_in_order"])
        self.assertEqual((report["ok"], report["problems"], report["warnings"], report["has_email"]), (True, [], [], True))
        self.assertEqual(report["master_mismatches"], [])

    def test_options_that_need_another_option(self):
        """--master needs --resume and --letter needs --vacancy: both stop with one error line."""
        pdf = self.built()
        master = self.write("master-resume.json", resume())
        done = self.check(pdf, "--master", master)
        self.assertEqual((done.returncode, done.stderr.strip()),
                         (1, "error: --master needs --resume (the JSON the PDF was built from)"))
        done = self.check(pdf, "--letter", self.write("cover-letter.md", "Dear team"))
        self.assertEqual((done.returncode, done.stderr.strip()), (1, "error: --letter needs --vacancy (the posting to compare with)"))

    def test_a_keyword_with_a_department_in_it(self):
        """"R & D" is found however the two write it, and it is no "R"."""
        data = resume()
        data["summary"] += " Ran an R & D budget."
        self.write("keywords.json", {"must": ["R & D", "R&D budget", "R &D", "R\u00a0&\u00a0D", "R"]})
        report = self.report(self.built(data), "--keywords", self.folder / "keywords.json")
        self.assertEqual(report["keywords"]["must"]["missing"], ["R"])

    def test_keyword_coverage_is_information(self):
        """Missing keywords are listed with the coverage; they never fail the check."""
        data = resume()
        data["skills"].append({"label": "Languages", "items": "C++, F#, ASP.NET Core, Vue.js, design systems, REST APIs"})
        keywords = self.write("keywords.json", {"must": ["Figma", "REST API", "C++", "Kubernetes|K8s", "Go"],
                                                "nice": ["F#", ".NET", "vue.js", "Design System", "Java"]})
        done = self.check(self.built(data), "--keywords", keywords)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("keywords[must]: 3/5 (60%)  missing: ['Kubernetes|K8s', 'Go']", done.stdout)
        self.assertIn("keywords[nice]: 4/5 (80%)  missing: ['Java']", done.stdout)
        empty = self.write("empty.json", {"must": []})
        self.assertIn("keywords[must]: 0/0 (n/a)", self.check(self.built(), "--keywords", empty).stdout)

    def test_echo_is_a_warning_that_never_changes_the_exit_code(self):
        """5+ words from the posting in the resume or a letter are warnings; the exit code follows the problems."""
        data = resume()
        data["summary"] = "Product designer who will champion product quality across distributed payment teams. " + data["summary"]
        pdf = self.built(data)
        letter = self.write("cover-letter.md", "Dear team,\nI mentor junior designers. Found via Contoso careers page "
                                               "via weekly newsletter digest.\n")
        vacancy = self.write("vacancy.md", VACANCY)
        done = self.check(pdf, "--vacancy", vacancy, "--letter", letter)
        self.assertEqual(done.returncode, 0, done.stdout)
        echoes = [x for x in done.stdout.splitlines() if x.startswith("warning: echo in ")]
        self.assertEqual(echoes, ['warning: echo in resume: "will champion product quality across distributed payment" - '
                                  "5+ words copied from the posting; say it in the candidate's own words, keep the hard keywords"])
        forbid = self.write("forbid.json", ["Figma"])
        done = self.check(pdf, "--vacancy", vacancy, "--forbid", forbid)
        self.assertEqual(done.returncode, 1)
        self.assertIn("warning: echo in resume", done.stdout)

    def test_echo_reads_a_vacancy_with_crlf_and_a_bom(self):
        """A vacancy.md saved with Windows line ends and a byte order mark gives the same echo warnings."""
        data = resume()
        data["summary"] += " Will champion product quality across distributed payment teams."
        pdf = self.built(data)
        plain = self.report(pdf, "--vacancy", self.write("vacancy.md", VACANCY))["echo"]
        windows = self.report(pdf, "--vacancy", self.write("vacancy-win.md", b"\xef\xbb\xbf" + VACANCY.replace("\n", "\r\n").encode()))
        self.assertEqual(windows["echo"], plain)
        self.assertEqual(plain["resume"], ["Will champion product quality across distributed payment"])

    def test_missing_echo_files_are_warnings(self):
        """A missing vacancy or letter is named in a warning; the check still passes."""
        pdf = self.built()
        report = self.report(pdf, "--vacancy", self.folder / "vacancy.md", "--letter", self.folder / "cover-letter.md")
        self.assertTrue(report["ok"])
        self.assertEqual(report["warnings"], ["cover-letter.md: missing or not UTF-8 text - not checked for echo",
                                              "vacancy.md: missing or not UTF-8 text - the echo check was skipped"])

    def test_a_missing_email_fails_unless_allowed(self):
        """Without an e-mail in the text the check fails, unless --no-email-ok says the person gave none."""
        data = resume()
        del data["contact"][1]
        pdf = self.built(data)
        self.assertEqual(self.report(pdf)["problems"], ["no e-mail address found in the extracted text"])
        report = self.report(pdf, "--no-email-ok")
        self.assertEqual((report["ok"], report["has_email"]), (True, False))

    def test_the_page_limit(self):
        """More pages than --max-pages (default 2) fail the check."""
        data = resume()
        for i in range(12):
            job = copy.deepcopy(data["experience"][1])
            job["title"] = f"Product Designer {i + 1}"
            job["bullets"] = ["Designed 150 checkout screens and wired them into a prototype for a busy team."] * 4
            data["experience"].append(job)
        pdf = self.built(data)
        report = self.report(pdf)
        self.assertEqual((report["pages"], report["problems"]), (3, ["3 pages (max 2)"]))
        self.assertTrue(self.report(pdf, "--max-pages", "3")["ok"])
        self.assertEqual(self.report(self.built(), "--max-pages", "1")["problems"], [])

    def test_skills_and_experience_headings_are_required(self):
        """A resume without Skills or Experience fails; a first resume with no jobs at all passes with --resume."""
        data = resume()
        data["skills"] = []
        self.assertIn("pdfplumber: missing section headings ['Skills']", self.report(self.built(data))["problems"])
        data = resume()
        data["experience"] = []
        pdf = self.built(data)
        self.assertIn("pdfplumber: missing section headings ['Professional Experience']", self.report(pdf)["problems"])
        self.assertTrue(self.report(pdf, "--resume", self.folder / "resume.json")["ok"])
        self.assertFalse(self.report(pdf, *self.full())["ok"], "the master has jobs: dropping all of them is a mistake")

    def test_unusual_characters_fail(self):
        """A character outside letters, digits, ASCII and the usual typography is a problem."""
        data = resume()
        data["summary"] += " Cut onboarding drop-off ± 40%."
        report = self.report(self.built(data))
        self.assertIn("pdfplumber: unusual characters ['±'] (may turn into garbage in an ATS)", report["problems"])

    def test_text_the_font_cannot_draw_is_refused(self):
        """Characters the embedded font lacks come out as garbage and fail the check, as the builder warns."""
        data = resume()
        data["languages"] += ", Chinese 中文 (A2)"
        problems = self.report(self.built(data))["problems"]
        self.assertIn("pdfplumber: 2 characters cannot be extracted (font problem) - an ATS will see garbage there", problems)

    def test_previews_in_a_folder_with_spaces(self):
        """PNG previews go to a folder whose path has spaces; a shorter rebuild removes the old extra pages."""
        preview = self.folder / "pre view"
        data = resume()
        for i in range(10):
            data["experience"].append(copy.deepcopy(data["experience"][1]))
            data["experience"][-1]["bullets"] = ["Designed 150 checkout screens and wired them into a prototype."] * 5
        self.assertGreater(self.report(self.built(data), "--preview", preview, "--max-pages", "5")["pages"], 1)
        self.assertIn("page_2.png", [p.name for p in preview.iterdir()])
        report = self.report(self.built(), "--preview", preview)
        self.assertEqual(report["previews"], str(preview))
        self.assertEqual(sorted(p.name for p in preview.iterdir()), ["page_1.png"])

    def test_non_ascii_output_on_a_cp1252_console(self):
        """Printing non-ASCII text does not crash on a Windows console code page."""
        data = resume()
        data["summary"] += " Große Übersicht bei Контосо."
        pdf = self.built(data)
        forbid = self.write("forbid.json", ["Große Übersicht"])
        for extra in ([], ["--json"]):
            with self.subTest(extra=extra):
                done = self.check(pdf, "--forbid", forbid, *extra, env=child_env(PYTHONIOENCODING="cp1252", PYTHONUTF8="0"))
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertNotIn("Traceback", done.stderr)
                self.assertIn("Große Übersicht", done.stdout)

    # Until 2.11.0: a sentence copied from the posting was not reported when a hyphen joined words that the
    # posting writes apart ("cross functional teams ... user friendly features" -> "cross-functional teams ...
    # user-friendly features"): the echo check read "cross-functional" as one word.
    def test_echo_with_hyphenated_words_is_reported(self):
        """A posting sentence copied into a letter is reported when only hyphens were added to it."""
        pdf = self.built()
        vacancy = self.write("vacancy.md", VACANCY)
        echoes = {}
        for name, text in (("as written", "I work closely with cross functional teams to launch user friendly features."),
                           ("hyphenated", "I work closely with cross-functional teams to launch user-friendly features.")):
            letter = self.write("cover-letter.md", f"Dear team,\n{text}\n")
            echoes[name] = self.report(pdf, "--vacancy", vacancy, "--letter", letter)["echo"]["cover-letter.md"]
        self.assertEqual(echoes, {"as written": ["work closely with cross functional teams to launch user friendly features"],
                                  "hyphenated": ["work closely with cross-functional teams to launch user-friendly features"]})


@NEEDS_PDF
class DrawnPdf(Project):
    """PDFs that did not come from the kit's builder: an older builder, a scan, a font that is not embedded."""

    def drawn(self, lines=PLAIN, **options):
        self.count += 1
        return draw_pdf(self.folder / f"drawn_{self.count}.pdf", lines, **options)

    def test_a_plain_text_pdf_passes(self):
        """A one-column PDF with an embedded font, the headings in order and an e-mail passes."""
        report = self.report(self.drawn())
        self.assertEqual((report["ok"], report["warnings"]), (True, []), report["problems"])

    def test_long_dash_dates_are_a_warning(self):
        """A date range joined by a long dash is a warning that names the dates; the exit code stays 0."""
        lines = [line.replace("Mar 2021 - Present", f"Mar 2021 {DASH} Present").replace("2011 - 2015", f"2011{DASH}2015")
                 for line in PLAIN]
        pdf = self.drawn(lines)
        done = self.check(pdf)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn(f"warning: date ranges with a long dash ['Mar 2021 {DASH} Present', '2011{DASH}2015'] - ", done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], "OK")

    def test_sections_out_of_order(self):
        """Headings that a parser reads in another order than the documented one fail the check."""
        swapped = PLAIN[:3] + PLAIN[9:16] + PLAIN[3:9] + PLAIN[16:]
        self.assertEqual(self.report(self.drawn(swapped))["problems"],
                         ["pypdf: sections are extracted out of order", "pdfplumber: sections are extracted out of order"])

    def test_keyword_metadata_is_a_problem(self):
        """Keywords in the file's metadata fail the check: keywords belong in the visible text."""
        self.assertEqual(self.report(self.drawn(keywords="figma, prototyping"))["problems"],
                         ["the PDF carries keyword metadata - keywords belong in the visible text only"])

    def test_a_font_that_is_not_embedded_is_a_problem(self):
        """Text set in a built-in font that is not embedded fails the check."""
        lines = [line for line in PLAIN if not line.startswith("•")]      # WinAnsi Helvetica: plain ASCII only
        problems = self.report(self.drawn(lines, builtin="Helvetica"))["problems"]
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("fonts not embedded: ['Helvetica']"), problems)

    def test_a_pdf_without_text_is_refused(self):
        """A PDF with no extractable text (a scan) fails the check."""
        problems = self.report(self.drawn([]))["problems"]
        for problem in ("pypdf: almost no text extracted - the PDF is not machine-readable",
                        "pdfplumber: almost no text extracted - the PDF is not machine-readable",
                        "no e-mail address found in the extracted text"):
            self.assertIn(problem, problems)

    def test_files_that_are_not_a_readable_pdf(self):
        """An empty, damaged, cut or password-protected file stops with exit code 1 and one error line."""
        from pypdf import PdfWriter
        good = self.drawn()
        writer = PdfWriter(clone_from=str(good))
        writer.encrypt(user_password="open-sesame", algorithm="RC4-128")
        with open(self.folder / "locked.pdf", "wb") as handle:
            writer.write(handle)
        cases = {"garbage.pdf": b"this is not a pdf", "empty.pdf": b"", "cut.pdf": good.read_bytes()[:400]}
        for name, content in cases.items():
            self.write(name, content)
        for name in (*cases, "locked.pdf"):
            with self.subTest(name=name):
                done = self.check(self.folder / name, "--json")
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertRegex(done.stderr.strip().splitlines()[-1], rf"^error: {name} cannot be read as a PDF \(\w+\) - rebuild it$")
                self.assertNotIn("Traceback", done.stderr)
        done = self.check(self.folder / "nowhere.pdf")
        self.assertEqual((done.returncode, done.stderr.strip()), (1, f"error: file not found: {self.folder / 'nowhere.pdf'}"))

    # Until 2.11.0: a range with German (or French, Spanish, ...) month names joined by a long dash, as an
    # older builder or another tool prints it ("Juni 2016 – Februar 2021"), got no warning: the rule knew
    # only English month names.
    def test_long_dash_range_with_other_month_names_is_warned(self):
        """A long-dash date range is a warning whatever the language of its month names."""
        warned = {}
        for dates in (f"Jun 2016 {DASH} Feb 2021", f"Juni 2016 {DASH} Februar 2021", f"juin 2016 {DASH} févr. 2021"):
            lines = [line.replace("Jun 2016 - Feb 2021", dates) for line in PLAIN]
            warned[dates] = [w for w in self.report(self.drawn(lines))["warnings"] if "long dash" in w] != []
        self.assertTrue(warned[f"Jun 2016 {DASH} Feb 2021"], "the English range is reported")
        self.assertEqual(warned, {dates: True for dates in warned})


@NEEDS_PDF
class HiddenText(Project):
    """Text a parser reads but a person does not see: resume-rules.md never allows hidden or white text."""

    def test_white_tiny_and_off_page_text_is_a_problem(self):
        """White or near-white text (gray, RGB or CMYK), text under 4 pt and text outside the page fail the check."""
        def paint(sheet, font):
            sheet.setFont(font, 10)
            sheet.setFillColorRGB(1, 1, 1)
            sheet.drawString(50, 400, "Kubernetes Terraform")
            sheet.setFillGray(0.95)
            sheet.drawString(50, 380, "Golang")
            sheet.setFillColorCMYK(0, 0, 0, 0)
            sheet.drawString(50, 360, "Ansible")
            sheet.setFillGray(0)
            sheet.setFont(font, 2)
            sheet.drawString(50, 340, "Kafka Spark")
            sheet.setFont(font, 10)
            sheet.drawString(-300, 320, "Snowflake")
            sheet.drawString(50, 900, "Airflow")
        report = self.report(draw_pdf(self.folder / "hidden.pdf", PLAIN, paint=paint))
        self.assertEqual(report["hidden_text"], {"white": "Kubernetes Terraform Golang Ansible", "tiny": "Kafka Spark",
                                                 "off-page": "Airflow Snowflake"})
        self.assertEqual(report["problems"], ['hidden text (white or near-white: "Kubernetes Terraform Golang Ansible"; '
                                              'under 4 pt: "Kafka Spark"; outside the page: "Airflow Snowflake") - an ATS '
                                              'reads it but a person does not see it; remove it (hidden keywords are not allowed)'])

    def test_gray_small_and_turned_text_is_not_hidden(self):
        """Gray text, 6 pt text and text turned by 90 degrees (narrow letters included) are visible, not hidden."""
        def paint(sheet, font):
            sheet.setFillGray(0.6)
            sheet.setFont(font, 6)
            sheet.drawString(50, 400, "References available from Northwind Traders")
            sheet.saveState()
            sheet.translate(560, 300)
            sheet.rotate(90)
            sheet.setFillGray(0)
            sheet.setFont(font, 8)
            sheet.drawString(0, 0, "Jane Roe, Springfield, Freedonia")
            sheet.restoreState()
        report = self.report(draw_pdf(self.folder / "visible.pdf", PLAIN, paint=paint))
        self.assertEqual((report["hidden_text"], report["problems"]), ({}, []))

    def test_the_builders_own_output_has_no_hidden_text(self):
        """A two-page resume from build_resume.py, on A4 and on Letter, has no hidden text and no warnings."""
        data = resume()
        for i in range(11):
            job = copy.deepcopy(data["experience"][1])
            job["title"] = f"Product Designer {i + 1}"
            data["experience"].append(job)
        for size in ("a4", "letter"):
            with self.subTest(size=size):
                data["meta"]["page_size"] = size
                report = self.report(self.built(data))
                self.assertEqual(report["pages"], 2)
                self.assertEqual((report["hidden_text"], report["problems"], report["warnings"]), ({}, [], []))


@NEEDS_PDF
@unittest.skipUnless(has("PIL"), "needs Pillow (reportlab installs it)")
class FileSize(Project):
    """Some ATS do not read a large file: Greenhouse stops at 2.5 MB, LinkedIn takes uploads under 2 MB."""

    def big(self, megabytes):
        """A drawn resume with a photo-like picture of random dots, `megabytes` MB in all (within 50 KB)."""
        import random
        from PIL import Image
        from reportlab.lib.utils import ImageReader
        target, side = megabytes * 1_000_000, 600
        for _ in range(4):                        # how big the picture comes out depends on reportlab's encoding
            self.count += 1
            picture = ImageReader(Image.frombytes("RGB", (side, side), random.Random(side).randbytes(side * side * 3)))
            pdf = draw_pdf(self.folder / f"big_{self.count}.pdf", PLAIN,
                           paint=lambda sheet, font: sheet.drawImage(picture, 350, 300, width=150, height=150))
            size = pdf.stat().st_size
            if abs(size - target) < 50_000:
                return pdf
            side = int(side * (target / size) ** 0.5)
        self.fail(f"no file of {megabytes} MB could be drawn (the last had {size} bytes)")

    def test_over_2_mb_is_a_warning_and_over_2_5_mb_a_problem(self):
        """A file over 2 MB passes with a warning that names it; over 2.5 MB the check fails."""
        report = self.report(self.big(2.25))
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(len(report["warnings"]), 1, report["warnings"])
        self.assertRegex(report["warnings"][0], r"^big_\d+\.pdf is 2\.\d\d MB - LinkedIn takes uploads under 2 MB; ")
        report = self.report(self.big(3))
        self.assertEqual(report["warnings"], [])
        self.assertEqual(len(report["problems"]), 1, report["problems"])
        self.assertRegex(report["problems"][0], r"^the file is \d\.\d\d MB \(max 2\.5 MB\) - some ATS \(Greenhouse\) do not read ")


@NEEDS_PDF
class LetterSpacing(Project):
    """Letters spaced out ("S U M M A R Y") are read as single letters, so an ATS does not find the word."""

    def test_letters_spaced_out_are_a_warning(self):
        """A heading printed as single letters - with spaces or with wide character spacing - is a warning; the exit code stays 0."""
        def paint(sheet, font):
            text = sheet.beginText(50, 400)
            text.setFont(font, 11)
            text.setCharSpace(4)
            text.textLine("PORTFOLIO")
            sheet.drawText(text)
        lines = ["S U M M A R Y" if line == "SUMMARY" else line for line in PLAIN]
        done = self.check(draw_pdf(self.folder / "spaced.pdf", lines, paint=paint))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("warning: letter-spaced text ['S U M M A R Y', 'P O R T F O L I O'] - parsers read single letters, "
                      "not the word", done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], "OK")

    def test_four_letters_and_initials_are_not_letter_spacing(self):
        """Four single letters, initials and short words are no warning."""
        lines = PLAIN[:5] + ["U X lead for J. R. R. teams, grades A B C D"] + PLAIN[5:]
        self.assertEqual(self.report(draw_pdf(self.folder / "plain.pdf", lines))["warnings"], [])


@NEEDS_PDF
class OutboxReadsTheReport(Project):
    """career-apply's outbox.py runs this checker with --json and shows its problems and warnings."""

    def test_outbox_check_shows_the_new_problem_and_warning(self):
        """outbox.py check lists hidden text under PROBLEMS with the file name and letter-spacing as a note."""
        outbox = script("career-apply", "outbox.py")
        if not outbox.is_file():
            self.skipTest("career-apply is not next to career-resume-tailor")
        self.write("resume.json", resume())
        (self.root / "career" / "master-resume.json").write_text(json.dumps(resume()), encoding="utf-8")
        self.write("forbid.json", {"claim": ["Kubernetes"], "disclosure": ["Acme Bank"]})
        name = "Jane_Roe_Product-Designer_Contoso.pdf"

        def paint(sheet, font):
            sheet.setFillColorRGB(1, 1, 1)
            sheet.drawString(50, 400, "Terraform Golang")
        draw_pdf(self.folder / name, ["S U M M A R Y" if line == "SUMMARY" else line for line in PLAIN], paint=paint)
        self.write("application.json", {"vacancy": {"key": "other:contoso-product-designer", "title": "Product Designer",
                                                    "company": "Contoso", "url": ""},
                                        "channel": "company-site", "recipient": {"name": "", "address": "", "source": "the posting"},
                                        "attachments": [name], "form_answers": []})
        done = run(outbox, "check", self.folder, cwd=self.root)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("note: letter-spaced text ['S U M M A R Y'] - ", done.stdout)
        self.assertIn(f'PROBLEMS:\n- {name}: hidden text (white or near-white: "Terraform Golang") - ', done.stdout)
        self.assertNotIn("the resume checker failed", done.stdout)


if __name__ == "__main__":
    unittest.main()
