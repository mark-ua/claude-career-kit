"""check_resume.py: what a resume may say, against the master resume and against the PDF itself - education and
certificates, "(unconfirmed)" facts, numbers and skills without a source, a PDF of an older version, expired
certificates - and names in other scripts and cases. The fixtures are those of test_check_resume.py."""
import copy
import datetime as dt
import unittest

from _kit import load
from test_check_resume import CHECK, NEEDS_PDF, PLAIN, VACANCY, Project, draw_pdf, resume

CHECKER = load(CHECK, "kit_check_resume_facts")


def facts(change, master=None):
    """facts_not_in_master() for the sample resume after `change`, against the unchanged sample as the master."""
    data = resume()
    change(data)
    return CHECKER.facts_not_in_master(data, master or resume())


class EducationAndCertificates(unittest.TestCase):
    def test_a_degree_or_certificate_that_the_master_does_not_hold_is_a_problem(self):
        for name, change, words in (
                ("degree", lambda d: d["education"][0].update(degree="MSc, Computer Science"), "MSc, Computer Science"),
                ("school", lambda d: d["education"][0].update(school="Bellows University"), "Bellows University"),
                ("years", lambda d: d["education"][0].update(dates="2011 - 2017"), "2011-2017"),
                ("another entry", lambda d: d["education"].append({"degree": "MBA", "school": "Bellows Business School"}), "MBA"),
                ("certificate", lambda d: d["certifications"][0].update(name="Certified Design Lead"), "Certified Design Lead"),
                ("issuer", lambda d: d["certifications"][0].update(issuer="Litware"), "Litware"),
                ("year of issue", lambda d: d["certifications"][0].update(issued="May 2023"), "May 2023")):
            with self.subTest(changed=name):
                problems, warnings = facts(change)
                self.assertEqual((len(problems), warnings), (1, []))
                self.assertIn(words, problems[0])
                self.assertIn("is not in the master resume", problems[0])

    def test_leaving_out_and_shortening_is_no_new_fact(self):
        for name, change in (
                ("as it stands", lambda d: None),
                ("no dates", lambda d: d["education"][0].pop("dates")),
                ("the last year only", lambda d: d["education"][0].update(dates="2015")),
                ("a long dash", lambda d: d["education"][0].update(dates="2011 \u2013 2015")),
                ("a narrow space", lambda d: d["education"][0].update(degree="BSc,\u00a0Computer  Science")),
                ("no issuer", lambda d: d["certifications"][0].pop("issuer")),
                ("the year of issue", lambda d: d["certifications"][0].update(issued="2019")),
                ("the builder's own year field", lambda d: d["certifications"][0].update(year="2019")),
                ("an honest remark", lambda d: d["certifications"][0].update(name="UX Design Professional (expired Feb 2019)")),
                ("an entry that is not printed", lambda d: d["education"].append({"degree": "MBA", "include": False}))):
            with self.subTest(changed=name):
                self.assertEqual(facts(change), ([], []))

    def test_an_unconfirmed_degree_without_its_marker_is_named_as_such(self):
        master = resume()
        master["education"][0]["degree"] += " (unconfirmed)"
        master["certifications"][0]["issued"] += " (unconfirmed)"
        problems, _ = facts(lambda d: None, master)
        self.assertEqual(len(problems), 2)
        for problem in problems:
            self.assertIn('is marked "(unconfirmed)" in the master resume', problem)

    def test_a_shorter_date_or_an_original_does_not_hide_the_marker(self):
        """The master marks a date or a degree "(unconfirmed)", and the resume prints a part of it: one year of two, the year
        without its month, or a translated degree whose "original" still has the marker. In the preview of 2.19.0 all
        of them passed."""
        def marked(section, **fields):
            master = resume()
            master[section][0].update({k: f"{v} (unconfirmed)" for k, v in fields.items()})
            return master
        whole, issued = marked("education", dates="2011 - 2015"), marked("certifications", issued="May 2019")
        degree = marked("education", degree="BSc, Computer Science")
        for name, master, change in (
                ("the last year", whole, lambda d: d["education"][0].update(dates="2015")),
                ("the first year", whole, lambda d: d["education"][0].update(dates="2011")),
                ("a short range", whole, lambda d: d["education"][0].update(dates="2011-15")),
                ("the year of issue", issued, lambda d: d["certifications"][0].update(issued="2019")),
                ("the builder's year", issued, lambda d: (d["certifications"][0].pop("issued"),
                                                          d["certifications"][0].update(year="2019"))),
                ("an original", degree, lambda d: d["education"][0].update(original=dict(degree["education"][0]))),
                ("a translation", degree, lambda d: (d["meta"].update(labels={"education": "Ausbildung"}), d["education"][0].update(
                    degree="Bachelor Informatik", original=dict(degree["education"][0]))))):
            with self.subTest(name=name):
                problems, _ = facts(change, master)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn('(unconfirmed)" - confirm it with the user, or leave it out', problems[0])
        self.assertEqual(facts(lambda d: d["education"][0].pop("dates"), whole), ([], []))      # not printed
        self.assertEqual(facts(lambda d: d["education"][0].pop("degree"), degree), ([], []))
        twice = marked("education", dates="2011 - 2015")
        twice["education"].append(resume()["education"][0])                                     # confirmed elsewhere
        self.assertEqual(facts(lambda d: d["education"][0].update(dates="2015"), twice), ([], []))

    def test_a_date_printed_shorter_is_one_of_its_years_or_both(self):
        """Never another month, a range turned round, or an end that the master does not say."""
        for mine, known, same in (("2016", "Sep 2012-Jun 2016", True), ("2012-2016", "Sep 2012-Jun 2016", True),
                                  ("2012-16", "2012-2016", True), ("", "2012-2016", True), ("Jun 2016", "Jun 2016", True),
                                  ("1998-02", "1998-2002", True), ("2016", "2012-16", True), ("2012-2016", "2012-16", True),
                                  ("2016", "2016-02", True), ("2002", "2016-02", False), ("2016-05", "2016-05-15", True),
                                  ("2016-05", "2016-06-15", False),
                                  ("2016-2012", "2012-2016", False), ("2016-12", "2012-2016", False), ("2012-99", "2012-2016", False),
                                  ("2016-12", "Jun 2016", False), ("2016 2012", "2012-2016", False), ("2012-", "2012-2016", False),
                                  ("2012-2016", "2012-2014, 2015-2016", False), ("2013", "2012-2016", False)):
            with self.subTest(mine=mine, known=known):
                self.assertEqual(CHECKER.same_date(mine, known), same)

    def test_a_translated_resume_is_asked_for_the_words_of_the_master(self):
        """Its words cannot be compared, so an entry without "original" is a warning; with one it is compared."""
        def german(d):
            d["meta"]["labels"] = {"education": "Ausbildung"}
            d["education"][0]["degree"] = "Bachelor Informatik"
        problems, warnings = facts(german)
        self.assertEqual((problems, len(warnings)), ([], 1))
        self.assertIn('give the entry an "original"', warnings[0])

        def with_original(degree):
            def change(d):
                german(d)
                d["education"][0]["original"] = {**resume()["education"][0], "degree": degree}
            return change
        self.assertEqual(facts(with_original("BSc, Computer Science")), ([], []))
        self.assertEqual(len(facts(with_original("PhD, Computer Science"))[0]), 1)


    def test_an_english_heading_of_ones_own_is_no_translation(self):
        """"Work Experience" instead of the kit's heading made a translation of the resume, and an invented degree only
        a warning."""
        def invented(heading):
            def change(d):
                d["meta"]["labels"] = {"experience": heading}
                d["education"].append({"degree": "PhD, Design", "school": "Bellows College"})
            return change
        for heading in ("Work Experience", "professional experience", "Where I have worked", "Experience & Projects",
                        "Career Timeline"):
            with self.subTest(heading=heading):
                self.assertEqual([len(found) for found in facts(invented(heading))], [1, 0])
        def same_name(d):
            invented("Professional Experience")(d)
            d["meta"]["original_name"] = d["name"]
        self.assertEqual([len(found) for found in facts(same_name)], [1, 0])
        for heading in ("Berufserfahrung", "Exp\u00e9rience", "Werkervaring", "\u0414\u043e\u0441\u0432\u0456\u0434", "\u7d4c\u9a13"):
            with self.subTest(heading=heading):
                self.assertEqual([len(found) for found in facts(invented(heading))], [0, 1])

    def test_a_remark_of_the_master_that_the_resume_drops_is_named(self):
        """The certificate expired, the studies were not finished: the master file says so and the resume does not."""
        def master_of(section, **fields):
            master = resume()
            master[section][0].update(fields)
            return master
        for section, fields, word in (
                ("certifications", {"name": "UX Design Professional (expired Feb 2019)"}, '"expired"'),
                ("education", {"dates": "2011 - 2015 (not completed)"}, '"not completed"'),
                ("education", {"dates": "2011 - 2015 (expected)"}, '"expected"')):
            with self.subTest(fields=fields):
                master = master_of(section, **fields)
                problems, warnings = facts(lambda d: None, master)
                self.assertEqual((problems, len(warnings)), ([], 1))
                self.assertIn(f"the master resume says {word} about it", warnings[0])
                self.assertEqual(facts(lambda d: d[section][0].update(fields), master), ([], []))
        _, warnings = facts(lambda d: d["education"][0].update(dates="2011"),
                            master_of("education", dates="2011 - Present"))
        self.assertIn('says "Present" about it', warnings[0])


