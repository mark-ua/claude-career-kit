"""contacts.py: whom the user knows at a company, from a list of their contacts with their companies.
It prints the people under the name asked for and nothing else of the file - for a similar name only that
name and a number, never the e-mail column, and nothing in the usual form of an address - and writes nothing.

Every file is made up and written as bytes, so that Windows does not change its line ends."""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from _kit import child_env, load, run, script

CONTACTS = script("career-apply", "contacts.py")
HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On"
NOTES = ["Notes:", '"When exporting your connection data, you may notice that some of the email addresses are missing."', ""]
PEOPLE = [
    "Jane,Roe,https://example.com/in/jane-roe,jane.roe@example.com,Northwind,Product Designer,05 Mar 2021",
    "Ravi,Qatel,https://example.com/in/ravi-qatel,,Northwind Europe Ltd,Senior Talent Partner,11 Jan 2024",
    'Ana,Qima,https://example.com/in/ana-qima,,"Contoso, Inc.",Open Source Engineer,02 Feb 2020',
    "Tom,Qerg,https://example.com/in/tom-qerg,,Northwindow Labs,Engineer,01 Jan 2019",
    "Li,Wei,,,,,",
    "Omar,Qaddad,https://example.com/in/omar-qaddad,,Confidential,Recruiter,03 Mar 2023",
]


class Project:
    """A project folder with career/network/Connections.csv."""

    def __init__(self, case, lines=None, name="Connections.csv", eol="\r\n", bom=False, raw=None, network=True):
        folder = tempfile.TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "career").mkdir()
        self.file = self.root / "career" / "network" / name
        if network:
            self.file.parent.mkdir()
            data = raw if raw is not None else (eol.join(NOTES + [HEADER] + (PEOPLE if lines is None else lines)) + eol).encode("utf-8")
            self.file.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)

    def run(self, *args, stdin=None, env=None):
        return run(CONTACTS, *args, cwd=self.root, stdin=stdin, env=env)

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in sorted(self.root.rglob("*")) if p.is_file()}


UNDATED = ('note: {} no date that the script reads: "-" stands for {}. Write the date as 2021-03-05 (05/03/2021 does '
           "not say which part is the day)")
JOINED = ("note: the record that starts on line {} takes more than one line of the file - a cell of several lines, or a "
          "quotation mark without its pair that joined lines? It is not read")


class ContactsCase(unittest.TestCase):
    maxDiff = None

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def refused(self, result, *words):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertTrue(lines[0].startswith("attention: "), lines[0])
        for word in words:
            self.assertIn(word, lines[0])
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        return lines[0]


