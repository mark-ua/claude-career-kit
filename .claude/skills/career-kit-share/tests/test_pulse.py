"""pulse.py: the hourly check of feeds and watch-list boards prints only what history.py does not know.

No network: a small runner loads the script, replaces its fetch() by fixtures in the shapes that
career-job-hunt/references/sources.md documents and runs main(); addresses on 127.0.0.1 go to a
local http.server through the script's own fetch(). history.py is the kit's own (copied into the
test project) or a stand-in that answers from a table."""
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import http.server
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from _kit import SKILLS, child_env, load, run, script

PULSE = script("career-job-hunt", "pulse.py")
TEMPLATE = SKILLS / "career-setup" / "assets" / "candidate.template.md"
TRACKER_TEMPLATE = SKILLS / "career-apply" / "assets" / "tracker.template.md"

RUNNER = r'''
import importlib.util
import json
import os
import sys
import threading
import urllib.error

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("pulse_under_test", os.environ["PULSE_SCRIPT"])
pulse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pulse)
with open(os.environ["PULSE_FIXTURES"], encoding="utf-8") as f:
    FIXTURES = json.load(f)
LOCK, REAL = threading.Lock(), pulse.fetch


def fetch(url, headers=None, *more, **options):
    with LOCK, open(os.environ["PULSE_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"url": url, "headers": headers or {}}) + "\n")
    if url.startswith("http://127.0.0.1:"):
        return REAL(url, headers, *more, **options)
    answer = FIXTURES.get(url)
    if answer is None:
        raise urllib.error.URLError("no fixture for " + url)
    if isinstance(answer, dict):
        if "status" in answer:
            raise urllib.error.HTTPError(url, answer["status"], answer.get("reason", "Error"), {}, None)
        raise TimeoutError("timed out")
    return answer


for name, value in json.loads(os.environ.get("PULSE_SET") or "{}").items():
    setattr(pulse, name, value)
pulse.fetch = fetch
pulse.main()
'''

HISTORY_STAND_IN = r'''
import json
import os
import sys

table = json.loads(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "answers.json"), encoding="utf-8").read())
for card in json.loads(sys.stdin.read()):
    action, text = table.get(card["key"], ["new", ""])
    print(action + " | " + card["key"] + (" | " + text if text else ""))
'''


# ---------------------------------------------------------------- helpers

def ago(hours):
    return dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)


def rfc822(hours):
    return email.utils.format_datetime(ago(hours))


def iso_z(hours):
    return ago(hours).strftime("%Y-%m-%dT%H:%M:%SZ")


def rss(items):
    body = "".join("<item>" + "".join(f"<{name}>{html.escape(str(value))}</{name}>" for name, value in item.items())
                   + "</item>" for item in items)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>Jobs</title>{body}</channel></rss>'


def candidate(boards=(), feeds=(), title_words="Designer, UX", skip="Intern", watch=True):
    lines = ["# Candidate profile", "", "## Identity", "- Name: Jane Roe", "", "## Search preferences",
             "- Work format (remote / hybrid / on-site; relocation): remote"]
    if watch:
        lines.append(f"- Watch list (design teams worth watching): Title words: {title_words}. Key `web:<name>/<job id>`.")
        lines += [f"  - {board}" for board in boards]
    if feeds:
        lines.append("- Pulse: Feeds: " + ", ".join(f"`{feed}`" for feed in feeds)
                     + f". Skip titles with: {skip}. Notify from score 80.")
    lines += ["", "## Applications", "- Send e-mails from (address; never a work account): jane.roe@example.com", ""]
    return "\n".join(lines)


def tracker(active=(), found=(), closed=()):
    """tracker.md from the kit's template, with rows under its three marked tables."""
    rows, out, section = {"active": active, "found": found, "closed": closed}, [], None
    for line in TRACKER_TEMPLATE.read_text(encoding="utf-8").splitlines():
        out.append(line)
        if "tracker:" in line and line.lstrip().startswith("<!--"):
            section = line.split("tracker:")[1].split()[0]
        elif line.startswith("|---") and section:
            out += list(rows[section])
            section = None
    return "\n".join(out) + "\n"


def tagged(output, tag):
    """The cells of each card line that starts with the tag."""
    return [line.split(" | ") for line in output.splitlines() if line.startswith(tag + " | ")]


def keys(output, tag="NEW"):
    return sorted(cells[1] for cells in tagged(output, tag))


def summary(output):
    return output.splitlines()[0] if output else ""


def attention(output):
    return [line for line in output.splitlines() if line.startswith("attention:")]


def notes(output):
    return [line for line in output.splitlines() if line.startswith("note:")]


def local_minute(stamp):
    """The aware datetime of a 'published' cell (local time, minutes) - compared as an instant."""
    return dt.datetime.fromisoformat(stamp)


def load_pulse():
    """The script as a module; it reconfigures the output streams on import, so they are put back."""
    streams = [(s, getattr(s, "encoding", None), getattr(s, "errors", None)) for s in (sys.stdout, sys.stderr)]
    try:
        return load(PULSE, "pulse_under_test")
    finally:
        for stream, encoding, errors in streams:
            try:
                stream.reconfigure(encoding=encoding, errors=errors)
            except (AttributeError, ValueError, LookupError, TypeError):
                pass


# ---------------------------------------------------------------- fixtures (references/sources.md)

def ashby(slug="northwind", jobs=None):
    jobs = jobs if jobs is not None else [
        {"id": "a1b2", "title": "Senior Product Designer", "location": "Lisbon", "secondaryLocations": [{"location": "Porto"}],
         "isRemote": True, "publishedAt": iso_z(900), "jobUrl": f"https://jobs.ashbyhq.com/{slug}/a1b2",
         "descriptionPlain": "Design the product.\nRun user interviews."},
        {"id": "c3d4", "title": "Backend Developer", "location": "Berlin", "secondaryLocations": [], "isRemote": False,
         "publishedAt": iso_z(10), "jobUrl": f"https://jobs.ashbyhq.com/{slug}/c3d4", "descriptionPlain": "Write services."}]
    return {f"https://api.ashbyhq.com/posting-api/job-board/{slug}": json.dumps({"jobs": jobs})}


def ashby_titles(titles, slug="northwind", text="Text."):
    return ashby(slug, [{"id": f"j{n}", "title": title, "location": "Remote", "isRemote": True, "publishedAt": iso_z(5),
                         "jobUrl": f"https://jobs.ashbyhq.com/{slug}/j{n}", "descriptionPlain": text}
                        for n, title in enumerate(titles)])


def lever(slug="contoso", host="api.lever.co"):
    return {f"https://{host}/v0/postings/{slug}?mode=json": json.dumps([
        {"id": "lev-1", "text": "Motion Designer", "hostedUrl": f"https://jobs.lever.co/{slug}/lev-1",
         "categories": {"location": "Remote", "allLocations": ["Remote", "Madrid"]}, "workplaceType": "remote",
         "createdAt": 1765000000000, "descriptionPlain": "Animate the interface.",
         "lists": [{"text": "Requirements", "content": "<li>Figma</li><li>After Effects</li>"}],
         "additionalPlain": "We are Contoso."},
        {"id": "lev-2", "text": "Account Executive", "hostedUrl": f"https://jobs.lever.co/{slug}/lev-2",
         "categories": {"location": "London"}, "createdAt": 1765000000000, "descriptionPlain": "Sell."}])}


def greenhouse(slug="fabrikam"):
    base, page = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", f"https://job-boards.greenhouse.io/{slug}/jobs"
    return {base: json.dumps({"jobs": [
        {"id": 5001, "title": "Product Designer", "absolute_url": f"{page}/5001", "location": {"name": "Remote - Europe"},
         "first_published": "2026-01-15T09:00:00-05:00", "updated_at": "2026-11-30T09:00:00-05:00"},
        {"id": 5002, "title": "Junior UX Researcher", "absolute_url": f"{page}/5002", "location": {"name": "Remote - Portugal"},
         "first_published": "2026-11-30T09:00:00-05:00", "updated_at": "2026-11-30T09:00:00-05:00"},
        {"id": 5003, "title": "Staff Accountant", "absolute_url": f"{page}/5003", "location": {"name": "Austin"},
         "first_published": "2026-11-30T09:00:00-05:00", "updated_at": "2026-11-30T09:00:00-05:00"}]}),
        f"{base}/5001": json.dumps({"id": 5001, "content": html.escape("<p>Design &amp; prototype the web app.</p><ul><li>3 years</li></ul>")}),
        f"{base}/5002": json.dumps({"id": 5002, "content": html.escape("<p>User interviews before releases.</p>")})}


def workable(slug="adatum", places=(("Madrid", "Spain"), ("Lisbon", "Portugal"))):
    row = {"shortcode": "W1", "title": "Lead UX Designer", "telecommuting": True, "published_on": "2026-11-20"}
    return {f"https://apply.workable.com/api/v1/widget/accounts/{slug}": json.dumps({"name": "Adatum", "jobs": [
        {**row, "country": country, "city": city, "locations": [{"country": country, "city": city}]} for city, country in places]
        + [{"shortcode": "W2", "title": "Office Manager", "telecommuting": False, "published_on": "2026-11-20",
            "country": "Spain", "city": "Madrid", "locations": [{"country": "Spain", "city": "Madrid"}]}]}),
        f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/W1": json.dumps({
            "description": "<p>Lead the design team.</p>", "requirements": "<ul><li>5 years</li></ul>", "benefits": "<p>Paid leave</p>",
            "locations": [{"city": city, "country": country} for city, country in places]})}


def recruitee(slug="tailspin", description="<p>Design new features.</p>"):
    return {f"https://{slug}.recruitee.com/api/offers/": json.dumps({"offers": [
        {"id": 701, "title": "UX Designer", "careers_url": f"https://{slug}.recruitee.com/o/ux-designer",
         "location": "Amsterdam", "remote": True, "published_at": "2026-11-25 09:31:12 UTC",
         "description": description, "requirements": "<p>Figma</p>"},
        {"id": 702, "title": "Recruiter", "careers_url": f"https://{slug}.recruitee.com/o/recruiter",
         "location": "Amsterdam", "remote": False, "published_at": "2026-11-25 09:31:12 UTC",
         "description": "<p>Hire.</p>", "requirements": ""}]})}


def personio(slug="wingtip"):
    return {f"https://{slug}.jobs.personio.de/xml": """<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
 <position>
  <id>801</id><office>Munich</office>
  <additionalOffices><office>Vienna</office></additionalOffices>
  <name>UX Designer (m/f/d)</name>
  <jobDescriptions>
   <jobDescription><name>Your tasks</name><value><![CDATA[<p>Design the shop.</p><ul><li>Draw wireframes</li></ul>]]></value></jobDescription>
   <jobDescription><name>Your profile</name><value><![CDATA[<p>German B2</p>]]></value></jobDescription>
  </jobDescriptions>
  <createdAt>2026-11-28T08:00:00+00:00</createdAt>
 </position>
 <position>
  <id>802</id><office>Munich</office><name>Werkstudent Marketing</name>
  <jobDescriptions/><createdAt>2026-11-28T08:00:00+00:00</createdAt>
 </position>
</workzag-jobs>"""}


def hibob(slug="litware"):
    return {f"https://{slug}.careers.hibob.com/api/job-ad": json.dumps({"jobAdDetails": [
        {"id": "hb-1", "title": "UX Researcher", "site": "Lisbon", "country": "Portugal", "employmentType": "Full time",
         "publishedAt": "2026-12-01T10:00:00Z", "description": "<p>Analyse user needs.</p>",
         "responsibilities": "<p>Report findings.</p>", "requirements": "<p>Survey design</p>"},
        {"id": "hb-2", "title": "Data Analyst", "site": "Lisbon", "country": "Portugal", "publishedAt": "2026-12-01T10:00:00Z",
         "description": "", "responsibilities": "", "requirements": ""}]})}


def screenloop(slug="proseware"):
    def page(data):                                       # the page carries HTML-escaped JSON
        return f'<html><body><div data-page="{html.escape(json.dumps(data, separators=(",", ":")))}"></div></body></html>'
    posts = [{"id": 31, "name": "Product Designer", "location": {"name": "Remote"}, "job": {"id": 9, "name": "internal"},
              "department": {"id": 2, "name": "Engineering"}},
             {"id": 32, "name": "Sales Manager", "location": {"name": "London"}, "job": {"id": 10}, "department": {"id": 3}}]
    return {f"https://app.screenloop.com/careers/{slug}": page({"company": {"name": "Proseware"}, "jobPosts": posts}),
            f"https://app.screenloop.com/careers/{slug}/job_posts/31":
                page({"jobPost": {"id": 31, "name": "Product Designer", "description": "<p>Sketch ideas and try them out.</p>"}})}


def smartrecruiters_page(company, offset, count, total, only="", every=250):
    rows = [{"id": f"{offset + n:06d}", "name": "Product Designer" if (offset + n) % every == 0 else "Driver",
             "releasedDate": "2026-11-30T10:15:30.000Z",
             "location": {"fullLocation": "Lisbon, Portugal", "city": "Lisbon", "country": "pt", "remote": True}}
            for n in range(count)]
    return {f"https://api.smartrecruiters.com/v1/companies/{company}/postings?limit=100&offset={offset}{only}":
            json.dumps({"offset": offset, "limit": 100, "totalFound": total, "content": rows})}


def smartrecruiters_text(company, job_id):
    return {f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{job_id}": json.dumps({"jobAd": {"sections": {
        "jobDescription": {"title": "Job Description", "text": "<p>Design payment flows.</p>"},
        "qualifications": {"title": "Qualifications", "text": "<ul><li>Design systems</li></ul>"},
        "additionalInformation": {"title": "Additional Information", "text": "<p>Remote.</p>"}}}})}


