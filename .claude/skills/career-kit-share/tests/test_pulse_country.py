"""pulse.py names the country a search asked for in a long country list - whatever that
country is. No country is written into the script."""
import datetime as dt
import json
import re
import time
import unittest

from _kit import load, script

PULSE = script("career-job-hunt", "pulse.py")
EIGHT = ["es", "fr", "pt", "it", "gr", "mt", "cy", "ie"]
SIX = ["Spain", "France", "Portugal", "Italy", "Greece", "Malta"]


class SearchedCountry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pulse = load(PULSE, "kit_pulse_country")

    def himalayas(self, url, countries):
        answer = {"jobs": [{"title": "Product Designer", "companyName": "Contoso",
                            "guid": "https://himalayas.app/companies/contoso/jobs/product-designer",
                            "pubDate": int(time.time()), "locationRestrictions": countries}]}
        saved = self.pulse.fetch
        self.pulse.fetch = lambda *args, **kwargs: json.dumps(answer)
        try:
            cards, _, _ = self.pulse.read_himalayas(url, 72)
        finally:
            self.pulse.fetch = saved
        return cards[0]["where"]

    def freehire(self, url, countries):
        row = {"public_slug": "contoso-product-designer", "title": "Product Designer", "company": {"name": "Contoso"},
               "countries": countries, "posted_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        limit = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=72)
        return self.pulse.freehire_card(row, limit, url)["where"]

    def test_himalayas_names_the_country_of_the_search(self):
        """Himalayas: a list of more than four countries names the searched one first, any country."""
        base = "https://himalayas.app/jobs/api/search?q=designer&sort=recent"
        self.assertEqual(self.himalayas(base + "&country=Portugal", SIX), "Portugal and 6 countries")
        self.assertEqual(self.himalayas(base + "&country=portugal", SIX), "Portugal and 6 countries")
        self.assertEqual(self.himalayas(base + "&country=Canada", SIX), "6 countries")
        self.assertEqual(self.himalayas(base, SIX), "6 countries")
        self.assertEqual(self.himalayas(base + "&country=Portugal", SIX[:3]), "Spain, France, Portugal")
        self.assertEqual(self.himalayas(base + "&country=Portugal", []), "worldwide")

    def test_freehire_names_the_country_of_the_search(self):
        """freehire: a list of more than six countries names the searched one (repeated or comma-separated)."""
        base = "https://freehire.me/api/v1/jobs/search?category=design&work_mode=remote"
        self.assertEqual(self.freehire(base + "&countries=pt", EIGHT), "pt and 8 countries")
        self.assertEqual(self.freehire(base + "&countries=ca,pt", EIGHT), "pt and 8 countries")
        self.assertEqual(self.freehire(base + "&countries=ca&countries=pt", EIGHT), "pt and 8 countries")
        self.assertEqual(self.freehire(base + "&countries=ca", EIGHT), "8 countries")
        self.assertEqual(self.freehire(base + "&countries=pt", EIGHT[:3]), "es, fr, pt")

    def test_no_country_is_written_into_the_script(self):
        """The script compares no fixed country name or code with a country list."""
        source = PULSE.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"""["'](?:[A-Z][a-z]+|[a-z]{2})["']\s+in\s+countries""", source))


if __name__ == "__main__":
    unittest.main()
