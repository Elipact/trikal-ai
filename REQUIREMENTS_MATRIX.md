# TRIKAL AI — Requirements traceability matrix

Source of requirements: `MASTER_SPEC.md` (v4.0). One row per requirement
group. **State** is one of `verified` (implemented and covered by a passing
automated test), `implemented` (works, not yet covered well enough to call
verified), `partial`, `planned`, `blocked`. "Verified" means the software
does what the row says; it never means a prediction method is valid.

Test command: `.venv\Scripts\python -m pytest -q` — last result is in `SYSTEM_STATE.json`.

## Foundation and platform

| ID | Spec | Requirement | State | Implementation | Tests |
|---|---|---|---|---|---|
| F-01 | §0, §36 | Audit existing repo, baseline tests, state files | verified | `DEVELOPMENT_LOG.md`, `SYSTEM_STATE.json` | baseline runs recorded in log |
| F-02 | §4 | Repository structure and delivery documents | implemented | root docs, `docs/adr/` | — |
| F-03 | §30 | Config from environment, validated, fail closed in production | verified | `core/config.py`, `.env.example` | `test_foundation::test_production_requires_token` |
| F-04 | §25 | Versioned migrations, no silent reset, backup before upgrade | verified | `core/db.py`, `migrations/0001_initial.sql` | `test_foundation::test_migrate_*`, `test_pending_migration_*`, `test_failed_migration_*` |
| F-05 | §25 | UUIDs, UTC timestamps, owner scope, foreign keys, constraints | verified | `migrations/0001_initial.sql` | `test_persona::test_other_owner_*`, `test_knowledge::test_search_is_scoped_to_owner` |
| F-06 | §25 | Version immutability enforced server-side | verified | UPDATE-blocking triggers | `test_foundation::test_immutable_tables_reject_update`, `test_forecast::test_rows_are_immutable_at_database_level` |
| F-07 | §25 | Preserve v0.1 data through explicit mapping | verified | `services/legacy_import.py`, `scripts/import_v01_db.py` | `test_legacy_import` (4 tests, one builds a DB with the real v0.1 code) |
| F-08 | §26 | `/api/v1`, typed schemas, OpenAPI at `/docs` | verified | `apps/api/v1.py`, `schemas.py` | all API tests |
| F-09 | §26 | Structured errors with request ID | verified | `core/errors.py`, handlers in `main.py` | `test_foundation::test_structured_error_contract` |
| F-10 | §26 | Idempotency keys and job polling for ingestion | verified | `Idempotency-Key` header, `GET /ingestion-jobs/{id}` | `test_idempotency_key_returns_the_same_job` |
| F-10b | §26 | Cursor pagination, SSE | planned | — | — |
| F-11 | §29 | Access control on every API route | verified (single owner) | `core/security.py`, guard middleware | `test_foundation::test_token_mode_*`, `test_no_token_mode_*`, `test_unexpected_host_*` |
| F-12 | §29 | User accounts, sessions, password hashing, CSRF | planned | — | — |
| F-12b | §29 | General request rate limit per client address | verified | `core/security.py` (`RequestRateLimiter`) | `test_operations::test_rate_limiter_window_arithmetic`, `test_general_rate_limit_answers_429_with_retry_after` |
| F-12b | §29 | Throttling of repeated wrong tokens | verified | `core/security.FailedAuthLimiter` | `test_limiter_window_logic`, `test_repeated_wrong_tokens_are_throttled_per_address` |
| F-13 | §29, §30 | Backup, verification and restore with rehearsal; old-schema backups upgraded; existing data never deleted by restore | verified | `services/backup.py`, `scripts/backup.py`, `scripts/restore.py` | `test_operations` (5 backup tests) |
| F-13b | §29 | Encryption at rest and of backups | planned | — | — |
| F-14 | §25, §29 | Audit events without private content | verified | `db.audit` | `test_persona::test_delete_removes_every_linked_row` |
| F-15 | §30 | Locked dependencies; health and readiness checks; request IDs in logs with private text kept out; dependency scan; SBOM | verified | `requirements.lock.txt`, `GET /ready`, access log, `docs/security/` | `test_ready_*`, `test_access_log_*`; audit run 2026-12-08 |
| F-15b | §30 | Dockerfile, Compose, CI pipeline | written, never run (no Docker, no hosted repository) | `deploy/`, `.github/workflows/ci.yml` | — |
| F-15c | §30 | Monitoring, alerts, SLOs, load test, worker resource caps | planned | — | — |
| F-16 | §29 | Licence inventory and Swiss Ephemeris gate | implemented | `LICENSES.md` | — |

## Astronomy and Jyotish calculation