class Unconfirmed(unittest.TestCase):
    def found(self, mark, change=lambda d: None, look=None):
        master, data = resume(), resume()
        mark(master)
        change(data)
        return (look or CHECKER.unconfirmed_facts)(data, master)

    def words(self, item, change, master=lambda m: None):
        """(facts, doubts) for a skill marked "(unconfirmed)" in the master file."""
        def mark(m):
            m["skills"][0]["items"] += f", {item} (unconfirmed)"
            master(m)
        return self.found(mark, change), self.found(mark, change, CHECKER.unconfirmed_doubts)

    def test_an_ordinary_word_is_not_the_unconfirmed_skill(self):
        """"Go" is not in "go-to-market" and "C" not in "C++"; where only a look can tell, it is a warning."""
        def bullet(text):
            return lambda d: d["experience"][0]["bullets"].append(text)
        for item, text in (("Go", "Wrote the go-to-market plan."), ("Go", "Helped to go live."),
                           ("R", "Ran the R&D budget."),
                           ("C", "Wrote C++ and C# tools.")):
            with self.subTest(item=item, text=text):
                self.assertEqual(self.words(item, bullet(text)), ([], []))
        for item, text in (("Go", "Go live in 3 days."), ("Go", "Go-to-market plans."), ("C", "Told C-level guests."),
                           ("Make", "Helped to make decisions."), ("Make", "Make decisions."),
                           ("Blender", "Painted it in blender.")):
            with self.subTest(item=item, text=text):
                self.assertEqual(self.words(item, bullet(text)), ([], [item]))
        for item, text in (("Go", "Wrote services in Go."), ("AI", "Used AI daily."),
                           ("Make", "Joined the orders in Make."),
                           ("Blender", "Blender scenes."), ("Blender", "BLENDER scenes."),
                           ("blender", "Blender scenes."),
                           ("Card sorting", "Ran card  sorting.")):
            with self.subTest(item=item, text=text):
                self.assertEqual(self.words(item, bullet(text)), ([item], []))

    def test_an_item_of_its_own_is_the_skill_in_whatever_letters(self):
        def items(text):
            return lambda d: d["skills"][0].update(items=d["skills"][0]["items"] + ", " + text)
        for item, text in (("Go", "Go"), ("Go", "go"), ("Make", "Make"), ("Make", "make")):
            with self.subTest(item=item, text=text):
                self.assertEqual(self.words(item, items(text)), ([item], []))
        self.assertEqual(self.words("R", items("R"), items("R&D")), (["R"], []))      # "R&D" confirms no "R"
        def plans(m):
            m["experience"][0]["bullets"].append("Helped to make plans.")
        self.assertEqual(self.words("Make", items("Make"), plans), ([], ["Make"]))
        self.assertEqual(self.words("C", lambda d: d.update(name="Jane C. Roe")), ([], []))
        ignored = self.words("Blender", lambda d: d["experience"][0].update(technologies="Blender"))
        self.assertEqual(ignored, ([], []))       # the builder does not print that key

    def test_an_unconfirmed_language_with_another_level_is_a_doubt(self):
        def mark(m):
            m["languages"] = "English (C1), German (B1) (unconfirmed)"
        for shown, doubts in (("German", 1), ("German (B2)", 1), ("German B1", 1), ("German: fluent", 1),
                              ("Dutch (B1)", 0)):
            with self.subTest(shown=shown):
                def change(d):
                    d["languages"] = f"English (C1), {shown}"
                self.assertEqual(self.found(mark, change), [])
                self.assertEqual(self.found(mark, change, CHECKER.unconfirmed_doubts), ["German (B1)"] * doubts)

    def test_the_marker_counts_at_every_text_that_the_resume_prints(self):
        """A phone number, a job's dates, a place, a project's name: each text once with the marker in the master file
        and without it in the resume."""
        def places(data):
            """(where, dict or list, key) of every text; education and certificates have a check of their own."""
            for section in ("headline", "summary", "languages"):
                yield section, data, section
            for section in ("contact", "skills", "experience", "projects"):
                for key, value in data[section][0].items():
                    if isinstance(value, str) and key != "url":
                        yield f"{section}.{key}", data[section][0], key
                    elif key == "bullets":
                        yield f"{section}.{key}", value, 0
        wheres = [where for where, _, _ in places(resume())]
        for where in ("contact.text", "experience.dates", "experience.location", "experience.intro", "projects.dates"):
            self.assertIn(where, wheres)
        for number, where in enumerate(wheres):
            for text in ("Zqvar Quxon", "Zqvar", "2003 \u2013 2004", "+1 555 0100", "Zqvar-Quxon", "HTML&Zqvar", "Zqvar+Quxon"):
                if text == "Zqvar" and where in ("summary", "experience.intro", "experience.bullets", "projects.description"):
                    continue                      # one word is no sentence
                with self.subTest(where=where, text=text):
                    master, data = resume(), resume()
                    for one, shown in ((master, text + " (unconfirmed)"), (data, text)):
                        _, holder, key = list(places(one))[number]
                        holder[key] = shown
                    self.assertEqual(CHECKER.unconfirmed_facts(data, master), [CHECKER.field(text)])

    def test_a_part_joined_with_a_sign_is_the_skill(self):
        def bullet(text):
            return lambda d: d["experience"][0]["bullets"].append(text)
        for item, text in (("CSS", "Wrote HTML&CSS pages."), ("Blender", "Painted it in Blender+Gimp."),
                           ("Front-end", "Built the front - end part."),
                           ("R", "Used R&Python daily."), ("C", "Wrote Python+C tools.")):
            with self.subTest(item=item):
                self.assertEqual(self.words(item, bullet(text)), ([item], []))

    def test_a_date_of_a_project_does_not_lose_its_marker_with_its_end(self):
        """"2019" for "2019 - 2020 (unconfirmed)", when the year alone also stands elsewhere in the master file."""
        master = {"summary": "In glass since 2019.", "projects": [{"name": "Kiln app", "dates": "2019 - 2020 (unconfirmed)"}]}
        for dates, found in (("2019", ["2019-2020"]), ("2019 - 2020", ["2019-2020"]), ("", [])):
            with self.subTest(dates=dates):
                self.assertEqual(CHECKER.unconfirmed_facts({"projects": [{"name": "kiln app", "dates": dates}]}, master), found)
        longer = dict(master, projects=[{"name": "Kiln app", "dates": "2018 - 2021 (unconfirmed)"}])      # 2019 lies in between
        self.assertEqual(CHECKER.unconfirmed_finds({"projects": [{"name": "Kiln app for studios", "dates": "2019"}]}, longer),
                         [("2018-2021", "perhaps")])
        longer["projects"].append({"name": "Shop ledger", "dates": "2015 - 2022"})           # it only covers the printed year
        self.assertEqual(CHECKER.unconfirmed_finds({"projects": [{"name": "Kiln app for studios", "dates": "2018"}]}, longer),
                         [("2018-2021", "perhaps")])
        translated = {"projects": [{"name": "Ofen-App", "dates": "2019"}]}                 # its name says nothing: a doubt
        self.assertEqual((CHECKER.unconfirmed_facts(translated, master), CHECKER.unconfirmed_doubts(translated, master)),
                         ([], ["2019-2020"]))
        master["projects"].append({"name": "Kiln app", "dates": "2019"})
        for resume_ in (translated, {"projects": [{"name": "Kiln app", "dates": "2019"}]}):
            self.assertEqual(CHECKER.unconfirmed_finds(resume_, master), [])

    def test_a_marked_degree_or_certificate_in_other_words_of_the_resume_is_a_doubt(self):
        """Not among the certificates but in the headline, the summary or the skills: a look can tell."""
        master = {"education": [{"degree": "MSc Statistics (unconfirmed)", "school": "Bellows College"}],
                  "certifications": [{"name": "QPIM (unconfirmed)", "issuer": "Proseware"}, {"name": "Kiln safety", "issued": "2019"}]}
        for part, doubts in (({"headline": "Planner | QPIM"}, ["QPIM"]), ({"skills": [{"items": "Excel, QPIM"}]}, ["QPIM"]),
                             ({"summary": "Planner with an MSc Statistics degree and Kiln safety."}, ["MSc Statistics"]),
                             ({"experience": [{"title": "Planner", "bullets": ["Passed QPIM."]}]}, ["QPIM"]), ({"summary": "Planner."}, [])):
            with self.subTest(part=part):
                self.assertEqual((CHECKER.unconfirmed_facts(part, master), CHECKER.unconfirmed_doubts(part, master)), ([], doubts))
        named = {"certifications": [{"name": "Certified Planner (QPIM) (unconfirmed)"}]}      # by its short name
        self.assertEqual(CHECKER.unconfirmed_doubts({"headline": "Planner | QPIM"}, named), ["Certified Planner (QPIM)"])
        self.assertEqual(CHECKER.unconfirmed_doubts({"headline": "Planner (senior)"}, named), [])
        named = {"certifications": [{"name": "Certified Planner (UK) (unconfirmed)"}, {"name": "QPIM Planner (unconfirmed)"},
                                    {"name": "QPIM Planner Associate"}]}
        self.assertEqual(CHECKER.unconfirmed_doubts({"headline": "Served UK shops | QPIM Planner"}, named), ["QPIM Planner"])
        self.assertEqual(CHECKER.unconfirmed_doubts({"headline": "QPIM planner associate"}, named), [])
        master["certifications"].append({"name": "QPIM", "issuer": "Litware"})                 # confirmed elsewhere
        self.assertEqual(CHECKER.unconfirmed_doubts({"headline": "Planner | QPIM"}, master), [])

    def test_a_department_with_spaces_around_its_sign_is_no_skill(self):
        """"R & D" is "R&D": it neither prints the unconfirmed R nor confirms it. "R & Python" does."""
        marked = {"skills": [{"items": "R (unconfirmed)"}]}
        self.assertEqual(CHECKER.unconfirmed_facts({"summary": "Led an R & D team."}, marked), [])
        self.assertEqual(CHECKER.unconfirmed_facts({"skills": [{"items": "R"}]}, dict(marked, summary="An R & D budget.")), ["R"])
        self.assertEqual(CHECKER.unconfirmed_facts({"summary": "Wrote R & Python tools."}, marked), ["R"])
        for budget, missing in (("R & D budget", ["R"]), ("R &D budget", ["R"]), ("R&D budget", ["R"]), ("R scripts", [])):
            with self.subTest(budget=budget):         # nor is it the source of a skill
                self.assertEqual(CHECKER.skills_not_in_master({"skills": [{"items": "R"}]}, {"summary": f"Ran an {budget}."}), missing)
        same = {"skills": [{"items": "Excel, R & D"}]}
        self.assertEqual(CHECKER.skills_not_in_master(same, same), [])

    def test_a_marked_fact_printed_without_its_marker_is_found(self):
        """A skill of a list, a sentence of a bullet, a language: the text before the marker, word for word."""
        def skill(m):
            m["skills"][0]["items"] = m["skills"][0]["items"].replace("Prototyping", "Prototyping (unconfirmed)")

        def sentence(m):
            m["experience"][0]["bullets"][1] += " (unconfirmed)"

        def language(m):
            m["languages"] = "English (C1), Freedonian (native) (unconfirmed)"

        def elsewhere(m):                         # the word also stands in the headline, which is confirmed
            m["headline"] = "Product Designer | Design Systems | Figma"
        self.assertEqual(self.found(lambda m: (skill(m), elsewhere(m))), ["Prototyping"])
        self.assertEqual(self.found(sentence), ["Introduced monthly usability sessions that reduced support tickets by 35%"])
        self.assertEqual(self.found(language), ["Freedonian (native)"])

    def test_a_fact_that_is_confirmed_elsewhere_or_not_printed_is_fine(self):
        def skill(m):
            m["skills"][0]["items"] = m["skills"][0]["items"].replace("Prototyping", "Prototyping (unconfirmed)")
        self.assertEqual(self.found(skill), [])   # the headline holds it without a marker
        self.assertEqual(self.found(lambda m: m["skills"][0].update(items=m["skills"][0]["items"] + ", Blender (unconfirmed)")), [])
        self.assertEqual(self.found(lambda m: m.update(note="Asked about Figma (unconfirmed)")), [])   # a remark


