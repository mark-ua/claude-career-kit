# Search regions - which sources each region uses

`candidate.md` lists the countries or regions to search ("Search regions", most important
first). `career-setup` writes the list; when the person named none it writes the default:
Ukraine, USA, Europe, UK and Ireland, Canada and Australia, Japan and China. Each entry of
the list is one region for the search - one share of the budget, one slot in the rotation
of scheduled runs, one name in the Region column, written exactly as the list writes it
(`UK and Ireland`, not `UK`). A note in brackets after an entry ("Europe (Spain first)") is
a label and not part of the name; to leave a country out of a wider entry, put it under
"Exclusions - countries / markets". "Worldwide remote" (jobs open from anywhere) can be an
entry.

Each section below says which sources an entry uses and with which values: its national
boards first, then LinkedIn with its `geoId`, Indeed on its country site or with the
connector's location, and the remote boards with their country filters. How to read a
source: `references/sources.md` (LinkedIn, Indeed, DOU, Djinni, the watch list, the remote
boards, Telegram channels) and the tables here (national boards). "Open here when" gives
the words that make a posting open to the entry and the words that close it; how they
combine with the candidate's own eligibility: `references/scoring.md`, "Eligibility per
region".

## Contents
- Rules that hold for every entry
- Ukraine
- USA
- Europe
- UK and Ireland
- Canada and Australia
- Japan and China
- Worldwide remote
- Any other entry

## Rules that hold for every entry

- **National boards** are the boards of one country's market, read first in their entry.
  Besides the ones named here, a board the user listed under "Job boards to search" with a
  country in parentheses (`Jobindex (Denmark)`) is that entry's national board. Their
  postings are mostly tied to that country: a posting without a location line is taken as
  open to it (`references/scoring.md`, "Exception - national boards").
- **A posting's region is read on the posting**, never from the board it was found on: the
  watch list, the remote boards, LinkedIn posts and Telegram channels belong to no entry.
  A posting open in several entries gets the first one in the list's order.
- **A country under "Exclusions - countries / markets"** is left out of an entry's country
  values; its employers stay excluded whatever a job's scope (scoring.md).
