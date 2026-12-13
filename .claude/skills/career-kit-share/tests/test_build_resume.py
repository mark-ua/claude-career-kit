"""build_resume.py: resume.json becomes an ATS-safe PDF (and, on request, a plain DOCX copy).

PDFs are built with the Bitstream Vera fonts that ship inside reportlab (--font), so the
layout is the same on every machine; pypdf and pdfplumber read them back. Only the test of
the font search uses the fonts of the system it runs on."""
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from _kit import child_env, has, load, run, script

BUILD = script("career-resume-tailor", "build_resume.py")
CHECK = script("career-resume-tailor", "check_resume.py")
DASH = "\u2013"
PDF_LIBS = has("reportlab", "pypdf", "pdfplumber")


def vera():
    """(regular, bold) of the Vera fonts inside reportlab, or None."""
    if not has("reportlab"):
        return None
    import reportlab
    folder = Path(reportlab.__file__).resolve().parent / "fonts"
    pair = (folder / "Vera.ttf", folder / "VeraBd.ttf")
    return pair if all(p.is_file() for p in pair) else None


FONTS = vera()
NEEDS_PDF = unittest.skipUnless(PDF_LIBS and FONTS, "needs reportlab (with its Vera fonts), pypdf and pdfplumber")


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


def flat(text):
    return " ".join(text.split())