class Sources(unittest.TestCase):
    def numbers(self, text, master=None):
        data = resume()
        data["experience"][0]["bullets"].append(text)
        return CHECKER.numbers_not_in_master(data, master or resume())

    def test_a_number_without_a_source_is_named(self):
        self.assertEqual(self.numbers("Cut the return rate by 17% in 9 weeks."), ["17", "9"])
        self.assertEqual(self.numbers("Shipped 1,370 icons and 2.6 million tiles."), ["1,370", "2.6"])
        self.assertEqual(self.numbers("Kept 400 components, 35% and 150 screens in step."), [])

    def test_one_number_in_two_spellings_is_one_number(self):
        master = resume()
        master["experience"][0]["bullets"].append("Painted 1,370 icons at 2,6 GB.")
        self.assertEqual(self.numbers("Painted 1 370 icons at 2.6 GB, or 1370 in all.", master), [])

    def test_years_that_the_dates_allow_need_no_source(self):
        span = dt.date.today().year - 2016 + 1    # the first job of the sample began in 2016
        self.assertEqual(self.numbers(f"Brings {span}+ years of practice."), [])
        self.assertEqual(self.numbers(f"Brings {span + 14} years of practice."), [str(span + 14)])
        self.assertEqual(self.numbers(f"Brings {span + 14} \u0440\u043e\u043a\u0456\u0432 \u0434\u043e\u0441\u0432\u0456\u0434\u0443."), [str(span + 14)])

    def test_the_contact_line_and_what_is_left_out_hold_no_claims(self):
        data = resume()
        data["contact"].append({"text": "+00 13 57 91"})
        data["projects"][0].update(include=False, description="Used by 77 studios.")
        self.assertEqual(CHECKER.numbers_not_in_master(data, resume()), [])

    def test_the_day_and_the_month_of_a_date_are_no_figures(self):
        """"03.2021 - heute" is the usual form in German; the year is still compared."""
        data = resume()
        data["experience"][0]["dates"] = "15.03.2021 - heute"
        data["experience"][1]["dates"] = "2016-06 - 02/2021"
        data["summary"] += " Freelance seit 03.2021."
        self.assertEqual(CHECKER.numbers_not_in_master(data, resume()), [])
        data["projects"][0]["dates"] = "07.2018"
        data["summary"] += " Cut 17.5 steps of 3."
        self.assertEqual(CHECKER.numbers_not_in_master(data, resume()), ["17.5", "2018"])

    def skills(self, items, bullet=""):
        data, master = resume(), resume()
        data["skills"][0]["items"] = items
        master["experience"][0]["bullets"].append(bullet)
        return CHECKER.skills_not_in_master(data, master)

    def test_a_tool_that_only_begins_like_a_common_word_is_named(self):
        for items, bullet in (("React, Spring, Excel, Tableau, Scala",
                               "Reached a sprint goal, exceeded tables, scaled it."),
                              ("Docker, Illustrator, Unity, Canva", "Docks illustrated with units on a canvas."),
                              ("Go development, C++ development, R programming", "Programming and development.")):
            with self.subTest(items=items):
                self.assertEqual(self.skills(items, bullet), items.split(", "))
        self.assertEqual(self.skills("UI/UX, A/B tests, P&L reporting, Node.js",
                                     "UX and UI, A/B testing, P&L reports, node.js."), [])

    def test_the_endings_of_a_word_are_no_new_skill(self):
        self.assertEqual(self.skills("Planning, Data analysis, Discovery, Content strategies, Management, API design, "
                                     "Documentation, Negotiation, Scheduling, Icon design",
                                     "Planned with data analysts, discovered, strategic about contents, managed APIs, "
                                     "documented, negotiated the schedule, designed icon sets."), [])

    def test_a_skill_that_stands_nowhere_in_the_master_is_named(self):
        self.assertEqual(self.skills("Figma, Blender, After Effects"), ["Blender", "After Effects"])
        self.assertEqual(self.skills("Figma, C#, R"), ["C#", "R"])
        self.assertEqual(self.skills("Figma (Blender, libraries)"), ["Figma (Blender, libraries)"])

    def test_other_forms_of_the_masters_words_are_no_new_skill(self):
        self.assertEqual(self.skills("Prototype design, Usability tests, Figma (component libraries), Workshop discovery"), [])