| ID | Spec | Requirement | State | Implementation | Tests |
|---|---|---|---|---|---|
| A-01 | §12 | Local time + IANA zone → UTC → JD, historical offsets | verified | `astronomy_engine/time_conversion.py` | `test_astronomy::test_ist_*`, `test_historical_*`, `test_julian_day_j2000` |
| A-02 | §12 | Detect nonexistent / ambiguous local time; require confirmation | verified | `local_to_utc(fold=)` | `test_time_dst` (5 tests) |
| A-03 | §12 | Planet longitudes checked against an independent source | verified for Sun, Moon, Mars, Mercury, Jupiter, Venus, Saturn | `ephemeris.py` | `test_astronomy::test_tropical_longitude_matches_horizons` (28 points, 2″ tolerance) |
| A-04 | §12 | Lagna and Lahiri ayanamsha checked independently | verified — Lagna within 1.3″ of an independent textbook formula (36 cases); Lahiri within 0.04″ of its published definition. Raman/KP ayanamsha values not checked | `sidereal_ascendant`, `ayanamsha_value` | `test_reference_checks::test_lagna_*`, `test_lahiri_ayanamsha_*` |
| A-05 | §12 | Lahiri/Raman/KP ayanamsha, mean/true node, Rahu–Ketu opposition | verified | `ephemeris.py` | `test_ketu_opposite_rahu`, `test_sidereal_equals_tropical_minus_ayanamsha` |
| A-06 | §12 | Sign, nakshatra, pada with exact boundaries | verified | `astrology_engine/kundali.py` | `test_kundali::test_nakshatra`, `test_navamsa` |
| A-07 | §12 | D1 and D9 | verified (rule tests) | `kundali.py` | `test_kundali::test_build_kundali_structure`, `test_navamsa` |
| A-08 | §12 | D2, D3, D4, D7, D10, D12, D16, D20, D24, D27, D30, D40, D45, D60 — each with its own rule | verified against hand-worked rule fixtures and arithmetic cross-checks; not yet compared with reference software | `astrology_engine/vargas.py` | `test_vargas` (117 cases) |
| A-08b | §12 | Varga variants of other schools; Varga comparison with Jagannatha Hora/PyJHora | planned | — | — |
| A-09 | §12 | Whole-sign houses | verified | `kundali.py` | `test_build_kundali_structure` |
| A-10 | §12 | Bhava Chalit, tropical mode, outer planets | planned | — | — |
| A-11 | §12 | Sign-level dignity | verified | `sign_dignity` | `test_kundali::test_dignity` |
| A-12 | §12 | Parashari full sign aspects (7th for all; Mangala 4/8, Guru 5/9, Shani 3/10) as a D1 table | verified against a hand derivation | `astrology_engine/constants.py` (`GRAHA_DRISHTI`), `kundali.py` | `test_kundali::test_graha_drishti_table_matches_hand_derivation`, `test_graha_drishti_seventh_is_always_the_opposite_sign` |
| A-12b | §12 | Partial aspects, Rahu/Ketu aspects, degree-level dignity tables, combustion | planned — values differ between sources; needs a cited source | — | — |
| A-13 | §12 | Panchang: tithi, vara, nakshatra, yoga, karana with end times; sunrise/sunset; polar case explicit | verified — all four end times and sunrise/sunset checked against NASA JPL Horizons at 4 date/place cases | `astrology_engine/panchang.py`, `POST /api/v1/panchang` | `test_panchang` (11 tests), `test_reference_checks` (25 JPL cases) |
| A-13b | §12 | Moonrise/moonset, Hora, Muhurta filtering, date/location comparison | planned | — | — |
| A-14 | §12 | Strengths: Shadbala, Bhava Bala, Vimshopaka, Ashtakavarga | planned | — | — |
| A-15 | §12 | North Indian, South Indian, East Indian and circular charts that match the calculated placements; tested at all twelve Lagnas and with many Grahas in one cell | verified | `services/chart_svg.py`, `POST /charts/render` | `test_chart_svg` (12 tests) |
| A-16 | §12 | Varga explorer and Varga matrix | implemented | `apps/web/index.html` | browser check 2026-12-07 |
| A-17 | §12 | Place lookup with candidates; latitude/date limits rejected explicitly | partial — 15 fixed cities, limits enforced | `main.py` | `test_kundali::test_api_kundali_and_validation` |
| A-18 | §12, §25 | Persisted chart runs with settings and calculation hash | verified | `services/charts.py` | `test_persona::test_saved_chart_is_linked_reproducible_and_exported` |
| D-01 | §13 | Vimshottari Mahadasha + Antardasha + Pratyantardasha, 365.25-day year, exact nesting | verified | `astrology_engine/dasha.py` | `test_kundali::test_vimshottari_*`, `test_antardashas_fill_mahadasha`, `test_pratyantardashas_nest_exactly_and_follow_proportions` |
| D-02 | §13 | Sookshma/Prana; Yogini, Ashtottari, Chara | planned | — | — |
| D-03 | §13 | Transit positions, houses from natal Moon/Lagna, sign-ingress root finding incl. retrograde passes, Sade Sati, Dhaiya, selectable horizon | verified (Saturn/Jupiter ingresses within 1.5 days of published almanac dates) | `astrology_engine/transits.py`, `POST /api/v1/transits` | `test_transits` (18 tests) |
| D-03b | §13 | Transit-to-natal full sign aspects; the running Dasha (five levels) shown with the transit moment | verified against a hand derivation | `astrology_engine/aspects.py`, `dasha.running`, `services/charts.py` | `test_transits::test_transit_drishti_matches_hand_derivation`, `test_running_dasha_*` (4) |
| A-13b | §12 | Moonrise and moonset in the Panchang | verified by an independent altitude calculation, the lunar-day interval and the phase relation; not compared with a printed almanac | `ephemeris.next_moon_event`, `panchang.py` | `test_batch_calculations::test_moon_is_on_the_horizon_at_the_reported_times`, `test_successive_moonrises_*`, `test_moonrise_follows_the_lunar_phase`, `test_panchang_reports_moon_events` |
| AI-01 | §16 | AI gateway: prepared text immutable and hashed; masking; manual transport; no provider shipped | verified | `services/ai_gateway.py`, `migrations/0013_ai_gateway.sql` | `test_ai_gateway::test_nothing_automatic_is_configured`, `test_prepared_text_is_masked_stored_and_cannot_be_changed`, `test_redaction_rules` |
| AI-02 | §16 | Automated sending gated by policy, purpose and monthly budget; cost ledger; failures recorded | verified with a fake provider defined in the test file | `ai_gateway.send` | `test_automated_sending_needs_policy_purpose_and_budget`, `test_provider_failure_is_recorded_and_costs_nothing` |
| AI-03 | §16 | Model replies are untrusted: verbatim-quote and ontology checks; accepted proposals are candidate claims only | verified | `ai_gateway.proposals`, `accept` | `test_reply_is_checked_against_the_passage`, `test_accepting_a_proposal_makes_a_candidate_claim_only` |
| AI-04 | §16 | Claude adapter: request settings, cost from every attempt, refusal and cut-off handling, budget upper bound without a network call | verified with a fake client (no request has reached Anthropic) | `services/ai_providers.py` | `test_ai_claude.py` (5 provider tests) |
| AI-05 | §16 | Chart-explanation purpose: calculated facts only, no birth details; purpose must be allowed | verified | `ai_gateway.prepare_chart`, `migrations/0014_ai_chart_purpose.sql` | `test_chart_text_carries_no_birth_details`, `test_chart_explanation_by_hand_and_by_claude`, `test_migration_keeps_existing_requests` |
| AI-07 | §16, §27 | Setup tab: live checklist, key entry (memory or DPAPI-encrypted), free key check, first test through the gateway, licence decision recorded | verified | `services/setup.py`, `services/keystore.py`, `migrations/0016_owner_settings.sql` | `test_setup.py` (9 tests) |
| AI-08 | §16 | Spend ledger that survives deletion of requests and sources | verified | `migrations/0015_ai_spend_ledger.sql` | `test_spend_survives_deleting_the_request_and_the_source` |
| AI-06 | §16 | A real run, output-quality evaluation, several models, council/debate | waiting — owner's credential and budget | — | — |
| K-06a | §9 | Audio/video containers: description, tags, embedded text subtitles; safe invocation of ffmpeg | verified with generated files | `services/media.py` | `test_media.py` (7 tests; skipped where ffmpeg is absent) |
| K-06b | §9 | Speech-to-text, OCR | blocked — model downloads need approval | — | — |
| OP-21 | §31 | Lock file reproduces a working install; local load test | verified once on this machine | `requirements.lock.txt`, `scripts/load_test.py`, `docs/operations/load_test.md` | fresh venv + full suite 2026-12-08 |
| M-01 | §19 | Name and birth-date number sums by stated tables; no meanings; nothing stored | verified by hand examples | `astrology_engine/numerology.py` | `test_batch_calculations::test_letter_tables`, `test_name_numbers_by_hand`, `test_reduction_and_master_numbers`, `test_numerology_api_*` |
| S-04 | §22 | Savings calculator over owner-stated ranges: reproducible by seed, bounded by the all-low and all-high cases, zero-width range equals the single-value result, no probability claimed | verified | `simulation.savings_range` | `test_batch_calculations` (5 tests) |
| D-03c | §13 | Yearly/monthly transit calendar: sign ingresses of all grahas, retrograde/direct stations of five | verified against published 2024 dates (from memory, tolerance 1.5 days) | `transits.stations`, `transits.calendar`, `charts.transit_calendar` | `test_transits::test_stations_match_published_2024_dates`, `test_a_station_is_a_real_change_of_direction`, `test_transit_calendar_*` (2) |
| A-13c | §12 | Hora, amanta lunar month with adhika, tithi at sunrises (kshaya/vriddhi) | verified against published adhika months 2023 and 2026 and Paush Purnima 2024 (from memory) | `panchang.py` | `test_phase07_calendar` (lunar month, hora, kshaya/vriddhi tests) |
| D-03d | §13 | Eclipses in the transit calendar | verified against eight published 2024–25 eclipses (from memory, 5 min) | `transits.eclipses` | `test_eclipses_match_published_catalogue`, `test_eclipse_geometry`, `test_calendar_lists_eclipses_with_houses` |
| D-03e | §13 | Varshaphal: sidereal solar return, chart, Muntha | verified (Sun matches to 1e-5°, returns a sidereal year apart, Muntha by hand) | `charts.varshaphal` | `test_solar_return_*`, `test_muntha_advances_one_sign_a_year`, `test_varshaphal_place_and_validation` |
| D-03f | §13 | Tajika year lord, Sahams, Tajika yogas, partial aspects, combustion | planned — needs a source text | — | — |
| A-11b | §12 | Yogini dasha (Maha, Antar) | verified for internal arithmetic; definition not compared with another program | `dasha.yogini` | `test_first_yogini_from_the_birth_nakshatra` (6), `test_yogini_balance_cycle_and_sub_periods` |
| RP-CSV | §20 | Report export as CSV with formula-injection guard | verified | `reporting.export_csv` | `test_reports::test_csv_export_lists_every_section_and_the_calculated_values`, `test_csv_cells_cannot_become_spreadsheet_formulas` |
| D-04 | §13 | Yoga/Dosha catalogue, compatibility, Jaimini, KP, numerology | planned | — | — |
| R-01b | §14 | Aspect and geometry predicates: `graha_aspects_graha`, `graha_aspects_house`, `graha_degree_between`, `grahas_within_degrees`; unknown (never false) for Rahu/Ketu aspects, an unstable Lagna, or degree tests that differ across the birth-time uncertainty | verified | `astrology_engine/rule_engine.py` | `test_rules::test_graha_aspects_graha` (15 cases), `test_graha_aspects_house` (14), `test_node_aspects_are_unknown_never_false`, `test_degree_predicates_agree_with_the_calculated_longitudes`, `test_degree_tests_are_unknown_when_the_samples_disagree`, `test_invalid_aspect_and_degree_nodes_are_rejected` (18) |
| R-01 | §14 | Versioned typed rule language with whitelisted predicates; no code execution; depth and size limits | verified | `astrology_engine/rule_engine.py` | `test_rules::test_invalid_trees_are_rejected` (22 cases), `test_depth_and_size_limits` |
| R-02 | §14 | Three-valued logic; missing or unstable facts are unknown, never false | verified | `evaluate_node`, `chart_facts` | `test_kleene_truth_tables`, `test_uncertain_birth_time_gives_unknown_not_false` |
| R-03 | §13, §14 | Outcomes present / cancelled / absent / indeterminate with exceptions; trace of inputs, subconditions and citations | verified | `evaluate_rule`, `rules.evaluate` | `test_rule_outcomes_with_exceptions`, `test_trace_shows_the_facts_used`, `test_reviewed_rule_evaluates_with_trace_and_citation` |
| R-04 | §14 | An empty condition or missing source cannot activate a rule; review required; immutable versions; rollback by keeping history | verified | `rules.review_blockers`, `migrations/0006_rules.sql` | `test_candidate_rule_*`, `test_empty_rule_can_never_be_activated`, `test_versions_are_immutable_*`, `test_stale_source_blocks_review` |
| R-05 | §14 | Circular dependencies detected; conflicting interpretations preserved | verified | `_cycle`, `rules.conflicts` | `test_rule_references_missing_targets_and_cycles`, `test_same_condition_with_different_readings_is_listed` |
| R-06 | §13 | Catalogue of actual yogas, doshas and school rules entered from cited sources | blocked — no source text supplied; catalogue ships empty | — | `test_catalogue_ships_empty_and_vocabulary_is_published` |
| R-07 | §14 | AI-assisted candidate rule extraction; dataset evaluation of rules | planned (Phases 11, 15) | — | — |
| U-01 | §15 | Birth-time uncertainty: configurable step, boundary refinement, stable and unstable Lagna, Varga Lagnas, Nakshatra, Dasha and rule outcomes; alternatives listed | verified | `rules.uncertainty`, `POST /charts/uncertainty` | `test_uncertainty_walk_finds_changes_and_their_times`, `test_uncertainty_input_rules` |
| U-02 | §15 | No time known: only what date and place justify; noon never assumed | verified | `rules.uncertainty(time_unknown=True)` | `test_unknown_birth_time_covers_the_day_and_gives_no_single_lagna` |
| U-03 | §15 | Rectification as traditional fitting against dated events, with withheld events and baselines | planned — needs sourced timing rules | — | — |

