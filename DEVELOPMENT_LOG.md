# Development log

Dated record of what was actually done. Newest first.

## 2026-12-13 — Session 55: start-up no longer fills the disk with database copies (v0.47.1)

- The v0.47.0 deploy crashed at start-up: "No space left on device" while copying `/data/trikal.sqlite3` to
  `trikal.sqlite3.bak-v22`. Every migration made a full copy of the database first, so the live volume had filled
  with `.bak-v*` copies of a large library.
- Now a full copy is made only before a migration that can drop, delete, rewrite or rename data (`db.needs_backup`);
  additive migrations (new tables, indexes, columns) need none. Before a copy the free space is checked and the start
  refuses with a clear message if it is short; a copy that fails half-way is removed. At start-up, a
  `.bak-v<current>` file that its own SQLite header proves incomplete (shorter than its declared pages) is removed;
  complete backups are never touched. Older complete backups stay until the owner decides.
- Tests: backup only for data-changing migrations, low-disk refusal, half-written copy removed, only provably
  incomplete backups removed.

## 2026-12-13 — Session 54: owner sign-in by e-mail and password (v0.47.0, schema 23)

- Owner request: sign in on the live URL with an admin e-mail and a temporary password that is replaced by the
  owner's own password at the first sign-in.
- `services/accounts.py`, `migrations/0023_login_accounts.sql`: the admin account is created at start-up from
  `TRIKAL_ADMIN_EMAIL` and `TRIKAL_ADMIN_TEMP_PASSWORD` only when that e-mail has no account, so the variables never
  reset a changed password. Passwords are scrypt hashes; sessions are random tokens in an HttpOnly, SameSite=Strict
  cookie (Secure in production) and only their SHA-256 is stored; 24-hour sessions. With the temporary password a
  session may only read `/auth/me`, change the password or sign out. Every data-changing request with a session needs
  its CSRF token. Five wrong passwords lock the account for 15 minutes; unknown e-mail and wrong password get the
  same answer; the per-address limiter also applies. A password change signs out every other session.
  The API token keeps working as before.
- Page: a sign-in dialog replaces the token prompt (the token stays available as "Sign in with the API token");
  after a temporary password the dialog asks only for the new password twice; the header shows the signed-in
  e-mail with "Change password" and "Sign out". The page recovers the CSRF token by itself in a new tab.
- Browser check on localhost with fictional test values: first sign-in, forced change, mismatch message, app opens,
  create/delete a chat, CSRF recovery, sign out, old password refused, new password accepted.
- `tests/test_accounts.py` (8). Tests: 1053 passed.

## 2026-12-13 — Session 53: ZIP archives and RSS/Atom feeds (v0.46.0)

- Library: a `.zip` upload is read in the isolated parser. Each document inside goes through its own reader (text,
  HTML, PDF, DOCX, EPUB, XLSX, PPTX); its sections are labelled `member › section`. Archives inside the archive,
  audio/video, encrypted members, unknown formats and members that fail to parse are listed in a final
  "archive: files not read" section instead of stopping the upload. Refused: more than 500 files, more than 300 MB
  expanded, any member compressed more than 200:1 (over 1 MB), absolute or `..` paths.
- Tests: 1045 passed (17 new).
- `tests/test_zip_archive.py` (9): mixed archive, isolated parser, refusals, limits, upload to search.
- RSS 2.0, RSS 1.0 (RDF) and Atom feeds, uploaded (`.rss`, `.atom`, or `.xml` whose root is a feed) or added as a
  URL source (the fetcher now accepts the feed and XML content types): one section per item with title, date, link
  and the full content or summary as text. Links are recorded, never fetched. Plain XML stays plain text.
  `tests/test_feeds.py` (8).
- Live: v0.45.0 deployed. Markandeya Purana uploaded and checked (782 of 795 pages with text, 1.6 million
  characters); 47 of 48 books are on the live server. White Yajurveda (image-only scan) was restarted by the worker
  after the redeploy and is still running.

## 2026-12-13 — Session 52: streaming chat, XLSX/PPTX, cursor pagination (v0.45.0)

- Chat answers now stream: `POST /assistant/chats/{id}/messages/stream` sends server-sent events — `text` while the
  model writes, `tool` as each calculation runs, `done` with the stored chat (which replaces the preview, so a refused
  or broken answer is never kept), `error` otherwise. Validation (unknown chat, empty text) still fails with a normal
  HTTP error before the stream starts. `send()` and the stream share one generator, so the gates, budget checks and
  spend ledger are the same. The page reads the stream and falls back to the plain route if streaming is not
  available. Checked in the browser against a demo server with a slow scripted model (no live model call).
- Library: XLSX (one section per sheet, rows as `a | b | c`, the formula results Excel saved — nothing is
  recalculated) and PPTX (slides in presentation order, speaker notes) are read in the isolated, time-limited parser,
  with stdlib XML only, size and cell limits, entity refusal and relationship targets kept inside the package.
  The test files are built by hand; no file from real Office was tried.
- Cursor pagination (`core/paging.py`): opaque keyset cursors on `/sources`, `/ingestion-jobs` and
  `/assistant/chats` with `page_size` and `cursor`; without them the old plain lists come back unchanged.
- Tests: 1028 passed (19 new).
- Live: v0.44.0/v0.44.1 deployed. Della Porta (stuck before the worker fix) and 6 more books finished; 46 of 48 are on
  the live server. Railway removed the deployment again during White Yajurveda (image-only scan) and before
  Markandeya was sent.
- Not done: PDF file export (needs a Devanagari font download — owner approval), voice input, ZIP archives.

## 2026-12-12 — Session 51: workers survive a locked database at start-up (v0.44.1)

- Found in the live logs: after a redeploy the previous container still held the SQLite file for a while; the
  ingestion and Book Hunter workers' start-up recovery raised "database is locked" outside their error handling and
  the threads ended, so an uploaded book stayed "queued" with nothing to run it. `db.retry_locked` now retries the
  recovery with doubling waits (up to 30 s) until it succeeds or the worker is stopped; other errors still raise.
- `tests/test_worker_startup.py`: the retry helper, and a worker whose first recovery hits a lock keeps running
  (fails without the fix).
- Live server: Railway removed the deployment again about an hour after it started (third time). The cause is on
  the Railway side (plan or usage limits); 39 of the 48 prepared files are on the live server, 9 are left.

## 2026-12-12 — Session 50: chat simple mode without AI (v0.44.0)

- Owner report: the Ask tab showed only "The chat is off" until AI was set up. `services/assistant_offline.py`: when the
  assistant is not ready, the chat answers in simple mode instead of refusing. A rule-based reader finds the intent
  (kundali, dasha, Panchang, numerology) and the date (ISO, dd/mm/yyyy, "15 May 1990", Hindi month names), time
  ("10:30 am", "subah 10:30", "shaam 6:15", "10 baje") and place (exact name in the place list, English or Hindi)
  and runs the same tools; answers use fixed Hinglish, English and Hindi templates and always say that simple mode is
  on. Other text points to the right section. Nothing is sent anywhere and nothing is spent. Simple-mode turns are
  stored as app notes, so a later AI conversation does not replay them.
- The gate now says "Simple mode is on", lists what Setup still needs in the page language, and has an "Open Setup"
  button.
- Tests: simple-mode answers in three languages (kundali, missing details, Panchang, numerology, a section pointer),
  nothing sent to the provider, no replay of simple-mode turns.

## 2026-12-12 — Session 49: chat assistant over all features (v0.43.0, schema 22)

- Owner request: one place to ask anything in natural language, in any language, and get answers from real
  calculations, including changes to a persona on command.
- `services/assistant.py`: a manual tool-use loop on the Messages API (`claude-opus-5-5`, effort medium, server-side
  refusal fallback, top-level prompt caching). The app hosts the loop so persona data stays on this server and each
  tool call runs on the app's own engines. Tools: find_place, birth_chart, chart_analysis, dasha_timeline, transits,
  panchang, kundali_matching, numerology, traditional_meaning, search_library, list_personas, get_persona,
  propose_persona_change, open_app_section. The system prompt forbids stating any number that did not come from a
  tool, keeps CALCULATED FACT / TRADITIONAL MEANING / SUMMARY apart, and rules out death, illness and investment
  predictions. Every answer shows which calculations ran.
- Gates: AI policy purpose `assistant_chat` (new; Setup checkbox), a Claude key, the monthly budget (checked before
  every model call with a worst-case estimate; actual cost written to the shared ledger), and, for a stored persona,
  an active `external_providers` consent (the first feature that uses it). Changes are stored as proposals and run
  only on Confirm (create persona, add event / fact / goal, new birth details); the model cannot delete anything.
- `migrations/0022_assistant.sql`: conversations, messages (as exchanged, so a chat continues), proposals. App notes
  (budget reached, provider unreachable) are shown but never replayed to the model.
- Page: "💬 Poochho" tab (chat bubbles, calculation chips, Confirm / No on proposals, persona picker, past chats,
  spending line). Home command box: questions ("meri shaadi kab hogi") now go to the chat with a section hint, and
  a partly typed command ("/re") lists matching commands. Textarea placeholders are now translated.
- Banner corrected: data is sent to Claude only when the owner turns AI on in Setup.
- `tests/test_assistant.py` (9 tests, scripted client, no network): gates, tool results reaching the model,
  history replay, consent refusal without leaking birth details, confirm/reject, bad tool input, budget and
  provider errors, and every tool against the real engines.
