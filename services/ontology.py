"""Versioned ontology for the knowledge graph.

The ontology is data in code: changing it means adding a new version here, and
every claim records the version it was entered under. Entity and relation
names follow MASTER_SPEC section 10.

A relation only says what kind of link a SOURCE states between two entities.
It never asserts that the link is true, and no relation here means "causes".
"""
from __future__ import annotations

VERSION = 1

# Entity types usable in the shared knowledge namespace.
KNOWLEDGE_ENTITY_TYPES = (
    "Concept", "Graha", "Rashi", "Bhava", "Nakshatra", "Pada", "Lagna", "Ayanamsha", "HouseConvention",
    "Varga", "Dasha", "Transit", "Karaka", "Aspect", "Yoga", "Dosha", "Strength", "Formula", "Rule",
    "Condition", "Exception", "School", "Text", "Passage", "Translation", "Value", "Study", "Evidence",
    "Hypothesis", "Experiment",
)
# Types that describe a private person or the system's own runs. They are part of the ontology
# but live in other tables (personas, forecasts, ...); they cannot be created as graph entities,
# so private facts can never be reached by walking the shared knowledge graph.
RESERVED_ENTITY_TYPES = (
    "Persona", "Fact", "LifeEvent", "Goal", "Forecast", "Outcome", "Agent", "ModelVersion",
    "KnowledgeSnapshot", "SourceVersion", "Claim",
)
ENTITY_TYPES = KNOWLEDGE_ENTITY_TYPES + RESERVED_ENTITY_TYPES

CLAIM_TYPES = {
    "calculation-definition": "A definition or formula used in calculation, as stated by the source",
    "traditional-interpretation": "A historically documented belief or symbolic association",
    "commentary": "A later author's explanation of another text",
    "empirical-finding": "A result reported by a study, with its own scope and limits",
    "hypothesis": "An untested proposal",
}

# functional: "subject" means one subject should have a single object for this relation
# (within one school); "object" means one object should have a single subject. Two live claims
# that break this are listed as a potential conflict for a reviewer; nothing is auto-resolved.
RELATIONS: dict[str, dict] = {
    "ASSOCIATED_WITH": {"description": "The source associates the two; wording kept in predicate_label",
                        "functional": None},
    "DEFINED_AS": {"description": "The source defines the subject as the object (a value or convention)",
                   "functional": "subject"},
    "RULES": {"description": "The source names the subject as lord/ruler of the object",
              "functional": "object"},
    "OCCUPIES": {"description": "Placement of one element in another", "functional": None},
    "ASPECTS": {"description": "The source says the subject aspects the object", "functional": None},
    "CONTAINS": {"description": "The subject contains the object as a part", "functional": None},
    "REQUIRES": {"description": "The subject (a rule, yoga, formula) requires the object", "functional": None},
    "HAS_EXCEPTION": {"description": "The object is an exception or cancellation of the subject",
                      "functional": None},
    "DERIVED_FROM": {"description": "The subject is derived from the object", "functional": None},
    "APPLIES_TO": {"description": "The subject applies to the object", "functional": None},
    "DEPENDS_ON": {"description": "The subject depends on the object", "functional": None},
    "USES_RULE": {"description": "The subject uses the object rule", "functional": None},
    "SUPPORTS": {"description": "The subject (evidence, study) supports the object", "functional": None},
    "CONTRADICTS": {"description": "The subject contradicts the object", "functional": None},
    "VALIDATES_CALCULATION": {"description": "The subject checks a calculation of the object",
                              "functional": None},
    "TESTED_BY": {"description": "The subject hypothesis is tested by the object experiment",
                  "functional": None},
    "SUPERSEDES": {"description": "The subject replaces the object", "functional": None},
}
# Listed in the spec but only meaningful for private or run-level records, which are not graph
# entities here: EXPERIENCED, HAS_CHART, HAS_GOAL, BASED_ON, GENERATED_BY, RESOLVED_BY, EVALUATED_ON.
RESERVED_RELATIONS = ("EXPERIENCED", "HAS_CHART", "HAS_GOAL", "BASED_ON", "GENERATED_BY", "RESOLVED_BY",
                      "EVALUATED_ON")


def describe() -> dict:
    return {"version": VERSION, "entity_types": list(KNOWLEDGE_ENTITY_TYPES),
            "reserved_entity_types": list(RESERVED_ENTITY_TYPES), "claim_types": CLAIM_TYPES,
            "relations": RELATIONS, "reserved_relations": list(RESERVED_RELATIONS),
            "note": "A relation records what a source states. It is not a statement of truth or cause."}