def teamtailor(host="fourthcoffee.teamtailor.com"):
    return {f"https://{host}/jobs.rss": f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Jobs</title>
<item><title>Design Lead</title><link>https://{host}/jobs/4401-design-lead</link>
<pubDate>{rfc822(900)}</pubDate><remoteStatus>fully</remoteStatus><guid>g-4401</guid>
<tt:locations><tt:location><tt:name>Stockholm</tt:name></tt:location><tt:location><tt:name>Lisbon</tt:name></tt:location></tt:locations>
<description>&lt;p&gt;Design coffee machines.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Embedded UI&lt;/li&gt;&lt;/ul&gt;</description></item>
<item><title>Barista</title><link>https://{host}/jobs/4402-barista</link><pubDate>{rfc822(900)}</pubDate>
<remoteStatus>none</remoteStatus><guid>g-4402</guid><description>&lt;p&gt;Coffee.&lt;/p&gt;</description></item>
</channel></rss>"""}


def breezy(slug="woodgrove"):
    return {f"https://{slug}.breezy.hr/json": json.dumps([
        {"id": "bz1", "name": "UX Designer", "url": f"https://{slug}.breezy.hr/p/bz1-ux-designer",
         "locations": [{"city": "Tallinn", "country": {"name": "Estonia"}, "is_remote": True}],
         "published_date": "2026-12-02T12:00:00.000Z"},
        {"id": "bz2", "name": "Teller", "url": f"https://{slug}.breezy.hr/p/bz2-teller",
         "locations": [{"city": "Riga", "country": {"name": "Latvia"}, "is_remote": False}],
         "published_date": "2026-12-02T12:00:00.000Z"}])}


def comeet(slug="alpine/12.345"):
    posts = [{"uid": "C1.001", "name": "Product Designer", "url_active_page": f"https://www.comeet.com/jobs/{slug}/product-designer/C1.001",
              "location": {"name": "Tel Aviv HQ", "city": "Tel Aviv", "country": "IL"}, "workplace_type": "Hybrid",
              "time_updated": "2026-12-03T07:00:00Z",
              "custom_fields": {"details": [{"name": "Description", "value": "<p>Design skis.</p>"},
                                            {"name": "Requirements", "value": "<ul><li>Figma</li></ul>"}]}},
             {"uid": "C1.002", "name": "Ski Instructor", "url_active_page": f"https://www.comeet.com/jobs/{slug}/ski/C1.002",
              "location": {"name": "Alps"}, "time_updated": "2026-12-03T07:00:00Z", "custom_fields": {"details": []}}]
    return {f"https://www.comeet.com/jobs/{slug}":
            f"<html><script>var COMPANY_DATA = {{}};\nCOMPANY_POSITIONS_DATA = {json.dumps(posts)};\nvar X = 1;</script></html>"}


def bamboohr(slug="bluebird"):
    return {f"https://{slug}.bamboohr.com/careers/list": json.dumps({"meta": {"totalCount": 3}, "result": [
        {"id": "41", "jobOpeningName": "Product Designer", "departmentLabel": "Engineering", "employmentStatusLabel": "Full-Time",
         "location": {"city": "Lisbon", "state": None}, "atsLocation": {"country": "Portugal", "state": None, "city": "Lisbon"},
         "isRemote": True},
        {"id": "42", "jobOpeningName": "Senior UX Designer", "employmentStatusLabel": "Contract",
         "location": {"city": "Austin", "state": "Texas"}, "atsLocation": {"country": "United States"}, "isRemote": None},
        {"id": "43", "jobOpeningName": "Payroll Specialist", "employmentStatusLabel": "Full-Time",
         "location": {"city": "Austin", "state": "Texas"}, "atsLocation": {"country": "United States"}, "isRemote": False}]})}


def rippling_job(slug, n, title="Product Designer"):
    return {"id": f"rp-{n}", "name": title, "url": f"https://ats.rippling.com/{slug}/jobs/rp-{n}",
            "department": {"name": "Engineering"},
            "locations": [{"name": "Remote (Portugal)", "country": "Portugal", "workplaceType": "REMOTE"}, "Madrid, Spain"]}


def rippling(slug="tailwind", pages=((0, 1),), first=None, titles=None):
    """pages: the job numbers of each page; first: how the board counts pages (0 or 1) - its first page is also at
    ?page=<first>; titles: {job number: title} for jobs that are not "Product Designer"."""
    base, answers = f"https://ats.rippling.com/api/v2/board/{slug}/jobs", {}
    for n, ids in enumerate(pages):
        number = n + (first or 0)
        answer = json.dumps({"items": [rippling_job(slug, i, (titles or {}).get(i, "Product Designer")) for i in ids],
                             "page": number, "pageSize": 2, "totalItems": sum(len(p) for p in pages), "totalPages": len(pages)})
        answers[f"{base}?page={number}"] = answer
        if n == 0:
            answers[base] = answer
    if first is not None:                                 # past the last page: no items
        answers[f"{base}?page={len(pages) + first}"] = json.dumps({"items": [], "totalPages": len(pages)})
    return answers


def pinpoint(slug="wideworld"):
    page = f"https://{slug}.pinpointhq.com/en/postings"
    return {f"https://{slug}.pinpointhq.com/postings.json": json.dumps({"data": [
        {"id": "pp1", "title": "UX Researcher", "url": f"{page}/pp1", "location": {"city": "London", "name": "London, United Kingdom"},
         "workplace_type": "hybrid", "employment_type": "full_time", "description": "<p>Study every release.</p>",
         "key_responsibilities": "<ul><li>Plan studies</li><li>Report findings</li></ul>",
         "skills_knowledge_expertise": "<p>Figma &amp; Miro</p>", "benefits": "<p>Pension</p>"},
        {"id": "pp2", "title": "UX Designer", "url": f"{page}/pp2", "location": {"city": "Lisbon", "name": "Remote"},
         "workplace_type": "remote", "description": "", "key_responsibilities": None},
        {"id": "pp3", "title": "Account Manager", "url": f"{page}/pp3", "location": {"city": "London", "name": "London"},
         "workplace_type": "onsite", "description": "<p>Sell.</p>"}]})}


def telegram_post(channel, post_id, body, hours=1.0, service=False):
    kind = "tgme_widget_message text_not_supported_wrap service_message" if service else "tgme_widget_message"
    return (f'<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="{kind} js-widget_message" '
            f'data-post="{channel}/{post_id}" data-view="x"><div class="tgme_widget_message_bubble">'
            f'<div class="tgme_widget_message_author accent_color"><a class="tgme_widget_message_owner_name" '
            f'href="https://t.me/{channel}"><span dir="auto">Jobs</span></a></div>'
            f'<div class="tgme_widget_message_text js-message_text" dir="auto">{body}</div>'
            f'<div class="tgme_widget_message_footer compact js-message_footer"><div class="tgme_widget_message_info">'
            f'<span class="tgme_widget_message_views">1.2K</span><span class="tgme_widget_message_meta">'
            f'<a class="tgme_widget_message_date" href="https://t.me/{channel}/{post_id}">'
            f'<time datetime="{ago(hours).isoformat(timespec="seconds")}" class="time">10:00</time></a></span></div></div>'
            f'</div></div></div>')


def telegram_page(*posts):
    return ('<!DOCTYPE html><html><head><title>Jobs</title></head><body><section class="tgme_channel_history js-message_history">'
            + "".join(posts) + "</section></body></html>")


class Site:
    """A local http.server on 127.0.0.1. routes: [(path prefix, answer)]; an answer may set status,
    headers, body, pause (seconds between single bytes) and hold (seconds to keep a short answer open)."""

    def __init__(self, routes):
        site = self
        self.routes, self.requests, self.stop = routes, [], threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                site.requests.append((self.path, {name.lower(): value for name, value in self.headers.items()}))
                answer = next((a for prefix, a in site.routes if self.path.startswith(prefix)), None)
                if answer is None:
                    self.send_error(404)
                    return
                body = answer.get("body", b"")
                self.send_response(answer.get("status", 200))
                for name, value in answer.get("headers", {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body) + (100 if answer.get("hold") else 0)))
                self.end_headers()
                try:
                    if answer.get("pause"):
                        for n in range(len(body)):
                            self.wfile.write(body[n:n + 1])
                            self.wfile.flush()
                            if site.stop.wait(answer["pause"]):
                                return
                    else:
                        self.wfile.write(body)
                        self.wfile.flush()
                        site.stop.wait(answer.get("hold", 0))
                except OSError:
                    pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()


class PulseCase(unittest.TestCase):
    """A temporary project: career/candidate.md, career/job-search/ and a history.py - the kit's own
    (real_history) or a stand-in that answers "new" unless self.answer() says otherwise."""
    real_history = False

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        self.root = self.tmp / "proj"
        self.search = self.root / "career" / "job-search"
        self.search.mkdir(parents=True)
        self.state = self.search / "pulse-state.json"
        self.history = self.root / ".claude" / "skills" / "career-apply" / "scripts" / "history.py"
        if self.real_history:
            for skill in ("career-apply", "career-resume-tailor"):     # history.py imports from both
                shutil.copytree(SKILLS / skill, self.root / ".claude" / "skills" / skill,
                                ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        else:
            self.history.parent.mkdir(parents=True)
            self.answer({})
        self.runner = self.tmp / "runner.py"
        self.runner.write_text(RUNNER, encoding="utf-8")
        self.cards_file = self.tmp / "out" / "cards.json"
        self.cards_file.parent.mkdir()
        self.fixtures, self.log = {}, self.tmp / "requests.log"
        self.write_candidate(candidate())

    # -- the project's files
    def write_candidate(self, text, newline=None):
        with open(self.root / "career" / "candidate.md", "w", encoding="utf-8", newline=newline) as f:
            f.write(text)

    def write_seen(self, entries):
        (self.search / "seen.json").write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    def write_tracker(self, **rows):
        folder = self.root / "career" / "applications"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "tracker.md").write_text(tracker(**rows), encoding="utf-8")

    def answer(self, answers=None, code=None):
        """The stand-in history.py: {key: [action, text]}, or other code."""
        self.history.write_text(code if code is not None else HISTORY_STAND_IN, encoding="utf-8")
        (self.history.parent / "answers.json").write_text(json.dumps(answers or {}), encoding="utf-8")

    def site(self, routes):
        site = Site(routes)
        self.addCleanup(site.close)
        return site

    # -- running
    def env(self, log=None, constants=None, **more):
        fixtures = self.tmp / "fixtures.json"
        fixtures.write_text(json.dumps(self.fixtures), encoding="utf-8")
        return child_env(PULSE_SCRIPT=PULSE, PULSE_FIXTURES=fixtures, PULSE_LOG=log or self.log,
                         PULSE_SET=json.dumps(constants or {}), **more)

    def pulse(self, *args, stub=True, constants=None, cwd=None, env=None):
        """Run the script from the project root; stub=True answers its fetch() from self.fixtures."""
        if self.log.exists():
            self.log.unlink()
        return run(self.runner if stub else PULSE, *args, cwd=cwd or self.root,
                   env=env or self.env(constants=constants), timeout=120)

    def ok(self, *args, **how):
        done = self.pulse(*args, **how)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        return done.stdout

    def requested(self):
        if not self.log.exists():
            return []
        return [json.loads(line)["url"] for line in self.log.read_text(encoding="utf-8").splitlines()]

    def cards(self, path=None):
        return {card["key"]: card for card in json.loads((path or self.cards_file).read_text(encoding="utf-8"))}

    def board(self, line, fixtures, *args, title_words="Designer, UX, Design Lead"):
        """One watch-list board: the output and its cards by key after a run with --cards."""
        self.write_candidate(candidate([line], title_words=title_words))
        self.fixtures.update(fixtures)
        output = self.ok("--no-feeds", "--no-state", "--cards", self.cards_file, *args)
        self.assertEqual(attention(output), [])
        return output, self.cards()


# ---------------------------------------------------------------- candidate.md

class CandidateFile(PulseCase):

    def test_entries_in_the_template_shape(self):
        """The Watch list and Pulse entries written as the template shows give boards, title words, feeds and skip words."""
        feed = "https://jobs.dou.ua/vacancies/feeds/?category=Design"
        self.write_candidate(candidate(["northwind | Ashby `northwind` | hires in Portugal"], [feed]))
        self.fixtures = {**ashby(), feed: rss([
            {"title": "Product Designer в Contoso", "link": "https://jobs.dou.ua/companies/contoso/vacancies/300001/", "pubDate": rfc822(2)},
            {"title": "Design Intern в Contoso", "link": "https://jobs.dou.ua/companies/contoso/vacancies/300002/", "pubDate": rfc822(2)}])}
        output = self.ok("--no-state")
        self.assertEqual(keys(output), ["dou:300001", "web:northwind/a1b2"])
        self.assertIn("feeds: jobs.dou.ua 1/2", summary(output))
        self.assertIn("watch list: 1 boards, 2 open jobs", summary(output))
        self.assertEqual(attention(output) + notes(output), [])
        self.assertEqual(sorted(self.requested()), sorted([feed, "https://api.ashbyhq.com/posting-api/job-board/northwind"]))

    def test_examples_in_the_template_stay_inactive(self):
        """The examples inside the comment of candidate.template.md are not read as entries: nothing is fetched."""
        self.write_candidate(TEMPLATE.read_text(encoding="utf-8"))
        output = self.ok("--no-state")
        self.assertEqual(self.requested(), [])
        self.assertIn("NOTHING NEW", output.splitlines())
        self.assertTrue(any("no '- Pulse' entry" in line for line in attention(output)), output)
        self.assertTrue(any("no Watch list" in line for line in notes(output)), output)

    def test_hand_edited_file(self):
        """CRLF, a BOM, '*' bullets, bold labels, extra spaces, a tab and a blank line in the list do not hide the entries."""
        feed = "https://feeds.example/jobs.rss"
        text = ("\ufeff# Профіль\r\n\r\n## Параметри пошуку\r\n"
                "*   **Watch list** (дизайн-команди, за якими стежу):  **Title words:**  Designer ,  Дизайнер. Key `web:<name>/<job id>`.\r\n"
                "\r\n"
                "\t* northwind |  **Ashby**   `northwind`  | наймають дизайнерів\r\n"
                "    -   contoso   | Lever `contoso` |\r\n"
                f"* **Pulse:** Feeds: `{feed}`. **Skip titles with:** Стажер,  Intern. Notify from score 80.\r\n"
                "\r\n## Заявки\r\n- x\r\n")
        self.write_candidate(text, newline="")
        self.fixtures = {**ashby_titles(["Дизайнер інтерфейсів", "Product Designer", "Бухгалтер"]), **lever(),
                         feed: rss([{"title": "Стажер UX", "link": "https://feeds.example/1", "pubDate": rfc822(1)},
                                    {"title": "Middle UX Designer", "link": "https://feeds.example/2", "pubDate": rfc822(1)}])}
        output = self.ok("--no-state")
        self.assertEqual(keys(output), ["feed:https://feeds.example/2", "web:contoso/lev-1", "web:northwind/j0", "web:northwind/j1"])
        self.assertEqual(attention(output) + notes(output), [])

    def test_missing_candidate_or_history(self):
        """Exit code 2 and no request when candidate.md or history.py is missing."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        for missing in (self.root / "career" / "candidate.md", self.history):
            with self.subTest(missing=missing.name):
                kept = missing.read_bytes()
                missing.unlink()
                done = self.pulse("--no-state")
                missing.write_bytes(kept)
                self.assertEqual(done.returncode, 2)
                self.assertIn("not found", done.stderr)
                self.assertEqual((done.stdout, self.requested()), ("", []))

    def test_project_option(self):
        """--project names the project root when the script is started from another folder."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        output = self.ok("--project", self.root, "--no-feeds", "--no-state", cwd=self.tmp)
        self.assertEqual(keys(output), ["web:northwind/a1b2"])

    def test_watch_list_without_title_words(self):
        """A Watch list that gives no 'Title words' is an attention line and none of its boards is read."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]).replace(": Title words: Designer, UX.", ":"))
        self.fixtures = ashby()
        output = self.ok("--no-state", "--no-feeds")
        self.assertEqual(self.requested(), [])
        self.assertTrue(any("Title words" in line for line in attention(output)), output)

    def test_board_of_another_system_is_a_note(self):
        """A watch-list board of a system the pulse does not read is left to the full runs in a 'note:' line."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x", "bluebird | Workday `bluebird/wd3/careers` | y",
                                        "owl | Own careers page | z"]))
        self.fixtures = ashby()
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(self.requested(), ["https://api.ashbyhq.com/posting-api/job-board/northwind"])
        self.assertEqual(notes(output), ["note: bluebird: workday board - left to the full runs",
                                         "note: owl: own board - left to the full runs"])
        self.assertIn("watch list: 1 boards", summary(output))

    def test_no_pulse_entry(self):
        """Without a Pulse entry an attention line says that feeds are not read; --no-feeds leaves that line out."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        output = self.ok("--no-state")
        self.assertTrue(any("no '- Pulse' entry" in line for line in attention(output)), output)
        self.assertEqual(keys(output), ["web:northwind/a1b2"])
        self.assertEqual(attention(self.ok("--no-state", "--no-feeds")), [])

    def test_pulse_entry_without_a_feed(self):
        """A Pulse entry whose address is not in backticks names no feed: an attention line says so."""
        feed = "https://feeds.example/jobs.rss"
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"], [feed]).replace(f"`{feed}`", feed))
        self.fixtures = ashby()
        output = self.ok("--no-state")
        self.assertTrue(any("names no feed" in line for line in attention(output)), output)
        self.assertNotIn(feed, self.requested())

    def test_pulse_entry_over_several_lines(self):
        """A Pulse entry with its feeds and skip words on indented lines below it is read as one entry."""
        feed = "https://feeds.example/jobs.rss"
        text = candidate(watch=False).replace(
            "## Applications", f"- Pulse:\n  - Feeds: `{feed}`\n  - Skip titles with: Intern, Lead.\n  - Notify from score 80.\n\n## Applications")
        self.write_candidate(text)
        self.fixtures = {feed: rss([{"title": title, "link": f"https://feeds.example/{n}", "pubDate": rfc822(1)}
                                    for n, title in enumerate(["Design Intern", "Lead Designer", "Product Designer"])])}
        output = self.ok("--no-state")
        self.assertEqual([cells[2] for cells in tagged(output, "NEW")], ["Product Designer"])


# ---------------------------------------------------------------- feeds

class Feeds(PulseCase):

    def feed(self, address, body, *args, **how):
        self.write_candidate(candidate(feeds=[address], **how))
        self.fixtures[address] = body
        output = self.ok("--no-state", "--cards", self.cards_file, *args)
        return output, self.cards()

    def test_dou_feed(self):
        """A DOU item becomes dou:<id> with title, company and place split from '<title> в <company>, ...' and a clean link."""
        address = "https://jobs.dou.ua/vacancies/feeds/?category=Design&remote"
        output, cards = self.feed(address, rss([
            {"title": "Senior Product Designer в Northwind, $2500–3200, віддалено",
             "link": "https://jobs.dou.ua/companies/northwind/vacancies/300001/?utm_source=jobsrss",
             "pubDate": rfc822(5), "description": "<p>Дизайн веб-застосунку.</p><ul><li>Figma</li></ul>"},
            {"title": "Дизайнер в команду в Fabrikam Labs", "link": "https://jobs.dou.ua/companies/fabrikam-labs/vacancies/300002/",
             "pubDate": rfc822(6), "description": "<p>x</p>"}]))
        self.assertEqual(keys(output), ["dou:300001", "dou:300002"])
        card = cards["dou:300001"]
        self.assertEqual((card["title"], card["company"], card["where"]), ("Senior Product Designer", "Northwind", "$2500–3200, віддалено"))
        self.assertEqual(card["url"], "https://jobs.dou.ua/companies/northwind/vacancies/300001/")
        self.assertEqual(card["text"], "Дизайн веб-застосунку.\nFigma")
        self.assertEqual((cards["dou:300002"]["title"], cards["dou:300002"]["company"]), ("Дизайнер в команду", "Fabrikam Labs"))
        self.assertEqual(self.requested(), [address])
        self.assertEqual(len(tagged(output, "NEW")[0]), 7)     # TAG | key | title | company | published | url | where

    def test_djinni_feed(self):
        """A Djinni item becomes djinni:<id> without a company ('?'); the full text goes to the cards file."""
        address = "https://djinni.co/jobs/rss/?primary_keyword=Design"
        output, cards = self.feed(address, rss([{"title": "Product Designer", "category": "Design", "pubDate": rfc822(2),
                                                 "link": "https://djinni.co/jobs/700001-product-designer/",
                                                 "description": "<p>Figma &amp; Framer.</p>"}]))
        self.assertEqual(keys(output), ["djinni:700001"])
        self.assertEqual(tagged(output, "NEW")[0][3], "?")
        self.assertEqual(cards["djinni:700001"]["text"], "Figma & Framer.")
        self.assertEqual([line for line in attention(output) if line.startswith("attention: feed")], [])

    def test_unknown_djinni_category_is_reported(self):
        """When a Djinni feed ignores primary_keyword (its items carry other categories), an attention line says so."""
        address = "https://djinni.co/jobs/rss/?primary_keyword=Product%20Design"
        output, _ = self.feed(address, rss([{"title": "PHP Developer", "category": "PHP", "pubDate": rfc822(2),
                                             "link": "https://djinni.co/jobs/700002-php-developer/"}]))
        self.assertTrue(any("ignored primary_keyword=Product Design" in line for line in attention(output)), output)

    def test_window_of_72_hours(self):
        """Feeds keep items published within 72 hours in every date format, in any zone; an undated item is kept."""
        east, west = dt.timezone(dt.timedelta(hours=14)), dt.timezone(dt.timedelta(hours=-11))   # other calendar days than UTC
        formats = {
            "rfc east": lambda t: email.utils.format_datetime(t.astimezone(east)),
            "rfc west": lambda t: email.utils.format_datetime(t.astimezone(west)),
            "rfc gmt": lambda t: email.utils.format_datetime(t, usegmt=True),
            "rfc no zone": lambda t: email.utils.format_datetime(t).rsplit(" ", 1)[0],
            "iso z": lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "iso millis": lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.123Z"),
            "iso offset": lambda t: t.astimezone(east).isoformat(timespec="seconds")}
        items = [{"title": f"Designer {name} {hours}", "link": f"https://feeds.example/{name.replace(' ', '-')}/{hours}",
                  "pubDate": write(ago(hours))} for name, write in formats.items() for hours in (71, 73)]
        items += [{"title": "Designer undated", "link": "https://feeds.example/undated"},
                  {"title": "Designer odd date", "link": "https://feeds.example/odd", "pubDate": "soon"}]
        output, cards = self.feed("https://feeds.example/jobs.rss", rss(items))
        self.assertEqual(sorted(card["title"] for card in cards.values()),
                         sorted([f"Designer {name} 71" for name in formats] + ["Designer undated", "Designer odd date"]))
        self.assertIn("feeds: feeds.example 9/16", summary(output))
        published = local_minute(cards["feed:https://feeds.example/rfc-east/71"]["published"])
        self.assertLess(abs((published - ago(71)).total_seconds()), 120)

    def test_hours_option(self):
        """--hours changes the window of the feeds."""
        address = "https://feeds.example/jobs.rss"
        self.write_candidate(candidate(feeds=[address]))
        self.fixtures[address] = rss([{"title": f"Designer {hours}", "link": f"https://feeds.example/{hours}", "pubDate": rfc822(hours)}
                                      for hours in (2, 30, 100)])
        self.assertEqual(len(keys(self.ok("--no-state"))), 2)
        self.assertEqual(len(keys(self.ok("--no-state", "--hours", "120"))), 3)
        self.assertEqual(len(keys(self.ok("--no-state", "--hours", "6"))), 1)

    def test_skip_words(self):
        """RSS cards lose the titles with a 'Skip titles with' word - a whole word, in any case - and nothing else."""
        items = [{"title": title, "link": f"https://feeds.example/{n}", "pubDate": rfc822(1)} for n, title in enumerate(
            ["DESIGNER INTERN", "Trainee Designer", "Internal Tools Designer", "Chef", "UX Designer (intern)", "Стажер дизайнер"])]
        _, cards = self.feed("https://feeds.example/jobs.rss", rss(items), skip="Intern, Trainee, стажер")
        self.assertEqual(sorted(card["title"] for card in cards.values()), ["Chef", "Internal Tools Designer"])

    def test_himalayas_search(self):
        """Himalayas: key himalayas:<companySlug>/<jobSlug>, pubDate in seconds or milliseconds, 72 hours, fitting titles only."""
        address = "https://himalayas.app/jobs/api/search?q=designer&country=Portugal&sort=recent"
        now = time.time()

        def row(title, company, slug, age_hours, **more):
            return {"title": title, "companyName": company, "locationRestrictions": [], "pubDate": int(now - age_hours * 3600),
                    "guid": f"https://himalayas.app/companies/{company.lower()}/jobs/{slug}", **more}
        output, cards = self.feed(address, json.dumps({"jobs": [
            row("Senior Product Designer", "Northwind", "senior-product-designer", 1, locationRestrictions=["Portugal", "Spain"],
                minSalary=42000, maxSalary=56000, currency="EUR", applicationLink="https://northwind.example/apply/1",
                excerpt="Short", description="<p>Long text</p>"),
            row("Lead UX Designer", "Contoso", "lead-ux-designer", 2, pubDate=int((now - 7200) * 1000)),
            row("Product Designer", "Fabrikam", "design-old", 80),
            row("UX Researcher", "Fabrikam", "design-old-ms", 80, pubDate=int((now - 80 * 3600) * 1000)),
            row("Marketing Manager", "Adatum", "marketing-manager", 1),
            row("UX Intern", "Adatum", "ux-intern", 1)]}))
        self.assertEqual(keys(output), ["himalayas:contoso/lead-ux-designer", "himalayas:northwind/senior-product-designer"])
        card = cards["himalayas:northwind/senior-product-designer"]
        self.assertEqual(card["url"], "https://himalayas.app/companies/northwind/jobs/senior-product-designer")
        self.assertEqual((card["company"], card["text"]), ("Northwind", "Long text"))
        self.assertIn("Portugal, Spain", card["where"])
        self.assertIn("42000-56000 EUR", card["where"])
        self.assertLess(abs((local_minute(cards["himalayas:contoso/lead-ux-designer"]["published"]) - ago(2)).total_seconds()), 120)
        self.assertIn("himalayas.app 2/6", summary(output))

    def test_freehire_search(self):
        """freehire: key freehire:<public_slug> or the job's own board key, the employer's link, never the /go/ redirect."""
        address = "https://freehire.me/api/v1/agent/jobs/search?category=design&countries=pt&work_mode=remote&limit=100"

        def row(slug, title, source, external_id, **more):
            return {"public_slug": slug, "title": title, "company": {"name": "Litware"}, "countries": ["pt", "es"],
                    "work_mode": "remote", "posted_at": iso_z(5), "source": source, "external_id": external_id,
                    "apply_url": f"https://freehire.me/api/v1/go/{slug}", "url": "", **more}
        output, cards = self.feed(address, json.dumps({"data": [
            row("design-litware-1", "Product Designer", "greenhouse", "litware:4455", description="The full text",
                reality={"class": "fresh", "repost_count": 3, "fake_freshness": True}),
            row("design-dou-1", "Designer (from DOU)", "dou", "300001"),
            row("design-li-1", "Designer (from LinkedIn)", "linkedin", "4123456789"),
            row("design-him-1", "Designer (from Himalayas)", "himalayas",
                "himalayas:https://himalayas.app/companies/northwind/jobs/designer-1"),
            row("design-old-1", "Product Designer", "lever", "old:1", posted_at=iso_z(100)),
            row("pm-1", "Product Manager", "ashby", "litware:pm"),
            {"public_slug": "", "title": "Designer without an ID", "posted_at": iso_z(1), "source": "", "external_id": ""},
            "not a row"],
            "meta": {"ignored_params": ["work_mod"]}}))
        self.assertEqual(keys(output), ["dou:300001", "freehire:design-litware-1", "himalayas:northwind/designer-1",
                                        "linkedin:4123456789"])
        card = cards["freehire:design-litware-1"]
        self.assertEqual(card["url"], "https://job-boards.greenhouse.io/litware/jobs/4455")
        self.assertEqual((card["company"], card["text"]), ("Litware", "The full text"))
        for part in ("pt, es", "remote", "fresh", "fake freshness", "reposted 3x"):
            self.assertIn(part, card["where"])
        self.assertEqual(cards["dou:300001"]["url"], "https://freehire.me/jobs/design-dou-1")
        self.assertEqual(cards["linkedin:4123456789"]["url"], "https://www.linkedin.com/jobs/view/4123456789/")
        self.assertEqual(cards["himalayas:northwind/designer-1"]["url"], "https://himalayas.app/companies/northwind/jobs/designer-1")
        self.assertFalse([card for card in cards.values() if "/api/v1/go/" in card["url"]])
        self.assertTrue(any("ignored_params" in line and "work_mod" in line for line in attention(output)), output)
        self.assertTrue(any("2 row(s) could not be read" in line for line in attention(output)), output)

    def test_freehire_listed_before_an_rss_feed_wins(self):
        """The same startup.jobs job from a freehire search listed first and from the RSS feed is one card with freehire's text."""
        freehire = "https://freehire.me/api/v1/agent/jobs/search?source=startupjobs&limit=100"
        feed = "https://startup.jobs/feeds/jobs?role=product-designer&workplace=remote"
        self.fixtures = {
            freehire: json.dumps({"data": [{"public_slug": "design-tailspin", "title": "Product Designer",
                                            "company": {"name": "Tailspin"}, "posted_at": iso_z(7), "source": "startupjobs",
                                            "external_id": "880001", "url": "", "description": "The full text from freehire"}]}),
            feed: rss([{"title": "Product Designer at Tailspin",
                        "link": "https://startup.jobs/product-designer-tailspin-880001?utm_source=rss",
                        "pubDate": rfc822(7), "description": "<p>One-line summary</p><p>Remote, Europe</p>"},
                       {"title": "Design Lead at Look at Me", "link": "https://startup.jobs/design-lead-look-at-me-880002",
                        "pubDate": rfc822(7), "description": "<p>Summary</p><p>Berlin</p>"}])}
        self.write_candidate(candidate(feeds=[freehire, feed]))
        output = self.ok("--no-state", "--cards", self.cards_file)
        cards = self.cards()
        self.assertEqual(sorted(cards), ["startupjobs:880001", "startupjobs:880002"])
        self.assertEqual(cards["startupjobs:880001"]["text"], "The full text from freehire")
        other = cards["startupjobs:880002"]
        self.assertEqual((other["title"], other["company"], other["where"]), ("Design Lead", "Look at Me", "Berlin"))
        self.assertEqual(other["url"], "https://startup.jobs/design-lead-look-at-me-880002")
        self.assertIn("cards 2", summary(output))
        self.write_candidate(candidate(feeds=[feed, freehire]))                      # the other order: the feed's card stays
        self.ok("--no-state", "--cards", self.cards_file)
        self.assertEqual(self.cards()["startupjobs:880001"]["text"], "One-line summary\nRemote, Europe")

    def test_telegram_channel(self):
        """A channel preview gives tg:<channel>/<id>, title and company from 'Title:' lines or the first line, and the posting's link."""
        address = "https://t.me/s/remote_design_jobs"
        output, cards = self.feed(address, telegram_page(
            telegram_post("Remote_Design_Jobs", 101, '🔥 <b>Product Designer</b> at Northwind<br/>Remote, EU<br/>Apply: '
                          '<a href="https://northwind.example/jobs/design?src=tg&amp;x=1">link</a>', 2),
            telegram_post("Remote_Design_Jobs", 102, 'Position: Senior UX Designer<br/>Company: Contoso Ltd<br/>Contact: '
                          '<a href="https://t.me/recruiter_example">@recruiter_example</a>', 3),
            telegram_post("Remote_Design_Jobs", 103, "Product Designer wanted, pinned", 1, service=True),
            telegram_post("Remote_Design_Jobs", 104, "Product Designer, an old post", 100),
            telegram_post("Remote_Design_Jobs", 105, "Вакансія: Дизайнер (Designer)<br/>Компанія: Фабрикам", 1),
            telegram_post("Remote_Design_Jobs", 106, "Looking for a PHP developer", 1)))
        self.assertEqual(keys(output), ["tg:remote_design_jobs/101", "tg:remote_design_jobs/102", "tg:remote_design_jobs/105"])
        first, second, third = (cards[f"tg:remote_design_jobs/{n}"] for n in (101, 102, 105))
        self.assertEqual((first["title"], first["url"]),
                         ("Product Designer at Northwind", "https://northwind.example/jobs/design?src=tg&x=1"))
        self.assertEqual(first["text"], "🔥 Product Designer at Northwind\nRemote, EU\nApply: link")
        self.assertEqual((second["title"], second["company"]), ("Senior UX Designer", "Contoso Ltd"))
        self.assertEqual(second["url"], "https://t.me/Remote_Design_Jobs/102")    # no link that leaves Telegram: the post
        self.assertEqual((third["title"], third["company"]), ("Дизайнер (Designer)", "Фабрикам"))
        self.assertIn("t.me 3/5", summary(output))

    def test_remote_feeds_need_title_words(self):
        """Without the watch list's title words Himalayas, freehire and Telegram jobs are not kept and an attention line says so."""
        addresses = ["https://himalayas.app/jobs/api/search?q=designer", "https://freehire.me/api/v1/jobs/search?category=design",
                     "https://t.me/s/remote_design_jobs"]
        self.write_candidate(candidate(feeds=addresses, watch=False))
        self.fixtures = {
            addresses[0]: json.dumps({"jobs": [{"title": "Product Designer", "companyName": "Northwind", "pubDate": int(time.time()),
                                                "guid": "https://himalayas.app/companies/northwind/jobs/product-designer"}]}),
            addresses[1]: json.dumps({"data": [{"public_slug": "design-1", "title": "Product Designer", "posted_at": iso_z(1)}]}),
            addresses[2]: telegram_page(telegram_post("remote_design_jobs", 1, "Product Designer", 1))}
        output = self.ok("--no-state")
        self.assertIn("NOTHING NEW", output.splitlines())
        self.assertEqual(len([line for line in attention(output) if "no title words" in line]), 3, output)

    def test_failed_feed_is_an_attention_line(self):
        """A feed that fails (404, 429, a page of HTML, Atom, a timeout) is named once in an attention line; the rest is read; exit 0."""
        good = "https://feeds.example/good.rss"
        bad = {"https://feeds.example/gone.rss": {"status": 404, "reason": "Not Found"},
               "https://feeds.example/busy.rss": {"status": 429, "reason": "Too Many Requests"},
               "https://feeds.example/down.rss": {"status": 500, "reason": "Internal Server Error"},
               "https://feeds.example/page.rss": "<html><head><title>Sign in</title></head><body><p>Hello<br></body></html>",
               "https://feeds.example/atom.xml": '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry/></feed>',
               "https://feeds.example/slow.rss": {"timeout": True},
               "https://himalayas.app/jobs/api/search?q=designer": "<html>Too many requests</html>",
               "https://freehire.me/api/v1/jobs/search?q=designer": json.dumps({"error": "rate limited"}),
               "https://t.me/s/private_channel_example": "<html><body>no posts here</body></html>"}
        self.write_candidate(candidate(feeds=[*bad, good]))
        self.fixtures = {**bad, good: rss([{"title": "Product Designer", "link": "https://feeds.example/1", "pubDate": rfc822(1)}])}
        output = self.ok("--no-state")
        self.assertEqual(keys(output), ["feed:https://feeds.example/1"])
        for address in bad:
            self.assertEqual(len([line for line in attention(output) if line.startswith(f"attention: feed {address}: ")]), 1, address)
        for code in ("404", "429", "500"):
            self.assertTrue(any(f"HTTP Error {code}" in line for line in attention(output)), code)
        self.assertEqual(sorted(self.requested()), sorted([*bad, good]))         # each address once, no retry

    def test_same_key_from_two_feeds(self):
        """The same job from two feeds is one card: the feed listed first gives it."""
        first, second = "https://feeds.example/a.rss", "https://feeds.example/b.rss"
        item = {"title": "Product Designer в Northwind", "link": "https://jobs.dou.ua/companies/northwind/vacancies/300001/",
                "pubDate": rfc822(3)}
        self.write_candidate(candidate(feeds=[first, second]))
        self.fixtures = {first: rss([{**item, "description": "from the first feed"}]),
                         second: rss([{**item, "description": "from the second feed"}])}
        output = self.ok("--no-state", "--cards", self.cards_file)
        self.assertEqual(keys(output), ["dou:300001"])
        self.assertEqual(self.cards()["dou:300001"]["text"], "from the first feed")
        self.assertIn("cards 1", summary(output))

    def test_empty_sources_are_named(self):
        """A feed without items and a search without jobs are named in attention lines, and the run says NOTHING NEW."""
        addresses = ["https://feeds.example/empty.rss", "https://himalayas.app/jobs/api/search?q=nothing",
                     "https://freehire.me/api/v1/jobs/search?q=nothing"]
        self.write_candidate(candidate(feeds=addresses))
        self.fixtures = {addresses[0]: rss([]), addresses[1]: json.dumps({"jobs": []}), addresses[2]: json.dumps({"data": []})}
        output = self.ok("--no-state")
        self.assertIn("NOTHING NEW", output.splitlines())
        for address in addresses:
            self.assertEqual(len([line for line in attention(output) if line.startswith(f"attention: feed {address}: ")]), 1, output)


# ---------------------------------------------------------------- watch-list boards

class Boards(PulseCase):

    def test_ashby(self):
        """Ashby: id and jobUrl, locations joined, the text from the same answer, no date window, one request."""
        output, cards = self.board("northwind | Ashby `northwind` | x", ashby())
        self.assertEqual(sorted(cards), ["web:northwind/a1b2"])              # published 900 hours ago: still a card
        card = cards["web:northwind/a1b2"]
        self.assertEqual((card["title"], card["company"], card["url"]),
                         ("Senior Product Designer", "northwind", "https://jobs.ashbyhq.com/northwind/a1b2"))
        self.assertEqual((card["where"], card["text"]), ("Lisbon; Porto (remote)", "Design the product.\nRun user interviews."))
        self.assertEqual((card["source"], card["history"]), ("northwind (ashby)", "new"))
        self.assertEqual(self.requested(), ["https://api.ashbyhq.com/posting-api/job-board/northwind"])
        self.assertIn("watch list: 1 boards, 2 open jobs | cards 1 | to look at 1", summary(output))

    def test_lever(self):
        """Lever: 'text' is the title, createdAt in milliseconds, the text from descriptionPlain and lists."""
        _, cards = self.board("contoso | Lever `contoso` | x", lever())
        self.assertEqual(sorted(cards), ["web:contoso/lev-1"])
        card = cards["web:contoso/lev-1"]
        self.assertEqual((card["title"], card["url"]), ("Motion Designer", "https://jobs.lever.co/contoso/lev-1"))
        self.assertEqual(card["where"], "Remote; Madrid (remote)")
        self.assertEqual(card["text"], "Animate the interface.\nRequirements\nFigma\nAfter Effects\nWe are Contoso.")
        self.assertEqual(local_minute(card["published"]), dt.datetime(2025, 12, 6, 5, 46, tzinfo=dt.timezone.utc))

    def test_lever_eu_account(self):
        """Lever: after a 404 the EU address is read once; a board that answers 404 on both is an attention line."""
        self.write_candidate(candidate(["contoso | Lever `contoso` | EU", "gone | Lever `gone` | removed"]))
        self.fixtures = {"https://api.lever.co/v0/postings/contoso?mode=json": {"status": 404, "reason": "Not Found"},
                         **lever(host="api.eu.lever.co"),
                         "https://api.lever.co/v0/postings/gone?mode=json": {"status": 404, "reason": "Not Found"},
                         "https://api.eu.lever.co/v0/postings/gone?mode=json": {"status": 404, "reason": "Not Found"}}
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(keys(output), ["web:contoso/lev-1"])
        self.assertEqual(attention(output), ["attention: board gone (lever gone): HTTP Error 404: Not Found"])
        self.assertEqual(len(self.requested()), 4)

    def test_greenhouse_text_only_for_shown_jobs(self):
        """Greenhouse: the list is read without content=true; the text is fetched only for the jobs that are shown."""
        self.answer({"web:fabrikam/5001": ["skip", "excluded: location"]})
        output, cards = self.board("fabrikam | Greenhouse `fabrikam` | x", greenhouse())
        base = "https://boards-api.greenhouse.io/v1/boards/fabrikam/jobs"
        self.assertEqual(self.requested(), [base, base + "/5002"])
        self.assertEqual(sorted(cards), ["web:fabrikam/5002"])
        card = cards["web:fabrikam/5002"]
        self.assertEqual((card["url"], card["where"]), ("https://job-boards.greenhouse.io/fabrikam/jobs/5002", "Remote - Portugal"))
        self.assertEqual(card["text"], "User interviews before releases.")
        self.assertNotIn("fetch", card)
        self.assertIn("watch list: 1 boards, 3 open jobs | cards 2 | to look at 1", summary(output))

    def test_greenhouse_content_is_unescaped(self):
        """Greenhouse: the HTML-escaped 'content' of a job becomes plain text with line breaks."""
        _, cards = self.board("fabrikam | Greenhouse `fabrikam` | x", greenhouse())
        self.assertEqual(cards["web:fabrikam/5001"]["text"], "Design & prototype the web app.\n3 years")

    def test_workable_rows_merged_by_shortcode(self):
        """Workable: one card per shortcode with the locations of all its rows; the text comes from the v2 address."""
        output, cards = self.board("adatum | Workable `adatum` | x", workable())
        self.assertEqual(sorted(cards), ["web:adatum/W1"])
        card = cards["web:adatum/W1"]
        self.assertEqual(card["url"], "https://apply.workable.com/j/W1")
        self.assertEqual(card["where"], "Lisbon, Portugal; Madrid, Spain (remote)")
        self.assertEqual(card["text"], "Lead the design team.\n5 years\nPaid leave")
        self.assertEqual(self.requested(), ["https://apply.workable.com/api/v1/widget/accounts/adatum",
                                            "https://apply.workable.com/api/v2/accounts/adatum/jobs/W1"])
        self.assertIn("2 open jobs", summary(output))

    def test_recruitee(self):
        """Recruitee: offers[] with id, careers_url, remote and the text of description and requirements."""
        _, cards = self.board("tailspin | Recruitee `tailspin` | x", recruitee())
        self.assertEqual(sorted(cards), ["web:tailspin/701"])
        card = cards["web:tailspin/701"]
        self.assertEqual((card["url"], card["where"]), ("https://tailspin.recruitee.com/o/ux-designer", "Amsterdam (remote)"))
        self.assertEqual(card["text"], "Design new features.\nFigma")

    def test_personio(self):
        """Personio: the XML feed with <name> as the title, offices and the text of <jobDescriptions>."""
        _, cards = self.board("wingtip | Personio `wingtip` | x", personio())
        self.assertEqual(sorted(cards), ["web:wingtip/801"])
        card = cards["web:wingtip/801"]
        self.assertEqual((card["title"], card["url"]), ("UX Designer (m/f/d)", "https://wingtip.jobs.personio.de/job/801"))
        self.assertEqual(card["where"], "Munich; Vienna")
        self.assertEqual(card["text"], "Your tasks\nDesign the shop.\nDraw wireframes\nYour profile\nGerman B2")

    def test_hibob(self):
        """HiBob: the request carries the companyidentifier header; the text is description, responsibilities and requirements."""
        _, cards = self.board("litware | HiBob `litware` | x", hibob())
        self.assertEqual(sorted(cards), ["web:litware/hb-1"])
        card = cards["web:litware/hb-1"]
        self.assertEqual((card["url"], card["where"]), ("https://litware.careers.hibob.com/jobs/hb-1", "Lisbon, Portugal"))
        self.assertEqual(card["text"], "Analyse user needs.\nReport findings.\nSurvey design")
        sent = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sent[0]["headers"], {"companyidentifier": "litware"})

    def test_screenloop(self):
        """Screenloop: the posts of the page's HTML-escaped "jobPosts" array (not the nested job or department), text from the job page."""
        _, cards = self.board("proseware | Screenloop `proseware` | x", screenloop())
        self.assertEqual(sorted(cards), ["web:proseware/31"])
        card = cards["web:proseware/31"]
        self.assertEqual((card["title"], card["where"]), ("Product Designer", "Remote"))
        self.assertEqual(card["url"], "https://app.screenloop.com/careers/proseware/job_posts/31")
        self.assertEqual(card["text"], "Sketch ideas and try them out.")

    def test_smartrecruiters_pages(self):
        """SmartRecruiters: pages of 100 by offset up to totalFound; the company ID keeps its case; the text from the job's address."""
        pages = {}
        for offset, count in ((0, 100), (100, 100), (200, 50)):
            pages.update(smartrecruiters_page("Northwind2", offset, count, 250))
        output, cards = self.board("northwind2 | SmartRecruiters `Northwind2` | x",
                                   {**pages, **smartrecruiters_text("Northwind2", "000000")})
        self.assertEqual(sorted(cards), ["web:northwind2/000000"])
        card = cards["web:northwind2/000000"]
        self.assertEqual((card["url"], card["where"]), ("https://jobs.smartrecruiters.com/Northwind2/000000", "Lisbon, Portugal (remote)"))
        self.assertEqual(card["text"],
                         "Job Description\nDesign payment flows.\nQualifications\nDesign systems\nAdditional Information\nRemote.")
        self.assertEqual(self.requested(), [*pages, "https://api.smartrecruiters.com/v1/companies/Northwind2/postings/000000"])
        self.assertIn("250 open jobs", summary(output))

    def test_smartrecruiters_country_slug(self):
        """SmartRecruiters: the slug '<company>/<code>' adds &country=<code> in lowercase and keeps the company in the links."""
        fixtures = {**smartrecruiters_page("Northwind2", 0, 2, 2, only="&country=pt", every=1),
                    **smartrecruiters_text("Northwind2", "000000"), **smartrecruiters_text("Northwind2", "000001")}
        _, cards = self.board("northwind2 | SmartRecruiters `Northwind2/PT` | Portugal only", fixtures)
        self.assertEqual(sorted(cards), ["web:northwind2/000000", "web:northwind2/000001"])
        self.assertEqual(cards["web:northwind2/000001"]["url"], "https://jobs.smartrecruiters.com/Northwind2/000001")
        self.assertEqual(self.requested()[0],
                         "https://api.smartrecruiters.com/v1/companies/Northwind2/postings?limit=100&offset=0&country=pt")
        self.assertIn("https://api.smartrecruiters.com/v1/companies/Northwind2/postings/000001", self.requested())

    def test_smartrecruiters_stops_after_ten_pages(self):
        """SmartRecruiters: a board with more jobs than ten pages is read up to 1000 jobs, and a line says so."""
        self.write_candidate(candidate(["hugeco | SmartRecruiters `HugeCo` | x"], title_words="Pilot"))
        for page in range(15):
            self.fixtures.update(smartrecruiters_page("HugeCo", page * 100, 100, 1500))
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(len(self.requested()), 10)
        self.assertIn("1000 open jobs", summary(output))
        self.assertTrue(any("only the first 1000 jobs" in line for line in output.splitlines()), output)

    def test_teamtailor(self):
        """Teamtailor: the RSS of all open jobs, the ID from the link, places and remoteStatus, the text from description."""
        _, cards = self.board("fourthcoffee | Teamtailor `fourthcoffee` | x", teamtailor())
        self.assertEqual(sorted(cards), ["web:fourthcoffee/4401"])              # published 900 hours ago: a board has no window
        card = cards["web:fourthcoffee/4401"]
        self.assertEqual(card["url"], "https://fourthcoffee.teamtailor.com/jobs/4401-design-lead")
        self.assertEqual((card["where"], card["text"]), ("Stockholm; Lisbon (remote: fully)", "Design coffee machines.\nEmbedded UI"))

    def test_teamtailor_on_the_company_host(self):
        """Teamtailor: a slug with a dot is the company's own careers host."""
        _, cards = self.board("fourthcoffee | Teamtailor `careers.fourthcoffee.example` | x", teamtailor("careers.fourthcoffee.example"))
        self.assertEqual(self.requested(), ["https://careers.fourthcoffee.example/jobs.rss"])
        self.assertEqual(sorted(cards), ["web:fourthcoffee/4401"])

    def test_breezy(self):
        """Breezy: a list with name as the title and no text - the card goes out with an empty text and no second request."""
        _, cards = self.board("woodgrove | Breezy `woodgrove` | x", breezy())
        self.assertEqual(sorted(cards), ["web:woodgrove/bz1"])
        card = cards["web:woodgrove/bz1"]
        self.assertEqual((card["url"], card["where"]), ("https://woodgrove.breezy.hr/p/bz1-ux-designer", "Tallinn, Estonia (remote)"))
        self.assertEqual(card["text"], "")
        self.assertEqual(self.requested(), ["https://woodgrove.breezy.hr/json"])

    def test_comeet(self):
        """Comeet: COMPANY_POSITIONS_DATA of the page, uid as the ID, the text from custom_fields.details."""
        _, cards = self.board("alpine | Comeet `alpine/12.345` | x", comeet())
        self.assertEqual(sorted(cards), ["web:alpine/C1.001"])
        card = cards["web:alpine/C1.001"]
        self.assertEqual(card["url"], "https://www.comeet.com/jobs/alpine/12.345/product-designer/C1.001")
        self.assertEqual((card["where"], card["text"]), ("Tel Aviv, Tel Aviv HQ (Hybrid)", "Description\nDesign skis.\nRequirements\nFigma"))

    def test_bamboohr(self):
        """BambooHR: the list asked for as JSON, jobOpeningName as the title, city, state, country and isRemote; no text, one request."""
        output, cards = self.board("bluebird | BambooHR `bluebird` | x", bamboohr())
        self.assertEqual(sorted(cards), ["web:bluebird/41", "web:bluebird/42"])
        card = cards["web:bluebird/41"]
        self.assertEqual((card["title"], card["url"]), ("Product Designer", "https://bluebird.bamboohr.com/careers/41"))
        self.assertEqual((card["where"], cards["web:bluebird/42"]["where"]), ("Lisbon, Portugal (remote)", "Austin, Texas, United States"))
        self.assertEqual((card["text"], card["source"], card["published"]), ("", "bluebird (bamboohr)", ""))
        sent = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sent, [{"url": "https://bluebird.bamboohr.com/careers/list", "headers": {"Accept": "application/json"}}])
        self.assertIn("watch list: 1 boards, 3 open jobs | cards 2", summary(output))

    def test_rippling(self):
        """Rippling: items[] with name as the title, the job's url and its places; no text, one request for a board of one page."""
        output, cards = self.board("tailwind | Rippling `tailwind` | x", rippling(pages=[(0, 1, 2)], titles={2: "Office Manager"}))
        self.assertEqual(sorted(cards), ["web:tailwind/rp-0", "web:tailwind/rp-1"])
        card = cards["web:tailwind/rp-0"]
        self.assertEqual((card["title"], card["url"]), ("Product Designer", "https://ats.rippling.com/tailwind/jobs/rp-0"))
        self.assertEqual((card["where"], card["text"], card["source"]), ("Remote (Portugal); Madrid, Spain", "", "tailwind (rippling)"))
        self.assertEqual(self.requested(), ["https://ats.rippling.com/api/v2/board/tailwind/jobs"])
        self.assertIn("watch list: 1 boards, 3 open jobs | cards 2", summary(output))

    def test_rippling_pages(self):
        """Rippling: a board of several pages is read by ?page= up to totalPages, counted from 0 or from 1, each job once."""
        base = "https://ats.rippling.com/api/v2/board/tailwind/jobs"
        for first in (0, 1):
            with self.subTest(first=first):
                self.fixtures = {}
                output, cards = self.board("tailwind | Rippling `tailwind` | x", rippling(pages=[(0, 1), (2, 3), (4,)], first=first))
                self.assertEqual(sorted(cards), [f"web:tailwind/rp-{n}" for n in range(5)])
                self.assertIn("watch list: 1 boards, 5 open jobs | cards 5", summary(output))
                self.assertEqual(self.requested(), [base] + [f"{base}?page={n}" for n in (1, 2, 3)])

    def test_rippling_stops_after_ten_more_pages(self):
        """Rippling: a board with more pages than the limit is read in part, and a line says how many jobs were read."""
        self.write_candidate(candidate(["tailwind | Rippling `tailwind` | x"]))
        self.fixtures = rippling(pages=[(2 * n, 2 * n + 1) for n in range(15)], first=0)
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(len(self.requested()), 11)
        self.assertIn("22 open jobs", summary(output))
        self.assertEqual(attention(output), ["attention: board tailwind (rippling tailwind): only the first 22 jobs were read (15 pages)"])

    def test_pinpoint(self):
        """Pinpoint: data[] with the title, the place and workplace_type, and the text from the same answer; one request."""
        output, cards = self.board("wideworld | Pinpoint `wideworld` | x", pinpoint())
        self.assertEqual(sorted(cards), ["web:wideworld/pp1", "web:wideworld/pp2"])
        first, second = cards["web:wideworld/pp1"], cards["web:wideworld/pp2"]
        self.assertEqual((first["title"], first["url"]), ("UX Researcher", "https://wideworld.pinpointhq.com/en/postings/pp1"))
        self.assertEqual((first["where"], second["where"]), ("London, United Kingdom (hybrid)", "Lisbon, Remote (remote)"))
        self.assertEqual(first["text"], "Study every release.\nPlan studies\nReport findings\nFigma & Miro\nPension")
        self.assertEqual(second["text"], "")
        self.assertEqual(self.requested(), ["https://wideworld.pinpointhq.com/postings.json"])
        self.assertIn("watch list: 1 boards, 3 open jobs | cards 2", summary(output))

    def test_bamboohr_rippling_and_pinpoint_boards_that_fail(self):
        """A BambooHR, Rippling or Pinpoint board that fails or has changed its format is named once with its error; an empty one is normal."""
        bad = {"https://gone.bamboohr.com/careers/list": {"status": 404, "reason": "Not Found"},
               "https://moved.bamboohr.com/careers/list": "<!DOCTYPE html><html><body>Careers</body></html>",
               "https://ats.rippling.com/api/v2/board/gone/jobs": {"status": 404, "reason": "Not Found"},
               "https://ats.rippling.com/api/v2/board/moved/jobs": json.dumps({"jobs": []}),
               "https://gone.pinpointhq.com/postings.json": {"status": 404, "reason": "Not Found"},
               "https://moved.pinpointhq.com/postings.json": json.dumps([{"id": 1}])}
        lines = [f"{state}-{system.lower()} | {system} `{state}` | x" for system in ("BambooHR", "Rippling", "Pinpoint")
                 for state in ("gone", "moved")]
        self.write_candidate(candidate(lines + ["empty | Pinpoint `empty` | x", "bluebird | BambooHR `bluebird` | x"]))
        self.fixtures = {**bad, **bamboohr(), "https://empty.pinpointhq.com/postings.json": json.dumps({"data": []})}
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(keys(output), ["web:bluebird/41", "web:bluebird/42"])
        problems = attention(output)
        self.assertEqual(len(problems), len(bad), output)
        for line in lines:
            name = line.split(" | ")[0]
            self.assertEqual(len([p for p in problems if p.startswith(f"attention: board {name} (")]), 1, name)
        self.assertEqual(len([p for p in problems if "HTTP Error 404" in p]), 3, output)
        self.assertEqual(len(self.requested()), len(lines) + 2)            # one request per board, no retry

    def test_title_words(self):
        """Boards keep titles with a title word as a whole word in any case, Cyrillic included, minus the skip words."""
        titles = ["ux designer", "UI/Visual Designer", "Build Engineer", "Senior Дизайнер", "Дизайнери", "GUIDE",
                  "UX Intern", "Luxury Brand Manager", "Senior UX (remote)", "C++ Developer", "C Developer", "UX-Designer"]
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"], title_words="UX, UI, дизайнер, C++"))
        self.fixtures = ashby_titles(titles)
        output = self.ok("--no-state", "--no-feeds")
        self.assertEqual(sorted(cells[2] for cells in tagged(output, "NEW")),
                         sorted(["ux designer", "UI/Visual Designer", "Senior Дизайнер", "Senior UX (remote)",
                                 "C++ Developer", "UX-Designer", "UX Intern"]))
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"], ["https://feeds.example/none.rss"],
                                       title_words="UX, UI, дизайнер, C++"))
        self.fixtures["https://feeds.example/none.rss"] = rss([])
        output = self.ok("--no-state")                   # the Pulse entry's "Skip titles with: Intern" applies to boards too
        self.assertNotIn("UX Intern", [cells[2] for cells in tagged(output, "NEW")])

    def test_failed_board_is_an_attention_line(self):
        """A board that fails (404, 429, 500, a page of HTML, a changed format, a timeout) is named once with its error; the rest is read."""
        bad = {"https://api.ashbyhq.com/posting-api/job-board/gone": {"status": 404, "reason": "Not Found"},
               "https://boards-api.greenhouse.io/v1/boards/busy/jobs": {"status": 429, "reason": "Too Many Requests"},
               "https://down.recruitee.com/api/offers/": {"status": 500, "reason": "Internal Server Error"},
               "https://page.breezy.hr/json": "<!DOCTYPE html><html><body>Sign in</body></html>",
               "https://apply.workable.com/api/v1/widget/accounts/changed": json.dumps({"results": []}),
               "https://slow.jobs.personio.de/xml": {"timeout": True},
               "https://www.comeet.com/jobs/moved/1.2": "<html>no positions here</html>",
               "https://app.screenloop.com/careers/blank": "<html>nothing</html>",
               "https://blank.careers.hibob.com/api/job-ad": {"status": 401, "reason": "Unauthorized"}}
        lines = ["gone | Ashby `gone` | x", "busy | Greenhouse `busy` | x", "down | Recruitee `down` | x", "page | Breezy `page` | x",
                 "changed | Workable `changed` | x", "slow | Personio `slow` | x", "moved | Comeet `moved/1.2` | x",
                 "blank | Screenloop `blank` | x", "blank | HiBob `blank` | x",
                 "empty | Lever `empty` | x", "northwind | Ashby `northwind` | x"]
        self.write_candidate(candidate(lines))
        self.fixtures = {**bad, **ashby(), "https://api.lever.co/v0/postings/empty?mode=json": "[]"}
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(keys(output), ["web:northwind/a1b2"])
        problems = attention(output)
        self.assertEqual(len(problems), len(bad), output)                   # the empty board is a normal result
        for name in ("gone", "busy", "down", "page", "changed", "slow", "moved"):
            self.assertEqual(len([line for line in problems if line.startswith(f"attention: board {name} (")]), 1, name)
        for code in ("404", "429", "500", "401"):
            self.assertTrue(any(f"HTTP Error {code}" in line for line in problems), code)
        self.assertEqual(len(self.requested()), len(lines))                 # one request per board, no retry

    def test_long_text_is_cut(self):
        """A posting text over the limit is cut and ends with [TEXT CUT]; a shorter one is whole."""
        jobs = [{"id": "long", "title": "Product Designer", "location": "Remote", "jobUrl": "https://jobs.ashbyhq.com/northwind/long",
                 "descriptionPlain": "Слово " * 4000},
                {"id": "short", "title": "Design Lead", "location": "Remote", "jobUrl": "https://jobs.ashbyhq.com/northwind/short",
                 "descriptionPlain": "word " * 2000}]
        _, cards = self.board("northwind | Ashby `northwind` | x", ashby(jobs=jobs))
        self.assertTrue(cards["web:northwind/long"]["text"].endswith("\n[TEXT CUT]"))
        self.assertLess(len(cards["web:northwind/long"]["text"]), 15100)
        self.assertEqual(cards["web:northwind/short"]["text"], ("word " * 2000).strip())

    def test_text_request_that_fails(self):
        """When the text of a shown job cannot be fetched the card still goes out, without text, and an attention line names it."""
        self.write_candidate(candidate(["fabrikam | Greenhouse `fabrikam` | x"]))
        self.fixtures = greenhouse()
        self.fixtures["https://boards-api.greenhouse.io/v1/boards/fabrikam/jobs/5002"] = {"status": 500, "reason": "Server Error"}
        output = self.ok("--no-feeds", "--no-state", "--cards", self.cards_file)
        cards = self.cards()
        self.assertEqual(sorted(cards), ["web:fabrikam/5001", "web:fabrikam/5002"])
        self.assertEqual(cards["web:fabrikam/5002"]["text"], "")
        self.assertTrue(cards["web:fabrikam/5001"]["text"])
        self.assertEqual(len([line for line in attention(output) if "no text for web:fabrikam/5002" in line]), 1, output)