- Not done: no live model call was made (it would spend from the owner's key); streaming replies; voice input.

## 2026-12-12 — Session 48: spec §34 command routes (v0.42.0)

- `services/commands.py`, `GET /commands`, `GET /commands/resolve?q=`: all 43 command routes listed in spec §34
  plus `/milan`, `/lal-kitab`, `/ratna`, `/psychology`, `/setup`. Each maps to the page section that does the work
  and states `available`, `partial` (what is missing) or `unavailable` (which prerequisite). Plain Hinglish or English
  words resolve too ("aaj ka din" → `/panchang`, "gun milan" → `/milan`). `/analyze-url` reports itself switched
  off until URL sources are enabled in Setup. A command only opens a section; it never runs or deletes anything.
- Home: "⌨️ Seedha likhiye" box and an "All commands" table with each command's state.
- Command descriptions and notes in Hinglish, English and Hindi (`services/commands_i18n.py`, `?lang=`); a test
  requires both translations for every text (v0.42.1).
- `tests/test_commands.py`: the spec's list is parsed from `MASTER_SPEC.md` and every entry must exist and point to
  a real tab; non-available commands must say what is missing; alias resolution and input limits.
- Live server: after v0.41.0 was pushed the uploads resumed; see the session's report for counts.

## 2026-12-12 — Session 47: consent switches on the persona page; reminders need consent (v0.41.0)

- Found while reviewing P-05: the persona page could show consents but not grant or withdraw them, so the group
  backtest (needs `research_participation`) could not be switched on from the page. The persona page now has two
  switches, "include in the group backtest" and "remind me when a forecast's deadline has passed"; each grants or
  withdraws the consent through the existing API.
- `scheduler._run_outcome_reminders`: a forecast about a persona gets a reminder only while that persona has an active
  `reminders` consent (the twin page already said so; the scheduler did not enforce it). Held-back reminders are
  counted in the run message.
- Browser check on the throwaway test server: grant and withdraw both stored correctly; the new kundali cards render.
  The fictional persona was deleted afterwards.

## 2026-12-12 — Session 46: Ashtottari dasha, Bhava Chalit, partial aspects; library on the live server (v0.40.0)

- `dasha.ashtottari`: BPHS Ashtottari (108 years; Surya 6, Chandra 15, Mangala 8, Budha 17, Shani 10, Guru 19,
  Rahu 12, Shukra 21), 28 nakshatras with Abhijit (276°40′–280°53′20″), groups of 4, 3, 4, 3… from Ardra, balance
  with every nakshatra of a group as an equal share, antardashas from the period's own lord. `ashtottari_applicability`
  reports the BPHS condition (Rahu, not in the Lagna, in a kendra or trikona from the Lagna lord); the table is shown
  either way. Some programs measure the balance over the group's arc instead; that is stated in the output.
- `kundali.sripati_bhavas` + `ephemeris.sidereal_quadrant_cusps`: Bhava Chalit by Sripati (Porphyry cusps as
  madhyas, sandhis halfway between them) as `bhava_chalit` in every kundali.
- `aspects.partial_drishti`: BPHS partial aspects (3rd/10th 1/4, 5th/9th 1/2, 4th/8th 3/4, 7th full; Shani, Guru,
  Mangala special aspects full) under `graha_drishti.partial`. Rahu and Ketu still get no aspect.
- Kundali page: Bhava Chalit, partial-aspect and Ashtottari cards (Hinglish, English, Hindi).
- Live server: the 168-title book list imported; the 48 prepared public-domain/open-licence files are being
  uploaded one by one with their metadata (subjects mapped to the app's subject list).
- `tests/test_ashtottari_chalit.py` (12 tests) checks each against its stated definition; no other program was
  used for comparison.

## 2026-12-12 — Session 45: group backtest with a shuffled-birth control (v0.39.0)

- `services/group_backtest.py`, `POST /backtest/group`: the personal backtest's fixed rule over every persona with
  an active `research_participation` consent (the first feature that enforces that consent purpose, spec P-05),
  birth data and life events that are current, undisputed and dated to the day. Exact Poisson-binomial p-value of
  the pooled fits; shuffled-birth control (each person's events scored against another person's chart, a random
  derangement, 200 times) with its own p-value; a verdict that needs both, plus at least 20 events from 2 people.
- Research tab: "Group backtest" card. Roadmap step 1 ("Group backtest") is now available; it needs real,
  consented data to say anything.
- Browser check: two fictional personas with the same birth data gave a chance p of 0.02 but a shuffled-control
  p of 1, so the control correctly showed the "effect" was not tied to the right chart.
- `tests/test_group_backtest.py`: exact tail, false alarms on 60 no-effect datasets, a planted effect found and
  passing the control, consent and event filters.

### Verification
`pytest -q` → 961 passed; walkthrough 63/63.

## 2026-12-12 — Session 44: upload race fix (v0.38.1)

- Found while importing the library locally: two uploads of the same file with the same Idempotency-Key, sent at
  the same moment, both passed the "already exists?" checks; the second then hit the unique (owner, sha256) index
  and returned HTTP 500. `_put_object` now inserts with OR IGNORE and reuses the stored object; `_insert_job`
  returns the existing job when the idempotency key was taken by a concurrent request.
- `tests/test_ingestion.py::test_racing_uploads_of_the_same_file_and_key_do_not_fail` simulates the race; it fails
  without the fix (IntegrityError) and passes with it.
- Local library: 47 of the 48 prepared files imported into the local app (the live server was not changed).
  Not imported: Markandeya Purana (parsing over 600 s), White Yajurveda (image-only scan; OCR over 180 s a page).
  The local upload limit was raised to 120 MB for the import and set back to 60 MB.

## 2026-12-12 — Session 43: master-spec review, backtest, muhurta finder (v0.38.0)

- MASTER_SPEC reviewed against the code; `REQUIREMENTS_MATRIX.md` brought up to date (10 rows changed, 6 added:
  134 verified, 9 partial, 22 planned, 4 blocked). Notable remaining gaps: Shadbala, Bhava Bala, Vimshopaka,
  Ashtottari and Chara dasha (need published worked examples), user accounts, encryption at rest, a PDF file,
  neural multilingual retrieval, and every learning or empirical-model item that needs consented outcome data.
- `services/backtest.py`, `POST /backtest`: a person's dated events against the dasha periods the tradition links
  with them; the rule is fixed in advance; chance share from exact dasha dates; binomial p-value; Bonferroni.
  A test runs 3000 random event sets and checks the false-alarm rate stays near 5%. (A first test with 200 sets
  showed 9.5%; 5000 sets per seed gave 4.3-5.1% against the binomial 4.7%, so the method was right and the small
  test was noisy.)
- `services/muhurta_finder.py`, `POST /muhurta/find`: good Choghadiya and Abhijit windows minus Rahu Kalam,
  Yamaganda and Gulika, checked for tithi, karana, yoga, Tarabala and Chandrabala; windows that have passed today
  are dropped.
- UI: "Shubh samay dhoondho" on Home; "Apni Kundali ko apni zindagi par parkhein" under the Kundali.
- `docs/PREDICTION_ROADMAP.md`: what measured, automatic prediction requires (outcomes, pre-registration, baselines,
  shuffled-birth controls, time-split testing, honest reporting) and suggested next features.
- Library preparation (local only): 44 legally available books; files downloaded and checked; imported into the
  local app. Not imported: White Yajurveda (image-only scan, OCR too slow) and Markandeya Purana (parsing over 600 s).

### Verification
`pytest -q` → 956 passed; walkthrough 62/62; checked in the browser on a separate test server.

## 2026-12-12 — Session 42: Matching, Vastu and Numerology results in Hindi and Hinglish (v0.37.0)

- `services/i18n_tabs.py`: `language` on `POST /matching`, `/vastu/evaluate` and `/numerology` (default English, so
  existing callers are unchanged). Koota details, what each koota looks at, talk points, bands, yoni animals, varna,
  gana and nadi names; Vastu room names, verdicts, zones (deity and element), remedies, practical advice, plot rules
  and building-science notes; the numerology note. The page sends the chosen language and rebuilds the results when
  the language changes.
- `tests/test_tabs_i18n.py`: Hindi results contain no English for four couples (including the same person twice) and
  nine rooms with plot answers; English stays the default.
- Local preview: `PARSER_TIMEOUT_SECONDS=600` in the launch configuration, matching the live service.

## 2026-12-12 — Session 41: the owner's book list, researched

- The research on the 71 titles left unclear (interrupted by a usage limit) was completed: for each title, whether a
  public-domain or openly licensed edition exists on a legitimate source (archive.org library scans, Project Gutenberg,
  Wellcome), with the publication year and the death years that decide the rights in India and the USA.
- `docs/book_list.json` written: 168 titles in 17 categories. 44 available legally (each note names the edition, the
  rights basis and the source page), 87 to buy, 18 already in the library, 4 stand-ins, 12 unclear (a death year or
  date could not be confirmed, so nothing was downloaded), 3 not found.
- Notable: Radhakrishnan's Principal Upanishads stays in copyright (Hume's 1921 translation is the legal alternative);
  Phaladeepika and Jataka Parijata (1930s translations) are public domain in India but not yet in the USA;
  the pseudo-Aristotle Physiognomonica becomes free in India on 1 January 2027.
- Imported into the local app. Nothing was downloaded or uploaded, and nothing was sent to the live server.
- `tests/test_book_list.py`: the shipped list is valid and every 'available' note links only archive.org or Project Gutenberg.

## 2026-12-12 — Session 40: the whole report in Hindi and Hinglish (v0.36.0)

- `services/report_i18n.py`: Hinglish and Hindi for every fixed label, value, hint and note of Meri Report; graha, house
  and number themes; Big Five descriptions and habit ideas; Guna Milan talk points and bands; free practices; Vastu plot
  rules, remedies, rooms and directions; yoga rules (as patterns); Saturn's phases. In Hindi, names of grahas, signs,
  nakshatras, yogas, kootas and gems are written in Devanagari, also inside the pictures. Only text the person typed stays as typed.
- The report is rebuilt when the display language changes.
- `tests/test_report_i18n.py`: a Hindi report (three birth years) has no English left; a Hinglish report has no English
  sentences; the English report is unchanged.

### Verification
`pytest -q` → 939 passed. Checked in the browser in Hindi and English.

## 2026-12-12 — Session 39: completing each discipline's parameters (v0.35.0)

Audit of what each discipline normally covers and the app did not:
- Kundali: dignity was by sign only; no moolatrikona, friendship, house-by-house analysis or yogas.
  `astrology_engine/analysis.py` adds exact exaltation degrees and strength, moolatrikona, five-fold friendship,
  a twelve-house analysis with a stated rule-of-thumb tally, and 16 yogas each reported with its rule.
  Lagna-based items are withheld when the birth time is not exact. `POST /charts/analysis`.
- Numbers: personal year/month/day, maturity, birthday number, karmic debt (`numerology.further_numbers`).
- Mind: the 50-item IPIP Big Five (public domain), keying checked against the published key, with Hinglish and Hindi
  wording; the 10-item form is now translated too.
- Vastu: plot shape, cut and extended corners, slope, road side; borewell, septic tank and parking rooms.
- Palm: three more questions (finger lengths, Sun line, fullest mount).
- Meri Report: houses, yogas, further numbers, plot checks, and the palm and face answers from the Palm & Face tab.
- Fixed in review: an already-running Sade Sati was listed as a coming change dated today; plot answers were missing
  from the report's Vastu section.

### Verification
`pytest -q` → 934 passed; accuracy 27/27; walkthrough 60/60. Checked in the browser.

## 2026-12-11 — Session 38: every category reads by its own tradition, for everyone (v0.34.0)

Audit: Palm & Face only showed diagrams; numerology gave sums without meanings; the Kundali summary named Lagna,
Rashi and Nakshatra without saying what the tradition associates with them; the Big Five asked for numbers.

- `services/readings.py` and routes `GET /readings/questions/{palm|face}`, `POST /readings/{palm|face}`,
  `GET /readings/number/{n}`, `GET /readings/kundali`, `POST /readings/mind`. All text in English, Hinglish and Hindi.
- Palmistry (8 questions: hand type, heart, head, joined start, life-line curve, fate, thumb, Venus mount) and
  Samudrika (7: face shape, forehead, eyes, brows, nose, lips, chin) as look-and-pick with big picture buttons; the
  palm diagram highlights the line being asked about. Readings are the common associations, in our own words.
  No lifespan, illness or death readings; the life-line reading says length does not show lifespan.
- Numbers 1-9: planet (Indian numerology), keywords, day, colour. Rashi keywords for all 12; deity, symbol and lord
  for all 27 nakshatras. Big Five levels in plain words.
- Read-aloud (browser speech, hi-IN or en-IN) on Today, Kundali meaning, numbers, palm/face readings, Big Five and the
  report summary. "A+" bigger-text switch, remembered in the browser.
- Mann: emoji answer faces instead of numbers.
- Fixed in review: a middle-finger emoji had been chosen for "under the middle finger" (replaced with ⬆️);
  `/readings/mind` was shadowed by `/readings/{kind}`; the questions sat below the diagram instead of beside it.

### Verification
`pytest -q` → 924 passed; walkthrough 56/56. Checked in the browser on desktop and at 375 px with bigger text.

## 2026-12-11 — Session 37: picture-first interface, no expert mode (v0.33.0)

- Expert mode removed. Navigation: main categories first (with icons), then the research tools under "🧰 Saadhan",
  always visible. Numerology has its own tab.
- A small SVG infographic library (`IG` in index.html): gauge, bars, donut, columns, timeline, day line, moon phase,
  Lo Shu grid, number badges, dignity chips. Used in Today, Kundali, Milan, Ank, Vastu, Mann and Meri Report.
- Meri Report: sections carry a category and pictures; the page groups them by category; an A–Z summary
  ("Saar") on top combines the parts in plain sentences in Hinglish, Hindi or English, each labelled as
  calculation, tradition, self-report or research, with a tone (good / neutral / needs care). The summary
  only restates calculated facts and traditional associations; it predicts nothing.
- New report section "Strength of the houses (Ashtakavarga)".
- Fixed in review: equal Big Five answers produced "highest on X and lowest on X"; overlapping day-line labels;
  labels wider than their dasha bar; tiny day-line text on phones.

### Verification
`pytest -q` → 912 passed. Checked in the browser on desktop and at 375 px: no horizontal overflow, no console errors.

## 2026-12-11 — Session 36: lessons from five open-source projects (v0.32.0)

Five repositories (kerykeion, stellium, VedAstro.Python, VedicAstro, CircularNatalHoroscopeJS) were read
in full; see `docs/research/open_source_review.md`. No code was copied; features were re-implemented from
their definitions and checked independently.

- `astrology_engine/kp.py`, `astrology_engine/extras.py`, `astrology_engine/western.py`, `services/advanced.py`.
- Routes: `POST /kp`, `POST /kp/horary`, `GET /kp/divisions`, `POST /charts/extras`, `POST /western`,
  `POST /western/synastry`, `POST /western/progressions`; `moon_phase` in `POST /panchang`.
- Kundali tab: a "Gehra ganit" card loads KP, Ashtakavarga, upagrahas, yogas, Arudhas and the Western chart.
- Ayanamshas: KP new, True Chitra, Yukteshwar, J. N. Bhasin.
- Bug fixed: the Swiss Ephemeris sidereal mode is global; calculations now hold a lock
  (`ephemeris.SWE_LOCK`), so parallel requests with different ayanamshas cannot mix.
- A duplicate Hora implementation was written and removed: the Panchang already had it.
- Not added: Shadbala (needs per-component checks against published examples), fixed stars and Chiron
  (need ephemeris files), remote calculation services, death/medical/earthquake predictions.

### Verification
`pytest -q` → 911 passed. Accuracy check 27/27, end-to-end walkthrough 51/51. Checked in the browser.

## 2026-12-11 — Session 35: accuracy check and end-to-end walkthrough

- `scripts/accuracy_check.py` (report: `docs/research/accuracy_check.md`): 21 checks against references
  that do not come from the engine (NASA JPL Horizons, USNO equinox and solstice times, NASA new and full moon
  times, the Lahiri definition, a Meeus ascendant, published city coordinates, hand-worked numerology, Guna Milan,
  Rahu Kalam, Vastu and Big Five examples). 21 of 21 pass; worst planet error 0.67 arcsecond, worst Panchang end
  time about 3 seconds, equinoxes and moon phases within a minute.
- `scripts/e2e_walkthrough.py` (report: `docs/research/e2e_walkthrough.md`): an invented person and partner
  through all features over the real API on a throwaway database, with a fake AI provider. 45 of 45 steps pass.
- Both run as `tests/test_end_to_end.py`.
- Bug found and fixed: the page's security policy blocked the local photo preview in Palm & Face
  (`img-src` lacked `blob:`), so the preview never showed. Unit tests could not see it; the browser check did.
- What cannot be measured with invented data: whether a traditional reading or forecast comes true. That needs
  real outcomes recorded in advance in the Forecast Registry.

## 2026-12-10 — Session 34: Meri Report

### Implemented (v0.31.0)
- `services/report.py`, `POST /api/v1/report`, the "Meri Report" tab and home tile: nine optional input boxes; the
  report contains only the parts its inputs allow (numbers, Western sun sign, Kundali, now, next ten years, gems,
  Lal Kitab houses, past events in their dasha periods, Big Five, goals with an if-then plan, Vastu, Guna Milan) and
  always "how to read this report" (Barnum effect, confirmation bias, self-fulfilling prophecy).
- Every line carries its kind: calculation, tradition, self-report or research.
- A translation fragment (" tak") was rewriting English words ("take"); removed.

### Asked for but not done, and why
- Reading palms, faces or house photos automatically: no method with evidence behind it, and photos of people are
  biometric data. The house is entered as rooms on a grid; palm and face zones link to the library.
- Medical details to make predictions "stronger": there is no evidence that they would, and health data is highly
  sensitive. Not collected.
- Fibonacci, "theory of everything": no honest way to apply them to a person's future; not used.

### Verification
`pytest -q` → 888 passed. Report checked in the browser with a date only and with eight of nine boxes filled.

## 2026-12-10 — Session 33: place search and the simple interface

### Problem reported by the owner
The Kundali form listed only 15 cities, and the page was too hard for a new or unschooled user.

### Implemented (v0.30.0)
- `core/places.tsv` from GeoNames (CC BY 4.0): world cities over 15,000 people plus every Indian place over 1,000;
  37,729 places, 7,245 in India, 860 with a Devanagari name. `services/places.py`, `GET /api/v1/places`.
  Credited on the page and in `LICENSES.md`.
- Type-ahead place search in the Kundali, Milan and Lal Kitab forms; it fills latitude, longitude and time zone.
- Home tab: ten tiles and "today" (tithi, weekday, nakshatra, sunrise/sunset, Rahu Kalam, Abhijit, current
  Choghadiya) for a place remembered in the browser's local storage.
- Kundali form as three steps; coordinates, ayanamsha and the rest under "more options". Hidden required fields
  (which made the browser refuse to submit silently) are gone; errors are plain sentences.
- "At a glance" summary (Lagna, Moon sign, nakshatra, current Mahadasha, Mangal Dosha) above the charts; the full
  calculation is under one disclosure, open in Expert mode.
- Simple / Expert switch: ten research tabs are hidden until Expert mode is ticked.
- Larger type and touch targets, sticky scrolling tab bar, two-column fact tiles on phones.

### Verification
`pytest -q` → 885 passed. Checked in the browser at desktop and 375 px, in Hinglish and Hindi; no console errors.

## 2026-12-10 — Session 32: Vidya modules, book list, leaner search index

### Implemented (v0.29.0, schema 21)
- Panchang: solar noon, day length, Rahu Kalam, Yamaganda, Gulika, Abhijit Muhurta, 8 + 8 Choghadiya
  (`astrology_engine/muhurta.py`); checked against the printed weekday rules.
- Kundali: equal bhava, Mangal Dosha (two house lists, from Lagna, Moon, Venus), natural relation to the sign lord,
  birth-time accuracy (exact / approximate / unknown) with a reliability statement.
- Guna Milan (`astrology_engine/matching.py`, `POST /api/v1/matching`), Lo Shu grid and named numerology numbers.
- Vastu (`services/vastu.py`), Lal Kitab house chart (`services/lal_kitab.py`), palm and face zones
  (`services/samudrika.py`), Ratna (`services/ratna.py`), Big Five and habits (`services/psychology.py`,
  migration 0021), library passages by topic (`GET /api/v1/knowledge/topic`), six new tabs.
- The owner's book list (`services/book_list.py`, migration 0020, card in Knowledge Studio).
- The in-memory vector index is built in shards of at most 65,535 passages (two-byte positions), one shard at a time.

### Not done
- Lal Kitab's own judgements and upay: not reproduced (in copyright); shown from the owner's copies once added.
- Mangal Dosha and Nadi/Bhakoot cancellations; South Indian (Dashakoota) matching.
- The legal-source research for the 70 unchecked titles of the owner's 168-title list stopped at the usage limit;
  those titles show "not checked yet" until it is finished.

### Verification
`pytest -q` → 883 passed. All six new tabs and the Kundali additions were exercised in the browser.

## 2026-12-10 — Session 31: DOAB from its public list, files supplied by the owner

### What was found
- DOAB's REST search refuses programs (403 on the development computer and on the server), its website search is
  closed to robots, and it has no newer public API. It publishes its list as a CC0 file (`DOAB.csv`, 80 MB,
  39,539 rows: 36,072 books and 3,467 chapters). robots.txt on that host sets no restriction.
- OAPEN (where 42% of the files live) and DOAB's own pages answer an honest client with a "Making sure you're
  not a bot!" page (403), and then rate-limited the development computer's address after three probes. No
  further requests were made to those hosts. The check is not worked around.

### Implemented (v0.28.0, schema 19)
- `services/book_hunter/catalogue.py`: download of the list on request (streamed to disk through
  `safe_fetch.fetch_file(sink=...)`), a separate SQLite/FTS5 index built and swapped in atomically, searched
  locally; routes under `/api/v1/book-hunter/catalogues`. The old REST adapter was removed.
- Results whose licence is accepted but whose file a program cannot fetch are marked `manual_file`. The owner
  opens the file link in a browser, saves the file and attaches it (`POST .../results/{id}/attach`); the same
  file checks, rights note and ingestion path apply. Attached files are finished by the ingestion worker and
  closed by `jobs.reconcile`.
- A Setup switch for CC no-derivatives licences beside the non-commercial one (both off). CC BY-NC-ND, DOAB's
  most common licence, needs both.
- A book deleted from the library shows as "removed" in Book Hunter and can be added again (before, it stayed
  "added" and blocked a second attempt).

### Checked in the browser (local app)
- List download and build from the real file: 36,072 books; progress shown as megabytes, then rows.
- Search "annual astrology sanskrit": one result, "The Jewel of Annual Astrology" (CC BY 4.0), with the file
  link and the attach button. A small test PDF was attached through the page, read, indexed and offered in
  "Ask your books"; it was then deleted from the library and the row offered attaching again.

### Verification
`pytest -q` → 860 passed.

### Deployed (owner said "Haan, push karo")
- Commit 5386ce6 pushed; Railway built and started v0.28.0, schema 19, all 24 sources present, Book Hunter on,
  both licence switches off.
- The DOAB list was fetched on the server on request: 80 MB in, 36,072 books indexed (76 MB), 12 s in all.
- DOAB searches there: "annual astrology sanskrit" 1 result, "psychology of personality" 20 results (12 with
  an accepted licence, 8 needing review), each about 2 s including the worker's polling.
- Library search on the server: 0.30–0.35 s per request from the owner's computer.
- Not tried on the server: attaching a real OAPEN file (it has to be saved by a person in a browser).

## 2026-12-10 — Session 30: Book Hunter, EPUB, faster retrieval

### Baseline
`pytest -q` before any change: 776 passed. Checkout: branch main at 1857b50 plus uncommitted doc edits.

### Implemented
- `services/book_hunter/` (providers, rights, search, files, jobs), migration `0018_book_hunter.sql`,
  13 routes under `/api/v1/book-hunter/`, the Book Hunter card in Knowledge Studio, two Setup switches and
  an optional Google Books key in Setup (kept in the existing key store, sent in a header).
- `safe_fetch.fetch_file` for book files; EPUB parsing in the isolated parser (`.epub` uploads work too).
- Retrieval: an in-memory numpy index for the vector part. On 16,669 real passages a vector search went
  from 5.5–7 s to 0.15 s with identical results; the plain-Python path remains for machines without numpy.
- Ask your books: the question's topic words are searched as well (a full-sentence question found nothing
  before unless the AI expanded it); with a source filter the search looks deeper; quotation checks accept
  words broken across lines in scans (letters must still match in order).
