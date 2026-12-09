"""Knowledge graph: typed entities, and claims that record what a source states.

A claim is a reified edge: subject --predicate--> object, plus who said it
(source, version, locator), what kind of statement it is (claim_type), which
school it belongs to, its review status, and two independent time axes:
  valid_from / valid_to       when the statement is said to hold
  recorded_at / superseded_at when this system knew it
Nothing is overwritten: a correction supersedes the old claim and both stay.

A claim never asserts truth or causation. `status` records review, not
validity: candidate (entered, unreviewed), reviewed (a person checked that the
source really says this), rejected, superseded.

All relational records here are canonical; there is no separate graph store
to drift out of sync. `consistency()` checks the invariants that the schema
alone cannot express.
"""
from __future__ import annotations

import sqlite3
import unicodedata
from datetime import date, datetime, timezone

from core import db
from core.errors import conflict, invalid, not_found

from . import embedding, ontology

MAX_DEPTH, MAX_NEIGHBOR_CLAIMS = 3, 200
LIVE = ("candidate", "reviewed")


# ---- helpers --------------------------------------------------------------

def canonical_key(name: str) -> str:
    """Case- and width-insensitive key. Diacritics are kept: 'Sani' and 'Śani' stay distinct
    until a person records one as an alias of the other."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def folded_key(name: str) -> str:
    """Key with diacritics removed from Latin letters only (IAST 'Śani' -> 'sani'). Used only to
    SUGGEST look-alikes; Indic vowel signs are combining marks too and must not be stripped."""
    out, latin = [], False
    for ch in unicodedata.normalize("NFKD", name):
        if unicodedata.category(ch) == "Mn":
            if latin:
                continue
        else:
            latin = "LATIN" in unicodedata.name(ch, "")
        out.append(ch)
    return canonical_key("".join(out))


def _entity(conn: sqlite3.Connection, owner_id: str, entity_id: str) -> dict:
    e = db.one(conn, "SELECT * FROM entities WHERE id=? AND owner_id=?", (entity_id, owner_id))
    if not e:
        raise not_found("Entity")
    return e


def _source_version(conn: sqlite3.Connection, owner_id: str, source_id: str) -> str:
    row = db.one(conn, """SELECT v.id FROM source_versions v JOIN sources s ON s.id=v.source_id
                          WHERE s.id=? AND s.owner_id=? ORDER BY v.version_no DESC LIMIT 1""",
                 (source_id, owner_id))
    if not row:
        raise not_found("Source")
    return row["id"]


def _date(value: str | None, field: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise invalid(f"{field} must be a date like 1956-03-21", field) from exc


def _instant(value: str | None, field: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise invalid(f"{field} must be an ISO-8601 timestamp", field) from exc
    if dt.tzinfo is None:
        raise invalid(f"{field} must include a UTC offset", field)
    return dt.astimezone(timezone.utc).isoformat()


# ---- entities -------------------------------------------------------------

def _aliases(conn: sqlite3.Connection, entity_id: str) -> list[dict]:
    return db.rows(conn, "SELECT id, alias, note FROM entity_aliases WHERE entity_id=? ORDER BY alias",
                   (entity_id,))


def _entity_public(conn: sqlite3.Connection, e: dict) -> dict:
    return {"id": e["id"], "type": e["type"], "name": e["name"], "merged_into": e["merged_into"],
            "created_at": e["created_at"], "aliases": _aliases(conn, e["id"])}


def create_entity(conn: sqlite3.Connection, owner_id: str, type_: str, name: str,
                  aliases: list[str] | None = None) -> dict:
    """Create an entity, or return the existing one with the same type and name (or alias)."""
    if type_ in ontology.RESERVED_ENTITY_TYPES:
        raise invalid(f"{type_} records are private or system records and are not part of the shared "
                      "knowledge graph", "type", "namespace_not_supported")
    if type_ not in ontology.KNOWLEDGE_ENTITY_TYPES:
        raise invalid(f"Unknown entity type; see GET /api/v1/graph/ontology", "type", "unknown_entity_type")
    name = " ".join(name.split())
    key = canonical_key(name)
    if not key:
        raise invalid("name must not be empty", "name")
    existing = db.one(conn, """
        SELECT e.* FROM entities e WHERE e.owner_id=? AND e.type=? AND e.merged_into IS NULL
          AND (e.canonical_key=? OR EXISTS(SELECT 1 FROM entity_aliases a WHERE a.entity_id=e.id AND a.alias_key=?))
        ORDER BY (e.canonical_key=?) DESC LIMIT 1""", (owner_id, type_, key, key, key))
    if existing:
        return {**_entity_public(conn, existing), "created": False}
    eid = db.new_id()
    conn.execute("INSERT INTO entities(id,owner_id,type,name,canonical_key,created_at) VALUES(?,?,?,?,?,?)",
                 (eid, owner_id, type_, name, key, db.now()))
    for alias in aliases or []:
        add_alias(conn, owner_id, eid, alias, None)
    db.audit(conn, owner_id, "entity.create", "entity", eid, {"type": type_})
    return {**_entity_public(conn, _entity(conn, owner_id, eid)), "created": True}


def add_alias(conn: sqlite3.Connection, owner_id: str, entity_id: str, alias: str, note: str | None) -> dict:
    e = _entity(conn, owner_id, entity_id)
    alias = " ".join(alias.split())
    key = canonical_key(alias)
    if not key:
        raise invalid("alias must not be empty", "alias")
    clash = db.one(conn, """
        SELECT e.id, e.name FROM entities e WHERE e.owner_id=? AND e.type=? AND e.id<>? AND e.merged_into IS NULL
          AND (e.canonical_key=? OR EXISTS(SELECT 1 FROM entity_aliases a WHERE a.entity_id=e.id AND a.alias_key=?))""",
                   (owner_id, e["type"], entity_id, key, key))
    if clash:
        raise conflict(f"'{alias}' already names another {e['type']} ('{clash['name']}'). If they are the "
                       "same thing, merge the two entities instead.", "alias_in_use")
    if key != e["canonical_key"]:
        conn.execute("INSERT OR IGNORE INTO entity_aliases(id,entity_id,alias,alias_key,note,created_at) "
                     "VALUES(?,?,?,?,?,?)", (db.new_id(), entity_id, alias, key, note, db.now()))
    return _entity_public(conn, e)


def get_entity(conn: sqlite3.Connection, owner_id: str, entity_id: str) -> dict:
    e = _entity(conn, owner_id, entity_id)
    out = _entity_public(conn, e)
    out["claims"] = list_claims(conn, owner_id, entity_id=entity_id, include_superseded=True)
    return out


def list_entities(conn: sqlite3.Connection, owner_id: str, type_: str | None = None,
                  q: str | None = None, limit: int = 200) -> list[dict]:
    sql = """SELECT e.id, e.type, e.name, e.created_at,
                    (SELECT COUNT(*) FROM claims c WHERE (c.subject_id=e.id OR c.object_id=e.id)
                       AND c.status IN ('candidate','reviewed')) AS live_claims,
                    (SELECT COUNT(*) FROM entity_aliases a WHERE a.entity_id=e.id) AS aliases
             FROM entities e WHERE e.owner_id=? AND e.merged_into IS NULL"""
    args: list = [owner_id]
    if type_:
        sql, args = sql + " AND e.type=?", args + [type_]
    if q:
        key = "%" + canonical_key(q).replace("%", "").replace("_", "") + "%"
        sql += (" AND (e.canonical_key LIKE ? OR EXISTS(SELECT 1 FROM entity_aliases a "
                "WHERE a.entity_id=e.id AND a.alias_key LIKE ?))")
        args += [key, key]
    return db.rows(conn, sql + " ORDER BY e.type, e.name LIMIT ?", (*args, max(1, min(limit, 500))))


def delete_entity(conn: sqlite3.Connection, owner_id: str, entity_id: str) -> dict:
    """Delete an entity that no claim uses. Entities with claims must have those removed first."""
    _entity(conn, owner_id, entity_id)
    used = conn.execute("SELECT COUNT(*) FROM claims WHERE subject_id=? OR object_id=?",
                        (entity_id, entity_id)).fetchone()[0]
    if used:
        raise conflict(f"{used} claim(s) still use this entity; delete or supersede them first", "entity_in_use")
    conn.execute("DELETE FROM entities WHERE id=?", (entity_id,))
    db.audit(conn, owner_id, "entity.delete", "entity", entity_id)
    return {"deleted": entity_id}


def delete_unused_entities(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Remove every entity no claim refers to (left behind when sources or claims are deleted)."""
    n = conn.execute("""DELETE FROM entities WHERE owner_id=? AND NOT EXISTS(
                          SELECT 1 FROM claims c WHERE c.subject_id=entities.id OR c.object_id=entities.id)
                        AND NOT EXISTS(SELECT 1 FROM entities m WHERE m.merged_into=entities.id)""",
                     (owner_id,)).rowcount
    db.audit(conn, owner_id, "entity.prune", "graph", None, {"deleted": n})
    return {"deleted_entities": n}


