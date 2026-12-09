# Book Hunter

Book Hunter searches public book catalogues, shows what each record says about rights, downloads
only the files whose rights are explicit, and adds them to the library that "Ask your books" uses.
It is in the **Knowledge Studio** tab. It is off until you switch it on in **Setup** ("Book Hunter
on") or set `BOOK_HUNTER_ENABLED=true`.

Searching and downloading never call an AI model and cost nothing from the AI budget. Questions
about a book in the library go through the normal "Ask your books" path (AI policy, budget, citations).

## What each catalogue does

| Catalogue | Search | Files | Notes |
|---|---|---|---|
| Internet Archive | live (`advancedsearch.php`) | downloaded by the app, see rules | Each candidate's own record (`/metadata/{id}`) is read before anything is eligible. At most 30 records are checked per search. |
| Open Library | live (`search.json`) | never | Catalogue and availability only. A public scan it points to is checked on Internet Archive. |
| Google Books | live (`volumes`) | downloaded only for volumes Google marks `publicDomain` with a download link | Needs an API key in practice: without one Google's shared quota answers "429". Add the key in Setup. Google's file links often show a captcha page; that download then fails with a clear message. |
| DOAB | **local**: DOAB's public list is kept on this machine | **added by you** | See "DOAB" below. |
| Project Gutenberg, Standard Ebooks, OAPEN, Wikisource, HathiTrust, DLI, OpenStax, NAP, MIT Press, Open Textbook Library, Library of Congress, Europeana, BHL, IntechOpen, WorldCat | no | no | Links only ("Other catalogues"); the browser opens them. |

Verified live on 2026-12-10: Internet Archive search, record checks and a real download; Open Library
search; the DOAB list download (36,072 books) and searches in it. Google Books answered 429 without an
API key, on the development computer and on the server; its adapter is covered by tests only.

## DOAB

DOAB (Directory of Open Access Books) does not let programs search it: its REST search answers 403
"address not allowed", and its website search is closed to robots. It does publish its whole list
as a CC0 metadata file (`https://memo.doabooks.org/file/oapen/DOAB.csv`, about 80 MB).

- **The list.** Press "Get or update the DOAB list" in the Book Hunter card (box "DOAB list"). The
  file is downloaded, turned into a search index (`<data folder>/catalogues/doab.sqlite3`, about
  76 MB) and the raw file is deleted. The old index stays in use until the new one is complete. The
  list is not updated automatically; the box shows its date. It is not part of backups.
- **Search.** DOAB results come from that index, in milliseconds, with no request to DOAB. Chapters
  are left out; books only. Without the list, DOAB shows "failed: list not downloaded" and the other
  catalogues carry on.
- **Files.** OAPEN and publisher sites put files behind a "not a bot" check. The app does not work
  around it and never fetches DOAB files. When a book's licence is accepted, the result says
  "Licence accepted — add the file yourself": open the file link in your browser, save the file, then
  choose it with "Add the saved file" in the same row. The file gets the same checks as a fetched
  one, and the licence, source page and checksum are recorded with it.
- About 42% of DOAB's books have a direct PDF or EPUB on OAPEN; for the rest the link opens the
  publisher's page.

## The states

- **eligible**: explicit rights evidence and a direct file the app may fetch (Internet Archive, Google Books).
- **licence accepted, file from you** (`manual_file`): rights are fine, the site refuses programs (DOAB).
- **review_required**: rights missing, unclear, or of a kind that needs a Setup switch.
- **not_available**: a catalogue entry or preview with no file.
- **restricted**: borrow-only, sold, or stated to be in copyright. Never downloaded.

## Rights rules (`services/book_hunter/rights.py`)

Accepted evidence: a public-domain statement or mark, CC0, a Creative Commons BY or BY-SA licence
(name or URL), an Open Government Licence.

Two Setup switches, both off by default:
- **CC non-commercial (NC)**: accept NC licences. Only if your use is not commercial.
- **CC no-derivatives (ND)**: accept ND licences. Only for your own study; do not give anyone a
  changed version of the book.

A CC BY-NC-ND book needs both. That licence is the most common one in DOAB (about a third of it).

Never enough on their own: "free", "free ebook", "preview", "full view", "borrow", "open access",
"no known copyright". A restrictive statement ("all rights reserved", "in copyright") overrides any
open-sounding one.

**Internet Archive:**
- Licence fields there are typed by whoever uploaded the item. So an item also needs a stated
  publication year of 1929 or earlier before it is eligible.
- Lending-library items (`access-restricted-item`, `inlibrary`, `printdisabled`) are restricted.
- Encrypted, private and lending files are never picked. A PDF with a text layer is preferred.

Public domain differs by country. The year rule follows US practice; consider the law where you
live. The licence, its evidence and the source page are stored with every book that is added.

## How a file reaches the library

Fetched by the app (Internet Archive, Google Books):
1. Rights and the file address are checked again just before fetching (for Internet Archive the
   record is read again).
2. `safe_fetch.fetch_file`: https only, port 443, the provider's own hosts only (`archive.org`;
   `books.google.com`, `books.googleusercontent.com`), every redirect re-checked, only public IP
   addresses, robots.txt respected, size limit, no cookies or credentials. A 401/403 or a bot check
   is reported, never worked around.