class BetterTitles(unittest.TestCase):
    def test_original_is_for_translations_only(self):
        """In a resume in the master's language "original" would let any title be printed: each one is a warning."""
        data = resume()
        data["experience"][1].update(original={k: data["experience"][1][k] for k in ("title", "company", "dates")},
                                     title="Head of Design")
        found = CHECKER.better_titles(data)
        self.assertEqual(len(found), 1)
        self.assertIn('prints "Head of Design" where the master resume says "Product Designer"', found[0])
        data["meta"]["labels"] = {"experience": "Berufserfahrung"}
        self.assertEqual(CHECKER.better_titles(data), [])
        data["meta"].pop("labels")
        data["experience"][1]["original"]["title"] = "\u041f\u0440\u043e\u0434\u0443\u043a\u0442\u043e\u0432\u0438\u0439 \u0434\u0438\u0437\u0430\u0439\u043d\u0435\u0440"
        self.assertEqual(CHECKER.better_titles(data), [])      # another script: a translation

    def test_a_better_degree_or_certificate_is_a_warning_too(self):
        """"original" with the master's words in an English resume let "PhD, Computer Science" be printed in silence."""
        for section, change in (("education", {"degree": "PhD, Computer Science"}),
                                ("certifications", {"name": "Certified Master Architect"})):
            for headings, count in (({}, 1), ({"labels": {"experience": "Berufserfahrung"}}, 0)):
                with self.subTest(section=section, headings=headings):
                    data = resume()
                    entry = data[section][0]
                    entry.update(original=dict(entry), **change)
                    data["meta"].update(headings)
                    found = CHECKER.better_titles(data)
                    self.assertEqual(len(found), count)
                    self.assertEqual(CHECKER.facts_not_in_master(data, resume())[0], [])
                    if count:
                        self.assertIn(f'{section}[1] prints "{next(iter(change.values()))}" where the master resume says', found[0])

    def test_what_an_original_leaves_out_or_changes_is_named_in_a_translation_too(self):
        """A school that its "original" does not name is a warning; another year than there is a problem, as for a job."""
        def translation(**change):
            data = resume()
            data["meta"]["labels"] = {"experience": "Berufserfahrung"}
            entry = data["education"][0]
            entry.update({"original": dict(entry), "degree": "B.Sc., Informatik", **change})
            return data
        data = translation()
        self.assertEqual((CHECKER.better_titles(data), CHECKER.facts_not_in_master(data, resume())), ([], ([], [])))
        data["education"][0]["original"].pop("school")
        self.assertEqual(len(CHECKER.better_titles(data)), 1)
        self.assertIn('its "original" has no "school"', CHECKER.better_titles(data)[0])
        data = translation(school="")             # a field may be left out, and so may the date of the "original"
        data["education"][0]["original"].pop("dates")
        self.assertEqual((CHECKER.better_titles(data), CHECKER.facts_not_in_master(data, resume())), ([], ([], [])))
        problems, _ = CHECKER.facts_not_in_master(translation(dates="2011 - 2018"), resume())
        self.assertEqual(len(problems), 1)
        self.assertIn('a translation keeps the years of its "original"', problems[0])


class Expiry(unittest.TestCase):
    def expired(self, end, name="UX Design Professional", in_master=False):
        data, master = resume(), resume()
        (master if in_master else data)["certifications"][0]["expires"] = end
        data["certifications"][0]["name"] = name
        return CHECKER.expired_certificates(data, master)

    def test_a_certificate_whose_day_has_passed_is_named(self):
        for end in ("Feb 2019", "2020", "02/2019", "2019-02", "28 Feb 2019", "Feb 28, 2019", "Sept 2019"):
            with self.subTest(expires=end):
                self.assertEqual(len(self.expired(end)), 1)
                self.assertEqual(len(self.expired(end, in_master=True)), 1)

    def test_a_translated_certificate_is_looked_up_by_its_original(self):
        """It carries the master's name in "original", not its own "expires"."""
        data, master = resume(), resume()
        master["certifications"][0]["expires"] = "Feb 2019"
        entry = data["certifications"][0]
        entry.update(name="UX-Design-Zertifikat", original={k: entry[k] for k in ("name", "issuer", "issued")})
        entry.pop("expires")
        self.assertEqual(len(CHECKER.expired_certificates(data, master)), 1)
        entry["name"] += " (g\u00fcltig bis 02/2019)"
        self.assertEqual(CHECKER.expired_certificates(data, master), [])
        master["certifications"][0]["name"] += " (expired Feb 2019)"
        plain = resume() | {"certifications": [{"name": "UX Design Professional"}]}
        self.assertEqual(len(CHECKER.expired_certificates(plain, master)), 1)

    def test_one_that_still_holds_or_says_so_itself_is_not(self):
        later = dt.date.today().year + 3
        for end in ("", f"May {later}", str(later), "no expiry", f"{dt.date.today():%Y-%m}"):
            with self.subTest(expires=end):
                self.assertEqual(self.expired(end), [])
        self.assertEqual(self.expired("Feb 2019", name="UX Design Professional (expired Feb 2019)"), [])


