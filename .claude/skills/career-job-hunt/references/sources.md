# Job boards - search patterns and quirks

URL parameters are the fastest way to apply filters, but boards change them. Treat
each pattern as a starting point: after loading, confirm on the page that the filters
are really applied (remote, date, sort). If a parameter stopped working, set the
filter through the page UI and note the new URL in the run notes.

`<q>` = URL-encoded query, for example `Product%20Designer`.

Public boards (readable without the user's session, also through a plain web fetch or
RSS): DOU and Djinni, the national boards of each search region (`references/regions.md`),
the remote boards (see "Remote boards") and the company job boards of a watch list (see
"Watch list").
LinkedIn needs the signed-in session. Indeed is read through its own connector where the
user has connected it (see "Indeed"); its site works without a session but shows security
checks more often.

Which of these sources each search region uses, with which values (LinkedIn `geoId`, Indeed
country site, remote-board country filters), and the national boards of each region:
`references/regions.md`. This file says how to read a source; that one says where.

## Contents
- Regions and their national boards: `references/regions.md`
- LinkedIn, and the posts of the user's connections
- Indeed
- DOU
- Djinni
- Watch list (company job boards)
- Remote boards
- Public Telegram channels
- Finding more company boards
- Reading pages with the browser tools
- Building queries for any board

## LinkedIn (needs the user's signed-in session)

Checked live in November 2026: job search runs on a new page with "AI search". The
old `/jobs/search/` address still opens but redirects and silently drops `location`,
`f_WT` and `sortBy`.

- Pace: one page at a time. When `candidate.md` sets pauses for LinkedIn, wait them
  before every click and scroll (the script scrolls below included) and between page
  loads, with the browser's wait action; a random pause gets a new length each time.
- Search: `https://www.linkedin.com/jobs/search-results/?keywords=<q>&geoId=<geo>&f_TPR=r604800`
  - `geoId`: the location. Ukraine `102264497`, EMEA `91000007`; the values for the
    other search regions are in `references/regions.md`. For any other place choose it
    in the location dropdown next to the result count and copy the `geoId` the site puts
    in the address.
  - `f_TPR=r604800` last 7 days (`r86400` 24 h, `r1209600` 14 days, `r2592000` 30).
  - Remote: click the "Remote" chip once and reuse the parameter the site adds to the
    address (observed: `f_SAL=f_SA_id_225001%3A272001`). `f_WT=2` no longer works.
  - There is no sort parameter; the time window does the job.
- Always read the header line "N results <place>" and the active chips: they show
  whether location, date and Remote were really applied.
- The result list is plain text: title, company, location, age. **Cards carry no job
  ID and no link.** The ID appears only for the opened card - as `currentJobId` in
  the address and as a `/jobs/view/<id>/` link in the detail pane. To open one
  specific card without clicking through the list, search for its title plus company
  (`keywords=<title> <company>`): it comes up first and is opened automatically.
- Below the exact matches LinkedIn adds "more results that may not be exact matches"
  - judge those by title as usual.
- The location line ("Ukraine (Remote)", "Brno (Remote)") is the employer's
  eligibility scope: remote *within that place*. A regional scope such as EMEA mostly
  returns single-country remote roles.
- "Reposted" means an older vacancy - keep it but say so.
- Do not use Easy Apply, Save, or follow buttons.

### Posts of the user's connections (a second LinkedIn source, after Jobs)

Recruiters often announce a vacancy only in a post. Keep the connections filter on: an
unfiltered post search is too broad.

- Search: `https://www.linkedin.com/search/results/content/?keywords=<q>&datePosted=%22past-week%22&sortBy=%22date_posted%22&postedBy=%5B%22first%22%5D`
  - `postedBy=["first"]` = 1st-degree connections, `datePosted`: `past-24h`, `past-week`,
    `past-month`. Check that the chips read Posts, Latest, Past week, 1st connections.
  - `<q>`: "hiring" plus the main job title, for example `hiring Product Designer`. One
    query, a second one ("<title> vacancy") only when the first returned nothing new:
    these pages count against the budget.
  - Window: 7 days on every run, the first run 30; posts already read are removed by
    `seen.json`. When the run has its own shorter window, this one still applies to posts.
  - Write the query in English; try another language only when the English query is empty.