def resolve(conn: sqlite3.Connection, owner_id: str, name: str) -> dict:
    """Candidates for a name: exact matches (name or alias, any type) and look-alikes.

    Nothing is merged or chosen automatically. Look-alikes are found by spelling only and are
    suggestions for a person to check; the same word can name different things in different schools.
    """
    key = canonical_key(name)
    exact = db.rows(conn, """
        SELECT DISTINCT e.id, e.type, e.name FROM entities e LEFT JOIN entity_aliases a ON a.entity_id=e.id
        WHERE e.owner_id=? AND e.merged_into IS NULL AND (e.canonical_key=? OR a.alias_key=?)
        ORDER BY e.type, e.name""", (owner_id, key, key))
    exact_ids = {e["id"] for e in exact}
    probe = embedding.DEFAULT.embed(name)
    similar = []
    for e in db.rows(conn, "SELECT id, type, name FROM entities WHERE owner_id=? AND merged_into IS NULL",
                     (owner_id,)):
        if e["id"] in exact_ids:
            continue
        names = [e["name"]] + [a["alias"] for a in _aliases(conn, e["id"])]
        if folded_key(name) in {folded_key(n) for n in names}:
            similar.append({**e, "spelling_similarity": 1.0, "reason": "same letters apart from diacritics"})
            continue
        score = max(embedding.cosine(probe, embedding.DEFAULT.embed(n)) for n in names)
        if score >= 0.45:
            similar.append({**e, "spelling_similarity": round(score, 3), "reason": "similar spelling"})
    similar.sort(key=lambda e: -e["spelling_similarity"])
    return {"name": name, "exact": exact, "ambiguous": len(exact) > 1, "possible_matches": similar[:10],
            "note": "Possible matches are by spelling only and need a person's judgement."}