class Match(ContactsCase):
    def test_prints_the_people_of_the_company_and_how_many(self):
        """A person under the company's own name is a "contact". A longer name of it is a "similar name": that
        name and how many people stand under it, counted apart - and nobody, until that name itself is asked for."""
        p = Project(self)
        lines = self.ok(p.run("match", "--company", "Northwind"))
        self.assertEqual(lines, [
            "contacts | Northwind | 1 | similar name: 1",
            "contact | Northwind | Jane Roe | Product Designer | Northwind | connected 2021-03-05 | "
            "https://example.com/in/jane-roe",
            "similar name | Northwind | Northwind Europe Ltd | people: 1"])
        self.assertEqual(self.ok(p.run("match", "--company", "Northwind Europe Ltd")), [
            "contacts | Northwind Europe Ltd | 1 | similar name: 1",
            "contact | Northwind Europe Ltd | Ravi Qatel | Senior Talent Partner | Northwind Europe Ltd | "
            "connected 2024-01-11 | https://example.com/in/ravi-qatel",
            "similar name | Northwind Europe Ltd | Northwind | people: 1"])

    def test_nobody_is_printed_for_a_similar_name(self):
        """The company asked for is "Adatum"; the file knows "Adatum Finance", which may be another employer: its
        name and a number are printed - not the person's name, position, date or profile address."""
        raw = (b"Name,Company,Position,Connected On,URL\n"
               b"Pat Hqll,Adatum Finance,Head of Talent,2024-01-11,https://example.com/in/pat-hqll\n")
        result = Project(self, raw=raw).run("match", "--company", "Adatum")
        self.assertEqual(self.ok(result), ["contacts | Adatum | 0 | similar name: 1",
                                           "similar name | Adatum | Adatum Finance | people: 1"])
        for word in ("Pat", "Hqll", "Talent", "2024", "example.com"):
            self.assertNotIn(word, result.stdout)

    def test_a_similar_name_that_holds_more_than_a_name_is_not_printed(self):
        """A similar name is a cell of a person who was not asked for. Only a plain name is printed: a web link
        (also with a port, a question mark or a "/" at its end), a long number, an address, or a sign that stands
        between two cells of another file (also in its wide form, which folds into it) is no part of a name -
        such a name is printed as "-", one line for all of them, and its people are still counted (found in a
        second and a third review)."""
        rows = ["A,One,,,Design Lab https://example.com/in/a-one,Lead,", "B,Two,,,Design Lab example.com/in/b-two,Lead,",
                "C,Three,,,Design Lab www.example.com,Lead,", 'D,Four,,,"Design;Pat Hqll;Lead;Tailspin",Lead,',
                "E,Five,,,Design\tPat Hqll\tTailspin,Lead,", "F,Six,,,Design +1 555 0100 12,Lead,",
                'G,Seven,,,"Design (write to g.seven@example.com)",Lead,', "H,Eight,,,Design Lab http://example.com,Lead,",
                "I,Nine,,,Design Fabrikam.com,Lead,", "J,Ten,,,Design 2000 Ltd,Lead,", 'K,Lane,,,"Design; Build",Lead,',
                "L,Twelve,,,Design 55 0100,Lead,",                     # six digits: no telephone number
                "M,Thirteen,,,Design 555 0100,Lead,",                  # seven
                "N,Fourteen,,,Design Lab " + "example.com/in/n".translate({c: c + 0xfee0 for c in range(33, 127)})
                + ",Lead,",                                            # a link in wide letters
                "O,Fifteen,,,Design Lab https:\u200b//example\u200b.com/in/o,Lead,",       # characters that are not printed
                "P,Sixteen,,,Design Lab example\u00ad.com/in/p,Lead,", "Q,Seventeen,,,Design Lab www\u2060.example.com,Lead,",
                'R,Eighteen,,,"Design,Pat Hqll,Tailspin",Lead,',        # a comma that cut a line of another file
                "S,Nineteen,,,Design " + "Studio " * 17 + "of Pat Hqll,Lead,",             # more text than is printed
                'T,Twenty,,,"Design, Inc. Studio",Lead,',              # a comma in a name, as a name has it
                "U,Port,,,Design Lab profile.example.com:443/in/u-port,Lead,", "V,Query,,,Design Lab profile.example.com?who=v,Lead,",
                "W,Slash,,,Design Lab profile.example.com/,Lead,", "X,Double,,,Design Lab //profile.example.com:8080/in/x,Lead,",
                "Y,Wide,,,Design Lab\uff0cPat Hqll,Lead,", "Z,Semi,,,Design Lab\uff1bPat Hqll,Lead,"]
        p = Project(self, rows)
        result = p.run("match", "--company", "Design")
        self.assertEqual(self.ok(result), [
            "contacts | Design | 0 | similar name: 26", "similar name | Design | - | people: 22",
            "similar name | Design | Design 2000 Ltd | people: 1", "similar name | Design | Design 55 0100 | people: 1",
            "similar name | Design | Design Fabrikam.com | people: 1", "similar name | Design | Design, Inc. Studio | people: 1"])
        for word in ("a-one", "b-two", "example", "Pat", "Tailspin", "0100 12", "555", "seven", "[e-mail]", "Build", "443",
                     "who=", "8080", "u-port"):
            self.assertNotIn(word, result.stdout)
        self.assertEqual(self.ok(p.run("match", "--company", "Design", "--limit", "1"))[1:],
                         ["similar name | Design | - | people: 22", "more similar names: 4"])
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Design"}]).encode("utf-8"))
        self.assertEqual(self.ok(p.run("count", "--cards", cards)), ["contacts | Design | 0 | similar name: 26",
                                                                     "checked: 1, with contacts: 0"])
        self.assertEqual(self.ok(p.run("match", "--company", "Design 2000"))[:2], [      # asked for, such a name is a name
            "contacts | Design 2000 | 1", "contact | Design 2000 | J Ten | Lead | Design 2000 Ltd | connected - | -"])
        long = Project(self, ["A,One,,,Northwind " + "-" * 111 + " Europe Holdings,Lead,"])        # compared whole, printed cut:
        self.assertEqual(self.ok(long.run("match", "--company", "Northwind")), [                  # no contact of its first words
            "contacts | Northwind | 0 | similar name: 1", "similar name | Northwind | - | people: 1"])

    def test_a_plain_similar_name_keeps_its_signs(self):
        """The signs that a plain name has stay in a similar name: "&", brackets, a dot, a comma with a space
        after it, an apostrophe, dashes, quotation marks of either kind, "!" and "+". A sign of a link, of a
        mark-up or of a list ("/", ":", "?", "#", "=", "%", "_", "*", "[", "@") makes it "-"."""
        plain = ["Design & Partners", "Design (Europe)", "Design.Studio", "Design, East", "Design's Studio", "Design-Build Works",
                 "Design \u2013 Asia", 'Design "North"', "Design \u00abOst\u00bb", "Design! Labs", "Design + Makers",
                 "Design \u201eWest\u201c", "Design \u0938\u093e\u0925\u0940"]          # one name each; the marks of letters too
        hidden = ["Design/Build", "Design: East", "Design? Yes", "Design #1", "Design = East", "Design % East", "Design_East",
                  "Design * East", "Design [East]", "Design @ East",
                  "Design \u4e94\u4e94\u4e94\u3007\u4e00\u3007\u3007"]          # seven digits of another script
        rows = [f'P{n},Hqll,,,"{name.replace(chr(34), chr(34) * 2)}",Lead,' for n, name in enumerate(plain + hidden)]
        lines = self.ok(Project(self, rows).run("match", "--company", "Design", "--limit", "50"))
        self.assertEqual(lines[0], f"contacts | Design | 0 | similar name: {len(plain) + len(hidden)}")
        self.assertEqual(lines[1], f"similar name | Design | - | people: {len(hidden)}")
        self.assertEqual(sorted(lines[2:]), sorted(f"similar name | Design | {name} | people: 1" for name in plain))

    def test_a_name_matches_by_whole_words_only(self):
        """"Northwind" is not "Northwindow Labs"; "The Contoso Inc" is "Contoso, Inc."; two words written
        as one are the same name and find the same longer names; a word in the middle of a name is not
        its start."""
        p = Project(self)
        self.assertNotIn("Tom Qerg", "\n".join(self.ok(p.run("match", "--company", "Northwind"))))
        self.assertEqual(self.ok(p.run("match", "--company", "The Contoso Inc"))[0], "contacts | The Contoso Inc | 1")
        self.assertEqual(self.ok(p.run("match", "--company", "North Wind")),
                         [x.replace("| Northwind |", "| North Wind |", 1) for x in self.ok(p.run("match", "--company", "Northwind"))])
        self.assertEqual(self.ok(p.run("match", "--company", "North Wind"))[0], "contacts | North Wind | 1 | similar name: 1")
        self.assertEqual(self.ok(p.run("match", "--company", "Northwindow"))[0], "contacts | Northwindow | 0 | similar name: 1")
        self.assertEqual(self.ok(p.run("match", "--company", "Northwind Europe"))[0],
                         "contacts | Northwind Europe | 1 | similar name: 1")
        self.assertEqual(self.ok(p.run("match", "--company", "Europe")), ["contacts | Europe | 0"])
        self.assertEqual(self.ok(p.run("match", "--company", "Ltd")), ["contacts | Ltd | 0"])

    def test_a_short_name_finds_longer_ones_only_as_similar_names(self):
        """A short name is the first word of other companies too: each is one line with its name - one for all
        spellings of a name, most people first - for the user to judge, and its people are never counted as
        contacts. The limit holds for these lines too, apart from the contacts."""
        rows = ["A,One,,,Tail,Designer,", "D,Four,,,TAIL Platforms Inc,Recruiter,", "B,Two,,,Tail Design Studio Ltd,Designer,",
                "C,Three,,,Tailspin,Designer,", "E,Five,,,Tail Design Studio,Designer,", "F,Six,,,Tail,Designer,",
                "G,Seven,,,Tail Platforms,Designer,", "H,Eight,,,TAIL Platforms Inc,Designer,"]
        p = Project(self, rows)
        contacts = ["contacts | Tail | 2 | similar name: 5",
                    "contact | Tail | A One | Designer | Tail | connected - | -",
                    "contact | Tail | F Six | Designer | Tail | connected - | -"]
        names = ["similar name | Tail | Tail Platforms | people: 3", "similar name | Tail | Tail Design Studio | people: 2"]
        self.assertEqual(self.ok(p.run("match", "--company", "Tail")), contacts + names)
        self.assertEqual(self.ok(p.run("match", "--company", "Tail", "--limit", "2")), contacts + names)   # nothing is left out
        self.assertEqual(self.ok(p.run("match", "--company", "Tail", "--limit", "1")),
                         contacts[:2] + ["more: 1", names[0], "more similar names: 1"])

    def test_a_legal_form_that_starts_a_name_can_be_a_part_of_it(self):
        """"AG Litware" is not surely "Litware": each is a similar name of the other, not the same employer. A
        legal form after a name, and one that only ever stands before a name, do not count."""
        rows = ["A,One,,,Litware,Designer,", "B,Two,,,AG Litware,Designer,", "C,Three,,,Litware AG,Designer,",
                "D,Four,,,ТОВ Контосо,Designer,", "E,Five,,,LLC Fabrikam,Designer,"]
        p = Project(self, rows)

        def kinds(company):
            lines = self.ok(p.run("match", "--company", company))
            return lines[0], [(line.split(" | ")[0], line.split(" | ")[2]) for line in lines[1:]]

        self.assertEqual(kinds("Litware"), ("contacts | Litware | 2 | similar name: 1",
                                         [("contact", "A One"), ("contact", "C Three"), ("similar name", "AG Litware")]))
        self.assertEqual(kinds("AG Litware"), ("contacts | AG Litware | 1 | similar name: 2",
                                            [("contact", "B Two"), ("similar name", "Litware")]))
        self.assertEqual(kinds("Контосо")[0], "contacts | Контосо | 1")
        self.assertEqual(kinds("Fabrikam Ltd")[0], "contacts | Fabrikam Ltd | 1")

    def test_a_legal_form_that_stands_behind_a_name_as_a_rule_can_stand_in_front(self):
        """"UAB Fabrikam" and "SIA Fabrikam" are written so in the Baltic countries, and "UAB Healthq" can be a name of
        its own: under "Fabrikam" the form in front gives a similar name, in both directions, and never a contact. A
        name that starts with such a word still finds what it found before."""
        text = ("Name,Company\nAna Qetrova,UAB Fabrikam\nBo Qhen,SIA Fabrikam\nCy Qkafor,O\u00dc Fabrikam\n"
                "Di Qovak,Fabrikam UAB\nEm Qarsen,\"UAB \"\"Litware\"\"\"\nFi Qoreau,UAB Healthq\nGus Qanaka,Healthq\n"
                "Hql Qrtiz,UAB Healthq Europe\nIvq Stqne,SARL\n")
        p = Project(self, raw=text.encode("utf-8"))
        names = {"Fabrikam": (1, {"UAB Fabrikam", "SIA Fabrikam", "O\u00dc Fabrikam"}),
                 "Litware": (0, {'UAB "Litware"'}),
                 "UAB Fabrikam": (1, {"SIA Fabrikam", "O\u00dc Fabrikam", "Fabrikam UAB"}),
                 "Healthq": (1, {"UAB Healthq", "UAB Healthq Europe"}), "UAB Healthq": (1, {"Healthq", "UAB Healthq Europe"}),
                 "Fabrikam Europe": (0, {"UAB Fabrikam", "SIA Fabrikam", "O\u00dc Fabrikam", "Fabrikam UAB"}),
                 "SARL Contoso": (0, {"SARL"}),
                 "UAB": (0, {"UAB Fabrikam", 'UAB "Litware"', "UAB Healthq", "UAB Healthq Europe"})}
        for asked, (same, similar) in names.items():
            with self.subTest(asked=asked):
                lines = self.ok(p.run("match", "--company", asked))
                self.assertEqual(lines[0], f"contacts | {asked} | {same} | similar name: {len(similar)}")
                self.assertEqual({line.split(" | ")[2] for line in lines if line.startswith("similar name")}, similar)
        cards = p.root / "cards.json"
        for order in (["Fabrikam", "UAB Fabrikam"], ["UAB Fabrikam", "Fabrikam"]):
            cards.write_bytes(json.dumps([{"company": name} for name in order]).encode("utf-8"))
            self.assertEqual(sorted(self.ok(p.run("count", "--cards", cards))), [
                "checked: 2, with contacts: 2", "contacts | Fabrikam | 1 | similar name: 3",
                "contacts | UAB Fabrikam | 1 | similar name: 3"])

    def test_several_companies_in_one_run_and_nobody_for_an_unknown_one(self):
        lines = self.ok(Project(self).run("match", "--company", "Contoso", "--company", "Tailspin"))
        self.assertEqual(lines[0], "contacts | Contoso | 1")
        self.assertTrue(lines[1].startswith("contact | Contoso | Ana Qima | Open Source Engineer | Contoso, Inc. | "))
        self.assertEqual(lines[2:], ["contacts | Tailspin | 0"])

    def test_an_open_source_engineer_is_not_taken_for_a_recruiter(self):
        """Only words of recruiting and HR move a person up: "Sourcer" does, "Open Source" does not."""
        rows = ["Ana,Qima,,,Contoso,Open Source Engineer,", "Bo,Qhen,,,Contoso,Technical Sourcer,",
                "Cy,Dale,,,Contoso,Human Resources Manager,", "Di,Eze,,,Contoso,Designer,",
                "Ed,Fqx,,,Contoso,\u0420\u0435\u043a\u0440\u0443\u0442\u0435\u0440,"]   # a recruiter in Ukrainian
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertEqual([line.split(" | ")[2] for line in lines[1:]], ["Bo Qhen", "Cy Dale", "Ed Fqx", "Ana Qima", "Di Eze"])
        rows = ["Ana,Qima,,,Contoso,Designer,", "Bo,Qhen,,,Contoso,Recruiter/bo.qhen@example.org,"]     # the word goes with the address
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertEqual([line.split(" | ")[2:4] for line in lines[1:]], [["Bo Qhen", "[e-mail]"], ["Ana Qima", "Designer"]])

    def test_the_limit_cuts_the_list_and_says_how_many_are_left(self):
        rows = [f"Person{n},Roe,,,Contoso,Designer," for n in range(13)]
        p = Project(self, rows)
        lines = self.ok(p.run("match", "--company", "Contoso"))
        self.assertEqual((lines[0], len(lines), lines[-1]), ("contacts | Contoso | 13", 12, "more: 3"))
        lines = self.ok(p.run("match", "--company", "Contoso", "--limit", "2"))
        self.assertEqual([line.split(" | ")[2] for line in lines[1:3]], ["Person0 Roe", "Person1 Roe"])
        self.assertEqual(lines[3:], ["more: 11"])
        self.assertEqual(len(self.ok(p.run("match", "--company", "Contoso", "--limit", "13"))), 14)

    def test_a_hidden_employer_matches_nobody(self):
        """A posting of "Confidential" has no company to look for, and a contact whose company is hidden
        is nobody's colleague."""
        p = Project(self)
        self.assertEqual(self.ok(p.run("match", "--company", "Confidential")), ["contacts | Confidential | 0"])
        self.assertEqual(self.ok(p.run("match", "--company", "Stealth Startup")), ["contacts | Stealth Startup | 0"])

    def test_an_e_mail_address_and_the_other_people_are_never_printed(self):
        """Only the matching lines leave the file: no person of another company, and no address - not
        the e-mail column, and not an address that somebody wrote into a name, a position or a date. A
        profile address that holds one is not printed at all."""
        result = Project(self).run("match", "--company", "Northwind")
        self.assertNotIn("@", result.stdout)
        for other in ("Ana Qima", "Tom Qerg", "Li Wei", "Omar Qaddad", "Notes:", "Ravi", "Qatel", "Talent Partner"):
            self.assertNotIn(other, result.stdout)
        rows = ['Ravi,"Qatel (ravi.qatel@example.org)",mailto:r.qatel@example.org,x@example.org,Contoso,'
                '"Talent Partner - write to ravi+jobs@example.co.uk, please",o\'neil@example.org']
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertEqual(lines[1], "contact | Contoso | Ravi Qatel ([e-mail]) | Talent Partner - write to [e-mail], please | "
                                   "Contoso | connected - | -")
        self.assertEqual(lines[2:], [UNDATED.format('1 cell of the column "Connected On" is', "it")])
        self.assertNotIn("@", "\n".join(lines))
        rows = [f"Ravi,Qatel,,,Contoso,Talent Partner: ravi{sign}qatel@example.org," for sign in "&'/=!#%~\u2019\u2011"]        # not "ravi&[e-mail]"
        for line in self.ok(Project(self, rows).run("match", "--company", "Contoso", "--limit", "50"))[1:]:
            self.assertEqual(line.split(" | ")[3], "Talent Partner: [e-mail]")
        rows = ["Ana,Qima,https://example.com/@ana-qima,,Contoso,Designer,", "Bo,Qhen,https://example.com/in/bo-qhen,,Contoso,Designer,"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertEqual([line.split(" | ")[6] for line in lines[1:]], ["-", "https://example.com/in/bo-qhen"])

    def test_dates_are_iso_when_the_form_is_known(self):
        """A day, an English month name and a year in either order, an ISO date with or without a time, a month and a
        year, a year alone. 05/03/2021 is not read: the third of May, or the fifth of March?"""
        forms = {"05 Mar 2021": "2021-03-05", "2022-07-01": "2022-07-01", "7 November 2020": "2020-11-07",
                 "05.03.2021": "2021-03-05", "2022-7-1": "2022-07-01", "": "-", "March 5, 2021": "2021-03-05",
                 "Mar. 5, 2021": "2021-03-05", "5th March 2021": "2021-03-05", "3 Sept 2021": "2021-09-03",
                 "5-Mar-21": "2021-03-05", "5-Mar-2021": "2021-03-05",               # as a spreadsheet writes it
                 "2021 March 5": "2021-03-05",
                 "2021-03-05T10:22:33Z": "2021-03-05", "2021-03-05 10:22": "2021-03-05",
                 "2021-03-05T23:59:59.123+02:00": "2021-03-05", "March 2021": "2021-03", "Mar 2021": "2021-03",
                 "2021-03": "2021-03", "03/2021": "2021-03", "2021": "2021", "-": "-"}
        rows = [f'P{n},Roe,,,Contoso,,"{text}"' for n, text in enumerate(forms)]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso", "--limit", "50"))
        self.assertEqual(len(lines), len(forms) + 1)                         # no note: an empty cell is no remark
        for line, (text, shown) in zip(lines[1:], forms.items()):
            with self.subTest(text=text):
                self.assertEqual(line.split(" | ")[5], f"connected {shown}")
        self.assertEqual({line.split(" | ")[3] for line in lines[1:]}, {"-"})        # no position: a dash
        self.assertEqual({line.split(" | ")[6] for line in lines[1:]}, {"-"})        # no profile address: a dash

    def test_the_date_column_prints_nothing_but_a_date(self):
        """A list of the user's own may keep a remark or a telephone number under "Connected". What is printed goes to
        the agent's provider: "-" stands there, and a note says how many cells it stands for, without their text - by
        every command."""
        texts = ["yes", "+1 425 555 0100", "met at Vqana's wedding - has my book", "https://wa.me/14255550100",
                 "last spring", "05/03/2021", "2021-03-05 at Vqana's", "since 2021", "30 Feb 2021", "2021-13-01",
                 "4255550100", "May 2021 party", "1425-05-01", "ana.roe at example dot com"]
        raw = "Name,Company,Connected\n" + "".join(f"P{n} Roe,Fabrikam,{text}\n" for n, text in enumerate(texts))
        p = Project(self, raw=(raw + "Bo Qhen,Fabrikam,3 May 2021\nCy Qkafor,Fabrikam,\n").encode("utf-8"))
        result = p.run("match", "--company", "Fabrikam", "--limit", "50")
        lines = self.ok(result)
        self.assertEqual([line.split(" | ")[5] for line in lines[1:-1]],
                         ["connected -"] * len(texts) + ["connected 2021-05-03", "connected -"])
        note = UNDATED.format(f'{len(texts)} cells of the column "Connected" are', "each")
        self.assertEqual(lines[-1], note)
        for word in ("yes", "0100", "Vqana", "wa.me", "spring", "party", "ana.roe", "Feb"):
            self.assertNotIn(word, result.stdout)
        cards = p.root / "cards.json"
        cards.write_bytes(b'[{"company": "Fabrikam"}]')
        for args in (("check",), ("count", "--cards", cards)):
            with self.subTest(command=args[0]):
                self.assertEqual(self.ok(p.run(*args))[-1], note)

    def test_a_cell_cannot_break_the_line_or_add_a_column(self):
        """A "|", a line separator or a hidden direction mark inside a cell stays inside its column, and a very
        long cell is cut. (A cell with a line break of the file itself: Hardening, the records of several lines.)"""
        rows = ['Kit|Pipe,"O\'Neil\u2028second line",https://example.com/in/kit,,Fabrikam,"HR | People\u202e ops",2022-07-01',
                'Lqe,Long,,,Fabrikam,"' + "contacts | Fabrikam | 99 " * 360 + '",']
        lines = self.ok(Project(self, rows).run("match", "--company", "Fabrikam"))
        self.assertEqual(lines[:2], ["contacts | Fabrikam | 2",
                                     "contact | Fabrikam | Kit/Pipe O'Neil second line | HR / People ops | Fabrikam | "
                                     "connected 2022-07-01 | https://example.com/in/kit"])
        self.assertEqual(len(lines), 3)
        self.assertEqual(len(lines[2].split(" | ")), 7)
        self.assertLess(len(lines[2]), 260)

    def test_match_needs_a_company_and_a_limit_of_one_or_more(self):
        p = Project(self)
        self.assertEqual(p.run("match").returncode, 2)
        self.assertEqual(p.run("match", "--company", "Contoso", "--limit", "0").returncode, 2)
        self.assertEqual(p.run("count").returncode, 2)


class TheFile(ContactsCase):
    def test_line_ends_a_byte_order_mark_and_no_notes_change_nothing(self):
        expected = self.ok(Project(self).run("match", "--company", "Northwind"))
        self.assertEqual(self.ok(Project(self, eol="\n").run("match", "--company", "Northwind")), expected)
        self.assertEqual(self.ok(Project(self, bom=True).run("match", "--company", "Northwind")), expected)
        plain = ("\n".join([HEADER] + PEOPLE) + "\n").encode("utf-8")
        self.assertEqual(self.ok(Project(self, raw=plain).run("match", "--company", "Northwind")), expected)

    def test_semicolons_or_tabs_between_the_columns_work_too(self):
        """A spreadsheet in some countries saves a CSV with semicolons."""
        expected = self.ok(Project(self).run("match", "--company", "Contoso", "--company", "Northwind"))
        for delimiter in (";", "\t"):
            with self.subTest(delimiter=delimiter):
                rows = [HEADER] + [line.replace('"Contoso, Inc."', "Contoso Inc.") for line in PEOPLE]
                raw = ("\r\n".join(row.replace(",", delimiter) for row in rows) + "\r\n").encode("utf-8")
                lines = self.ok(Project(self, raw=raw).run("match", "--company", "Contoso", "--company", "Northwind"))
                self.assertEqual([line.replace("Contoso Inc.", "Contoso, Inc.") for line in lines], expected)

    def test_another_list_with_name_and_company_columns_works(self):
        raw = b"Company,Name\nContoso,Ana Qima\nFabrikam,Pat Hqll\n"
        lines = self.ok(Project(self, raw=raw).run("match", "--company", "Contoso"))
        self.assertEqual(lines, ["contacts | Contoso | 1", "contact | Contoso | Ana Qima | - | Contoso | connected - | -"])

    def test_the_file_is_found_in_another_letter_case_and_by_its_path(self):
        """connections.csv on a disk that tells the cases apart; --file for a list kept elsewhere."""
        p = Project(self, name="connections.csv")
        self.assertEqual(self.ok(p.run("match", "--company", "Contoso"))[0], "contacts | Contoso | 1")
        q = Project(self, network=False)
        other = q.root / "my contacts.csv"
        other.write_bytes((HEADER + "\n" + PEOPLE[2] + "\n").encode("utf-8"))
        self.assertEqual(self.ok(q.run("match", "--company", "Contoso", "--file", other))[0], "contacts | Contoso | 1")

    def test_no_file_no_career_folder_no_header_or_another_encoding_is_one_attention_line(self):
        self.refused(Project(self, network=False).run("match", "--company", "Contoso"), "no contacts file",
                     'your own list with "Name" and "Company"', "made before 20 December 2026", "ask the user whom they know")
        with tempfile.TemporaryDirectory() as empty:
            self.refused(run(CONTACTS, "check", cwd=empty), "career", "project root")
        self.refused(Project(self, raw=b"just, some\ntext, here\n").run("check"), "no header row")
        self.refused(Project(self, raw=(HEADER + "\nJqs\xe9,Roe,,,Contoso,,\n").encode("cp1252")).run("check"), "UTF-8")
        self.refused(Project(self, raw=(HEADER + "\nAna,Qima,,,Contoso,,\n").encode("utf-16")).run("check"), "UTF-8")
        self.refused(Project(self, raw=b"").run("check"), "no header row")

    def test_check_counts_the_people_and_an_old_file_is_noted_by_every_command(self):
        p = Project(self)
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Contoso"}]).encode("utf-8"))
        lines = self.ok(p.run("check"))
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^file: .*Connections\.csv \(6 people, 5 with a company, saved \d{4}-\d{2}-\d{2}\)$")
        self.assertEqual(len(self.ok(p.run("match", "--company", "Contoso"))), 2)
        old = time.time() - 240 * 86400
        os.utime(p.file, (old, old))
        for args, before in ((("check",), 1), (("match", "--company", "Contoso"), 2), (("count", "--cards", cards), 2)):
            with self.subTest(command=args[0]):
                lines = self.ok(p.run(*args))
                self.assertEqual(len(lines), before + 1)
                self.assertIn("note: the file is more than 180 days old", lines[-1])
                self.assertIn("ask the user whether it still holds", lines[-1])   # a newer copy of LinkedIn's has no company
                self.assertNotIn("copy", lines[-1])

    def test_a_file_without_companies_says_so_and_names_nobody(self):
        """LinkedIn's copies of the connections since 20 December 2026 hold names, profile addresses and dates, but
        no company (found in a fourth review). A file without a company column, or one whose people that are read
        all have an empty company cell, cannot say whom the user knows at a company: every command says so in one
        attention line, and with exit code 1 - never as nobody, and without a name or an address of the file. A
        list where some people have a company is read as before."""
        url = "https://www.linkedin.com/in/jane-roe-0a1"
        files = {"no company column": "First Name,Last Name,URL,Connected On\nJane,Roe," + url + ",10 Dec 2026\n",
                 "an empty company column": HEADER + "\nJane,Roe," + url + ",,,,10 Dec 2026\nBo,Qhen,,,,Lead,\n",
                 "spaces only": "Name,Company\nJane Roe,   \nBo Qhen,\u200b\n",
                 "signs only": "Name,Company\nJane Roe,-\nBo Qhen,?\nAna Qima,\u2014\n"}
        for name, text in files.items():
            p = Project(self, raw=text.encode("utf-8"))
            cards = p.root / "cards.json"
            cards.write_bytes(json.dumps([{"company": "Contoso"}]).encode("utf-8"))
            for args in (("check",), ("count", "--cards", cards), ("match", "--company", "Contoso")):
                with self.subTest(file=name, command=args[0]):
                    result = p.run(*args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(result.stderr, "")
                    lines = result.stdout.splitlines()
                    self.assertEqual(len(lines), 1, lines)
                    self.assertTrue(lines[0].startswith("attention: no "), lines)
                    for word in ('your own list with "Name" and "Company"', "20 December 2026"):
                        self.assertIn(word, lines[0])
                    for word in ("Jane", "Roe", "Bo", "Qhen", "linkedin.com/in", "contacts |", "with contacts"):
                        self.assertNotIn(word, lines[0])
        p = Project(self, raw=b"Name,Company\nAna Qima,Contoso\nBo Qhen,\n")
        self.assertEqual(self.ok(p.run("match", "--company", "Contoso")), [
            "contacts | Contoso | 1", "contact | Contoso | Ana Qima | - | Contoso | connected - | -"])
        self.assertRegex(self.ok(p.run("check"))[0], r"\(2 people, 1 with a company, saved ")
        # most people without a company: the answer comes with a note, so that a zero is not taken for nobody
        p = Project(self, raw="Name,Company\nAna Qima,\U0001e4d0\U0001e4d1\nBo Qhen,\n".encode("utf-8"))   # Unicode 15 letters
        self.assertEqual(p.run("check").returncode, 0)                          # a company, also on an older Python
        p = Project(self, raw=b"Name,Company\nAna Qima,Contoso\nBo Qhen,\nJo Lqe,-\n")
        self.assertEqual(self.ok(p.run("match", "--company", "Fabrikam")), [
            "contacts | Fabrikam | 0", "note: 2 of the 3 people read have no company in the file, so it cannot say where "
            "they work - ask the user whom they know there"])
        self.assertRegex(self.ok(p.run("check"))[0], r"\(3 people, 1 with a company, saved ")
        # the records that were not read are named in the refusal: they may hold the companies
        p = Project(self, raw=b"Name,Company\nAna Qima,\nBo Qhen,Acme, Inc\nCy Qiaz,Acme, Ltd\n")
        result = p.run("match", "--company", "Acme")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), "attention: no person read from the file has a company, and 2 rows were "
                         "not read, the first one on line 3: repair them and run again")
        p = Project(self, raw=b"Name,Company,Position\nAna Qima,,Lead\nBo Qhen,Contoso,Title (acting)\n")
        self.assertIn("and 1 row was not read, the first one on line 3", p.run("match", "--company", "Contoso").stdout)
        for rows, told in (('Bo Qhen,Company,"Lead\nEngineer"\n', "1 row was"),          # a record of two lines that also
                           ('Bo Qhen,Company,"Lead\nEngineer"\nCy Qiaz,Design,Lead\n', "2 rows were"),   # reads like a header
                           ('Bo Qhen,Design,"Lead\nEngineer"\n', "1 row was")):           # is one record (a fifth review)
            p = Project(self, raw=("Name,Company,Position\nAna Qima,,Lead\n" + rows).encode("utf-8"))
            for args in (("check",), ("match", "--company", "Design"), ("count", "--cards", "-")):
                with self.subTest(rows=rows, command=args[0]):
                    result = p.run(*args, stdin='[{"company": "Design"}]')
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"and {told} not read, the first one on line 3", result.stdout)
        p = Project(self, raw=("Name,Company\nAna Qima," + "\u2014" * 127 + "Design\n").encode("utf-8"))   # a company longer
        self.assertEqual(self.ok(p.run("match", "--company", "Design"))[0], "contacts | Design | 1")   # than is printed
        p = Project(self, raw=b"Name,Company\n")                                # a header and nobody under it
        for args in (("check",), ("match", "--company", "Contoso")):
            self.refused(p.run(*args), "the file lists nobody under its header")

    def test_a_path_in_the_form_of_an_address_is_masked(self):
        """A drive that is mounted under the user's address ("GoogleDrive-<address>") puts it into every path:
        the path that check and a refusal print has it masked, as the cells have (found in a fourth review)."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "GoogleDrive-jane.roe@example.com" / "My Drive" / "kit"
            (root / "career" / "network").mkdir(parents=True)
            for args in (("check",), ("match", "--company", "jo.lqe@example.org")):
                with self.subTest(command=args[0], file=False):
                    result = run(CONTACTS, *args, "--project", root, cwd=folder)
                    self.assertEqual(result.returncode, 1)
                    self.assertNotIn("@example.com", result.stdout)
                    self.assertIn(os.sep.join(("[e-mail]", "My Drive", "kit", "")), result.stdout)
            (root / "career" / "network" / "Connections.csv").write_bytes(b"Name,Company\nAna Qima,Contoso\n")
            for args in (("check",), ("match", "--company", "jo.lqe@example.org")):
                with self.subTest(command=args[0], file=True):
                    out = self.ok(run(CONTACTS, *args, "--project", root, cwd=folder))
                    self.assertNotIn("@example", "\n".join(out))

    def test_a_file_that_may_not_be_opened_gets_the_advice_to_close_it(self):
        """On Windows a spreadsheet that has the file open keeps every other program out, and the system says no more
        than "Permission denied": the message says what to do. The same for the cards of count."""
        contacts, p = load(CONTACTS), Project(self)
        denied = PermissionError(13, "Permission denied")
        advice = "Permission denied.* - close the program that has it open .*spreadsheet.*, and run again$"
        with mock.patch.object(Path, "read_bytes", side_effect=denied):
            with self.assertRaisesRegex(contacts.Unreadable, advice):
                contacts.read_people(p.file)
            with self.assertRaisesRegex(contacts.Unreadable, advice):
                contacts.companies_of("cards.json")

    def test_nothing_is_written(self):
        """No command changes or adds a file in the project - not a cache folder either."""
        p = Project(self)
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Northwind"}]).encode("utf-8"))
        before = p.files()
        for args in (("match", "--company", "Northwind"), ("count", "--cards", cards), ("check",)):
            self.ok(p.run(*args))
        self.assertEqual(p.files(), before)
        self.assertFalse(list(CONTACTS.parent.glob("__pycache__/contacts*")))


class Count(ContactsCase):
    CARDS = [{"key": "web:northwind/1", "title": "Product Designer", "company": "Northwind GmbH", "url": ""},
             {"key": "djinni:2", "title": "Designer", "company": "Confidential"},
             {"key": "dou:3", "title": "UX Designer", "company": "Tailspin"},
             {"key": "linkedin:4", "title": "UI Designer", "company": "northwind"},
             {"key": "feed:5", "title": "Designer"}, "not a card", {"key": "feed:6", "company": 5},
             {"key": "web:contoso/6", "title": "Researcher", "company": "Contoso"},
             {"key": "web:northwindow/7", "title": "Designer", "company": "Northwindow"}]

    def cards(self, p, data=None, raw=None):
        path = p.root / "cards.json"
        path.write_bytes(raw if raw is not None else json.dumps(self.CARDS if data is None else data).encode("utf-8"))
        return path

    def test_one_line_for_each_company_that_has_contacts(self):
        """A company named twice is one company; a hidden one and a card without a company are left out; a
        company with people only under a similar name is shown, but not counted; no person's name is printed."""
        p = Project(self)
        lines = self.ok(p.run("count", "--cards", self.cards(p)))
        self.assertEqual(lines, ["contacts | Northwind GmbH | 1 | similar name: 1", "contacts | Contoso | 1",
                                 "contacts | Northwindow | 0 | similar name: 1", "checked: 4, with contacts: 2"])
        self.assertNotIn("Roe", "\n".join(lines))

    def test_two_spellings_that_find_the_same_people_are_one_company(self):
        """The cards are told apart by the name that the lookup uses. Accents and a legal form at the end do not
        make a second company; a legal form in front may be a part of the name, and does. The order of the
        cards changes nothing, and a name of legal words alone is no company."""
        p = Project(self, ["Ana,Qima,,,Société Adatüm,Designer,", "Bo,Qhen,,,Litware,Designer,"])
        for names in (["Société Adatüm", "Societe Adatum Ltd"], ["Societe Adatum Ltd", "Société Adatüm", "Ltd"]):
            with self.subTest(cards=names):
                lines = self.ok(p.run("count", "--cards", self.cards(p, data=[{"company": name} for name in names])))
                self.assertEqual(lines, [f"contacts | {names[0]} | 1", "checked: 1, with contacts: 1"])
        for names in (["AG Litware", "Litware"], ["Litware", "AG Litware"]):
            with self.subTest(cards=names):
                lines = self.ok(p.run("count", "--cards", self.cards(p, data=[{"company": name} for name in names])))
                self.assertEqual(sorted(lines[:-1]), ["contacts | AG Litware | 0 | similar name: 1", "contacts | Litware | 1"])
                self.assertEqual(lines[-1], "checked: 2, with contacts: 1")

    def test_cards_that_cut_one_name_into_other_words_are_one_company(self):
        """"North Wind" and "Northwind" find the same contacts, so they are one company - but only "North Wind"
        has "North" as a similar name. The line holds both, each person once, in whichever order the cards come
        (found in a second review)."""
        p = Project(self, raw=b"Name,Company\nPat Hqll,North\nAna Qima,North Wind\nBo Qhen,Northwind Ltd\n")
        for names in (["North Wind", "Northwind"], ["Northwind", "North Wind"], ["Northwind", "NORTH  WIND", "North Wind Inc"]):
            with self.subTest(cards=names):
                lines = self.ok(p.run("count", "--cards", self.cards(p, data=[{"company": name} for name in names])))
                self.assertEqual(lines, [f"contacts | {names[0]} | 2 | similar name: 1", "checked: 1, with contacts: 1"])

    def test_a_long_name_on_a_card_is_compared_whole(self):
        """A card's company of more than 120 characters is compared whole, as match compares it: its first 119
        characters are not another company's whole name (found in a third review)."""
        p = Project(self, raw=("Name,Company\nPat Hqll,Design " + "X" * 112 + "\n").encode("utf-8"))
        name = "Design " + "X" * 130
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": name}]).encode("utf-8"))
        self.assertEqual(self.ok(p.run("count", "--cards", cards)), ["checked: 1, with contacts: 0"])
        self.assertEqual(self.ok(p.run("match", "--company", name))[0].split(" | ")[2], "0")

    def test_the_cards_can_come_from_stdin_and_with_a_byte_order_mark(self):
        p = Project(self)
        lines = self.ok(p.run("count", "--cards", "-", stdin=json.dumps(self.CARDS)))
        self.assertEqual(lines[-1], "checked: 4, with contacts: 2")
        marked = self.cards(p, raw=b"\xef\xbb\xbf" + json.dumps(self.CARDS).encode("utf-8"))
        self.assertEqual(self.ok(p.run("count", "--cards", marked))[-1], "checked: 4, with contacts: 2")

    def test_the_cards_on_stdin_are_read_as_utf8_whatever_the_console(self):
        """A Windows console has its own code page; the cards are bytes of UTF-8, with or without a mark."""
        rows = ["Ana,Qima,,,Студія Контосо,Designer,", "Bo,Qhen,,,Contoso,Designer,"]
        p = Project(self, rows)
        cards = json.dumps([{"company": "Студія Контосо"}, {"company": "Contoso"}], ensure_ascii=False).encode("utf-8")
        env = child_env(PYTHONUTF8="0", PYTHONIOENCODING="cp1251")
        for data in (cards, b"\xef\xbb\xbf" + cards):
            result = subprocess.run([sys.executable, "-B", str(CONTACTS), "count", "--cards", "-"], cwd=str(p.root),
                                    input=data, capture_output=True, env=env, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.decode("utf-8").splitlines()[-1], "checked: 2, with contacts: 2")

    def test_no_cards_is_a_normal_answer_and_broken_cards_are_refused(self):
        p = Project(self)
        self.assertEqual(self.ok(p.run("count", "--cards", self.cards(p, data=[]))), ["checked: 0, with contacts: 0"])
        self.refused(p.run("count", "--cards", self.cards(p, data={"company": "Contoso"})), "JSON list")
        self.refused(p.run("count", "--cards", self.cards(p, raw=b"[{")), "cards cannot be read")
        self.refused(p.run("count", "--cards", p.root / "missing.json"), "cards cannot be read")

    def test_many_rows_of_one_cell_are_read_in_seconds(self):
        """Many thousand rows "Notes" under the header: each is a row of one cell, looked at once."""
        p = Project(self, raw=("Name,Company\nAna Qima,Contoso\n" + "Notes\n" * 61400 + "Bo Qhen,Contoso\n").encode("utf-8"))
        started = time.monotonic()
        self.assertRegex(self.ok(p.run("check"))[0], r"\(2 people, 2 with a company, saved ")
        self.assertLess(time.monotonic() - started, 30)

    def test_a_long_list_of_companies_is_answered_in_seconds(self):
        """Thousands of contacts and hundreds of companies in one run. That the people are found through
        an index, and not by a walk through the file: Names, test_the_index_looks_only_at_people_who_can_match."""
        rows = [f"P{n},Roe,,,Company {n % 3900} Labs,Designer," for n in range(20000)]
        p = Project(self, rows)
        cards = self.cards(p, data=[{"company": f"Company {n} Labs"} for n in range(300)])
        started = time.monotonic()
        lines = self.ok(p.run("count", "--cards", cards))
        self.assertEqual(lines[-1], "checked: 300, with contacts: 300")
        self.assertLess(time.monotonic() - started, 30)