- The list loads a few posts at a time: scroll to the bottom with a script and wait, two or
  three times, until no new posts appear, then read the whole page with the page-text tool.
  Read only `main`: the chat overlay is private, do not read, quote or save it.
- A post counts when its author hires or passes on a vacancy that Jobs does not list (a
  vacancy that Jobs lists is taken from there). Leave out people who look for work and
  course adverts.
- The author's headline is the employer or the agency, not always the hiring company: take
  the company from the post. "Anonymous" when it is not named.
- Link: the post's own permalink. Cards have no link, but the post's data holds its ID. Run
  this after the scroll; it prints each author and ID (`share`, `activity` or `ugcPost`):

  ```js
  (()=>{const id=e=>{const k=Object.keys(e).find(k=>k.startsWith('__reactProps'));if(!k)return'';const seen=new WeakSet();let s='';try{s=JSON.stringify(e[k],(_,v)=>{if(v&&typeof v==='object'){if(seen.has(v)||v instanceof Node)return;seen.add(v)}return v})||''}catch(x){}return(s.match(/(?:share|activity|ugcPost):\d{15,}/)||[''])[0]};const out=[];document.querySelectorAll('main button[aria-label^="Open control menu for post by"]').forEach(b=>{const who=b.getAttribute('aria-label').slice(30);let c=b,f='';for(let i=0;i<14&&c&&c.tagName!=='MAIN'&&!f;i++,c=c.parentElement){if((c.innerText||'').length<200)continue;for(const e of [c,...c.querySelectorAll('*')]){f=id(e);if(f)break}}out.push(who+' -> '+(f||'none'))});return out.join('\n')})()
  ```

  Open `https://www.linkedin.com/feed/update/urn:li:share:<id>/` once for each post that may
  be recommended (`urn:li:activity:` / `urn:li:ugcPost:` for the other kinds) and check that
  the author and the text are the right ones. "none" or a wrong post: no row in the tables,
  the author and title go to the run notes so that the user can find the post.
- Key in `seen.json`: `linkedin:<id of the post>`. Job IDs are shorter, so they never mix.
- Report source: "LinkedIn post, <author> (1st-degree), <age>". Never like, comment,
  repost, connect or message from here. The way to apply is usually a message to the author:
  `career-apply`.

## Indeed (its connector first; the site on the user's say-so)

Indeed's terms (Site Rules, last updated September 2026) forbid using "any automated system
(bots, scrapers, spiders, AI or Agentic AI)" to read the site without its written
permission. What it permits is its own connector for AI assistants: the "Indeed" connector
in Claude's connector directory (in beta in December 2026; the user signs in to Indeed once).

- **The connector is connected: use it and do not open indeed.com.** Its job search takes a
  title or keywords, a location and an employment type and returns titles, companies,
  locations, salaries and application links; its job details take a job ID and return the
  description, requirements and company information. Run the same queries as on a board and
  filter by hand what the search cannot (freshness, the remote scope, the country). A search
  call counts as a result page and a details call as a description in the budget. Only search
  and details are used here. Key `indeed:<jk>` when the ID or the link carries the
  16-character job key, otherwise `indeed:<the connector's job ID>`; `url` is the link the
  search returned. Where its fields differ from this, trust what the tool returns and say so
  in the run notes.
- **It is not connected.** Say once what the terms say and that the connector exists;
  connecting it is the user's step. Search Indeed in the browser only when the user, knowing
  this, wants it, and record the choice in `candidate.md` ("Job boards to search": `Indeed
  (browser; told about its terms on <date>)`). Until a choice is recorded, an unattended run
  leaves Indeed out and puts one line about this into its run notes.

In the browser (session optional; country sites differ):

