# Book Hunter

Book Hunter searches public book catalogues, shows what each record says about rights, downloads
only the files whose rights are explicit, and adds them to the library that "Ask your books" uses.
It is in the **Knowledge Studio** tab. It is off until you switch it on in **Setup** ("Book Hunter
on") or set `BOOK_HUNTER_ENABLED=true`.

Searching and downloading never call an AI model and cost nothing from the AI budget. Questions
about a downloaded book go through the normal "Ask your books" path (AI policy, budget, citations).

## What each catalogue does

| Catalogue | Search | Download | Notes |
|---|---|---|---|
| Internet Archive | yes (`advancedsearch.php`) | yes, see rules | Each candidate's own record (`/metadata/{id}`) is read before anything is eligible. At most 30 records are checked per search. |
| Open Library | yes (`search.json`) | never | Catalogue and availability only. A public scan it points to is checked on Internet Archive. |
| Google Books | yes (`volumes`) | only volumes Google marks `publicDomain` with a download link | Needs an API key in practice: without one Google's shared quota answers "429". Add the key in Setup. Google's file links often show a captcha page; that download then fails with a clear message. |
| DOAB / OAPEN | adapter built, **not usable at present** | — | DOAB's REST search answered "403: address not allowed" to both the development computer and the Railway server (2026-12-10); it serves approved addresses only. Its website search is closed to robots, and it has no newer public API. What DOAB does publish openly is OAI-PMH harvesting and CC0 metadata files; a local search over those files is the way forward (not built). Until then this catalogue shows "failed" in the status line and the others carry on. |
| Project Gutenberg, Standard Ebooks, OAPEN, Wikisource, HathiTrust, DLI, OpenStax, NAP, MIT Press | no | no | Links only ("Other catalogues"); the browser opens them. |

Verified live on 2026-12-10, on the development computer and on the deployed server: Internet Archive
search, record checks and (locally) a real download; Open Library search. Google Books answered 429
without an API key in both places. DOAB answered 403 in both places. Those two adapters are covered by
tests against recorded response shapes only.

## The four states

- **eligible**: explicit rights evidence and a direct PDF, EPUB or text file on the catalogue's own host.
- **review_required**: rights missing, unclear or of a kind you must judge (for example a
  no-derivatives licence, or a non-commercial one while that switch is off). Open the source page.
- **not_available**: a catalogue entry or preview with no file.
- **restricted**: borrow-only, sold, or stated to be in copyright. Never downloaded.

## Rights rules (`services/book_hunter/rights.py`)

Eligible evidence: a public-domain statement or mark, CC0, a Creative Commons BY or BY-SA licence
(name or URL), an Open Government Licence. CC non-commercial licences are eligible only with the
Setup switch "CC non-commercial" on. CC no-derivatives licences always need review.

Never enough on their own: "free", "free ebook", "preview", "full view", "borrow", "open access",
"no known copyright". A restrictive statement ("all rights reserved", "in copyright") overrides any
open-sounding one.

**Internet Archive:**
- Licence fields there are typed by whoever uploaded the item. So an item also needs a stated
  publication year of 1929 or earlier before it is eligible.
- Lending-library items (`access-restricted-item`, `inlibrary`, `printdisabled`) are restricted.
- Encrypted, private and lending files are never picked. A PDF with a text layer is preferred.

Public domain differs by country. The year rule follows US practice; consider the law where you
live. The licence, its evidence and the source page are stored with every downloaded book.

## Download path

1. Rights and the file address are checked again just before fetching (for Internet Archive the
   record is read again).
2. `safe_fetch.fetch_file`: https only, port 443, the provider's own hosts only
   (`archive.org`; `books.google.com`, `books.googleusercontent.com`; `directory.doabooks.org`,
   `library.oapen.org`), every redirect re-checked, only public IP addresses, robots.txt respected,
   size limit, no cookies or credentials. A 401/403 is reported, never worked around.
3. File checks: declared type, `%PDF-` signature, or EPUB structure (mimetype, `container.xml`,
   no unsafe paths, entry and expansion limits, compression-ratio limit).
4. The bytes go to the existing ingestion job (`services.ingestion`), which stores the original,
   parses it in the isolated parser, runs OCR on scanned pages, chunks and indexes it.
5. The download is "succeeded" only when ingestion produced a source. Author, year, language and
   the rights note are saved on that source.

One download runs at a time. Limits: file size is the smaller of `BOOK_HUNTER_MAX_FILE_BYTES` and
the upload limit in Setup; free disk space is checked first; at most 100 downloads waiting; at most
3 searches running.

## Progress and restarts

- Search progress counts finished catalogue queries (first 60%) and finished record checks (the rest).
- Download progress uses the bytes received against the size the server stated; with no size it
  shows megabytes received and the stage.
- After a server restart, a running search is marked failed ("search again"); a running download
  goes back to the queue (three attempts at most).
- The deployment is a single server process. Several replicas are not supported.

## API (all under the existing token guard)

| Method | Route |
|---|---|
| GET | `/api/v1/book-hunter/status` |
| POST, GET | `/api/v1/book-hunter/searches` |
| GET, DELETE | `/api/v1/book-hunter/searches/{id}` |
| POST | `/api/v1/book-hunter/searches/{id}/cancel` |
| GET | `/api/v1/book-hunter/searches/{id}/results` (`text`, `eligibility`, `provider`, `language`, `format`, `year_from`, `year_to`, `downloaded`, `sort`, `page`, `page_size`) |
| POST | `/api/v1/book-hunter/results/{id}/download` |
| POST | `/api/v1/book-hunter/searches/{id}/download-all` |
| GET | `/api/v1/book-hunter/downloads`, `/api/v1/book-hunter/downloads/{id}` |
| POST | `/api/v1/book-hunter/downloads/{id}/cancel`, `/api/v1/book-hunter/downloads/{id}/retry` |

"Download all eligible" queues every eligible result stored for the search, not only the rows on
screen. Repeating it queues nothing twice. A book is downloaded once per owner.
"Download selected" queues the eligible rows you ticked (it calls the single-result route for each).

Deleting a search removes its results and download records. Books already added stay in the
library; delete them there.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `BOOK_HUNTER_ENABLED` | `false` | Also a Setup switch. |
| `BOOK_HUNTER_ALLOW_NONCOMMERCIAL` | `false` | Also a Setup switch. |
| `BOOK_HUNTER_MAX_RESULTS_PER_PROVIDER` | `20` | 1 to 40. |
| `BOOK_HUNTER_MAX_FILE_BYTES` | `200000000` | Upper limit for one file. |
| `BOOK_HUNTER_PROVIDER_TIMEOUT_SECONDS` | `20` | Per catalogue request. |
| `TRIKAL_CONTACT_EMAIL` | empty | Added to the User-Agent sent to catalogues, if set. |
| `GOOGLE_BOOKS_API_KEY` | empty | Or add the key in Setup (stored like the AI keys, sent in a header). |

Files are stored under the database folder (`objects/`), which on Railway is the `/data` volume.

## EPUB

`.epub` is now an accepted upload format too. The parser reads the reading order from the package
file, only XHTML/HTML parts, drops scripts and styles, and labels passages `part N: chapter title`.

## Not built

- Project Gutenberg and Standard Ebooks adapters (links only).
- Choosing among several files of one record.
- A summary of a candidate book by AI before download.
- A bulk list (many titles pasted at once, as in the Windows Book Hunter tool) and CSV export of results.