class Hardening(ContactsCase):
    """What a careless or a hostile file must not get through (an independent review of the 2.18 preview)."""

    def test_an_address_hidden_by_invisible_characters_is_still_masked(self):
        """A zero-width space, a word joiner or a direction mark inside an address, or a full-width @, must
        not carry it past the mask: such characters are dropped or folded before the address is looked for."""
        hidden = ["jane.roe@exa\u200bmple.com", "ravi\u2060@example.com", "jane.roe@\u202dexample.com",
                  "jane.roe\uff20example.com", "jane\u00ad.roe@example.com",
                  "jane.roe@exa\u034fmple.com", "jane.roe@exa\ufe0fmple.com",      # marks that show nothing
                  "jane.roe@exa\U000e0101mple.com", "jane.roe@exa\u3164mple.com",   # a variation selector, a Hangul filler
                  '""jane roe""@example.com', "jane.roe@[192.0.2.7]", "jane.roe@example", "jane.roe\ufe6bexample.com",
                  "jane.roe@exa\u2019mple.com@", "@jane.roe@exa\u2019mple.com)",              # more than one sign in a piece
                  "jane.roe@example.com@other.example.com", "@jane.roe@exa\u034fmple.com"]   # a second host; a sign left at the mask
        rows = [f'P{n},"Roe {address}",,,Contoso,"write to {address}",' for n, address in enumerate(hidden)]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso", "--limit", "50"))
        self.assertEqual(lines[0], f"contacts | Contoso | {len(hidden)}")
        for line in lines[1:]:
            self.assertEqual(line.split(" | ")[2:4], [line.split(" | ")[2].split()[0] + " Roe [e-mail]", "write to [e-mail]"])
        self.assertNotIn("@", "\n".join(lines))
        self.assertNotIn("example", "\n".join(lines))
        self.assertNotIn("192", "\n".join(lines))

    def test_an_address_with_spaces_around_the_sign_loses_its_host(self):
        """"jane.roe @ example.com" is still an address to a reader: the sign and the host are masked. An
        "@" that names a company or an account is left as it is."""
        spaced = ["jane.roe @ example.com", "jane.roe@ example.com", "jane.roe @example.com", "jane.roe\u00a0@\u00a0example.com"]
        plain = ["Designer @ Contoso", "@jane_roe", "Designer @Contoso", "Research @ scale"]
        rows = ([f'S{n},Roe,,,Contoso,"{text}",' for n, text in enumerate(spaced)]
                + [f'T{n},Roe,,,Contoso,"{text}",' for n, text in enumerate(plain)])
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso", "--limit", "50"))
        positions = {line.split(" | ")[2]: line.split(" | ")[3] for line in lines[1:]}
        self.assertEqual({positions[f"S{n} Roe"] for n in range(len(spaced))}, {"jane.roe [e-mail]"})
        self.assertEqual([positions[f"T{n} Roe"] for n in range(len(plain))], plain)
        self.assertNotIn("example", "\n".join(lines))

    def test_a_sign_in_brackets_or_between_two_cells_of_a_name_is_still_the_sign(self):
        """"jane.roe (@) example.com" reads as an address, and so do a first name and a last name that make
        one when they are printed side by side."""
        forms = ["jane.roe (@) example.com", "jane.roe [@] example.com", "jane.roe <@> example.com", "jane.roe {@} example.com",
                 "jane.roe '@' example.com", "jane.roe -@- example.com", "jane.roe ( @ ) example.com", "jane.roe(@)example.com",
                 "jane.roe (@)example.com", "jane.roe@ (example.com)",
                 "jane.roe “@” example.com", "jane.roe «@» example.com", "jane.roe 【@】 example.com", "jane.roe =@= example.com",
                 "jane.roe +@+ example.com", "jane.roe –@– example.com", "jane.roe ⟨@⟩ example.com", "jane.roe @= example.com"]
        rows = [f'B{n},Roe,,,Contoso,"{text}",' for n, text in enumerate(forms)]
        rows += ["jane.roe@,example.com,,,Contoso,Designer,", "jane.roe,@example.com,,,Contoso,Designer,",
                 "jane.roe,@,,,Contoso,example.com,"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso", "--limit", "50"))
        self.assertEqual(lines[0], f"contacts | Contoso | {len(rows)}")
        for line in lines[1:len(forms) + 1]:                  # the host is gone; a first part that stood apart stays
            self.assertRegex(line.split(" | ")[3], r"^(jane\.roe( \( \))? )?\[e-mail\]$")
        self.assertEqual([line.split(" | ")[2] for line in lines[len(forms) + 1:len(forms) + 3]], ["jane.roe [e-mail]"] * 2)
        self.assertNotIn("example", "\n".join(lines[:len(forms) + 3]))
        self.assertNotIn("@", "\n".join(lines[:len(forms) + 3]))
        # a name and a position are two fields of the line: an address cut in two between them is out of the mask's reach
        self.assertEqual(lines[-1].split(" | ")[2:4], ["jane.roe @", "example.com"])

    def test_an_address_in_the_company_cell_does_not_change_the_name(self):
        rows = ['Ana,Qima,,,"Contoso (jobs@contoso.example)",Designer,']
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertEqual(lines, ["contacts | Contoso | 1", "contact | Contoso | Ana Qima | Designer | Contoso ([e-mail]) | "
                                                           "connected - | -"])

    def test_a_nul_character_never_carries_an_address_through(self):
        """Python 3.11+ reads a line with a NUL and the mask sees the whole address; an older csv module refuses
        the line, and the file is not read at all. Either way no address is printed."""
        result = Project(self, ['Ana,"Qima jane.roe@example\x00.com",,,Contoso,,']).run("match", "--company", "Contoso")
        self.assertNotIn("@", result.stdout)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        if result.returncode:
            self.refused(result, "cannot be read as CSV")
        else:
            self.assertEqual(self.ok(result)[1].split(" | ")[2], "Ana Qima [e-mail]")

    def test_a_company_is_compared_whole_or_not_read(self):
        """The first 2,000 characters of "Design", a long run of spaces or of invisible characters and "Europe"
        are no "Design": a company cell longer than that is not read, and a note says so - also when the cell
        grows past that length only when its signs are unfolded. Under that length the name is compared whole,
        also when the mask of an address makes it longer than the cell: no cut leaves its first word alone
        (found in a third review)."""
        rows = ["P,One,,,Design" + " " * 2000 + " Europe,Lead,", "P,Two,,,Design" + "\u200b" * 2000 + " Europe,Lead,",
                "P,Three,,,Design " + "\ufdfa" * 120 + " Europe,Lead,",     # signs that unfold into 18 characters each
                "Bo,Qhen,,,Design,Lead,"]
        p = Project(self, rows)
        lines = self.ok(p.run("match", "--company", "Design"))
        self.assertEqual(lines, ["contacts | Design | 1", "contact | Design | Bo Qhen | Lead | Design | connected - | -",
                                 "note: the company cell of the record that starts on line 5 (and 2 more such) is longer than "
                                 "2000 characters, or becomes so when its signs are unfolded: it is not read, because a "
                                 "company's name is compared whole. Write only the name there"])
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Design"}]).encode("utf-8"))
        self.assertEqual(self.ok(p.run("count", "--cards", cards))[0], "contacts | Design | 1")
        self.assertRegex(self.ok(p.run("check"))[0], r"\(1 person, 1 with a company, saved ")
        masked = "Pat,Hqll,,,Design...." + " a@b.co" * 221 + " Europe,Lead,"         # the masks end just where a cut would be
        self.assertEqual(self.ok(Project(self, [masked]).run("match", "--company", "Design")),
                         ["contacts | Design | 0 | similar name: 1", "similar name | Design | - | people: 1"])

    def test_a_letter_that_this_python_does_not_know_is_still_a_letter(self):
        """A letter of a newer Unicode than the one of this Python (3.10 knows Unicode 13) is unknown to it, not
        nothing: "Desi\U0001DF00gn" is no "Design", on any Python the kit runs on (found in a third review)."""
        text = "Name,Company\nPat Hqll,Desi\U0001DF00gn\nJo Lqe,Design\U0001E290\nAna Qima,Design \U0001E290\U0001E290\n"
        lines = self.ok(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Design"))
        self.assertEqual(lines[0], "contacts | Design | 0 | similar name: 1")
        self.assertTrue(lines[1].startswith("similar name | Design | "), lines)
        self.assertEqual(len(lines), 2)

    def test_characters_that_show_nothing_are_not_printed(self):
        """Variation selectors, a joiner of graphemes and Hangul fillers show nothing, like a zero-width space:
        they are dropped from what is printed, so no text can ride in them through a similar name or a contact
        line (found in a third review). So are the format characters of Unicode 14 and 15, also on a Python whose
        Unicode does not know them yet (found in a fourth review). A NUL is dropped before the file is read, on every
        Python."""
        hidden = "".join(chr(0xE0100 + b) if b >= 16 else chr(0xFE00 + b) for b in b"jane.roe@example.com")
        text = (f"Name,Company,Position\nPat Hqll,Design Lab{hidden},Lead\nJo Lqe\u034f\u3164\u2065\u0890\U0001343a,Design,Lead\ufe0f{hidden}\n"
                "Ana Qima,Con\x00toso,Lead\n")
        result = Project(self, raw=text.encode("utf-8")).run("match", "--company", "Design", "--company", "Contoso")
        self.assertEqual(self.ok(result), [
            "contacts | Design | 1 | similar name: 1", "contact | Design | Jo Lqe | Lead | Design | connected - | -",
            "similar name | Design | Design Lab | people: 1",
            "contacts | Contoso | 1", "contact | Contoso | Ana Qima | Lead | Contoso | connected - | -"])
        self.assertFalse(any(0xFE00 <= ord(c) <= 0xFE0F or 0xE0100 <= ord(c) <= 0xE01EF for c in result.stdout))

    def test_a_header_after_forty_lines_of_notes_is_not_looked_for(self):
        raw = ("\n".join(["a note"] * 45 + [HEADER] + PEOPLE) + "\n").encode("utf-8")
        self.refused(Project(self, raw=raw).run("check"), "no header row")
        raw = ("\n".join(["a note"] * 30 + [HEADER] + PEOPLE) + "\n").encode("utf-8")
        self.assertEqual(self.ok(Project(self, raw=raw).run("match", "--company", "Contoso"))[0], "contacts | Contoso | 1")

    def test_a_hidden_employer_is_nobody_on_either_side(self):
        """"Confidential" in the file is not a part of "Confidential Labs", and a posting of "Stealth" does not
        find the people of "Stealth Labs": each side is guarded by itself."""
        rows = ["Omar,Qaddad,,,Confidential,Recruiter,", "Ana,Qima,,,Stealth Labs,Designer,"]
        p = Project(self, rows)
        self.assertEqual(self.ok(p.run("match", "--company", "Confidential Labs")), ["contacts | Confidential Labs | 0"])
        self.assertEqual(self.ok(p.run("match", "--company", "Stealth")), ["contacts | Stealth | 0"])
        self.assertEqual(self.ok(p.run("match", "--company", "Stealth Labs"))[0], "contacts | Stealth Labs | 1")

    def test_a_profile_address_is_printed_whole_or_not_at_all(self):
        """A long address - a percent-encoded name - is never cut: a cut link leads nowhere."""
        long = "https://example.com/in/" + "%D0%B0" * 30 + "-205"          # 207 characters
        too_long = "https://example.com/in/" + "x" * 450
        rows = [f"Ana,Qima,{long},,Contoso,Designer,", f"Bo,Qhen,{too_long},,Contoso,Designer,"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
        self.assertGreater(len(long), 190)
        self.assertEqual([line.split(" | ")[6] for line in lines[1:]], [long, "-"])

    def test_accents_do_not_tell_two_spellings_of_one_company_apart(self):
        rows = ["Ana,Qima,,,Société Adatüm,Designer,", "Bo,Qhen,,,Fabrikám Études SA,Designer,"]
        p = Project(self, rows)
        self.assertEqual(self.ok(p.run("match", "--company", "Societe Adatum"))[0], "contacts | Societe Adatum | 1")
        self.assertEqual(self.ok(p.run("match", "--company", "Fabrikam Etudes"))[0], "contacts | Fabrikam Etudes | 1")
        self.assertEqual(self.ok(p.run("match", "--company", "Société"))[0], "contacts | Société | 0 | similar name: 1")

    def test_a_quotation_mark_that_is_never_closed_is_reported_with_its_line(self):
        """Without this the csv module reads the rest of the file as one cell, and everybody after the mark
        is lost without a word."""
        rows = ['Ana,"Qima,,,Contoso,Designer,', "Bo,Qhen,,,Contoso,Designer,", "Cy,Dale,,,Contoso,Designer,"]
        line = self.refused(Project(self, rows).run("match", "--company", "Contoso"), "cannot be read as CSV near line 5:",
                            "repair that line")                              # three lines of notes, the header, then Ana
        self.assertNotIn("Qhen", line)
        rows = [f"P{n},Roe,,,Contoso,Designer," for n in range(99)] + ['Ana,"Qima,,,Contoso,Designer,'] + \
               [f"Q{n},Roe,,,Contoso,Designer," for n in range(880)]
        self.refused(Project(self, rows).run("check"), "cannot be read as CSV near line 104:")   # where it opens, not the end

    NOTE = JOINED.format(5)

    def test_a_record_with_joined_lines_is_not_read(self):
        """A quotation mark that finds a pair some lines further down joins those lines into one cell: the file
        reads without an error. Every command says so, and nobody of those lines is printed - whose cell is
        whose, nobody can say."""
        rows = ['Ana,Qima,,,Contoso,"Designer,', "Bo,Qhen,https://example.com/in/bo-qhen,,Fabrikam,Researcher,",
                "Cy,Dale,,,Contoso,Designer,", 'Di,Eze,,,Contoso,Designer",', "Ed,Fqx,,,Contoso,Designer,"]
        p = Project(self, rows)
        lines = self.ok(p.run("match", "--company", "Contoso"))
        self.assertEqual(lines[:2], ["contacts | Contoso | 1", "contact | Contoso | Ed Fqx | Designer | Contoso | connected - | -"])
        self.assertTrue(lines[2].startswith(self.NOTE), lines[2])
        self.assertEqual(len(lines), 3)
        for word in ("Ana", "Qhen", "Fabrikam", "bo-qhen", "Dale", "Eze"):
            self.assertNotIn(word, "\n".join(lines))
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Contoso"}]).encode("utf-8"))
        for args in (("check",), ("count", "--cards", cards)):
            self.assertTrue(self.ok(p.run(*args))[-1].startswith(self.NOTE), args)

    def test_the_cells_after_a_joined_cell_are_another_persons_and_are_not_read(self):
        """The mark opens in one person's line and closes in another's: the rest of that record - a company, a
        position, a profile address - belongs to the second person. Nobody is printed under a company that is
        not theirs, whichever columns the two marks stand in."""
        cases = {
            "the same column, two lines on": ['Ana,"Qima,,,Contoso,Designer,', "Bo,Qhen,,,Contoso,Designer,",
                                              'Di,Eze",https://example.com/in/di-eze,,Fabrikam,Head of Talent,2024-01-11'],
            "the same column, the next line": ['Ana,"Qima,,,Contoso,Designer,',
                                               'Di,Eze",https://example.com/in/di-eze,,Fabrikam,Head of Talent,2024-01-11'],
            "an earlier column of the next line": ['Ana,Qima,,,Contoso,"Designer,',
                                                   'Di",Eze,https://example.com/in/di-eze,,Fabrikam,Head of Talent,2024-01-11'],
            "the first column of both lines": ['"Ana,Qima,,,Contoso,Designer,',
                                               'Di",Eze,https://example.com/in/di-eze,,Fabrikam,Head of Talent,2024-01-11'],
            "the last column, then the first": ['Ana,Qima,,,Contoso,Designer,"2021-03-05',
                                                'Di",Eze,https://example.com/in/di-eze,,Fabrikam,Head of Talent,2024-01-11'],
        }
        for name, rows in cases.items():
            with self.subTest(case=name):
                lines = self.ok(Project(self, rows + ["Ed,Fqx,,,Fabrikam,Designer,"]).run("match", "--company", "Fabrikam"))
                self.assertEqual(lines[:2], ["contacts | Fabrikam | 1", "contact | Fabrikam | Ed Fqx | Designer | Fabrikam | connected - | -"])
                self.assertTrue(lines[2].startswith(self.NOTE), lines[2])
                self.assertEqual(len(lines), 3)
                for word in ("Ana", "Eze", "di-eze", "Head of Talent"):
                    self.assertNotIn(word, "\n".join(lines))
        first = self.ok(Project(self, cases["the last column, then the first"]).run("match", "--company", "Contoso"))
        self.assertEqual(first[0], "contacts | Contoso | 0")                 # the person of the first line is not read either

    def test_a_record_of_two_lines_is_not_read(self):
        """A position written on two lines cannot be told from two lines that broken quotation marks joined -
        two people in one record. With or without a comma in the cell the record is not read, and the note
        says so; a line end of another kind inside a record is a line of the file too."""
        for cell in ('"Designer\nand researcher"', '"Designer,\nresearcher, writer"', '"Designer\rand researcher"'):
            with self.subTest(cell=cell):
                rows = [f"Ana,Qima,,,Contoso,{cell},2022-07-01", "Bo,Qhen,,,Contoso,Designer,"]
                lines = self.ok(Project(self, rows).run("match", "--company", "Contoso"))
                self.assertEqual(lines[:2], ["contacts | Contoso | 1", "contact | Contoso | Bo Qhen | Designer | Contoso | connected - | -"])
                self.assertTrue(lines[-1].startswith(self.NOTE), lines[-1])
                self.assertEqual(len(lines), 3)
        two = b'Name,Company\nAna Qima,Contoso\n"Pat Hqll\nBo Qhen",Fabrikam\n'      # two marks, two people, one "name"
        lines = self.ok(Project(self, raw=two).run("match", "--company", "Fabrikam"))
        self.assertEqual(lines[0], "contacts | Fabrikam | 0")
        self.assertTrue(lines[1].startswith(JOINED.format(3)), lines[1])

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "a folder cannot be closed this way on Windows or for root")
    def test_a_folder_that_cannot_be_listed_is_one_attention_line(self):
        p = Project(self)
        p.file.parent.chmod(0)
        self.addCleanup(p.file.parent.chmod, 0o700)
        self.refused(p.run("match", "--company", "Contoso"), "cannot be read",
                     "allow this program to read it, and run again")

    @unittest.skipIf(os.name == "nt", "the cases are made with POSIX calls")
    def test_no_input_no_output_and_a_link_to_itself_end_without_a_traceback(self):
        """count --cards - with no input at all; a run with no output at all; a project folder that is a link to
        itself: an answer each time - exit code 1, or 0 when nothing went wrong - and no traceback."""
        p = Project(self)
        command = [sys.executable, "-B", str(CONTACTS)]
        closed = subprocess.run(command + ["count", "--cards", "-"], cwd=str(p.root), capture_output=True, text=True,
                                env=child_env(), preexec_fn=lambda: os.close(0), timeout=120)
        self.refused(closed, "cards cannot be read")
        silent = subprocess.run(command + ["check"], cwd=str(p.root), stderr=subprocess.PIPE, text=True, env=child_env(),
                                preexec_fn=lambda: os.close(1), timeout=120)
        self.assertEqual((silent.returncode, silent.stderr), (0, ""))
        loop = p.root / "loop"
        loop.symlink_to(loop)
        self.refused(subprocess.run(command + ["check", "--project", str(loop)], cwd=str(p.root), capture_output=True, text=True,
                                    env=child_env(), timeout=120), "loop")

    def test_a_failed_run_without_a_reader_of_its_output_ends_quietly(self):
        """The reader of the output is gone before the only line - an attention line - is written: exit code 1 and
        nothing on stderr. The pipe is closed before the script starts, so this runs the same on every system."""
        p = Project(self, network=False)                  # no contacts file: one attention line
        read, write = os.pipe()
        os.close(read)
        try:
            done = subprocess.run([sys.executable, "-B", str(CONTACTS), "check"], cwd=str(p.root), stdout=write,
                                  stderr=subprocess.PIPE, env=child_env(), timeout=120)
        finally:
            os.close(write)
        self.assertEqual((done.returncode, done.stderr), (1, b""))

    def test_a_reader_that_went_away_ends_the_run_without_a_traceback(self):
        """"| head" closes the output while the script still writes: exit code 1, nothing on stderr. On Windows the
        closed pipe answers with another error than on macOS and Linux, so this runs there too."""
        p = Project(self, [f"P{n},Roe,,,Contoso,Designer," for n in range(5300)])
        reader = subprocess.Popen([sys.executable, "-B", str(CONTACTS), "match", "--company", "Contoso", "--limit", "5300"],
                                  cwd=str(p.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=child_env())
        self.assertTrue(reader.stdout.readline().startswith(b"contacts | Contoso | 5300"))
        reader.stdout.close()
        error = reader.stderr.read()
        reader.stderr.close()
        self.assertEqual((reader.wait(timeout=120), error), (1, b""))

    def test_cards_nested_too_deep_are_one_attention_line(self):
        p = Project(self)
        cards = p.root / "cards.json"
        cards.write_bytes(b"[" * 100000)
        self.refused(p.run("count", "--cards", cards), "cards cannot be read")


class Shape(ContactsCase):
    """A record is read only when its cells stand where the header says, and a file has one header (found in
    three reviews of the 2.18 preview): nobody is printed under a company that is another cell of their
    record, or a cell of somebody else's."""

    UNEVEN = ("note: {} more or fewer cells than the header above, or a quotation mark without its pair or inside a cell "
              "(the first one starts on line {}): not read, because the cell in the company's place may be another one")
    ADVICE = ("Write that list under the first header, with the same columns, or keep it out of the file - or, if the line "
              "is a person, change the cell of it that reads like the name of a column")
    STOPPED = "note: {} not read: line {} reads like the header of another table, and a file has one header. " + ADVICE
    ALONE = "note: line {} reads like the header of another table, and a file has one header: the line is not read. " + ADVICE
    NO_HEADER = 'no header row with "First Name" (or "Name") and "Company"'

    def match(self, text, *companies):
        result = Project(self, raw=text.encode("utf-8")).run("match", *(x for name in companies for x in ("--company", name)))
        return self.ok(result)

    def test_the_columns_never_move(self):
        """Two lists in one file with their columns in another order. The header of the second one may be as
        good as the first - a row of column names and nothing else - or it may be one person whose cells are
        those names: nobody can say which. So the second list is not read, and a position of it is no company."""
        text = "Name,Company,Position\nAna Qima,Design,Engineer\nName,Position,Company\nPat Hqll,Design,Fabrikam\n"
        self.assertEqual(self.match(text, "Design", "Fabrikam"), [
            "contacts | Design | 1", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
            "contacts | Fabrikam | 0", self.STOPPED.format("1 record is", 3)])
        wider = "Name,Company\nAna Qima,Design\nFirst Name,Last Name,Position,Company\nPat,Hqll,Design,Fabrikam\n"
        self.assertEqual(self.match(wider, "Design", "Fabrikam"), [
            "contacts | Design | 1", "contact | Design | Ana Qima | - | Design | connected - | -",
            "contacts | Fabrikam | 0", self.STOPPED.format("1 record is", 3)])
        moved = ("Name,Company,Position\nAna Qima,Contoso,Designer\nName,Position,Company\nPat Hqll,Tailspin,Fabrikam liaison\n"
                 "Bo Qhen,Northwind,Recruiter\n")
        self.assertEqual(self.match(moved, "Tailspin", "Northwind", "Fabrikam", "Recruiter"), [
            "contacts | Tailspin | 0", "contacts | Northwind | 0", "contacts | Fabrikam | 0", "contacts | Recruiter | 0",
            self.STOPPED.format("2 records are", 3)])
        other = "Name,Company,Position\nAna Qima,Contoso,Designer\nName,Company,E-mail\nZed Second,Contoso,zed.second@example.com\n"
        result = Project(self, raw=other.encode("utf-8")).run("match", "--company", "Contoso")
        self.assertEqual(self.ok(result), ["contacts | Contoso | 1", "contact | Contoso | Ana Qima | Designer | Contoso | connected - | -",
                                           self.STOPPED.format("1 record is", 3)])
        self.assertNotIn("zed", result.stdout.casefold())                    # its e-mail column is no position

    def test_a_record_with_a_cell_too_many_or_too_few_is_not_read(self):
        """A cell is missing or cut in two, so the cell in the company's place may be the position or the
        employer of somebody else's line. The record is left out, the others are read, and a note says so."""
        cases = {
            "a cell too many": "Name,Position,Company\nPat Hqll,Writer,Design,Fabrikam\nAna Qima,Lead,Design\n",
            "a cell too few": "Name,Email Address,Company,Position\nPat Hqll,Fabrikam,Design\nAna Qima,,Design,Lead\n",
            "the last empty cell left out": "Name,Company,Position\nPat Hqll,Design\nAna Qima,Design,Lead\n",
        }
        broken = {                                # a record of several lines has its own note
            "a cell too few, one of two lines": 'Name,Email Address,Company,Position\nPat Hqll,Fabrikam,"Design\nlead"\n'
                                                "Ana Qima,,Design,Lead\n",
            "a cell too many before a broken one": 'Name,Position,Company\nPat Hqll,Writer,Design,"Fabrikam\nx,y"\n'
                                                   "Ana Qima,Lead,Design\n",
            "a cell too few before a broken one": 'Name,Email Address,Company,Position\nPat Hqll,Fabrikam,"Design\nlead,x",y\n'
                                                  "Ana Qima,,Design,Lead\n",
            "the right number of cells, one of them broken": 'Name,Company,Position\nPat Hqll,Design,"Lead\nx,Fabrikam"\n'
                                                             "Ana Qima,Design,Lead\n",
        }
        for name, text in {**cases, **broken}.items():
            with self.subTest(case=name):
                lines = self.match(text, "Design", "Design lead", "Fabrikam")
                self.assertEqual(lines[:-1], ["contacts | Design | 1", "contact | Design | Ana Qima | Lead | Design | connected - | -",
                                              "contacts | Design lead | 0 | similar name: 1",
                                              "similar name | Design lead | Design | people: 1", "contacts | Fabrikam | 0"])
                note = JOINED.format(2) if name in broken else self.UNEVEN.format("1 record has", 2)
                self.assertTrue(lines[-1].startswith(note), lines[-1])
                self.assertNotIn("Pat", "\n".join(lines))

    def test_a_quotation_mark_inside_a_cell_cuts_the_record(self):
        """A list written with a space after each comma, whose writer put a cell in quotation marks after that
        space ('Pat Hqll, "Lead, Design", Tailspin') - or after "=", as a spreadsheet's formula text has it. For
        csv such a mark opens nothing: the cell is cut in two at its comma, and its half stands in the company's
        place. A cell outside quotation marks with an odd number of them is such a half: the record is not read,
        and nothing of it is printed, not as a contact and not as a similar name (found in a third review). So is
        a record with a straight mark in a cell outside quotation marks: a writer of csv puts such a cell in them.
        The address of a LinkedIn profile in the row changes nothing: it says nothing of who wrote the row, and a
        list of the user's own can hold one - so a lone mark ("Engineer » Platform") reads as a cut there too, and
        in quotation marks the cell is read (found in a fourth review; also a mark of type inside the marks, which
        leaves one half even)."""
        files = {"a space": "Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, met in May\nPat Hqll, \"Lead, Design\", Tailspin\n",
                 "a formula": 'Name,Position,Company,Notes\nJo Lqe,Lead,Contoso,x\nPat Hqll,="Lead, Design",Tailspin\n',
                 "a similar name": 'Name, Company, Position, Notes\nJo Lqe, Contoso, Lead, x\nPat Hqll, "Design, Lab", Lead\n',
                 "a name in a position": 'Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, x\n'
                                         'Pat Hqll, "Assistant, Design Lab of Jane Roe", Tailspin\n',
                 "marks of type": "Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, x\nPat Hqll, \u201cLead, Design\u201d, Tailspin\n",
                 "guillemets": "Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, x\nPat Hqll, \u00abLead, Design\u00bb, Tailspin\n",
                 "a formula of two marks": 'Name,Position,Company,Notes\nJo Lqe,Lead,Contoso,x\n'
                                           'Pat Hqll,=HYPERLINK("https://example.org/p", "Design"),Tailspin\n',
                 "a nickname": 'Name,Company,Position\nJo Lqe,Contoso,Lead\nPat "PJ" Hqll,Design,Lead\n',
                 "a profile address": "Name,URL,Position,Company,Notes\nJo Lqe,,Lead,Contoso,x\n"
                                      "Pat Hqll,https://www.linkedin.com/in/pat-hqll-0a1, \u201cLead, Design\u201d, Tailspin\n",
                 "a mark inside the marks": "Name,URL,Position,Company,Notes\nJo Lqe,,Lead,Contoso,x\n"
                                            "Pat Hqll,https://www.linkedin.com/in/pat-hqll-0a1, \u201cLead \u00bb Platform, "
                                            "Design\u201d, Tailspin\n",
                 "a full-width straight mark": "Name,Position,Company,Notes\nJo Lqe,Lead,Contoso,met in May\n"
                                               "Pat Hqll,\uff02Lead, Design\uff02,Tailspin\n",
                 "corner brackets": "Name,URL,Position,Company,Notes\nJo Lqe,,Lead,Contoso,x\n"
                                    "Pat Hqll,https://www.linkedin.com/in/pat-hqll-0a1,\u300cLead, Design\u300d,Tailspin\n",
                 "single guillemets": "Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, x\n"
                                      "Pat Hqll, \u2039Lead, Design\u203a, Tailspin\n",
                 "German single marks": "Name, Position, Company, Notes\nJo Lqe, Lead, Contoso, x\n"
                                        "Pat Hqll, \u201aLead, Design\u2018, Tailspin\n"}
        for name, text in files.items():
            with self.subTest(case=name):
                lines = self.match(text, "Design")
                self.assertEqual(lines[0], "contacts | Design | 0")
                self.assertTrue(lines[1].startswith(self.UNEVEN.format("1 record has", 3)), lines)
                self.assertEqual(len(lines), 2)
                for word in ("Pat", "Jane", "Lab"):
                    self.assertNotIn(word, "\n".join(lines))
        written = ('Name,Company,Position\n"Jo ""JJ"" Lqe",Design,Lead\n"Hqll, Pat",Design,"Lead, ""Design"""\n'
                   "Bo O'Brien,Design,Lead \u00abOst\u00bb\n")                  # as a writer of csv puts them
        linkedin = [f"Jane,Roe,https://www.linkedin.com/in/jane-roe-0f6,,Design,{position},05 Mar 2021" for position in
                    ("Engineer \u00bb Platform", "27\u201d display lead", '"Engineer \u00bb Platform"')] + [
                    "Bo,Qhen,https://example.com/in/bo-qhen,,Design,Lead,"]
        lines = self.ok(Project(self, linkedin).run("match", "--company", "Design"))
        self.assertEqual([line.split(" | ")[:4] for line in lines[:-1]], [
            ["contacts", "Design", "2"], ["contact", "Design", "Jane Roe", "Engineer \u00bb Platform"],
            ["contact", "Design", "Bo Qhen", "Lead"]])            # a lone mark: in quotation marks only
        self.assertTrue(lines[-1].startswith(self.UNEVEN.format("2 records have", 5)), lines)   # under LinkedIn's notes
        self.assertEqual(self.match(written, "Design"), [
            "contacts | Design | 3", 'contact | Design | Jo "JJ" Lqe | Lead | Design | connected - | -',
            'contact | Design | Hqll, Pat | Lead, "Design" | Design | connected - | -',
            "contact | Design | Bo O'Brien | Lead \u00abOst\u00bb | Design | connected - | -"])

    def test_every_command_says_how_many_records_were_left_out(self):
        p = Project(self, raw=b"Name,Company,Position\nPat Hqll,Design\nAna Qima,Design,Lead\nBo Qhen\n")
        cards = p.root / "cards.json"
        cards.write_bytes(json.dumps([{"company": "Design"}]).encode("utf-8"))
        for args in (("check",), ("count", "--cards", cards), ("match", "--company", "Design")):
            with self.subTest(command=args[0]):
                lines = self.ok(p.run(*args))
                self.assertTrue(lines[-1].startswith(self.UNEVEN.format("2 records have", 2)), lines[-1])
                self.assertEqual(sum(line.startswith("note:") for line in lines), 1)
        self.assertRegex(self.ok(p.run("check"))[0], r"\(1 person, 1 with a company, saved ")

    def test_another_header_stops_the_reading_until_the_first_one_stands_again(self):
        """A second header without a name column, with a column named twice or in other words: the records
        under it are not read. The first header, written once more, is the same table: the reading goes on.
        A header that is not the first one does not bring it back."""
        nameless = ("Name,Company,Position\nAna Qima,Design,Engineer\nFull Name,Position,Company\nPat Hqll,Design,Fabrikam\n"
                    "Cy Dale,Design,Contoso\nName,Company,Position\nBo Qhen,Design,Lead\n")
        twice = ("Name,Company,Position\nAna Qima,Design,Engineer\nName,Company,Position,Company\n"
                 "Pat Hqll,Fabrikam,Writer,Design\nName,Company,Position\nBo Qhen,Design,Lead\n")
        for text, note in ((nameless, self.STOPPED.format("2 records are", 3)), (twice, self.STOPPED.format("1 record is", 3))):
            with self.subTest(note=note):
                self.assertEqual(self.match(text, "Design", "Fabrikam", "Contoso"), [
                    "contacts | Design | 2", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
                    "contact | Design | Bo Qhen | Lead | Design | connected - | -",
                    "contacts | Fabrikam | 0", "contacts | Contoso | 0", note])
        another = ("Name,Company,Position\nAna Qima,Design,Engineer\nName,Position,Employer\nPat Hqll,Design,Tailspin\n"
                   "Name,Company\nBo Qhen,Design\n")
        self.assertEqual(self.match(another, "Design"), [
            "contacts | Design | 1", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
            self.STOPPED.format("2 records are", "3 (and 1 more such)")])
        counted = "Name,Company\nAda Qima,Design\nName,Position,Company\nPat Hqll,Lead,Design\nName,Job,Firm\nJo Hqll,Lead,Design\n"
        self.assertEqual(self.match(counted, "Design")[-1], self.STOPPED.format("2 records are", "3 (and 1 more such)"))
        two = "Name,Company\nAna Qima,Contoso\nName,Firm\nName,Company\nBo Qhen,Contoso\nWho,Company,x\nCy Dale,Contoso,x\nDi Eze,Contoso,x\n"
        self.assertEqual(self.match(two, "Contoso"), [                       # each such line is counted; the first one is named
            "contacts | Contoso | 2", "contact | Contoso | Ana Qima | - | Contoso | connected - | -",
            "contact | Contoso | Bo Qhen | - | Contoso | connected - | -",
            self.STOPPED.format("2 records are", "3 (and 1 more such)")])

    def test_a_header_with_a_quotation_mark_without_its_pair_stops_the_reading(self):
        """What is left of a header that a broken mark cut in two is a line of labels with one mark: the
        records under it are not read by the header of the file."""
        text = 'Name,Company\nAna Qima,Design\nCompany",Name\nTailspin,Pat Hqll\nName,Company\nBo Qhen,Design\n'
        self.assertEqual(self.match(text, "Design", "Tailspin", "Pat Hqll"), [
            "contacts | Design | 2", "contact | Design | Ana Qima | - | Design | connected - | -",
            "contact | Design | Bo Qhen | - | Design | connected - | -", "contacts | Tailspin | 0", "contacts | Pat Hqll | 0",
            self.STOPPED.format("1 record is", 3)])
        # the second file starts with its own mark, so the quotation mark is no first character and opens nothing: the
        # two halves of the header are two rows, and a record of the first table's width follows
        marked = ('Name,Company,Position\nAna Qima,Design,Lead\n\ufeff"Company\nx",Name\nTailspin,Pat Hqll,Design\n'
                  "Name,Company,Position\nBo Qhen,Design,Lead\n")
        self.assertEqual(self.match(marked, "Design", "Tailspin", "Pat Hqll"), [
            "contacts | Design | 2", "contact | Design | Ana Qima | Lead | Design | connected - | -",
            "contact | Design | Bo Qhen | Lead | Design | connected - | -", "contacts | Tailspin | 0", "contacts | Pat Hqll | 0",
            self.STOPPED.format("1 record is", "3 (and 1 more such)")])     # the other half of that header is no record

    def test_a_first_header_of_several_lines_or_with_a_broken_mark_is_refused(self):
        for raw in (b'Name,"Company\n",Position\nPat Hqll,Design,Lead\n', b'Name,Company,Posi"tion\nPat Hqll,Design,Lead\n'):
            with self.subTest(file=raw):
                line = self.refused(Project(self, raw=raw).run("match", "--company", "Design"), "the header on line 1",
                                    "write it on one line")
                self.assertNotIn("Pat", line)

    def test_a_first_header_with_a_column_named_twice_is_refused(self):
        raw = b"Notes:\n\nName,Company,Position,Company\nPat Hqll,Fabrikam,Writer,Design\n"
        line = self.refused(Project(self, raw=raw).run("match", "--company", "Design"),
                            'the header on line 3 names the column "company" twice', "keep one of them")
        self.assertNotIn("Pat", line)
        for raw, name in ((b"First Name,First Name,Company\nPat,Hqll,Design\n", "first name"),
                          (b"Name,Company,URL,Profile,URL\nPat Hqll,Design,a,b,c\n", "url")):
            self.refused(Project(self, raw=raw).run("check"), f'the header on line 1 names the column "{name}" twice')
        other = b"Name,Company,Phone,Phone\nPat Hqll,Design,1,2\n"            # a column that is not read may come twice
        self.assertEqual(self.ok(Project(self, raw=other).run("match", "--company", "Design"))[0], "contacts | Design | 1")

    def test_the_sign_between_the_cells_is_the_one_of_the_highest_header(self):
        """A copy of the file saved with semicolons or tabs, and a contact whose own cell is "Name,Company,x": read
        with commas, that cell is a header. The header of the file stands above every record, so the sign with
        which a header stands highest is the right one - whatever a person's cell holds. With LinkedIn's address
        that person is a person; without it, their row reads like a header and the people below are not read."""
        people = [("Name,Company,x", "Mqss", "https://www.linkedin.com/in/eve-mqss-0a1", "", "Adatum", "Lead", "06 Mar 2021"),
                  ("Jane", "Roe", "https://www.linkedin.com/in/jane-roe-0b2", "", "Northwind", "Product Designer", "05 Mar 2021"),
                  ("Bo", "Qhen", "https://www.linkedin.com/in/bo-qhen-0c3", "", "Contoso", "Lead, Tailspin, EMEA", "04 Mar 2021"),
                  ("Pat", "Hqll", "https://www.linkedin.com/in/pat-hqll-0d4", "", "Northwind", "Head of Talent", "03 Mar 2021")]
        for sign in (";", "\t"):
            for notes in (["Notes:", "When exporting your connection data, you may notice that some addresses are missing.", ""], []):
                with self.subTest(sign=sign, notes=bool(notes)):
                    text = "\n".join(notes + [HEADER.replace(",", sign)] + [sign.join(person) for person in people]) + "\n"
                    lines = self.match(text, "Northwind", "Tailspin", "Contoso")
                    self.assertEqual([line.split(" | ")[:4] for line in lines], [
                        ["contacts", "Northwind", "2"], ["contact", "Northwind", "Pat Hqll", "Head of Talent"],
                        ["contact", "Northwind", "Jane Roe", "Product Designer"], ["contacts", "Tailspin", "0"],
                        ["contacts", "Contoso", "1"], ["contact", "Contoso", "Bo Qhen", "Lead, Tailspin, EMEA"]])
                    other = text.replace("https://www.linkedin.com/in/eve-mqss-0a1", "https://example.com/in/eve-mqss")
                    self.assertEqual(self.match(other, "Northwind"), [
                        "contacts | Northwind | 0", self.STOPPED.format("3 records are", 2 + len(notes))])
        other = self.match("Name;Company;Position\nAna Qima;Contoso;Designer\nPat Hqll;Contoso;Lead\n" + HEADER + "\n"
                           "Bo,Qhen,https://example.com/in/bo-qhen,,Contoso,Lead,13 Jan 2024\n", "Contoso")
        self.assertEqual(other, ["contacts | Contoso | 2", "contact | Contoso | Ana Qima | Designer | Contoso | connected - | -",
                                 "contact | Contoso | Pat Hqll | Lead | Contoso | connected - | -",      # the list on top is the table
                                 self.STOPPED.format("1 record is", 4)])
        # The header with semicolons stands highest, its two labels padded with spaces: a header too. The line under it
        # is a header with commas, but a row of the table with semicolons: it stops the reading (found in a third review).
        padded = ("Notes:\nName" + " " * 61 + ";Company" + " " * 61 + ";Info\nName,Company,x;Adatum;Lead\n"
                  "Roe,Design,Engineer;Contoso;Lead\n")
        self.assertEqual(self.match(padded, "Design"), ["contacts | Design | 0", self.STOPPED.format("1 record is", 3)])

    def test_a_header_has_one_reading(self):
        """A column of the user's own can be called "Position, current" in quotation marks - in a file with commas
        or with semicolons, under a title or under LinkedIn's paragraph. Without the marks that label holds a sign
        of another kind outside quotation marks; and a header that is a header with two signs ("Name;Company;
        Fields,Name,Company": a list with semicolons whose last label holds commas) has two readings. Such a file
        is refused with the line named, and nobody is printed - the same for a quotation mark inside a label
        (found in a third review)."""
        for text in ('Name,Company,"Position, current"\nAda Qima,Design,"Engineer, senior"\n',
                     'Name;Company;"Position, current"\nAda Qima;Design;Engineer, senior\n',
                     'My contacts\nName;Company;"Position, current"\nAda Qima;Design;Engineer\n',
                     '"Name","Company","Position; current"\n"Ada Qima","Design","Engineer; senior"\n'):
            with self.subTest(text=text):
                self.assertEqual(self.match(text, "Design"), ["contacts | Design | 1",
                                                              "contact | Design | Ada Qima | - | Design | connected - | -"])
        for raw in (b'Name,"Company"\r\nAda Qima,Design\r\n',                     # a line end after the last mark
                    ("Name;Company;" + ";".join(["x" * 61400] * 3) + "\nAda Qima;Design;a;b;c\n").encode("utf-8")):   # too long
            with self.subTest(raw=raw[:30]):                                        # for csv with another sign
                self.assertEqual(self.ok(Project(self, raw=raw).run("match", "--company", "Design"))[0], "contacts | Design | 1")
        linked = ('Notes:\n"When exporting your connection data, you may notice that some addresses are missing."\n\n'
                  'First Name;Last Name;URL;Email Address;Company;"Position, current";Connected On\n'
                  "Ana;Qima;https://example.com/in/ana-qima;;Design;Engineer, senior;05 Mar 2021\n")
        self.assertEqual(self.match(linked, "Design")[0], "contacts | Design | 1")      # a comma in quotation marks above
        self.assertEqual(self.match(linked.replace('"When', "When").replace('missing."', "missing."), "Design")[0],
                         "contacts | Design | 1")                 # and without them, in LinkedIn's paragraph at the top
        refused = {"Name;Company;Position, current\nAda Qima;Design;Engineer, senior\n":
                       "the header on line 1 holds a comma outside quotation marks, and its cells stand between semicolons",
                   "Name,Company,Position; current\nAda Qima,Design,Engineer; senior\n":
                       "the header on line 1 holds a semicolon outside quotation marks, and its cells stand between commas",
                   "My contacts\nName;Company;Position, current\nAda Qima;Design;Lead\n": "the header on line 2 holds a comma",
                   "Name\tCompany\tPosition, current\nAda Qima\tDesign\tLead\n": "the header on line 1 holds a comma",
                   "Name;Company;Fields,Name,Company\nAna Qima;Tailspin;Lead,Pat Hqll,Design\n":
                       "the header on line 1 reads as a header both with commas and with semicolons between its cells - "
                       "take a comma or a semicolon out of the column names that hold one",
                   'Name,Company,"x;Name;Company;y"\nAna Qima,Tailspin,"Lead;Pat Hqll;Design;y"\n':
                       "reads as a header both with commas and with semicolons",
                   'Name,Company,Posi"ti"on\nAda Qima,Design,Lead\n': "the header on line 1 has a quotation mark inside a column name",
                   'Name,Company, "Position"\nAda Qima,Design,Lead\n': "has a quotation mark inside a column name",
                   'Name; "Company"; Position\nAda Qima; Design; Lead\n': "the header on line 1 has a quotation mark inside a column name",
                   'Name;Company;"a,Name,Company,";' + ";".join(["x" * 61400] * 3) + "\nAda Qima;Design;b;c;d;e\n":
                       "reads as a header both with",       # with commas the line is too long for csv: cut plainly
                   'Name,"Company"x,Position\nAda Qima,Design,Lead\n': self.NO_HEADER}    # no sign reads it as a header
        for text, words in refused.items():
            with self.subTest(text=text[:40]):
                line = self.refused(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Design"), words)
                for word in ("Ada", "Ana", "Pat"):
                    self.assertNotIn(word, line)

    def test_a_persons_cell_is_no_header_of_a_file_whose_own_header_is_not_known(self):
        """A file whose header is in other words - another language, for example - with a contact whose own cell
        holds the column names with another sign between them, or a line of them inside a cell of several lines.
        Cut at that sign, the contact's text would be the only header of the file, and the people below would be
        read by it: "Roe" at the company "Jane". A header stands under no line with another sign outside quotation
        marks (but LinkedIn's own "Notes:" paragraph at the top), and holds no such sign itself."""
        crafted = 'Kontakt;Firma;Funktion\nAna Qima;Design;Lead\nPat Hqll;Adatum;"x\nName,Company,y\nz"\nRoe, Jane, Dr.;Northwind;Lead\n'
        files = {"semicolons": "Kontakt;Firma;Funktion\nAna Qima;Design;Lead\nName,Company,x;Adatum;Lead\nRoe, Jane, Dr.;Northwind;Lead\n",
                 "notes on top": "Notes:\nsaved by hand\n\nKontakt;Firma;Funktion\nAna Qima;Design;Lead\nName,Company,x;Adatum;Lead\n"
                                 "Roe, Jane, Dr.;Northwind;Lead\n",
                 "one known word": "Name;Firma;Funktion\nAna Qima;Design;Lead\nName,Company,x;Adatum;Lead\nRoe, Jane, Dr.;Northwind;Lead\n",
                 "tabs": "Kontakt\tFirma\tFunktion\nAna Qima\tDesign\tLead\nName,Company,x\tAdatum\tLead\nRoe, Jane, Dr.\tNorthwind\tLead\n",
                 "commas": "Vorname,Nachname,Firma,Funktion\nAna,Qima,Design,Lead\nPat,Hqll,x;Name;Company;y,Lead\n"
                           "Bo,Qhen,a;Jane Roe;Northwind;b,Lead\n",
                 "a whole line": "Kontakt;Firma;Funktion\nAna Qima;Design;Lead\nName,Company,x\nRoe, Jane, Dr.;Northwind;Lead\n",
                 "a line in a cell": crafted, "the same under notes": 'Notes:\n"saved by hand, in May"\n\n' + crafted,
                 "the same with tabs": crafted.replace(";", "\t"),
                 "a line of semicolons in a cell": 'Vorname,Nachname,Firma,Funktion\nAna,Qima,Design,Lead\nPat,Hqll,Adatum,"x\n'
                                                   'q;Name;Company;y\nz"\nBo,Qhen,Northwind,a;Jane Roe;Northwind;b\n',
                 "a title in quotation marks": '"Kontakt;Firma;Funktion"\nName,Company,x;Adatum;Lead\nRoe, Jane, Dr.;Northwind;Lead\n',
                 "notes and no blank line": 'Notes:\n"When exporting your data, some addresses are missing."\nKontakt;Firma;Funktion\n'
                                            "Ana Qima;Design;Lead\nName,Company,x\nRoe, Jane, Dr.;Northwind;Lead\n",
                 "notes, no blank line, a cell": 'Notes:\n"When exporting your data, some addresses are missing."\nKontakt;Firma;Funktion\n'
                                                 "Ana Qima;Design;Lead\nName,Company,x;Adatum;Lead\nRoe, Jane, Dr.;Northwind;Lead\n",
                 "notes, no blank line, tabs": 'Notes:\n"When exporting your data, some addresses are missing."\n' + crafted.replace(";", "\t"),
                 "notes and no paragraph": "Notes:\nKontakt;Firma;Funktion\nName,Company,x;Adatum;Lead\nRoe, Jane, Dr.;Northwind;Lead\n"}
        for name, text in files.items():
            with self.subTest(file=name):
                line = self.refused(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Jane", "--company", "Northwind"))
                for word in ("Roe", "Jane", "Qhen"):
                    self.assertNotIn(word, line)

    def test_a_word_in_straight_marks_after_a_label_and_an_apostrophe_in_a_cell(self):
        """A word in straight quotation marks after a label leaves it a label: such a second header stops the
        reading (found in a fourth review). An apostrophe of type is no bracket: a person's cell with one
        ("Company’s first designer", "Employer’s Edge") is no column name and stops nothing."""
        straight = 'Name,Company,Position\nName "first",Position "current",Company "current"\nPat Hqll,Design,Tailspin\n'
        lines = self.match(straight, "Design")
        self.assertEqual(lines[:2], ["contacts | Design | 0", self.STOPPED.format("1 record is", 2)])
        for row in ("Ana Qima,Contoso,Company\u2019s first designer", "Ana Qima,Employer\u2019s Edge,Lead"):
            with self.subTest(row=row):
                self.assertEqual(self.match("Name,Company,Position\n" + row + "\nPat Hqll,Design,Lead\n", "Design"), [
                    "contacts | Design | 1", "contact | Design | Pat Hqll | Lead | Design | connected - | -"])
        wide = "Name,Company,Position\nAna Qima,Design,\uff02Lead\uff02 Designer\nBo Qhen,Design,Lead\n"   # a pair of \uff02
        self.assertEqual(self.match(wide, "Design")[0], "contacts | Design | 2")

    def test_a_row_of_a_profile_with_a_lone_mark_of_type_stops_nothing(self):
        """A row with a LinkedIn profile address is a person also when a mark of type in it has no pair: it is not
        read (its cells may be cut), but it does not stop the reading for the people below it, even when its own
        cells hold column names (found in a fourth review)."""
        rows = ["Name,Company,https://www.linkedin.com/in/jo-lqe-0a1,,Company,Position \u00bb,05 Mar 2021",
                "Pat,Hqll,https://www.linkedin.com/in/pat-hqll-0b2,,Design,Lead,06 Mar 2021"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Design"))
        self.assertEqual([line.split(" | ")[:3] for line in lines[:-1]], [["contacts", "Design", "1"], ["contact", "Design", "Pat Hqll"]])
        self.assertTrue(lines[-1].startswith(self.UNEVEN.format("1 record has", 5)), lines)    # under LinkedIn's notes
        straight = ['Name,Company,https://www.linkedin.com/in/jo-lqe-0a1,,Company,Posi"tion,05 Mar 2021', rows[1]]
        self.assertEqual(self.ok(Project(self, straight).run("match", "--company", "Design")),   # a straight mark: a header
                         ["contacts | Design | 0", self.STOPPED.format("1 record is", 5)])

    def test_a_header_with_its_labels_in_brackets_of_any_kind(self):
        """A second header whose labels have a word in brackets after them - full-width ones, those of other
        scripts, brackets in brackets, one never closed - is a header: it stops the reading, and the person below
        it is not read by the columns of the first one (found in a fourth review: the full-width brackets were
        folded only after the words in them were looked for)."""
        for start, end in (("(", ")"), ("\uff08", "\uff09"), ("\uff3b", "\uff3d"), ("\u3010", "\u3011"), ("\u300c", "\u300d"),
                           ("{", "}"), ("((", "))"), ("(", ""), ("\u00ab", "\u00bb"), ("\ufd3e", "\ufd3f"), ("<", ">"),
                           ("\u2e55", "\u2e56"), ("\u2e02", "\u2e03")):
            labels = ",".join(f"{word}{start}{kind}{end}" for word, kind in
                              (("Name", "first"), ("Position", "current"), ("Company", "current")))
            with self.subTest(brackets=start + end):
                self.assertEqual(self.match("Name,Company,Position\n" + labels + "\nPat Hqll,Design,Tailspin\n", "Design"),
                                 ["contacts | Design | 0", self.STOPPED.format("1 record is", 2)])
        for start, end in (("{", "}"), ("\u201e", "\u201c"), ("\uff08", "\uff09"), ("\u3010", "\u3011"), ("(", ""), ("[", "]"),
                           ("(x) \u00ab", "\u00bb"), ("(x) <", ">"), ("(x) {", "}"), ("(x) [", "]"),
                           ("", " (x \u00bb y)"), ("", " (person\u2019s)"),     # another mark inside
                           ("", " (x > y)"), ("", " [x ) y]")):
            labels = ",".join(f"{start}{word}{end} ({kind})" for word, kind in
                              (("Name", "first"), ("Position", "current"), ("Company", "current")))
            with self.subTest(wrapped=start + end):                # a label in brackets of its own
                self.assertEqual(self.match("Name,Company,Position\n" + labels + "\nPat Hqll,Design,Tailspin\n", "Design"),
                                 ["contacts | Design | 0", self.STOPPED.format("1 record is", 2)])

    def test_a_header_with_qualifiers_of_two_kinds_a_long_one_or_a_trade_mark(self):
        """A second header whose labels have a word in brackets and one in straight marks, stand in straight marks
        themselves beside such a word, have a long explanation, or the sign of a trade mark is a header too: it
        stops the reading, with any sign between the cells (found in a fifth review; a label in straight marks
        beside a word in them goes further than its patch). The same forms in a person's cell stop nothing."""
        for form in ('{} (current) "en"', '{} "en" (current)', '{} [current] "en"', '"{}" "en"', '"{} (current)" "en"',
                     "{} (the value on the day the list was made, for each person in it)", "{}\u2122", "{}\u2120"):
            for sep in (",", ";", "\t"):
                second = io.StringIO()
                csv.writer(second, delimiter=sep, lineterminator="\n").writerow([form.format(w) for w in ("Name", "Position", "Company")])
                text = (sep.join(("Name", "Company", "Position")) + "\n" + sep.join(("Jo Lqe", "Northwind", "Lead")) + "\n"
                        + second.getvalue() + sep.join(("Pat Hqll", "Design", "Tailspin")) + "\n")
                with self.subTest(form=form, sep=sep):
                    self.assertEqual(self.match(text, "Design"), ["contacts | Design | 0", self.STOPPED.format("1 record is", 3)])
            person = io.StringIO()
            csv.writer(person, lineterminator="\n").writerow(["Pat Hqll", "Design", form.format("Engineer")])
            with self.subTest(person=form):
                self.assertEqual(self.match("Name,Company,Position\n" + person.getvalue() + "Bo Qhen,Design,Lead\n",
                                            "Design")[0], "contacts | Design | 2")

    def test_a_second_header_of_column_names_joined_into_one_label(self):
        """Column names joined by / & + , "and" or "or" are a label, also in brackets or quotation marks: a second
        list under "Name/Surname,Position/Title,Company/Employer" stops the reading, so its job titles are no
        companies (found in two independent reviews of the 2.18 preview). A cell that only uses such a sign is a
        cell ("last company")."""
        rows = (("Name/Surname", "Position/Title", "Company/Employer"),
                ("Name and surname", "Position or title", "Company or employer"),
                ("Name & Surname", "Position + Title", "Company / Employer"),
                ("[Name/Surname]", "[Position/Title]", "[Company/Employer]"),
                ("«Name, Surname»", "«Position, Title»", "«Employer name, Company»"),
                ("[Name] and [Surname]", "[Position] or [Title]", "[Company] and [Employer]"),
                ("Name/E-mail", "Position/Phone", "Company/URL"),        # with the name of another column in the label
                ("Name / E-mail", "Role & Phone", "Employer, LinkedIn"),
                ("E-mail or name", "Phone or title", "Notes + company"))
        for cells in rows:
            header = io.StringIO()
            csv.writer(header, lineterminator="\n").writerow(cells)
            with self.subTest(header=cells):
                text = "Name,Company,Position\nJo Lqe,Northwind,Manager\n" + header.getvalue() + "Pat Hqll,Design,Tailspin\n"
                self.assertEqual(self.match(text, "Design"), ["contacts | Design | 0", self.STOPPED.format("1 record is", 3)])
        like_a_header = load(CONTACTS).like_a_header       # the rule itself in more forms; the command line is run above
        for form in ("({})", '"{}"', "（{}）", "【{}】", "[{}] (en)", "(en) «{}»", "[{} (en)]", '"{}" "en"', "{} /",
                     "/ {} /", "[{}]" + " " * 66):
            with self.subTest(form=form):
                for cells in rows:
                    self.assertTrue(like_a_header([form.format(cell) for cell in cells]), cells)
                self.assertFalse(like_a_header([form.format(cell) for cell in ("Jo/Lqe", "Lead / Design", "last company")]))
        other = "Name,Company,Position\nJo Lqe,Northwind,Lead\nKontakt,Employer name,Funktion\nPat Hqll,Design,Tailspin\n"
        self.assertEqual(self.match(other, "Design"), ["contacts | Design | 0", self.STOPPED.format("1 record is", 3)])
        ordinary = "Name,Company,Position\nJo Lqe,Design,Lead\nAna Qima,last company,Designer\nBo Qhen,Design,Lead / Design\n"
        self.assertEqual(self.match(ordinary, "Design")[0], "contacts | Design | 2")
        long = "Company / Employer / Organisation / Organization / Company name"    # over 60 characters: the quick reading
        self.assertEqual(self.match(f"Name,Company,Position\nJo Lqe,Design,Lead\nPat Hqll,{long},Lead\nBo Qhen,Design,Lead\n",
                                    "Design")[0], "contacts | Design | 1")

    def test_the_profile_column_prints_only_a_link(self):
        """What a list keeps in its "LinkedIn", "Profile" or "URL" column is printed only when it is a link: a
        remark or a telephone number there is the user's own and stays out of the output (the independent
        review of the 2.18 preview)."""
        text = ("Name,Company,Position,LinkedIn\nAna Roe,Design,Lead,yes - do not mention her divorce\n"
                "Bo Qhen,Design,Lead,+1 202 555 0188\nCy Qiaz,Design,Lead,https://www.linkedin.com/in/cy-qiaz-0e7\n"
                "Do Ek,Design,Lead,linkedin.com/in/do-ek-0e8\n")
        self.assertEqual([line.rsplit(" | ", 1)[1] for line in self.match(text, "Design")[1:]],
                         ["-", "-", "https://www.linkedin.com/in/cy-qiaz-0e7", "linkedin.com/in/do-ek-0e8"])

    def test_a_link_that_is_a_telephone_number_is_not_printed(self):
        """A link of a messenger holds the number that a plain cell with a number may not show: "-", like the number. So
        does any link with a "+" and digits, or with a piece of seven digits and no letter. A profile whose name ends
        in digits, or whose number is longer than a telephone number, stays."""
        calls = ["https://wa.me/14255550100", "wa.me/14255550100", "https://api.whatsapp.com/send?phone=14255550100",
                 "https://web.whatsapp.com/send?phone=%2B14255550100", "tel:+14255550100", "sms:+14255550100",
                 "viber://chat?number=%2B14255550100", "https://viber.click/14255550100", "https://t.me/+14255550100",
                 "t.me/%2B1-425-555-0100", "https://t.me/14255550100", "https://signal.me/#p/+14255550100",
                 "https://example.com/call/1-425-555-0100", "https://wa.me/message/ABCDEFGH",
                 "HTTPS://WA.ME/14255550100", "https://example.com/?tel=0044-20-7946-0958"]
        links = ["https://www.linkedin.com/in/ana-qetrova-12345678", "linkedin.com/in/bo-qhen",
                 "https://www.facebook.com/profile.php?id=61550000000001", "https://t.me/+AbCdEf123",
                 "https://notwa.me/di", "https://t.me/cy_qkafor"]
        text = "Name,Company,Position,Profile\n" + "".join(f"P{n} Roe,Fabrikam,Barista,{x}\n"
                                                           for n, x in enumerate(calls + links))
        lines = self.ok(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Fabrikam", "--limit", "50"))
        for line, link, shown in zip(lines[1:], calls + links, ["-"] * len(calls) + links):
            with self.subTest(link=link):
                self.assertEqual(line.rsplit(" | ", 1)[1], shown)
        self.assertEqual(len(lines), len(calls + links) + 1)

    def test_a_column_that_may_hold_the_employer_of_today_is_named(self):
        """"New job", "Now at", "LinkedIn company": the script goes by "Company" and does not read such a column. When
        it holds where people work now, the answer is an old one, so a note names the column by the file's own label -
        in every command - and says what to do. The other columns of an export say nothing."""
        def told(*columns):
            text = io.StringIO()
            csv.writer(text, lineterminator="\n").writerows([
                ["Name", "Company", "Position", *columns],
                ["Ana Qetrova", "Fabrikam", "Architect", *["Tailspin Toys"] * len(columns)]])
            return Project(self, raw=text.getvalue().encode("utf-8"))

        one = ('note: the script does not read the column "{}": if it holds where people work today, name it "Company" '
               'and the other one "Former employer"')
        for label in ("New job", "Now at", "Current workplace", "LinkedIn company", "Current position (company)",
                      "Full company name", "Works now at", "Workplace", "NewJob", "new_job", "Position - company",
                      "Current company this year", "Companies", "Place of work", "New j\u043eb"):
            with self.subTest(label=label):
                self.assertEqual(self.ok(told(label).run("match", "--company", "Fabrikam"))[1:], [
                    "contact | Fabrikam | Ana Qetrova | Architect | Fabrikam | connected - | -", one.format(label)])
        for label in ("New job (Pat Example +1 202 555 0142)", "Now at Woodgrove Bank \u2014 Jane Roe", "Jane's new job",
                      "New job 2 (jane.roe@example.com)", "New job 202 555 0142"):      # somebody's name or number: no label
            with self.subTest(label=label):
                p = told("New job", label)
                line = ('note: the script does not read the columns "New job" and number 5: if one of them holds where people '
                        'work today, name it "Company" and the other one "Former employer"')
                self.assertEqual(self.ok(p.run("match", "--company", "Adatum")), ["contacts | Adatum | 0", line])
        p = told("New job", "Now at")
        both = ('note: the script does not read the columns "New job" and "Now at": if one of them holds where people '
                'work today, name it "Company" and the other one "Former employer"')
        for args in (("check",), ("match", "--company", "Fabrikam"), ("count", "--cards", "-")):
            with self.subTest(command=args[0]):
                self.assertEqual(self.ok(p.run(*args, stdin='[{"company": "Fabrikam"}]'))[-1], both)
        for label in ("Former employer", "Previous workplace", "Old job", "Company website", "Work phone",
                      "Job description", "Role at current company", "Phone: company", "Current city", "Open to work",
                      "Met at", "Birthday"):
            with self.subTest(label=label):
                self.assertEqual(len(self.ok(told(label).run("match", "--company", "Fabrikam"))), 2)
        exports = {
            "LinkedIn": HEADER,
            "Google": "Name Prefix,First Name,Middle Name,Last Name,Phonetic First Name,Name Suffix,Nickname,File As,"
                      "Company,Organization Title,Organization Department,Birthday,Notes,Photo,Labels,E-mail 1 - Label,"
                      "E-mail 1 - Value,Phone 1 - Label,Phone 1 - Value,Address 1 - Label,Address 1 - Street,"
                      "Address 1 - PO Box,Address 1 - Region,Relation 1 - Label,Website 1 - Value,Event 1 - Label,"
                      "Custom Field 1 - Label",
            "a mail program": "Title,First Name,Middle Name,Last Name,Company,Department,Job Title,Business Street,"
                              "Business City,Business Phone,Company Main Phone,Company Yomi,Office Location,"
                              "Manager's Name,Work Fax,Work Address,Organizational ID Number,Profession,Referred By,"
                              "Spouse,Web Page"}
        for name, header in exports.items():
            with self.subTest(export=name):
                row = ["x"] * len(header.split(","))
                row[header.split(",").index("Company")] = "Fabrikam"
                row = ["" if label.startswith("Connected") else cell for label, cell in zip(header.split(","), row)]
                lines = self.match(header + "\n" + ",".join(row) + "\n", "Fabrikam")
                self.assertEqual((lines[0], len(lines)), ("contacts | Fabrikam | 1", 2))

    def test_every_second_column_for_the_company_is_named_in_one_refusal(self):
        """An old export of an address book has seven columns "Organization 1 - ...": one refusal names them all, so
        that the user repairs the header once - also when their names are longer than a line."""
        others = [f"Organization 1 - {kind}" for kind in ("Type", "Yomi Name", "Title", "Department", "Symbol",
                                                          "Location", "Job Description")]
        raw = ("Name,Company," + ",".join(others) + "\nAna Qetrova,Fabrikam,,,,,,,\n").encode("utf-8")
        line = self.refused(Project(self, raw=raw).run("match", "--company", "Fabrikam"),
                            'the header on line 1 has 8 columns for the company, "Company", ',
                            *(f'"{x}"' for x in others), 'and only one can be the employer of today: name that one '
                            '"Company", and each other one by what it holds ("Former employer", "Company website"), '
                            "or delete it, and run again")
        self.assertNotIn("Ana", line)
        many = ",".join(f"Employer {n}" for n in range(31))
        self.refused(Project(self, raw=f"Name,Company,{many}\n".encode("utf-8")).run("check"),
                     '"Employer 19" and 11 more, and only')

    def test_a_glued_name_or_a_look_alike_letter_hides_no_second_column(self):
        """"Current: CompanyName" names the employer of today like "Current: Company name", and a Cyrillic letter that
        looks like a Latin one is read as that letter - in a label only: a name in Cyrillic letters is printed as the
        file writes it. A header whose only "Company" or name column has such a letter was never read; the message now
        says why."""
        for second in ("Current: CompanyName", "Now - EmployerName", "Present: OrganisationName",
                       "Today \u2013 OrganizationName", "Current \u0441ompany", "\u0421urrent company", "\u0421ompany",
                       "Employ\u0435r", "CURRENT \u0421\u041e\u041cPANY", "\u0420osition (current company)"):
            with self.subTest(second=second):
                raw = f"Name,Company,{second},Position\nAna Qetrova,Fabrikam,Tailspin Toys,Architect\n".encode("utf-8")
                line = self.refused(Project(self, raw=raw).run("match", "--company", "Fabrikam"), "header on line 1")
                self.assertTrue(f'two columns for the company, "Company" and "{second}"' in line
                                or 'names the column "company" twice' in line, line)
        for header, label in (("N\u0430me,Company", "N\u0430me"), ("Name,C\u043empany", "C\u043empany"),
                              ("First N\u0430me,Last Name,Company", "First N\u0430me")):
            with self.subTest(header=header):
                raw = (header + "\n" + ",".join(["Fabrikam"] * len(header.split(","))) + "\n").encode("utf-8")
                self.refused(Project(self, raw=raw).run("check"), "Latin letters",
                             f'has a letter of another alphabet in "{label}"')
        firm = "\u0421\u043e\u043c\u0435"                                             # all in Cyrillic, both
        person = "\u0412\u043a\u043e\u043d\u0430 \u041c\u043e\u0440\u043e\u043a\u0432\u0430\u0440"
        text = (f"Name,Company,P\u043esition\n{person},{firm},Barista\nN\u0430me,Position,\u0421ompany\n"
                f"Pat Hqll,{firm},Litware\n")
        self.assertEqual(self.match(text, firm, "Come"), [
            f"contacts | {firm} | 1", f"contact | {firm} | {person} | Barista | {firm} | connected - | -",
            "contacts | Come | 0", self.STOPPED.format("1 record is", 3)])

    def test_a_second_column_for_the_company_is_refused(self):
        """A header with a second column that can hold the company - "Current company", "Employer", "Company
        (current)", "Company name" - has two readings: which one is the employer of today? It is refused, as a
        header with "First Name" and "Name", also when the label says more: where it is from, or since when
        ("Current company (LinkedIn)", "Current company - LinkedIn", "Company as of 2026"). A column for a company
        of the past, or with a thing of a company or a job, is the user's own (three reviews of the 2.18 preview)."""
        def table(label):
            text = io.StringIO()
            csv.writer(text, lineterminator="\n").writerows([["Name", "Company", label, "Position"],
                                                              ["Ann Roe", "Fabrikam", "Tailspin", "Designer"]])
            return text.getvalue()

        for second in ("Current company", "Employer", "Company (current)", "Organization Name", "Current company (LinkedIn)",
                       "Current company - LinkedIn", "Company as of 2026"):
            for args, cards in ((("check",), None), (("match", "--company", "Fabrikam"), None),
                                (("count", "--cards", "-"), '[{"company": "Fabrikam"}]')):
                with self.subTest(second=second, command=args[0]):
                    line = self.refused(Project(self, raw=table(second).encode("utf-8")).run(*args, stdin=cards),
                                        f'has two columns for the company, "Company" and "{second}"',
                                        'and only one can be the employer of today: name that one "Company"',
                                        'the other by what it holds ("Former employer", "Company website"), or delete it, '
                                        'and run again')
                    self.assertNotIn("Ann", line)
        header = load(CONTACTS).header_of                  # the rule itself, in many words; the command line is run above
        for second in (
                "Current company (LinkedIn)", "Current employer [verified]", 'Current organisation "en"', "«Current company» [EN]",
                "(LinkedIn) Current company", "[Current company] LinkedIn", "Current (company)", "Company (now) LinkedIn",
                "(EN) [Company as of 2026]", '"en" "Company"', "[Company] or [Employer]", "CurrentCompany", "CURRENTCOMPANY",
                "current_company_name", "company_as_of_2026", "Current company - LinkedIn", "Current company \u2013 LinkedIn",
                "Current company, LinkedIn", "Current company: LinkedIn", "Current company as of 2026", "Current company since May",
                "Current company per their website", "LinkedIn cur\u200brent company", "Most recent company", "Newest employer",
                "Company now - LinkedIn", "Company at present", "The company of today", "Company for current role",
                "Current job (company)", "Current job company", "Current company & title", "Position / current company",
                "Last company (current)", "Previous company - current company", "Previous/current company",
                "Current or last company", "Current companies", "Company (as of 2026)", "Company as of 2026",
                "Company per LinkedIn", "Employer name according to LinkedIn", "Company - LinkedIn", "Employer: LinkedIn",
                "Company\uff1aLinkedIn", "Company; LinkedIn", "Company \u2013 Dec 2026", "Company 2", "Company name",
                "Current company\u2122 (LinkedIn)", "[Company] name", '"Company" name', "Com- pany",
                "Name of the company", "Company\u2019s name", "The company", "Company / Organization Name", "Company & position",
                "Company, updated", "Company (former)", "Company (website)", "Company - website"):
            for row in (["Name", "Company", second], [second, "Name", "Company"]):
                with self.subTest(row=row):
                    self.assertIn("two columns for the company", header(row)[1])
        for second in (
                "Former employer", "Former employer (LinkedIn)", "Former employer - LinkedIn", "Last company", "Ex-company",
                "Past companies", "Companies (past)", "Company website", "Company website (as of 2026)", "Company (HQ) address",
                "Employer (HR) phone", "Company\u2019s website", "Company e-mail (new)", "Company LinkedIn URL", "Company size",
                "Company name for emails", "Employer phone", "Current company website", "Current company website [verified]",
                "Current company LinkedIn URL", "Website of the current company", "Years at current company",
                "Role at current company", "Current role at company", "Position (current company)", "Phone: company",
                "Website - current company", "Company website / current status", "Current position", "Latest contact", "Now",
                "New job", "Parent company", "Role at the company", "Company where we met", "Department", "Notes", "2026", "",
                "\u2014"):
            for row in (["Name", "Company", second], [second, "Name", "Company"]):
                with self.subTest(row=row):
                    self.assertEqual(header(row)[1], "")
        for second in ("Former employer", "Company website", "Current company website"):
            with self.subTest(second=second):
                self.assertEqual(self.match(table(second), "Fabrikam")[0], "contacts | Fabrikam | 1")

    def test_a_title_above_the_header(self):
        """A title line above the header is read past - also in quotation marks with another sign inside. A title
        with another sign outside quotation marks may be a table, and the file is refused with the line named; so
        is a line too long to read above a header, and a note of two cells."""
        self.assertEqual(self.match('"My contacts; December"\nName,Company\nAna Qima,Contoso\n', "Contoso")[0],
                         "contacts | Contoso | 1")
        self.assertEqual(self.match("My contacts\nName,Company\nAna Qima,Contoso\n", "Contoso")[0], "contacts | Contoso | 1")
        self.assertEqual(self.match('"My contacts\nexported in May; v2"\nName,Company\nAna Qima,Contoso\n', "Contoso")[0],
                         "contacts | Contoso | 1")             # a title of two lines: its sign stands inside its marks
        refused = {"\u24b6\u24b7;\u24b8\u24b9\nName,Company\nAna Qima,Contoso\n":                 # circled letters are letters
                       "the header on line 2 stands under line 1, which holds a semicolon outside quotation marks",
                   "My contacts, December\nName;Company;Position\nAna Qima;Contoso;Lead\n":
                       "the header on line 2 stands under line 1, which holds a comma outside quotation marks",
                   "My contacts; December\nName,Company\nAna Qima,Contoso\n":
                       "the header on line 2 stands under line 1, which holds a semicolon outside quotation marks",
                   "Notes:\nsaved by hand, in May\n\nName,Company\nAna Qima,Contoso\n":
                       "the header on line 4 stands under line 2, which has 2 cells with commas between them",
                   "Notes:\nWhen saved by hand, in May\n\nName,Company\nAna Qima,Contoso\n":       # not LinkedIn's paragraph
                       "the header on line 4 stands under line 2, which has 2 cells with commas between them",
                   'Notes:\n"When exporting your data, some addresses are missing."\n\n' + ";".join(["x" * 1000] * 137)
                   + "\nName;Company;Position\nAna Qima;Contoso;Lead\n": "the header on line 5 stands under line 4, which has "
                                                                         "137 cells with semicolons between them"}
        for text, words in refused.items():
            with self.subTest(text=text[:40]):
                line = self.refused(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Contoso"), words)
                self.assertNotIn("Ana", line)
        long = "Notes:\n" + "x" * 131000 + ";" * 100 + "\nName;Company\nAna Qima;Contoso\n"   # too long for csv with commas
        self.refused(Project(self, raw=long.encode("utf-8")).run("match", "--company", "Contoso"),
                     "the header on line 3 stands under line 2, which is too long to read")

    def test_linkedins_paragraph_is_one_line_or_one_cell_in_quotation_marks(self):
        """LinkedIn's paragraph under "Notes:" is passed over as one line - or, when a quotation mark is its first
        character, as one cell up to the mark that closes it, which every sign reads alike. A quotation mark
        further on in the line opens nothing: the lines under it are no part of the paragraph, and a table among
        them is a table above the header (found in a third review)."""
        crafted = {"semicolons": 'Notes:\nWhen exporting your connection data,"\nKontakt;Firma;Funktion\nPosition;Name;Company\n'
                                 "Pat Hqll;Tailspin;Design\nJo Lqe;Contoso;Lead\n",
                   "tabs": 'Notes:\nWhen exporting your connection data,"see below\nKontakt\tFirma\tFunktion\nAna Qima\tAdatum\tLead\n'
                           'Position\tName\tCompany\nPat Hqll\tTailspin\tDesign\nend of note"\nBo Qhen\tFabrikam\tDesign\n'}
        for name, text in crafted.items():
            with self.subTest(file=name):
                line = self.refused(Project(self, raw=text.encode("utf-8")).run("match", "--company", "Design"), "stands under line 3")
                for word in ("Pat", "Bo", "Ana"):
                    self.assertNotIn(word, line)
        running = ('Notes:\nWhen exporting your connection data,"see\nAna Qima,Design\nend"\nName,Company\nPat Hqll,Design\n')
        self.refused(Project(self, raw=running.encode("utf-8")).run("match", "--company", "Design"),     # Ana is no note
                     "the header on line 5 stands under line 2")
        quoted = ('Notes:\n"When exporting your connection data, you may notice\nthat some addresses are missing; see the help."\n\n'
                  "Name;Company\nPat Hqll;Design\n")
        self.assertEqual(self.match(quoted, "Design")[0], "contacts | Design | 1")     # a cell of two lines, in its marks
        wide = ("\uff2e\uff4f\uff54\uff45\uff53:\nWhen exporting your connection data, you may notice that some addresses "
                "are missing.\n\nName,Company\nPat Hqll,Design\n")
        self.assertEqual(self.match(wide, "Design")[0], "contacts | Design | 1")       # "Notes:" in wide letters is "Notes:"

    def test_a_line_that_one_sign_cannot_read_is_reported_and_no_other_sign_is_tried(self):
        """A cell longer than the csv module takes, with lines of its own that read as a header and a person
        when they are cut at semicolons. The file is refused with that line - and not read with the next sign."""
        cell = "Name;Company;Position\nJane Roe;Northwind;Head of Talent\n" + ("x" * 99 + "\n") * 1450
        rows = [f'Eve,Mqss,https://example.com/in/eve-mqss,,Adatum,"{cell}",06 Mar 2021',
                "Pat,Hqll,https://example.com/in/pat-hqll,,Northwind,Head of Talent,14 Jan 2024"]
        line = self.refused(Project(self, rows).run("match", "--company", "Northwind"), "cannot be read as CSV near line 5:")
        self.assertNotIn("Roe", line)
        self.refused(Project(self, raw=b'Full Name,Employer\n"Roe, Jane",Northwind\nAna Qima,Contoso\n').run("check"),
                     self.NO_HEADER)                                         # a file with commas, and no fault in its marks

    def test_only_notes_stand_above_the_header(self):
        """People above the first header that the script knows are a table that it cannot read: they are not
        passed over without a word, and no row further down is their header. Rows of one cell are notes, and so
        is LinkedIn's paragraph under "Notes:" - but no other line under "Notes:" (found in a third review)."""
        for raw in (b"Who,Firm\nAna Qima,Contoso\nPat Hqll,Contoso\nName,Company\nBo Qhen,Contoso\n",
                    b"Full Name,Employer,Role\nAna Qima,Contoso,Designer\nName,Position,Company\nPat Hqll,Tailspin,Fabrikam\n",
                    b"Contact,Company,Position\nAna Qima,Design,Engineer\nName,Position,Company\nPat Hqll,Tailspin,Design\n",
                    b"Notes:\nSaved in May\n\nFull Name,Employer,Role\nAna Qima,Contoso,Lead\nName,Position,Company\n"
                    b"Pat Hqll,Tailspin,Design\n"):
            with self.subTest(file=raw):
                line = self.refused(Project(self, raw=raw).run("match", "--company", "Contoso"), "stands under line",
                                    "cells with commas between them")
                for word in ("Ana", "Pat", "Bo"):
                    self.assertNotIn(word, line)
        titled = b"My contacts\nsaved in May\n\nName,Company\nBo Qhen,Contoso\n"
        self.assertEqual(self.ok(Project(self, raw=titled).run("match", "--company", "Contoso"))[0], "contacts | Contoso | 1")
        notes = b"Notes:\nWhen exporting your data, some of the addresses are missing.\n\nName,Company\nBo Qhen,Contoso\n"
        self.assertEqual(self.ok(Project(self, raw=notes).run("match", "--company", "Contoso"))[0], "contacts | Contoso | 1")
        cell = b"Full Name;Employer;Role\nName,Company,x;Adatum;Lead\nBo Qhen;Contoso;Lead, Tailspin, EMEA\n"
        self.refused(Project(self, raw=cell).run("match", "--company", "Tailspin"), self.NO_HEADER)   # a cell is no header
        marked = b"\xef\xbb\xbfName,Company\nBo Qhen,Contoso\n"                 # a byte order mark in front of the header
        self.assertEqual(self.ok(Project(self, raw=marked).run("match", "--company", "Contoso"))[0], "contacts | Contoso | 1")

    def test_a_linkedin_record_is_a_person_whatever_its_cells_say(self):
        """The address of a LinkedIn profile in the profile column, in its usual form, is no text of a
        header: a row with one is a person, also when its cells say "Name", "Position" and "Company", and the
        people below are read. Another link there, a date, a link or a date that is no real one ("https://!",
        "2024-91-87"), or a profile address with more text around it say nothing: a header can hold them, and such
        a row stops the reading (found in a third review). Nor does an address whose name has no letter or digit,
        also when it is written with %-signs ("/in/.", "/in/..": found in a fourth review); a name in another
        script, written with %-signs, is one."""
        rows = ["Jane,Roe,https://www.linkedin.com/in/jane-roe-0a1,,Contoso,Designer,05 Mar 2021",
                "Name,Position,https://www.linkedin.com/in/a-name-0b2,,Fabrikam,Company,2021-03-06",
                "First Name,Last Name,https://linkedin.com/in/c-name-0c3/,,Company,Position,",
                "Ana,Qima,HTTPS://UA.LINKEDIN.COM/IN/ANA-QIMA-0D4,,Company,Lead,12 Jan 2024",
                "Qlena,Qondar,https://www.linkedin.com/in/%D0%B6%D0%BB%D0%B5%D0%BD%D0%B0-0e5/,,Company,Lead,13 Jan 2024",
                "Bo,Qhen,https://example.com/in/bo-qhen,,Contoso,Lead,13 Jan 2024"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Contoso", "--company", "Company"))
        self.assertEqual([line.split(" | ")[:4] for line in lines], [
            ["contacts", "Contoso", "2"], ["contact", "Contoso", "Jane Roe", "Designer"], ["contact", "Contoso", "Bo Qhen", "Lead"],
            ["contacts", "Company", "3"], ["contact", "Company", "First Name Last Name", "Position"],
            ["contact", "Company", "Ana Qima", "Lead"], ["contact", "Company", "Qlena Qondar", "Lead"]])
        for row in ("First Name,Last Name,https://example.com/in/a-name,,Company,Position,07 Mar 2021",   # another link
                    "First Name,Last Name,,,Company,Position,07 Mar 2021",                               # a date alone
                    "First Name,Last Name,https://!,,Company,Position,2024-91-87",
                    "First Name,Last Name,see https://www.linkedin.com/in/a-name,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://www.linkedin.com/in/a-name?x=1,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://www.linkedin.com/company/a-name,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://www.linkedin.com.example.com/in/a,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://north.wind.linkedin.com/in/a-name,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://www.linkedin.com/in/a-name,,Company,Position,07 Mar 2021,more",   # a cell more
                    *(f"First Name,Last Name,https://www.linkedin.com/in/{name},,Company,Position,07 Mar 2021"
                      for name in (".", "..", "../", "...", "-", "_", "%2E%2E", "%2e/", "%20")),                # no profile
                    "First Name,Last Name,https://www.l\u0131nked\u0131n.com/in/a-name,,Company,Position,07 Mar 2021",
                    "First Name,Last Name,https://\u017f\u017f.linkedin.com/in/a-name,,Company,Position,07 Mar 2021",   # look-alikes
                    'Name,Posi"tion,https://www.linkedin.com/in/a-name,,Fabrikam,Company,06 Mar 2021'):        # a broken mark
            with self.subTest(row=row):
                lines = self.ok(Project(self, [row, "Bo,Qhen,https://example.com/in/bo-qhen,,Contoso,Lead,13 Jan 2024"])
                                .run("match", "--company", "Contoso", "--company", "Company"))
                self.assertEqual(lines, ["contacts | Contoso | 0", "contacts | Company | 0", self.STOPPED.format("1 record is", 5)])
        # Two columns that change places in a row with a link or a date there: the people below stand under that row.
        top = "Name,Company,Position,URL,Connected On\n"
        for row in ("Name,Position,Company,https://example.org/list,", "Name,Position,Company,,2025-01-01",
                    "Name,Position,Company,https://example.org/x,04 Feb 2025", "Name,Role,Firm,https://!,",
                    "Name,Role,Firm,,2024-91-87", "Name,Role,Firm,,1-abc-99",
                    ",".join(label + " " * 61 for label in ("Name", "Position", "Company")) + ",,"):
            with self.subTest(row=row[:40]):
                self.assertEqual(self.match(top + row + "\nPat Hqll,Design,Tailspin,,\n", "Design"),
                                 ["contacts | Design | 0", self.STOPPED.format("1 record is", 2)])
        linked = b"Name,Company,URL\nAna Qima,Contoso,https://example.com/in/ana-qima\nName,Company,https://example.com/in/a-name\n"
        self.assertEqual(self.ok(Project(self, raw=linked).run("match", "--company", "Company")), [   # no LinkedIn address
            "contacts | Company | 0", self.ALONE.format(3)])

    def test_a_date_of_a_spreadsheet_tells_no_record(self):
        """A copy that a spreadsheet saved again writes the day of the connection in its own form. Whether 3/2/2024 is
        the second of March or the third of February, nobody can say: it is not printed, and a note says so. A date
        tells no record from a header: a person whose company is "Title" stops the reading, unless the profile column
        holds LinkedIn's address."""
        for when in ("1-Mar-23", "3/1/2023", "2023-03-01", "March 1, 2023", "1 March 2023"):
            for link, read in (("https://example.com/in/ana-qima", False), ("https://www.linkedin.com/in/ana-qima-0e5", True)):
                with self.subTest(when=when, link=link):
                    rows = [f'Ana,Qima,{link},,Title,Founder,"{when}"',
                            'Bo,Qhen,https://example.com/in/bo-qhen,,Design,Engineer,"3/2/2024"']
                    lines = self.ok(Project(self, rows).run("match", "--company", "Design"))
                    if read:
                        self.assertEqual([line.split(" | ")[:3] for line in lines[:2]], [
                            ["contacts", "Design", "1"], ["contact", "Design", "Bo Qhen"]])
                        self.assertEqual(lines[1].split(" | ")[5], "connected -")
                        self.assertEqual(lines[2:], [
                            UNDATED.format('2 cells of the column "Connected On" are', "each")
                            if when == "3/1/2023" else UNDATED.format('1 cell of the column "Connected On" is', "it")])
                    else:
                        self.assertEqual(lines, ["contacts | Design | 0", self.STOPPED.format("1 record is", 5)])

    def test_a_header_inside_a_broken_record_stops_the_reading(self):
        """A quotation mark without its pair swallows the header of a second list: the records after it would
        be read by the header of the file. They are not read - also when that header has one word that the
        script knows."""
        for header in ("Name,Position,Company", "Name,Job,Firm"):
            with self.subTest(header=header):
                text = ('Name,Company,Position\nZed Yqung,Contoso,"Designer\n' + header + '\nAna Qima,Lead",Fabrikam\n'
                        "Pat Hqll,Design,Tailspin\nName,Company,Position\nBo Qhen,Design,Lead\n")
                lines = self.match(text, "Design", "Contoso", "Tailspin")
                self.assertEqual(lines[:4], ["contacts | Design | 1", "contact | Design | Bo Qhen | Lead | Design | connected - | -",
                                             "contacts | Contoso | 0", "contacts | Tailspin | 0"])
                self.assertTrue(lines[4].startswith(JOINED.format(2)), lines[4])
                self.assertEqual(lines[5:], [self.STOPPED.format("1 record is", 3)])
                for word in ("Pat", "Zed", "Ana"):
                    self.assertNotIn(word, "\n".join(lines))

    def test_a_header_of_several_lines_stops_the_reading(self):
        """A header with a line break in a cell, or one whose last cell opens a quotation mark: it is a record
        of several lines, so it is not read - and the records under it must not be read by the header of the file."""
        cases = {
            "a line break in a cell of the header": ('Name,Company\nAna Qima,Design\n"Company\n",Name\nTailspin,Pat Hqll\n'
                                                     "Name,Company\nBo Qhen,Design\n", "Pat Hqll"),
            "the header's last cell opens a mark": ('Name,Company,Position\nAna Qima,Design,Lead\nName,Position,"Company\nx",y\n'
                                                    "Pat Hqll,Design,Tailspin\nName,Company,Position\nBo Qhen,Design,Lead\n", "Tailspin"),
        }
        for name, (text, other) in cases.items():
            with self.subTest(case=name):
                lines = self.match(text, "Design", other)
                self.assertEqual([line.split(" | ")[:3] for line in lines[:4]], [
                    ["contacts", "Design", "2"], ["contact", "Design", "Ana Qima"], ["contact", "Design", "Bo Qhen"],
                    ["contacts", other, "0"]])
                self.assertTrue(lines[4].startswith(JOINED.format(3)), lines[4])
                self.assertEqual(lines[5:], [self.STOPPED.format("1 record is", 3)])

    def test_the_cells_behind_a_broken_mark_are_never_printed_as_a_company(self):
        """A quotation mark without its pair in front of a company: the rest of that line - a position, a profile
        address - stands in the same cell. The record is not read, so neither a contact line nor a similar
        name can carry them."""
        text = ('Name,Company,Position,URL\nPat Hqll,"Fabrikam,Lead,https://example.com/in/pat-hqll\n'
                'Ana Qima,Contoso,Designer,"\nBo Qhen,Fabrikam,Lead,https://example.com/in/bo-qhen\n')
        self.assertEqual(self.match(text, "Fabrikam")[:2], [
            "contacts | Fabrikam | 1", "contact | Fabrikam | Bo Qhen | Lead | Fabrikam | connected - | https://example.com/in/bo-qhen"])
        self.assertEqual(self.match(text, "Fabrikam Lead")[:2], ["contacts | Fabrikam Lead | 0 | similar name: 1",
                                                                 "similar name | Fabrikam Lead | Fabrikam | people: 1"])
        for asked in ("Fabrikam", "Fabrikam Lead", "Contoso"):
            lines = self.match(text, asked)
            self.assertTrue(lines[-1].startswith(JOINED.format(2)), lines[-1])
            for word in ("Pat", "pat-hqll", "Ana"):
                self.assertNotIn(word, "\n".join(lines))

    def test_a_record_with_a_quotation_mark_without_its_pair_is_not_read(self):
        """One broken mark opens a cell, and the mark that opens a cell of two lines in the next record closes
        it. What is left of that record is a line of the right length with other cells in it - and with one
        mark: such a record is not read. Neither is a name with its marks in it but no marks around it, which a
        writer of csv does not write (found in a third review)."""
        text = ('Phone,Company,Name\n,"Contoso,Zed Yqung\n"\nTailspin,Fabrikam",Pat Hqll\nnone,Fabrikam,Bo Qhen\n'
                'none,Fabrikam,Ana "the designer" Qima\nnone,Fabrikam,Cy "Dale\nnone,Fabrikam,Ed Fqx\n')
        lines = self.match(text, "Fabrikam", "Contoso")
        self.assertEqual(lines[:4], ["contacts | Fabrikam | 2", "contact | Fabrikam | Bo Qhen | - | Fabrikam | connected - | -",
                                     "contact | Fabrikam | Ed Fqx | - | Fabrikam | connected - | -", "contacts | Contoso | 0"])
        self.assertTrue(lines[4].startswith(JOINED.format(2)), lines[4])
        self.assertTrue(lines[5].startswith(self.UNEVEN.format("3 records have", 4)), lines[5])   # each record by its own marks
        self.assertEqual(len(lines), 6)
        for word in ("Pat", "Dale", "Ana"):
            self.assertNotIn(word, "\n".join(lines))

    def test_two_copies_of_the_file_one_after_the_other_are_both_read(self):
        """The second copy brings its "Notes:" paragraph and its header again: its people are read, and the
        paragraph is passed over as notes - also when a spreadsheet filled its lines up with empty cells. It is
        no damaged record, and no person: "check" counts the people only."""
        raw = ("\r\n".join(NOTES + [HEADER] + PEOPLE[:1] + NOTES + [HEADER] + PEOPLE[1:3]) + "\r\n").encode("utf-8")
        lines = self.ok(Project(self, raw=raw).run("match", "--company", "Contoso", "--company", "Northwind"))
        self.assertEqual([line.split(" | ")[:3] for line in lines], [
            ["contacts", "Contoso", "1"], ["contact", "Contoso", "Ana Qima"], ["contacts", "Northwind", "1"],
            ["contact", "Northwind", "Jane Roe"], ["similar name", "Northwind", "Northwind Europe Ltd"]])
        hidden = "Name,Company,Position\nAda Qima,Design,Engineer\nNotes:\n\"Pat Hqll,Design,Lead\"\nName,Company,Position\nBo Qhen,Design,Lead\n"
        lines = self.match(hidden, "Design")                      # a record in one cell before the header once more
        self.assertEqual(lines[0], "contacts | Design | 2")
        self.assertTrue(lines[-1].startswith(self.UNEVEN.format("2 records have", 3)), lines)
        for between, why in ((['"Name,Position,Company"'], "a header in one cell"), (['"Pat Hqll,Design,Lead"'], "a record in one cell")):
            with self.subTest(case=why):                  # a "Notes:" row that no header once more follows is no paragraph
                text = "Name,Company,Position\nAda Qima,Design,Engineer\nNotes:\n" + "\n".join(between) + "\nBo Qhen,Design,Lead\n"
                lines = self.match(text, "Design")
                self.assertTrue(lines[-1 if why.endswith("record in one cell") else -2].startswith(self.UNEVEN.format(
                    "2 records have" if why.endswith("record in one cell") else "1 record has", 3)), lines)
                self.assertNotIn("Pat", "\n".join(lines))
        kept = self.match("Name,Company\nAna Qima,Contoso\nNotes:\nBo Qhen,Contoso\nName,Company\nCy Dale,Contoso\n", "Contoso")
        self.assertEqual(kept[0], "contacts | Contoso | 3")   # the paragraph ends at the first row of two cells,
        self.assertTrue(kept[-1].startswith(self.UNEVEN.format("1 record has", 3)), kept)   # and is no paragraph then
        padded = [line + ",,,,,," for line in NOTES[:2]] + [",,,,,,"]
        raw = ("\r\n".join(NOTES + [HEADER] + PEOPLE[:1] + padded + [HEADER] + PEOPLE[1:3] + ["Bo Qhen"]) + "\r\n").encode("utf-8")
        p = Project(self, raw=raw)
        lines = self.ok(p.run("match", "--company", "Northwind"))
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[3].startswith(self.UNEVEN.format("1 record has", 12)), lines[3])   # the notes end at the header
        self.assertRegex(self.ok(p.run("check"))[0], r"\(3 people, 3 with a company, saved ")

    def test_a_record_that_stands_in_the_file_twice_is_one_person(self):
        """Two copies of the file pasted together hold the same people: each is one contact, and a note says
        how many records stood there before. A person whose position changed between the copies is two records."""
        changed = PEOPLE[0].replace("Product Designer", "Design Lead")
        raw = ("\n".join([HEADER] + PEOPLE[:3] + [HEADER] + PEOPLE[:3] + [changed]) + "\n").encode("utf-8")
        p = Project(self, raw=raw)
        lines = self.ok(p.run("match", "--company", "Northwind", "--company", "Contoso"))
        self.assertEqual([line.split(" | ")[:4] for line in lines[:6]], [
            ["contacts", "Northwind", "2", "similar name: 1"], ["contact", "Northwind", "Jane Roe", "Product Designer"],
            ["contact", "Northwind", "Jane Roe", "Design Lead"], ["similar name", "Northwind", "Northwind Europe Ltd", "people: 1"],
            ["contacts", "Contoso", "1"], ["contact", "Contoso", "Ana Qima", "Open Source Engineer"]])
        self.assertEqual(lines[6:], ["note: 3 records stand in the file more than once: counted once"])
        self.assertRegex(self.ok(p.run("check"))[0], r"\(4 people, 4 with a company, saved ")
        one = ("\n".join([HEADER] + PEOPLE[:1] * 2) + "\n").encode("utf-8")
        self.assertEqual(self.ok(Project(self, raw=one).run("check"))[-1], "note: 1 record stands in the file more than once: counted once")

    def test_two_people_of_linkedin_with_one_first_name_are_two_people(self):
        """Two records of LinkedIn's own file are one person only when every cell that is read is the same: two
        people with one first name at one company are both listed, and no note counts one of them twice (a
        mutation of the fourth round found no test for it)."""
        rows = ["Pat,Hqll,https://www.linkedin.com/in/pat-hqll-0e5,,Northwind,Head of Talent,05 Mar 2021",
                "Pat,Qhen,https://www.linkedin.com/in/pat-qhen-0e6,,Northwind,Engineer,06 Mar 2021"]
        lines = self.ok(Project(self, rows).run("match", "--company", "Northwind"))
        self.assertEqual([line.split(" | ")[:3] for line in lines], [
            ["contacts", "Northwind", "2"], ["contact", "Northwind", "Pat Hqll"], ["contact", "Northwind", "Pat Qhen"]])

    def test_a_row_that_reads_like_a_header_stops_the_reading(self):
        """The header of a second list - with a column of the user's own, another word for the company, a digit,
        a colon or no space in a label, one label that the script knows among others, or nothing but the names
        of the other columns - must not leave its records to the columns of the file: a position of the second
        list would be read as a company. They are not read until the first header stands again."""
        headers = ["Name,Position,Company,Notes 2", "Name,Position,Company,https://example.com/list", "Name,Position,Company,Team",
                   "NAME,,COMPANY,", "Name:,Position:,Company:,Notes:", "Name 1,Position 1,Company 1,Notes 1",
                   "Name,Position,Employer,Notes", "FullName,JobTitle,CompanyName,Notes", "Name,Job,Firm,Unit", "Who,Firm,Position,Unit",
                   "Who,Company,What,Where", "Full Name,Role,Company,Notes", "E-mail,Phone,Notes,URL", "Phone,,E-mail,",
                   ",".join(label + " " * 61 for label in ("Name", "Position", "Company", "Notes")),      # spaces after the labels
                   ",".join(label + "-" * 65 for label in ("Name", "Position", "Company", "Notes")),
                   "Name (full),Position (current),Company (current),Notes",                   # a word in brackets after them
                   "[Name],[Position],[Company],[Notes]", "(Name),(Position),(Company),Notes",  # labels in brackets
                   "Name\u3164,Position\u3164,Company\u3164,Notes",                           # with fillers that show nothing
                   ",".join(label + "\u3164" * 57 for label in ("Name", "Position", "Company", "Notes"))]     # many of them
        for header in headers + ["Who,Job,Firm,Surname"]:
            with self.subTest(header=header):
                text = ("Name,Company,Position,Notes\nAna Qima,Design,Engineer,ok\n" + header + "\nPat Hqll,Design,Tailspin,ok\n"
                        "Cy Dale,Design,Tailspin,ok\nName,Company,Position,Notes\nBo Qhen,Design,Lead,ok\n")
                lines = self.match(text, "Design", "Tailspin")
                if header not in headers:         # the one word that the script knows stands in the notes: what it
                    self.assertEqual(lines[0], "contacts | Design | 4")              # cannot see
                    continue
                self.assertEqual(lines, ["contacts | Design | 2", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
                                         "contact | Design | Bo Qhen | Lead | Design | connected - | -", "contacts | Tailspin | 0",
                                         self.STOPPED.format("2 records are", 3)])
        other = self.match("Name,Company,Position\nAna Qima,Contoso,Designer\nE-mail,Phone,Notes\nask Pat Hqll,Fabrikam,call Pat Hqll\n",
                           "Fabrikam", "Phone")
        self.assertEqual(other, ["contacts | Fabrikam | 0", "contacts | Phone | 0", self.STOPPED.format("1 record is", 3)])

    def test_a_label_with_a_broken_mark_or_a_line_break_is_still_a_label(self):
        """A quotation mark or a line break inside a label of the second header - in the one label that the
        script would know, too: the row still stops the reading."""
        tail = "\nPat Hqll,Tailspin,Design\nName,Position,Company\nBo Qhen,Lead,Design\n"
        for header in ('Name,Position,Com"pany', 'Na"me,Job,Firm', 'Who,Job,Com"pany', 'Who,Posi"tion,Firm'):
            with self.subTest(header=header):
                lines = self.match("Name,Position,Company\nAna Qima,Engineer,Design\n" + header + tail, "Design")
                self.assertEqual([line.split(" | ")[:3] for line in lines[:3]], [
                    ["contacts", "Design", "2"], ["contact", "Design", "Ana Qima"], ["contact", "Design", "Bo Qhen"]])
                self.assertEqual(lines[3:], [self.STOPPED.format("1 record is", 3)])
        for header in ('Name,Position,"Com\npany"', '"Na\nme",Job,Firm', 'Who,"Posi\ntion",Firm', 'Who,Job,"Com\r\npany"'):
            with self.subTest(header=header):
                lines = self.match("Name,Position,Company\nAna Qima,Engineer,Design\n" + header + tail, "Design")
                self.assertEqual([line.split(" | ")[:3] for line in lines[:3]], [
                    ["contacts", "Design", "2"], ["contact", "Design", "Ana Qima"], ["contact", "Design", "Bo Qhen"]])
                self.assertTrue(lines[3].startswith(JOINED.format(3)), lines[3])
                self.assertEqual(lines[4:], [self.STOPPED.format("1 record is", 3)])

    def test_a_list_with_other_signs_between_its_cells_stops_the_reading(self):
        """A list from a file with semicolons or tabs, pasted under one with commas: its header is one cell
        here, and a record of it with a comma has the width of the table - the rest of its line would be a
        company. The header is read with the other signs too, and it stops the reading."""
        for sign in (";", "\t"):
            for header in (("Name", "Position", "Company"), ("Who", "Company", "What")):   # one word that the script knows
                with self.subTest(sign=sign, header=header):
                    text = ("Name,Company\nAna Qima,Design\n" + sign.join(header) + "\n"
                            + sign.join(("Hqll, Pat", "Lead", "Tailspin")) + "\n" + sign.join(("Dale, Cy", "Lead", "Tailspin")) + "\n"
                            "Name,Company\nBo Qhen,Design\n")
                    lines = self.match(text, "Design", "Pat", "Cy")
                    self.assertEqual(lines, ["contacts | Design | 2", "contact | Design | Ana Qima | - | Design | connected - | -",
                                             "contact | Design | Bo Qhen | - | Design | connected - | -", "contacts | Pat | 0",
                                             "contacts | Cy | 0", self.STOPPED.format("2 records are", 3)])
        one = self.match('Name,Company,Position\n"Qima; Ana","Design; Position; Company",Lead\nBo Qhen,Design,Lead\n', "Design")
        self.assertEqual(one[0], "contacts | Design | 1 | similar name: 1")           # a sign inside a cell cuts nothing
        broken = 'Name,Company\nAna Qima,Design\nWho;Job;"Company\nHqll, Pat;Lead;Tailspin\nName,Company\nBo Qhen,Design\n'
        self.assertEqual(self.match(broken, "Design", "Pat"), [                      # a broken mark in that header: line by line
            "contacts | Design | 2", "contact | Design | Ana Qima | - | Design | connected - | -",
            "contact | Design | Bo Qhen | - | Design | connected - | -", "contacts | Pat | 0",
            self.STOPPED.format("1 record is", 3)])
        unknown = self.match("Name,Company\nAna Qima,Design\nWho;Job;Firm\nHqll, Pat;Lead;Tailspin\n", "Pat")
        self.assertEqual(unknown[:2], ["contacts | Pat | 0 | similar name: 1",       # no word that the script knows: the line is
                                       "similar name | Pat | - | people: 1"])       # read, and what was cut wrongly is not printed

    def test_a_line_of_a_cell_that_is_a_column_name_ends_no_table(self):
        """A cell of several lines is not read, but the table goes on after it - also when one line of that
        cell is a word that names a column: a line with nothing else on it is no header."""
        text = 'Name,Company,Position\nAna Qima,Design,"Designer\nRole\nand researcher"\nBo Qhen,Design,Lead\n'
        lines = self.match(text, "Design")
        self.assertEqual(lines[:2], ["contacts | Design | 1", "contact | Design | Bo Qhen | Lead | Design | connected - | -"])
        self.assertTrue(lines[2].startswith(JOINED.format(2)), lines[2])
        self.assertEqual(len(lines), 3)

    def test_a_person_whose_cells_read_like_a_header_moves_no_columns(self):
        """A row of a list without dates and links whose cells are "Name" and "Company" is not taken for a
        header with its columns in another order - the people below would be read by it. It stops the reading."""
        text = "Name,Company,Position\nName,Fabrikam,Company\nPat Hqll,Tailspin,Design\nName,Company\nBo Qhen,Design\n"
        self.assertEqual(self.match(text, "Design", "Tailspin"), [
            "contacts | Design | 0", "contacts | Tailspin | 0", self.STOPPED.format("2 records are", "2 (and 1 more such)")])
        for row in ("Bo Qhen,Tailspin,Employer", "Bo Qhen,Company,Lead", "Surname,Tailspin,Lead"):
            with self.subTest(row=row):
                lines = self.match("Name,Company,Position\n" + row + "\nAna Qima,Design,Lead\n", "Design", "Tailspin")
                self.assertEqual(lines, ["contacts | Design | 0", "contacts | Tailspin | 0", self.STOPPED.format("1 record is", 2)])

    def test_one_column_name_in_a_column_that_the_script_knows_stops_the_reading(self):
        """A second header in other words, with one word that the script knows: where the table has an address,
        a date, an e-mail or a telephone number, no person has that word. In the notes - free text - and in a
        column of the user's own one such word says nothing: that is what the script cannot see."""
        first = "Name,Company,Position,URL,Email Address,Phone,Notes,Team"
        person = "Ana Qima,Design,Engineer,https://example.com/in/ana-qima,,none,met in May,Web"
        for place, seen in ((0, True), (1, True), (2, True), (3, True), (4, True), (5, True), (6, False), (7, False)):
            with self.subTest(column=first.split(",")[place]):
                header = ["Who", "Job", "Firm", "Link", "Post", "Call", "Remarks", "Unit"]
                header[place] = "Surname"
                text = "\n".join((first, person, ",".join(header), "Pat Hqll,Design,Tailspin,https://example.com/in/pat-hqll,,none,,Data")) + "\n"
                lines = self.match(text, "Design")
                self.assertEqual(lines[0], "contacts | Design | 1" if seen else "contacts | Design | 2")
                self.assertEqual(len(lines), 3)
                self.assertEqual(lines[2:], [self.STOPPED.format("1 record is", 3)] if seen
                                 else ["contact | Design | Pat Hqll | Tailspin | Design | connected - | https://example.com/in/pat-hqll"])

    def test_a_column_name_in_a_column_of_the_users_own_is_a_cell(self):
        """A list with columns of its own: "Company" as a kind of contact, "Email" as the way to reach somebody,
        and a person who works at a company called LinkedIn. One such word in a row makes no header, and
        neither do two words that are not about who, where and as what."""
        text = ("Name,Company,Position,Kind,Reach by\nAna Qima,Design,Engineer,Company,by post\nBo Qhen,LinkedIn,Recruiter,Agency,Email\n"
                "Cy Dale,Profile,Lead,Phone,Notes\nDi Eze,Design,Writer,Agency,Phone\n")
        self.assertEqual(self.match(text, "Design", "LinkedIn", "Profile"), [
            "contacts | Design | 2", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
            "contact | Design | Di Eze | Writer | Design | connected - | -",
            "contacts | LinkedIn | 1", "contact | LinkedIn | Bo Qhen | Recruiter | LinkedIn | connected - | -",
            "contacts | Profile | 1", "contact | Profile | Cy Dale | Lead | Profile | connected - | -"])

    def test_the_header_once_more_is_the_same_table(self):
        """The header may hold columns of the user's own; the same row further down is that header again, in
        any letter case, with other spaces in a label and with quotation marks around its labels - a second
        copy of the file that starts with its byte order mark. Another order of the same columns is not."""
        text = ("Name,Company,Position,Team\nAna Qima,Design,Engineer,Web\n NAME  ,COMPANY,position,Team\nBo Qhen,Design,Lead,Apps\n"
                "Name,Position,Company,Team\nPat Hqll,Design,Tailspin,Data\n")
        self.assertEqual(self.match(text, "Design"), [
            "contacts | Design | 2", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
            "contact | Design | Bo Qhen | Lead | Design | connected - | -", self.STOPPED.format("1 record is", 5)])
        spaced = "First Name,Last Name,Company\nAna,Qima,Contoso\nFirst  Name,Last\u00a0Name,Company\nBo,Qhen,Contoso\n"
        self.assertEqual(self.match(spaced, "Contoso")[0], "contacts | Contoso | 2")
        marked = 'Name,Company\nAna Qima,Contoso\n\ufeff"Name","Company"\n"Bo Qhen","Contoso"\n'
        self.assertEqual(self.match(marked, "Contoso"), [
            "contacts | Contoso | 2", "contact | Contoso | Ana Qima | - | Contoso | connected - | -",
            "contact | Contoso | Bo Qhen | - | Contoso | connected - | -"])
        resumed = ("Name,Company,Position,Notes\nAda Qima,Design,Engineer,x\nName,Position,Company,Notes 2\nPat Hqll,Design,Tailspin,x\n"
                   'Name,Company,Position\nJo Hqll,Design,Lead\n"NAME","COMPANY","POSITION","NOTES"\nQim Lqe,Design,Lead,x\n')
        self.assertEqual(self.match(resumed, "Design"), [        # in quotation marks and upper case, after two stops
            "contacts | Design | 2", "contact | Design | Ada Qima | Engineer | Design | connected - | -",
            "contact | Design | Qim Lqe | Lead | Design | connected - | -", self.STOPPED.format("2 records are", "3 (and 1 more such)")])

    def test_a_column_name_in_a_row_of_another_width_stops_the_reading(self):
        """A header with a label more than its records have cells: the row is no record of the table, and one
        word of it that names a column is enough - also when the whole header stands in quotation marks, as one
        cell."""
        text = "Name,Company,Position\nAna Qima,Design,Engineer\nJob,Firm,Who,Surname\nTailspin,Design,Pat Hqll\n"
        self.assertEqual(self.match(text, "Design"), [
            "contacts | Design | 1", "contact | Design | Ana Qima | Engineer | Design | connected - | -",
            self.STOPPED.format("1 record is", 3)])
        for header, row, asked in (('"Name,Position,Company"', "Pat Hqll,Lead,Tailspin", "Lead"),
                                   ('"Company,Name,Position"', "Tailspin,Pat Hqll,Lead", "Pat")):
            with self.subTest(header=header):
                lines = self.match("Name,Company,Position\nAna Qima,Design,Engineer\n" + header + "\n" + row + "\n", asked)
                self.assertEqual(lines, [f"contacts | {asked} | 0", self.STOPPED.format("1 record is", 3)])

    def test_other_names_of_the_columns_are_read_too(self):
        """A list of the user's own may call its columns "Title", "Connected" and "Profile" (or "Profile URL",
        "LinkedIn"); a record without a name is not read, and a note says so - a person of the company asked for
        must not be left out without a word (found in a fourth review)."""
        for link in ("Profile", "Profile URL", "LinkedIn"):
            with self.subTest(link=link):
                text = (f"Name,Company,Title,Connected,{link}\nAna Qima,Contoso,Designer,2 February 2020,https://example.com/in/ana-qima\n"
                        ",Contoso,Lead,2020-02-03,https://example.com/in/nobody\n")
                self.assertEqual(self.match(text, "Contoso"), [
                    "contacts | Contoso | 1",
                    "contact | Contoso | Ana Qima | Designer | Contoso | connected 2020-02-02 | https://example.com/in/ana-qima",
                    "note: the record that starts on line 3 has no name: it is not read - write the name in, or delete the line"])

    def test_other_words_for_the_columns_of_a_list(self):
        """A list of the user's own names its columns in its own words: "Surname" and "Family Name" are the last
        name, "Given Name" the first, "Full Name" the name, "Job Title" and "Role" the position - also next to the
        "Title" of an address book, which holds "Dr." (found in a review of the release). A header with both
        "First Name" and "Name" cannot say whose name is which."""
        for header, row, name, position in (("Given Name,Surname,Company,Role", "Ana,Qima,Design,Lead", "Ana Qima", "Lead"),
                                            ("First Name,Family Name,Company", "Ana,Qima,Design", "Ana Qima", "-"),
                                            ("Full Name,Company,Job Title", "Ana Qima,Design,Lead", "Ana Qima", "Lead"),
                                            ("Title,First Name,Last Name,Company,Job Title", "Dr.,Ana,Qima,Design,Lead",
                                             "Ana Qima", "Lead")):
            with self.subTest(header=header):
                self.assertEqual(self.match(header + "\n" + row + "\n", "Design"), [
                    "contacts | Design | 1", f"contact | Design | {name} | {position} | Design | connected - | -"])
        self.refused(Project(self, raw=b"First Name,Name,Company\nAna,Ana Qima,Design\n").run("check"),
                     'has both "First Name" and "Name" and no "Last Name"')
        for header, row, name, position in (("Name,Company,Position,Role", "Ana Qima,Design,Lead,Mentor", "Ana Qima", "Lead"),
                                            ("Name,Given Name,Family Name,Company", "Ana Qima,Ana,Qima,Design", "Ana Qima", "-")):
            with self.subTest(header=header):                 # an alias beside its own column
                self.assertEqual(self.match(header + "\n" + row + "\n", "Design"), [
                    "contacts | Design | 1", f"contact | Design | {name} | {position} | Design | connected - | -"])
        mark = "Name,Company\nAna Qima,Northwind\u2122\nBo Qhen,Contoso\n"
        for asked in ("Northwind", "Northwind\u2122"):        # the sign of a trade mark in the file
            with self.subTest(asked=asked):
                self.assertEqual(self.match(mark, asked)[0], "contacts | Northwind | 1")
        for written in ("Design\u2120", "Design.com\u2122", "Design\u2122.com"):      # a service mark; one before ".com"
            with self.subTest(written=written):                                   # stands for nothing (a fifth review)
                self.assertEqual(self.match(f"Name,Company\nAna Qima,{written}\n", "Design")[0], "contacts | Design | 1")

    def test_two_name_columns_are_refused_by_the_words_of_the_file(self):
        """The message names the columns as the file does: a user who looks for "First Name" in a file with "Given
        Name" does not find it."""
        self.refused(Project(self, raw=b"Given Name,Full Name,Company\nAna,Ana Qetrova,Fabrikam\n").run("check"),
                     'has both "Given Name" and "Full Name" and no "Last Name" - keep one of them')

    def test_the_position_is_read_from_the_best_column_that_is_filled(self):
        """"Position", then "Job Title", "Title" and "Role", in whatever order they stand; an empty cell - or a dash -
        falls back to the next of them."""
        for header, cells, position in (
                ("Role,Job Title", "Board member,Chief Architect", "Chief Architect"),
                ("Job Title,Role", "Chief Architect,Board member", "Chief Architect"),
                ("Title,Role", "Chief Architect,Decision maker", "Chief Architect"),
                ("Role,Title", "Decision maker,Barista", "Barista"),
                ("Role,Job Title,Title,Position", "a,b,c,Architect", "Architect"),
                ("Position,Title", ",Chief Architect", "Chief Architect"),
                ("Position,Role", "-,Welder", "Welder"), ("Role,Job Title,Title,Position", "Nurse,,,", "Nurse"),
                ("Position,Title", "-,", "-"), ("Position,Title", ",", "-"),
                ("Job Title,Role,Job Title", "Barista,x,y", "Barista")):
            with self.subTest(header=header, cells=cells):
                self.assertEqual(self.match(f"Name,Company,{header}\nAna Qetrova,Fabrikam,{cells}\n", "Fabrikam"), [
                    "contacts | Fabrikam | 1",
                    f"contact | Fabrikam | Ana Qetrova | {position} | Fabrikam | connected - | -"])
        # beside "Position" a "Role" may hold any word: it stops nothing
        kinds = "Name,Company,Position,Role\nAna Qetrova,Fabrikam,Barista,Employer\nBo Qhen,Fabrikam,Welder,Client\n"
        self.assertEqual(self.match(kinds, "Fabrikam")[0], "contacts | Fabrikam | 2")

    def test_a_person_with_a_whole_name_only_is_read_by_it(self):
        """An address book has "Name" beside "First Name" and "Last Name"; an entry may fill the first only. That person
        was left out as one without a name. Parts that are filled go first, and an entry with no name at all is still
        left out with a note."""
        for head in ("Name,First Name,Last Name", "Full Name,Given Name,Family Name"):
            with self.subTest(head=head):
                text = (head + ",Company,Position\nAna Qetrova,Ana,Qetrova,Fabrikam,Architect\n"
                        "Bo Qhen,,,Fabrikam,Surveyor\nDr. Cy Qkafor,Cy,,Fabrikam,Nurse\n"
                        "Di Qovak,-,-,Fabrikam,Barista\n,,,Fabrikam,Welder\n")
                self.assertEqual(self.match(text, "Fabrikam"), ["contacts | Fabrikam | 4"] + [
                    f"contact | Fabrikam | {name} | {position} | Fabrikam | connected - | -" for name, position in
                    (("Ana Qetrova", "Architect"), ("Bo Qhen", "Surveyor"), ("Cy", "Nurse"), ("Di Qovak", "Barista"))] + [
                    "note: the record that starts on line 6 has no name: it is not read - write the name in, or delete "
                    "the line"])

    def test_two_people_alike_are_two_and_a_copy_is_one(self):
        """Two people with one name, company and position are two when another cell of theirs differs; a row
        that stands twice, the same in every cell, is one (found in a review of the release). UTF-16 without its mark is
        no UTF-8 text, though its bytes are valid as such."""
        twins = "Name,Company,Position,Notes\nJo Lqe,Design,Lead,met in May\nJo Lqe,Design,Lead,another Jo\n"
        self.assertEqual(self.match(twins, "Design")[0], "contacts | Design | 2")
        copy = "Name,Company,Position,Notes\nJo Lqe,Design,Lead,met in May\nJo Lqe,Design,Lead,met in May\n"
        self.assertEqual(self.match(copy, "Design"), [
            "contacts | Design | 1", "contact | Design | Jo Lqe | Lead | Design | connected - | -",
            "note: 1 record stands in the file more than once: counted once"])
        wide = "Name,Company\n\u0412\u043a\u043e\u043d\u0430 Lqe,Design\n".encode("utf-16-le")
        self.refused(Project(self, raw=wide).run("match", "--company", "Design"), "is not UTF-8 text")

    def test_empty_lines_are_no_records(self):
        raw = (HEADER + "\n" + PEOPLE[0] + "\n\n,,,,,,\n   \n" + PEOPLE[2] + "\n").encode("utf-8")
        lines = self.ok(Project(self, raw=raw).run("match", "--company", "Contoso", "--company", "Northwind"))
        self.assertEqual([line.split(" | ")[:3] for line in lines], [
            ["contacts", "Contoso", "1"], ["contact", "Contoso", "Ana Qima"], ["contacts", "Northwind", "1"],
            ["contact", "Northwind", "Jane Roe"]])


class Names(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contacts = load(CONTACTS, "kit_contacts")

    def alike(self, a, b):
        return self.contacts.how_alike(self.contacts.name_words(a), self.contacts.name_words(b))

    def test_same_similar_or_another_company(self):
        for a, b in (("Fabrikam GmbH & Co. KG", "Fabrikam"), ("The Contoso Inc", "contoso"), ("North Wind", "Northwind"),
                     ("Tailspin Toys", "TAILSPIN  toys"), ("AG Litware", "AG Litware Ltd"), ("Litware AG", "Litware"),
                     ("ТОВ Контосо", "Контосо"), ("LLC Fabrikam", "Fabrikam Inc"), ("Co-op Tailspin", "Co-op Tailspin plc"),
                     ("The Co-op Tailspin", "Co-op Tailspin"), ("The AG Litware", "AG Litware"),
                     ("Fabrikam and Tailspin", "Fabrikam & Tailspin"), ("Adatum and Litware", "Adatum & Litware"),
                     ("Litware.com", "Litware"), ("Contoso\u2122", "Contoso"), ("Caf\u00e9 Design", "Cafe Design"), ("AT&T", "ATT"),
                     ("Contoso\ufe0f", "Contoso")):
            with self.subTest(a=a, b=b):
                self.assertEqual((self.alike(a, b), self.alike(b, a)), ("same", "same"))
        for a, b in (("Northwind", "Northwind Europe Ltd"), ("Tail", "Tail Design Studio"), ("North Wind", "Northwind Europe Ltd"),
                     ("Northwind", "North Wind Europe"), ("Litware", "AG Litware"), ("Op Tailspin", "Co-op Tailspin"),
                     ("AG Litware", "Litware AG"), ("Litware", "The AG Litware")):
            with self.subTest(a=a, b=b):
                self.assertEqual((self.alike(a, b), self.alike(b, a)), ("similar", "similar"))
        for a, b in (("Northwind", "Northwindow Labs"), ("Northwind Europe", "Northwind Asia"), ("Contoso", ""),
                     ("Europe", "Northwind Europe"), ("", ""), ("Ltd", "GmbH"), ("North", "Northwind"), ("AG", "Litware"),
                     ("Adatum", "Com Adatum"), ("\u30cf\u30b9", "\u30d0\u30b9")):   # another company
            with self.subTest(a=a, b=b):
                self.assertEqual((self.alike(a, b), self.alike(b, a)), ("", ""))

    def test_the_words_that_name_a_column(self):
        """The words by which a row is taken for a header. Who, where and as what: no person's own cell is such
        a word. The names of the other columns can be a cell too, so one of them alone says nothing. Digits,
        signs, spaces and quotation marks in or around a label do not count, however many there are (found in a
        third review); a text with more letters than a column name is no label."""
        sign = self.contacts.sign
        for word in ("Name", "First Name", "Last Name", "Full Name", "Given Name", "Family Name", "Surname", "Company",
                     "Company Name", "Employer", "Organisation", "Organization", "Position", "Job Title", "Title", "Role",
                     "Connected On", "NAME", " company ", "Name:", "Notes 2".replace("Notes", "Position"), 'Com"pany',
                     "Com\npany", "FirstName", "first_name", "\ufeffCompany", "\uff2e\uff41\uff4d\uff45", "Name" + "." * 60,
                     "Name" + " " * 61, "-" * 65 + "Company" + "-" * 65, "\u24c3\u24b6\u24c2\u24ba", "Company (current)",
                     "Name [full]", "Position (current)" + " " * 50, "[Company]", "(Name)", "Company\u3164",
                     "[Company]" + " " * 60, "Company" + "\u3164" * 54, "Company\uff08current\uff09",
                     "Company\uff3bcurrent\uff3d", "Company\u3010current\u3011", "Company\u300ccurrent\u300d",
                     "Company\ufe59current\ufe5a", "Company {x}", "Name (first (given) name)", "Company (current",
                     "Company\u249c", "Company \u00abcurrent\u00bb", "Company \u201ccurrent\u201d",
                     "Company\ufd3ecurrent\ufd3f", "Company) x",          # "(a)" unfolded; marks; brackets turned round
                     "{Name} (first)", "\u201eName\u201c (first)", "\uff08Name\uff09 (first)", "\u3010Name\u3011(first)",
                     "(Name (first)", "[Name (first)", "[Name] (first)", "Name<first>", "Name\uff1cfirst\uff1e",
                     "Name\u2e55first\u2e56", "Name\u2e02first\u2e03",     # a label in brackets of its own; < >; Unicode 14
                     "\u3010x\u3011 Company", "Com(pany)",                   # a word in brackets before it; brackets in it
                     "(x \ufd3eName\ufd3f"):                                   # a bracket inside a bracket, read alone
            with self.subTest(word=word):
                self.assertEqual(sign(word), 2)
        for word in ("URL", "Profile", "Profile URL", "LinkedIn", "LinkedIn URL", "Connected", "E-mail", "Email", "Email Address",
                     "E-mail Address", "Phone", "Phone Number", "Notes", "Note", "Notes 2", "Notes:", "Notes" + " " * 99):
            with self.subTest(word=word):
                self.assertEqual(sign(word), 1)
        for word in ("", "Northwind", "Company Secretary", "Head of Company Relations", "Name of the company", "Names", "Roles",
                     "Jane Roe", "2024-01-11", "https://example.com/in/name", "Position " * 9, "Company " + "x" * 41,
                     "Name" + " " * 60 + "x", "Company Secretary (x)", "(Jane) Roe", "Lead (Company) Relations"):
            with self.subTest(word=word):
                self.assertEqual(sign(word), 0)
        like = self.contacts.like_a_header
        self.assertTrue(like(["Name", "Northwind", "Notes"]))
        self.assertTrue(like(["Who", "Role", "Employer"]))
        self.assertTrue(like(["E-mail", "", "Phone", "Notes"]))                   # nothing but the names of columns
        for cells in (["Name", "Northwind", "Lead"], ["Bo Qhen", "LinkedIn", "Email"], ["Jane Roe", "Northwind", "Lead"],
                      ["Notes:", "", ""], ["Name", "", ""], []):
            self.assertFalse(like(cells), cells)

    def test_one_reading_of_a_line(self):
        """What gives a header line cut at its sign another reading: another sign outside quotation marks, or a
        quotation mark that does not open and close a whole cell (two marks inside a cell stand for one)."""
        unclear = self.contacts.unclear
        for line, sign, found in (("Name,Company", ",", ""), ('"Name, first",Company\r\n', ",", ""),
                                  ('Name;"Position, current"', ";", ""), ('"a ""b"" c",d', ",", ""), ("Name,Company,", ",", ""),
                                  ("", ",", ""), ('""', ",", ""), ('"a;b"\t"c,d"', "\t", ""),
                                  ("Name,Company;x", ",", ";"), ("Name;Company,x", ";", ","), ("Name,Com\tpany", ",", "\t"),
                                  ('Name,Posi"tion', ",", '"'), ('Name,"Position"x', ",", '"'), ('Name,"Position', ",", '"'),
                                  ('Name, "Position"', ",", '"'), ('"Name";Company', ",", '"'), ('"a""', ",", '"')):
            with self.subTest(line=line, sign=sign):
                self.assertEqual(unclear(line, sign), found)

    def test_a_cell_is_cut_again_after_its_signs_are_unfolded(self):
        """One sign can unfold into many letters when compatibility forms are folded: the cut at 2,000
        characters holds after that step too, so a cell of such signs cannot slow the mask down."""
        self.assertLessEqual(len(self.contacts.shown("\ufdfa" * 2000, 50000)), 2000)
        self.assertEqual(self.contacts.shown("a" * 2600 + " jane.roe@example.com", 50000), "a" * 2000)

    def test_the_index_looks_only_at_people_who_can_match(self):
        """Two thousand companies that all start with the same word: one company is found without a look at
        the others, and every company found is one that the comparison accepts."""
        names = [f"Company {n} Labs" for n in range(2000)] + ["Company 7", "Company 7 Labs Europe", "Company7labs"]
        people = [{"position": "", "words": words, "lead": lead} for words, lead in map(self.contacts.name_words, names)]
        index, compared, real = self.contacts.Index(people), [], self.contacts.how_alike
        self.contacts.how_alike = lambda x, y: compared.append(y) or real(x, y)
        self.addCleanup(setattr, self.contacts, "how_alike", real)
        found = index.at("Company 7 Labs")
        self.assertEqual(sorted(kind for kind, _ in found), ["same", "same", "similar", "similar"])
        self.assertEqual(len(compared), 4)
        walked = [kind for kind in (real(self.contacts.name_words("Company 7 Labs"), (p["words"], p["lead"])) for p in people) if kind]
        self.assertEqual(sorted(walked), sorted(kind for kind, _ in found))             # the index misses nobody

    def test_runs_with_a_plain_python_and_no_packages(self):
        """The script imports only the standard library and the kit's own outbox.py."""
        with tempfile.TemporaryDirectory() as empty:
            result = subprocess.run([sys.executable, "-B", "-S", str(CONTACTS), "check"], cwd=empty, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", env=child_env(), timeout=120)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith("attention: "), result.stdout + result.stderr)
        p = Project(self)                         # and in isolated mode, as an agent's sandbox may start it
        result = subprocess.run([sys.executable, "-I", "-S", "-B", str(CONTACTS), "match", "--company", "Contoso"], cwd=p.root,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", env=child_env(), timeout=120)
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[0], "contacts | Contoso | 1")


if __name__ == "__main__":
    unittest.main()