def merge_entities(conn: sqlite3.Connection, owner_id: str, entity_id: str, into_id: str) -> dict:
    """Fold one entity into another of the same type: its name becomes an alias, its claims move.
    The merged entity row is kept (marked merged_into) so the action can be audited."""
    src, dst = _entity(conn, owner_id, entity_id), _entity(conn, owner_id, into_id)
    if entity_id == into_id:
        raise invalid("An entity cannot be merged into itself", "into_id")
    if src["type"] != dst["type"]:
        raise conflict("Only entities of the same type can be merged", "type_mismatch")
    if src["merged_into"] or dst["merged_into"]:
        raise conflict("One of these entities has already been merged", "already_merged")
    names = [(src["name"], src["canonical_key"])] + [
        (a["alias"], canonical_key(a["alias"])) for a in _aliases(conn, entity_id)]
    conn.execute("DELETE FROM entity_aliases WHERE entity_id=?", (entity_id,))
    for alias, key in names:
        if key != dst["canonical_key"]:
            conn.execute("INSERT OR IGNORE INTO entity_aliases(id,entity_id,alias,alias_key,note,created_at) "
                         "VALUES(?,?,?,?,?,?)", (db.new_id(), into_id, alias, key, "from merge", db.now()))
    moved = conn.execute("UPDATE claims SET subject_id=? WHERE subject_id=?", (into_id, entity_id)).rowcount
    moved += conn.execute("UPDATE claims SET object_id=? WHERE object_id=?", (into_id, entity_id)).rowcount
    # Keep the old row but free its key so the name now resolves to the surviving entity.
    conn.execute("UPDATE entities SET merged_into=?, canonical_key=? WHERE id=?",
                 (into_id, f"merged:{entity_id}", entity_id))
    db.audit(conn, owner_id, "entity.merge", "entity", entity_id, {"into": into_id, "claim_ends_moved": moved})
    return {"merged": entity_id, "into": _entity_public(conn, _entity(conn, owner_id, into_id)),
            "claim_ends_moved": moved}


