"""check_resume.py, the truth checks: titles, employers and dates against the master resume,
terms that must not be claimed or named (forbid.json, in the text, the metadata and link targets),
"(unconfirmed)" and [placeholders]. The fixtures are those of test_check_resume.py."""
import json
import unittest

from test_check_resume import NEEDS_PDF, PLAIN, Project, draw_pdf, resume

# Where a marker can stand in a printed resume: (section, how to put the text there).
PLACES = {"headline": lambda d, t: d.__setitem__("headline", d["headline"] + t),
          "contact": lambda d, t: d["contact"].append({"text": "+00 000" + t}),
          "skills": lambda d, t: d["skills"][0].__setitem__("items", "Figma" + t),
          "title": lambda d, t: d["experience"][0].__setitem__("title", "Senior Product Designer" + t),
          "dates": lambda d, t: d["experience"][1].__setitem__("dates", "2016 - 2021" + t),
          "bullet": lambda d, t: d["experience"][0]["bullets"].append("Cut costs by 30%" + t),
          "project": lambda d, t: d["projects"][0].__setitem__("description", "Used by 4 teams" + t),
          "education": lambda d, t: d["education"][0].__setitem__("school", "Freedonia University" + t),
          "certificate": lambda d, t: d["certifications"][0].__setitem__("issuer", "Proseware" + t),
          "languages": lambda d, t: d.__setitem__("languages", d["languages"] + t)}