# ---------------------------------------------------------------- history.py

class KitHistory(PulseCase):
    """The kit's own history.py, reading seen.json and the tracker of the test project."""
    real_history = True

    def setUp(self):
        super().setUp()
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x", "contoso | Lever `contoso` | x",
                                        "fabrikam | Greenhouse `fabrikam` | x"]))
        self.fixtures = {**ashby(), **lever(), **greenhouse()}
        self.today = dt.date.today().isoformat()

    def test_known_cards_are_left_out(self):
        """Cards that history.py knows (seen, applied under another ID) are not printed; --all lists them with its answer."""
        self.write_seen({
            "web:northwind/a1b2": {"title": "Senior Product Designer", "company": "northwind", "first_seen": self.today,
                                   "verdict": "excluded: location"},
            "linkedin:4000000001": {"title": "Motion Designer", "company": "Contoso", "first_seen": self.today,
                                    "url": "https://www.linkedin.com/jobs/view/4000000001/", "verdict": "recommended",
                                    "score": 82, "applied": self.today}})
        self.write_tracker(active=[f"| `linkedin:4000000001` | [Motion Designer](https://www.linkedin.com/jobs/view/4000000001/)"
                                   f" · Contoso | 82 | sent | applied {self.today} | - | - | - |"])
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(keys(output), ["web:fabrikam/5001", "web:fabrikam/5002"])
        self.assertIn("cards 4 | to look at 2", summary(output))
        self.assertFalse([line for line in output.splitlines() if "a1b2" in line or "lev-1" in line])
        listed = self.ok("--no-feeds", "--no-state", "--all")
        known = {cells[1]: cells[0] for cells in tagged(listed, "known: skip") + tagged(listed, "known: applied")}
        self.assertEqual(known, {"web:northwind/a1b2": "known: skip", "web:contoso/lev-1": "known: applied"})
        self.assertEqual(keys(listed), keys(output))

    def test_retry_and_reopened(self):
        """An unread card comes back as RETRY and a job closed before applying as REOPENED, each with what history.py knows."""
        self.write_seen({"web:northwind/a1b2": {"title": "Senior Product Designer", "company": "northwind", "first_seen": self.today,
                                                "verdict": "unread: budget"}})
        self.write_tracker(closed=["| `web:fabrikam/5002` | [Junior UX Researcher](https://job-boards.greenhouse.io/fabrikam/jobs/5002)"
                                   " · Fabrikam | 70 | closed | - | the posting was taken down | - | - |"])
        output = self.ok("--no-feeds", "--cards", self.cards_file)
        self.assertEqual(keys(output, "RETRY"), ["web:northwind/a1b2"])
        self.assertEqual(keys(output, "REOPENED"), ["web:fabrikam/5002"])
        self.assertEqual(tagged(output, "RETRY")[0][7], "unread: budget")    # the eighth cell: what history.py knows
        cards = self.cards()
        self.assertEqual((cards["web:northwind/a1b2"]["history"], cards["web:fabrikam/5002"]["history"]), ("retry", "reopened"))
        self.assertIn("closed", cards["web:fabrikam/5002"]["history_note"])

    def test_only_the_state_file_is_written(self):
        """A run writes pulse-state.json and the cards file: seen.json, the tracker and the skills stay byte for byte."""
        self.write_seen({"web:northwind/a1b2": {"title": "Senior Product Designer", "company": "northwind", "verdict": "unread: budget"}})
        self.write_tracker()

        def snapshot():
            return {str(path.relative_to(self.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in sorted(self.root.rglob("*")) if path.is_file()}
        before = snapshot()
        self.ok("--no-feeds", "--cards", self.cards_file)
        after = snapshot()
        state = str(self.state.relative_to(self.root))
        self.assertEqual(sorted(set(after) - set(before)), [state])
        self.assertEqual({name: digest for name, digest in after.items() if name != state}, before)

    def test_broken_seen_json(self):
        """With a seen.json that cannot be read nothing is NEW: every card is UNCHECKED and the run is HISTORY FAILED."""
        (self.search / "seen.json").write_text("{ broken", encoding="utf-8")
        output = self.ok("--no-feeds")
        self.assertEqual(keys(output, "NEW"), [])
        self.assertEqual(len(keys(output, "UNCHECKED")), 4)
        self.assertEqual(output.splitlines()[1].split(":")[0], "HISTORY FAILED")
        self.assertTrue(any("seen.json" in line for line in attention(output)), output)
        self.assertFalse(self.state.exists())

    def test_attention_lines_of_history_are_passed_on(self):
        """An 'attention:' line of history.py (the answer is incomplete) is printed as an attention line of the pulse."""
        folder = self.root / "career" / "applications"
        folder.mkdir(parents=True)
        (folder / "tracker.md").write_text("# a tracker without the marker lines\n", encoding="utf-8")
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(len(keys(output)), 4)
        self.assertTrue(any(line.startswith("attention: history.py: ") and "tracker.md" in line for line in attention(output)), output)


class HistoryAnswers(PulseCase):
    """A stand-in history.py that fails or answers in unexpected ways."""

    def setUp(self):
        super().setUp()
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x", "contoso | Lever `contoso` | x",
                                        "fabrikam | Greenhouse `fabrikam` | x"]))
        self.fixtures = {**ashby(), **lever(), **greenhouse()}

    def test_history_that_fails(self):
        """When history.py fails every card is UNCHECKED, HISTORY FAILED follows the summary, no text is fetched, no state is written."""
        self.answer(code="import sys\nprint('new | web:fabrikam/5002')\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
        output = self.ok("--no-feeds", "--cards", self.cards_file)
        self.assertTrue(output.splitlines()[1].startswith("HISTORY FAILED"), output)
        self.assertEqual(len(keys(output, "UNCHECKED")), 4)
        self.assertEqual(keys(output, "NEW") + keys(output, "RETRY") + keys(output, "REOPENED"), [])
        self.assertTrue(any("answered 0 of 4 cards (exit 3)" in line and "boom" in line for line in attention(output)), output)
        self.assertEqual([url for url in self.requested() if url.rsplit("/", 1)[-1] in ("5001", "5002")], [])
        self.assertFalse(self.state.exists())
        self.assertEqual({card["history"] for card in self.cards().values()}, {"unchecked"})

    def test_history_that_cannot_start(self):
        """A history.py that dies before answering (a syntax error) leaves every card UNCHECKED."""
        self.answer(code="this is not python\n")
        output = self.ok("--no-feeds")
        self.assertIn("HISTORY FAILED", output.splitlines()[1])
        self.assertEqual(len(keys(output, "UNCHECKED")), 4)

    def test_history_that_answers_some_cards(self):
        """A card without an answer is UNCHECKED and the run is HISTORY FAILED even when history.py exits with 0."""
        self.answer(code="print('skip | web:fabrikam/5001 | excluded: location')\nprint('new | web:northwind/a1b2')\n")
        output = self.ok("--no-feeds")
        self.assertIn("HISTORY FAILED", output.splitlines()[1])
        self.assertEqual(keys(output, "UNCHECKED"), ["web:contoso/lev-1", "web:fabrikam/5002"])
        self.assertEqual(keys(output, "NEW"), ["web:northwind/a1b2"])
        self.assertTrue(any("answered 2 of 4 cards" in line for line in attention(output)), output)
        self.assertFalse(self.state.exists())

    def test_unexpected_history_output(self):
        """Lines that are not '<action> | <key>' answers count as no answer: nothing is printed as NEW."""
        self.answer(code="print('NEW | web:fabrikam/5001')\nprint('maybe | web:fabrikam/5002 | x')\n"
                         "print('new|web:northwind/a1b2')\nprint('Traceback (most recent call last):')\nprint()\n")
        output = self.ok("--no-feeds")
        self.assertEqual(keys(output, "NEW"), [])
        self.assertEqual(len(keys(output, "UNCHECKED")), 4)
        self.assertIn("HISTORY FAILED", output)

    def test_every_answer_of_history(self):
        """skip, applied, rejected, declined, tracked and seen are not printed; new, retry and reopened are."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        titles = ["Designer 1", "Designer 2", "Designer 3", "Designer 4", "Designer 5", "Designer 6", "Designer 7", "Designer 8",
                  "Designer 9"]
        self.fixtures = ashby_titles(titles)
        actions = ["skip", "applied", "rejected", "declined", "tracked", "seen", "new", "retry", "reopened"]
        self.answer({f"web:northwind/j{n}": [action, f"known as {action}"] for n, action in enumerate(actions)})
        output = self.ok("--no-feeds", "--no-state", "--all")
        printed = {cells[0]: cells[1] for cells in (line.split(" | ") for line in output.splitlines()[1:]) if len(cells) > 6}
        self.assertEqual(printed, {"NEW": "web:northwind/j6", "RETRY": "web:northwind/j7", "REOPENED": "web:northwind/j8"})
        self.assertEqual(sorted(line.split(" | ")[0] for line in output.splitlines() if line.startswith("known: ")),
                         sorted(f"known: {action}" for action in actions[:6]))


# ---------------------------------------------------------------- pulse-state.json

class State(PulseCase):

    def setUp(self):
        super().setUp()
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x", "fabrikam | Greenhouse `fabrikam` | x"]))
        self.fixtures = {**ashby(), **greenhouse()}
        self.answer({"web:northwind/a1b2": ["retry", "unread: budget"], "web:fabrikam/5001": ["reopened", "closed: taken down"]})

    def shown(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["shown"]

    def test_quiet_for_a_day(self):
        """A RETRY or REOPENED card that was shown is quiet in the next run: counted, not printed, its text not fetched; NEW cards repeat."""
        first = self.ok("--no-feeds")
        self.assertEqual((keys(first, "RETRY"), keys(first, "REOPENED"), keys(first, "NEW")),
                         (["web:northwind/a1b2"], ["web:fabrikam/5001"], ["web:fabrikam/5002"]))
        self.assertEqual(sorted(self.shown()), ["web:fabrikam/5001|reopened", "web:northwind/a1b2|retry"])
        second = self.ok("--no-feeds", "--cards", self.cards_file)
        self.assertEqual((keys(second, "RETRY"), keys(second, "REOPENED"), keys(second, "NEW")), ([], [], ["web:fabrikam/5002"]))
        self.assertIn("to look at 1 | quiet repeats 2", summary(second))
        self.assertNotIn("https://boards-api.greenhouse.io/v1/boards/fabrikam/jobs/5001", self.requested())
        self.assertEqual(sorted(self.cards()), ["web:fabrikam/5002"])

    def test_shown_again_after_a_day(self):
        """A card shown 25 hours ago is printed again and its time is renewed; one shown 23 hours ago stays quiet."""
        self.state.write_text(json.dumps({"shown": {
            "web:northwind/a1b2|retry": ago(25).isoformat(timespec="seconds"),
            "web:fabrikam/5001|reopened": ago(23).isoformat(timespec="seconds")}}), encoding="utf-8")
        output = self.ok("--no-feeds")
        self.assertEqual((keys(output, "RETRY"), keys(output, "REOPENED")), (["web:northwind/a1b2"], []))
        renewed = dt.datetime.fromisoformat(self.shown()["web:northwind/a1b2|retry"])
        self.assertLess(abs((ago(0) - renewed).total_seconds()), 600)

    def test_another_answer_is_shown_at_once(self):
        """A card quiet as RETRY is shown at once when history.py now answers REOPENED."""
        self.state.write_text(json.dumps({"shown": {"web:northwind/a1b2|retry": ago(1).isoformat(timespec="seconds")}}),
                              encoding="utf-8")
        self.answer({"web:northwind/a1b2": ["reopened", "closed: taken down"]})
        self.assertEqual(keys(self.ok("--no-feeds"), "REOPENED"), ["web:northwind/a1b2"])

    def test_old_entries_are_dropped(self):
        """Entries of the state file older than a week are dropped when it is written."""
        self.state.write_text(json.dumps({"shown": {"web:gone/1|retry": ago(24 * 8).isoformat(timespec="seconds"),
                                                    "web:kept/1|retry": ago(24 * 6).isoformat(timespec="seconds")}}), encoding="utf-8")
        self.ok("--no-feeds")
        self.assertEqual(sorted(self.shown()), ["web:fabrikam/5001|reopened", "web:kept/1|retry", "web:northwind/a1b2|retry"])

    def test_no_state(self):
        """--no-state shows the quiet cards and neither reads nor writes the state file."""
        before = json.dumps({"shown": {"web:northwind/a1b2|retry": ago(1).isoformat(timespec="seconds")}})
        self.state.write_text(before, encoding="utf-8")
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(keys(output, "RETRY"), ["web:northwind/a1b2"])
        self.assertEqual(self.state.read_text(encoding="utf-8"), before)
        self.state.unlink()
        self.ok("--no-feeds", "--no-state")
        self.assertFalse(self.state.exists())

    def test_damaged_state_file(self):
        """A state file that is missing, empty, not JSON or of another shape counts as empty and is written anew."""
        for damaged in (None, "", "{ not json", "[]", '{"shown": []}', '{"shown": {"web:northwind/a1b2|retry": 5}}',
                        '{"shown": {"web:northwind/a1b2|retry": "yesterday"}}', "\x00\x00"):
            with self.subTest(state=damaged):
                if damaged is None:
                    if self.state.exists():
                        self.state.unlink()
                else:
                    self.state.write_text(damaged, encoding="utf-8")
                output = self.ok("--no-feeds")
                self.assertEqual(keys(output, "RETRY"), ["web:northwind/a1b2"])
                self.assertEqual(sorted(self.shown()), ["web:fabrikam/5001|reopened", "web:northwind/a1b2|retry"])

    def test_no_job_search_folder(self):
        """Without career/job-search the run still works and writes no state file anywhere."""
        shutil.rmtree(self.search)
        output = self.ok("--no-feeds")
        self.assertEqual(keys(output, "RETRY"), ["web:northwind/a1b2"])
        self.assertFalse(self.search.exists())

    def test_two_pulses_at_once(self):
        """Pulses that run at the same time all finish, and the state file is whole afterwards with no temporary file left."""
        marks = ["web:fabrikam/5001|reopened", "web:northwind/a1b2|retry"]
        envs = [self.env(log=self.tmp / f"requests-{n}.log") for n in range(4)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            runs = list(pool.map(lambda env: run(self.runner, "--no-feeds", cwd=self.root, env=env, timeout=120), envs))
        for done in runs:
            self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        if self.state.exists():                          # Windows may refuse to replace a file that another run has open
            self.assertLessEqual(set(self.shown()), set(marks))
        self.assertEqual([path.name for path in self.search.iterdir() if path.name != "pulse-state.json"], [])
        self.ok("--no-feeds")
        self.assertEqual(sorted(self.shown()), marks)


# ---------------------------------------------------------------- --boards

class BoardsFile(PulseCase):

    def setUp(self):
        super().setUp()
        self.file = self.tmp / "portugal-boards.json"
        self.feed = "https://feeds.example/jobs.rss"
        self.write_candidate(candidate(["northwind | Ashby `northwind` | the watch list's own board"], [self.feed]))
        self.fixtures = {**ashby(), **lever(), **greenhouse(),
                         self.feed: rss([{"title": "Product Designer", "link": "https://feeds.example/1", "pubDate": rfc822(1)}])}

    def boards(self, data, *args):
        self.file.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return self.pulse("--boards", self.file, *args)

    def test_plain_list(self):
        """--boards with a list reads those boards instead of the watch list, with its title words; 'company' names the employer."""
        done = self.boards([{"name": "contoso", "system": "Lever", "slug": "contoso"},
                            {"name": "fabrikam", "system": "greenhouse", "slug": "fabrikam", "company": "Fabrikam Inc."}],
                           "--no-feeds", "--no-state", "--cards", self.cards_file)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(keys(done.stdout), ["web:contoso/lev-1", "web:fabrikam/5001", "web:fabrikam/5002"])
        companies = {cells[1]: cells[3] for cells in tagged(done.stdout, "NEW")}
        self.assertEqual(companies, {"web:contoso/lev-1": "contoso", "web:fabrikam/5001": "Fabrikam Inc.",
                                     "web:fabrikam/5002": "Fabrikam Inc."})
        self.assertEqual(self.cards()["web:fabrikam/5002"]["source"], "fabrikam (greenhouse)")
        self.assertIn("feeds: none | boards (portugal-boards.json): 2 boards, 5 open jobs", summary(done.stdout))
        self.assertNotIn("https://api.ashbyhq.com/posting-api/job-board/northwind", self.requested())
        self.assertNotIn(self.feed, self.requested())
        self.assertEqual((attention(done.stdout), notes(done.stdout)), ([], []))
        self.assertFalse(self.state.exists())

    def test_board_of_another_system_is_named_once(self):
        """A board of a system the script does not read, or without a slug, is named once in one 'note:' line and left out."""
        done = self.boards([{"name": "contoso", "system": "lever", "slug": "contoso"},
                            {"name": "bluebird", "system": "workday", "slug": "bluebird/wd3/careers"},
                            {"name": "noslug", "system": "ashby"}], "--no-feeds", "--no-state")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(len(notes(done.stdout)), 1)
        self.assertEqual(done.stdout.count("bluebird (workday)"), 1)
        self.assertEqual(done.stdout.count("noslug (ashby)"), 1)
        self.assertEqual(self.requested(), ["https://api.lever.co/v0/postings/contoso?mode=json"])

    def test_own_title_words_and_skip_words(self):
        """The form with title_words and skip_words uses the file's title words and adds its skip words to the Pulse entry's."""
        done = self.boards({"title_words": ["Account", "Researcher", "Designer"], "skip_words": ["Junior", "Motion"],
                            "boards": [{"name": "contoso", "system": "lever", "slug": "contoso"},
                                       {"name": "fabrikam", "system": "greenhouse", "slug": "fabrikam"},
                                       {"name": "northwind", "system": "ashby", "slug": "northwind"}]},
                           "--no-feeds", "--no-state")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(sorted(cells[2] for cells in tagged(done.stdout, "NEW")),
                         ["Account Executive", "Product Designer", "Senior Product Designer"])
        self.fixtures.update(ashby_titles(["Designer Intern"]))                  # "Intern" is the Pulse entry's skip word
        done = self.boards({"title_words": ["Designer"], "boards": [{"name": "northwind", "system": "ashby", "slug": "northwind"}]},
                           "--no-feeds", "--no-state")
        self.assertIn("NOTHING NEW", done.stdout.splitlines())

    def test_watch_list_title_words_apply_without_own(self):
        """The form with only 'boards' keeps the watch list's title words; without --no-feeds the feeds are read too."""
        done = self.boards({"boards": [{"name": "contoso", "system": "lever", "slug": "contoso"}]}, "--no-state")
        self.assertEqual(keys(done.stdout), ["feed:https://feeds.example/1", "web:contoso/lev-1"])
        self.assertIn(self.feed, self.requested())

    def test_no_title_words_anywhere(self):
        """A boards file without title words next to a candidate.md without them reads no board and says so."""
        self.write_candidate(candidate(feeds=[self.feed], watch=False))
        done = self.boards([{"name": "contoso", "system": "lever", "slug": "contoso"}], "--no-feeds", "--no-state")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.requested(), [])
        self.assertTrue(any("no title words" in line for line in attention(done.stdout)), done.stdout)

    def test_boards_file_that_cannot_be_used(self):
        """A boards file that is missing, not JSON or of another shape ends the run with an error and exit code 2 before any request."""
        for data in ("not json", '"text"', "{}", '{"boards": {"name": "x"}}', '{"title_words": "Designer", "boards": []}',
                     '{"skip_words": "Intern", "boards": []}'):
            with self.subTest(data=data):
                done = self.boards(data, "--no-feeds", "--no-state")
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertTrue(done.stderr.startswith("error: "), done.stderr)
                self.assertNotIn("Traceback", done.stderr)
                self.assertEqual((done.stdout, self.requested()), ("", []))
        self.file.write_bytes('[{"name": "контора", "system": "lever", "slug": "x"}]'.encode("cp1251"))
        done = self.pulse("--boards", self.file, "--no-feeds", "--no-state")
        self.assertEqual((done.returncode, done.stderr.startswith("error: ")), (2, True), done.stderr)
        done = self.pulse("--boards", self.tmp / "missing.json", "--no-feeds", "--no-state")
        self.assertEqual(done.returncode, 2)

    def test_boards_file_with_a_bom(self):
        """A boards file saved with a BOM is read."""
        self.file.write_bytes(b"\xef\xbb\xbf" + json.dumps([{"name": "contoso", "system": "lever", "slug": "contoso"}]).encode("utf-8"))
        done = self.pulse("--boards", self.file, "--no-feeds", "--no-state")
        self.assertEqual(keys(done.stdout), ["web:contoso/lev-1"])

    def test_bamboohr_rippling_and_pinpoint_in_a_boards_file(self):
        """A boards file may name BambooHR, Rippling and Pinpoint boards: they are read like the others, and no note leaves them out."""
        self.fixtures.update({**bamboohr(), **rippling(), **pinpoint()})
        done = self.boards([{"name": "bluebird", "system": "BambooHR", "slug": "bluebird"},
                            {"name": "tailwind", "system": "Rippling", "slug": "tailwind", "company": "Tailwind Traders"},
                            {"name": "wideworld", "system": "Pinpoint", "slug": "wideworld"}], "--no-feeds", "--no-state")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(keys(done.stdout), ["web:bluebird/41", "web:bluebird/42", "web:tailwind/rp-0", "web:tailwind/rp-1",
                                             "web:wideworld/pp1", "web:wideworld/pp2"])
        self.assertEqual({cells[3] for cells in tagged(done.stdout, "NEW") if cells[1].startswith("web:tailwind/")}, {"Tailwind Traders"})
        self.assertEqual((attention(done.stdout), notes(done.stdout)), ([], []))
        self.assertIn("boards (portugal-boards.json): 3 boards, 8 open jobs", summary(done.stdout))