# ---- claims ---------------------------------------------------------------

_CLAIM_SQL = """
    SELECT c.id, c.predicate, c.predicate_label, c.claim_type, c.school, c.statement, c.status,
           c.locator, c.valid_from, c.valid_to, c.recorded_at, c.superseded_at, c.superseded_by,
           c.extractor, c.reviewed_at, c.review_note, c.ontology_version,
           c.subject_id, se.name AS subject, se.type AS subject_type,
           c.object_id, oe.name AS object, oe.type AS object_type,
           c.source_id, s.title AS source_title, s.review_state AS source_review_state,
           v.version_no AS source_version_no,
           (SELECT MAX(version_no) FROM source_versions WHERE source_id=c.source_id) AS source_latest_version
    FROM claims c JOIN entities se ON se.id=c.subject_id JOIN entities oe ON oe.id=c.object_id
    JOIN sources s ON s.id=c.source_id JOIN source_versions v ON v.id=c.source_version_id
    WHERE c.owner_id=?"""


def _claim_public(c: dict) -> dict:
    c["source_stale"] = c["source_version_no"] != c.pop("source_latest_version")
    return c


def _resolve_end(conn: sqlite3.Connection, owner_id: str, end: dict, field: str) -> str:
    if end.get("id"):
        e = _entity(conn, owner_id, end["id"])
        if e["merged_into"]:
            raise conflict("That entity was merged into another; use the surviving entity", "entity_merged")
        return e["id"]
    if not end.get("type") or not end.get("name"):
        raise invalid(f"{field} needs either an id or both type and name", field)
    return create_entity(conn, owner_id, end["type"], end["name"])["id"]


def add_claim(conn: sqlite3.Connection, owner_id: str, *, subject: dict, predicate: str, object: dict,
              claim_type: str, source_id: str, locator: str, predicate_label: str | None = None,
              school: str | None = None, statement: str | None = None, valid_from: str | None = None,
              valid_to: str | None = None, legacy_edge_id: str | None = None,
              recorded_at: str | None = None) -> dict:
    if predicate in ontology.RESERVED_RELATIONS:
        raise invalid(f"{predicate} links private or system records and is not available in the shared "
                      "knowledge graph", "predicate", "namespace_not_supported")
    if predicate not in ontology.RELATIONS:
        raise invalid("Unknown relation; see GET /api/v1/graph/ontology", "predicate", "unknown_relation")
    if claim_type not in ontology.CLAIM_TYPES:
        raise invalid(f"claim_type must be one of {tuple(ontology.CLAIM_TYPES)}", "claim_type")
    if predicate == "ASSOCIATED_WITH" and not (predicate_label or "").strip():
        raise invalid("ASSOCIATED_WITH needs predicate_label: the source's own wording of the link",
                      "predicate_label")
    if not locator.strip():
        raise invalid("locator is required: where in the source this is stated", "locator")
    version_id = _source_version(conn, owner_id, source_id)
    start, end = _date(valid_from, "valid_from"), _date(valid_to, "valid_to")
    if start and end and start > end:
        raise invalid("valid_from must not be after valid_to", "valid_from")
    sid, oid = _resolve_end(conn, owner_id, subject, "subject"), _resolve_end(conn, owner_id, object, "object")
    if sid == oid:
        raise invalid("subject and object must be different entities", "object")
    cid = db.new_id()
    conn.execute(
        "INSERT INTO claims(id,owner_id,subject_id,predicate,predicate_label,object_id,claim_type,school,"
        "statement,source_id,source_version_id,locator,valid_from,valid_to,recorded_at,ontology_version,"
        "legacy_edge_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cid, owner_id, sid, predicate, (predicate_label or "").strip() or None, oid, claim_type,
         (school or "").strip() or None, (statement or "").strip() or None, source_id, version_id,
         locator.strip(), start, end, recorded_at or db.now(), ontology.VERSION, legacy_edge_id))
    db.audit(conn, owner_id, "claim.create", "claim", cid, {"predicate": predicate, "claim_type": claim_type})
    return get_claim(conn, owner_id, cid)