@NEEDS_PDF
class Truth(Project):
    def test_a_changed_job_fails_the_master_comparison(self):
        """A title, employer or date that differs from the master resume fails the check and is named."""
        for key, value in (("title", "Head of Design"), ("company", "Northwind Traders Ltd"), ("dates", "2019 - Present")):
            with self.subTest(key=key):
                data = resume()
                data["experience"][0][key] = value
                pdf = self.built(data)
                report = self.report(pdf, *self.full())
                self.assertFalse(report["ok"])
                self.assertEqual(len(report["master_mismatches"]), 1)
                self.assertIn("does not match any job in the master resume", report["problems"][0])
        trimmed = resume()
        del trimmed["experience"][1]
        self.assertTrue(self.report(self.built(trimmed), *self.full())["ok"])

    def test_a_translated_resume_passes_through_original(self):
        """Headings from meta.labels, jobs compared through "original" and the name through meta.original_name."""
        data = resume()
        data["meta"]["labels"] = {"summary": "Profil", "skills": "Kenntnisse", "experience": "Berufserfahrung",
                                  "projects": "Projekte", "education": "Ausbildung", "certifications": "Zertifikate",
                                  "languages": "Sprachen"}
        data["meta"]["original_name"] = "Jane Roe"
        data["name"] = "Jane Roé"
        for job in data["experience"]:
            job["original"] = {k: job[k] for k in ("title", "company", "dates")}
        data["experience"][0].update(title="Senior Produktdesignerin", dates="März 2021 - heute")
        pdf = self.built(data)
        self.assertTrue(self.report(pdf, *self.full())["ok"])
        without_resume = self.report(pdf)
        self.assertIn("pdfplumber: missing section headings ['Skills', 'Professional Experience']", without_resume["problems"])
        data["meta"]["original_name"] = "Jane Roe-Smith"
        self.write("resume.json", data)
        self.assertIn("name differs from the master resume", self.report(pdf, *self.full())["problems"])

    def test_forbidden_terms_are_found_in_any_case_spacing_or_place(self):
        """A claim or disclosure term fails the check in another case, with other spacing, in a URL or an e-mail."""
        cases = {"case": ("summary", " Ran KUBERNETES upgrades."),
                 "spacing": ("summary", " Designed payment screens for ACME\u00a0 bank."),
                 "url": ("summary", " Case study: example.com/acme-bank/payments."),
                 "e-mail": ("summary", " Reference: jane.roe@acme-bank.example."),
                 "plural": ("summary", " Ran Kubernetes clusters for Acme Banks.")}
        for name, (key, extra) in cases.items():
            with self.subTest(name=name):
                data = resume()
                data[key] += extra
                report = self.report(self.built(data), *self.full())
                self.assertFalse(report["ok"])
                self.assertTrue(report["forbidden_found"])
                self.assertTrue(report["problems"][0].startswith("forbidden terms present: "))

    def test_forbidden_terms_in_metadata_and_link_targets(self):
        """A forbidden term only in the PDF's title or in a link target fails with its own message."""
        data = resume()
        data["meta"]["target_role"] = "Product Designer for Acme Bank"
        report = self.report(self.built(data), *self.full())
        self.assertEqual(report["forbidden_found"], ["Acme Bank"])
        self.assertTrue(report["problems"][0].startswith("forbidden terms in the PDF's title, subject or link targets"))
        data = resume()
        data["contact"][2]["link"] = "https://example.com/acme-bank/jane"
        self.assertEqual(self.report(self.built(data), *self.full())["forbidden_found"], ["Acme Bank"])

    def test_a_forbidden_term_split_by_a_line_break(self):
        """A forbidden name that starts on one line and ends on the next is still found."""
        lines = list(PLAIN)
        lines[4] = "Product designer with 8 years in web and mobile apps for Acme"
        lines[5] = "Bank back office and grocery delivery."
        pdf = draw_pdf(self.folder / "drawn.pdf", lines)
        forbid = self.write("forbid.json", {"disclosure": ["Acme Bank"]})
        self.assertEqual(self.report(pdf, "--forbid", forbid)["forbidden_found"], ["Acme Bank"])

    def test_a_forbid_file_of_the_wrong_shape_is_refused(self):
        """forbid.json that is not a list of terms (or an object of lists) stops the check, never passes it."""
        pdf = self.built()
        for content in ({"claim": {"Kubernetes": True}}, [1, 2], "not json"):
            with self.subTest(content=content):
                forbid = self.write("forbid.json", content if not isinstance(content, str) else content.encode())
                done = self.check(pdf, "--forbid", forbid)
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith("error: "), done.stderr)

    def test_unconfirmed_in_any_section_fails(self):
        """"(unconfirmed)" anywhere in the printed resume fails the check."""
        for place, change in PLACES.items():
            with self.subTest(place=place):
                data = resume()
                change(data, " (unconfirmed)")
                self.assertIn('"(unconfirmed)" is in the text - confirm the fact with the user, or leave it out',
                              self.report(self.built(data))["problems"])

    def test_placeholders_in_any_section_fail(self):
        """A [placeholder] anywhere in the printed resume fails the check and is named."""
        data = resume()
        for place, change in PLACES.items():
            change(data, f" [{place} to fill]")
        problems = self.report(self.built(data))["problems"]
        listed = [p for p in problems if p.startswith("unfilled placeholders ")]
        self.assertEqual(len(listed), 1, problems)
        for place in PLACES:
            self.assertIn(f"'[{place} to fill]'", listed[0])

    # Until 2.11.0: a forbidden name next to an underscore was not found - in the text ("contoso_ui_kit")
    # or in a link target (a repository URL): the neighbour rule counted "_" as a letter.
    def test_forbidden_name_next_to_an_underscore_is_found(self):
        """A forbidden name is found when underscores join it to other words, in the text or in a link target."""
        forbid = self.write("forbid.json", {"disclosure": ["Contoso"]})
        found = {}
        for name, change in {
                "hyphens": lambda d: d["projects"][0].__setitem__("description", "Repository: contoso-ui-kit."),
                "text": lambda d: d["projects"][0].__setitem__("description", "Repository: contoso_ui_kit."),
                "link": lambda d: d["contact"].__setitem__(2, {"text": "Code samples",
                                                               "link": "https://example.com/janeroe/contoso_ui_kit"})}.items():
            data = resume()
            change(data)
            found[name] = self.report(self.built(data), "--forbid", forbid)["forbidden_found"]
        self.assertEqual(found["hyphens"], ["Contoso"])
        self.assertEqual(found, {"hyphens": ["Contoso"], "text": ["Contoso"], "link": ["Contoso"]})

    # Until 2.11.0: a link target with an accented Latin letter (a LinkedIn URL such as linkedin.com/in/rené-roe)
    # was written as Latin-1 bytes, which pdfplumber decoded as UTF-16: the check stopped with "cannot be read
    # as a PDF (UnicodeDecodeError) - rebuild it" or read the target as garbage and missed a forbidden name.
    def test_link_target_with_an_accented_letter_is_read_as_written(self):
        """A link target with an accented letter is read as written: the check runs and finds a forbidden name in it."""
        forbid = self.write("forbid.json", {"disclosure": ["Contoso"]})
        results = {}
        for link in ("https://www.linkedin.com/in/rené-roe/", "https://example.com/études/contoso"):
            data = resume()
            data["contact"][2] = {"text": "Profile", "link": link}
            done = self.check(self.built(data), "--forbid", forbid, "--json")
            results[link] = json.loads(done.stdout)["forbidden_found"] if done.stdout else done.stderr.strip()
        self.assertEqual(results, {"https://www.linkedin.com/in/rené-roe/": [],
                                   "https://example.com/études/contoso": ["Contoso"]})

    # Until 2.11.0: link targets were read by pdfplumber, which decodes a Latin-1 target (as reportlab writes
    # "é" when it is given one) as UTF-16, so a PDF from an older builder could not be checked.
    def test_a_link_target_with_raw_accented_letters_is_read(self):
        """A PDF whose link target holds a raw "é" (an older builder) is checked; %-escapes are undone before the search."""
        forbid = self.write("forbid.json", {"disclosure": ["Contoso", "Acme Bank"]})
        for link, names in (("https://www.linkedin.com/in/rené-roe/", []), ("https://example.com/études/contoso", ["Contoso"]),
                            ("https://example.com/%C3%A9tudes/acme%20bank/jane", ["Acme Bank"])):
            with self.subTest(link=link):
                pdf = draw_pdf(self.folder / "linked.pdf", PLAIN, paint=lambda sheet, font: sheet.linkURL(link, (50, 640, 250, 655)))
                done = self.check(pdf, "--forbid", forbid, "--json")
                self.assertTrue(done.stdout, done.stderr)
                self.assertEqual(json.loads(done.stdout)["forbidden_found"], names)

    # Until 2.11.0: a forbidden name that the PDF breaks across a line end was not found, because the check read
    # the two lines joined by a space: at a soft hyphen (U+00AD, which text copied from web pages and word
    # processors carries) reportlab prints "Con-" and "toso", and it cuts a URL longer than a line at any
    # character ("…/contos" and "o-payments…").
    def test_forbidden_name_broken_at_a_line_end_is_found(self):
        """A forbidden name that the PDF breaks across two lines - at a soft hyphen or inside a long URL - is found."""
        import pdfplumber
        forbid = self.write("forbid.json", {"disclosure": ["Contoso"]})

        def first_layout(summaries, broken):
            """The PDF of the first summary whose printed lines show the name broken."""
            for summary in summaries:
                data = resume()
                data["summary"] = summary
                pdf = self.built(data)
                with pdfplumber.open(str(pdf)) as document:
                    if any(broken(line) for line in document.pages[0].extract_text().splitlines()):
                        return pdf
            self.skipTest("no layout broke the name")

        control = resume()
        control["summary"] = "Designed payment screens for Contoso back office systems."
        self.assertEqual(self.report(self.built(control), "--forbid", forbid)["forbidden_found"], ["Contoso"])
        hyphen = first_layout(("Traced payment flows " * repeat + "x" * width + " for Con\u00adtoso back office systems."
                               for repeat in (4, 3, 5, 2, 6) for width in range(1, 25)),
                              lambda line: line.endswith("Con-"))
        url = first_layout(("Case study: https://example.com/janeroe/" + "p" * width + "/contoso-payments-prototypes/report.pdf"
                            for width in sorted(range(90), key=lambda w: abs(w - 42))),   # 42: where Vera cuts it
                           lambda line: any(line.endswith("/" + "contoso"[:n]) for n in range(1, 7)))
        found = {name: self.report(pdf, "--forbid", forbid)["forbidden_found"] for name, pdf in (("hyphen", hyphen), ("url", url))}
        self.assertEqual(found, {"hyphen": ["Contoso"], "url": ["Contoso"]})

    # Until 2.11.0: the English plural in "-ies" was not recognised: a forbidden "Content strategy" passed in
    # "Wrote content strategies"; only "s" and "es" were accepted.
    def test_forbidden_term_in_its_ies_plural_is_found(self):
        """A forbidden term ending in "y" is found in its plural in "-ies"."""
        forbid = self.write("forbid.json", {"claim": ["Content strategy"]})
        found = {}
        for name, bullet in (("singular", "Wrote the content strategy for three payment products."),
                             ("plural", "Wrote content strategies for three payment products.")):
            data = resume()
            data["experience"][0]["bullets"].append(bullet)
            found[name] = self.report(self.built(data), "--forbid", forbid)["forbidden_found"]
        self.assertEqual(found, {"singular": ["Content strategy"], "plural": ["Content strategy"]})


if __name__ == "__main__":
    unittest.main()