# ---------------------------------------------------------------- output

class Output(PulseCase):

    def test_cards_file(self):
        """--cards writes the shown cards as JSON (a new file in an existing folder) with the text and history.py's answer."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        target = self.cards_file.with_name("new-cards.json")
        self.ok("--no-feeds", "--no-state", "--cards", target)
        data = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(len(data), 1)
        self.assertEqual(sorted(data[0]), ["company", "history", "history_note", "key", "published", "source", "text", "title",
                                           "url", "where"])
        self.assertEqual((data[0]["key"], data[0]["history"]), ("web:northwind/a1b2", "new"))

    def test_cards_file_is_rewritten_when_nothing_is_new(self):
        """A run with nothing to show leaves an empty list in the cards file, not the cards of the run before."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        self.ok("--no-feeds", "--no-state", "--cards", self.cards_file)
        self.answer({"web:northwind/a1b2": ["skip", "excluded: location"]})
        self.assertIn("NOTHING NEW", self.ok("--no-feeds", "--no-state", "--cards", self.cards_file).splitlines())
        self.assertEqual(json.loads(self.cards_file.read_text(encoding="utf-8")), [])

    def test_non_ascii_on_a_cp1252_console(self):
        """With a cp1252 console the output is still written as UTF-8 and nothing crashes on Cyrillic, accented or Chinese titles."""
        title = "Дизайнер (UX) — Návrhář 设计"
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby_titles([title])
        done = self.pulse("--no-feeds", "--no-state", "--cards", self.cards_file,
                          env=self.env(PYTHONUTF8="0", PYTHONIOENCODING="cp1252"))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn(title, done.stdout)
        self.assertEqual(self.cards()["web:northwind/j0"]["title"], title)

    def test_nothing_new(self):
        """When no card is left the line NOTHING NEW follows the summary."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"], title_words="Pilot"))
        self.fixtures = ashby()
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(output.splitlines()[1:], ["NOTHING NEW"])
        self.assertIn("cards 0 | to look at 0", summary(output))

    def test_pipe_in_a_title_does_not_break_the_line(self):
        """A '|' inside a title is replaced, so that a card line always has its seven cells."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby_titles(["Product Designer | Payments | Remote"])
        line = tagged(self.ok("--no-feeds", "--no-state"), "NEW")[0]
        self.assertEqual(len(line), 7, line)
        self.assertEqual(line[2], "Product Designer / Payments / Remote")