def get_claim(conn: sqlite3.Connection, owner_id: str, claim_id: str) -> dict:
    c = db.one(conn, _CLAIM_SQL + " AND c.id=?", (owner_id, claim_id))
    if not c:
        raise not_found("Claim")
    c = _claim_public(c)
    c["links"] = db.rows(conn, """
        SELECT l.id, l.relation, l.note, l.from_claim_id, l.to_claim_id FROM claim_links l
        WHERE l.owner_id=? AND (l.from_claim_id=? OR l.to_claim_id=?) ORDER BY l.created_at""",
                         (owner_id, claim_id, claim_id))
    return c


def list_claims(conn: sqlite3.Connection, owner_id: str, *, status: str | None = None,
                entity_id: str | None = None, predicate: str | None = None, source_id: str | None = None,
                as_of_recorded: str | None = None, as_of_valid: str | None = None,
                include_superseded: bool = False, limit: int = 500) -> list[dict]:
    """Claims, newest first.

    as_of_recorded: what the system knew at that instant (claims recorded by then and not yet
                    superseded then), regardless of their present status.
    as_of_valid:    only claims whose stated validity covers that date (open ends count as covered).
    """
    sql, args = _CLAIM_SQL, [owner_id]
    known_at = _instant(as_of_recorded, "as_of_recorded")
    if known_at:
        sql += " AND c.recorded_at<=? AND (c.superseded_at IS NULL OR c.superseded_at>?)"
        args += [known_at, known_at]
    elif status:
        sql, args = sql + " AND c.status=?", args + [status]
    elif not include_superseded:
        sql += " AND c.status<>'superseded'"
    valid_on = _date(as_of_valid, "as_of_valid")
    if valid_on:
        sql += " AND (c.valid_from IS NULL OR c.valid_from<=?) AND (c.valid_to IS NULL OR c.valid_to>=?)"
        args += [valid_on, valid_on]
    if entity_id:
        sql, args = sql + " AND (c.subject_id=? OR c.object_id=?)", args + [entity_id, entity_id]
    if predicate:
        sql, args = sql + " AND c.predicate=?", args + [predicate]
    if source_id:
        sql, args = sql + " AND c.source_id=?", args + [source_id]
    rows = db.rows(conn, sql + " ORDER BY c.recorded_at DESC, c.id LIMIT ?", (*args, max(1, min(limit, 1000))))
    return [_claim_public(c) for c in rows]


def review_claim(conn: sqlite3.Connection, owner_id: str, claim_id: str, decision: str,
                 note: str | None) -> dict:
    c = get_claim(conn, owner_id, claim_id)
    if decision not in ("reviewed", "rejected", "candidate"):
        raise invalid("decision must be reviewed, rejected or candidate", "decision")
    if c["status"] == "superseded":
        raise conflict("A superseded claim is history and cannot be re-reviewed", "superseded")
    if decision == "reviewed" and c["source_stale"]:
        raise conflict("The source has a newer version; check the claim against it and supersede the "
                       "claim rather than approving the old locator", "source_stale")
    conn.execute("UPDATE claims SET status=?, reviewed_at=?, review_note=? WHERE id=?",
                 (decision, None if decision == "candidate" else db.now(), (note or "").strip() or None, claim_id))
    db.audit(conn, owner_id, "claim.review", "claim", claim_id, {"decision": decision})
    return get_claim(conn, owner_id, claim_id)