class NamesInOtherScripts(unittest.TestCase):
    def test_a_name_in_a_sentence_without_spaces(self):
        """Chinese, Japanese and Thai put no space between words, Korean glues its particles to a name."""
        for term, text in (("\u5eb7\u6258\u7d22", "\u66fe\u4e3a\u5eb7\u6258\u7d22\u94f6\u884c\u8bbe\u8ba1\u6d41\u7a0b\u3002"), ("Contoso", "\u4e3aContoso\u94f6\u884c\u8bbe\u8ba1"),
                           ("Woodgrove Bank", "\u4e3aWoodgroveBank\u94f6\u884c\u8bbe\u8ba1"), ("\u30b3\u30f3\u30c8\u30bd", "\u682a\u5f0f\u4f1a\u793e\u30b3\u30f3\u30c8\u30bd\u306e\u5728\u5eab"),
                           ("\u0e04\u0e2d\u0e19\u0e42\u0e17\u0e42\u0e0b", "\u0e17\u0e33\u0e07\u0e32\u0e19\u0e17\u0e35\u0e48\u0e04\u0e2d\u0e19\u0e42\u0e17\u0e42\u0e0b\u0e2a\u0e32\u0e21\u0e1b\u0e35"), ("\ucf58\ud1a0\uc18c", "\ucf58\ud1a0\uc18c\uc5d0\uc11c \uadfc\ubb34")):
            with self.subTest(term=term):
                self.assertTrue(CHECKER.forbidden(term, CHECKER.norm(text)))
        self.assertFalse(CHECKER.forbidden("Contoso", "Contosoft for \u94f6\u884c"))
        self.assertTrue(CHECKER.found("\u9700\u6c42\u9884\u6d4b", "\u8d1f\u8d23\u9700\u6c42\u9884\u6d4b\u548c\u7269\u6d41"))      # keywords too

    def test_a_cyrillic_name_in_another_case(self):
        for term, text in (
                ("\u0412\u0443\u0434\u0433\u0440\u043e\u0443\u0432 \u0411\u0430\u043d\u043a", "\u0415\u043a\u0440\u0430\u043d\u0438 \u043e\u043f\u043b\u0430\u0442\u0438 \u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u043e\u0443\u0432 \u0411\u0430\u043d\u043a\u0443."),
                ("\u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434", "\u041f\u0440\u043e\u0454\u043a\u0442 \u0434\u043b\u044f \u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434\u0430."), ("\u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434", "\u041f\u0440\u0430\u0446\u044e\u0432\u0430\u043b\u0430 \u0432 \u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434\u0456."),
                ("\u0424\u0430\u0431\u0440\u0456\u043a\u0430\u043c", "\u041f\u043e\u0441\u0442\u0430\u0447\u0430\u043d\u043d\u044f \u0443 \u0424\u0430\u0431\u0440\u0456\u043a\u0430\u043c\u0456."), ("\u0412\u0443\u0434\u0433\u0440\u0435\u043d\u0438\u0439 \u0411\u0430\u043d\u043a", "\u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u0435\u043d\u043e\u0433\u043e \u0411\u0430\u043d\u043a\u0443")):
            with self.subTest(text=text):
                self.assertTrue(CHECKER.forbidden(term, text))
        for term, text in (("\u0410\u0442\u043b\u0430\u043d\u0442", "\u0410\u0442\u043b\u0430\u043d\u0442\u0438\u043a \u0425\u043e\u0442\u0435\u043b\u044c"), ("\u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434", "\u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434\u0441\u044c\u043a\u0438\u0439 \u0432\u0456\u0442\u0435\u0440"), ("\u0411\u0430\u043d\u043a", "\u0411\u0430\u043d\u043a\u0456\u0440"),
                           ("\u041b\u0456\u0442\u0432\u0435\u0440", "\u043b\u0456\u0442\u0435\u0440\u0430\u0442\u0443\u0440\u0430")):
            with self.subTest(text=text):
                self.assertFalse(CHECKER.forbidden(term, text))

    def test_an_adjective_in_a_cyrillic_name(self):
        for term, text in (("\u0426\u043e\u0432\u0430 \u0412\u0435\u0436\u0430", "\u0434\u043b\u044f \u0426\u043e\u0432\u043e\u0457 \u0412\u0435\u0436\u0456"),
                           ("\u0412\u0443\u0434\u043d\u044f \u0412\u0435\u0436\u0430", "\u0443 \u0412\u0443\u0434\u043d\u0456\u0439 \u0412\u0435\u0436\u0456"), ("\u0412\u0443\u0434\u043d\u044f \u0412\u0435\u0436\u0430", "\u0434\u043b\u044f \u0412\u0443\u0434\u043d\u044c\u043e\u0457 \u0412\u0435\u0436\u0456"),
                           ("\u0412\u0443\u0434\u0441\u044c\u043a\u0430 \u0412\u0435\u0436\u0430", "\u0434\u043b\u044f \u0412\u0443\u0434\u0441\u044c\u043a\u043e\u0457 \u0412\u0435\u0436\u0456"),
                           ("\u0426\u043e\u0432\u0430\u044f \u0412\u0435\u0436\u0430 \u041a\u043e\u043d\u0442\u043e\u0441\u043e", "\u0434\u043b\u044f \u0426\u043e\u0432\u043e\u0439 \u0412\u0435\u0436\u0438 \u041a\u043e\u043d\u0442\u043e\u0441\u043e"),
                           ("\u0412\u0443\u0434\u0433\u0440\u0435\u043d\u0430 \u0422\u043e\u0447\u043a\u0430", "\u0412\u0443\u0434\u0433\u0440\u0435\u043d\u043e\u044e \u0422\u043e\u0447\u043a\u043e\u044e")):
            with self.subTest(text=text):
                self.assertTrue(CHECKER.forbidden(term, text))
        self.assertFalse(CHECKER.forbidden("\u0426\u043e\u0432\u0430 \u0422\u043e\u0447\u043a\u0430", "\u0446\u043e\u0432\u043e\u0433\u043e \u0442\u043e\u0447\u043d\u043e\u0433\u043e \u043f\u043b\u0430\u043d\u0443"))

    def test_a_case_that_changes_a_letter_inside_the_name(self):
        """Vudhrovka - u Vudhrovtsi, Vudhranok - do Vudhranku, Fabrikil - dlia Fabrikola, Vudhrii Vim - dlia Vudhriia Vomu."""
        for term, text in (("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u043a\u0430", "\u0443 \u0412\u0443\u0434\u0433\u0440\u043e\u0432\u0446\u0456"),
                           ("\u041d\u043e\u0440\u0432\u0443\u0434\u0433\u0430", "\u0443 \u041d\u043e\u0440\u0432\u0443\u0434\u0437\u0456"),
                           ("\u0412\u0443\u0434\u0433\u0440\u0430\u043d\u043e\u043a", "\u0434\u043e \u0412\u0443\u0434\u0433\u0440\u0430\u043d\u043a\u0443"),
                           ("\u0424\u0430\u0431\u0440\u0456\u043a\u0456\u043b", "\u0434\u043b\u044f \u0424\u0430\u0431\u0440\u0456\u043a\u043e\u043b\u0430"),
                           ("\u041d\u043e\u0432\u0433\u0440\u0430\u0432\u0435\u0446\u044c", "\u0434\u043b\u044f \u041d\u043e\u0432\u0433\u0440\u0430\u0432\u0446\u044f"),
                           ("\u0412\u0443\u0434\u0433\u0440\u0456\u043b\u0435\u0446\u044c", "\u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u0456\u043b\u044c\u0446\u044f"),
                           ("\u041d\u043e\u0440\u043a\u0432\u0456\u0442\u0435\u0440", "\u0431\u0435\u0437 \u041d\u043e\u0440\u043a\u0432\u0456\u0442\u0440\u0443"),
                           ("\u041d\u043e\u0440\u0432\u0443\u0434\u0456\u0439", "\u0434\u043b\u044f \u041d\u043e\u0440\u0432\u0443\u0434\u0456\u044f"),
                           ("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u0435\u0439", "\u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u043e\u0432'\u044f"),
                           ("\u041d\u043e\u0440\u0432\u0443\u0434\u0456\u044f", "\u0443 \u041d\u043e\u0440\u0432\u0443\u0434\u0456\u0457"),
                           ("\u0412\u0443\u0434\u0433\u0440\u0456\u0439 \u0412\u0456\u043c", "\u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u0456\u044f \u0412\u043e\u043c\u0443"), ("Contoso \u0412\u043a\u0432\u0435\u043d", "\u0434\u043b\u044f Contoso \u0412\u043a\u0432\u0435\u043d\u0443"),
                           ("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u02bc\u044f\u043d", "\u0434\u043b\u044f \u0412\u0443\u0434\u0433\u0440\u043e\u0432'\u044f\u043d\u0430"),
                           ("\u0412\u0456\u043c \u0412\u0443\u0434\u0433\u0438", "\u0443 \u0412\u043e\u043c\u0456 \u0412\u0443\u0434\u0433\u0438"),
                           ("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u043a\u0430", "\u0414\u041b\u042f \u0412\u0423\u0414\u0413\u0420\u041e\u0412\u041a\u0418")):
            with self.subTest(term=term, text=text):
                self.assertTrue(CHECKER.forbidden(term, CHECKER.norm(text)))
        for term, text in (("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u043a\u0430", "\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u043e\u0447\u043a\u0430 \u043d\u0430 \u043c\u0430\u043f\u0456"),
                           ("\u0412\u0443\u0434\u0433\u0440\u0430\u043d\u043e\u043a", "\u0412\u0443\u0434\u0433\u0440\u0430\u043d\u043a\u043e\u0432\u0438\u0439 \u0440\u044f\u0434"),
                           ("\u041d\u043e\u0440\u0432\u0443\u0434\u0433\u0430", "\u041d\u043e\u0440\u0432\u0443\u0434\u0437\u044c\u043a\u0438\u0439 \u0440\u044f\u0434"),
                           ("\u0424\u0430\u0431\u0440\u0456\u043a\u0456\u043b", "\u0424\u0430\u0431\u0440\u0456\u043a\u043e\u043b\u0438\u043d\u0438\u0439 \u0440\u044f\u0434"),
                           ("\u0412\u0443\u0434\u0433\u0440\u043e\u0432\u043a\u0430", "\u0443 \u0432\u0443\u0434\u0433\u0440\u043e\u0432\u0446\u0456"),
                           ("\u0412\u0456\u043c", "\u0443 \u0412\u043e\u043c\u0456"), ("\u0412\u0443\u0434\u0433\u0440\u0456\u043b\u0435\u043d", "\u0412\u0443\u0434\u0433\u0440\u0456\u043b\u044c\u043d\u0435"), ("\u0412\u0443\u0434\u0433\u0440\u0456\u0432\u0435\u043d\u044c", "\u0412\u0443\u0434\u0433\u0440\u0456\u0432\u043d\u0430")):
            with self.subTest(term=term, text=text):
                self.assertFalse(CHECKER.forbidden(term, CHECKER.norm(text)))

    def test_a_word_in_small_letters_is_no_case_of_a_one_word_name(self):
        """The cut stem of a name is the beginning of other words too: "100 \u043c\u0435\u0442\u0440\u0456\u0432"."""
        for term, text in (("\u041c\u0435\u0442\u0440\u043e", "\u041f\u0440\u043e\u0434\u0430\u043b\u0430 100 \u043c\u0435\u0442\u0440\u0456\u0432 \u0442\u043a\u0430\u043d\u0438\u043d\u0438."), ("\u041a\u0440\u0435\u0434\u043e", "\u041d\u0430\u043c\u0430\u043b\u044e\u0432\u0430\u043b\u0430 \u043a\u0440\u0435\u0434\u043e\u043c.")):
            with self.subTest(text=text):
                self.assertFalse(CHECKER.forbidden(term, text))
        for term, text in (("\u041c\u0435\u0442\u0440\u043e", "\u041f\u043b\u0430\u043d\u0438 \u0434\u043b\u044f \u041c\u0435\u0442\u0440\u0430."), ("\u0424\u0430\u0431\u0440\u0438\u043a\u0430\u043c\u043e", "\u0421\u043a\u043b\u0430\u0434 \u0443 \u0424\u0430\u0431\u0440\u0438\u043a\u0430\u043c\u0456."),
                           ("\u041d\u043e\u0440\u0442\u0432\u0456\u043d\u0434", "\u0414\u041b\u042f \u041d\u041e\u0420\u0422\u0412\u0406\u041d\u0414\u0423"), ("\u0412\u0443\u0434\u0433\u0440\u043e\u0443\u0432 \u0411\u0430\u043d\u043a", "\u0434\u043b\u044f \u0432\u0443\u0434\u0433\u0440\u043e\u0443\u0432 \u0431\u0430\u043d\u043a\u0443")):
            with self.subTest(text=text):
                self.assertTrue(CHECKER.forbidden(term, text))

    def test_a_client_called_like_a_legal_form(self):
        """"JSC (client, NDA)" also stands for the bare word; a legal form of another entry does not."""
        self.assertEqual(CHECKER.bare_parts("JSC (client, NDA)"), ["JSC (client, NDA)", "JSC"])
        self.assertEqual(CHECKER.bare_parts("SARL (statistics)"), ["SARL (statistics)", "SARL"])
        for entry in ("Fabrikam JSC (client)", "Pty Ltd (note)", "JSC", "Fabrikam, JSC"):
            with self.subTest(entry=entry):
                self.assertNotIn("JSC", CHECKER.bare_parts(entry)[1:])