# ---------------------------------------------------------------- the script's own fetch() against 127.0.0.1

class Fetch(PulseCase):

    def test_unmodified_script_reads_a_feed(self):
        """The script as it is reads an RSS feed over HTTP, follows a redirect, names itself in the User-Agent, leaves no __pycache__."""
        site = self.site([("/moved", {"status": 302, "headers": {"Location": "/feeds/jobs.rss"}}),
                          ("/feeds/", {"body": rss([{"title": "Product Designer", "link": "http://jobs.example/1",
                                                     "pubDate": rfc822(1)}]).encode("utf-8")})])
        self.write_candidate(candidate(feeds=[f"{site.url}/moved"], watch=False))
        output = self.ok("--no-state", stub=False)
        self.assertEqual(keys(output), ["feed:http://jobs.example/1"])
        self.assertEqual([path for path, _ in site.requests], ["/moved", "/feeds/jobs.rss"])
        self.assertIn("career-kit-pulse", site.requests[0][1]["user-agent"])
        self.assertEqual(list(self.root.rglob("__pycache__")) + list(PULSE.parent.glob("__pycache__")), [])

    def test_http_errors_reach_the_attention_line(self):
        """A 404, 429 or 500 from the host is reported with its code, and the script asks once."""
        site = self.site([(f"/{code}", {"status": code, "body": b"<html>error</html>"}) for code in (404, 429, 500)])
        self.write_candidate(candidate(feeds=[f"{site.url}/{code}" for code in (404, 429, 500)], watch=False))
        output = self.ok("--no-state", stub=False)
        for code in (404, 429, 500):
            self.assertEqual(len([line for line in attention(output) if f"/{code}: HTTP Error {code}" in line]), 1, output)
        self.assertEqual(len(site.requests), 3)

    def test_answers_that_are_not_a_feed(self):
        """A compressed answer that was not asked for, or an HTML page, is an attention line, not a traceback."""
        import gzip
        site = self.site([("/gzip", {"body": gzip.compress(rss([{"title": "Designer"}]).encode("utf-8")),
                                     "headers": {"Content-Encoding": "gzip"}}),
                          ("/html", {"body": b"<!DOCTYPE html><html><body>Please sign in</body></html>"})])
        self.write_candidate(candidate(feeds=[f"{site.url}/gzip", f"{site.url}/html"], watch=False))
        output = self.ok("--no-state", stub=False)
        self.assertEqual(len([line for line in attention(output) if line.startswith(f"attention: feed {site.url}/")]), 2, output)

    def test_extra_header_is_sent(self):
        """fetch() sends the headers a board needs (HiBob's companyidentifier) and returns the body as text."""
        site = self.site([("/api/job-ad", {"body": "{\"jobAdDetails\": [], \"note\": \"Привіт\"}".encode("utf-8")})])
        pulse = load_pulse()
        body = pulse.fetch(f"{site.url}/api/job-ad", {"companyidentifier": "litware"})
        self.assertEqual(json.loads(body)["note"], "Привіт")
        self.assertEqual(site.requests[0][1]["companyidentifier"], "litware")

    def test_host_that_stops_answering(self):
        """A host that stops in the middle of an answer ends in a timeout after the read timeout, not in a hang."""
        site = self.site([("/stall", {"body": rss([{"title": "Designer"}]).encode("utf-8")[:40], "hold": 20})])
        pulse = load_pulse()
        pulse.TIMEOUT = 0.5
        start = time.monotonic()
        with self.assertRaises(OSError):                               # TimeoutError is an OSError
            pulse.fetch(f"{site.url}/stall")
        self.assertLess(time.monotonic() - start, 10)