def supersede_claim(conn: sqlite3.Connection, owner_id: str, claim_id: str, **fields) -> dict:
    """Record a corrected claim; the old one is kept and marked superseded at this instant."""
    old = get_claim(conn, owner_id, claim_id)
    if old["status"] == "superseded":
        raise conflict("This claim has already been superseded", "superseded")
    new = add_claim(conn, owner_id, **fields)
    conn.execute("UPDATE claims SET status='superseded', superseded_at=?, superseded_by=? WHERE id=?",
                 (new["recorded_at"], new["id"], claim_id))
    db.audit(conn, owner_id, "claim.supersede", "claim", claim_id, {"by": new["id"]})
    return {**get_claim(conn, owner_id, new["id"]), "supersedes": claim_id}


def delete_claim(conn: sqlite3.Connection, owner_id: str, claim_id: str) -> dict:
    get_claim(conn, owner_id, claim_id)
    conn.execute("DELETE FROM claims WHERE id=?", (claim_id,))
    db.audit(conn, owner_id, "claim.delete", "claim", claim_id)
    return {"deleted": claim_id}


def link_claims(conn: sqlite3.Connection, owner_id: str, from_claim_id: str, to_claim_id: str,
                relation: str, note: str | None) -> dict:
    get_claim(conn, owner_id, from_claim_id)
    get_claim(conn, owner_id, to_claim_id)
    if relation not in ("supports", "contradicts", "derived-from"):
        raise invalid("relation must be supports, contradicts or derived-from", "relation")
    if from_claim_id == to_claim_id:
        raise invalid("A claim cannot be linked to itself", "to_claim_id")
    if db.one(conn, "SELECT 1 AS x FROM claim_links WHERE from_claim_id=? AND to_claim_id=? AND relation=?",
              (from_claim_id, to_claim_id, relation)):
        raise conflict("This link already exists", "duplicate_link")
    lid = db.new_id()
    conn.execute("INSERT INTO claim_links(id,owner_id,from_claim_id,to_claim_id,relation,note,created_at) "
                 "VALUES(?,?,?,?,?,?,?)", (lid, owner_id, from_claim_id, to_claim_id, relation,
                                           (note or "").strip() or None, db.now()))
    db.audit(conn, owner_id, "claim.link", "claim_link", lid, {"relation": relation})
    return {"id": lid, "relation": relation}


# ---- conflicts, traversal, export, consistency ----------------------------

def _brief(c: dict) -> dict:
    return {k: c[k] for k in ("id", "subject", "predicate", "predicate_label", "object", "claim_type",
                              "school", "status", "source_title", "locator", "valid_from", "valid_to")}


def _overlap(a: dict, b: dict) -> bool:
    return (a["valid_from"] or "0000") <= (b["valid_to"] or "9999") and \
           (b["valid_from"] or "0000") <= (a["valid_to"] or "9999")