## Knowledge, retrieval, graph

| ID | Spec | Requirement | State | Implementation | Tests |
|---|---|---|---|---|---|
| K-01 | §7 | Upload TXT/MD/CSV/TSV/JSON/XML/YAML/SRT/VTT/HTML/text PDF/DOCX | verified | `services/knowledge.py` | `test_knowledge::test_upload_*`, `test_docx_and_pdf_extraction`, `test_hindi_text_is_searchable` |
| K-02 | §7 | Actionable errors for unsupported/corrupt/encrypted/empty input | verified | `extract`, `ingest` | `test_knowledge::test_bad_uploads_have_specific_errors` |
| K-03 | §7 | Size limits, zip-bomb limit, no macro execution, filename sanitised | verified | `ingest`, `extract` | `test_upload_size_limit`, `test_docx_zip_bomb_rejected` |
| K-04 | §7 | Source text never treated as instructions or query syntax | verified | quoted FTS tokens; UI uses `textContent` | `test_uploaded_text_is_never_interpreted_*` |
| K-05 | §7 | Isolated parsers with time limit | verified — PDF/DOCX parsed in a child process; crash and timeout become clean errors | `knowledge.extract_isolated`, `services/extract_worker.py` | `test_ingestion::test_pdf_and_docx_*`, `test_parser_*` |
| K-05b | §7 | Parser memory cap, malware scanning | planned | — | — |
| K-06 | §7 | URL ingestion with SSRF protection: scheme/port/credential rules, all-addresses-public check, connection pinned to the checked address, redirect re-validation, size/type limits, robots.txt, feature flag | verified with a simulated network (no real internet fetch has been tested) | `services/safe_fetch.py`, `POST /api/v1/ingestion-jobs/url` | `test_ingestion` (address, URL, redirect, rebinding, robots, end-to-end tests) |
| K-06b | §7 | DOI/arXiv, RSS, YouTube/playlist ingestion | planned | — | — |
| K-07 | §7 | OCR, audio, video, EPUB, PPTX, XLSX, archives | planned | — | — |
| K-08 | §8 | Coverage report; never report success with a broken index | verified | coverage JSON, index-count check | `test_upload_search_duplicate_delete` (FTS integrity check) |
| K-09 | §8 | Job states, per-stage steps, bounded retry, cancel, restart recovery, idempotency keys, source versions with stale text excluded from search | verified | `services/ingestion.py`, `migrations/0002_ingestion_jobs.sql` | `test_ingestion` (jobs and versions tests) |
| K-09b | §7 | Raw object kept only with a stated right, deleted with its source | verified | `objects` table, `ingestion._put_object/_drop_object` | `test_original_is_kept_only_with_a_rights_note_and_deleted_with_the_source` |
| K-10 | §8 | Deduplication by content hash | verified | `UNIQUE(owner_id, sha256)` | `test_upload_search_duplicate_delete`, `test_search_is_scoped_to_owner` |
| K-11 | §9 | Collections, record types, activation states, reviewer queue | partial — sources carry a `classification` label; claims carry type, status and review notes; no collection permissions or cross-collection queue | `sources`, `claims` | `test_graph` |
| K-12 | §8, §9 | Deletion removes chunks, index entries and dependent edges | verified | cascades + FTS trigger | `test_upload_search_duplicate_delete`, `test_graph_edges_*` |
| Q-01 | §11 | Keyword BM25 retrieval with locators, owner filter, latest version only | verified | `knowledge.search` | `test_knowledge`, `test_retrieval` |
| Q-02 | §11 | Vector index with model/version tracking, hybrid fusion, abstention when evidence is insufficient, index consistency check and reproducible rebuild | verified — with a character n-gram model, not a neural one | `services/embedding.py`, `services/retrieval.py`, `migrations/0003_embeddings.sql` | `test_retrieval` (14 tests) |
| Q-02b | §11 | Neural multilingual embeddings, reranker model, graph expansion, query decomposition | planned — model download needs owner approval | `Embedder` interface exists | — |
| Q-03 | §11 | Evaluation set with gold passages; recall@k, MRR, nDCG, abstention on unanswerable questions; strategies compared; failures listed | verified — small self-authored set, thresholds tuned on it, no held-out split | `tests/fixtures/retrieval_eval.json`, `scripts/eval_retrieval.py`, `docs/research/retrieval_eval.md` | `test_retrieval::test_retrieval_does_not_fall_below_the_recorded_baseline`, `test_published_report_matches_*` |
| Q-03b | §11 | Citation-entailment and groundedness checks, human-reviewed sample, larger multilingual set | planned | — | — |
| G-01 | §10 | Reified claims with provenance (source, version, locator, extractor), claim type and school; no causal relation in the vocabulary | verified (manual entry) | `services/graph.py`, `migrations/0004_knowledge_graph.sql` | `test_graph::test_claim_needs_*`, `test_knowledge::test_graph_edges_*` |
| G-02 | §10 | Versioned ontology; private entity types kept out of the shared graph | verified | `services/ontology.py` | `test_graph::test_ontology_is_versioned_*` |
| G-03 | §10 | Entity resolution preserving aliases and transliteration; ambiguous merges need a person | verified | `create_entity`, `resolve`, `merge_entities` | `test_entity_creation_*`, `test_diacritic_variants_*`, `test_resolve_reports_ambiguity_*`, `test_alias_clash_*` |
| G-04 | §10 | Bitemporal memory: valid time and recorded time, as-of queries on both, history never overwritten | verified | `supersede_claim`, `list_claims(as_of_*)` | `test_supersede_keeps_history_and_as_of_queries_use_both_clocks` |
| G-05 | §9, §10 | Review states; nothing auto-activates; stale-source claims cannot be approved | verified | `review_claim` | `test_review_workflow_*`, `test_new_source_version_marks_claims_stale_*` |
| G-06 | §10 | Conflicts preserved and listed (recorded, potential, school alternatives); no forced consensus | verified | `conflicts`, `link_claims` | `test_single_valued_relation_*`, `test_object_side_*`, `test_non_overlapping_*`, `test_recorded_contradiction_links` |
| G-07 | §10, §26 | Bounded typed traversal with provenance; authorized export; owner scope on every node and edge | verified | `neighbors`, `export`, owner filters | `test_bounded_traversal_*`, `test_export_*`, `test_owner_isolation` |
| G-08 | §10 | Source retraction/deletion propagates; consistency check | verified | cascades, `consistency` | `test_export_and_source_deletion_propagation` |
| G-09 | §8, §14 | Candidate claim/rule extraction from text (AI-assisted), reviewer queue across collections, graph explorer with timeline | planned — needs a model provider (Phase 11) | — | — |
| L-01 | §6 | Classical library and research paper records | planned — no texts have been supplied | — | — |