class Project(unittest.TestCase):
    """A temporary project with one application folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "career" / "applications" / "2026-01-15_Contoso_Product-Designer"
        self.folder.mkdir(parents=True)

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

    def build(self, data, *args, fonts=True, pdf_name="Jane_Roe_Product-Designer_Contoso.pdf", env=None):
        """Write resume.json and run the builder; returns (finished process, pdf path)."""
        source = self.write("resume.json", data)
        pdf = self.folder / pdf_name
        font_args = ["--font", *FONTS] if fonts else []
        return run(BUILD, source, pdf, *font_args, *args, cwd=self.root, env=env), pdf

    def built(self, data, *args, **options):
        done, pdf = self.build(data, *args, **options)
        self.assertEqual(done.returncode, 0, done.stderr)
        return pdf

    def texts(self, pdf):
        """The text of the PDF as pypdf and as pdfplumber read it."""
        import pdfplumber
        from pypdf import PdfReader
        first = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf)).pages)
        with pdfplumber.open(str(pdf)) as document:
            second = "\n".join(page.extract_text() or "" for page in document.pages)
        return first, second


class Functions(unittest.TestCase):
    """The schema and the text rules, read straight from the module (no PDF library needed)."""

    @classmethod
    def setUpClass(cls):
        cls.module = load(BUILD)

    def refused(self, data):
        with self.assertRaises(SystemExit) as stop:
            self.module.validate(data)
        return str(stop.exception)

    def test_only_a_name_is_required(self):
        """Every other section may be missing or null; it becomes empty and is skipped."""
        data = self.module.validate({"name": "Jane Roe", "contact": None, "skills": None, "summary": None})
        self.assertEqual(data["meta"], {})
        for key in ("headline", "summary", "languages"):
            self.assertEqual(data[key], "")
        for key in ("contact", "skills", "experience", "projects", "education", "certifications"):
            self.assertEqual(data[key], [])
        self.assertEqual(self.module.sections(data), [])

    def test_wrong_shapes_are_refused_with_the_place(self):
        """A wrong shape stops the build with a message that names the field."""
        cases = {
            '"name" is required': {"summary": "x"},
            '"experience" must be a list': {"name": "Jane Roe", "experience": {"title": "Designer"}},
            'experience[1] needs "title"': {"name": "Jane Roe", "experience": [{"company": "Northwind"}]},
            'education[1] needs "degree" or "school"': {"name": "Jane Roe", "education": [{"dates": "2015"}]},
            'skills[1] needs "items"': {"name": "Jane Roe", "skills": [{"label": "Tools"}]},
            'skills[1]: "items" must be text': {"name": "Jane Roe", "skills": [{"label": "Tools", "items": ["Figma"]}]},
            'experience[1]: "bullets" must be a list of texts': {"name": "Jane Roe",
                                                                 "experience": [{"title": "Designer", "bullets": "one"}]},
            'contact[1]: "include" must be true or false': {"name": "Jane Roe",
                                                            "contact": [{"text": "x", "include": "no"}]},
            '"meta.labels" may only contain': {"name": "Jane Roe", "meta": {"labels": {"profile": "Profil"}}},
            '"meta.labels" values must be non-empty text': {"name": "Jane Roe", "meta": {"labels": {"summary": " "}}},
            '"summary" must be text': {"name": "Jane Roe", "summary": ["one", "two"]},
        }
        for message, data in cases.items():
            with self.subTest(message=message):
                self.assertIn(message, self.refused(data))

    def test_numbers_become_text_and_blank_bullets_are_dropped(self):
        """"dates": 2015 is read as the text "2015"; empty bullets are not printed."""
        data = self.module.validate({"name": "Jane Roe", "education": [{"school": "Freedonia State University",
                                                                         "dates": 2015}],
                                     "experience": [{"title": "Designer", "bullets": ["One.", "  ", ""]}]})
        self.assertEqual(data["education"][0]["dates"], "2015")
        self.assertEqual(data["experience"][0]["bullets"], ["One."])

    def test_page_size_comes_from_the_option_then_meta_then_a4(self):
        """--page-size wins over meta.page_size; without both the page is A4; other sizes are refused."""
        size = self.module.page_size_of
        self.assertEqual(size({"meta": {}}, None), "a4")
        self.assertEqual(size({"meta": {"page_size": "Letter "}}, None), "letter")
        self.assertEqual(size({"meta": {"page_size": "letter"}}, "A4"), "a4")
        with self.assertRaises(SystemExit) as stop:
            size({"meta": {"page_size": "legal"}}, None)
        self.assertIn('page size must be "a4" or "letter", got "legal"', str(stop.exception))

    def test_date_fields_get_a_plain_hyphen(self):
        """In a date field a range joined by a long dash is printed with " - " (Workday splits only on "-")."""
        convert = self.module.ascii_dates
        cases = {f"Mar 2019 {DASH} Jun 2023": "Mar 2019 - Jun 2023", f"2019 {DASH} Present": "2019 - Present",
                 f"2016{DASH}17": "2016 - 17", f"Feb \u2014 Aug 2021": "Feb - Aug 2021",
                 f"03/2019 {DASH} 06/2023": "03/2019 - 06/2023", f"März 2019 {DASH} heute": "März 2019 - heute"}
        for before, after in cases.items():
            with self.subTest(before=before):
                self.assertEqual(convert({"dates": before})["dates"], after)
                self.assertEqual(convert({"issued": before})["issued"], after)

    def test_date_fields_in_any_language_get_a_plain_hyphen(self):
        """Every dash between two dates in a date field becomes " - ", whatever the language of the months."""
        convert = self.module.ascii_dates
        cases = {f"Juni 2016 {DASH} Februar 2021": "Juni 2016 - Februar 2021", f"mars 2019 {DASH} juin 2023": "mars 2019 - juin 2023",
                 f"Sept. 2011 {DASH} Juni 2015": "Sept. 2011 - Juni 2015", f"черв. 2016 {DASH} лют. 2021": "черв. 2016 - лют. 2021",
                 f"Februar {chr(0x2014)} August 2021": "Februar - August 2021", f"06.2016{DASH}02.2021": "06.2016 - 02.2021"}
        for before, after in cases.items():
            with self.subTest(before=before):
                self.assertEqual(convert({"dates": before, "year": before})["dates"], after)
                self.assertEqual(convert({"dates": before, "year": before})["year"], after)

    def test_a_year_to_a_month_of_any_language_in_a_sentence(self):
        """In other text "2016 – Februar 2021" gets a plain hyphen; a dash between a year and other words stays."""
        convert = self.module.ascii_dates
        self.assertEqual(convert({"intro": f"Designed payment screens for Contoso, Juni 2016 {DASH} Februar 2021."})["intro"],
                         "Designed payment screens for Contoso, Juni 2016 - Februar 2021.")
        self.assertEqual(convert({"bullets": [f"juin 2016 {DASH} févr. 2021 (CDI)"]})["bullets"], ["juin 2016 - févr. 2021 (CDI)"])
        for kept in (f"Started in 2019 {chr(0x2014)} over 2021 the library grew to 400 components.",
                     f"Founded 2019 {DASH} by 2021 it served 300 customers."):
            with self.subTest(kept=kept):
                self.assertEqual(convert({"intro": kept})["intro"], kept)

    def test_an_unconfirmed_issue_date_keeps_its_marker(self):
        """A certificate year taken from an "issued" date marked "(unconfirmed)" is printed with the marker."""
        line = self.module.cert_line
        self.assertEqual(line({"name": "UX Design Professional", "issuer": "Proseware", "issued": "May 2019 (unconfirmed)"}),
                         "UX Design Professional, Proseware, 2019 (unconfirmed)")
        self.assertEqual(line({"name": "UX Design Professional", "issued": "2019 ( Unconfirmed )"}),
                         "UX Design Professional, 2019 (unconfirmed)")
        self.assertEqual(line({"name": "First Aid", "issued": "(unconfirmed)"}), "First Aid")

    # Until 2.11.0: the bullet sign the builder draws itself was left out of the glyph check, so a font without
    # "•" (Songti.ttc, which macOS ships for Chinese) printed garbage bullets without a warning.
    def test_the_bullet_sign_is_checked_like_the_text(self):
        """The texts checked for missing glyphs include "•" when the resume has bullets, and not otherwise."""
        self.assertIn("•", self.module.printed_texts(self.module.validate(resume())))
        bare = {"name": "Jane Roe", "summary": "Product designer.", "skills": [{"label": "Tools", "items": "Figma"}]}
        self.assertNotIn("•", self.module.printed_texts(self.module.validate(bare)))

    def test_link_targets_are_written_in_ascii(self):
        """A link target with non-ASCII letters is %-encoded as UTF-8; an ASCII target stays as written."""
        link = self.module.ascii_link
        self.assertEqual(link("https://www.linkedin.com/in/rené-roe/"), "https://www.linkedin.com/in/ren%C3%A9-roe/")
        self.assertEqual(link("https://example.com/жанна?tab=about&lang=en#top"),
                         "https://example.com/%D0%B6%D0%B0%D0%BD%D0%BD%D0%B0?tab=about&lang=en#top")
        for kept in ("mailto:jane.roe@example.com", "https://example.com/in/jane-roe/?a=1&b=%20"):
            self.assertEqual(link(kept), kept)

    def test_dashes_in_sentences_and_links_stay(self):
        """In other text only date ranges change: a dash in a sentence, a path or a link stays as written."""
        convert = self.module.ascii_dates
        data = {"intro": f"Grew the library 2019{DASH}2023 to 400 components.", "bullets": ["2020 \u2014 now it serves 300 customers.",
                                                                                            f"See example.com/2019{DASH}2020/notes."],
                "link": f"https://example.com/2019{DASH}2020/", "url": f"https://example.com/2019{DASH}2020/"}
        out = convert(data)
        self.assertEqual(out["intro"], "Grew the library 2019 - 2023 to 400 components.")
        self.assertEqual(out["bullets"], data["bullets"])
        self.assertEqual((out["link"], out["url"]), (data["link"], data["url"]))

    def test_a_certificate_prints_name_issuer_and_year(self):
        """Of a certification only the name, the issuer and the year are printed."""
        line = self.module.cert_line
        self.assertEqual(line({"name": "UX Design Professional", "issuer": "Proseware", "issued": "May 2019"}),
                         "UX Design Professional, Proseware, 2019")
        self.assertEqual(line({"name": "Scrum Master", "year": "2020", "issued": "May 2019"}), "Scrum Master, 2020")
        self.assertEqual(line({"name": "First Aid"}), "First Aid")

    def test_contact_is_one_line_up_to_three_items(self):
        """Up to three contact items share one line; more are split into two balanced lines."""
        lines = self.module.contact_lines
        self.assertEqual(lines([1, 2, 3]), [[1, 2, 3]])
        self.assertEqual(lines([1, 2, 3, 4, 5]), [[1, 2], [3, 4, 5]])
        self.assertEqual(lines([]), [])

    def test_control_characters_are_dropped(self):
        """Control characters that break PDF and DOCX writers are removed; tabs and line breaks stay."""
        self.assertEqual(self.module.clean({"a": ["x\x00y\x0bz\x1f", "t\tn\n"]}), {"a": ["xyz", "t\tn\n"]})

    def test_fonts_are_found_by_family_order_in_subfolders(self):
        """The first family in the documented order wins, wherever under a font folder its files are."""
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "share-fonts", Path(tmp) / "home-fonts"
            for path in (second / "truetype" / "dejavu" / "DejaVuSans.ttf", second / "truetype" / "dejavu" / "DejaVuSans-Bold.ttf",
                         first / "truetype" / "liberation" / "LiberationSans-Regular.ttf",
                         first / "truetype" / "liberation" / "LiberationSans-Bold.ttf",
                         second / "Arimo-Regular.ttf"):                                   # no bold: not usable
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"")
            saved = self.module.font_dirs
            self.addCleanup(setattr, self.module, "font_dirs", saved)
            self.module.font_dirs = lambda: [second, first]
            family, regular, bold = self.module.find_fonts(None)
            self.assertEqual((family, regular.name, bold.name),
                             ("LiberationSans", "LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"))
            self.module.font_dirs = lambda: []
            with self.assertRaises(SystemExit) as stop:
                self.module.find_fonts(None)
            self.assertIn("no usable TrueType font found", str(stop.exception))
            self.assertIn("--font REGULAR.ttf BOLD.ttf", str(stop.exception))

    def test_linux_font_folders_of_the_user_are_searched(self):
        """~/.local/share/fonts and ~/.fonts are among the folders searched."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for sub in (".fonts", os.path.join(".local", "share", "fonts")):
                (home / sub).mkdir(parents=True)
            saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
            for key, value in saved.items():
                self.addCleanup(lambda k=key, v=value: os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None))
            os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
            folders = [str(d) for d in self.module.font_dirs()]
        self.assertIn(str(home / ".fonts"), folders)
        self.assertIn(str(home / ".local" / "share" / "fonts"), folders)

    def test_explicit_font_files_must_exist(self):
        """--font with a file that does not exist stops with its name."""
        with self.assertRaises(SystemExit) as stop:
            self.module.find_fonts(["nowhere-regular.ttf", "nowhere-bold.ttf"])
        self.assertIn("font file not found: nowhere-regular.ttf", str(stop.exception))

    @unittest.skipUnless(FONTS, "needs reportlab with its Vera fonts")
    def test_explicit_fonts_must_be_truetype_fonts_that_can_be_embedded(self):
        """--font with an OpenType (CFF), empty or damaged file stops with an "error:" that names the file."""
        with tempfile.TemporaryDirectory() as tmp:
            cases = {"NotoSansCJK-Regular.otf": b"OTTO" + bytes(200), "empty.ttf": b"", "notes.ttf": b"not a font at all",
                     "cut.ttf": FONTS[0].read_bytes()[:3000]}
            for name, content in cases.items():
                with self.subTest(name=name):
                    path = Path(tmp) / name
                    path.write_bytes(content)
                    with self.assertRaises(SystemExit) as stop:
                        self.module.find_fonts([str(path), str(FONTS[1])])
                    self.assertTrue(str(stop.exception).startswith(f"error: {path} cannot be embedded ("), stop.exception)
                    self.assertIn("pass TrueType fonts (.ttf) with --font", str(stop.exception))
            self.assertEqual(self.module.find_fonts([str(FONTS[0]), str(FONTS[1])]), ("ResumeFont", FONTS[0], FONTS[1]))


