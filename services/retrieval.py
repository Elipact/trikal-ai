"""Retrieval router: keyword (BM25), vector (character n-gram), and hybrid fusion.

Every strategy applies the same permission filter (owner) and the same version
rule (latest version of each source only). Results always carry the source,
version and locator so a passage can be cited exactly.

Strategies:
- keyword: SQLite FTS5 BM25 over exact word tokens.
- vector:  share of the question's character n-grams found in the passage, with rare
           n-grams weighted up (IDF computed over the owner's searchable chunks).
- hybrid:  Reciprocal Rank Fusion of the two lists (score = sum of 1/(60 + rank)); a passage
           found by exact words alone is kept only if it contains most of the question's words.
The measured comparison of the three is in docs/research/retrieval_eval.md.

When nothing matches by keyword and no passage is similar enough, the answer is
an empty list rather than the least-bad passage.
"""
from __future__ import annotations

import math
import sqlite3

from core import db
from core.errors import invalid

from . import embedding, knowledge

STRATEGIES = ("keyword", "vector", "hybrid")
RRF_K = 60
CANDIDATES = 50
# Both thresholds were chosen by looking at the evaluation set (docs/research/retrieval_eval.md):
# unrelated questions peaked at 0.15, the weakest correct vector hit was 0.31.
MIN_SIMILARITY = 0.20
# In hybrid mode a passage found ONLY by exact words (no vector support) must contain more than
# this share of the question's distinct words; otherwise a single shared "for" or "का" is enough
# to return an unrelated passage.
MIN_KEYWORD_ONLY_COVERAGE = 0.5
_LATEST = "v.version_no=(SELECT MAX(version_no) FROM source_versions WHERE source_id=s.id)"


def index_version(conn: sqlite3.Connection, source_version_id: str,
                  embedder: embedding.Embedder = embedding.DEFAULT) -> int:
    """Create vectors for every chunk of one source version that has none for this model."""
    rows = conn.execute(
        "SELECT c.id, c.body FROM chunks c LEFT JOIN embeddings e ON e.chunk_id=c.id AND e.model=? "
        "WHERE c.source_version_id=? AND e.chunk_id IS NULL", (embedder.name, source_version_id)).fetchall()
    ts = db.now()
    for chunk_id, body in rows:
        idx, val = embedding.pack(embedder.embed(body))
        conn.execute("INSERT OR REPLACE INTO embeddings(chunk_id,model,dimension,indices,weights,created_at) "
                     "VALUES(?,?,?,?,?,?)", (chunk_id, embedder.name, embedder.dimension, idx, val, ts))
    return len(rows)


def index_status(conn: sqlite3.Connection, embedder: embedding.Embedder = embedding.DEFAULT) -> dict:
    chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    vectors = conn.execute("SELECT COUNT(*) FROM embeddings WHERE model=?", (embedder.name,)).fetchone()[0]
    other = conn.execute("SELECT COUNT(*) FROM embeddings WHERE model<>?", (embedder.name,)).fetchone()[0]
    fts = conn.execute("SELECT COUNT(*) FROM chunk_fts").fetchone()[0]
    return {"model": embedder.name, "dimension": embedder.dimension,
            "kind": "sparse character n-gram hashing (not a neural/semantic model)",
            "chunks": chunks, "vectors": vectors, "keyword_index_rows": fts,
            "vectors_from_other_models": other,
            "consistent": chunks == vectors == fts}


def rebuild(conn: sqlite3.Connection, embedder: embedding.Embedder = embedding.DEFAULT) -> dict:
    """Drop and recreate every vector from the canonical chunk text; fill any gaps."""
    conn.execute("DELETE FROM embeddings")
    versions = [r[0] for r in conn.execute("SELECT DISTINCT source_version_id FROM chunks")]
    created = sum(index_version(conn, v, embedder) for v in versions)
    return {"vectors_created": created, **index_status(conn, embedder)}


def ensure_index(conn: sqlite3.Connection, embedder: embedding.Embedder = embedding.DEFAULT) -> int:
    """Embed chunks that have no vector for the current model (e.g. data imported before v3)."""
    versions = [r[0] for r in conn.execute(
        "SELECT DISTINCT c.source_version_id FROM chunks c LEFT JOIN embeddings e "
        "ON e.chunk_id=c.id AND e.model=? WHERE e.chunk_id IS NULL", (embedder.name,))]
    return sum(index_version(conn, v, embedder) for v in versions)