class Echo(unittest.TestCase):
    POSTING = ("- Own the weekly demand forecast for chilled products across the northern stores\n"
               "- Champion planning quality across distributed warehouse teams and suppliers\n"
               "- Explain the forecast to buyers in plain words\n")
    DRAFT = "I own the weekly demand forecast for chilled products today."

    def test_a_posting_right_under_the_heading_is_still_the_posting(self):
        """Its bullets were taken for the snapshot's own notes, and nothing was compared at all."""
        for head in ("# Planner - Adatum\n", "# Planner - Adatum\nURL: https://example.com/jobs/1\n",
                     "# Planner - Adatum\n- URL: https://example.com/jobs/1\n- Published: 2026-12-20\n"):
            with self.subTest(head=head):
                self.assertEqual(CHECKER.echo_lifts(head + self.POSTING, self.DRAFT),
                                 ["own the weekly demand forecast for chilled products"])

    def test_the_kits_own_notes_stay_out(self):
        self.assertNotIn("newsletter", CHECKER.posting_body(VACANCY))
        note = "# Planner - Adatum\n- Found through: a weekly newsletter of the Adatum careers page\n\n" + self.POSTING
        self.assertNotIn("newsletter", CHECKER.posting_body(note))

    def test_a_term_with_an_ampersand_is_one_word(self):
        posting = "Run our monthly S&OP cycle and the P&L review with the regional planners of every single store."
        self.assertEqual(CHECKER.echo_lifts(posting, "I led our monthly S&OP cycle twice."), [])      # four words
        self.assertEqual(CHECKER.echo_lifts(posting, "I run our monthly S&OP cycle and review it."), ["run our monthly S&OP cycle and"])


