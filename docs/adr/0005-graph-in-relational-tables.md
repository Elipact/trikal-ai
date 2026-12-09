# ADR 0005 — The knowledge graph lives in relational tables

Date: 2026-12-08 · Status: accepted (revisit if traversals outgrow SQLite)

## Decision
Entities, aliases, claims and claim links are ordinary tables in the same SQLite database
(`migrations/0004_knowledge_graph.sql`). There is no Neo4j, Graphiti or other graph store.
A claim is a reified edge carrying its own provenance, type, school, review status and two time
axes. Traversal is a bounded breadth-first walk in Python (depth ≤ 3, ≤ 200 claims).

## Why
- The spec asks for canonical relational records with graph stores as rebuildable projections.
  With no projection there is nothing to rebuild or drift; `consistency()` checks the invariants
  the schema cannot express.
- Everything the phase needs — provenance per relationship, bitemporal as-of queries, conflict
  listing, owner scoping, cascade on source deletion — is straightforward SQL.
- Docker is not installed on this machine, so a graph database could not run locally anyway.

## Other choices recorded here
- The vocabulary has no relation meaning "causes". `ASSOCIATED_WITH` requires the source's own
  wording in `predicate_label`.
- Person and run-level entity types (Persona, LifeEvent, Forecast, …) are in the ontology but
  cannot be created as graph entities, so private facts cannot be reached by walking the shared graph.
- "Potential conflict" is defined narrowly: a relation the ontology marks single-valued, same
  school, overlapping validity, different values. Different schools are listed as alternatives.
  Free-text labels are never compared automatically.
- Diacritic variants ('Sani' / 'Śani') stay separate entities until a person merges them; they
  are only suggested as look-alikes.

## Consequences
Multi-hop queries beyond depth 3, path queries and community summaries (GraphRAG) are not
available. Moving to a graph store later means writing a projection from these tables.