- **Checked December 2026 with a plain request** holds for every national board and filter
  value below, unless a line says *not checked live*: those are reported values - use
  them, confirm them on the page (LinkedIn: the header line "N results <place>"; a remote
  board: the location field of the cards) and put the outcome in the run notes, dated, so
  that this file can be corrected. Indeed country sites are never requested by the kit
  (Indeed's terms): they are listed from Indeed's own country list, not checked.
- **Blocked boards** (403, a Cloudflare or WAF challenge, a page that fills its list only by
  script) and boards whose robots.txt forbids reading their search pages are named at the
  end of each section so that no run tries them. Never pass a check or sign in; the user can
  open such a site in their own browser.
- **Keys.** A national board's cards are keyed `<prefix>:<job id>` with the prefix and the ID
  its table gives, as for every board (SKILL.md, step 6).
- **Robots and terms.** Each board's robots.txt was read once; "job pages forbidden" means
  the list is read and the full text is left to the user's browser - such a card is "Needs
  checking" at best. A documented public API is read even when robots.txt lists `/api/`
  (Remotive and Landing.jobs publish theirs); an undocumented endpoint under a disallowed
  path is not. Aggregators (Talent.com, Eluta, Jooble, Adzuna) show other boards'
  jobs: like a remote-board card, an aggregator card is never recommended before the
  employer's own posting is read, and the same job elsewhere comes back from `history.py`
  as `seen` or "same title".
- **Boards that need a key** (Adzuna, Reed, USAJobs, Jooble) are named for completeness and
  not used: the kit stores no tokens (`career-setup`, write protocol). The user can search
  them by hand.
- **Budget.** A national board's list page counts as a result page; its descriptions count
  as descriptions (SKILL.md, "Budget").

## Ukraine

- LinkedIn: `geoId` `102264497`. Indeed: site `ua`; connector location "Ukraine".
- National boards: DOU and Djinni (their sections in `references/sources.md`; keys `dou:`,
  `djinni:`; Djinni with `region=UKR`), then:

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| dev.ua jobs | `https://jobs.dev.ua/jobs?q=<q>&page=<n>` | HTML cards: title, company, excerpt; link `https://jobs.dev.ua/jobs/<id>`; key `devua:<id>` | small; no RSS, no JSON |

- Remote boards: Djinni `region=UKR`; Himalayas `country=Ukraine`; freehire `countries=ua`
  (most of its Ukrainian jobs are Djinni's: the same job comes back as `seen`); Jobicy
  `geo=ukraine` returns Europe-wide and "Anywhere" jobs too - read `jobGeo`.
- Open here when: the posting names Ukraine or "remote within Ukraine", a scope that
  includes it (Eastern Europe, "CEE", a list of countries with Ukraine in it), or welcomes
  contractors abroad; a
  posting on DOU or Djinni without a location line (scoring.md, national boards). The usual
  contract on these boards is a contractor agreement rather than employment; "office in
  <city>" with no remote word is on-site. The English level on the card ("Upper-Intermediate") is a language requirement.
- Blocked: Work.ua and Robota.ua (403, Cloudflare), Jooble (403; its API needs a key), GRC.ua
  (a script page), Happy Monday (readable, but mostly outside IT and without a job link on the
  card).

## USA

- LinkedIn: `geoId` `103644278` (*not checked live*). Indeed: site `www`; connector location
  "United States".
- National boards (there is no board of the whole US market that answers plain requests;
  these cover parts of it):

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| Built In | `https://builtin.com/jobs/<category>?country=USA&page=<n>` - categories as in the site's menu (`design-ux`, `data-analytics`, `dev-engineering`, ...) | HTML cards (`data-id`): title, company, posted ("12 Hours Ago"), Hybrid / In-Office / Remote, city, level, salary; no text on the card. Link `https://builtin.com/job/<slug>/<id>`; key `builtin:<id>` | newest first, 25 a page. Its robots.txt forbids the keyword search (`/jobs?search=`): read the category pages and match titles; it closes the site to some other vendors' AI agents, not to Claude's |
| Authentic Jobs | RSS `https://authenticjobs.com/job-feed.xml`; lists `https://authenticjobs.com/design-jobs/`, `/developer-jobs/`, `/remote-jobs/` | RSS: title "<role> at <company>", link, pubDate; the list pages add location ("Remote (US)", "Remote (within Canada)") and pay. Link `/job/<id>/<slug>/`; key `authenticjobs:<id>` | small, hand-reviewed; design, development, creative roles |
| GovernmentJobs.com | `https://www.governmentjobs.com/jobs?keyword=<q>&page=<n>` | HTML `li.job-item` with data attributes: id (`<number>-<n>`, as the card gives it), title, employer, location, type, salary, category; no date on the card. Link `/jobs/<id>/<slug>`; key `govjobs:<id>` | state and local government; 10 a page |
| Dribbble Jobs | `https://dribbble.com/jobs?specialties=<specialty>` | first page only (more load by script): title, company, location, "Posted ..."; link `/jobs/<id>-<slug>`; key `dribbble:<id>` | design roles only |
| Wellfound | `https://wellfound.com/role/l/<role-slug>/united-states` | `__NEXT_DATA__` → `JobListingSearchResult:<id>`: title, compensation, `liveStartAt`, `remote`, `acceptedRemoteLocationNames`; link `https://wellfound.com/jobs/<id>-<slug>` (*not checked*); key `wellfound:<id>` | answered 410 for months and a cached 200 in December 2026: unstable - skip it for the run when it fails |
| Talent.com | `https://www.talent.com/jobs?k=<q>&l=United+States&p=<n>` | HTML cards: title, company, location, "Last updated: N days ago"; link `/view?id=<id>`; key `talent:<id>` | aggregator (also `ca.talent.com`, `au.talent.com`); its terms were not read |

  With a key (not used): USAJobs API (federal), Adzuna `us`.
- Remote boards: Himalayas `country=United States`; freehire `countries=us` (or
  `regions=north_america` - name one of the two); Jobicy `geo=usa`; Remotive
  `candidate_required_location` "USA", "Americas, ... USA timezones"; Working Nomads
  location text "USA", "USA only", "North America"; Hacker News "Remote (US)";
  RemoteRocketship `/country/united-states/`.
- Open here when: "US-based", "W2", "must be authorized to work in the US without
  sponsorship", "Remote (US)", a list of states, or a salary range with nothing else (pay
  transparency laws) point to a US-resident role; "international contractors welcome",
  "C2C ok", "worldwide", the candidate's country or time zone open it to a candidate abroad;
  "US citizenship", "clearance": citizens only; "EST/PST overlap" is a schedule constraint.
- Blocked or off limits: Glassdoor, ZipRecruiter, Monster, CareerBuilder, Jobright, Ladders,
  Jooble, The Muse API (403 or a challenge); Careerjet (a bot check); Y Combinator's Work at a
  Startup (406); TrueUp (ignores the query and restricts AI clients); SimplyHired (Indeed's:
  the Indeed rule applies); Dice (its robots.txt forbids its search pages).

## Europe

EU and EEA states and Switzerland; the UK and Ireland are their own entry.

- LinkedIn: EMEA `91000007` (returns mostly single-country remote roles); European Union
  `91000000`, Europe `100506914`, Germany `101282230`, Poland `105072130`, Netherlands
  `102890719`, France `105015875`, Spain `105646813`, Sweden `105117694`, Switzerland
  `106693272` (*not checked live*). One scope per run: a country of "Eligible to work in /
  as" first, taken in turn when the entry comes up again, otherwise European Union
  `91000000`. Indeed: country sites `de`, `fr`, `nl`, `pl`, `es`, `it`,
  `se`, `ch`, `at`, `be`, `dk`, `fi`, `no`, `pt`, `cz`, `ro`, `hu` - the countries the
  candidate is eligible in first, one or two sites a run; connector: one country name per
  call.
- National boards:

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| Sweden - Arbetsförmedlingen JobSearch API | `https://jobsearch.api.jobtechdev.se/search?q=<q>&limit=100&offset=<n>` (no key; `remote=true`, `published-after=<ISO date>`, `sort=pubdate-desc` are in its docs, *not checked*) | JSON `hits[]`: `id`, `headline`, `employer.name`, `workplace_address`, `publication_date`, `application_deadline`, `description.text`, `webpage_url`; link `https://arbetsformedlingen.se/platsbanken/annonser/<id>`; key `platsbanken:<id>` | open government API; Swedish and English ads with full text |
| Denmark - Jobindex | RSS `https://www.jobindex.dk/jobsoegning.rss?q=<q>&jobage=7` (`jobage` 0, 7, 30) | title "<title>, <company>", link `/vis-job/h<id>`, pubDate (date only), description = the card; key `jobindex:<id>` | 20 per feed; Danish, English common in tech |
| Norway - NAV arbeidsplassen | `https://arbeidsplassen.nav.no/stillinger?q=<q>` (HTML; the `published=now-7d` filter *not checked*) | cards: title, employer, place, published; link `/stillinger/stilling/<uuid>`; key `nav:<uuid>` | the feed API needs a token |
| Germany - GermanTechJobs; Switzerland - SwissDevJobs | `https://germantechjobs.de/api/jobsLight`, `https://swissdevjobs.ch/api/jobsLight` (the whole list, no parameters) | JSON: `_id`, `name` (title), `company`, `actualCity`, `workplace` (remote / hybrid / onsite), `hasVisaSponsorship`, `language`, `annualSalaryFrom` / `To`, `technologies`, `activeFrom`, `jobUrl`; page `/jobs/<jobUrl>` (*not checked*); keys `germantechjobs:<_id>`, `swissdevjobs:<_id>` | filter by `activeFrom`; German titles ("(m/w/d)") |
| Germany - Berlin Startup Jobs | RSS `https://berlinstartupjobs.com/feed/`, `https://berlinstartupjobs.com/search/<q>/feed/rss2/` | title "<role> // <company>", link, pubDate, categories; 12 per feed; key `berlinstartupjobs:<post id>` (`?p=<id>` in `guid`) | English; "No German Required" in titles |
| Switzerland - jobs.ch | `https://www.jobs.ch/en/vacancies/?term=<q>&page=<n>` | HTML with embedded JSON: title, company, place, relative date, workload; link `/en/vacancies/detail/<uuid>/`; key `jobsch:<uuid>` | may show a captcha on volume; German, French, English |
| Austria - karriere.at | `https://www.karriere.at/jobs/<q-with-hyphens>` | cards: title, company, place, "vor N Tagen"; link `/jobs/<id>`; key `karriereat:<id>` | German |
| Netherlands - Jobbird | `https://www.jobbird.com/nl/vacature?s=<q>&page=<n>` (`page` *not checked*) | server-rendered cards with JSON-LD: title, company, place; link `/nl/vacature/<id>-<slug>`; key `jobbird:<id>` | Dutch; one check in December 2026 (15 cards) |
| Nordics - The Hub | `https://thehub.io/jobs?search=<q>` | `window.__NUXT__`: title, `key`, `id`, company, location, `isRemote`; link `/jobs/<id>`; key `thehub:<id>` | startups; a few a page |
| Spain - InfoJobs | `https://www.infojobs.net/jobsearch/search-results/list.xhtml?keyword=<q>` | `window.__INITIAL_PROPS__`: title, company, `publishedAt`, teleworking (Presencial / Híbrido / Teletrabajo), city, salary, link; ID `of-i<id>`; key `infojobs:<id>` | Spanish |
| Portugal - ITJobs.pt | RSS `https://feeds.itjobs.pt/feed/emprego?q=<q>` | title, link `/oferta/<id>/<slug>`, pubDate, description with company, contract, place, work model, salary; key `itjobs:<id>` | Portuguese |
| Poland - bulldogjob | `https://bulldogjob.pl/companies/jobs/s/role,<q>` | `__NEXT_DATA__` cards: title, company, cities, salary, contract; link `/companies/jobs/<id>-<slug>`; key `bulldogjob:<id>` | Polish and English |
| Czechia - Jobs.cz | `https://www.jobs.cz/prace/?q[]=<q>` | HTML cards: title, company, place; link `https://<company>.jobs.cz/pd/<id>`; key `jobscz:<id>` | Czech |
| Slovakia - Profesia.sk | `https://www.profesia.sk/praca/?search_anywhere=<q>&count_days=7&page_num=<n>` | cards: title, company, place, salary, relative date; link `/praca/<company>/O<id>`; key `profesia:<id>` | Slovak, English |
| Estonia, Latvia - cv.ee, cv.lv | `https://cv.ee/api/v1/vacancy-search-service/search?limit=50&offset=<n>&keywords[]=<q>` (the same on `cv.lv`) | JSON: `id`, `positionTitle`, `positionContent` (text), `employerName`, `publishDate`, `salaryFrom` / `To`, `remoteWork`; page `/en/vacancy/<id>` (*not checked*); keys `cvee:<id>`, `cvlv:<id>` | |
| Lithuania - CVbankas | `https://www.cvbankas.lt/?keyw=<q>&page=<n>` | cards: title, company, city, salary, relative date; link `/<slug>/1-<id>`; key `cvbankas:<id>` | bot protection may trigger on volume |
| Romania - BestJobs | `https://www.bestjobs.eu/ro/locuri-de-munca?keyword=<q>` | `__NEXT_DATA__` → `jobListCardsFromServer.items`: `id`, `slug`, title, company, locations, salary; key `bestjobs:<id>` | page link pattern *not checked* |
| Bulgaria - dev.bg | `https://dev.bg/?s=<q>`, `https://dev.bg/page/<n>/?s=<q>`, remote section `https://dev.bg/remote/` | WordPress cards: title, company, date, tags; link `/company/jobads/<slug>/`; key `devbg:<slug>` | |
| Croatia - MojPosao | `https://mojposao.hr/pretraga-poslova?keywords=<q>` | embedded data: title, company, place, dates; link `/posao/<uuid>/<slug>`; key `mojposao:<uuid>` | Croatian |

  With a key (not used): Adzuna (`de`, `fr`, `nl`, `at`, `be`, `ch`, `es`, `it`, `pl`).
- Remote boards: Djinni `region=eu`; Jobicy `geo=europe`; freehire `regions=eu` (`europe`
  is dropped silently) or `countries=<codes>`; Himalayas one `country=<Country>` per country
  the candidate is eligible in; EU Remote Jobs class `-emea` or a country (answered 520 in
  December 2026 - skip it when it does); Remotive "Europe", "EMEA", "European timezones";
  Working Nomads "Time zone: CET (+/- 3 hours)"; Arbeitnow (Europe-wide despite its German
  focus); Landing.jobs (mostly Portugal).
- Open here when: "EU/EEA", "Europe", "EMEA", "CET ±2", a European country where the
  candidate may work, or contractors from Europe welcome (B2B, an employer of record); "EU
  work authorization required", "EU residents only", "right to work in <country>", "no visa
  sponsorship" need that authorization in "Eligible to work in / as"; language lines
  ("German C1", "native-level German", "Dutch") are language requirements;
  `hasVisaSponsorship` on the DACH boards settles sponsorship; "(m/w/d)", "(h/f)", "(m/ž)" in
  titles are gender markers, not requirements.
- Blocked or off limits: Pracuj.pl and theprotocol.it, StepStone, Jobs.bg, eJobs.ro,
  profession.hu, startupjobs.cz, Duunitori, the Dutch boards Nationale Vacaturebank,
  Intermediair and werk.nl, and the EU-Startups job feed (403, Cloudflare or a bot wall);
  EURES, JustJoin.it, Welcome to the Jungle, AMS, VDAB, Työmarkkinatori and Europe Language
  Jobs (script pages or a vanished API); the Arbeitsagentur API (403); robots.txt forbids
  the search pages of Xing, Hellowork and AMS and names Claude's own agents (ClaudeBot,
  Claude-Web, anthropic-ai) on Relocate.me, Finn.no, Tecnoempleo and Pracuj.pl; NoFluffJobs
  (`/api/posting`, the whole 120 MB catalogue, is an undocumented endpoint under a path its
  robots.txt disallows).