- Search: `https://<cc>.indeed.com/jobs?q=<q>&l=<location or Remote>&fromage=7&sort=date`
  - `<cc>`: `www` (US), `uk`, `de`, `nl`, `ca`, `ie`, ... Pick the sites that match
    the candidate's eligibility and exclusions in `candidate.md`.
  - `fromage=7` last 7 days (1, 3, 7, 14).
  - Remote filter: the "Remote" chip in the UI (it adds an `sc=` parameter that is
    not stable - click the chip rather than hard-coding it).
- Job ID: `jk=<16 hex chars>` in card links; canonical link
  `https://<cc>.indeed.com/viewjob?jk=<jk>` - the card's link without its tracking part,
  so this is the `url` to store even though the description is read in the side pane.
- Read descriptions in the search page's side pane, the site's normal view: click
  the card (the URL gets `vjk=<jk>`), then read the pane's text.
- A security check ("additional verification", Cloudflare) can appear on any page.
  Never try to pass it or get around it: skip Indeed for this run, record its cards
  as `unread`, and tell the user - it usually works again after they pass the check
  once by hand.
- "Remote in <city>" means remote within that area. US postings are typically W2 /
  US-authorization only unless they say otherwise.
- Boolean `OR` is unreliable - run separate queries.
- Ignore sponsored cards with placeholder-looking keys.

## DOU (jobs.dou.ua - public, Ukrainian market)

- List: `https://jobs.dou.ua/vacancies/?category=<Category>&exp=<exp>&remote`
  - categories as in the site's dropdown (e.g. `Design`, `Project Manager`, `.NET`,
    `Front End`, `DevOps`, `AI/ML`); `exp`: `0-1`, `1-3`, `3-5`, `5plus`;
    `remote` flag = remote; `city=<City>` for offices.
  - Free-text: `https://jobs.dou.ua/vacancies/?search=<q>`
- The list loads ~20 items with a "more vacancies" button ("Більше вакансій"); items
  are newest first with a date on each card. Stop when dates fall outside the window.
- The card date is the date of the latest re-publication. Vacancy IDs grow over time,
  so an ID far below its neighbours is an old vacancy that was bumped - keep it, but
  mark it "republished".
- Job ID: the number at the end of `/companies/<company>/vacancies/<id>/`.
- RSS for a quick first pass (if a fetch tool is available; the pulse reads it every hour,
  SKILL.md "Pulse"):
  `https://jobs.dou.ua/vacancies/feeds/?category=<Category>&remote`
- Postings are in Ukrainian or English; salary is shown when the employer gives it.
  The company page on DOU has reviews and size - useful for the "company type".

## Djinni (djinni.co - Ukrainian market, salary-transparent; public)

