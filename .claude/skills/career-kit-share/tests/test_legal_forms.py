"""The three scripts that compare company names drop the same legal forms: the resume checker
(forbidden names), the send guard (the current employer, repeats) and the export (private terms).
check_resume.py keeps the table; outbox.py imports it and export_kit.py follows it."""
import unittest

from _kit import load, script

CHECK = load(script("career-resume-tailor", "check_resume.py"), "kit_check_resume_legal")
OUTBOX = load(script("career-apply", "outbox.py"), "kit_outbox_legal")
EXPORT = load(script("career-kit-share", "export_kit.py"), "kit_export_legal")

NAMES = {
    "Contoso Pty Ltd": "Contoso", "Fabrikam GmbH & Co. KG": "Fabrikam", "Litware Sp. z o.o.": "Litware",
    "Tailspin LLP": "Tailspin", "Adatum N.V.": "Adatum", "Wingtip s.r.o.": "Wingtip", "Margie AS": "Margie",
    "Lucerne Oyj": "Lucerne", "Coho Kft.": "Coho", "Alpine ApS": "Alpine", "Northwind S.A.": "Northwind",
    "Acme GmbH": "Acme", "Proseware S.p.A.": "Proseware", "Woodgrove S.à r.l.": "Woodgrove",
    "Adventure Works Inc.": "Adventure Works", "ТОВ Контосо": "Контосо", "LLC Contoso": "Contoso",
    "ТзОВ «Контосо»": "Контосо", "ПАТ «Фабрікам»": "Фабрікам", "JSC Contoso": "Contoso", "PJSC «Fabrikam»": "Fabrikam",
    'PrJSC "Litware"': "Litware", "Adatum JSC": "Adatum",
    "Contoso OG": "Contoso", "Fabrikam OHG": "Fabrikam",
}