- The owner's reference kit (`TRIKAL_AI_Book_Hunter_Integration_Kit`) was read as a starting point. Changes
  made against it: Internet Archive uploader-set licences are not trusted without a publication year up to
  1929; lending items are marked restricted; DOAB fields follow its real record; Google keys go in a header.

### Live checks (2026-12-10, development computer)
- Internet Archive and Open Library: real search (27 merged results for one query), record checks, one real
  12 MB public-domain download, ingestion with OCR, search hit, and a real cited answer (DeepSeek, 0.0011 USD).
- Google Books: HTTP 429 without an API key. DOAB and OAPEN REST: HTTP 403 "address not allowed".
- 24 public-domain/open files from `docs/BOOK_SOURCES.md` were uploaded to the server (37,238 passages).
  Search there took 7–8 s on v0.26.0, which is what the numpy index fixes once deployed.

### Mistake made and fixed
- `PARSER_TIMEOUT_SECONDS=900` was set on the server; the limit is 600, so the server did not start for a few
  minutes. Set to 600.

### Verification
`pytest -q` → 851 passed (75 new, in `tests/test_book_hunter.py`).

### Deployed (owner said "Haan, push karo")
- Commit d2e9fd6 pushed; Railway built and started v0.27.0, schema 18, all 24 sources present.
- Book Hunter switched on in the server's settings. A live search there finished in 6 s: Internet Archive and
  Open Library answered, Google Books 429 (no key), DOAB 403 (the server's address is refused as well).
- Library search on the server (37,238 passages): 0.36–0.48 s per request measured from the owner's computer,
  of which about 0.45 s is the network round trip. The first search after a restart builds the index (about 8 s).

### After the deploy
- The first search after every restart waited 5–8 s while the in-memory index was built. The index is now
  built by a background thread at start-up (`retrieval.warm`). `pytest -q` → 852 passed.
- Measured on the server, the vector part still took 1–3.5 s per question (keyword: 0.27 s including the
  network). The first numpy version scanned every stored n-gram id (about 56 million) for each question,
  which was fast on the development computer and slow on Railway's shared CPU. It is replaced by an inverted
  index (n-gram id -> passages), so a question reads only its own n-grams' lists. On 16,669 real passages:
  0.003–0.010 s per vector search, same hits, same order, zero score difference from the plain path.
  `pytest -q` → 853 passed.

### Needs the owner
- A Google Books API key in the server's Setup tab, and AI keys there before "Ask your books" can answer.
- Whether to build a local DOAB search from DOAB's CC0 metadata files.

## 2026-12-09 — Session 29: real provider runs, ask-your-books, subject-aware processing

### Real AI runs (owner's keys, saved by the owner in the local app; invented test passage)
- DeepSeek (`deepseek-flash`): four of four claims correct, quotes verbatim, cost 0.0023 USD; balance check OK.
- OpenRouter with `anthropic/claude-sonnet-5.5` (chosen by me as a strong, moderately priced model; the owner
  can change it), privacy "no data collection": four of four, cost 0.0104 USD.
- The keys were not copied to the server: putting a key anywhere is the owner's step.

### Implemented
- `services/library_qa.py`, `POST /api/v1/ask`, `GET /api/v1/ask/history`, purpose `library_qa`, a card at the
  top of Knowledge Studio and a Setup checkbox.
- Book subjects (`metadata.subject`, 13 values) with subject-specific extraction instructions; rules are drafted
  only for Jyotish and Lal Kitab books.
- Setup's OCR line now uses the same detection as the OCR code (it said "not installed" on Windows).

### Library books
- The owner's 40-book list was checked for legal sources; see `docs/BOOK_SOURCES.md`. 24 public-domain or
  open-licence files (18 works) were downloaded from archive.org, Project Gutenberg and OpenStax and uploaded
  to the server with subject, translator, edition and a rights note. Lal Kitab (5 volumes) and 10 other titles
  are in copyright and must be bought by the owner; 7 were left out because their status is not confirmed.
- Server switches: upload limit 200 MB, `PARSER_TIMEOUT_SECONDS=900`.

### Not possible / not done
- Fine-tuning or "training" the providers' models: not offered by these APIs to this app. The app instead grounds
  the models in the owner's books (search plus citations) and gives subject-specific instructions.

### Verification
`pytest -q` → 776 passed (7 new in `test_library_qa.py`).

## 2026-12-09 — Session 28: public domain, full screen-by-screen check

### Domain
The Railway service domain is now https://trikal-ai.up.railway.app (renamed in the dashboard). The
running app refused it ("Invalid host header") because the allowed hosts still held the old name;
`ALLOWED_HOSTS=trikal-ai.up.railway.app` was set on the service and the app redeployed.

### Checked by hand in the browser (fictional data, local server), every tab
Kundali (4 chart styles, Varga choice, transits, transit calendar, Varshaphal, number sums, hora,
saving a chart to a persona); Personas (create, events, facts, goals, versions, export); Knowledge
Studio (library upload with details, search, manual AI flow to an accepted claim, versions); Graph
(add, review, neighbourhood); Rules (create, review, evaluate, birth-time range); Forecast Registry
(register, outcome, withdraw, review, CSV); What-if (savings, ranges, milestone, save); Feedback
(feedback, proposal); Research (draft); Reports (generate, open, CSV, summary); System (status, run
both tasks); Setup (test without a key, switches). English, Hindi and a 375-pixel phone screen.
All the test records were deleted afterwards.

### Fixed
- Claude counted as "has a key" even without one, so a book batch made three failing calls before
  stopping; it now stops at once with "no API key".
- Words the translator skipped (haan/nahi, apni, theek, vakri/margi, hua, rule outcomes, forecast
  states) now translate; "Sthiti" showed as "Case" in English.
- The graph neighbourhood table kept an old status after a review.
- Long unbroken text (the upload format list) pushed the System tab wider than a phone screen.

### Verification
`pytest -q` → 769 passed.

### Not checked live
AI answers from Claude, DeepSeek or OpenRouter: no key is on the server yet. Registering an experiment
was left to the automated tests because a registered experiment cannot be deleted.

## 2026-12-09 — Session 27b: deployed

- GitHub: public repository https://github.com/Elipact/trikal-ai (AGPL-3.0), pushed from this folder.
- Railway: project and service `trikal-ai`, volume `trikal-ai-volume` at `/data`, domain
  https://trikal-ai-production.up.railway.app. `TRIKAL_API_TOKEN` and `TRIKAL_SECRET_KEY` were generated as
  64-character random values and piped into Railway variables; they were never displayed.
- Railway's Config-as-Code (`railway.json`) is retired since 2026-12-01, so the file was removed and Railway
  builds the root Dockerfile directly. The image runs as root because the volume is root-owned.
- Checked on the live URL: `/api/v1/ready` all true with the worker running; the API answers 401 without
  the token or with a wrong one; with the token: version 0.24.0, production, Tesseract and ffmpeg found,
  saving keys on the server available.
- On the owner's earlier decisions, the server's AI policy was set to 20 USD a month for books and chart
  explanations, backups and reminders were switched on, and the licence decision was recorded as AGPL.
- Not yet on the server: any AI key (the owner adds them in Setup), any source, any data from this
  computer (the server started with an empty database).

## 2026-12-09 — Session 27: three AI providers, library and whole-book processing, OCR, deployment

### Owner decisions (2026-12-09)
- AI providers: Anthropic Claude, DeepSeek and OpenRouter, one chosen at a time in Setup.
- Downloads approved: OCR (done), speech-to-text and a better search model (not done, see Limits).
- Licence: public GitHub repository `Elipact/trikal-ai` under **AGPL-3.0**; deploy on the owner's Railway
  account with a public URL.

### Implemented
- `services/ai_providers_http.py`: DeepSeek (`deepseek-flash` / `deepseek-v4-pro`, peak/off-peak prices,
  balance check) and OpenRouter (model list with per-token prices, `data_collection: deny` by default or
  zero-data-retention, reported cost, key check), from the providers' documentation read on 2026-12-09.
  Gateway: per-provider settings, a missing key is refused before any call, unknown prices refused.
- Setup: provider cards (choose, key, check, model, privacy), AI policy and budget, switches (backup,
  reminders, audio/video, web sources, upload size) that apply without a restart (`services/runtime.py`).
- Schema v17: `sources.metadata`, `ai_requests.batch_id`, `ai_batches`. `services/ai_batches.py`: a book is
  processed passage by passage through the gateway (purpose `book_extraction`: claims and rules in the
  app's rule language, each with a verbatim quote); stops at the budget, on a closed policy or after three
  failures in a row; resumable; restart-safe; duplicates from overlapping passages merged; "accept all".
  Accepted rules are candidate rules whose interpretation is the source's own quoted words.
- Knowledge Studio library: multiple files and drag-and-drop, per-file progress, book details, process /
  stop / resume / review.
- `services/ocr.py`: scanned PDF pages and images through Tesseract (`hin+san+eng`); the coverage report
  says which pages were read by OCR. Tesseract was already installed here; the Hindi, Sanskrit and English
  `tessdata_fast` language files were downloaded into `data/tessdata` (not in the repository).
- Keys saved from Setup on a server are encrypted with Fernet under `TRIKAL_SECRET_KEY`.
- Deployment: root `Dockerfile` (Python 3.14, Tesseract with Hindi/Sanskrit, ffmpeg, lock file),
  `railway.json`, Railway domain allowed automatically, proxy headers; `LICENSE` (AGPL-3.0 text from
  gnu.org); a source-code link on every page.
- Fixed: stacked cards could grow wider than their column (horizontal scrolling in Knowledge Studio).

### Verification
`pytest -q` → 769 passed. Provider tests use an httpx mock transport; OCR tests generate an image-only
PDF and a PNG and read them back; batch tests use a fake provider. Browser: Setup shows the three provider
cards; a fictional file was uploaded through the library with its details and then deleted.
**No request has been sent to any AI provider by me.**

### Limits
- Speech-to-text and a neural search model were approved but not added: each needs PyTorch-sized
  downloads (over 1 GB) and much more memory and CPU than a small Railway service has. They need their own
  decision about where to run.
- OCR quality on Sanskrit and old prints is uneven; check OCR pages against the book.
- DeepSeek accounts may be billed in CNY; the ledger counts the USD prices from DeepSeek's page.

## 2026-12-09 — Session 26: Setup tab, key store, permanent spend ledger

### Why
The owner asked for one easy place to provide everything. Starting a terminal and typing a key
there did not work for them; the first real Claude test therefore never ran.

### Implemented
- Schema v15 `ai_spend`: append-only (update and delete blocked by triggers), written on every
  billed send including refusals; the monthly figure now comes from it. Before, deleting a request
  or its source erased its spending.
- `services/keystore.py`: key kept in memory; optional "remember" encrypts it with Windows DPAPI
  (current user) into `data/private/ai_keys.dat`; refused on systems without DPAPI. Never returned,
  logged, audited or backed up. The Claude provider takes a Setup key first, then the SDK's own lookup.
- Schema v16 `owner_settings`; licence decision recorded (four choices) and audited.
- `services/setup.py` and routes `/setup/status`, `/setup/ai-key/{provider}` (PUT, DELETE, check),
  `/setup/ai-test`, `/setup/licence`. The key check lists models: free, sends no text. The test sends a
  fixed invented passage through the normal gateway (policy and budget apply).
- Setup tab (12th tab) with the checklist, key form, test button and licence form.
- `scripts/start_with_claude.ps1` kept as an alternative way to start with a key.

### Verification
`pytest -q` → 738 passed, 0 failed, 0 skipped. Key tests use an invented key string; the DPAPI
test checks the file does not contain the key in the clear and that a new store can read it back.
Browser: Setup tab lists ten items (two optional), key field is a password field, no console
errors. No key was entered and no licence choice was saved by me; **no request has been sent to
Anthropic yet**.

### Limits
- Checklist details and errors from the server are in English.
- A key entered without "remember" is lost when the server restarts.

## 2026-12-09 — Session 25b: AI budget set

- Owner chose a monthly AI budget of 20 USD. On the owner's instruction the AI policy was set to:
  automated sending allowed, purposes `claim_extraction` and `chart_explanation`, 20 USD a month.
  Every send still needs a click (with a confirmation) in the AI card and must fit the remaining budget.
- Credential check (presence only, no value read): `ANTHROPIC_API_KEY` not set, `ant` CLI not
  installed. So nothing can be sent yet; a send would be recorded as failed at no cost.
- Status wording for the allowed state fixed.

## 2026-12-09 — Session 25: Claude connected as the owner's AI provider (closed by default)

### Owner decisions (2026-12-09)
- Provider: Anthropic Claude. Data that may be sent: source passages and chart calculations without
  name or birth details. Monthly budget: **not chosen** — so none is set; the policy stays at 0 and
  nothing can be sent until the owner sets one.

### Implemented
- `anthropic` 1.17.0 added (with httpx2, httpcore2, jiter, sniffio, truststore, docstring_parser);
  lock file, SBOM and LICENSES updated; `pip-audit` re-run: no known vulnerabilities.
- `services/ai_providers.py`: `ClaudeProvider` — `claude-opus-5-5`, effort `medium` (stated, not left
  to the default), `max_tokens` 8000, server-side `fallbacks: "default"` (a declined request is re-run on
  Anthropic's recommended model inside the same call), no thinking parameter (always on for this model).
  Cost is added up over every attempt in `usage.iterations`; unknown models are charged at the highest
  listed price. The budget check uses an upper bound computed locally (one token per character, full
  output ceiling at the highest price), so no text leaves before the check passes.
- Refused or cut-off replies are recorded as failed **with** their cost, so the ledger does not miss
  money spent on unusable answers.
- Schema v14: `ai_requests` rebuilt so a request need not point at a passage.
- Purpose `chart_explanation` and `POST /api/v1/ai/requests/chart`.
- AI card: provider choice, a send button with a confirmation, the chart-explanation button with the
  privacy note, and a policy/budget form.

### Verification
`pytest -q` → 728 passed, 0 failed, 0 skipped (13 new). Every Claude test uses a fake client; a
test checks the real provider's client is never created. Browser: provider listed, policy closed,
a prepared chart text with no date/time/place, and a send attempt refused with
`egress_not_allowed`; the test request was deleted. **No request has been sent to Anthropic.**

### Limits
- Output quality is unknown until a first real run on the owner's own text.
- Prices are hard-coded from the 2026-11 price list; if Anthropic changes them the ledger will be off
  until the table is updated.
- The budget check is deliberately pessimistic (about $0.34 reserved per request while the real cost
  is usually a few cents), so a small budget allows fewer sends than it would pay for.

### For the owner
1. Give the SDK a credential yourself: `ant auth login`, or set `ANTHROPIC_API_KEY` before starting
   the server. Do not paste a key into the app or into this chat.
2. Knowledge Studio → AI assistance → AI policy: switch on, tick the purposes, set the monthly limit.

## 2026-12-09 — Session 24: Panchang extras, eclipses, Varshaphal, Yogini dasha, CI steps by hand

### Correction to Session 23
I wrote that everything left needed an owner input. That was wrong for part of Phase 07: hora,
lunar month, eclipses, the solar return and Yogini dasha are astronomy or plain counting rules
and need no source text. They are done here.

### Implemented
- Panchang: `hora` (24 rows), `lunar_month` (amanta, adhika, start/end), `tithi_at_sunrises`
  (kshaya/vriddhi), `next_sunrise`. A Hora table and two new rows in the Panchang card.
- `transits.eclipses()` (Swiss Ephemeris global eclipse search); eclipses in the calendar.
- `charts.varshaphal()` and `POST /api/v1/varshaphal`; a Varshaphal card.
- `dasha.yogini()`; `yogini_dasha` in the Kundali; a Yogini card.
- CI: ran the test and retrieval steps by hand. `scripts/eval_retrieval.py` crashed on a
  Windows console (cp1252 cannot print Devanagari) — fixed with UTF-8 output. The step was named
  "report is current" but compared nothing; renamed. Python 3.14 added to the matrix.

### Verification
`pytest -q` → 715 passed, 0 failed, 0 skipped (26 new). References quoted from memory, not
from a stored file: adhika Shravana 2023 and Jyeshtha 2026, Paush Purnima 2024, eight eclipse
times 2024–25 (all within five minutes, types match). Hora: every weekday of a week starts with
its own lord. Solar returns 365.2564 ± 0.02 days apart. Browser (in English, the owner's chosen
display language, left as it was): Panchang rows, Hora table, Yogini card, Varshaphal card and
four 2024 eclipses in the calendar. The Varshaphal card first failed in the browser
(`degree_in_rashi` is already formatted text) — fixed; the tests had not caught it.

### Limits
- Yogini: definition from memory of common references; not compared with another program.
- Eclipses: global maximum only; no local visibility, magnitude or contacts.
- Lunar month: amanta only; samvatsara names not given (regions count the cycle differently).
- Varshaphal: no year lord, Sahams, Tajika aspects or Mudda dasha.
- CI: Python 3.12/3.13 and Linux not tried; the audit job not re-run (no dependency change since
  the 2026-12-08 audit); install from unpinned `requirements.txt` not tried (it would fetch
  whatever versions are newest).

### Next
Now genuinely owner-dependent: see `SYSTEM_STATE.json` → `next_tasks`.

## 2026-12-08 — Session 23: AI gateway (no provider), media containers, install and load checks

### Implemented
- **Phase 11 groundwork.** Schema v13 (`ai_policy`, `ai_requests` with an immutable prompt).
  `services/ai_gateway.py`: prepare (one passage, masked, stored and hashed), manual transport,
  `send()` for automated providers behind policy + purpose + monthly budget, cost ledger, reply
  parsing with verbatim-quote and ontology checks, acceptance into candidate claims. Eleven
  routes; a card at the end of the Knowledge tab. `PROVIDERS` is empty.
- **Phase 06 first slice.** `services/media.py`; `ENABLE_MEDIA` (default off).
- **Phase 18.** `scripts/load_test.py`; `docs/operations/load_test.md`.

### Decisions
- No provider adapter was written. Choosing a provider, what may be sent and how much may be
  spent are the owner's decisions; code that can call out before those exist would be a risk
  with no use. The gate is tested with a fake provider that lives only in the test file.
- Media handling is off by default because it runs an external program on uploaded bytes.
- Proposals are recomputed from the stored reply on every read; nothing derived is stored except
  which proposal became which claim.

### Verification
`pytest -q` → 689 passed, 0 failed, 0 skipped (17 new), run both in the project environment
and in a **new virtual environment built only from `requirements.lock.txt`** (`pip check` clean).
Load test: 600 requests, 8 threads, 0 errors, median 63 ms, p95 150 ms on this machine.
Browser: uploaded a fictional text, prepared a request (e-mail masked), pasted a reply with one
true and one false quote — the false one was refused, the true one became a candidate claim; then
deleted the source, the request and the two entities again.
Media files for the tests are generated by ffmpeg (a tone and an invented subtitle track).

### Limits
- No model has been called by this software. How well any model follows the prepared instruction
  is unknown.
- Masking covers e-mail addresses and runs of ten or more digits only. Names and addresses in a
  source text are not detected.
- The verbatim-quote check proves the words are in the passage, not that the claim reads them
  correctly; review is still required.
- Media: no transcription; picture-based subtitles are listed, not read; upload size is still
  limited by `MAX_UPLOAD_BYTES` (10 MB by default).
- The load test is one run on an empty database on one machine.

### Next
Everything left needs the owner: source text, download approvals (speech, OCR, embeddings, browser
automation), AI provider with data rules and budget, licences, and real outcome data.

## 2026-12-08 — Session 22: moonrise, number sums, savings over ranges

### Implemented
- Panchang: `moonrise`, `moonset` (first after local midnight, `on_requested_date` flag).
- `astrology_engine/numerology.py` and `POST /api/v1/numerology`: Pythagorean and Chaldean letter
  tables, vowels/consonants, reduction steps, birth-date numbers. A card under the Kundali form.
- `simulation.savings_range` and `POST /api/v1/simulations/savings/range`: yearly return and
  inflation drawn from a triangular distribution over a range the owner states; percentiles;
  share of runs reaching the goal; work capped at 3,000,000 run-months. Optional fields in the
  What-if form.

### Verification
`.venv/Scripts/python -m pytest -q` → 672 passed, 0 failed, 0 skipped (13 new).
Moon events: topocentric true altitude of the Moon's centre at each reported time lies between
−1.1° and −0.55° (expected about −0.83°), computed through a different library call; successive
moonrises 24.2–25.5 h apart; moonrise within 1.5 h of sunrise at the 2024-01-11 new moon and of
sunset at the 2024-01-25 full moon. Not compared with a printed almanac.
Number sums checked against hand additions. Range runs: zero-width range equals the calculator;
every run lies between the all-low and all-high deterministic cases.
Browser: all three shown with fictional input; English heading for the range block checked.

### Decisions
- Earlier I declined a Monte Carlo model because no distribution could be justified. This one does
  not claim one: the range is the owner's assumption, labelled as such, and `probability` stays null.
- Number sums carry no meanings; any meaning would need a cited source like every other rule.

### Environment note
`ffmpeg` is already installed on this machine (found while checking). Tesseract is not. Phase 06
audio/video container handling could use it without a download; speech-to-text still needs a model.

### Next
Unblocked candidates: Phase 11 groundwork (provider-neutral gateway with consent, redaction preview
and spending ledger, no provider configured), Phase 06 media metadata via the installed ffmpeg,
Phase 18 fresh-install check of the lock file and a local load test.

## 2026-12-08 — Session 21: transit calendar and report CSV

### Implemented
- `transits.stations()` (sign changes of the daily speed, bisected to under a minute) and
  `transits.calendar()`; `POST /api/v1/transits/calendar` for a year or a month, Moon optional;
  a calendar button on the transit card.
- `reporting.export_csv()` and `GET /api/v1/reports/{id}/csv`: long format, UTF-8 with BOM,
  strings beginning with `= + - @` prefixed with an apostrophe, numbers untouched. CSV button in
  the Reports tab.
- Folder `data/private/sources/` created for the source text the owner will supply.

### Verification
`.venv/Scripts/python -m pytest -q` → 659 passed, 0 failed, 0 skipped (6 new).
Stations for 2024 compared with published dates quoted from memory (Mercury ×6, Saturn ×2,
Jupiter ×2, Mars ×2, Venus none) — all within 1.5 days; those dates are not from a stored file.
Browser: 2024 calendar for the fictional chart showed 62 events including Guru → Vrishabha on
2024-05-01 (8th from Moon, 3rd from Lagna); a report was generated, its CSV fetched (HTTP 200,
text/csv), and the report deleted again.

### Limits
- The calendar lists ingresses and stations only: no combustion, eclipses or planetary war.
- The CSV is a flat dump of the stored report, not a set of formatted tables.

### Next
Waiting for the owner's source text (see `waiting_on_owner`). No sizeable unblocked work remains.

## 2026-12-08 — Session 20: display language, five-level Dasha, transit aspects, scheduler, rate limit

### Implemented
- **Display language (Phase 17).** `apps/web/i18n.json` maps each Hinglish source string of the
  page to English and Hindi. A small translator in the page rewrites rendered text and the
  `placeholder` / `title` / `aria-label` attributes, watches for new content, and restores the
  original on switching back. It never touches form values, API payloads or stored data; an
  `<option>` without a value gets its original text pinned as its value before translation.
  `scripts/i18n_extract.py` lists the page's literal strings; a test fails if any is neither
  translated nor deliberately skipped, or if the dictionary holds a string the page no longer has.
- **Phase 07.** `dasha.running()` gives Mahadasha → Antardasha → Pratyantardasha → Sookshma →
  Prana for one moment, with the shift in days caused by one minute of birth-time error and a
  per-level "resolvable" mark. `astrology_engine/aspects.py` now builds both the natal drishti
  table and a transit-to-natal table. Route `POST /api/v1/dasha/running`; both shown on the
  transit card.
- **Phase 20 (first slice).** Schema v12: `scheduled_tasks`, `task_runs` (immutable),
  `reminders`. `services/scheduler.py` with two task kinds (outcome reminders, backup), six
  routes, a System-tab panel. `ENABLE_SCHEDULER` (on by default, off under test).
- **Phase 18.** `RequestRateLimiter`: `RATE_LIMIT_PER_MINUTE` (default 600, 0 = off), 429 with
  `Retry-After`.
- Fixed: the page's `table()` helper printed "[object HTMLInputElement]" when a cell was an
  element. Found in the browser, not by the tests.

### Verification
`.venv/Scripts/python -m pytest -q` → 653 passed, 0 failed, 0 skipped (22 new).
Transit aspects and the five Dasha levels for the fictional chart on 2024-01-01 were worked out by
hand first (Shani in Kumbha → Mesha, Simha, Vrishchika; Shani/Budha/Shukra/Shukra/Surya with
lengths 6939.75, 983.13, 163.86, 27.31, 1.37 days) and matched.
Browser: in English, all eleven tabs were scanned for leftover Hinglish words with a fictional
chart loaded and none was found; Hindi and the return to Hinglish checked on the Kundali and
System tabs; select values unchanged after translation. Scheduler panel renders with working
controls. I did **not** switch a task on in the real database (a configured task cannot be
removed through the API); enabling and running are covered by the automated tests.

### Limits
- The English and Hindi wording is mine and has not been reviewed by a fluent reader.
- Only literal strings are covered. Text that arrives from the server (status lists, error
  messages, task descriptions) stays in English; engine names and user text are never translated.
- Short fragments are also replaced inside longer text, so a user-entered phrase that happens to
  contain one may be shown translated. Stored data is unaffected.
- The translated pages were scanned on an almost empty database; rows that only appear with data
  were checked by the coverage test, not by eye.
- Prana and often Sookshma are shorter than the birth-time error allows; the page says so.
- The scheduler runs only while the server runs. Reminders appear only in the page.
- The rate limit is per address and in memory; it does not replace accounts or a reverse proxy.

### Next
Nothing sizeable is left that does not need the owner: see `SYSTEM_STATE.json` → `waiting_on_owner`.

## 2026-12-08 — Session 19: aspects and degree geometry

### Implemented
- `GRAHA_DRISHTI` in `astrology_engine/constants.py`: Parashari full sign aspects only.
- Kundali output gains `graha_drishti` (convention text plus, per graha, each aspected sign, its
  house from the Lagna and the grahas sitting there). Shown as a "Graha drishti (D1)" card.
- Four rule predicates (13 in total): `graha_aspects_graha`, `graha_aspects_house`,
  `graha_degree_between` (lower bound included, upper excluded), `grahas_within_degrees`
  (shorter arc). New argument kinds degree, orb and pair, with validation.
- Chart facts now carry the longitudes at every sampled time, so degree tests are evaluated at
  each sample and return unknown when the samples disagree.

### Decisions
- Rahu/Ketu as the aspecting graha return unknown with a stated reason: authors differ and no
  source has been supplied. They can still be the target of an aspect.
- Same sign is not an aspect (that is `grahas_conjunct`).
- No built-in moolatrikona ranges or combustion orbs. Those numbers vary by source; a rule gives
  its own range and cites its own source.

### Verification
`.venv/Scripts/python -m pytest -q` → 631 passed, 0 failed, 0 skipped (55 new: 53 in
`test_rules.py`, 2 in `test_kundali.py`). Expected aspects were worked out by hand from the
fictional chart's placements before running. Browser: the drishti card showed the same 13 rows,
no horizontal overflow, no new console errors.

### Limits
- Partial aspects, Rahu/Ketu aspects, rashi drishti (Jaimini) and aspects in divisional charts
  other than through the `chart` argument's sign positions are not modelled.
- The table states geometry only. No meaning is attached and no rule uses it yet: the catalogue
  is still empty.

### Next
Application language switch is the only sizeable unblocked item. Everything else is in
`SYSTEM_STATE.json` → `waiting_on_owner`.

## 2026-12-08 — Session 18: Phase 15 research-lab machinery

### Implemented
- Schema v11: `experiments` (protocol locked by trigger once registered; finished experiments
  cannot be reopened; registered experiments cannot be deleted) and `experiment_forecasts`.
- `services/research.py`: protocol validation (two to eight arms from the specification's A–H
  catalogue, each with its permitted information; baseline and test arm; minimum paired cases ≥ 10;
  analysis plan; number of hypotheses, which sets the interval level by Bonferroni); registration
  with a SHA-256 of the protocol; enrolment rules (probability required, no outcome yet, one
  forecast per arm per case, and in prospective designs registered after the experiment);
  analysis (per-arm Brier and log loss, paired Brier difference against the baseline, wins/losses/
  ties, seeded bootstrap interval, verdict only at the preregistered sample size); conclusion
  rules ("supported" refused unless the test arm scored better; "not-supported" refused when data
  are insufficient); abandonment with reason; findings register.
- The probability that was enrolled is the one scored, even if the forecast is revised later.
- 12 routes; Research tab.

### Verification
`.venv/Scripts/python -m pytest -q` → 576 passed, 0 failed, 0 skipped (10 new in `test_research.py`).
The analysis tests use invented probabilities with outcomes chosen so the right answer is known
in advance (always-better, always-worse, mixed with ties, too few cases).
Browser: created and inspected a draft; same-arm protocol refused; draft deleted. I did **not**
register an experiment in the real database, because a registered experiment cannot be removed.
Registration, enrolment, analysis and conclusion are covered by the automated tests only.

### What this is not
No experiment has been run and no result exists. The machinery says nothing about whether any
method predicts anything. A real study needs consenting participants, verified birth data,
outcomes adjudicated by someone independent, and enough cases; none of that exists here.

### Limits
- Cases are treated as independent; several cases about one person are not.
- Outcomes come from the registry, where most are user-reported.
- Only the Brier score is compared. No dataset manifests, splits or ablation.
- Deleting a persona removes its enrolments from experiments (privacy takes precedence), which can
  reduce an experiment's sample after the fact; the analysis then reports the smaller numbers.

### Next
Small unblocked items only: application language switch, aspect and degree-level dignity
predicates. Everything larger is listed in `SYSTEM_STATE.json` → `waiting_on_owner`.

## 2026-12-08 — Session 17: Phase 16 records and gates; calculator runs in reports

### Implemented
- Schema v10: `feedback`, `learning_candidates`, `candidate_feedback`. Feedback content and
  proposal content are immutable; a decided proposal cannot change status; the database itself
  refuses `approved` without an evaluation.
- `services/learning.py`: eight feedback types; proposals of six kinds citing feedback; evaluation
  record (method, result, supports/does not support, optional before/after metric, held-out flag
  with a caution when it is not); decision with a required note; approving against a negative
  evaluation needs an explicit override, which is stored; `applied_reference` to note where an
  approved change was actually made. Usability feedback cannot be cited for rule, claim,
  calculation, retrieval or source changes.
- `rules.rollback`: makes an earlier reviewed version active again; the replaced one is kept.
- Saved savings calculations now appear in the persona's report (section 17, labelled
  CONDITIONAL SCENARIO) and all saved runs appear in the persona export.
- 13 new routes; Feedback tab; rollback button in the Rules tab.

### Verification
`.venv/Scripts/python -m pytest -q` → 566 passed, 0 failed, 0 skipped (10 new in `test_learning.py`).
Browser: a rule-change proposal citing "the page was pleasant" was refused; approval before an
evaluation was refused; after recording an evaluation it was approved, the page stated that
nothing had changed in the system, and the applied reference was recorded.

### A gap I created and closed
Proposals had no delete route, so my own browser-test proposal could not be removed from the
real database. Added owner deletion (audited) and removed it. The system still never deletes a
proposal by itself.

### Limits
- This is bookkeeping for decisions made by a person. Nothing learns: no reranking from feedback,
  no calibration update, no rule discovery, no training.
- The evaluation is whatever the person writes; the system does not run or check it.
- Milestone runs and saved calculations without a persona are not in any report.

### Next
What remains without the owner's input is small: the application language switch and browser
tests (the latter needs a download). Everything larger is in `SYSTEM_STATE.json` → `waiting_on_owner`.

## 2026-12-08 — Session 16: Phase 14 — deterministic what-if calculators

### Implemented
- Schema v9: `simulation_runs` (immutable).
- `services/simulation.py`:
  - **Savings**: monthly compounding at a net return of (1 + return) × (1 − fee) − 1; end-of-month
    contributions with an optional yearly step-up; amounts in today's money by dividing by
    cumulative inflation; one tax charge on the total gain at the end. Returns the final figures,
    a year-by-year table, whether and when a goal is reached, the shortfall, the monthly
    contribution needed to reach the goal, up to five named variants compared with the base, and
    a sensitivity table (one assumption changed at a time, sorted by effect).
  - **Milestone**: finish date for a fixed number of hours at a weekly pace, with pace variations.
  - Every result is labelled CONDITIONAL SCENARIO, carries its conventions and limits,
    `probability: null` and `uses_astrological_input: false`. Unknown input names are refused, so
    nothing like a sign or a Dasha can be passed in.
- 5 routes; runs are stored only when asked; What-if tab in the web page.
- Report sections 17 and 22 now say that calculators exist but are not brought into reports yet.

### Found by the tests
The "monthly amount needed for the goal" was rounded to the nearest 0.01, which could round
down: entering the displayed figure then missed the goal by a fraction. It is now rounded up.

### Verification
`.venv/Scripts/python -m pytest -q` → 556 passed, 0 failed, 0 skipped (25 new in `test_simulation.py`).
Checks against formulas worked independently of the code: zero return equals plain addition; a
lump sum over ten years equals 1.08¹⁰; contributions match the annuity formula; return equal to
inflation leaves real value unchanged; the fee case equals (1.08 × 0.99)¹⁰; tax equals 20% of
the gain and nothing on a loss; the required contribution, plugged back in, reaches the goal.
Browser: a fictional case (1,00,000 start, 5,000 a month, 8% return, 5% inflation, 10 years)
gave 11,16,514 nominal and 6,85,443 in today's money, with two variants and the sensitivity table;
a saved run was listed and then deleted.

### Limits
- Constant rates, no volatility, simplified tax, one account. Stated with every result.
- No probabilistic simulation: there is no data to justify any distribution, so none was invented.
- Saved runs are not included in reports or in the persona export.

### Next
Phase 17 language switch and automated browser tests.

## 2026-12-08 — Session 15: Phase 18 — operations items that needed no outside input

### Implemented
- `services/backup.py` + `scripts/backup.py`, `scripts/restore.py`: backup folder (SQLite online
  backup, retained originals, manifest with SHA-256 per file and row counts); `verify` compares
  every file and runs SQLite's integrity and foreign-key checks; `restore` refuses an unverified
  backup, moves existing data aside instead of deleting it, applies pending migrations and
  completes the search index.
- `GET /api/v1/ready`: database reachable, schema current, keyword index intact, search index and
  graph consistent; 503 when any check fails. No token needed, booleans only.
- Wrong-token throttling: 10 failures per address per minute, then 429.
- Request log (`trikal.access`): method, path, status, duration, request ID. No query, no body.
- `scripts/sbom.py` → `docs/security/sbom.json` (35 components, every one declares a licence).
- `docs/RELEASE_CHECKLIST.md`, `docs/security/dependency_audit.md`.
- `.github/workflows/ci.yml`, `deploy/Dockerfile`, `deploy/compose.yaml`, `.dockerignore`.

### Verification
`.venv/Scripts/python -m pytest -q` → 531 passed, 0 failed, 0 skipped (10 new in `test_operations.py`).
- Rehearsal test: populate every kind of record, back up, delete data, restore into a separate
  folder, start a second app on it; personas, events, search, retained original, graph, rules and
  a report with its original hash all present; the restored system accepts new writes.
- Tampered database file, missing objects folder, planted extra file and broken manifest are each
  detected; a failed restore writes nothing.
- A backup taken at schema v3 restores and upgrades to the current schema.
- Real run on this machine's data folder: `scripts.backup create` then `verify` → OK.
- `pip-audit` on the 35 pinned packages → no known vulnerabilities (run from a throwaway
  environment so the project's own environment gained no packages).

### Three mistakes of mine in the first test run
A persona inserted without any version (my fixture, not reachable through the API), an attempt to
unlink a directory, and a garbled assertion. All three were in the test file and were corrected
there; no production code changed because of them.

### Not verified — stated plainly
- The CI workflow has never run. The project is not in a GitHub repository.
- The Dockerfile and compose file have never been built or started. Docker is not installed.
  They may need fixes on first use (most likely around compiling `pyswisseph`).
- Backups are unencrypted.

### Next
Phase 14 deterministic what-if calculators.

## 2026-12-08 — Session 14: Phase 17 — chart layouts and accessibility pass

### Implemented
- `services/chart_svg.py`: North Indian (houses fixed), South Indian (signs fixed, clockwise from
  Meena top-left), East Indian (signs fixed, anticlockwise from Mesha top centre, two signs per
  corner) and circular (twelve fixed sectors) drawings. Input is validated; each cell carries
  `data-sign` / `data-house` so a drawing can be checked against its data.
- `POST /charts/render`, `GET /charts/styles`. The web page no longer draws charts itself: it asks
  the server, so page and report share one tested implementation. Chart style is chosen in the
  Kundali form, remembered in the browser, and passed to the printable report (`?chart=`).
- Accessibility: tabs follow the WAI-ARIA tab pattern (roles, `aria-controls`, roving tabindex,
  arrow/Home/End keys), tab panels are labelled, skip link, visible focus ring, `scope` on table
  headers, page language set to `hi-Latn`, error/success colours given dark-theme values.

### Found by the tests
- East Indian chart: nine Grahas in a corner triangle ran outside the chart (y = 412 of 400).
  Crowded cells are now centred on their anchor and the Lagna mark moved to the cell's outer edge.
- A follow-on bug from that fix: an empty cell was shifted by half a line. Fixed.
- My script assumed nine tabs; there are eight.

### Verification
`.venv/Scripts/python -m pytest -q` → 521 passed, 0 failed, 0 skipped (12 chart, 6 static-page tests new).
Layout expectations in the tests are written from the layout conventions themselves (which sign
sits where), not read from the renderer's tables. Contrast is computed with the WCAG formula for
ink, muted, accent, error and success colours on both backgrounds in both themes (all ≥ 4.5:1;
the old dark-theme error red was about 3:1 and was replaced).
Browser: all four layouts for a fictional chart, checked by eye against the placements; arrow,
End and wrap-around keys on the tab bar.

### Not done
- The application's own labels are still Hinglish only. A Hindi/English switch means moving about
  300 strings into a dictionary; reports already offer the three languages for headings.
- No screen-reader session, no automated browser test, no PDF file, no voice output.
- The East Indian and circular layouts follow the conventions as I know them; they have not been
  compared with charts from other software.

### Next
Phase 18 items that need no outside input: backup/restore with a rehearsal test, CI workflow, Dockerfile.

## 2026-12-08 — Session 13: Phase 12 report generator

### Implemented
- Schema v8: `reports` (content and manifest immutable by trigger; SHA-256 of content).
- `services/reporting.py`: builds the specification's 30 sections from existing services.
  17 sections can hold content (summary, inputs, persona, D1, Vargas, nakshatra, rule traces,
  Dasha and transits, past timeline, present facts and goals, forecasts, knowledge citations,
  evidence and uncertainty, evaluation, missing information, updates, manifest); 13 have no module
  behind them and are returned as `unavailable` with the reason. Depths concise / standard /
  research; sections not in the chosen depth are returned as `omitted`.
- A report can be made for a persona or for bare birth details. It reads only.
- `GET /reports/{id}/html`: one self-contained page, no script, all values escaped, strict CSP,
  North Indian charts drawn server-side, print styles. Headings in Hinglish, Hindi or English.
- Reading a stored report recomputes its hash and reports `integrity_ok`.
- 5 routes; Reports tab (generate, summary, open/print, JSON, regenerate, delete).

### Found while testing
- Two of my test checks were wrong (a string search that matched escaped text, and a regular
  expression that swallowed neighbouring chart cells). I confirmed with a separate script that the
  page contained no raw tags before changing the tests; the renderer was not changed for this.
- The first rendering was very long (one line per list item). The generic renderer now puts
  scalar values in a two-column grid and joins short lists; checked visually.

### Verification
`.venv/Scripts/python -m pytest -q` → 503 passed, 0 failed, 0 skipped (11 new in `test_reports.py`).
Browser: research-depth report in Hindi for a fictional persona: 14 sections included, 16
unavailable, 30 sections and 17 charts in the page, no script elements, Devanagari legible.
Test persona and reports deleted afterwards.

### Limits
- This is a compilation, not a reading: there is no Graha/Bhava analysis, no nakshatra symbolism,
  no life-domain text, because nothing in the system produces them.
- Only headings are translated; values and notes are in English or as entered.
- No PDF file is generated; the page is meant for the browser's print-to-PDF.
- Section 27 shows scores for all of the owner's forecasts, not only this persona's.
- Without a transit date the report uses today's date, so two reports made on different days differ.

### Next
Phase 17 items that need no outside input (South Indian chart, language switch, accessibility pass).

## 2026-12-08 — Session 12: Phase 13 prediction registry completed

### Implemented
- Schema v7: `forecast_voids`, `outcome_reviews` (both immutable), `forecasts.registration_context`.
- Closing a forecast without yes/no: `invalid` (any time before an outcome), `unverifiable`
  (only after the deadline), `cancelled` (only before it), each with a reason. Closed forecasts
  accept no outcome, revision or second closure, stay in the registry and are counted.
- Outcome reviews: a named adjudicator confirms or disputes a recorded outcome, stating the basis
  and optionally citing an ingested document. The outcome row is never changed. Verification is
  reported as user-reported, confirmed-by-review or disputed.
- Registration context frozen with every forecast: schema and ontology versions, retrieval model,
  number and hash of source versions, reviewed rule versions, and "forecast model: none".
- Metrics: log loss (clipped to [0.01, 0.99]), five-bin calibration table, expected calibration
  error, Brier skill score against the paired baseline, 95% bootstrap interval (fixed seed,
  withheld below 10 scored forecasts), Brier for confirmed-only and excluding-disputed, counts by
  category, rates of void, past-deadline-unresolved and unscored.
- `GET /forecasts.csv`; persona export includes closures and reviews; persona delete removes them.
- Forecast tab: close-without-outcome form, review form, calibration table, CSV download.

### Verification
`.venv/Scripts/python -m pytest -q` → 492 passed, 0 failed, 0 skipped (15 new in
`test_forecast_closure.py`). Every metric has a hand-computed expected value.
Browser: three fictional forecasts; one resolved and confirmed by review, one refused as
"unverifiable" before its deadline then cancelled, one left active; metrics and CSV matched.
Test persona deleted afterwards.

### Limits
- "Confirmed by review" records that someone says they checked evidence. With one account the
  system cannot tell whether that person is independent of the forecaster.
- The headline Brier score still includes disputed outcomes (shown separately as well), so a
  dispute never silently improves or removes a score.
- The bootstrap interval treats forecasts as independent, which several forecasts about one
  person are not; the caveat is returned with the number.
- No reminders: there is no scheduler.

### Next
Phase 12 reporting.

## 2026-12-08 — Session 11: Phase 08 rule engine and birth-time uncertainty walk

### Implemented
- `astrology_engine/rule_engine.py`: a rule is a JSON tree of `all` / `any` / `not` over nine
  whitelisted predicates (sign, house from Lagna or from a graha, conjunction, sign-level dignity,
  retrograde, house lord placement, Lagna sign, Moon nakshatra, reference to another rule), in any
  of the 16 Vargas. Validation rejects anything else; depth ≤ 8, ≤ 200 nodes. Kleene three-valued
  evaluation with a trace for every node. Chart facts are marked unstable when the stated
  birth-time uncertainty changes them, and predicates touching them return unknown with the reason.
- `services/rules.py` and schema v6: rules with immutable versions; candidate → reviewed/rejected;
  review refused unless the version has a predicate, an interpretation, an owned non-stale source,
  a locator, and no missing or circular references; a newly reviewed version supersedes the old one.
  Outcomes: present, cancelled (an exception applies), absent, indeterminate.
- Birth-time uncertainty walk (`POST /charts/uncertainty`): samples the stated range at a chosen
  step, refines each change to the second, reports stable and unstable features with the times of
  change, and evaluates reviewed rules across the range. `time_unknown` covers the whole local day.
- 10 new routes; Rules tab in the web page.

### What is deliberately absent
The rule catalogue is empty. I did not enter Gajakesari, Manglik or any other classical rule,
because no text has been supplied to cite, and a rule typed from memory would be exactly the
unsourced content the specification forbids. All rules in the tests are invented fixtures with
invented sources and are labelled as such. The form's pre-filled condition is a syntax sample.

### Verification
`.venv/Scripts/python -m pytest -q` → 477 passed, 0 failed, 0 skipped (60 new in `test_rules.py`).
Predicate tests use a chart whose placements were established in earlier sessions; expected
values were worked out by hand from those placements. The refined Lagna change time was checked
by computing the chart two seconds either side of it.
Browser: an invented rule was refused review without a citation, approved once a new version
cited an invented source, evaluated as present with exact time and as "cannot be decided" with
±90 minutes; the walk listed it as unstable across the range. Test records removed.

### Limits
- Stability inside `chart_facts` is checked at three times (earliest, stated, latest); a feature
  that changes and changes back inside the range would look stable there. The uncertainty walk
  does not have this weakness.
- No predicates yet for aspects, combustion, strengths or degree-level dignity.
- Rules are evaluated at about 60 points across an uncertainty range, not at every sample.
- `empirical_status` is always "untested"; nothing here has been compared with outcomes.

### Next
Phase 13 completion (independent outcome verification, more outcome states, calibration, log loss).

## 2026-12-08 — Session 10: Phase 09 human digital twin

### Implemented
- Schema v5: `life_events`, `goals`, `persona_facts`; `personas.profile_of` and `authorization_note`.
- `services/twin.py`: three kinds of record kept apart (events, facts, goals); dates stored only
  as precisely as known (YYYY, YYYY-MM, YYYY-MM-DD, range, approximate, unknown); evidence state
  where `verified` requires a stated basis; correction = new record + old marked superseded;
  retraction with a reason; hard delete; as-of view on recorded time and valid time;
  forecast-time snapshot; timeline with age bands and with predictions in their own list;
  missing-data report with consequences and no score.
- Gates: a profile about another person needs a confirmed agreement and a note on how it was
  given; a persona whose birth date is under 18 years ago cannot have forecasts registered.
- 20 new routes. Persona export now includes twin history; persona delete cascades to it.
- Web page: persona detail shows the missing-data table, timeline, and add/correct/retract/erase
  forms for events, facts and goals.

### Found while testing
- All twin POST routes answered 422 on the first run: the route factory's body type was a local
  variable, and this module's annotations are strings, so FastAPI could not resolve it. Fixed by
  attaching the types explicitly. (Code bug, caught by the tests.)
- Records returned from add/correct/retract lacked the evidence category that list responses
  carry. Now every returned record is labelled.

### Verification
`.venv/Scripts/python -m pytest -q` → 417 passed, 0 failed, 0 skipped (12 new in `test_twin.py`).
Browser: third-party profile refused without agreement; a persona with ±120 min birth time showed
which chart features change; an event dated to the month appeared on the timeline at age 22; a
wrongly shaped date was refused with a clear message; test persona deleted afterwards.

### Limits
- "Verified" means the owner states a document confirms it; the system does not see or check the document.
- Age is computed from the stated birth date; the minors gate does nothing when no birth date is given.
- No validated personality questionnaire (needs an instrument with usage rights and norms).
- Consent purposes other than storage are recorded and reported but gate nothing yet, because
  the features they would gate do not exist.
- The missing-data report is in English while the rest of the page is Hinglish.

### Next
Phase 08 rule engine (engine and traces; real rules need source texts).

## 2026-12-08 — Session 9: Phase 05 knowledge graph

### Implemented
- Schema v4: `entities`, `entity_aliases`, `claims`, `claim_links`.
- `services/ontology.py` v1: 30 knowledge entity types, 17 relations (none causal), 5 claim types;
  11 private/system entity types and 7 relations reserved and refused.
- `services/graph.py`: idempotent entity creation by normalised name or alias; look-alike
  suggestions (spelling, and Latin diacritics ignored); explicit merge that keeps an audit row;
  claims with source + version + locator, claim type, school, validity dates; review
  (candidate / reviewed / rejected); supersede that keeps the old claim; as-of queries on
  recorded time and valid time; stale flag when the source gets a newer version (approval then
  refused); conflicts (recorded links, potential by single-valued relations, school alternatives);
  bounded neighbourhood walk; export; consistency check; pruning of unused entities.
- 20 new graph routes; the three v0.2 `/graph/edges` routes still work on top of claims.
- Old free-text `graph_edges` rows are copied into claims at startup, once; the old rows stay.
- Web page: Graph tab rebuilt as an explorer (claim form driven by the ontology, conflicts,
  filterable claim list with review actions, neighbourhood drawing with provenance table).

### Found while testing
Short names with diacritics ('Sani' vs 'Śani') were not suggested as look-alikes because
n-gram similarity is weak on four-letter words. Added a Latin-only diacritic fold used purely
for suggestions; Indic vowel signs are left intact (tested).

### Verification
`.venv/Scripts/python -m pytest -q` → 405 passed, 0 failed, 0 skipped (18 new in `test_graph.py`).
Browser: two fictional sources giving different dasha-year lengths produced one potential
conflict naming both sources; a claim was marked reviewed; the neighbourhood drew 3 entities and
2 claims; deleting the sources removed the claims. Test records removed afterwards.

### Limits
- Claims are typed in by hand. Nothing reads a text and proposes claims.
- "Reviewed" means a person says the source states this. It is not validation of the statement.
- Potential-conflict detection only covers the two relations marked single-valued
  (`DEFINED_AS`, `RULES`); anything else needs a person to link claims as contradicting.
- No reviewer identity beyond the single owner; no timeline view in the explorer.

### Next
Phase 06 needs downloads (OCR engine, speech model, FFmpeg) that require the owner's approval.
Without them the next buildable work is Phase 09 (typed life events, goals, as-of persona
queries) and Phase 08's rule DSL engine (the engine itself needs no classical text; real rules do).

## 2026-12-08 — Session 8: Phase 04 retrieval — built and measured

### Implemented
- Schema v3: `embeddings` (one sparse vector per passage, tagged with its model).
- `services/embedding.py`: `Embedder` interface; `char-ngram-hash-v1` (hashed character 3–5-grams
  and whole words, 65,536 slots). Not a neural model; no download; works for any script.
- `services/retrieval.py`: keyword, vector and hybrid strategies behind one function with the
  same owner and latest-version filters; reciprocal-rank fusion; hybrid drops a passage matched
  only by exact words unless it holds more than half of the question's words; empty result when
  nothing is similar enough. Index status, startup gap repair, full rebuild.
- API: `GET /knowledge/search?strategy=`, `GET /knowledge/index`, `POST /knowledge/reindex`.
  Default strategy is now hybrid. Results carry `matched_by`, ranks and similarity.
- Evaluation: 17 documents written for this project (English, Hindi, Hinglish), 36 answerable
  questions in 8 types and 5 unanswerable ones; `scripts/eval_retrieval.py` writes
  `docs/research/retrieval_eval.md` and `.json`; a test fails if the report is stale or if
  quality drops below recorded floors.

### What the measurements changed
1. First run: exact-word search returned unrelated passages for 3 of 5 unanswerable questions
   (a shared "for" or "का" was enough). → added the keyword-only coverage rule to hybrid.
2. A test with a one-word misspelt query against a short passage returned nothing: cosine
   similarity shrinks when question and passage differ in length. → switched to weighted
   containment (share of the question's n-grams present in the passage) and enlarged the hash
   space from 4,096 to 65,536 slots.
3. Still nothing: n-grams absent from the whole corpus (the misspelt part) were weighted about
   six times more than present ones. → capped their weight at that of a once-seen n-gram.
   After this the weakest correct hit scored 0.31 and the strongest unrelated one 0.15;
   threshold set to 0.20.

### Results (top 5, 36 answerable + 5 unanswerable questions)
| Strategy | Recall@1 | Recall@5 | MRR | Unanswerable left empty |
|---|---|---|---|---|
| keyword | 0.778 | 0.833 | 0.801 | 2 of 5 |
| vector | 0.806 | 0.917 | 0.856 | 5 of 5 |
| hybrid | 0.806 | 0.917 | 0.861 | 5 of 5 |

Hybrid misses only the three cross-language questions. Vector alone is practically level with
hybrid on this set (one hundredth of MRR); hybrid is the default because exact matches on rare
words and numbers are expected to matter more in larger collections, which this set cannot show.

`.venv/Scripts/python -m pytest -q` → 387 passed, 0 failed, 0 skipped.
Browser: a misspelt query found the passage in hybrid mode and not in exact-word mode; an
unrelated query returned nothing; System tab shows the index as consistent. Test data removed.

### Honest limits
- The corpus and questions were written by the same author as the code, the set is small, and
  both thresholds were tuned on it. There is no held-out split.
- No meaning-based matching and no cross-language matching.
- Vector search is a linear scan in Python; fine for thousands of passages, not for millions.
- No reranker model; "reranking" here is rank fusion plus the coverage rule.
- One of my test expectations (a locator's character count) was wrong and was corrected.

### Next
Phase 05 knowledge graph: ontology, typed claims, review workflow, conflicts.

## 2026-12-08 — Session 7: Phase 03 Knowledge Studio closed

### Implemented
- Schema v2 (`migrations/0002_ingestion_jobs.sql`): `objects`, `ingestion_jobs`, `job_steps`,
  `sources.origin_url`, `source_versions.object_id`. The existing local database was upgraded
  automatically and a `.bak-v1` copy was made first.
- `services/ingestion.py`: every upload or URL is a job with stages
  validate → acquire → extract → chunk → index → publish, each recorded. Failures state whether
  they are retryable; attempts are capped at 3; cancel works on queued and running jobs; jobs
  interrupted by a restart are re-queued; `Idempotency-Key` returns the same job.
  A background worker thread runs queued jobs (off under `APP_ENV=test`).
- PDF and DOCX are parsed in a child process with a time limit (`services/extract_worker.py`).
- New formats: HTML (scripts/styles dropped), XML, YAML.
- Source versions: `POST /sources/{id}/versions`; search returns only the latest version;
  older versions keep their text.
- Original files are deleted when their job ends unless the uploader asks to keep them and
  states their right to; retained originals are downloadable and deleted with the source.
- `services/safe_fetch.py` + `POST /ingestion-jobs/url`: SSRF-safe page fetch, disabled unless
  `ENABLE_URL_INGESTION=true`.
- API: 37 routes under `/api/v1`. `POST /api/v1/sources` still answers synchronously with the
  same fields as before, plus `job_id` and `version_no`.
- Web page: job list with retry/cancel/delete, upload progress, "Naya version", versions view,
  original download, URL form that explains when it is switched off.

### Verification
`.venv/Scripts/python -m pytest -q` → 373 passed, 0 failed, 0 skipped (54 new in `test_ingestion.py`).
Browser, with the real background worker: upload with original retained (refused first without a
rights note), a broken PDF shown as a failed job with its reason, a second version added, search
returning only v2. Test records and files were removed afterwards; `data/private/objects/` is empty.

### Not verified
- URL ingestion was tested only against a simulated DNS/network. No real internet page was fetched,
  and the TLS connection code that pins the checked address has not been exercised.
- The parser child process has a time limit but no memory limit.
- No malware scanning.

### Behaviour changes
- A duplicate upload response now also carries `job_id`.
- Search results carry `version_no`.

### Next
Phase 04 retrieval: evaluation question set and measured metrics, then local embeddings.

## 2026-12-07 — Session 6: Phase 02 closed — independent reference checks

### Done
- `tests/fetch_panchang_reference.py` asks NASA JPL Horizons for the Sun's topocentric elevation
  and the Sun/Moon longitudes at the instants our engine computes (4 generic date/place cases);
  results stored in `tests/fixtures/panchang_reference.json`. Only generic dates and city
  coordinates were sent.
- `tests/test_reference_checks.py` (65 tests): sunrise/sunset, the four Panchang end times,
  Lahiri ayanamsha against its published definition and against the precession rate, and the
  Lagna against a textbook formula implemented separately in the test file.

### Changed because of the check
The first comparison showed the Sun's centre 0.88° below the horizon at our sunrise, not the
standard 0.833°: the ephemeris default assumed 0 °C air. Sunrise/sunset now use 1013.25 hPa and
15 °C explicitly, which moves the times by about 10 seconds and gives −0.822° to −0.832°.
The convention text in the Panchang output was updated.

### Found while writing the fetch script
Horizons returns rows sorted by time, not in the order requested; the first fixture paired
longitudes with the wrong instants. Fixed by mapping answers back by instant, then refetched.

### Results (tolerances were set before comparing)
| Check | Largest difference | Tolerance |
|---|---|---|
| Sun elevation at sunrise/sunset | −0.822°…−0.832° vs −0.833° | 0.02° |
| Tithi / Karana end | 1.15″ | 3″ |
| Nakshatra end | 1.52″ | 3″ |
| Yoga end | 1.72″ | 4″ |
| Lahiri ayanamsha at 1956-03-21 | 0.035″ | 1″ |
| Lagna, 36 cases | 1.29″ | 5″ |

`.venv/Scripts/python -m pytest -q` → 319 passed, 0 failed, 0 skipped.

### Worth knowing
The page shows the *mean* Lahiri ayanamsha (23°51′26″ on 2000-01-01). Indian almanacs print
the *true* value, which includes nutation (23°51′11″ that day). Both describe the same
sidereal positions; the engine removes nutation before subtracting the mean value.

### Not covered
Raman and KP ayanamsha values, Rahu/Ketu positions and Varga output still have no external reference.

### Next
Phase 03 Knowledge Studio: ingestion jobs, source re-versioning, URL ingestion with SSRF protection.

## 2026-12-07 — Session 5: transits, sign ingresses, Sade Sati and Dhaiya

### Implemented
- `astrology_engine/transits.py`: positions of the nine Grahas at any moment with whole-sign
  houses from the natal Moon and Lagna; sign-ingress search (daily sampling, bisection to under
  one second) that lists retrograde re-entries as separate events; Saturn's stay in each sign
  labelled Sade Sati (12th/1st/2nd from Moon) or Dhaiya (4th/8th); merged Sade Sati spans.
  Window edges are flagged so they are never mistaken for ingresses.
- `POST /api/v1/transits` (natal birth input, transit date, horizon 1–60 years).
- Web page: "Gochar (transits) aur Sade Sati" card on the Kundali tab.
- The labels are reported as definitions; the response and the page state that no effect is asserted.

### Verification
`.venv/Scripts/python -m pytest -q` → 254 passed, 0 failed, 0 skipped.
- Saturn: Makara 2020-01-24, Kumbha 2022-04-29, retrograde to Makara 2022-07-12, Kumbha
  2023-01-17, Meena 2025-03-29, Mesha 2027-06-03, back to Meena 2027-10-20, Mesha 2028-02-23 —
  all within 1.5 days of the engine's instants. Jupiter: Mesha 2023-04-22, Vrishabha 2024-05-01,
  Mithuna 2025-05-14 likewise. These reference dates are quoted from memory of published
  almanacs; no source file is stored in the repository.
- Mean node ingresses are all retrograde and spaced 18.6/12 years apart.
- One of my test expectations was wrong (I assumed one continuous Sade Sati span for a Kumbha
  Moon; Saturn's 2027 excursion into Mesha makes two) and was corrected; the engine was right.
- Browser: card calculated for a fictional birth, 10 Saturn periods and 42 ingresses over 12 years.

### Limits
A boundary crossed and re-crossed within one day would be missed; only the true node can do
this. Transit time is fixed at 12:00 UTC in the page (the API accepts any time and zone).

### Next
Ashtakavarga / Vimshopaka (source text needed), transit aspects, Phase 02 reference checks.

## 2026-12-07 — Session 4: Phase 07 — sixteen Vargas and Pratyantardasha

### Implemented
- `astrology_engine/vargas.py`: all 16 Parashari divisional charts, one explicit rule each
  (no generic harmonic formula). `build_kundali` now returns `vargas` (D1…D60: lagna,
  placements, houses) and the rule text for each. `navamsa_rashi_index` delegates to the same code.
- `astrology_engine/dasha.py`: third level (Pratyantardasha); the last sub-period of every
  period now ends exactly at its parent's end.
- Web page: Varga explorer (chart for any Varga + matrix of Lagna and nine Grahas across all
  16), nested Pratyantardasha tables.

### Found and fixed while testing
- Part boundaries such as 30/7° cannot be represented exactly in binary; a longitude exactly on
  such a boundary fell into the previous part. A tolerance of 1e-9 of a part (≤ 3e-8°) was added
  and documented.
- Two of my own test expectations were wrong and were corrected after re-deriving by hand:
  the D60 fixture for Vrishabha 15°15′ (Vrishchika, not Kumbha), and the assumption that D40
  and D45 give every sign equal arc (they do not; the exact expected distribution is now tested).

### Verification
`.venv/Scripts/python -m pytest -q` → 236 passed, 0 failed, 0 skipped.
Varga tests: hand-worked fixtures at exact boundaries for every Varga; D9/D16/D20/D27 equal a
plain continuous count around the zodiac; D40/D45 arc distribution derived by hand; every part
boundary stable. Browser: Varga explorer switches charts, matrix shows 16 rows, 81 Pratyantardasha
tables render for a fictional birth.

### Not verified
No Varga output has been compared with Jagannatha Hora, PyJHora or any other program. The rules
are the standard Parashari ones as I know them from Brihat Parashara Hora Shastra's Shodashavarga
chapter; no edition of the text is in the knowledge base to cite a page from.

### Next
Ashtakavarga, Vimshopaka Bala, transits; independent reference checks from Phase 02.

## 2026-12-07 — Session 3: project root corrected; Phase 02 Panchang

### Project root
Sessions 1–2 were done in `C:/Users/hp/TRIKAL_AI`. The owner confirmed the project root is
`C:/Users/hp/Downloads/TRIKAL_AI_INFINITY_Claude_Ready/TRIKAL_AI_INFINITY`. All Session 2 work was copied here (without `.venv`, `.git`, database or caches).
Overwritten in this folder: `README.md`, `requirements.txt`, `.gitignore` (the originals remain
in `docs/legacy_v0.1_package/` and in the downloaded zip). Left untouched: `app.py`, `engine.py`,
`static/`, `tests/test_core.py`, `START_HERE.txt`, `docs/CLAUDE_v0.1_original.md`. A new `.venv`
was created here. This folder is not a git repository. The old folder was not modified or deleted.

### Implemented
- `astrology_engine/panchang.py`: Tithi, Vara, Nakshatra, Yoga, Karana, each with its end time
  found by bisection to about one second; sunrise and sunset; Vara by sunrise-to-sunrise day;
  explicit result when the Sun does not rise.
- `POST /api/v1/panchang`; Panchang card on the Kundali page.

### Verification
`.venv/Scripts/python -m pytest -q` → 118 passed, 0 failed, 0 skipped (102 from Session 2,
5 original package tests, 11 Panchang).
- Tithi and Karana equal the values derived from JPL Horizons Sun/Moon longitudes at the fixture dates.
- New moon 2024-04-08: computed 18:20:55 UTC (published 18:21). Full moon 2000-01-21: computed 04:40:26 UTC (published 04:41).
- 2000-01-01 Delhi: Vara Saturday after sunrise, Friday before; sunrise 07:13:30 IST (sanity reference about 07:14).
- Browser: Panchang card renders for a fictional birth on http://localhost:8765 served from this folder.

### Not verified
Nakshatra and Yoga end times and sunrise have no independent reference comparison yet.
Almanacs use different sunrise definitions, so sunrise can differ from them by a few minutes.

### Next
Independent reference checks for Lagna, ayanamsha, sunrise, Nakshatra/Yoga end times; then remaining Vargas.

## 2026-12-07 — Session 2: Phase 00 audit and Phase 01 engineering foundation

### Environment found
Windows 11 Pro, Python 3.14.6 (venv at `.venv`), SQLite 3.50.4 with FTS5 and
JSON functions, Node 24.18 (unused), git 2.55. Docker is not installed. No
database server, no AI provider credentials, no scheduler. The repository had
`git init` but no commits.

### Audit: two v0.1 foundations existed
| | Repository (`C:\Users\hp\TRIKAL_AI`) | Package (`Downloads\TRIKAL_AI_INFINITY_Claude_Ready`) |
|---|---|---|
| Baseline tests | 56 passed | 5 passed (run on an untouched copy) |
| Chart engine | modular; 3 ayanamshas; mean/true node; antardashas; sensitivity; JPL check | single file; Lahiri + mean node only; mahadasha only; no benchmark |
| DST handling | **silently took the first occurrence; did not detect nonexistent times** | detected both |
| Persistence | none | SQLite: personas, sources/FTS, edges, forecasts, outcomes |
| Access control | none | none |
| Other findings | — | DELETE returned success for records that did not exist; no owner scoping; nakshatra index computed by division (boundary rounding risk); parser errors returned raw exception text |

The package README's description of itself matched its code. `MASTER_SPEC.md`
and `CLAUDE.md` existed only in the package and were copied into the repository.

### Decisions
Recorded as ADR 0001–0004: merge into the repository and keep its engine;
SQLite with numbered SQL migrations; single-owner access model; immutability
by trigger with forecast revisions as linked rows.

### Implemented
- `core/`: settings validated at startup, migration runner with backup, access check, structured errors.
- `migrations/0001_initial.sql`: 12 tables plus an FTS5 index, owner scoping, immutability triggers, FTS5 index.
- `services/`: charts (saved runs + hash), persona, knowledge, graph, forecasting, evaluation, legacy import.
- `/api/v1` with 25 routes; v0.1 routes `/api/kundali`, `/api/cities`, `/api/status` kept.
- Time conversion now rejects nonexistent local times and requires `fold` for repeated ones.
- Web page: tabs for Kundali, Personas, Knowledge Studio, Graph, Forecast Registry, System.
- `scripts/import_v01_db.py` for the package's database.
- Dependencies added: `python-multipart`, `pypdf`, `python-docx` (all already named in the package's requirements).

### Behaviour changes to existing functionality
- `/api/kundali` now returns 422 for a repeated local time without `fold`
  (previously it picked the first occurrence without saying so) and for a
  nonexistent one, and rejects unknown JSON fields. Results for ordinary
  times are unchanged; all 56 earlier tests pass unmodified.
- The response `input` block gained a `fold` field.

### Tests
`.venv\Scripts\python -m pytest -q` → 102 passed, 0 failed, 0 skipped, 1
deprecation warning from Starlette's test client (about `httpx`). 46 tests
are new. One of them builds a database by running the real v0.1 package code
and imports it.

Manual browser run on http://localhost:8765 with fictional data: created a
persona (consent refusal shown first), saved a chart to it, uploaded a text
note, searched it, added a graph edge, registered a forecast, was refused an
early negative outcome, recorded a positive one, saw Brier 0.09 vs baseline
0.25, checked the System tab. The fictional records were deleted afterwards;
the local database is empty.

### Not done / limits
- No automated browser tests; UI checked by hand at one desktop width only.
- Lagna and ayanamsha still lack an independent reference comparison.
- Encrypted-PDF refusal is implemented but has no test.
- Nothing was committed to git.

### Next
Phase 02 Panchang basics, then the independent Lagna/ayanamsha check (see `ROADMAP.md`).

## 2026-12-07 — Session 1: prototype v0.1
Astronomy engine with JPL Horizons verification, D1/D9, Vimshottari, FastAPI
endpoint and Kundali web page. 56 tests.