Supplied by you (DOAB): the licence is checked again against the Setup switches when the file arrives.

Then, for both:
3. File checks: `%PDF-` signature, or EPUB structure (mimetype, `container.xml`, no unsafe paths,
   entry and expansion limits, compression-ratio limit), or plain UTF-8 text.
4. The bytes go to the existing ingestion job (`services.ingestion`), which stores the original,
   parses it in the isolated parser, runs OCR on scanned pages, chunks and indexes it.
5. The record is "succeeded" only when ingestion produced a source. Author, year, language and the
   rights note are saved on that source.

If you later delete the book from the library, its Book Hunter record shows "was removed" and the
book can be added again.

One download runs at a time. Limits: file size is the smaller of `BOOK_HUNTER_MAX_FILE_BYTES` and
the upload limit in Setup; free disk space is checked first; at most 100 downloads waiting; at most
3 searches running.

## Progress and restarts

- Search progress counts finished catalogue queries (first 60%) and finished record checks (the rest).
- Download progress uses the bytes received against the size the server stated; with no size it
  shows megabytes received and the stage. The DOAB list download shows megabytes, then rows read.
- After a server restart: a running search is marked failed ("search again"); a running download
  goes back to the queue (three attempts at most); a file you attached is finished by the normal
  ingestion worker; a list download is marked failed and the previous list stays.
- The deployment is a single server process. Several replicas are not supported.

## API (all under the existing token guard)

| Method | Route |
|---|---|
| GET | `/api/v1/book-hunter/status` |
| GET | `/api/v1/book-hunter/catalogues` |
| POST | `/api/v1/book-hunter/catalogues/doab/refresh`, `/api/v1/book-hunter/catalogues/doab/refresh/cancel` |
| POST, GET | `/api/v1/book-hunter/searches` |
| GET, DELETE | `/api/v1/book-hunter/searches/{id}` |
| POST | `/api/v1/book-hunter/searches/{id}/cancel` |
| GET | `/api/v1/book-hunter/searches/{id}/results` (`text`, `eligibility` incl. `manual`, `provider`, `language`, `format`, `year_from`, `year_to`, `downloaded`, `sort`, `page`, `page_size`) |
| POST | `/api/v1/book-hunter/results/{id}/download` |
| POST | `/api/v1/book-hunter/results/{id}/attach` (multipart `file`) |
| POST | `/api/v1/book-hunter/searches/{id}/download-all` |
| GET | `/api/v1/book-hunter/downloads`, `/api/v1/book-hunter/downloads/{id}` |
| POST | `/api/v1/book-hunter/downloads/{id}/cancel`, `/api/v1/book-hunter/downloads/{id}/retry` |

"Download all eligible" queues every eligible result stored for the search, not only the rows on
screen. Repeating it queues nothing twice. A book is added once per owner.
"Download selected" queues the eligible rows you ticked (it calls the single-result route for each).
Neither touches "file from you" results.

Deleting a search removes its results and download records. Books already added stay in the
library; delete them there.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `BOOK_HUNTER_ENABLED` | `false` | Also a Setup switch. |
| `BOOK_HUNTER_ALLOW_NONCOMMERCIAL` | `false` | Also a Setup switch. |
| `BOOK_HUNTER_ALLOW_NO_DERIVATIVES` | `false` | Also a Setup switch. |
| `BOOK_HUNTER_MAX_RESULTS_PER_PROVIDER` | `20` | 1 to 40. |
| `BOOK_HUNTER_MAX_FILE_BYTES` | `200000000` | Upper limit for one book file. |
| `BOOK_HUNTER_CATALOGUE_MAX_BYTES` | `400000000` | Upper limit for the DOAB list file. |
| `BOOK_HUNTER_PROVIDER_TIMEOUT_SECONDS` | `20` | Per catalogue request. |
| `TRIKAL_CONTACT_EMAIL` | empty | Added to the User-Agent sent to catalogues, if set. |
| `GOOGLE_BOOKS_API_KEY` | empty | Or add the key in Setup (stored like the AI keys, sent in a header). |

Book files and the DOAB index are stored under the database folder (`objects/`, `catalogues/`),
which on Railway is the `/data` volume.

## EPUB

`.epub` is an accepted upload format too. The parser reads the reading order from the package
file, only XHTML/HTML parts, drops scripts and styles, and labels passages `part N: chapter title`.

## Not built

- Project Gutenberg and Standard Ebooks adapters (links only).
- Automatic updates of the DOAB list; DOAB chapters.
- Choosing among several files of one record.
- A summary of a candidate book by AI before download.
- A bulk list (many titles pasted at once, as in the Windows Book Hunter tool) and CSV export of results.