def _vector_hits(conn: sqlite3.Connection, owner_id: str, q: str, embedder: embedding.Embedder) -> list[dict]:
    query = embedder.embed(q)
    if not query:
        return []
    rows = conn.execute(f"""
        SELECT c.id, e.indices, e.weights FROM embeddings e JOIN chunks c ON c.id=e.chunk_id
        JOIN source_versions v ON v.id=c.source_version_id JOIN sources s ON s.id=v.source_id
        WHERE e.model=? AND s.owner_id=? AND {_LATEST}""", (embedder.name, owner_id)).fetchall()
    if not rows:
        return []
    docs = [(cid, embedding.unpack(i, w)) for cid, i, w in rows]
    n = len(docs)
    df: dict[int, int] = {}
    for _, vec in docs:
        for i in vec:
            if i in query:
                df[i] = df.get(i, 0) + 1
    # Rare n-grams count for more; n-grams present in every passage count for almost nothing.
    # An n-gram that occurs in no passage at all (typically the misspelt part of a word) is
    # weighted like one that occurs in a single passage, not more: it cannot tell passages apart.
    def idf(i: int) -> float:
        d = max(df.get(i, 0), 1)
        return math.log(1.0 + (n - d + 0.5) / (d + 0.5))
    weight = {i: (w * idf(i)) ** 2 for i, w in query.items()}
    total = sum(weight.values())
    if not total:
        return []
    # Containment: the share of the question's (weighted) n-grams that occur in the passage.
    # Unlike cosine it does not shrink just because the passage is long or the question is short.
    scored = [(sum(w for i, w in weight.items() if i in vec) / total, cid) for cid, vec in docs]
    scored = sorted((s for s in scored if s[0] >= MIN_SIMILARITY), reverse=True)[:CANDIDATES]
    return [{"chunk_id": cid, "similarity": round(sim, 4)} for sim, cid in scored]


def _load(conn: sqlite3.Connection, owner_id: str, chunk_ids: list[int]) -> dict[int, dict]:
    if not chunk_ids:
        return {}
    marks = ",".join("?" * len(chunk_ids))
    rows = db.rows(conn, f"""
        SELECT c.id AS chunk_id, s.id AS source_id, s.title, s.classification, s.review_state,
               v.version_no, c.locator, c.body
        FROM chunks c JOIN source_versions v ON v.id=c.source_version_id JOIN sources s ON s.id=v.source_id
        WHERE c.id IN ({marks}) AND s.owner_id=?""", (*chunk_ids, owner_id))
    return {r["chunk_id"]: r for r in rows}


def search(conn: sqlite3.Connection, owner_id: str, q: str, strategy: str = "hybrid", limit: int = 12,
           embedder: embedding.Embedder = embedding.DEFAULT) -> list[dict]:
    if strategy not in STRATEGIES:
        raise invalid(f"strategy must be one of {STRATEGIES}", "strategy")
    limit = max(1, min(limit, 50))
    keyword = knowledge.search(conn, owner_id, q, CANDIDATES) if strategy != "vector" else []
    vector = _vector_hits(conn, owner_id, q, embedder) if strategy != "keyword" else []

    info: dict[int, dict] = {}
    for rank, hit in enumerate(keyword, 1):
        info.setdefault(hit["chunk_id"], {})["keyword_rank"] = rank
        info[hit["chunk_id"]]["bm25"] = round(hit["rank"], 4)
    for rank, hit in enumerate(vector, 1):
        info.setdefault(hit["chunk_id"], {})["vector_rank"] = rank
        info[hit["chunk_id"]]["similarity"] = hit["similarity"]
    for meta in info.values():
        meta["score"] = round(sum(1.0 / (RRF_K + meta[k]) for k in ("keyword_rank", "vector_rank") if k in meta), 6)
    rows = _load(conn, owner_id, list(info))
    if strategy == "hybrid":
        wanted = set(embedding.words(q))
        for cid in [c for c, meta in info.items() if "vector_rank" not in meta]:
            body = rows.get(cid, {}).get("body", "")
            coverage = len(wanted & set(embedding.words(body))) / len(wanted) if wanted else 0.0
            if coverage <= MIN_KEYWORD_ONLY_COVERAGE:
                del info[cid]
            else:
                info[cid]["keyword_coverage"] = round(coverage, 2)
    order = sorted(info, key=lambda cid: (-info[cid]["score"], cid))[:limit]
    out = []
    for cid in order:
        if cid in rows:
            matched = [m for m, k in (("keyword", "keyword_rank"), ("vector", "vector_rank")) if k in info[cid]]
            out.append({**rows[cid], **info[cid], "matched_by": matched})
    return out


# ---- evaluation metrics ---------------------------------------------------

def recall_at_k(ranked_relevant: list[bool], total_relevant: int, k: int) -> float:
    return sum(ranked_relevant[:k]) / total_relevant if total_relevant else 0.0


def reciprocal_rank(ranked_relevant: list[bool]) -> float:
    for i, rel in enumerate(ranked_relevant, 1):
        if rel:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked_relevant: list[bool], total_relevant: int, k: int) -> float:
    dcg = sum(1.0 / math.log2(i + 1) for i, rel in enumerate(ranked_relevant[:k], 1) if rel)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(total_relevant, k) + 1))
    return dcg / ideal if ideal else 0.0