# ---------------------------------------------------------------- fixed in 2.11.0 (a review of the script)

class FixedWithKitHistory(PulseCase):
    real_history = True

    # Until 2.11.0: a watch-list name typed with two spaces in a row or a no-break space gave the key
    # "web:Northwind  Labs/<id>"; history.py printed the key with its spaces collapsed, known() did not find the
    # answer, and every run ended in HISTORY FAILED with the card UNCHECKED ("history.py answered 0 of 1 cards").
    def test_board_name_with_odd_spaces_is_checked_against_the_history(self):
        """A watch-list name with two spaces, a no-break space or a zero-width space is still checked against the history."""
        self.fixtures = ashby()
        for name in ("Northwind  Labs", "Northwind\u00a0Labs", "North\u200bwind"):
            with self.subTest(name=name):
                self.write_candidate(candidate([f"{name} | Ashby `northwind` | x"]))
                output = self.ok("--no-feeds", "--no-state")
                self.assertNotIn("HISTORY FAILED", output)
                self.assertEqual(len(keys(output, "NEW")), 1, output)
                self.assertEqual(attention(output), [])


class Fixed(PulseCase):

    # Until 2.11.0: word_list() ended the list at the first "." - also the one inside "Vue.js" -
    # so "Title words: C++, Vue.js, Backend, Designer." was read as "C++, Vue" and the other jobs were dropped
    # without a word.
    def test_title_words_with_a_dot_all_count(self):
        """Every title word of the watch list counts, also after a word with a dot such as Vue.js."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"], title_words="C++, Vue.js, Backend, Designer"))
        self.fixtures = ashby_titles(["C++ Developer", "Vue.js Engineer", "Backend Engineer",
                                      "Product Designer", "Office Manager"])
        output = self.ok("--no-feeds", "--no-state")
        self.assertEqual(sorted(cells[2] for cells in tagged(output, "NEW")),
                         ["Backend Engineer", "C++ Developer", "Product Designer", "Vue.js Engineer"])

    # Until 2.11.0: word_list() needed a "." after the list: "Skip titles with: Intern, Lead" at the end of the
    # Pulse entry, or on a sub-bullet of its own, gave no skip word and no line said so - interns and leads came
    # back as NEW every hour.
    def test_skip_words_without_a_closing_full_stop(self):
        """The skip words are read when no full stop follows them: at the end of the Pulse entry or of its sub-bullet."""
        feed = "https://feeds.example/jobs.rss"
        text = candidate(feeds=[feed], skip="Intern, Lead", watch=False)
        self.fixtures[feed] = rss([{"title": title, "link": f"https://feeds.example/{n}", "pubDate": rfc822(1)}
                                   for n, title in enumerate(["Design Intern", "Lead Product Designer", "Product Designer"])])
        entry = f"- Pulse: Feeds: `{feed}`. Skip titles with: Intern, Lead. Notify from score 80."
        for written in (entry.replace(" Notify from score 80.", "").rstrip("."),
                        f"- Pulse:\n  - Feeds: `{feed}`\n  - Skip titles with: Intern, Lead\n  - Notify from score 80"):
            with self.subTest(written=written):
                self.assertIn(entry, text)
                self.write_candidate(text.replace(entry, written))
                output = self.ok("--no-state")
                self.assertEqual([cells[2] for cells in tagged(output, "NEW")], ["Product Designer"])

    # Until 2.11.0: plain() took everything from a "<" to the next ">" for a tag - in plain text (Ashby's
    # descriptionPlain) and after it had unescaped "&lt;" in HTML - so "Response time <200 ms. Requirements: ...
    # Team >10" lost the requirements and "<li>&lt;3 years is fine</li>" vanished, with no [TEXT CUT].
    def test_text_between_a_less_than_and_a_greater_than_sign_is_kept(self):
        """The posting text keeps what stands between a literal '<' and a later '>', in plain text and in HTML."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x", "tailspin | Recruitee `tailspin` | x"]))
        self.fixtures = {**ashby_titles(["Product Designer"], text="Response time <200 ms.\nRequirements: Figma, Sketch, Miro.\n"
                                                                   "Team >10 people."),
                         **recruitee(description="<p>Experience</p><ul><li>&lt;3 years is fine</li><li>Sketch</li></ul>")}
        self.ok("--no-feeds", "--no-state", "--cards", self.cards_file)
        cards = self.cards()
        self.assertEqual(cards["web:northwind/j0"]["text"],
                         "Response time <200 ms.\nRequirements: Figma, Sketch, Miro.\nTeam >10 people.")
        self.assertEqual(cards["web:tailspin/701"]["text"], "Experience\n<3 years is fine\nSketch\nFigma")

    def test_comments_and_declarations_in_html_are_not_text(self):
        """HTML comments (WordPress blocks, Word's conditional comments and what they hide), declarations and tags are not text."""
        pulse = load_pulse()
        self.assertEqual(pulse.plain("<!-- wp:paragraph --><p>Design the app.</p><!-- /wp:paragraph -->"), "Design the app.")
        self.assertEqual(pulse.plain('<!--[if gte mso 9]><xml><o:p>x</o:p></xml><![endif]--><p class="a">Body<o:p></o:p></p>'
                                     "<?xml:namespace prefix = o /><!DOCTYPE html><b>bold</b> &amp; more"), "Body\nbold & more")

    # Until 2.11.0: fetch() checked DEADLINE only after read(65536) returned, which waits for 64 KB or the end, so
    # a host that sent a byte now and then (each within TIMEOUT) held the request - and the whole pulse - as long
    # as it liked.
    def test_deadline_ends_a_dripping_answer(self):
        """A host that drips its answer is given up after DEADLINE seconds."""
        site = self.site([("/drip", {"body": rss([{"title": "Product Designer"}]).encode("utf-8")[:60], "pause": 0.1})])
        pulse = load_pulse()
        pulse.TIMEOUT, pulse.DEADLINE = 2, 1
        start = time.monotonic()
        with self.assertRaises(OSError):                               # TimeoutError is an OSError
            pulse.fetch(f"{site.url}/drip")
        self.assertLess(time.monotonic() - start, 4)

    # Until 2.11.0: --cards in a folder that did not exist ended in a traceback with exit code 1 after the cards
    # were printed: no cards file for steps 3-6, and no state saved.
    def test_cards_file_in_a_folder_that_does_not_exist_yet(self):
        """--cards in a folder that does not exist yet writes the file and the run ends with exit code 0."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        self.answer({"web:northwind/a1b2": ["retry", "unread: budget"]})
        target = self.tmp / "scratch" / "pulse" / "cards.json"
        done = self.pulse("--no-feeds", "--cards", target)
        self.assertEqual(keys(done.stdout, "RETRY"), ["web:northwind/a1b2"])
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(sorted(self.cards(target)), ["web:northwind/a1b2"])
        self.assertTrue(self.state.exists())

    def test_cards_file_that_cannot_be_written(self):
        """A --cards path that cannot be written (a folder) is an attention line; the run ends with exit code 0 and saves its state."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = ashby()
        self.answer({"web:northwind/a1b2": ["retry", "unread: budget"]})
        done = self.pulse("--no-feeds", "--cards", self.cards_file.parent)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(keys(done.stdout, "RETRY"), ["web:northwind/a1b2"])
        self.assertEqual(len([line for line in attention(done.stdout) if "could not be written" in line]), 1, done.stdout)
        self.assertTrue(self.state.exists())

    # Until 2.11.0: half an emoji ("\ud83d", valid JSON) in a title or text stopped the cards file: encoding it
    # as UTF-8 raised, the run ended in a traceback with exit code 1, the cards file was left empty, no state saved.
    def test_half_of_an_emoji_does_not_stop_the_cards_file(self):
        """A lone surrogate in a title or text does not stop the cards file from being written."""
        self.write_candidate(candidate(["northwind | Ashby `northwind` | x"]))
        self.fixtures = {"https://api.ashbyhq.com/posting-api/job-board/northwind": json.dumps({"jobs": [
            {"id": "s1", "title": "Product Designer \ud83d", "location": "Remote", "jobUrl": "https://jobs.ashbyhq.com/northwind/s1",
             "descriptionPlain": "Join the party \ud83c and design."}]})}
        done = self.pulse("--no-feeds", "--no-state", "--cards", self.cards_file)
        self.assertEqual(keys(done.stdout), ["web:northwind/s1"])
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        card = self.cards()["web:northwind/s1"]
        self.assertEqual((card["title"], card["text"]), ("Product Designer ?", "Join the party ? and design."))

    # Until 2.11.0: a freehire row taken from Djinni without its own link got https://djinni.co/jobs/<id>/, which
    # does not open (references/sources.md, "Djinni").
    def test_freehire_row_from_djinni_links_to_its_freehire_page(self):
        """A freehire row taken from Djinni without its own link links to the job's freehire page, under the key djinni:<id>."""
        address = "https://freehire.me/api/v1/agent/jobs/search?category=design"
        self.write_candidate(candidate(feeds=[address]))
        self.fixtures[address] = json.dumps({"data": [{
            "public_slug": "design-djinni-1", "title": "Product Designer", "company": {"name": "Proseware"}, "posted_at": iso_z(3),
            "source": "djinni", "external_id": "700009", "url": "", "description": "Text"}]})
        self.ok("--no-state", "--cards", self.cards_file)
        self.assertEqual(self.cards()["djinni:700009"]["url"], "https://freehire.me/jobs/design-djinni-1")

    # Until 2.11.0: a candidate.md saved as windows-1251 or UTF-16 ended every run in a traceback (UnicodeDecodeError,
    # exit code 1).
    def test_candidate_md_that_is_not_utf8_is_named(self):
        """A candidate.md that is not UTF-8 ends the run before any request with an error that names it and exit code 2."""
        self.fixtures = ashby()
        for encoding in ("cp1251", "utf-16"):
            with self.subTest(encoding=encoding):
                (self.root / "career" / "candidate.md").write_bytes(
                    candidate(["northwind | Ashby `northwind` | наймають дизайнерів"]).encode(encoding))
                done = self.pulse("--no-feeds", "--no-state")
                self.assertEqual((done.returncode, done.stdout, self.requested()), (2, "", []))
                self.assertTrue(done.stderr.startswith("error: ") and "candidate.md" in done.stderr, done.stderr)
                self.assertIn("UTF-8", done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    # Until 2.11.0: read_board() cut "where" to 120 characters after " (remote)" was added, so a remote job posted
    # in many places lost the mark - and the board-list run sorts cards out by this field without reading them.
    def test_remote_mark_survives_a_long_location_list(self):
        """A remote job with a long list of places keeps its '(remote)' mark, in the cards file and in the printed line."""
        places = (("Amsterdam", "Netherlands"), ("Barcelona", "Spain"), ("Berlin", "Germany"), ("Dublin", "Ireland"),
                  ("Milan", "Italy"), ("Lisbon", "Portugal"), ("London", "United Kingdom"), ("Paris", "France"),
                  ("Vienna", "Austria"))
        output, cards = self.board("adatum | Workable `adatum` | x", workable(places=places))
        where = cards["web:adatum/W1"]["where"]
        self.assertTrue(where.startswith("Amsterdam, Netherlands; ") and where.endswith("… (remote)"), where)
        self.assertLessEqual(len(where), 120)
        printed = tagged(output, "NEW")[0][6]
        self.assertTrue(printed.endswith("… (remote)") and len(printed) <= 100, printed)

    # Until 2.11.0: an RSS item without <link> (its address only in <guid>, which RSS 2.0 allows) got the key
    # "feed:" and no URL; all such items shared that key and the de-duplication kept the first one only.
    def test_feed_items_with_the_address_only_in_guid(self):
        """Feed items that carry their address only in <guid> are separate cards; items with no address at all are named."""
        feed = "https://feeds.example/jobs.rss"
        self.write_candidate(candidate(feeds=[feed], watch=False))
        self.fixtures[feed] = rss([{"title": title, "guid": f"https://jobs.example/{n}", "pubDate": rfc822(1)}
                                   for n, title in enumerate(["Product Designer", "Senior UX Designer", "Design Lead"])]
                                  + [{"title": "Designer without an address", "pubDate": rfc822(1)}, {"title": "UX Designer, no address"}])
        output = self.ok("--no-state")
        self.assertEqual(sorted(cells[5] for cells in tagged(output, "NEW")), [f"https://jobs.example/{n}" for n in range(3)])
        self.assertEqual(keys(output), [f"feed:https://jobs.example/{n}" for n in range(3)])
        self.assertEqual(attention(output), [f"attention: feed {feed}: 2 item(s) without <link> or <guid> were left out"])

    # Until 2.11.0: fetch() decoded every answer as UTF-8, so a feed in the windows-1251 it declared gave titles of
    # U+FFFD signs that no skip word could match.
    def test_feed_in_another_encoding(self):
        """A feed that declares windows-1251 (in its Content-Type or only in its XML declaration) is read in windows-1251."""
        body = rss([{"title": "Дизайнер", "link": "http://jobs.example/1", "pubDate": rfc822(1)}])
        declared = body.replace('encoding="UTF-8"', 'encoding="windows-1251"').encode("cp1251")
        site = self.site([("/header", {"body": declared, "headers": {"Content-Type": "application/rss+xml; charset=windows-1251"}}),
                          ("/xml", {"body": declared, "headers": {"Content-Type": "application/xml"}})])
        for path in ("/header", "/xml"):
            with self.subTest(path=path):
                self.write_candidate(candidate(feeds=[site.url + path], watch=False))
                output = self.ok("--no-state", stub=False)
                self.assertEqual([cells[2] for cells in tagged(output, "NEW")], ["Дизайнер"])

    def test_answers_are_utf8_unless_they_are_not(self):
        """An answer that is valid UTF-8 is read as UTF-8 whatever it declares (a BOM dropped); another one in what it declares."""
        pulse = load_pulse()
        text = "Дизайнер, Café"
        self.assertEqual(pulse.decode(text.encode("utf-8")), text)
        self.assertEqual(pulse.decode(text.encode("utf-8"), "windows-1251"), text)          # a wrong label changes nothing
        self.assertEqual(pulse.decode(b"\xef\xbb\xbf" + b'{"jobs": []}'), '{"jobs": []}')
        self.assertEqual(pulse.decode("Дизайнер".encode("cp1251"), "windows-1251"), "Дизайнер")
        self.assertEqual(pulse.decode("Café".encode("latin-1"), "iso-8859-1"), "Café")
        self.assertEqual(pulse.decode(b"caf\xe9 \xff", "no-such-charset"), "caf\ufffd \ufffd")

    # Until 2.11.0: the note for a boards file named at most 20 of the boards it left out and ended with " ...";
    # the 21st and later were never named, so the user could neither read them by hand nor drop them.
    def test_every_board_left_out_is_named(self):
        """Every board of another system in a boards file is named in the note, also with more than 20 of them."""
        boards = [{"name": f"company{n:02d}", "system": "workday", "slug": f"company{n:02d}/wd3/careers"} for n in range(25)]
        listed = self.tmp / "boards.json"
        listed.write_text(json.dumps(boards), encoding="utf-8")
        self.write_candidate(candidate([]))
        output = self.ok("--boards", listed, "--no-feeds", "--no-state")
        self.assertEqual(len(notes(output)), 1)
        self.assertEqual([board["name"] for board in boards if f"{board['name']} (workday)" not in output], [])
        self.assertEqual(self.requested(), [])

    # Until 2.11.0: bullet() knew only "-" and "*": a Watch list written with "+" bullets was not read, and a "+"
    # board line under a "-" entry named the board "+ northwind" (key "web:+ northwind/<id>").
    def test_plus_bullets(self):
        """A Watch list written with '+' bullets, Markdown's third bullet sign, is read like one written with '-'."""
        self.fixtures = ashby()
        plain_text = candidate(["northwind | Ashby `northwind` | x"])
        for text in (plain_text.replace("- Watch list", "+ Watch list").replace("  - northwind", "  + northwind"),
                     plain_text.replace("  - northwind", "  + northwind")):
            with self.subTest(text=text.splitlines()[7:9]):
                self.write_candidate(text)
                output = self.ok("--no-feeds", "--no-state")
                self.assertEqual(keys(output), ["web:northwind/a1b2"])

    # Until 2.11.0: when() read a date without a time (Workable's published_on "2026-11-20") as midnight UTC and
    # printed it in local time, so west of UTC the card said 2026-11-19T19:00-05:00 - the day before.
    def test_date_without_a_time_keeps_its_day_west_of_utc(self):
        """A date-only 'published' value is printed as that date, also in a time zone west of UTC."""
        probe = self.tmp / "probe.py"
        probe.write_text("import datetime as d\nprint(d.datetime(2026, 11, 20, 12, tzinfo=d.timezone.utc)"
                         ".astimezone().utcoffset().total_seconds())\n", encoding="utf-8")
        if run(probe, cwd=self.tmp, env=child_env(TZ="EST5EDT")).stdout.strip() != "-18000.0":
            self.skipTest("this system does not take the time zone from TZ")
        self.write_candidate(candidate(["adatum | Workable `adatum` | x"]))
        self.fixtures = workable()
        done = self.pulse("--no-feeds", "--no-state", env=self.env(TZ="EST5EDT"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(tagged(done.stdout, "NEW")[0][4], "2026-11-20", done.stdout)

    # Until 2.11.0: on Python 3.10 an ISO date with an offset written without a colon ("+0900", as PHP's ISO 8601
    # format writes it) could not be read (3.11 and later read it), so such a feed item was kept whatever its age.
    def test_iso_dates_with_an_offset_without_a_colon(self):
        """Feed dates like 2026-12-01T10:00:00+0900 are read on every Python version: the 72-hour window applies to them."""
        east = dt.timezone(dt.timedelta(hours=9))
        feed = "https://feeds.example/jobs.rss"
        self.write_candidate(candidate(feeds=[feed], watch=False))
        self.fixtures[feed] = rss([{"title": f"Designer {hours}", "link": f"https://feeds.example/{hours}",
                                    "pubDate": ago(hours).astimezone(east).strftime("%Y-%m-%dT%H:%M:%S%z")} for hours in (71, 73)])
        output = self.ok("--no-state")
        self.assertEqual(keys(output), ["feed:https://feeds.example/71"])
        pulse = load_pulse()
        self.assertEqual(pulse.parse_time("2026-12-01T10:00:00.5-0530"),
                         dt.datetime(2026, 12, 1, 10, 0, 0, 500000, tzinfo=dt.timezone(-dt.timedelta(hours=5, minutes=30))))


if __name__ == "__main__":
    unittest.main()