class LegalForms(unittest.TestCase):
    # Until 2.11.0 (the validation of the merged kit): check_resume.py dropped far fewer legal forms than
    # outbox.py and export_kit.py, so a forbid.json entry "Fabrikam Sp. z o.o." did not catch "Fabrikam".
    def test_the_resume_checker_finds_the_bare_name(self):
        """A forbidden entry written with its legal form also finds the bare name in a text."""
        for name, bare in NAMES.items():
            with self.subTest(name=name):
                self.assertIn(bare, CHECK.bare_parts(name))
                text = f"Redesigned the checkout for {bare} in three months."
                self.assertTrue(any(CHECK.forbidden(part, text) for part in CHECK.bare_parts(name)))

    def test_the_send_guard_takes_it_for_the_same_company(self):
        """The send guard's company key is the same with and without the legal form."""
        for name, bare in NAMES.items():
            with self.subTest(name=name):
                self.assertEqual(OUTBOX.company_key(name), OUTBOX.company_key(bare))

    def test_the_export_checks_the_bare_name(self):
        """The export turns an employer written with its legal form into a private term without it."""
        for name, bare in NAMES.items():
            with self.subTest(name=name):
                self.assertIn(bare, EXPORT.company_terms(name))

    def test_a_legal_form_alone_is_never_a_forbidden_term(self):
        """'Acme, LLP' gives the terms 'Acme, LLP' and 'Acme', never 'LLP' on its own."""
        for entry in ("Acme, LLP", "Acme; Pty Ltd", "Acme, KG"):
            with self.subTest(entry=entry):
                parts = CHECK.bare_parts(entry)
                self.assertIn("Acme", parts)
                self.assertFalse([p for p in parts if p.strip(".").casefold() in ("llp", "pty ltd", "kg")])

    # Until 2.11.0 (the final check of the fixes): the shared table passed over every part of an entry
    # that had no letter, so "Fabrikam, 7300" no longer checked the number on its own, and the export
    # dropped the number from "Web 2.0 Ltd" and checked every text for the word "Web".
    def test_a_number_in_an_entry_is_still_checked(self):
        """A number after a comma or a semicolon is a forbidden term of its own."""
        for entry, part in (("Fabrikam, 7300", "7300"), ("Contoso; 12%", "12%"), ("Contoso, 7,300", "7,300"),
                            ("Fabrikam,7300", "7300"), ("7300,Fabrikam", "7300")):
            with self.subTest(entry=entry):
                self.assertIn(part, CHECK.bare_parts(entry))
                text = f"The portal grew by {part} in one year."
                self.assertTrue(any(CHECK.forbidden(p, text) for p in CHECK.bare_parts(entry) if p != entry))

    # Until 2.11.0 (the last check of the fixes, also so in 2.10.0): a comma inside a number split the entry,
    # so "7,300" forbade every "7" and "300" in a truthful resume ("a team of 7").
    def test_a_comma_inside_a_number_splits_nothing(self):
        """'7,300', '$7,300' and '1,5 млн' stay whole; the comma after a name still splits."""
        for entry, whole in (("7,300", "7,300"), ("$7,300", "$7,300"), ("1,5 млн", "1,5 млн"), ("Acme, 3,5", "3,5")):
            with self.subTest(entry=entry):
                parts = CHECK.bare_parts(entry)
                self.assertIn(whole, parts)
                self.assertFalse([p for p in parts if p.strip("$ ") in ("7", "300", "1", "5 млн", "3", "5")], parts)
                self.assertFalse(any(CHECK.forbidden(p, "A team of 7 designers for 300 days.") for p in parts))

    def test_a_number_in_a_company_name_stays_in_it(self):
        """'Web 2.0 Ltd' is checked as 'Web 2.0', never as the bare word 'Web'."""
        for name, bare in (("Web 2.0 Ltd", "Web 2.0"), ("Studio 54", "Studio 54"), ("Agency 21 GmbH", "Agency 21")):
            with self.subTest(name=name):
                self.assertIn(bare, EXPORT.company_terms(name))
                self.assertNotIn(bare.split()[0], EXPORT.company_terms(name))
                self.assertIn(bare, CHECK.bare_parts(name))
                self.assertNotIn(bare.split()[0], CHECK.bare_parts(name))

    # Until 2.11.0 (the last check of the fixes): "/" split the name also between two digits, so the
    # employer "24/7 Adatum Support Ltd" made "24" a private term and blocked the export on every "24 hours".
    def test_a_name_with_digits_around_a_slash_stays_whole(self):
        """'24/7 Adatum Support Ltd' is checked as written and without its form, never as '24' or '7'."""
        terms = EXPORT.company_terms("24/7 Adatum Support Ltd")
        self.assertIn("24/7 Adatum Support", terms)
        self.assertFalse({"24", "7"} & terms, terms)

    def test_the_brand_before_a_trailing_number(self):
        """'Contoso Bank 24' is also checked as 'Contoso Bank'; 'Proseware 365' names 'Proseware' as not checked."""
        unchecked = set()
        self.assertIn("Contoso Bank", EXPORT.company_terms("Contoso Bank 24", unchecked))
        terms = EXPORT.company_terms("Proseware 365", unchecked)
        self.assertEqual((terms, unchecked), ({"Proseware 365"}, {"Proseware"}))
        for name, brand in (("ТОВ «Контосо 24»", "Контосо"), ("Litware GmbH 2", "Litware")):
            with self.subTest(name=name):
                unchecked = set()
                EXPORT.company_terms(name, unchecked)
                self.assertEqual(unchecked, {brand})
        self.assertIn("Agency 1,5", EXPORT.company_terms("Agency 1,5"))
        self.assertNotIn("Agency 1", EXPORT.company_terms("Agency 1,5"))
        self.assertIn("Litware GmbH", EXPORT.company_terms("Litware GmbH 2"))      # the name as written, without its number
        self.assertIn("Fabrikam", EXPORT.company_terms("Fabrikam,7300"))           # a comma without a space still splits

    def test_a_word_that_is_also_a_form_stays_inside_a_name(self):
        """A form that only follows a name is not taken out of the middle of one ("Fly As One")."""
        self.assertIn("Fly As One", CHECK.bare_parts("Fly As One"))
        self.assertEqual(OUTBOX.company_key("Fly As One"), "flyasone")


if __name__ == "__main__":
    unittest.main()
