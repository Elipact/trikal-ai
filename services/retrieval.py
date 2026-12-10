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
import threading
from collections import OrderedDict

from core import db
from core.errors import invalid

from . import embedding, knowledge

try:  # optional: makes vector search over a large library fast; the plain-Python path gives the same scores
    import numpy as _np
except ImportError:  # pragma: no cover - exercised only where numpy is not installed
    _np = None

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
    if rows:
        _changed()
    return len(rows)


# ---- in-memory vector index (numpy) ---------------------------------------------------------------
# Reading and unpacking every stored vector for each question took seconds once the library held
# tens of thousands of passages. Instead an inverted index is kept in memory per (database, owner,
# model): for each n-gram id, the passages that contain it. A question then touches only the lists of
# its own n-grams. The index is rebuilt only when the stored vectors change.
# Passages are indexed in groups ("shards") of at most 65,535, so a position inside a group fits in
# two bytes: the index then costs about 3 KB of memory per passage however large the library grows.

_SHARD_DOCS = 65535
_GENERATION = 0
_MATRICES: "OrderedDict[tuple, dict]" = OrderedDict()
_MATRIX_LOCK = threading.Lock()
_MATRIX_KEEP = 4


def _changed() -> None:
    global _GENERATION
    _GENERATION += 1


def _matrix(conn: sqlite3.Connection, owner_id: str, embedder: embedding.Embedder) -> dict:
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    count, top = conn.execute("SELECT COUNT(*), COALESCE(MAX(chunk_id),0) FROM embeddings WHERE model=?",
                              (embedder.name,)).fetchone()
    versions = conn.execute("SELECT COUNT(*) FROM source_versions").fetchone()[0]
    signature, key = (_GENERATION, count, top, versions), (path, owner_id, embedder.name)
    with _MATRIX_LOCK:
        hit = _MATRICES.get(key) if path else None  # an in-memory database has no path to key on
        if hit and hit["signature"] == signature:
            _MATRICES.move_to_end(key)
            return hit
        cursor = conn.execute(f"""
            SELECT c.id, e.indices FROM embeddings e JOIN chunks c ON c.id=e.chunk_id
            JOIN source_versions v ON v.id=c.source_version_id JOIN sources s ON s.id=v.source_id
            WHERE e.model=? AND s.owner_id=? AND {_LATEST}""", (embedder.name, owner_id))
        total, base, id_parts, shards = 0, 0, [], []
        df = _np.zeros(65536, dtype=_np.int64)
        while True:  # one shard at a time, so only one shard's vectors are held while building
            rows = cursor.fetchmany(_SHARD_DOCS)
            if not rows:
                break
            total += len(rows)
            rows = [r for r in rows if r[1]]
            if not rows:
                continue
            features = _np.frombuffer(b"".join(r[1] for r in rows), dtype=_np.uint16)
            offsets = _np.zeros(len(rows) + 1, dtype=_np.int64)
            _np.cumsum(_np.fromiter((len(r[1]) // 2 for r in rows), dtype=_np.int64, count=len(rows)), out=offsets[1:])
            id_parts.append(_np.fromiter((r[0] for r in rows), dtype=_np.int64, count=len(rows)))
            starts, postings = _postings(features, offsets, len(rows))
            df += _np.diff(starts)
            shards.append({"base": base, "size": len(rows), "starts": starts, "postings": postings})
            base += len(rows)
            del rows, features
        ids = _np.concatenate(id_parts) if id_parts else _np.zeros(0, dtype=_np.int64)
        built = {"signature": signature, "total": total, "ids": ids, "df": df, "shards": shards}
        _MATRICES[key] = built
        while len(_MATRICES) > _MATRIX_KEEP:
            _MATRICES.popitem(last=False)
        return built


def _postings(features, offsets, n_docs: int):
    """For one shard (at most 65,535 passages): turn passage -> n-gram ids into n-gram id -> passage
    positions (a counting sort, done in blocks of passages so the temporary arrays stay small).
    Returns (list starts, lists)."""
    if n_docs > 65535:
        raise ValueError("a shard holds at most 65,535 passages")
    starts = _np.zeros(65537, dtype=_np.int64)
    _np.cumsum(_np.bincount(features, minlength=65536), out=starts[1:])
    postings = _np.empty(len(features), dtype=_np.uint16)
    cursor = starts[:-1].copy()
    for a in range(0, n_docs, 4096):
        b = min(a + 4096, n_docs)
        block = features[offsets[a]:offsets[b]]
        docs = _np.repeat(_np.arange(a, b, dtype=_np.int64), _np.diff(offsets[a:b + 1]))
        order = _np.argsort(block, kind="stable")
        sorted_features = block[order]
        counts = _np.bincount(block, minlength=65536)
        first = _np.zeros(65536, dtype=_np.int64)
        _np.cumsum(counts[:-1], out=first[1:])
        place = cursor[sorted_features] + (_np.arange(len(block), dtype=_np.int64) - first[sorted_features])
        postings[place] = docs[order]
        cursor += counts
    return starts, postings


def warm(path) -> bool:
    """Build the in-memory index now (called once after start-up), so that the first question after a
    restart does not wait for it. Returns whether an index was built."""
    if _np is None:
        return False
    conn = db.connect(path)
    try:
        _matrix(conn, db.local_owner_id(conn), embedding.DEFAULT)
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def _vector_hits_fast(conn: sqlite3.Connection, owner_id: str, query: embedding.SparseVector,
                      embedder: embedding.Embedder) -> list[dict]:
    """Same scoring as the plain-Python path below, computed from the inverted index."""
    m = _matrix(conn, owner_id, embedder)
    n, ids = m["total"], m["ids"]
    if not n or not len(ids):
        return []
    weight = {}
    for i, w in query.items():
        d = max(int(m["df"][i]), 1)
        weight[i] = (w * math.log(1.0 + (n - d + 0.5) / (d + 0.5))) ** 2
    total = sum(weight.values())
    if not total:
        return []
    scores = _np.zeros(len(ids), dtype=_np.float64)
    for shard in m["shards"]:
        part, starts, postings = scores[shard["base"]:shard["base"] + shard["size"]], shard["starts"], shard["postings"]
        for i, w in weight.items():  # a passage appears at most once in each list, so += is exact
            lo, hi = starts[i], starts[i + 1]
            if hi > lo:
                part[postings[lo:hi]] += w
    scores /= total
    keep = _np.nonzero(scores >= MIN_SIMILARITY)[0]
    ranked = sorted(((round(float(scores[k]), 9), int(ids[k])) for k in keep), reverse=True)[:CANDIDATES]
    return [{"chunk_id": cid, "similarity": round(sim, 4)} for sim, cid in ranked]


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
    _changed()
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
    if _np is not None and embedder.dimension <= 65536:
        return _vector_hits_fast(conn, owner_id, query, embedder)
    return _vector_hits_plain(conn, owner_id, query, embedder)


def _vector_hits_plain(conn: sqlite3.Connection, owner_id: str, query: embedding.SparseVector,
                       embedder: embedding.Embedder) -> list[dict]:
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
    # Rounded before ranking so that equal scores order the same way in both code paths.
    scored = sorted(((round(sim, 9), cid) for sim, cid in scored if sim >= MIN_SIMILARITY), reverse=True)[:CANDIDATES]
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