@NEEDS_PDF
class Build(Project):
    def test_a_pdf_is_built_and_named_with_its_font_and_page(self):
        """The builder writes the PDF and says which font and page size it used."""
        done, pdf = self.build(resume())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertIn(f"pdf: {pdf} (font: ResumeFont, page: a4)", done.stdout)
        self.assertNotIn("warning", done.stdout)

    def test_every_optional_section_may_be_missing_or_empty(self):
        """A resume with only a name, or with every list empty, builds without empty headings."""
        empty = {"name": "Jane Roe", "meta": {}, "headline": "", "contact": [], "summary": "", "skills": [],
                 "experience": [], "projects": [], "education": [], "certifications": [], "languages": ""}
        for data in ({"name": "Jane Roe"}, empty):
            with self.subTest(keys=len(data)):
                pdf = self.built(data)
                for text in self.texts(pdf):
                    self.assertEqual(flat(text), "Jane Roe")

    def test_text_comes_out_in_reading_order(self):
        """Both parsers read the header, then the sections in the documented order, each line whole."""
        pdf = self.built(resume())
        expected = ["Jane Roe", "Product Designer | Design Systems | Figma, Prototyping",
                    "Springfield, Freedonia (UTC+1) | jane.roe@example.com | example.com/in/jane-roe",
                    "SUMMARY", "Product designer with 8 years", "SKILLS",
                    "Design: Figma, Prototyping, Design systems, User research, Usability testing", "PROFESSIONAL EXPERIENCE",
                    "Senior Product Designer", "Northwind Traders | Springfield, Freedonia (Remote) | Mar 2021 - Present",
                    "Design owner for a grocery delivery app", "Built a Figma library of 400 components",
                    "Product Designer", "Fabrikam | Springfield, Freedonia | Jun 2016 - Feb 2021", "PROJECTS", "Open icon kit",
                    "EDUCATION", "BSc, Computer Science", "Freedonia State University | 2011 - 2015", "CERTIFICATIONS",
                    "UX Design Professional, Proseware, 2019", "LANGUAGES", "English (C1), Freedonian (native)"]
        for parser, text in zip(("pypdf", "pdfplumber"), self.texts(pdf)):
            with self.subTest(parser=parser):
                text, at = flat(text), 0
                for part in expected:
                    found = text.find(part, at)
                    self.assertGreaterEqual(found, 0, f"{part!r} not found after position {at} in {text!r}")
                    at = found + len(part)

    def test_excluded_items_and_unknown_keys_are_not_printed(self):
        """"include": false keeps an item out of the output; notes and other unknown keys are never printed."""
        data = resume()
        data["experience"][1]["include"] = False
        data["skills"][1]["include"] = False
        data["contact"][0]["include"] = False
        data["experience"][0]["note"] = "Internal remark NOTE-1"
        data["meta"]["notes"] = "Internal remark NOTE-2"
        data["certifications"][0]["credential_id"] = "CRED-SECRET"
        text = flat(self.texts(self.built(data))[1])
        for absent in ("Fabrikam", "Discovery workshops", "Springfield, Freedonia (UTC+1)", "NOTE-1", "NOTE-2", "CRED-SECRET",
                       "example.com/cert"):
            self.assertNotIn(absent, text)
        self.assertIn("Northwind Traders", text)

    def test_dates_are_printed_with_a_hyphen_and_the_json_is_not_changed(self):
        """The PDF shows " - " in date ranges; resume.json keeps the master's long dash for --master."""
        data = resume()
        data["experience"][1]["dates"] = f"2016{DASH}2021"
        done, pdf = self.build(data)
        self.assertEqual(done.returncode, 0, done.stderr)
        for text in self.texts(pdf):
            self.assertIn("Mar 2021 - Present", text)
            self.assertIn("2016 - 2021", text)
            self.assertNotIn(DASH, text)
        self.assertEqual(json.loads((self.folder / "resume.json").read_text(encoding="utf-8")), data)

    def test_markup_characters_are_printed_as_written(self):
        """&, <, > and a literal <b> in any field are printed as text, never read as markup."""
        markup = 'R&D <b>bold</b> a<b & c>d "q" &amp; <br/> <font color="red">x</font>'
        data = resume()
        data["meta"]["labels"] = {"summary": "Profile & <Goals>"}
        data["name"] = "Jane <b>Roe</b> & Co"
        data["headline"] = data["summary"] = data["languages"] = markup
        data["contact"][0]["text"] = "A & B <i>"
        data["skills"][0] = {"label": "R&D <b>", "items": markup}
        data["experience"][0].update(title=markup, company="AT&T <Labs>", location="<Remote>", intro=markup, bullets=[markup])
        data["projects"][0].update(name=markup, description=markup, bullets=[markup])
        data["education"][0].update(degree=markup, school="A&M <U>")
        data["certifications"][0].update(name="Cert <b>&", issuer="I&I <x>")
        text = flat(self.texts(self.built(data))[1])
        for part in ("Jane <b>Roe</b> & Co", "PROFILE & <GOALS>", "A & B <i>", "R&D <b>: " + markup, "AT&T <Labs> | <Remote>",
                     "A&M <U> | 2011 - 2015", "Cert <b>&, I&I <x>, 2019"):
            self.assertIn(part, text)
        self.assertEqual(text.count(markup), 11)            # every field that holds it

    def test_long_values_lose_no_text_and_stay_on_the_page(self):
        """A 300-character title, a 600-character bullet, a URL without spaces and 40 skills wrap inside the page."""
        data = resume()
        title = ("Senior Product Designer and Design Systems Lead for Payments Experience " * 5)[:300]
        bullet = ("Designed and maintained a shared component layer between eleven product teams. " * 8)[:600]
        url = "https://example.com/" + "/".join(f"segment{i:02d}" for i in range(30))
        skills = ", ".join(f"Tool{i:02d}" for i in range(40))
        data["experience"][0]["title"] = title
        data["experience"][0]["bullets"].append(bullet)
        data["projects"][0]["description"] = url
        data["skills"].append({"label": "Tools", "items": skills})
        pdf = self.built(data)
        for text in self.texts(pdf):
            squeezed = re.sub(r"\s+", "", text)
            for value in (title, bullet, url, skills):
                self.assertIn(re.sub(r"\s+", "", value), squeezed)
        import pdfplumber
        with pdfplumber.open(str(pdf)) as document:
            for page in document.pages:
                outside = [c["text"] for c in page.chars
                           if c["x0"] < 0 or c["x1"] > page.width or c["top"] < 0 or c["bottom"] > page.height]
                self.assertEqual(outside, [])

    def test_links_are_real_link_annotations(self):
        """A contact item with "link" becomes a clickable link whose target both parsers read back."""
        from pypdf import PdfReader
        data = resume()
        data["contact"][2]["link"] = "https://example.com/in/jane-roe/?tab=about&lang=en"
        pdf = self.built(data)
        targets = [note.get_object()["/A"]["/URI"] for note in PdfReader(str(pdf)).pages[0]["/Annots"]]
        self.assertEqual(targets, ["mailto:jane.roe@example.com", "https://example.com/in/jane-roe/?tab=about&lang=en"])
        import pdfplumber
        with pdfplumber.open(str(pdf)) as document:
            self.assertEqual([h["uri"] for h in document.pages[0].hyperlinks], targets)

    def test_labels_rename_the_headings(self):
        """meta.labels replaces the English headings; the others stay."""
        data = resume()
        data["meta"]["labels"] = {"summary": "Profil", "experience": "Berufserfahrung", "education": "Ausbildung"}
        text = self.texts(self.built(data))[1].splitlines()
        for heading in ("PROFIL", "SKILLS", "BERUFSERFAHRUNG", "PROJECTS", "AUSBILDUNG", "CERTIFICATIONS", "LANGUAGES"):
            self.assertIn(heading, text)
        self.assertNotIn("SUMMARY", text)

    def test_page_size_letter_a4_and_a_wrong_value(self):
        """meta.page_size or --page-size sets A4 or Letter; any other size stops the build."""
        from pypdf import PdfReader
        cases = [("letter", [], (612, 792)), ("a4", [], (595, 842)), ("a4", ["--page-size", "letter"], (612, 792)),
                 (None, [], (595, 842))]
        for size, extra, box in cases:
            with self.subTest(size=size, extra=extra):
                data = resume()
                if size:
                    data["meta"]["page_size"] = size
                else:
                    del data["meta"]["page_size"]
                page = PdfReader(str(self.built(data, *extra))).pages[0].mediabox
                self.assertEqual((round(float(page.width)), round(float(page.height))), box)
        data = resume()
        data["meta"]["page_size"] = "legal"
        done, _ = self.build(data)
        self.assertEqual(done.returncode, 1)
        self.assertIn('error: page size must be "a4" or "letter", got "legal"', done.stderr)

    def test_metadata_carries_the_name_and_role_only(self):
        """Title, author and subject name the person and the role; no keywords, no local path."""
        from pypdf import PdfReader
        pdf = self.built(resume())
        meta = PdfReader(str(pdf)).metadata
        self.assertEqual((meta.get("/Title"), meta.get("/Author"), meta.get("/Subject")),
                         ("Jane Roe - Resume - Product Designer", "Jane Roe", "Product Designer resume"))
        self.assertFalse(meta.get("/Keywords"))
        raw = pdf.read_bytes()
        for local in (str(self.root), str(Path.home()), self.folder.name):
            self.assertNotIn(local.encode("utf-8"), raw)
            self.assertFalse([v for v in meta.values() if local in str(v)])

    def test_a_character_the_font_lacks_is_reported(self):
        """Text the embedded font cannot draw (here Cyrillic and CJK in Vera) is named in a warning."""
        data = resume()
        data["languages"] = "English (C1), Bulgarian Бълг (B1), Chinese 中文 (A2)"
        done, pdf = self.build(data)
        self.assertEqual(done.returncode, 0, done.stderr)
        warning = [line for line in done.stdout.splitlines() if line.startswith("warning: the font has no glyph for")]
        self.assertEqual(len(warning), 1, done.stdout)
        for char in "Бълг中文":
            self.assertIn(char, warning[0])
        self.assertIn("the checker will refuse it", warning[0])

    def test_cyrillic_and_accented_text_with_a_system_font(self):
        """The default font search finds a font that draws Cyrillic and accented Latin; the text reads back."""
        data = resume()
        data["name"] = "Жанна Roé"
        data["summary"] += " Досвід у дизайні. Zürich, Córdoba."
        done, pdf = self.build(data, fonts=False)
        if done.returncode and "no usable TrueType font found" in done.stderr:
            self.skipTest("no TrueType font on this system")
        self.assertEqual(done.returncode, 0, done.stderr)
        if "warning: the font has no glyph" in done.stdout:
            self.skipTest(f"the system font does not cover Cyrillic: {done.stdout}")
        text = flat(self.texts(pdf)[1])
        self.assertIn("Жанна Roé", text)
        self.assertIn("Досвід у дизайні. Zürich, Córdoba.", text)

    @unittest.skipUnless(has("docx"), "needs python-docx")
    def test_docx_is_a_plain_copy(self):
        """--docx writes the same text in the same order, with plain hyphens in dates and no clickable links."""
        import docx
        target = self.folder / "Word copy" / "Jane_Roe_Product-Designer_Contoso.docx"
        done, pdf = self.build(resume(), "--docx", target)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"docx: {target}", done.stdout)
        document = docx.Document(str(target))
        lines = [p.text for p in document.paragraphs]
        self.assertEqual(lines[:4], ["Jane Roe", "Product Designer | Design Systems | Figma, Prototyping",
                                     "Springfield, Freedonia (UTC+1)  |  jane.roe@example.com  |  example.com/in/jane-roe",
                                     "SUMMARY"])
        self.assertIn("Northwind Traders  |  Springfield, Freedonia (Remote)  |  Mar 2021 - Present", lines)
        self.assertLess(lines.index("PROFESSIONAL EXPERIENCE"), lines.index("EDUCATION"))
        bullets = [p.text for p in document.paragraphs if p.style.name == "List Bullet"]
        self.assertIn("UX Design Professional, Proseware, 2019", bullets)
        self.assertFalse([r for r in document.part.rels.values() if r.reltype.endswith("/hyperlink")])
        self.assertEqual((document.core_properties.author, document.core_properties.title), ("Jane Roe", "Jane Roe - Resume"))

    def test_problems_are_said_in_one_line(self):
        """A missing, broken or wrong file stops with exit code 1 and an "error:" line, not a traceback."""
        cases = {"file not found": None, "is not valid JSON": b'{"name": "Jane Roe",}',
                 "is not UTF-8": '{"name": "Jane Roé"}'.encode("utf-16"),
                 'experience[1] needs "title"': json.dumps({"name": "Jane Roe", "experience": [{"company": "X"}]}).encode()}
        for message, content in cases.items():
            with self.subTest(message=message):
                source = self.folder / "case.json"
                if source.exists():
                    source.unlink()
                if content is not None:
                    source.write_bytes(content)
                done = run(BUILD, source, self.folder / "out.pdf", "--font", *FONTS, cwd=self.root)
                self.assertEqual(done.returncode, 1)
                self.assertIn("error: ", done.stderr)
                self.assertIn(message, done.stderr)
                self.assertNotIn("Traceback", done.stderr)
        done = run(BUILD, self.write("resume.json", resume()), self.folder / "out.pdf", "--font",
                   self.folder / "missing.ttf", FONTS[1], cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("error: font file not found", done.stderr)

    def test_a_file_with_a_bom_is_read(self):
        """resume.json saved with a byte order mark (Windows Notepad) is read like any other."""
        source = self.write("resume.json", b"\xef\xbb\xbf" + json.dumps(resume()).encode("utf-8"))
        done = run(BUILD, source, self.folder / "out.pdf", "--font", *FONTS, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_non_ascii_output_on_a_cp1252_console(self):
        """Printing a path with Cyrillic letters does not crash on a Windows console code page."""
        folder = self.folder / "Резюме Résumé"
        done, pdf = self.build(resume(), pdf_name=str(Path(folder.name) / "Jane_Roe.pdf"),
                               env=child_env(PYTHONIOENCODING="cp1252", PYTHONUTF8="0"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(folder.name, done.stdout)
        self.assertTrue(pdf.is_file())

    # Until 2.11.0: a date range written with German or French month names kept its long dash in the
    # PDF ("Juni 2016 – Februar 2021", "mars 2019 – juin 2023"): the date rule knew only English month names.
    def test_dates_with_other_month_names_get_a_plain_hyphen(self):
        """Every range in a date field is printed with a plain hyphen, whatever the language of its months."""
        data = resume()
        data["experience"][1]["dates"] = f"Juni 2016 {DASH} Februar 2021"
        data["projects"][0]["dates"] = f"mars 2019 {DASH} juin 2023"
        data["education"][0]["dates"] = f"Sept. 2011 {DASH} Juni 2015"
        text = flat(self.texts(self.built(data))[1])
        printed = {d: d.replace(f" {DASH} ", " - ") in text for d in
                   (f"Mar 2021 {DASH} Present", f"Juni 2016 {DASH} Februar 2021", f"mars 2019 {DASH} juin 2023",
                    f"Sept. 2011 {DASH} Juni 2015")}
        self.assertTrue(printed[f"Mar 2021 {DASH} Present"], "the English range is converted")
        self.assertEqual(printed, {d: True for d in printed})
        self.assertNotIn(DASH, text)

    # Until 2.11.0: a certificate whose "issued" carried the marker ("May 2019 (unconfirmed)") was printed
    # as "..., Proseware, 2019" - the year without the marker - and the resume passed the check.
    def test_an_unconfirmed_certificate_year_fails_the_check(self):
        """A year taken from an "issued" date marked "(unconfirmed)" is printed with the marker, so the check refuses it."""
        pdf = self.built(resume())
        control = run(CHECK, pdf, "--resume", self.folder / "resume.json", cwd=self.root)
        self.assertEqual(control.returncode, 0, control.stdout + control.stderr)
        data = resume()
        data["certifications"][0]["issued"] = "May 2019 (unconfirmed)"
        pdf = self.built(data)
        self.assertIn("UX Design Professional, Proseware, 2019 (unconfirmed)", flat(self.texts(pdf)[1]))
        check = run(CHECK, pdf, "--resume", self.folder / "resume.json", cwd=self.root)
        self.assertEqual(check.returncode, 1, check.stdout)
        self.assertIn('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out', check.stdout)

    # Until 2.11.0: --font with an OpenType/CFF font (.otf, or a .ttc collection such as Noto Sans CJK - the
    # fonts that cover Chinese or Japanese) ended the build with a reportlab TTFError traceback.
    def test_a_font_that_is_not_truetype_stops_with_one_error_line(self):
        """A font file reportlab cannot embed stops the build with one "error:" line that names it; no PDF is written."""
        otf = self.write("NotoSansCJK-Regular.otf", b"OTTO" + bytes(200))
        out = self.folder / "out.pdf"
        done = run(BUILD, self.write("resume.json", resume()), out, "--font", otf, FONTS[1], cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("Traceback", done.stderr)
        self.assertTrue(done.stderr.startswith(f"error: {otf} cannot be embedded ("), done.stderr)
        self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)
        self.assertFalse(out.exists())

    # Until 2.11.0: a link target with an accented letter was written as a Latin-1 byte, which pdfplumber
    # misread: the checker stopped with "cannot be read as a PDF (UnicodeDecodeError)" or read garbage.
    def test_a_link_with_an_accented_letter_is_written_in_ascii(self):
        """A link target with non-ASCII letters is stored %-encoded; both parsers read it, the visible text is unchanged."""
        from pypdf import PdfReader
        data = resume()
        data["contact"][2] = {"text": "linkedin.com/in/rené-roe", "link": "https://www.linkedin.com/in/rené-roe/"}
        pdf = self.built(data)
        targets = [note.get_object()["/A"]["/URI"] for note in PdfReader(str(pdf)).pages[0]["/Annots"]]
        self.assertEqual(targets, ["mailto:jane.roe@example.com", "https://www.linkedin.com/in/ren%C3%A9-roe/"])
        import pdfplumber
        with pdfplumber.open(str(pdf)) as document:
            self.assertEqual([h["uri"] for h in document.pages[0].hyperlinks], targets)
        self.assertIn("linkedin.com/in/rené-roe", self.texts(pdf)[1])
        self.assertEqual(json.loads((self.folder / "resume.json").read_text(encoding="utf-8")), data)


if __name__ == "__main__":
    unittest.main()