## Persona, forecasting, evaluation

| ID | Spec | Requirement | State | Implementation | Tests |
|---|---|---|---|---|---|
| P-01 | §17 | Pseudonymous persona, consent required, consent receipt by purpose | verified | `services/persona.py`, `consents` | `test_persona::test_consent_*` |
| P-02 | §17 | Corrections create new snapshots; history kept | verified | `persona_versions` | `test_versions_are_numbered_and_history_is_kept` |
| P-03 | §17 | Export and deletion propagating to all derived rows, including twin history | verified | `export`, `delete` | `test_saved_chart_*`, `test_delete_removes_every_linked_row`, `test_twin::test_export_contains_twin_history_and_delete_removes_it_all` |
| P-04 | §17 | Typed life events, temporal facts and goals; date precision; evidence state (verified needs a stated basis); goals kept apart from facts | verified | `services/twin.py`, `migrations/0005_digital_twin.sql` | `test_twin::test_event_dates_*`, `test_verified_needs_*` |
| P-04b | §17 | Corrections create new records, old ones kept; retraction with reason; hard delete for privacy | verified | `twin.correct/retract/delete` | `test_correction_keeps_history_and_retraction_needs_a_reason` |
| P-04c | §17, §10 | As-of state on recorded time and valid time; forecasts keep their original input snapshot | verified | `twin.as_of`, `twin.forecast_snapshot` | `test_as_of_uses_recorded_time_and_valid_time`, `test_forecast_snapshot_ignores_everything_learned_afterwards` |
| P-04d | §17, §18 | Timeline from birth with age bands that are not milestones; predictions never promoted to biography; unknown periods left unknown | verified | `twin.timeline` | `test_timeline_separates_events_goals_and_predictions` |
| P-04e | §17 | Missing inputs and how each limits analysis, without a score | verified | `twin.completeness` | `test_completeness_lists_gaps_and_their_consequences` |
| P-07 | §17 | Authorization required for third-party profiles | verified | `persona.create(profile_of=...)` | `test_third_party_profile_needs_stated_authorization` |
| P-08 | §17 | Minors treated conservatively: no personal forecasts | verified | `twin.require_adult_for_forecast` | `test_no_forecasts_for_minors` |
| P-05 | §17 | Consent purposes enforced before the matching feature runs | partial — only `store_profile` gates anything | — | — |
| P-06 | §18 | Validated questionnaires, life-domain timeline | planned | — | — |
| X-01 | §21 | Forecast record with criteria, window, deadline, frozen persona version | verified | `services/forecasting.py` | `test_forecast::test_validation_rules`, `test_forecast_freezes_persona_version` |
| X-02 | §21 | No probability for traditional/scenario; no `empirical` without a model | verified | `_validate`, CHECK constraint | `test_validation_rules` |
| X-03 | §21 | Revisions are new linked records; originals preserved | verified | `revise` | `test_revision_keeps_original_and_both_are_scored` |
| X-04 | §21 | Negative outcome only after deadline; positive may resolve early; single resolution | verified | `resolve` | `test_outcome_timing_*`, `test_negative_outcome_allowed_after_deadline` |
| X-05 | §21 | Outcome states invalid / unverifiable / cancelled with reason; closed forecasts counted but not scored | verified | `forecasting.void`, `migrations/0007_forecast_closure.sql` | `test_forecast_closure::test_cancel_only_*`, `test_invalid_is_allowed_*`, `test_a_resolved_forecast_cannot_be_voided_*` |
| X-05b | §21 | Outcome verification: reviews by a named adjudicator confirm or dispute; user report and reviewed outcome kept distinct; outcome never edited | verified — the adjudicator's identity and independence are attested, not checked | `forecasting.review_outcome` | `test_outcome_review_confirms_or_disputes_*`, `test_review_can_cite_an_ingested_document_*`, `test_metrics_report_verification_split_*` |
| X-05c | §21 | Knowledge snapshot, model and settings frozen with each forecast | verified | `forecasting.registration_context` | `test_registration_context_freezes_what_the_system_contained` |
| X-08 | §21 | Outcome reminders: in-app only, for latest-revision forecasts past the deadline with no outcome or closure; resolved automatically when the outcome is recorded; dismissal leaves the forecast unresolved | verified | `services/scheduler.py`, `migrations/0012_scheduler.sql` | `test_scheduler::test_reminders_only_for_overdue_unresolved_latest_forecasts`, `test_dismissing_a_reminder_leaves_the_forecast_unresolved` |
| OP-20 | §31 | Recurring local tasks: owner-enabled only, interval validation, one catch-up run after downtime, immutable run history, failures recorded | verified | `services/scheduler.py` | `test_scheduler.py` (9 tests) |
| X-06 | §24 | Brier score, baseline comparison, all forecasts counted | verified | `services/evaluation.py` | `test_brier_known_values`, `test_metrics_count_unscored_and_unresolved` |
| X-07 | §24 | Log loss with documented clipping, calibration table and ECE, Brier skill score vs matched baseline, bootstrap interval (withheld under 10 forecasts), unresolved/void/unscored rates | verified on worked examples | `services/evaluation.py` | `test_log_loss_known_values`, `test_skill_score`, `test_calibration_table_and_ece`, `test_bootstrap_interval_*`, `test_full_metrics_on_a_worked_example` |
| X-07b | §24 | ROC/PR curves, timing error, cluster-aware uncertainty, cohort breakdowns | planned (needs data volume) | — | — |
| S-01 | §22 | Deterministic calculators with units, stated assumptions and limits; base path compared with user-defined alternatives; which assumptions drive the result; no fake probability or interval | verified against closed-form formulas | `services/simulation.py`, `migrations/0009_simulation_runs.sql` | `test_simulation` (25 tests) |
| S-02 | §22 | Probabilistic simulation (Monte Carlo, Bayesian, time-to-event) with justified distributions and seeds | blocked — no data to justify any distribution | — | — |
| S-03 | §22 | Empirical forecasting models: baselines, dataset manifests, model cards, calibration; traditional features only with proven incremental benefit | planned (needs consented outcome data, Phase 15) | `empirical` category refused | `test_forecast::test_validation_rules` |
| C-01 | §19, §20 | Agent registry and real multi-model gateway | planned — needs credentials and spend approval | — | — |
| M-01 | §16 | Palm, Samudrika, Vastu modules | planned | — | — |
| N-01 | §23 | Feedback types stored separately; user satisfaction never counted as correctness | verified | `services/learning.py`, `migrations/0010_learning.sql` | `test_learning::test_feedback_types_targets_and_lifecycle`, `test_usability_feedback_is_not_evidence_*` |
| N-02 | §23 | Candidate updates need evaluation and approval; nothing auto-activates; rejected changes retained; decisions final | verified | `learning.propose/record_evaluation/decide` | `test_candidate_cannot_be_approved_without_an_evaluation`, `test_evaluation_gate_*`, `test_approval_applies_nothing_and_decisions_are_final`, `test_rejected_candidates_are_kept_*` |
| N-03 | §23 | Rollback of a released rule version | verified | `rules.rollback` | `test_rule_rollback_reactivates_an_earlier_reviewed_version` |
| N-04 | §23 | Learning levels 3–10: reranking, calibration updates, agent reflection, rule discovery, training, fine-tuning, validated releases | planned / blocked — need outcome data, a scheduler and model providers | — | — |
| N-05 | §24 | Experiment registration with immutable protocol; primary hypothesis, metric, minimum sample and analysis plan fixed in advance | verified | `services/research.py`, `migrations/0011_experiments.sql` | `test_research::test_protocol_validation`, `test_registration_freezes_the_protocol` |
| N-06 | §24 | Comparison arms with matched information access; forecasts frozen before outcomes; no enrolment once the outcome is known | verified | `research.enrol` | `test_enrolment_rules_keep_the_comparison_honest`, `test_enrolled_probability_is_scored_even_if_the_forecast_is_revised` |
| N-07 | §24 | Brier comparison against a matched baseline with bootstrap uncertainty and multiple-comparison adjustment; no verdict below the preregistered sample; unresolved and void cases reported | verified on invented numbers | `research.analysis` | `test_insufficient_data_*`, `test_test_arm_clearly_better_*`, `test_worse_and_no_difference_verdicts`, `test_voided_cases_are_counted_not_scored` |
| N-08 | §24 | Negative results reported and retained; conclusions cannot exceed the analysis | verified | `research.conclude`, `findings_register` | `test_findings_register_keeps_negative_and_abandoned_results` |
| N-09 | §24 | A real study: consented datasets, splits, blinded adjudicators, ablation, human-vs-AI comparison, research report | blocked — needs participants, outcome data and (for model arms) providers | — | — |

