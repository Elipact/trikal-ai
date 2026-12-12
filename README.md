# TRIKAL AI — research foundation v0.44.1

Licence: **AGPL-3.0** (see `LICENSE`). Source: https://github.com/Elipact/trikal-ai

Live: https://trikal-ai.up.railway.app (the page asks for the access token, which is in the Railway service's variables as `TRIKAL_API_TOKEN`).

A private, single-user foundation for the TRIKAL AI INFINITY specification
(`MASTER_SPEC.md`). It calculates Vedic charts, keeps consent-based persona
records, indexes documents you upload, and keeps an honest registry of manual
forecasts and their outcomes.

**It does not produce readings, interpretations or predictions**, has no AI
model connected, and makes no claim that astrology predicts anything. It is
not the finished platform: see `ROADMAP.md` for what is and is not built and
`REQUIREMENTS_MATRIX.md` for every requirement's state.

## What works

| Area | Working now |
|---|---|
| Kundali | Local time → UTC with historical time zones; nonexistent and repeated clock times detected; nine Grahas + Lagna (Lahiri/Raman/KP, mean/true node); all 16 Parashari Vargas D1–D60; nakshatra/pada; sign-level dignity; Parashari full sign aspects (Graha drishti table); transit-to-natal aspects; all five Vimshottari levels down to Prana at a chosen moment, with a statement of how far a birth-time error moves them; Vimshottari Mahadasha + Antardasha + Pratyantardasha; birth-time sensitivity check; charts in North Indian, South Indian, East Indian or circular layout |
| Panchang | Tithi, Vara, Nakshatra, Yoga, Karana with end times; sunrise and sunset; day counted sunrise to sunrise |
| Transits (Gochar) | Graha positions on any date with houses from natal Moon and Lagna; sign ingresses of Saturn, Jupiter and Rahu over 1–60 years including retrograde re-entries; Sade Sati and Dhaiya periods reported as definitions only |
| Rule engine | Rules written in a small fixed JSON language (9 predicates, all/any/not), with exceptions; true / false / unknown logic so an uncertain birth time gives "cannot be decided" instead of "no"; rule versions that can only be approved with a cited source, a locator and a stated interpretation; step-by-step trace of every evaluation. **The catalogue is empty: no classical rule, yoga or dosha is built in** |
| Birth-time uncertainty | Walks the whole stated range (or the whole day when the time is unknown) and lists which chart features and rule outcomes change, and when |
| Reports | One report per persona (or per set of birth details) in three depths, following the specification's 30-section outline: calculated charts and tables, Dasha and transits, rule checks with citations, recorded timeline, registered forecasts and their scores, missing-data list. Stored unchanged with a SHA-256; viewable as JSON or as a printable page with headings in Hinglish, Hindi or English. **Thirteen sections have no module behind them and say so; nothing is written to fill them** |
| What-if calculators | Savings toward a goal (return, inflation, fee, tax and yearly step-up as stated assumptions; year-by-year table; the monthly amount needed to reach the goal; side-by-side scenarios; a table showing which assumption moves the result most) and a work-milestone date calculator. Arithmetic only: no probabilities, nothing taken from a chart, not financial advice. Saved savings calculations appear in the persona's report and export |
| Feedback and controlled change | Typed feedback records (wrong source, wrong extraction, wrong calculation, search miss, disputed reading, outcome evidence, usability); proposals for change that cite feedback, need a recorded evaluation before they can be approved, and are kept when rejected. Approving a proposal changes nothing by itself. Rule versions can be rolled back. Nothing is trained or tuned automatically |
| Testing the tradition on your own life | Personal backtest: dated life events (job, marriage, home…) against the dasha periods the tradition links with them, with the exact chance share, a binomial p-value and a Bonferroni adjustment; its false-alarm rate is checked at about 5% on random events. Muhurta finder: good time windows over the coming days by stated general rules, with Tarabala and Chandrabala. Group backtest (Research tab): the same rule pooled over personas who consented to research use, with an exact Poisson-binomial p-value and a shuffled-birth control. See [docs/PREDICTION_ROADMAP.md](docs/PREDICTION_ROADMAP.md) for the path to measured predictions |
| Deeper analysis | Kundali: exact exaltation degrees and moolatrikona, exaltation strength, five-fold planetary friendship, a twelve-house analysis (lord, occupants, aspects, karaka, Ashtakavarga, a stated tally), and yogas by stated rules (Gajakesari, Budhaditya, Chandra-Mangala, Sunapha, Anapha, Durudhara, Kemadruma, Adhi, Pancha Mahapurusha, Raja, Dhana, Viparita Raja, Neecha Bhanga, Parivartana, Amala, Yogakaraka). Numbers: personal year, month and day, maturity, birthday number, karmic debt. Mind: the 50-item IPIP Big Five in three languages. Vastu: plot shape, cut and extended corners, slope, road side; borewell, septic tank, parking. Palm: finger lengths, Sun line, fullest mount. Meri Report includes all of these and the palm and face answers |
| Readings for everyone | Palmistry and Samudrika by "look and pick": the person looks at their hand or in a mirror and taps big picture buttons; the palm diagram lights up the line being asked about; the tradition's reading follows in Hinglish, Hindi or English. Meanings for numbers (planet, keywords, day, colour), for Lagna, Rashi and Nakshatra (keywords, deity, lord), and the Big Five in plain words. 🔊 Listen buttons read results aloud; A+ makes the text bigger. Nothing frightening is said (no lifespan, illness or death readings) and every reading says science has not confirmed it |
| Picture-first interface | No separate expert mode: the main categories (Kundali, Milan, Ank, Vastu, Lal Kitab, Palm & Face, Mind, Gems, Books) come first and the research tools follow under "Saadhan". Every module answers with pictures: dasha timeline, element donut, dignity chips, Ashtakavarga columns, day line with Rahu Kalam and Abhijit, moon phase, Guna gauge and koota bars, Lo Shu grid and number badges, Vastu gauge, Big Five bars. Meri Report groups its parts by category and opens with an A–Z summary. The whole report (titles, labels, values, notes, themes, yoga rules, Vastu advice and the names of grahas, signs, nakshatras and yogas) reads in Hinglish, Hindi or English, and is rebuilt when the language changes |
| KP, Ashtakavarga, Western | KP star/sub/sub-sub lords, Placidus cusps, significators, ruling planets and horary 1-249; Ashtakavarga (BAV, SAV); upagrahas incl. Gulika and Mandi; combustion, avasthas, Gandanta, Kaal Sarp, Kartari, Vargottama, Arudhas; moon phase; a Western (tropical) chart with 11 house systems, aspects with orbs, element balance, lots, synastry, composite, Davison and progressions. Under "Gehra ganit" in the Kundali tab. See [docs/research/open_source_review.md](docs/research/open_source_review.md) |
| Accuracy | Measured against NASA JPL, USNO and NASA moon-phase times and other outside references: see [docs/research/accuracy_check.md](docs/research/accuracy_check.md) (27 of 27 pass) and the end-to-end walkthrough [docs/research/e2e_walkthrough.md](docs/research/e2e_walkthrough.md) (63 of 63 steps) |
| Meri Report | One combined report from whatever a person chooses to give (name, birth date, time, place, ten personality questions, home rooms, past events, goals, partner). Every part is optional; each line is labelled as calculation, tradition, self-report or research. Includes the current and next ten years' dasha and Saturn periods with the tradition's themes, past events placed in their periods, goals with an if-then plan, and how to read it wisely. No AI, nothing stored, printable |
| Simple interface | A Home screen with ten large tiles and today's Panchang for your place; a three-step Kundali form (date, time, place) with a place search over 37,729 places (7,245 in India, Hindi names where known) that fills latitude, longitude and time zone; an 'at a glance' summary in plain words above the full calculation; a Simple / Expert switch that hides the research tools until wanted |
| Vidya modules | Guna Milan (36-point Ashtakoota), Vastu Mandala with compass bearing, Lal Kitab house chart, palm and face zone explorers with a consent-gated local photo preview, Big Five (10 IPIP items) with if-then habit plans and logs, Ratna with mineralogy and zero-cost practices; Panchang Rahu Kalam, Choghadiya and Abhijit; Kundali equal bhava, Mangal Dosha and birth-time accuracy; Lo Shu grid; and a 'My book list' card. Each module shows passages from your own library where it helps. Details: [docs/VIDYA_MODULES.md](docs/VIDYA_MODULES.md) |
| Book Hunter | In Knowledge Studio: search Internet Archive, Open Library, Google Books and DOAB at once, with filters, sorting and honest progress. Each result shows its rights state. Books whose record states public domain or an accepted open licence are downloaded (one by one, selected, or all eligible), checked, and added to the library, where "Ask your books" can cite them at once. DOAB is searched from DOAB's public list kept on this machine (36,072 books); its files sit behind a "not a bot" check, so you save the file in your browser and attach it to the result. No AI is used and nothing is spent. Off until switched on in Setup. Details: [docs/BOOK_HUNTER.md](docs/BOOK_HUNTER.md) |
| Ask your books | A question is turned into search terms by the chosen AI, the library is searched, and the AI answers from the numbered passages only, with [n] citations; the app flags citations that point nowhere and quotations not found in the books |
| Three AI providers | Anthropic Claude, DeepSeek or OpenRouter — choose one in Setup, add its key, check it for free, pick the model (DeepSeek: Flash or V4 Pro; OpenRouter: any fixed-price model, with a privacy filter that by default allows only providers that do not keep or train on your text) |
| Library and book processing | Knowledge Studio takes many files at once (drag and drop) with author, tradition, language and edition; scanned PDFs and photos are read by OCR (Hindi, Sanskrit, English). "Process with AI" sends every passage of a book to the chosen provider within the monthly budget and proposes claims and rules (in the app's rule language, each with a word-for-word quote); duplicates from overlapping passages are merged; nothing becomes a claim or rule until you accept it, and accepted rules are candidates until reviewed |
| Setup tab | One checklist of what is ready and what is missing, checked live; the Claude API key can be entered there (kept in memory, or saved encrypted for your Windows user), checked for free, and used for a first test on an invented passage; the licence decision is recorded there |
| AI assistance by hand | For one passage of a source the app prepares a text (e-mail addresses and long numbers masked); you paste it into an assistant of your choice and paste the reply back. Each proposed claim must quote the passage word for word and use the ontology's own types, or it cannot be accepted; an accepted one is only a candidate claim. **Claude (claude-opus-5-5) is connected as the owner's chosen provider**, but nothing is sent until the AI policy allows it (automated sending on, purpose allowed, monthly budget above 0 — all off at the start). A second purpose explains a chart's calculated facts as terms, without name or birth details |
| Audio and video (optional) | With `ENABLE_MEDIA=true` and ffmpeg installed: container description, embedded tags and embedded text subtitles become searchable text. **Speech is not transcribed** |
| Panchang extras | 24 horas with their lords, the amanta lunar month with adhika months, and the tithi at two successive sunrises (kshaya/vriddhi). Checked against Adhik Shravan 2023, Adhik Jyeshtha 2026 and Paush Purnima 2024 |
| Eclipses | Solar and lunar eclipses in the transit calendar at their greatest phase; eight 2024–25 eclipses agree with published times to within five minutes. Local visibility is not worked out |
| Varshaphal | The sidereal solar return nearest to the birthday, its chart and the Muntha. Year lord, Sahams and Tajika yogas are not calculated |
| Yogini dasha | Eight yoginis, 36-year cycle, Maha and Antar levels. Definition from common references; not yet compared with another program |
| Moonrise and moonset | In the Panchang, with a flag when the event falls on the next civil date |
| Number sums | Name numbers by the Pythagorean or Chaldean letter table and birth-date numbers, with every reduction step shown. Sums only: no meaning is attached, nothing is stored |
| Savings over ranges | The savings calculator repeated 2000 times with yearly rates drawn from a low–high range you state; percentiles of the result and the share of runs reaching the goal. The range is your assumption; no probability of a real outcome is given |
| Transit calendar | Every sign ingress and every retrograde/direct station in a chosen year or month, with the house from the natal Moon and Lagna. Station dates for 2024 agree with published dates to within 1.5 days |
| Report CSV | Any stored report can be downloaded as one long-format CSV (section, table, row, column, value); text that a spreadsheet would run as a formula is neutralised |
| Display language | The page can be shown in Hinglish, English or Hindi (about 820 strings). Translation is display-only: values sent to the server and stored data are untouched. Names from the calculation engine and anything you typed stay as they are |
| Recurring tasks | A local scheduler with two tasks, both off until you switch them on: in-app reminders for forecasts past their deadline with no outcome, and periodic backups. Run history is kept. Nothing is sent outside this computer |
| Research lab (foundation) | Experiments written down before the data exists: question, hypothesis, arms and the information each may use, baseline, minimum number of paired cases, analysis plan. Registering locks the protocol for good. Forecasts are enrolled into arms before their outcomes are known; the analysis (per-arm Brier score, paired difference against the baseline, bootstrap interval, verdict only once the minimum is reached) is computed, and an experiment cannot be closed as "supported" unless the analysis shows it. Finished experiments stay listed whatever they found. **No experiment has been run; there is no dataset** |
| Saved charts | Optional immutable chart run with a SHA-256 hash of inputs, settings and results |
| Personas / digital twin | Alias + optional birth details; consent required; a profile about someone else needs their stated agreement; numbered immutable versions. Dated life events (with how precisely the date is known and how well it is evidenced), facts that hold over a period, and goals — kept apart from forecasts. Corrections keep history; "as of" view of what was known at any moment, including at the moment a forecast was registered; timeline; a report of what is missing and what that prevents; no forecasts for under-18s; export as JSON; delete removes everything linked |
| Knowledge Studio | Upload TXT, MD, CSV, TSV, JSON, XML, YAML, SRT, VTT, HTML, text PDF, DOCX → every upload is a recorded job (stages, retry, cancel); PDF/DOCX parsed in a separate process with a time limit; search with source locators (exact words, spelling-tolerant n-gram vectors, or both fused), measured on an evaluation set; source versions; optional keeping of the original file; duplicate detection; coverage report. Fetching a public web page by URL is available but switched off by default |
| Knowledge graph | Typed entities with aliases; claims that record what a source states (relation, kind of statement, school, source + version + locator); review status; corrections that keep history; "as of" queries on two time axes; conflict listing; neighbourhood view; JSON export. Claims are entered by hand; nothing is extracted from text automatically |
| Forecast registry | Manually registered measurable questions with criteria and deadline; rows cannot be edited, only revised as new linked rows; a frozen record of what the system contained at registration; outcomes, or closure as invalid / unverifiable / cancelled (counted, not scored); reviews that confirm or dispute an outcome without editing it; Brier score, log loss, calibration table, skill against a baseline, bootstrap interval once there are 10 scored forecasts; CSV export. No forecasting model exists: probabilities are typed in by you |

## Verification

`.venv\Scripts\python -m pytest -q` → **961 passed** (2026-12-12, Python 3.14.6, Windows 11).

Checked against references that do not come from Swiss Ephemeris:

| Quantity | Reference | Largest difference found | Tolerance set beforehand |
|---|---|---|---|
| Sun, Moon, five planets (tropical longitude/latitude) | NASA JPL Horizons, 4 dates 1955–2024 | under 1″ | 2″ |
| Sunrise and sunset | JPL Horizons topocentric Sun elevation at our instants, 4 places | centre at −0.822° to −0.832° (standard is −0.833°) | 0.02° (≈ 5–10 s) |
| Tithi and Karana end times | JPL Horizons Sun/Moon longitudes at our instants | 1.2″ from the boundary | 3″ |
| Nakshatra and Yoga end times | same, converted to Lahiri sidereal | 1.5″ and 1.7″ | 3″ and 4″ |
| Lahiri ayanamsha | published definition 23°15′00.658″ on 1956-03-21 | 0.04″ | 1″ |
| Lagna | textbook formula written independently in the tests, 36 date/place cases | 1.3″ | 5″ |
| Saturn and Jupiter sign ingresses 2020–2028 | dates published in Indian almanacs (quoted from memory) | within 1.5 days | 1.5 days |
| New moon 2024-04-08, full moon 2000-01-21 | published instants | under 1 minute | 2 minutes |

Still **not** compared with anything external: the 16 Varga mappings (tested against
hand-worked rule fixtures only), Rahu/Ketu positions, and whole charts against established
software such as Jagannatha Hora.

Search quality is measured, not asserted: `docs/research/retrieval_eval.md` (36 answerable and 5
unanswerable questions over a 17-document corpus written for this project). Hybrid search finds the
right passage in the top 5 for 91.7% of questions against 83.3% for exact-word search, and returns
nothing for all 5 unanswerable questions (exact-word search: 2 of 5). It cannot answer a question asked
in one language from a passage written in another (0 of 3), and the thresholds were tuned on the same
small set, so these figures are a baseline rather than a general claim.

Chart drawings are tested in all four layouts for every Lagna, including nine Grahas in one
house. The web page's structure (labels, tab pattern, colour contrast in both themes) is checked
by static tests, and the page was exercised by hand in a browser; there are no automated browser
tests and it has not been tried with a screen reader.
Passing tests show the software calculates what it says. They say nothing about whether any
forecast method works.

## Setup and run (Windows, Python 3.11+)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

(`--no-access-log` stops the web server's own log from recording full URLs, which can include
your search text. The application writes its own log line per request without it.)

Open http://127.0.0.1:8000. API reference: http://127.0.0.1:8000/docs.
`requirements.lock.txt` lists the exact versions the tests were run with.

To let the app use Claude, open the **Setup** tab and paste your Claude API key there (or set `ANTHROPIC_API_KEY` before starting the server). The key is never shown again, logged or put in backups; with "remember" it is saved encrypted with Windows DPAPI for your Windows user only.

Configuration is optional; see `.env.example`. To let the server fetch public web pages you
submit by URL, start it with `ENABLE_URL_INGESTION=true` (see `SECURITY.md` for what is and is
not protected). Data is stored in
`data/private/trikal.sqlite3` (git-ignored). Keep the server on 127.0.0.1 —
read `SECURITY.md` before changing that.

### Backup and restore

```powershell
.venv\Scripts\python -m scripts.backup create
```

```powershell
.venv\Scripts\python -m scripts.backup list
```

```powershell
.venv\Scripts\python -m scripts.restore <backup folder>
```

A backup is a folder with a consistent copy of the database, any retained original files, and a
manifest of SHA-256 hashes. Restore checks the backup against its manifest, moves whatever is
currently in place aside (it never deletes), and upgrades an older backup to the current schema.
Stop the server before restoring. **Backups are not encrypted** and still contain anything you
delete from the live database later; keep them private and remove old ones yourself.

### Backup and restore

```powershell
.venv\Scripts\python -m scripts.backup create
```

```powershell
.venv\Scripts\python -m scripts.backup list
```

```powershell
.venv\Scripts\python -m scripts.restore <backup folder>
```

A backup is a folder with a consistent copy of the database, any retained original files, and a
manifest of SHA-256 hashes. Restore checks the backup against its manifest, moves whatever is
currently in place aside (it never deletes), and upgrades an older backup to the current schema.
Stop the server before restoring. **Backups are not encrypted** and still contain anything you
delete from the live database later; keep them private and remove old ones yourself.

### Importing data from the earlier v0.1 package

```powershell
.venv\Scripts\python -m scripts.import_v01_db C:\path\to\trikal.sqlite3
```

The old file is only read. The same file cannot be imported twice.

## Layout

| Path | Purpose |
|---|---|
| `astronomy_engine/`, `astrology_engine/` | Pure calculation: time, ephemeris, charts, Dasha |
| `core/` | Config, database + migrations, access check, error type |
| `services/` | charts, persona, knowledge, ingestion (jobs), safe_fetch (URL rules), extract_worker (isolated parser), graph, forecasting, evaluation, legacy import |
| `apps/api/` | FastAPI app; `/api/v1/*` plus the three v0.1 routes |
| `apps/web/` | Single static page |
| `migrations/` | Numbered SQL schema files |
| `tests/` | Automated tests and JPL reference fixture |
| `docs/adr/` | Architecture decisions |
| `app.py`, `engine.py`, `static/`, `tests/test_core.py` | The original v0.1 package prototype, left in place and still runnable (`uvicorn app:app`); not used by the current app |
| `docs/legacy_v0.1_package/` | Reference copy of that prototype, used by the import test |

Project documents: `ARCHITECTURE.md`, `ROADMAP.md`, `REQUIREMENTS_MATRIX.md`,
`DEVELOPMENT_LOG.md`, `SYSTEM_STATE.json`, `SECURITY.md`, `PRIVACY.md`, `LICENSES.md`.

## Conventions

- Dasha year = 365.25 days; Dasha dates are UTC. Other software may differ by days to weeks.
- Ephemeris: Swiss Ephemeris built-in Moshier mode (no data files).
- A local time that occurred twice needs `fold` (0 first, 1 second); a time
  that never existed is rejected.
- Whole-sign houses; latitudes beyond ±66° and years outside 1800–2200 are rejected.
- Birthplace list is 15 Indian cities with approximate coordinates; anything
  else needs latitude/longitude typed in.

## Licensing — read before sharing

Swiss Ephemeris is AGPL with a paid professional alternative. Private use is
fine; distributing or hosting this needs one or the other. Details in `LICENSES.md`.


## Deploying (Railway)

The repository has a `Dockerfile`, which Railway finds and builds by itself. On Railway the service needs:

- a **volume mounted at `/data`** (database, uploaded originals, backups, saved keys);
- `TRIKAL_API_TOKEN` — a long random value (32+ characters). The web page asks for it once per browser session;
- `TRIKAL_SECRET_KEY` — another long random value, used to encrypt AI keys saved from the Setup tab;
- a generated public domain. `RAILWAY_PUBLIC_DOMAIN` is added to the allowed hosts automatically.

`APP_ENV=production` (set in the image) refuses to start without the token. The image includes Tesseract
(Hindi, Sanskrit, English) and ffmpeg.

Book list, legal sources and what to buy: [docs/BOOK_SOURCES.md](docs/BOOK_SOURCES.md).