@NEEDS_PDF
class Report(Project):
    def test_a_pdf_of_an_older_version_is_refused(self):
        """resume.json was corrected after the check, but the PDF was not built again and prints the old text."""
        wrong = resume()
        wrong["experience"][1]["title"] = "Head of Design"
        pdf = self.built(wrong)
        self.write("resume.json", resume())
        report = self.report(pdf, *self.full())
        self.assertEqual(report["not_in_pdf"], [])            # "Product Designer" also stands in the headline
        self.assertEqual(report["only_in_pdf"], ["Head of Design"])
        self.assertFalse(report["ok"])
        wrong["experience"][1]["bullets"] = ["Led a studio of 23 people."]
        pdf = self.built(wrong)
        self.write("resume.json", resume())
        report = self.report(pdf, *self.full())
        self.assertFalse(report["ok"])
        self.assertIn("the PDF does not show what the resume JSON says", report["problems"][0])
        self.assertIn("build it again", report["problems"][0])

    def test_a_separator_of_an_older_builder_is_no_other_text(self):
        """Before 2.6 a certificate was printed "Name \u2013 Issuer, 2019": such a PDF is not outdated."""
        pdf = self.built()
        self.report(pdf, *self.full())
        text = pdf.with_suffix(".extracted.txt").read_text(encoding="utf-8")
        now, then = "UX Design Professional, Proseware, 2019", "UX Design Professional \u2013 Proseware, 2019"
        self.assertIn(now, text)
        old = text.replace(now, then)
        self.assertEqual(CHECKER.only_in_pdf(resume(), {"pypdf": old, "pdfplumber": old}), [])
        for one, other in (("3.5%", "35%"), ("1,200", "12,00"), ("C++", "C"), ("C#", "C"), (".5%", "5%"), (".NET", "NET"),
                           ("10\u00b2 shops", "102 shops"), ("5\u00bd years", "51\u20442 years"), ("\u00b115%", "15%"),
                           ("jane.roe@bellows.example", "janeroe@bellows.example"), ("3,5%", "35%"),
                           ("jane-roe@bellows.example", "janeroe@bellows.example"), ("jane_roe@bellows.example", "janeroe@bellows.example"),
                           ("o'roe@bellows.example", "oroe@bellows.example"), ("-15%", "15%"), ("3:1", "31")):
            with self.subTest(one=one):
                self.assertNotEqual(CHECKER.shown_signs(one), CHECKER.shown_signs(other))

    def test_an_address_or_a_minus_sign_that_was_corrected_after_the_build(self):
        """The old PDF differs in one sign, or only in where a click on the address goes. In the preview of 2.19.0 it passed."""
        def mail(address, link=None):
            return lambda d: d["contact"][1].update(text=address, link=f"mailto:{link or address}")
        def place(tail):
            return lambda d: d["contact"][2].update(link="https://example.com/" + tail)
        def figures(*some):
            return lambda d: d.update(summary=d["summary"] + " Costs and sales: " + ", ".join(some) + ".")
        right = "janeroe@bellows.example"
        for name, before, after, shown in (
                ("a hyphen", mail("jane-roe@bellows.example"), mail(right), "jane-roe@"),
                ("an underscore", mail("jane_roe@bellows.example"), mail(right), "jane_roe@"),
                ("an apostrophe", mail("jane.o\u2019roe@bellows.example"), mail("jane.oroe@bellows.example"), "roe@"),
                ("a minus", lambda d: d.update(summary=d["summary"] + " Returns: -15%."),
                 lambda d: d.update(summary=d["summary"] + " Returns: 15%."), "-15%"),
                ("a ratio", lambda d: d.update(summary=d["summary"] + " A ratio of 3:1."),
                 lambda d: d.update(summary=d["summary"] + " A ratio of 31."), "3:1"),
                ("the link alone", mail(right, "old@bellows.example"), mail(right), "a link to mailto:old@bellows.example"),
                ("one part of a path or two", place("work/a%2Fb"), place("work/a/b"), "a link to https://example.com/work/a%2Fb"),
                ("one value of a query or two", place("work?file=A%26page=2"), place("work?file=A&page=2"), "work?file=A%26page=2"),
                ("figures that change places", figures("-15%", "+25%"), figures("+15%", "-25%"), "-15%"),
                ("a power", figures("10\u00b2"), figures("102"), "10\u00b2"),
                ("the role in its title", lambda d: d["meta"].update(target_role="Head of Design"), lambda d: None,
                 '(the title "Jane Roe - Resume - Head of Design")'),
                ("a link of another contact", lambda d: d["contact"][1].update(link="https://example.com/in/jane-roe/"),
                 lambda d: None, "leads where another one should"),
                ("a new link", lambda d: d["contact"][2].pop("link"), lambda d: None, "a link is missing")):
            with self.subTest(name=name):
                old, now = resume(), resume()
                before(old)
                after(now)
                pdf = self.built(old)
                self.write("resume.json", now)
                report = self.report(pdf, "--resume", self.folder / "resume.json")
                self.assertFalse(report["ok"])
                self.assertTrue(any(shown in line for line in report["only_in_pdf"]), report["only_in_pdf"])
                report = self.report(self.built(now), "--resume", self.folder / "resume.json")
                self.assertEqual((report["not_in_pdf"], report["only_in_pdf"], report["ok"]), ([], [], True))

    def test_the_address_in_a_pdf_of_another_program(self):
        """Its other texts are compared by their letters and digits only, the address sign by sign, also over a line end."""
        for shown, ok in (("jane-roe@bellows.example", False), ("j.janeroe@bellows.example", False), ("j&janeroe@bellows.example", False),
                          ("janeroe@bellows.example.org", False), ("JaneRoe@Bellows.example", True),
                          ("Bergen\u2014janeroe@bellows.example\u2014+1 202 555 0142", True), ("'janeroe@bellows.example'.", True),
                          ("Bergen | janeroe@bellows.example | +1 202 555 0142", True)):
            with self.subTest(shown=shown):
                texts = {"pypdf": f"Jane Roe\n{shown}\nSummary", "pdfplumber": ""}
                found = CHECKER.not_in_pdf({"contact": [{"text": "janeroe@bellows.example"}]}, texts)
                self.assertEqual(found, [] if ok else ["janeroe@bellows.example"])
        for shown, near in (("janeroe@bellows.examples", ["janeroe@bellows.examples"]), ("mjaneroe@bellows.example", ["mjaneroe@bellows.example"]),
                            ("mail: janeroe@bellows.example, Bergen", []), ("jane-roe@bellows.example", [])):
            with self.subTest(longer=shown):          # a letter glued to it may be the next word: a warning
                found = CHECKER.longer_mail({"contact": [{"text": "janeroe@bellows.example"}]}, {"pypdf": shown, "pdfplumber": ""})
                self.assertEqual(found, [("janeroe@bellows.example", one) for one in near])
        texts = {"pypdf": "", "pdfplumber": "Jane Roe jane-\nroe@bellows.\nexample"}
        self.assertEqual(CHECKER.not_in_pdf({"contact": [{"text": "jane-roe@bellows.example"}]}, texts), [])

    def test_a_long_dash_beside_an_address_is_no_part_of_it(self):
        """The builder prints "jane.roe@bellows.example\u2014Bergen" as it stands: the right PDF was refused after every build."""
        data = resume()
        data["contact"][1] = {"text": "Email\u2013jane.roe@bellows.example\u2014Bergen", "link": "mailto:jane.roe@bellows.example"}
        data["summary"] += " Answers help@bellows.example\u2014in one hour\u2014for 240 shops."
        report = self.report(self.built(data), "--resume", self.folder / "resume.json")
        self.assertEqual((report["not_in_pdf"], report["only_in_pdf"], report["ok"]), ([], [], True))

    def test_a_longer_address_in_the_pdf_of_another_program_is_a_warning(self):
        """It may be another address, or the next word without a space between them."""
        data = resume()
        data["contact"][1]["text"] = "jane.roe@example.co"
        self.write("resume.json", data)
        report = self.report(draw_pdf(self.folder / "drawn.pdf", PLAIN), "--resume", self.folder / "resume.json")
        self.assertIn('the PDF shows the e-mail address "jane.roe@example.com" and the resume JSON "jane.roe@example.co" - compare '
                      "them letter by letter", report["warnings"])

    def test_a_link_of_an_older_builder_is_the_same_link(self):
        """2.11 to 2.18 wrote a link without adding "https://" or "mailto:", and a space in it as a space; before 2.11 an
        accented letter too stood in the PDF as it was. Such a PDF is not outdated."""
        data = resume()
        data["contact"] = [{"text": "jane.roe@bellows.example", "link": "jane.roe@bellows.example"},
                           {"text": "bellows.example/ren\u00e9 roe", "link": " bellows.example/ren\u00e9 roe"}]
        build = load(CHECK.with_name("build_resume.py"), "kit_build_resume_links")
        text = "\n".join(build.printed_texts(build.ascii_dates(build.validate(copy.deepcopy(data)))))
        texts = {"pypdf": text, "pdfplumber": text}
        elsewhere = ["(a link is missing, or leads where another one should)"]
        now = ["mailto:jane.roe@bellows.example", "https://bellows.example/ren%C3%A9%20roe"]
        for links, stale in ((now, []), (["jane.roe@bellows.example", "bellows.example/ren%C3%A9 roe"], []),
                             (["jane.roe@bellows.example", "bellows.example/ren\u00e9 roe"], []), (None, []),
                             ([now[0], now[1], now[1]], []),          # over the end of a line it is there twice
                             ([], elsewhere), (now[:1], elsewhere), (now[::-1], elsewhere),
                             ([now[0], "bellows.example/ren%C3%A9 roe"], elsewhere),       # no version wrote both so
                             ([now[0], "https://bellows.example/jane"], ["(a link to https://bellows.example/jane)"])):
            with self.subTest(links=links):
                self.assertEqual(CHECKER.only_in_pdf(data, texts, links), stale)
        data["contact"][1]["link"] = "https://bellows.example/ren%C3%A9%20roe"        # the same address, written out
        self.assertEqual(CHECKER.only_in_pdf(data, texts, now), [])

    def test_a_figure_at_the_end_of_one_text_and_the_beginning_of_the_next(self):
        """"... in 2019." and "12 people ...": in the PDF they are two lines, and no number is made of both."""
        for name, change in (("a point", lambda d: d["experience"][1].update(bullets=["Opened a studio in 2019.", "12 people joined."])),
                             ("a comma", lambda d: d["experience"][1].update(bullets=["Opened in 2018, 2019,", "12 people joined."])),
                             ("a project", lambda d: d["projects"][0].update(name="Kit v2.", dates="", description="3 parts.")),
                             ("a list longer than a line", lambda d: d["experience"][1].update(
                                 bullets=["Codes " + ",".join(str(n) for n in range(1000, 1060)) + "."])),
                             ("numbers in a row", lambda d: d["experience"][1].update(bullets=["Ran shops 3, 5 and 7 in 2019, 2020."]))):
            with self.subTest(name=name):
                data = resume()
                change(data)
                self.write("resume.json", data)
                report = self.report(self.built(data), "--resume", self.folder / "resume.json")
                self.assertEqual([p for p in report["problems"] if "PDF" in p], [])

    def test_a_pdf_that_still_prints_what_was_taken_out_is_refused(self):
        """Every text of the JSON stands in the old PDF, which says more: a bullet, a degree, a skill, 35% for 3.5%."""
        def more(section, entry):
            return lambda d: d[section].append(entry)
        old, now = resume(), resume()
        now["experience"][0]["bullets"][1] = now["experience"][0]["bullets"][1].replace("35%", "3.5%")
        cases = [("a figure", old, now, "35%")]
        for name, change, shown in (
                ("a bullet", lambda d: d["experience"][1]["bullets"].append("Led 23 people."), "Led 23 people."),
                ("a degree", more("education", {"degree": "PhD, Design", "school": "Bellows College"}), "PhD, Design"),
                ("a job", more("experience", {"title": "Art Director", "company": "Tailspin Toys", "dates": "2010"}),
                 "Art Director"),
                ("a title", lambda d: d["experience"][1].update(title="Principal / Senior Product Designer"),
                 "Principal / Senior"),
                ("the last skill", lambda d: d["skills"][1].update(items=d["skills"][1]["items"] + ", Blender"),
                 "Jira, Blender"),
                ("the same text twice", lambda d: d["experience"][0]["bullets"].append(d["experience"][0]["bullets"][0]),
                 "twice")):
            data = resume()
            change(data)
            cases.append((name, data, resume(), shown))
        for name, before, after, shown in cases:
            with self.subTest(name=name):
                pdf = self.built(before)
                self.write("resume.json", after)
                report = self.report(pdf, *self.full(after))
                self.assertEqual((report["ok"], report["not_in_pdf"]), (False, []))
                self.assertEqual(len(report["problems"]), 1)
                self.assertIn("the PDF shows what the resume JSON does not say", report["problems"][0])
                self.assertIn(shown, report["problems"][0])

    def test_the_builders_own_pdf_is_the_text_of_its_json(self):
        """Several pages, a translation, signs, soft hyphens, ligatures, long words, an entry left out."""
        def long(d):
            d["experience"] += [copy.deepcopy(d["experience"][0]) for _ in range(12)]

        def signs(d):
            d["skills"][0]["label"] = "Level 2"        # its colon stands before a figure, and is no part of a ratio
            d["skills"][0]["items"] = "3D icons, " + d["skills"][0]["items"]
            d["experience"][1]["bullets"] += ["'Quoted' at the start", "-15% returns, a 3:1 ratio, 10:30 starts, cross-functional well-being"]
            d["summary"] += (" rock 'n' roll, Jane's o\u2019clock x_y -5 \u22125 \ufb01ne of\u00adfice \u201cquoted\u201d \u2014 5\u00a0000 caf\u00e9 <b> & \"q\" a_b | c ~5 x\u00b7y\u2026 C++ "
                             "10\u201315 " + "verylongword" * 15)

        def german(d):
            d["meta"].update(labels={"experience": "Berufserfahrung und Stra\u00dfe"}, original_name="Jane Roe")
        for name, change in (("long", long), ("signs", signs), ("german", german),
                             ("left out", lambda d: d["projects"][0].update(include=False))):
            with self.subTest(name=name):
                data = resume()
                change(data)
                report = self.report(self.built(data), "--resume", self.folder / "resume.json", "--max-pages", "9")
                self.assertEqual((report["not_in_pdf"], report["only_in_pdf"]), ([], []))

    def test_a_word_cut_at_the_end_of_a_line_is_the_same_word(self):
        """A soft hyphen of a copied text is not printed (it came out as a real one), and a sign in a word longer than a
        line counts wherever the line ends."""
        for size in range(3, 40, 6):
            with self.subTest(size=size):
                data = resume()
                data["summary"] = "x" * size + (" depart\u00admental co\u00adordination and com\u00admuni\u00adcation" * 3)
                data["experience"][1]["bullets"] = ["https://bellows.example/" + "x" * (60 + size) + "10:30:45/o'roe/jane-roe_7" * 2]
                pdf = self.built(data)
                report = self.report(pdf, "--resume", self.folder / "resume.json")
                self.assertEqual((report["not_in_pdf"], report["only_in_pdf"]), ([], []))
                text = " ".join(pdf.with_suffix(".extracted.txt").read_text(encoding="utf-8").split())
                self.assertIn("departmental coordination and communication", text)

    def test_a_right_to_left_word_hides_no_other_change(self):
        """One of the parsers turns Hebrew and Arabic words round and moves the signs beside them; the other one gives the text
        as the builder wrote it. In the preview of 2.19.0 one such letter was enough, and only the letters were counted."""
        def data(costs="-15%", sales="+25%", first="C1", second="B2", power="10\u00b2", turn=False):
            out = resume()
            out["summary"] += f" Costs: {costs}. Sales: {sales}. Shops: {power}. The \ufb01rst."
            out["languages"] = f"English ({first}), \u05e2\u05d1\u05e8\u05d9\u05ea ({second}), \u0627\u0644\u0639\u0631\u0628\u064a\u0629 (A1)"
            if turn:
                out["experience"][0]["bullets"].reverse()
            return out
        build = load(CHECK.with_name("build_resume.py"), "kit_build_resume_facts")
        text = "\n".join(build.printed_texts(build.ascii_dates(build.validate(data()))))
        texts = {"pypdf": text.replace("\u05e2\u05d1\u05e8\u05d9\u05ea (", "(\u05ea\u05d9\u05e8\u05d1\u05e2 "),
                 "pdfplumber": text.replace("\ufb01", "fi")}               # and this one takes ligatures apart
        changes = {"signs": data("+15%", "-25%"), "levels": data(first="B2", second="C1"), "a power": data(power="102"),
                   "bullets": data(turn=True)}
        self.assertEqual(CHECKER.only_in_pdf(data(), texts), [])
        for name, change in changes.items():
            with self.subTest(change=name):
                self.assertNotEqual(CHECKER.only_in_pdf(change, texts), [])
        try:
            fonts = build.find_fonts(None)
        except SystemExit:
            return
        if build.missing_glyphs(build.printed_texts(build.validate(data())), fonts[1]):
            return                                # the fonts of this computer have no Hebrew or Arabic letters
        pdf = self.folder / "resume.pdf"
        build.build_pdf(build.ascii_dates(build.validate(data())), pdf, "a4", fonts)
        for name, change in (("none", data()), *changes.items()):
            with self.subTest(built=name):
                self.write("resume.json", change)
                report = self.report(pdf, "--resume", self.folder / "resume.json")
                self.assertEqual((report["ok"], report["only_in_pdf"] == []), (name == "none",) * 2, report["problems"])

    def test_keys_that_the_builder_ignores_are_not_looked_for(self):
        """Copied from the master file: "tags", "technologies", a school's place. Building again never helped."""
        data = resume()
        data["experience"][0].update(tags=["Lead of 77"], technologies="Blender")
        data["education"][0]["location"] = "Springfield"
        data["volunteering"] = "Taught 88 cooks"
        report = self.report(self.built(data), *self.full())
        self.assertEqual((report["problems"], report["warnings"]), ([], []))

    def test_a_pdf_of_another_program_is_not_told_to_be_built_again(self):
        data = resume()
        data["projects"], data["certifications"], data["languages"] = [], [], ""
        self.write("resume.json", data)
        pdf = draw_pdf(self.folder / "drawn.pdf", PLAIN)
        report = self.report(pdf, "--resume", self.folder / "resume.json")
        self.assertIn("another program made this PDF, so change it there or bring the JSON in line with it",
                      report["problems"][0])
        self.assertEqual((report["made_by_the_kit"], report["state"]), (False, "unknown"))
        self.assertNotIn("build it again", report["problems"][0])
        self.assertTrue(any(w.startswith("another program made this PDF, not build_") for w in report["warnings"]))

    def test_a_json_that_cannot_be_built_says_why(self):
        pdf, data = self.built(), resume()
        data["contact"][2]["link"] = "ask me"
        self.write("resume.json", data)
        problems = self.report(pdf, "--resume", self.folder / "resume.json")["problems"]
        self.assertEqual(len(problems), 1)
        self.assertIn('no PDF can be built from the resume JSON as it is now (contact[3]: "link" must be a web address',
                      problems[0])

    def test_the_facts_reach_the_report_and_the_exit_code(self):
        master, data = resume(), resume()
        master["skills"][1]["items"] += ", Card sorting (unconfirmed)"
        data["skills"][1]["items"] += ", Card sorting, Blender"
        data["education"][0]["degree"] = "MSc, Computer Science"
        data["summary"] += " Cut 17 steps."
        report = self.report(self.built(data), *self.full(master))
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["problems"]), 2)
        self.assertIn('"Card sorting" is marked "(unconfirmed)"', report["problems"][1])
        self.assertEqual(report["numbers_not_in_master"], ["17"])
        self.assertEqual(report["skills_not_in_master"], ["Blender"])
        self.assertTrue(any(w.startswith("numbers that the master resume does not hold: ['17']") for w in report["warnings"]))

    def test_a_tailored_resume_of_the_masters_facts_has_no_warning(self):
        """Fewer bullets, other order, a shorter list of skills: nothing to look at."""
        data = resume()
        data["skills"][0]["items"] = "User research, Figma"
        data["experience"][0]["bullets"].reverse()
        data["experience"][1]["bullets"] = []
        data["certifications"], data["projects"] = [], []
        report = self.report(self.built(data), *self.full())
        self.assertEqual((report["problems"], report["warnings"]), ([], []))

    def test_a_nearly_empty_last_page_is_a_warning(self):
        data = resume()
        for _ in range(8):
            data["experience"].append(copy.deepcopy(data["experience"][1]))
        report = self.report(self.built(data))
        self.assertEqual(report["pages"], 2)
        self.assertEqual(len(report["warnings"]), 1)
        self.assertRegex(report["warnings"][0], r"^page 2 is only about \d+% full")

    def test_a_snapshot_without_the_posting_is_named(self):
        """The echo check compared nothing and said nothing."""
        for text, named in (("# Planner - Adatum\nURL: https://example.com/jobs/1\n", True), (VACANCY, False)):
            with self.subTest(text=text[:40]):
                report = self.report(self.built(), "--resume", self.folder / "resume.json",
                                     "--vacancy", self.write("vacancy.md", text))
                self.assertEqual(any("holds almost no text of the posting" in w for w in report["warnings"]), named)


if __name__ == "__main__":
    unittest.main()