def conflicts(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Conflicts a reviewer should look at. Nothing is resolved or hidden automatically.

    recorded:  pairs of live claims a person linked as 'contradicts'.
    potential: live claims that give one subject two different objects (or one object two
               subjects) for a relation the ontology marks single-valued, within the same school
               and with overlapping validity. Different schools are NOT a conflict: they are
               listed separately as alternatives.
    """
    live = {c["id"]: c for c in list_claims(conn, owner_id) if c["status"] in LIVE}
    recorded = []
    for l in db.rows(conn, "SELECT * FROM claim_links WHERE owner_id=? AND relation='contradicts' "
                           "ORDER BY created_at", (owner_id,)):
        if l["from_claim_id"] in live and l["to_claim_id"] in live:
            recorded.append({"link_id": l["id"], "note": l["note"],
                             "claims": [_brief(live[l["from_claim_id"]]), _brief(live[l["to_claim_id"]])]})
    potential, alternatives, groups = [], [], {}
    for c in live.values():
        functional = ontology.RELATIONS[c["predicate"]]["functional"]
        if functional:
            anchor = c["subject_id"] if functional == "subject" else c["object_id"]
            groups.setdefault((c["predicate"], functional, anchor), []).append(c)
    for (predicate, functional, _), members in groups.items():
        other = "object_id" if functional == "subject" else "subject_id"
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                if a[other] == b[other] or not _overlap(a, b):
                    continue
                entry = {"relation": predicate, "single_valued_per": functional, "claims": [_brief(a), _brief(b)]}
                (potential if (a["school"] or "") == (b["school"] or "") else alternatives).append(entry)
    return {"recorded": recorded, "potential": potential, "school_alternatives": alternatives,
            "note": "A conflict means two sources (or two readings) disagree. It is listed for review; "
                    "the system does not decide which is right."}


def neighbors(conn: sqlite3.Connection, owner_id: str, entity_id: str, depth: int = 1,
              include_rejected: bool = False) -> dict:
    """Bounded breadth-first walk over live claims, each returned with its provenance."""
    _entity(conn, owner_id, entity_id)
    depth = max(1, min(depth, MAX_DEPTH))
    statuses = LIVE + (("rejected",) if include_rejected else ())
    seen_entities, seen_claims, frontier, out = {entity_id}, set(), [entity_id], []
    truncated = False
    for level in range(1, depth + 1):
        nxt = []
        for eid in frontier:
            for c in list_claims(conn, owner_id, entity_id=eid):
                if c["status"] not in statuses or c["id"] in seen_claims:
                    continue
                if len(out) >= MAX_NEIGHBOR_CLAIMS:
                    truncated = True
                    break
                seen_claims.add(c["id"])
                out.append({**c, "distance": level})
                other = c["object_id"] if c["subject_id"] == eid else c["subject_id"]
                if other not in seen_entities:
                    seen_entities.add(other)
                    nxt.append(other)
        frontier = nxt
    names = {e["id"]: e for e in db.rows(
        conn, f"SELECT id, type, name FROM entities WHERE owner_id=? AND id IN ({','.join('?' * len(seen_entities))})",
        (owner_id, *seen_entities))}
    return {"root": entity_id, "depth": depth, "entities": list(names.values()), "claims": out,
            "truncated": truncated, "budget": {"max_depth": MAX_DEPTH, "max_claims": MAX_NEIGHBOR_CLAIMS}}


def export(conn: sqlite3.Connection, owner_id: str) -> dict:
    entities = [_entity_public(conn, e) for e in db.rows(
        conn, "SELECT * FROM entities WHERE owner_id=? ORDER BY type, name", (owner_id,))]
    db.audit(conn, owner_id, "graph.export", "graph", None, {"entities": len(entities)})
    return {"ontology": ontology.describe(), "exported_at": db.now(), "entities": entities,
            "claims": list_claims(conn, owner_id, include_superseded=True, limit=1000),
            "claim_links": db.rows(conn, "SELECT id, from_claim_id, to_claim_id, relation, note, created_at "
                                         "FROM claim_links WHERE owner_id=? ORDER BY created_at", (owner_id,)),
            "note": "Claims record what sources state; status shows review, not truth."}


def consistency(conn: sqlite3.Connection, owner_id: str) -> dict:
    checks = {
        "claims_citing_missing_source_version": """
            SELECT COUNT(*) FROM claims c WHERE c.owner_id=? AND NOT EXISTS(
              SELECT 1 FROM source_versions v WHERE v.id=c.source_version_id AND v.source_id=c.source_id)""",
        "claims_using_another_owners_entity": """
            SELECT COUNT(*) FROM claims c JOIN entities e ON e.id IN (c.subject_id, c.object_id)
            WHERE c.owner_id=? AND e.owner_id<>c.owner_id""",
        "claims_citing_another_owners_source": """
            SELECT COUNT(*) FROM claims c JOIN sources s ON s.id=c.source_id
            WHERE c.owner_id=? AND s.owner_id<>c.owner_id""",
        "claims_attached_to_merged_entity": """
            SELECT COUNT(*) FROM claims c JOIN entities e ON e.id IN (c.subject_id, c.object_id)
            WHERE c.owner_id=? AND e.merged_into IS NOT NULL""",
        "superseded_without_successor": """
            SELECT COUNT(*) FROM claims c WHERE c.owner_id=? AND c.status='superseded'
              AND (c.superseded_at IS NULL)""",
        "unknown_relation_or_type": None,
    }
    out = {name: conn.execute(sql, (owner_id,)).fetchone()[0] for name, sql in checks.items() if sql}
    out["unknown_relation_or_type"] = sum(
        1 for c in conn.execute("SELECT predicate FROM claims WHERE owner_id=?", (owner_id,))
        if c[0] not in ontology.RELATIONS) + sum(
        1 for e in conn.execute("SELECT type FROM entities WHERE owner_id=?", (owner_id,))
        if e[0] not in ontology.KNOWLEDGE_ENTITY_TYPES)
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t} WHERE owner_id=?", (owner_id,)).fetchone()[0]
              for t in ("entities", "claims", "claim_links")}
    stale = sum(c["source_stale"] for c in list_claims(conn, owner_id) if c["status"] in LIVE)
    return {"consistent": not any(out.values()), "problems": out, "counts": counts,
            "live_claims_citing_an_older_source_version": stale, "ontology_version": ontology.VERSION}


# ---- compatibility with the v0.2 free-text edge API -----------------------

def add_edge(conn: sqlite3.Connection, owner_id: str, source_id: str, subject: str,
             predicate: str, object_: str, locator: str) -> dict:
    c = add_claim(conn, owner_id, subject={"type": "Concept", "name": subject}, predicate="ASSOCIATED_WITH",
                  predicate_label=predicate, object={"type": "Concept", "name": object_},
                  claim_type="traditional-interpretation", source_id=source_id, locator=locator)
    return {"id": c["id"], "status": c["status"]}


def list_edges(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return [{"id": c["id"], "source_id": c["source_id"], "source_title": c["source_title"],
             "subject": c["subject"], "predicate": c["predicate_label"] or c["predicate"],
             "object": c["object"], "locator": c["locator"], "status": c["status"],
             "recorded_at": c["recorded_at"]} for c in list_claims(conn, owner_id)]


def delete_edge(conn: sqlite3.Connection, owner_id: str, edge_id: str) -> dict:
    try:
        return delete_claim(conn, owner_id, edge_id)
    except Exception as exc:
        if getattr(exc, "code", None) == "not_found":
            raise not_found("Graph edge") from exc
        raise


def migrate_legacy_edges(conn: sqlite3.Connection) -> int:
    """Copy rows of the old `graph_edges` table into claims, once each. The old rows are kept."""
    rows = db.rows(conn, """SELECT g.* FROM graph_edges g
                            WHERE NOT EXISTS(SELECT 1 FROM claims c WHERE c.legacy_edge_id=g.id)""")
    for g in rows:
        if canonical_key(g["subject"]) == canonical_key(g["object"]):
            continue  # a link from a thing to itself carries no information; the old row stays
        c = add_claim(conn, g["owner_id"], subject={"type": "Concept", "name": g["subject"]},
                      predicate="ASSOCIATED_WITH", predicate_label=g["predicate"],
                      object={"type": "Concept", "name": g["object"]},
                      claim_type="traditional-interpretation", source_id=g["source_id"],
                      locator=g["locator"], legacy_edge_id=g["id"], recorded_at=g["recorded_at"])
        if g["status"] in ("reviewed", "rejected"):
            conn.execute("UPDATE claims SET status=? WHERE id=?", (g["status"], c["id"]))
    return len(rows)