## Product surface

| ID | Spec | Requirement | State | Implementation | Tests |
|---|---|---|---|---|---|
| UI-01 | §27 | No dummy buttons; real API state; empty/error states | implemented | `apps/web/index.html` | manual browser run 2026-12-07 (all six tabs) |
| UI-02 | §27 | Responsive, dark/light, accessible contrast, keyboard navigation, screen-reader labels | verified for structure and contrast by static tests; not tested with a screen reader | `apps/web/index.html` | `test_web_static` (6 tests), browser check 2026-12-08 |
| UI-03 | §27 | Hindi/Hinglish/English switch for the page's own text; display-only; every literal string covered or deliberately skipped | verified for coverage; wording not reviewed by a fluent reader; server-supplied text not translated | `apps/web/i18n.json`, translator in `index.html`, `scripts/i18n_extract.py` | `test_i18n.py` (6 tests) |
| UI-04 | §31 | Automated browser end-to-end tests, accessibility audit | planned | — | — |
| RP-01 | §28 | 30-section report structure; every section included, unavailable (with reason) or omitted at depth; never filled with invented content | verified | `services/reporting.py` | `test_reports::test_all_thirty_sections_*`, `test_sections_without_a_module_are_named_never_filled` |
| RP-02 | §28 | Each assertion carries a category; calculated sections equal the engine's output | verified | `reporting.build` | `test_calculated_sections_match_the_chart_and_carry_categories`, `test_twin_rules_and_forecasts_flow_into_the_report` |
| RP-03 | §28 | Stable IDs, immutable snapshots, regeneration as a new version; report generation changes nothing else | verified | `migrations/0008_reports.sql`, `reporting.generate` | `test_reports_are_immutable_hashed_and_regeneration_links_back`, `test_generating_a_report_changes_nothing_else` |
| RP-04 | §28 | Concise / standard / research depth; Hindi / Hinglish / English; HTML and JSON; charts match data | verified — headings are translated, body text is not | `reporting.render_html` | `test_html_is_self_contained_escaped_and_scriptless`, `test_html_chart_matches_the_calculated_houses`, `test_languages_change_headings_only` |
| RP-05 | §28 | PDF file with page breaks and legible Devanagari; CSV of tables; citations in exports | partial — print styles for browser print-to-PDF; no PDF file is produced | print CSS | browser check 2026-12-08 |
| RP-06 | §12, §28 | Source-linked traditional reading sections (Graha/Bhava analysis, nakshatra symbolism, life domains) | blocked — needs reviewed rules and source texts | — | — |
| BH-01 | owner request 2026-12-10 | Search several real book catalogues by title, author, ISBN, subject, publisher, language, years and format; deep search is a bounded set of field variants; a failing catalogue does not fail the search | verified — Internet Archive and Open Library live; DOAB from its public list kept locally (36,072 books, built and searched live); Google Books needs an API key | `services/book_hunter/providers.py`, `search.py` | `tests/test_book_hunter.py` (provider, search-job and validation tests) |
| BH-02 | owner request | Four visible rights states; download only with explicit public-domain or accepted open-licence evidence; "free", "preview", "borrow", "open access" are not licences | verified | `services/book_hunter/rights.py` | `test_rights_gate`, `test_noncommercial_only_with_the_switch`, provider tests |
| BH-03 | owner request | Secure download: https, provider hosts only, every redirect checked, size and type limits, PDF/EPUB checks, cancel | verified | `safe_fetch.fetch_file`, `services/book_hunter/files.py` | `test_fetch_file_checks_every_redirect_hop`, `test_file_validation_fails_closed`, `test_epub_limits` |
| BH-04 | owner request | Downloaded books enter the existing library through the ingestion pipeline and are searchable and citable by Ask your books | verified, including one real download and a real answer on 2026-12-10 | `services/book_hunter/jobs.py` | `test_download_all_end_to_end_into_ask_your_books` |
| BH-05 | owner request | Persisted, honest progress; download-all over the whole stored result set, idempotent; cancel, retry, restart recovery; owner scoping | verified | `jobs.py`, `migrations/0018_book_hunter.sql` | `test_cancel_retry_and_nc_recheck`, `test_cancel_during_fetch_and_restart_recovery`, `test_owner_scoping`, `test_migration_on_an_existing_v17_database` |
| BH-06 | owner request | Minimal panel in Knowledge Studio with collapsed advanced filters, filter and sort of results, three languages | verified in the browser (English) and by static tests | `apps/web/index.html`, `apps/web/i18n.json` | `test_page_has_the_book_hunter_panel`, `tests/test_i18n.py` |
| BH-07 | owner request | Automated adapters for Project Gutenberg and Standard Ebooks | planned — links only | — | — |
| BH-08 | owner request 2026-12-10 | DOAB searched locally from its CC0 list: download on request, index rebuilt atomically, failure leaves the old list | verified | `services/book_hunter/catalogue.py`, `migrations/0019_book_catalogues.sql` | `test_the_doab_list_is_downloaded_built_and_replaced_only_when_good`, `test_doab_is_searched_from_the_local_list_and_never_downloaded` |
| BH-09 | owner request | Files behind a bot check are never fetched; the owner attaches a saved file, which gets the same checks, rights note and library path; a book deleted from the library can be added again | verified (browser and tests) | `jobs.attach_file`, `jobs.reconcile` | `test_a_saved_file_is_attached_checked_and_reaches_the_library`, `test_attached_file_cancel_and_failure_are_recorded`, `test_a_book_deleted_from_the_library_can_be_added_again` |
| BH-10 | owner request | Setup switches for CC non-commercial and CC no-derivatives licences, both off by default | verified | `rights.evaluate` | `test_rights_gate`, `test_internet_archive_search_and_item_resolution` |
| KS-EPUB | owner request | EPUB upload and parsing | verified | `knowledge._epub_sections` | `test_epub_parser_reads_the_spine_and_drops_scripts` |
| OP-01 | §34 | Command routes (`/kundali`, `/predict`, …) | planned | — | — |