## UK and Ireland

- LinkedIn: United Kingdom `101165590`, Ireland `104738515` (both *not checked live*; the UK
  value is also in Microsoft's LinkedIn API documentation) - one scope per run, the other
  country the next time the entry is taken. Indeed: `uk`, `ie`; connector "United Kingdom", "Ireland".
- National boards (UK; no Irish board answered plain requests in December 2026):

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| Jobserve | `https://www.jobserve.com/gb/en/JobSearch.aspx?q=<q>` (redirects to `JobListing.aspx?shid=...&q=<q>`; next page: `&page=<n>`) | 20 rows: title, location, rate or salary, Contract / Permanent, recruiter, posted date, snippet with IR35 status; the job page has JSON-LD `JobPosting` with the full text. ID: 18 hex characters; link `https://www.jobserve.com/gb/en/search-jobs-in-<Location>/<TITLE-SLUG>-<ID>/`; key `jobserve:<id>` | IT contract market: day rates, IR35, SC/DV clearance |
| Technojobs | `https://www.technojobs.co.uk/<role-slug>-jobs?page=<n>` (also `/hybrid-<role>-jobs`, `/contract-<role>-jobs`, `/<role>-jobs-in-<city>`) | cards: title, company, city, Hybrid / Remote, Permanent / Contract, "N days ago", salary, "No visa sponsorship" badge; the job page has JSON-LD `JobPosting`. Link `https://technojobs.co.uk/jobs/<uuid>`; key `technojobs:<uuid>` | its robots.txt forbids the query-string search (`/jobs?`): use the role-slug pages |
| NHS Jobs | RSS `https://www.jobs.nhs.uk/api/v1/search_rss?keyword=<q>&sort=publicationDateDesc&limit=100&page=<n>` | title, link, pubDate, closing date, employer, snippet; the search page adds location, salary, working pattern. ID like `C9426-26-00047`; link `https://www.jobs.nhs.uk/candidate/jobadvert/<ID>`; key `nhsjobs:<ID>` | public health sector, all roles |
| jobs.ac.uk | `https://www.jobs.ac.uk/search/?keywords=<q>&pageSize=25&startIndex=<n>` | title, department, employer, location, salary, "Date Placed", "Closes"; link `/job/<ID>/<slug>`; key `jobsacuk:<ID>` | universities and research, professional services included |

  With a key (not used): Reed (UK), Adzuna `gb` (no Irish market).
- Remote boards: Himalayas `country=United Kingdom`, `country=Ireland`; freehire
  `countries=gb` (not `uk`) and `countries=ie`, or `regions=uk` (`regions=eu` includes
  Ireland, not the UK); Jobicy `geo=uk`, `geo=ireland`; Remotive and Working Nomads location
  text "UK", "Ireland", "Europe"; Hacker News "London", "Dublin".
- Open here when: "right to work in the UK" or "in Ireland", "EU work permit", "UK-based",
  "remote (UK only)", "must be UK resident" need the authorization; "inside IR35" or "outside
  IR35" are UK contractor terms (an umbrella or a limited company, usually UK-resident);
  "SC/DV clearance" needs years of UK residence; "Stamp 4", "Critical Skills Employment
  Permit" are Irish permit routes; "visa sponsorship available", "Skilled Worker visa" settle
  sponsorship, otherwise assume none; an employer of record is rare for UK roles and common
  for Irish remote staff of US companies. UK and Irish citizens work in both countries.
- Blocked or off limits: CV-Library, Totaljobs, CWJobs, IrishJobs.ie, Jobs.ie, RecruitIreland,
  the vacancy host of publicjobs.ie, Work in Startups (403); findajob.dwp.gov.uk (a WAF page);
  Guardian Jobs (closed in September 2026); JobsIreland.ie, Welcome to the Jungle UK and
  Haystack's search (script pages); Jooble (403; its API needs a key).

## Canada and Australia

- LinkedIn: Canada `101174742`, Australia `101452733` (*not checked live*) - one scope per
  run, the other country the next time the entry is taken. Indeed: `ca`, `au`; connector
  "Canada", "Australia".
- National boards:

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| Canada - Job Bank (government) | `https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring=<q>&sort=D&page=<n>` (`fage=<days>`, `fprov=ON`, `fsrc=16` = posted on Job Bank only, from the page's links) | one `article` per job: title, date, employer, location, salary, job number, New / Hybrid / Direct Apply flags. 8-digit ID; link `https://www.jobbank.gc.ca/jobsearch/jobposting/<id>`; key `jobbank:<id>` | robots.txt asks for a 5-second crawl delay; English and French; loose, occupation-based matching. Its Atom feed ignores the query |
| Canada - Eluta.ca | `https://www.eluta.ca/search?q=<q>&pg=<n>` | 10 organic cards a page: title, employer, location, snippet, age; link `https://www.eluta.ca/spl/<slug>-<hex>`; key `eluta:<hex>` | aggregator; its RSS path is robots-forbidden |
| Canada - CharityVillage | `https://www.charityvillage.com/jobs?search_keywords=<q>` | `__NEXT_DATA__` → `pageProps.data.jobs`: `id`, title, organization, `published`, address, remote options, salary range; link `/job/<slug>-<id>`; key `charityvillage:<id>` | non-profit sector; the keyword barely narrows the list - match titles |
| Australia - CareerOne | `https://www.careerone.com.au/jobs?keywords=<q>` | HTML with embedded JSON records: title, company, location, "date_label", pay, contract type, job mode, work authorisations ("Australian citizen / Permanent resident"), `id`; link `/jobview/detail/<uuid>`; key `careerone:<uuid>` | robots.txt forbids the job pages: the text is for the user's browser |
| Australia - EthicalJobs | `https://www.ethicaljobs.com.au/jobs?keywords=<q>` | Next.js payload: title, organisation, locality, summary, closing date, `id`, slug; link `/members/<org>/<job-slug>`; key `ethicaljobs:<id>` | non-profit and community sector; no posted date |
| Canada, Australia - Talent.com | `https://ca.talent.com/jobs?k=<q>&l=Canada&p=<n>`, `https://au.talent.com/jobs?k=<q>&l=Australia` | as under USA; keys `talent:<id>` | aggregator; its terms were not read |

  With a key (not used): Adzuna `ca`, `au`.
- Remote boards: Himalayas `country=Canada`, `country=Australia`; freehire `countries=ca`,
  `countries=au` (`regions=apac` is far too broad); Jobicy `geo=canada`, `geo=australia`;
  Remotive and Working Nomads text "Canada", "Americas", "Australia", "APAC"; Hacker News
  "Canada", "Australia".
- Open here when - Canada: "legally entitled to work in Canada", "citizens and permanent
  residents", "Reliability status" (federal), "remote within Canada", "must reside in
  Ontario" need the authorization; French for Quebec roles is a language requirement; "no
  LMIA", "we do not sponsor work permits" close sponsorship; "incorporated contractor" or an
  employer of record open it to a contractor abroad. Australia: "full working rights in
  Australia", "must be based in Australia", "Australian citizens only" and AGSVA clearance
  (citizens) need the authorization; "482 / Skills in Demand visa sponsorship considered"
  settles sponsorship; "ABN contractor" opens it to a contractor; "AEST business hours" is a
  schedule constraint. New Zealand citizens work in Australia without a permit.
- Blocked or off limits: SEEK (403; its API is robots-forbidden), Jora (403), Workforce
  Australia (robots.txt forbids all; a script page), APS Jobs (a script page), iworkfor.nsw
  (403); Jobboom, Jobillico, Workopolis, Monster.ca, Glassdoor.ca, Jooble, Communitech (403);
  GC Jobs and Ontario Public Service (search forms that post).

## Japan and China

- LinkedIn: Japan `101355337`, China `102890883` (*not checked live*; LinkedIn closed its
  China job service in 2023 - the global site still lists mainland jobs). Indeed: `jp`; a
  `cn` site exists, its listings *not checked*; connector "Japan", "China".
- National boards:

| Board | Request | Fields · ID · key | Notes |
|---|---|---|---|
| Japan - Japan Dev | `https://japan-dev.com/jobs` (one page of 60; `q=` and `page=` are ignored: match titles) | `__NUXT_DATA__`: title, company, salary (¥ a year), Fully / Partial Remote, city, tags "Apply from Abroad", "No Japanese required", "Visa sponsorship", "Relocation", dates; link `/jobs/<company-slug>/<slug>-<id>` (the 6-character suffix is the ID); key `japandev:<id>` | English, curated, small |
| Japan - Green | `https://www.green-japan.com/search?keyword=<q>&sort=new` (`page=<n>` *not checked*) | `__NEXT_DATA__` → `jobOffers[]`: `id`, title, company, prefecture, salary (万円 a year), updated timestamp, tags (リモート勤務の相談可), skills; link `/company/<companyId>/job/<jobId>`; key `green:<jobId>` | Japanese; query in Japanese (データアナリスト) finds far more than in English; the payload is not ordered by `jobOfferUpdatedAtTimestamp` even with `sort=new` (checked December 2026) - sort it yourself and read more than one page before concluding there is nothing fresh |
| Japan - Mynavi Tenshoku | `https://tenshoku.mynavi.jp/list/kw<q in Japanese, URL-encoded>/` | cards: title, employment type, tags (リモートワーク可, 転勤なし), duties, place, pay, update date; link `/jobinfo-<id>/`; key `mynavi:<id>` | Japanese; pagination *not checked* |
| Japan - Robert Half, Michael Page (recruiters) | `https://www.roberthalf.com/jp/en/jobs?keywords=<q>&pagenumber=<n>`; `https://www.michaelpage.co.jp/en/jobs?keywords=<q>&page=<n>` (0-based) | cards: title, city, salary (Robert Half); title and link (Michael Page); links `/jp/en/job/<city>/<slug>/<id>-jpen`, `/en/job-detail/<slug>/ref/jn-<mmyyyy>-<id>`; keys `roberthalfjp:<id>`, `michaelpagejp:<id>` | English, agency roles, mostly Tokyo |
| China - eChinacities Jobs | `https://jobs.echinacities.com/jobs/search?keyword=<q>&lastUpdate=30&lang=en` (`per_page=50` *not checked*: 14-25 cards came back a page) | embedded `_searchJobList`: `id`, title, company, city, salary (CNY a month), job type (Full Time, Part Time, Remote), skills, refresh date, end date; link `https://jobs.echinacities.com/jobchapter/<id>`; key `echinacities:<id>` | English; many teaching roles; use a two-word query - a single word returned an empty list in December 2026 |
| China - LaowaiCareer | `https://www.laowaicareer.com/search/jobs?page=<n>` (no keyword search; filters `function=`, `city=`, `visa=`, `language=`) | cards: title, type, salary, country and cities; link `/jobs/<slug>-<id>`; key `laowaicareer:<id>` | English; some jobs outside China |
| China - SmartShanghai Jobs | `https://www.smartshanghai.com/jobs/list/?page=<n>` | cards: title, company, location; link `/jobs/<category>/<id>`; key `smartshanghai:<id>` | English; Shanghai, mostly outside IT |

- Remote boards: Himalayas `country=Japan`, `country=China` (Japan-only jobs carry
  `timezoneRestrictions` [9]); freehire `countries=jp`, `countries=cn` (`regions=apac`);
  Jobicy `geo=japan`, `geo=china`; Remotive has no Asian values ("Worldwide" only); Hacker News
  "Japan", "Tokyo", "China" (fuzzy - read the text). Few remote postings are expected: say so
  in the run notes rather than widen the query.
- Open here when - Japan: "Apply from Abroad", "Visa sponsorship", "Relocation", "No
  Japanese required" open a role to a candidate abroad; a Japanese-language posting assumes
  residence and a status of residence - without visa wording it is in-country only;
  "ビジネスレベルの日本語", "JLPT N2" are language requirements; 業務委託 means contractor;
  JST (UTC+9). China: the English boards carry expat roles with a Z visa ("work visa
  provided"; a degree and two years' experience are the permit rule); the Chinese boards are
  for residents with Chinese ("HSK", Mandarin) and do not answer plain requests; remote
  contractors from abroad are rare; CST (UTC+8).
- Blocked or off limits: TokyoDev, Daijob, GaijinPot Jobs, CareerCross, Jobs in Japan, Robert
  Walters Japan, en-japan, Career Engine, HiredChina (403 or a challenge); Wantedly (a static
  page); Hays Japan (robots.txt forbids its search); Hello Work and JREC-IN (session forms);
  doda and Rikunabi NEXT (unreachable in December 2026); Liepin, BOSS Zhipin, 51job, Zhaopin,
  Lagou (Chinese, a login or a bot check); The Beijinger (login).

## Worldwide remote

- LinkedIn: no worldwide location - jobs open everywhere turn up in the country scopes and
  get this entry when the posting says so. Indeed: none. National boards: none.
- Remote boards: Himalayas without `country=` (empty `locationRestrictions` = worldwide);
  Djinni `region=worldwide`; RemoteRocketship `location` "Worldwide"; EU Remote Jobs class
  `-worldwide`; Remotive `candidate_required_location` "Worldwide", "Anywhere"; Jobicy
  `geo=anywhere` (*not checked*); Remote OK `location` "Worldwide"; We Work Remotely
  "Anywhere in the World" (*not checked*).
- Open here when: "anywhere", "worldwide", "any country", or no country and no time zone
  named; a posting that lists countries belongs to those entries; "Remote" alone: Needs
  checking (scoring.md).

## Any other entry

A country the kit has no section for. LinkedIn: choose the country in the location dropdown
and copy the `geoId`. Indeed: the site `<cc>` from indeed.com's country list, confirmed by
opening it once; otherwise the connector with the country's English name. National boards:
only the boards `candidate.md` names for it (`career-setup` asks): one plain request each,
look for an RSS feed or a JSON API, the job ID in the link, the local words for "remote" and
"apply"; the apply button is never pressed. Remote boards: Himalayas `country=<Country>`,
freehire `countries=<ISO code>`, Jobicy `geo=<country>`. Key prefix for a new board: its
domain's first label, lowercase letters, not yet used in SKILL.md step 6, in
`references/sources.md` or here. Write what worked, dated, in the run notes: a public board's
pattern is not personal data and belongs in a section of this file.