- Search: `https://djinni.co/jobs/?primary_keyword=<Category>&employment=remote&exp_level=<exp>`
  - `primary_keyword`: the site's own category key. Keys are not always the visible
    label, and an unknown key is **silently ignored** - the site then returns the
    unfiltered list. Pick the specialization in the page's filter once, copy the
    value the site puts in the URL, and reuse it (repeat the parameter for several
    categories).
  - `exp_level`: `no_exp`, `1y`, `2y`, `3y`, `5y`, ... - an **exact** value ("5
    years required"), not "at least": for an experienced candidate leave it out and
    read the experience from the card, otherwise most roles disappear;
  - `employment=remote`; `english_level=`; `salary=<min USD>`;
  - location scope: `region=` with `UKR`, `eu`, `other` or `worldwide`; a specific
    country through `country=`;
  - free text: `all_keywords=<q>` (underscore), or the search box.
- After loading, compare the result count and the active filter chips with what was
  asked for. A count in the thousands means a parameter was ignored.
- There is no date filter. The list is newest first: read down and stop at the first
  card older than the freshness window.
- Job ID: the number in `/jobs/<id>-<slug>/`. A vacancy page does **not** open by ID
  alone (`/jobs/<id>/` returns 404) - take the full link from the card.
- Cards show salary range, experience, English level, company type (product /
  outsource / outstaff / agency), views and applications - capture salary and type.
- Some details and salary filters may need the user's signed-in candidate account;
  if a login wall appears, read what is public and note it.
- RSS: `https://djinni.co/jobs/rss/?primary_keyword=<Category>` - full text and the exact
  publication time of each posting, no company field (read it in the text). An unknown key
  returns the unfiltered feed: each item's `<category>` shows the key it really has. A key
  with a space is URL-encoded (`%20`).
- Do not press "Apply" ("Відгукнутись").

## Watch list (company job boards)

`candidate.md` may list companies to watch: employers that hire where the candidate can
work but open a fitting role only now and then, and close it fast. Their own job board
shows such a role the day it opens, often before the big boards do. Read every board on
the list in every run, scheduled runs included.

- **How.** A plain request (curl or a web-fetch tool), no browser and no sign-in. The
  list gives each company's system and endpoint; the patterns are below. One request
  per board (one per page where the system pages: SmartRecruiters, Rippling): watch-list
  boards do not count against the page budget, the descriptions read from them count
  against the ~25.
- **Titles only.** From each board keep the jobs whose title matches the target titles
  in `candidate.md` and their usual synonyms (for a product designer: "Product
  Designer", "UX", "UI", "Design"); the watch list may set its own title words. Do not
  read the other postings.
- **No date window.** A board lists only open jobs, so every matching job is a card,
  whatever its date; `history.py` removes what earlier runs saw. A job published long
  ago gets "posted <date>" in the report.
- **History.** Cards go through `history.py match` like any others. Key
  `web:<company>/<job id>`: `<company>` is the short lowercase name the watch list
  gives, `<job id>` the system's own ID (below). Every board needs a name of its own: two
  boards with one name share their keys, and a job is lost when their IDs are alike; when the
  script says so, ask the user to rename one. Two countries of one SmartRecruiters company
  (`acme/de`, `acme/pl`) may share a name: their IDs never clash. "N row(s) could not be read" means that jobs of
  that source are missing: open it by hand and name it in the last message. The same job found on LinkedIn or a
  remote board comes back as `seen` or "same title".
- **Eligibility is read on the posting**: the location list, "remote within ...",
  "must be located in ...", the countries of the legal entity. The watch-list note
  says where the company *has* hired, not where this job is open; when the posting
  does not settle it, the card goes to "Needs checking".
- **Errors.** A board that fails (an HTTP error, a changed format, a slug that no
  longer exists) is skipped for this run and named in the run notes with the code. An
  empty board is a normal result.
- **Report.** Source column: "<Company> careers (<system>)". One line in the run notes:
  "Watch list: N boards read, M open jobs, K matching titles, J new" plus failed boards.

Endpoints by system (checked December 2026):

| System | List of open jobs | Job ID · link | Notes |
|---|---|---|---|
| Ashby | `https://api.ashbyhq.com/posting-api/job-board/<slug>` → `jobs[]` | `id` · `jobUrl` | `title`, `location`, `secondaryLocations[].location`, `isRemote`, `publishedAt`; the full text is in the same response (`descriptionPlain`). The slug is the last part of `jobs.ashbyhq.com/<slug>`; a careers page that hides the board shows it in its "Apply" link. |
| Lever | `https://api.lever.co/v0/postings/<slug>?mode=json` (EU accounts: `api.eu.lever.co`) | `id` · `hostedUrl` | `text` is the title; `categories.location` / `allLocations`, `workplaceType`, `createdAt` (ms); text in `descriptionPlain` and `lists`. `[]` means no open jobs. |
| Greenhouse | `https://boards-api.greenhouse.io/v1/boards/<token>/jobs` | `id` · `absolute_url` | Serves boards shown on `job-boards.eu.greenhouse.io` too. `title`, `location.name`, `first_published`, `updated_at`; text: `.../jobs/<id>` (`content`, HTML-escaped). The list is read without `?content=true` (a big board is megabytes with it); the pulse fetches the text only for the jobs it shows. 404 = the board was switched off. |
| Workable | `https://apply.workable.com/api/v1/widget/accounts/<account>` → `jobs[]` | `shortcode` · `https://apply.workable.com/j/<shortcode>` | One row per location: merge rows by `shortcode` and join `locations[].country` - the joined list is the eligibility. `telecommuting`, `published_on`. An account with `"jobs": []` may simply be unpublished. The job page is a script shell; the text is at `https://apply.workable.com/api/v2/accounts/<account>/jobs/<shortcode>` (`description`, `requirements`, `benefits`, `locations[]`). |
| Recruitee | `https://<company>.recruitee.com/api/offers/` → `offers[]` | `id` · `careers_url` | `title`, `location`, `remote`, `published_at`; text in `description` and `requirements`. |
| Personio | `https://<company>.jobs.personio.de/xml` | `<id>` · `https://<company>.jobs.personio.de/job/<id>` | `<name>` is the title; `<office>`, `<additionalOffices>`, `<createdAt>`; text in `<jobDescriptions>`. The subdomain is on the company's careers page (it is not always the brand name). |
| HiBob | `https://<subdomain>.careers.hibob.com/api/job-ad` with the header `companyidentifier: <subdomain>` (401 without it) | `id` · `https://<subdomain>.careers.hibob.com/jobs/<id>` | `jobAdDetails[]`: `title`, `site`, `country`, `employmentType`, `publishedAt`; the text is `description`, `responsibilities` and `requirements` together (HTML). |
| Screenloop | `https://app.screenloop.com/careers/<company>` (page, no API) | `id` · `https://app.screenloop.com/careers/<company>/job_posts/<id>` | The page carries the job posts as HTML-escaped JSON: unescape it and read the `"jobPosts":[…]` array - each post has `id`, `name` (the title) and `location.name`; the nested `job` and `department` objects are not posts. The job page carries the text the same way (`"description":"…"`). The location record can be an ATS default - read the posting. |
| SmartRecruiters | `https://api.smartrecruiters.com/v1/companies/<company>/postings?limit=100&offset=<n>` → `content[]`; a watch-list slug `<company>/<code>` adds `&country=<code>` (ISO code, lowercase) and keeps one country's jobs of a big board | `id` · `https://jobs.smartrecruiters.com/<company>/<id>` | `name` is the title; `location` (`fullLocation`, `remote`, `hybrid`), `releasedDate`; page by `offset` up to `totalFound`. The text is at `.../companies/<company>/postings/<id>` → `jobAd.sections` (`jobDescription`, `qualifications`, `additionalInformation`; HTML in `text`). The company ID is case-sensitive (`Northwind2` is not `northwind2`). |
| Teamtailor | `https://<careers host>/jobs.rss` (`<account>.teamtailor.com` or the company's own host) | number in the link `/jobs/<id>-...` · `link` | RSS of all open jobs with the full text in `description`; `pubDate`, `remoteStatus` (none / hybrid / fully), places in `tt:locations/tt:location/tt:name` (namespace `https://teamtailor.com/locations`). |
| Breezy | `https://<company>.breezy.hr/json` → a list | `id` · `url` | `name` is the title; `locations[]` (`city`, `country.name`, `is_remote`), `published_date`. No text in the list: read the job page (`url`). |
| Comeet | `https://www.comeet.com/jobs/<company>/<company uid>` (page; the slug is both parts, e.g. `northwind/12.345`) | `uid` · `url_active_page` | The page carries `COMPANY_POSITIONS_DATA = [...]` (JSON): `name` is the title; `location` (`name`, `city`, `country`), `workplace_type`, `time_updated`; text in `custom_fields.details[]` (`name`, HTML `value`). |
| BambooHR | `https://<tenant>.bamboohr.com/careers/list` with the header `Accept: application/json` → `result[]` (`meta.totalCount`) | `id` · `https://<tenant>.bamboohr.com/careers/<id>` | `jobOpeningName` is the title; `location` (`city`, `state`), `atsLocation` (`country`), `isRemote`, `employmentStatusLabel`. The text is on the job page. A careers form may carry a visible CAPTCHA - that step stays with the user. |
| Rippling | `https://ats.rippling.com/api/v2/board/<slug>/jobs` → `items[]` | `id` · `url` | `name` is the title; `department`, `locations[]`; page by `page` up to `totalPages`. The text is on the job page. The slug is the part after `ats.rippling.com/` in the careers link. |
| Pinpoint | `https://<slug>.pinpointhq.com/postings.json` → `data[]` | `id` · `url` | `title`, `location` (`city`, `name`), `workplace_type`, `employment_type`; the text is in the same answer (`description`, `key_responsibilities`, `skills_knowledge_expertise`, `benefits`, HTML). |
| Workday | `POST https://<tenant>.<wdN>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs` with JSON `{"appliedFacets":{},"limit":20,"offset":0,"searchText":"<query>"}` | `externalPath` · the careers URL + `externalPath` | Expected: `jobPostings[]` (`title`, `locationsText`, `postedOn`), `total`. `<tenant>`, `wdN` and `<site>` come from the careers URL `https://<tenant>.<wdN>.myworkdayjobs.com/<site>`; a wrong `<site>` answers 404 or an HTML page. Not confirmed here: in December 2026 most plain requests got 429 or 404. One request per board, never a loop; on 429 skip the board for the run. |
| Own careers page | the page itself | the job's own link | Read the job list (title and link). When the list is filled by a script, look for where it comes from: JSON embedded in the page, a request the page makes, or an ATS in the job's "Apply" link - then use that system's row. |
| Djinni / DOU company page | `https://djinni.co/jobs/company-<slug>/`, `https://jobs.dou.ua/companies/<slug>/vacancies/` | board ID · card link | For companies that post only on these boards; key `djinni:<id>` / `dou:<id>` as in a normal search. |

For a system not in the table, use its public job-board API if it has one, otherwise its
page; note the pattern in the run notes so that it can be added here.

## Remote boards (public APIs, no sign-in)

Remote-job boards collect postings from many small employers that no company list holds.
Their location labels are often wrong ("includes <country>" for a job that wants EU work
authorization): a card from them is never recommended until the employer's own posting is
read. Keys: `<board>:<job id>` (`jobicy:`, `remotive:`, `workingnomads:`, `landingjobs:`,
`arbeitnow:`, `startupjobs:`, `remotefirstjobs:`, `remoteyeah:`, `euremotejobs:`,
`freehire:`, `hn:`); Himalayas: `himalayas:<companySlug>/<jobSlug>`, the two last parts of
`guid` (older entries also use `him:`); RemoteRocketship: `rr:<company slug>/<job slug>`.
An aggregator (freehire, RemoteRocketship, Telegram channels) often points to a job that
another source already gave: when its card names the employer's own ATS link, match that
link too. The same job on the employer's board comes back from
`history.py` as `seen` or "same title". When the Pulse entry in `candidate.md` names a
Himalayas feed, the pulse reads Himalayas every hour and a board-list run leaves it out.
Checked December 2026 with a plain request:

| Board | Request | Fields |
|---|---|---|
| Himalayas | `https://himalayas.app/jobs/api/search?q=<query>&country=<country>&sort=recent&page=<n>` (20 per page; `sort=recent` gives newest first - without it the order is by relevance and a 72-hour window keeps almost nothing; `country=` keeps jobs open to that country, worldwide ones included - the country's English name, `United%20States`; `q` also searches the text, so filter the titles) | `title`, `companyName`, `locationRestrictions` (a list of countries; empty = worldwide), `timezoneRestrictions`, `pubDate` (epoch seconds), `minSalary` / `maxSalary`, `applicationLink`, `guid` (the job's page, also its ID) |
| Jobicy | `https://jobicy.com/api/v2/remote-jobs?count=50&geo=europe&tag=<query>` (legacy; the notice in the answer names the new endpoint `https://jobicy.com/api/jobs`, same parameters; `geo=` takes a country or region - `usa`, `uk`, `canada`, `europe` - and matches inclusively: a `geo=ukraine` search also returns Europe-wide jobs, so read `jobGeo`) | `id`, `url`, `jobTitle`, `companyName`, `jobGeo`, `jobLevel`, `pubDate`, text in `jobDescription` |
| Remotive | `https://remotive.com/api/remote-jobs?category=design` (also `?search=<query>`) | `id`, `url`, `title`, `company_name`, `candidate_required_location`, `publication_date`, `salary`, text in `description` |
| Working Nomads | `https://www.workingnomads.com/api/exposed_jobs/` (the latest jobs of all fields) | `url` (`/job/go/<id>/`), `title`, `company_name`, `category_name`, `location`, `pub_date`, text in `description` |
| Landing.jobs | `https://landing.jobs/api/v1/jobs?limit=50&offset=<n>` | `id`, `url`, `title`, `remote`, `locations[]` (city, country code), `published_at`, `gross_salary_low` / `high` (EUR a year), text in `role_description` and `main_requirements` |
| Arbeitnow | `https://www.arbeitnow.com/api/job-board-api` (mostly Germany, much of it in German) | `slug`, `url`, `title`, `company_name`, `remote`, `location`, `created_at` (epoch seconds), text in `description` |
| freehire | `https://freehire.me/api/v1/jobs/search?category=<category>&countries=<ISO code, lowercase>&work_mode=remote&posted_within_days=<n>&limit=100` (an open aggregator of several hundred sources - company ATS boards and job boards; `/api/v1/agent/jobs/search` takes the same filters and adds the full text, `description_format=text`). Values of one filter are ORed, different filters ANDed; `regions`, `countries` and `cities` form one OR-group, so name only the place you mean. `source_exclude=<source>` (repeatable) drops boards that are read elsewhere. Valid values: `/api/v1/jobs/facets`. Check `meta.ignored_params` / `meta.ignored_values` - a misspelt filter is dropped silently. Free without a key for personal, non-commercial use (300 requests a minute); its `llms.txt` asks callers to name their project in the `User-Agent` | `public_slug` (key), `title`, `company.name`, `countries[]`, `regions[]`, `work_mode`, `posted_at`, `source`, `external_id` (for an ATS row `<board>:<job id>` - rebuild the employer's link from it), `reality` (`class`: fresh / stale / likely-evergreen, `repost_count`, `fake_freshness`), `apply_url` (a freehire redirect: give it to the user, do not fetch it - robots.txt disallows `/api/v1/go/`); `url` is often empty. The country list can be wrong ("Spain only" tagged with other countries) |
| startup.jobs | RSS `https://startup.jobs/feeds/jobs?role=<role slug>&workplace=remote` | `title` ("<role> at <company>"), `link` (the job ID is the number at the end of its path), `pubDate`, `guid`; `description` is a one-line summary with the place on its last line. The job pages answer 403 to plain requests: the full text comes from freehire (`source=startupjobs`) or the employer's own board |
| RemoteRocketship | page `https://www.remoterocketship.com/country/<country>/jobs/<role slug>/` (a plain GET; no API): JSON in `<script id="__NEXT_DATA__">` → `props.pageProps.initialJobOpenings` (20 a page, newest first), `initialTotalJobCount`, `initialWeeklyNewCount` | `id`, `slug`, `roleTitle`, `company.name` / `company.slug`, `location` (a country, "Europe", "Worldwide"), `locationType`, `created_at`, `url` (the employer's own ATS link), `isSenior` / `isLead`, `salaryRange`, `ghostScore`. robots.txt keeps `/api` and account pages closed - read only the public list pages. On some days (December 2026) every page answers 403 with a Cloudflare challenge: skip it for that run |
| EU Remote Jobs | page `https://euremotejobs.com/?s=<query>` (WordPress; the job feed answers 401) | each listing's region is a CSS class `job_listing_region-<region>` (e.g. `-worldwide`, `-emea`, a country); the job page `/job/<slug>/` carries JSON-LD `JobPosting` with `datePosted` and `applicantLocationRequirements`. Higher post IDs are newer |
| RemoteFirstJobs | RSS `https://remotefirstjobs.com/rss/jobs/<category>.rss` | `title`, `link`, `pubDate`, text; no location field - read it from the text. Keyword-matched, so many titles are outside the field |
| RemoteYeah | RSS `https://remoteyeah.com/rss.xml` (all fields, about 3-4 days of jobs: read at least twice a day) | `title`, company, category, tags, location, `pubDate`, `link`, text |
| Hacker News "Who is hiring" | the month's thread: `https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring` (title "Ask HN: Who is hiring? (<Month Year>)"); its comments: `https://hn.algolia.com/api/v1/search?tags=comment,story_<id>&query=<one word>&hitsPerPage=100` | `objectID` (key `hn:<id>`), `comment_text` (first line: company | role | location | terms), `created_at`. One word per query - several words return nothing, and the search is fuzzy, so filter the text. Worth reading in the first two weeks of a month |

Answer a plain request but carry little in most fields (December 2026): We Work Remotely RSS
`https://weworkremotely.com/remote-jobs.rss` (100 latest jobs of all fields, with region and
text) and Remote OK `https://remoteok.com/api` (its terms ask for a link back to Remote OK).
Blocked for plain requests: Wellfound and Jobgether (410), Remote.co, Hiring Cafe,
EuropeRemotely, aijobs.net and CryptoJobsList (403, Cloudflare), Y
Combinator's Work at a Startup (406).

## Public Telegram channels

Some channels repost vacancies of one field, often before the big boards do. A public
channel has a web preview that needs no account: `https://t.me/s/<channel>` - the newest
20 posts, oldest first. One request per channel; no sign-in, never join a channel or write
to it.

- **Read.** Each post is a `div.tgme_widget_message_text` (HTML: turn `<br>` into line
  breaks, drop tags); its time is the `<time datetime>` of the same message; its ID is the
  last part of the `data-post="<channel>/<id>"` attribute. Key `tg:<channel>/<id>`.
- **The vacancy is the link in the post.** Keep posts that name a role from the target
  titles and link to the posting (an ATS page or a board); read that posting before
  scoring, as for a remote board. A post with only a recruiter's contact is a lead to
  mention, not a row.
- **Quality varies.** Many channels are dead, mirror a board that is read anyway, or serve
  another market; `candidate.md` names the channels worth reading.

## Finding more company boards

The watch list and board lists hold companies that someone found by hand. Larger sources
of employers with a public board:

- **Workable's all-customer XML feed** `https://www.workable.com/boards/workable.xml` - every
  open job of every company on Workable, one `<job>` per job and location (`title`, `date`,
  `referencenumber`, `url`, `company`, `city`, `state`, `country`, `remote`, `description`).
  It answers only with `Accept-Encoding: gzip` (403 otherwise), ignores `Range`, and is
  several hundred megabytes unpacked: at most once a day, a `HEAD` first to compare
  `Last-Modified`, parsed as a stream (no file kept), filtered by title, `remote` and
  country. Its terms of use were not checked - ask the user before it becomes a routine.
- **Employer registries on GitHub.** `career-ops-hq/career-ops` keeps
  `employers/boards/<ats>/*.ndjson` - tens of thousands of company → ATS → board
  pointers across about 20 systems (`ats`, `board`, `careers_url`, `name`), licensed
  CC BY 4.0: anything taken from it into a shared file names the source. Other repos
  publish slug lists under non-commercial licences - fine for one person's search, not for
  the kit. Use them to turn a company list into board endpoints; probe new boards a few
  hundred a day, not all at once.

Read a repository through the GitHub API or its raw files; never run its code.

## Reading pages with the browser tools

- Take every card's own link while reading the result list; several boards cannot be
  opened from an ID.
- Check `seen.json` before opening a description, not after.
- A page script returns only about 1 KB per call and refuses output that looks like a
  URL query string, so it suits compact card lists. For a description that may be
  recommended, use the page-text tool, which returns the whole posting.
- Avoid scroll actions that return a screenshot each time; load lazy lists with a
  script or the page-text tool.

## Building queries for any board

- Use standard titles recruiters post under, not internal ones. Cover synonyms in
  separate queries (e.g. "Product Designer", "UX Designer", "UI/UX Designer").
- Add 1-2 skill- or niche-based queries from the candidate's differentiators and
  interest domains - they find well-matched roles under unusual titles.
- On category-based boards (DOU, Djinni) the category + experience + remote filters
  do most of the work; free-text queries are a supplement.
- Note queries that return nothing useful several runs in a row and drop them.
