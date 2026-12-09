"""Book Hunter: search public book catalogues, decide download rights conservatively, and add
rights-eligible files to the owner's library through the existing ingestion pipeline.

No part of this package calls an AI model. Catalogue text, file names and file contents are
untrusted data. See docs/BOOK_HUNTER.md for the provider list and the rights rules."""
