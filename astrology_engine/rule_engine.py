"""Deterministic rule evaluation over a calculated chart.

A rule condition is a small JSON tree. Inner nodes are logical operators,
leaves are predicates from a fixed whitelist; there is no way to call code,
name a function or reach outside the chart facts.

    {"op": "all", "args": [
        {"pred": "graha_in_house", "graha": "Guru", "houses": [1, 4, 7, 10], "from": "Chandra"},
        {"op": "not", "args": [{"pred": "graha_dignity", "graha": "Guru", "dignity": "debilitated"}]}]}

Three-valued logic (Kleene): every node is "true", "false" or "unknown".
A predicate is "unknown" when the chart cannot answer it - for example a
house-based test when the stated birth-time uncertainty moves the Lagna into
another sign. Missing knowledge is never treated as "false".

    all: false if any child is false; else unknown if any is unknown; else true
    any: true  if any child is true;  else unknown if any is unknown; else false
    not: swaps true/false, keeps unknown

Every evaluation returns a trace: for each node its value, the chart facts it
used and, when unknown, why.

This module only decides whether stated conditions hold in a chart. Whether a
rule means anything for a person's life is outside its scope.
"""
from __future__ import annotations

from astronomy_engine import ephemeris

from .constants import EXALTATION, GRAHA_DRISHTI, NAKSHATRAS, OWN_SIGNS, RASHIS, SIGN_LORDS
from .vargas import VARGAS, varga_sign

TRUE, FALSE, UNKNOWN = "true", "false", "unknown"
GRAHAS = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu"]
CHARTS = [f"D{n}" for n in sorted(VARGAS)]
DIGNITIES = ("exalted", "debilitated", "own")
MAX_DEPTH, MAX_NODES = 8, 200

# name -> {argument: kind}. Kinds: graha, grahas, signs, houses, chart, ref, dignity, nakshatras, rule.
PREDICATES: dict[str, dict] = {
    "graha_in_sign": {"args": {"graha": "graha", "signs": "signs", "chart": "chart?"},
                      "doc": "The graha occupies one of the listed signs in the chart"},
    "graha_in_house": {"args": {"graha": "graha", "houses": "houses", "from": "ref?", "chart": "chart?"},
                       "doc": "Whole-sign house of the graha counted from the Lagna (default) or from another graha"},
    "grahas_conjunct": {"args": {"grahas": "grahas", "chart": "chart?"},
                        "doc": "All listed grahas occupy the same sign"},
    "graha_dignity": {"args": {"graha": "graha", "dignity": "dignity"},
                      "doc": "Sign-level dignity in D1: exalted, debilitated or own sign (not assigned for Rahu/Ketu)"},
    "graha_retrograde": {"args": {"graha": "graha"}, "doc": "The graha is retrograde (not defined for Rahu/Ketu)"},
    "house_lord_in_house": {"args": {"house": "house", "in_houses": "houses", "chart": "chart?"},
                            "doc": "The lord of the sign in a house (from Lagna) occupies one of the listed houses"},
    "lagna_in_sign": {"args": {"signs": "signs", "chart": "chart?"}, "doc": "The Lagna is in one of the listed signs"},
    "moon_nakshatra_in": {"args": {"nakshatras": "nakshatras"}, "doc": "The Moon's nakshatra is one of those listed"},
    "graha_aspects_graha": {"args": {"graha": "graha", "target": "graha", "chart": "chart?"},
                            "doc": "Parashari full sign aspect from one graha onto another (7th for all; Mangala 4/8, "
                                   "Guru 5/9, Shani 3/10). Not assigned for Rahu/Ketu as the aspecting graha"},
    "graha_aspects_house": {"args": {"graha": "graha", "houses": "houses", "chart": "chart?"},
                            "doc": "The graha's Parashari full aspect falls on one of the listed houses from the Lagna"},
    "graha_degree_between": {"args": {"graha": "graha", "from_degree": "degree", "to_degree": "degree"},
                             "doc": "The graha's degree within its D1 sign is at least from_degree and below to_degree "
                                    "(for source-specific ranges such as moolatrikona portions)"},
    "grahas_within_degrees": {"args": {"grahas": "pair", "orb": "orb"},
                              "doc": "The two grahas are no more than `orb` degrees apart in longitude "
                                     "(for source-specific orbs such as combustion or close conjunction)"},
    "rule_ref": {"args": {"rule": "rule"}, "doc": "Another rule's outcome: present = true, absent or cancelled = false"},
}


class RuleError(ValueError):
    """The rule tree is not valid. `path` says where."""

    def __init__(self, message: str, path: str = "condition") -> None:
        super().__init__(f"{path}: {message}")
        self.path = path


# ---- validation -----------------------------------------------------------

def _check_arg(kind: str, value, path: str) -> None:
    optional = kind.endswith("?")
    kind = kind.rstrip("?")
    if value is None:
        if optional:
            return
        raise RuleError("required argument is missing", path)
    if kind == "graha" and value not in GRAHAS:
        raise RuleError(f"unknown graha {value!r}; use one of {GRAHAS}", path)
    if kind == "ref" and value != "lagna" and value not in GRAHAS:
        raise RuleError("must be 'lagna' or a graha name", path)
    if kind == "chart" and value not in CHARTS:
        raise RuleError(f"unknown chart {value!r}; use one of {CHARTS}", path)
    if kind == "dignity" and value not in DIGNITIES:
        raise RuleError(f"must be one of {DIGNITIES}", path)
    if kind in ("degree", "orb"):
        lo, hi = (0, 30) if kind == "degree" else (0, 180)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi or \
                (kind == "orb" and value == 0):
            raise RuleError(f"must be a number {'from 0 to 30' if kind == 'degree' else 'above 0 and at most 180'}", path)
        return
    if kind == "pair":
        if not isinstance(value, list) or len(value) != 2 or value[0] == value[1] or \
                any(v not in GRAHAS for v in value):
            raise RuleError("must be exactly two different grahas", path)
        return
    if kind == "house" and not (isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 12):
        raise RuleError("must be a house number 1-12", path)
    if kind in ("houses", "signs", "grahas", "nakshatras"):
        if not isinstance(value, list) or not value:
            raise RuleError("must be a non-empty list", path)
        if len(set(map(str, value))) != len(value):
            raise RuleError("contains duplicates", path)
        allowed = {"signs": RASHIS, "grahas": GRAHAS, "nakshatras": NAKSHATRAS}.get(kind)
        for v in value:
            if kind == "houses":
                if not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 12):
                    raise RuleError("houses must be numbers 1-12", path)
            elif v not in allowed:
                raise RuleError(f"unknown value {v!r}", path)
        if kind == "grahas" and len(value) < 2:
            raise RuleError("needs at least two grahas", path)
    if kind == "rule" and not (isinstance(value, str) and value.strip()):
        raise RuleError("must be a rule key", path)


def validate(node, path: str = "condition", depth: int = 1, counter: list | None = None) -> None:
    """Raise RuleError unless ``node`` is a well-formed tree of whitelisted operators and predicates."""
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if counter[0] > MAX_NODES:
        raise RuleError(f"more than {MAX_NODES} nodes", path)
    if depth > MAX_DEPTH:
        raise RuleError(f"nested deeper than {MAX_DEPTH} levels", path)
    if not isinstance(node, dict):
        raise RuleError("every node must be an object", path)
    if ("op" in node) == ("pred" in node):
        raise RuleError("a node needs exactly one of 'op' or 'pred'", path)
    if "op" in node:
        if set(node) - {"op", "args"}:
            raise RuleError(f"unexpected keys {sorted(set(node) - {'op', 'args'})}", path)
        if node["op"] not in ("all", "any", "not"):
            raise RuleError(f"unknown operator {node['op']!r}; use all, any or not", path)
        args = node.get("args")
        if not isinstance(args, list):
            raise RuleError("'args' must be a list", path)
        if node["op"] == "not" and len(args) != 1:
            raise RuleError("'not' takes exactly one argument", path)
        for i, child in enumerate(args):
            validate(child, f"{path}.{node['op']}[{i}]", depth + 1, counter)
        return
    name = node["pred"]
    if name not in PREDICATES:
        raise RuleError(f"unknown predicate {name!r}; see the rule vocabulary", path)
    spec = PREDICATES[name]["args"]
    extra = set(node) - {"pred"} - set(spec)
    if extra:
        raise RuleError(f"unexpected arguments {sorted(extra)} for {name}", path)
    for arg, kind in spec.items():
        _check_arg(kind, node.get(arg), f"{path}.{name}.{arg}")
    if name == "graha_aspects_graha" and node["graha"] == node["target"]:
        raise RuleError("a graha cannot aspect itself", f"{path}.{name}.target")
    if name == "graha_degree_between" and node["from_degree"] >= node["to_degree"]:
        raise RuleError("from_degree must be below to_degree", f"{path}.{name}.from_degree")


def is_empty(node) -> bool:
    """True when the tree contains no predicate at all (e.g. {"op": "all", "args": []})."""
    if "pred" in node:
        return False
    return all(is_empty(c) for c in node.get("args", []))


def referenced_rules(node) -> set[str]:
    if "pred" in node:
        return {node["rule"]} if node["pred"] == "rule_ref" else set()
    return set().union(*[referenced_rules(c) for c in node.get("args", [])]) if node.get("args") else set()


# ---- chart facts ----------------------------------------------------------

def chart_facts(kundali: dict) -> dict:
    """Sign placements for every chart, with None wherever the stated birth-time uncertainty
    changes the answer. Stability is checked at the earliest, stated and latest times."""
    inp, settings = kundali["input"], kundali["settings"]
    minutes = kundali["birth_time_sensitivity"].get("uncertainty_minutes") or 0
    jd, delta = inp["julian_day_ut"], minutes / 1440.0
    times = [jd] if not minutes else [jd - delta, jd, jd + delta]
    samples = []
    for t in times:
        pos = ephemeris.sidereal_positions(t, settings["ayanamsha"], settings["node_type"])
        lagna = ephemeris.sidereal_ascendant(t, inp["latitude"], inp["longitude"], settings["ayanamsha"])
        samples.append(({p.name: p.longitude for p in pos}, lagna,
                        {p.name: p.retrograde for p in pos if p.name not in ("Rahu", "Ketu")}))

    def stable(values: list):
        return values[len(values) // 2] if len(set(values)) == 1 else None

    charts = {}
    for n in sorted(VARGAS):
        charts[f"D{n}"] = {
            "lagna": stable([varga_sign(n, s[1]) for s in samples]),
            "placements": {g: stable([varga_sign(n, s[0][g]) for s in samples]) for g in GRAHAS},
        }
    return {
        "charts": charts,
        "longitudes": [dict(s[0]) for s in samples],
        "retrograde": {g: stable([s[2][g] for s in samples]) for g in GRAHAS if g not in ("Rahu", "Ketu")},
        "moon_nakshatra": stable([int(s[0]["Chandra"] * 27.0 / 360.0) % 27 for s in samples]),
        "uncertainty_minutes": minutes,
        "stability_check": "exact time assumed" if not minutes else
                           f"values must agree at -{minutes:g}, 0 and +{minutes:g} minutes",
    }


# ---- evaluation -----------------------------------------------------------

def _leaf(node: dict, value: str, used: dict, reason: str | None = None) -> dict:
    out = {"pred": node["pred"], "args": {k: v for k, v in node.items() if k != "pred"},
           "value": value, "used": used}
    if reason:
        out["reason"] = reason
    return out


def _unstable(what: str, facts: dict) -> str:
    return f"{what} changes within the stated birth-time uncertainty of ±{facts['uncertainty_minutes']:g} minutes"


def _predicate(node: dict, facts: dict, resolve_rule) -> dict:
    name = node["pred"]
    chart_name = node.get("chart") or "D1"
    chart = facts["charts"][chart_name]
    sign_of = chart["placements"]

    def need(graha: str):
        s = sign_of[graha]
        return s, (None if s is not None else _unstable(f"{graha}'s sign in {chart_name}", facts))

    if name == "graha_in_sign":
        s, why = need(node["graha"])
        if s is None:
            return _leaf(node, UNKNOWN, {}, why)
        return _leaf(node, TRUE if RASHIS[s] in node["signs"] else FALSE, {node["graha"]: RASHIS[s]})

    if name == "graha_in_house":
        ref_name = node.get("from") or "lagna"
        s, why = need(node["graha"])
        ref = chart["lagna"] if ref_name == "lagna" else sign_of[ref_name]
        if s is None or ref is None:
            return _leaf(node, UNKNOWN, {}, why or _unstable(
                f"the {'Lagna' if ref_name == 'lagna' else ref_name + chr(39) + 's sign'} in {chart_name}", facts))
        house = (s - ref) % 12 + 1
        return _leaf(node, TRUE if house in node["houses"] else FALSE,
                     {node["graha"]: RASHIS[s], ref_name: RASHIS[ref], "house": house})

    if name == "grahas_conjunct":
        signs = {g: sign_of[g] for g in node["grahas"]}
        known = {g: s for g, s in signs.items() if s is not None}
        if len(set(known.values())) > 1:  # two stable grahas already differ: false whatever the rest do
            return _leaf(node, FALSE, {g: RASHIS[s] for g, s in known.items()})
        if len(known) < len(signs):
            missing = [g for g in signs if g not in known]
            return _leaf(node, UNKNOWN, {g: RASHIS[s] for g, s in known.items()},
                         _unstable(f"the sign of {', '.join(missing)} in {chart_name}", facts))
        return _leaf(node, TRUE, {g: RASHIS[s] for g, s in known.items()})

    if name == "graha_dignity":
        graha = node["graha"]
        if graha not in EXALTATION:
            return _leaf(node, UNKNOWN, {}, f"dignity of {graha} differs between schools and is not assigned")
        s = facts["charts"]["D1"]["placements"][graha]
        if s is None:
            return _leaf(node, UNKNOWN, {}, _unstable(f"{graha}'s sign in D1", facts))
        actual = ("exalted" if s == EXALTATION[graha] else "debilitated" if s == (EXALTATION[graha] + 6) % 12
                  else "own" if s in OWN_SIGNS[graha] else "none")
        return _leaf(node, TRUE if actual == node["dignity"] else FALSE,
                     {graha: RASHIS[s], "dignity": actual, "level": "sign only"})

    if name == "graha_retrograde":
        graha = node["graha"]
        if graha not in facts["retrograde"]:
            return _leaf(node, UNKNOWN, {}, "retrograde is not defined for the lunar nodes here")
        r = facts["retrograde"][graha]
        if r is None:
            return _leaf(node, UNKNOWN, {}, _unstable(f"{graha}'s direction of motion", facts))
        return _leaf(node, TRUE if r else FALSE, {graha: "retrograde" if r else "direct"})

    if name == "house_lord_in_house":
        lagna = chart["lagna"]
        if lagna is None:
            return _leaf(node, UNKNOWN, {}, _unstable(f"the Lagna in {chart_name}", facts))
        sign = (lagna + node["house"] - 1) % 12
        lord = SIGN_LORDS[sign]
        s, why = need(lord)
        if s is None:
            return _leaf(node, UNKNOWN, {"lord": lord}, why)
        house = (s - lagna) % 12 + 1
        return _leaf(node, TRUE if house in node["in_houses"] else FALSE,
                     {"lagna": RASHIS[lagna], f"house {node['house']}": RASHIS[sign], "lord": lord, "lord_house": house})

    if name == "lagna_in_sign":
        lagna = chart["lagna"]
        if lagna is None:
            return _leaf(node, UNKNOWN, {}, _unstable(f"the Lagna in {chart_name}", facts))
        return _leaf(node, TRUE if RASHIS[lagna] in node["signs"] else FALSE, {"lagna": RASHIS[lagna]})

    if name == "moon_nakshatra_in":
        nak = facts["moon_nakshatra"]
        if nak is None:
            return _leaf(node, UNKNOWN, {}, _unstable("the Moon's nakshatra", facts))
        return _leaf(node, TRUE if NAKSHATRAS[nak] in node["nakshatras"] else FALSE, {"Chandra": NAKSHATRAS[nak]})

    if name in ("graha_aspects_graha", "graha_aspects_house"):
        graha = node["graha"]
        if graha not in GRAHA_DRISHTI:
            return _leaf(node, UNKNOWN, {}, f"aspects of {graha} are stated differently by different authors "
                                            "and are not assigned")
        s, why = need(graha)
        if s is None:
            return _leaf(node, UNKNOWN, {}, why)
        aspected = sorted((s + h - 1) % 12 for h in GRAHA_DRISHTI[graha])
        used = {graha: RASHIS[s], "aspects_signs": [RASHIS[x] for x in aspected]}
        if name == "graha_aspects_graha":
            t, why_t = need(node["target"])
            if t is None:
                return _leaf(node, UNKNOWN, used, why_t)
            return _leaf(node, TRUE if t in aspected else FALSE, {**used, node["target"]: RASHIS[t]})
        lagna = chart["lagna"]
        if lagna is None:
            return _leaf(node, UNKNOWN, used, _unstable(f"the Lagna in {chart_name}", facts))
        houses = sorted((x - lagna) % 12 + 1 for x in aspected)
        return _leaf(node, TRUE if set(houses) & set(node["houses"]) else FALSE,
                     {**used, "lagna": RASHIS[lagna], "aspects_houses": houses})

    if name in ("graha_degree_between", "grahas_within_degrees"):
        # Degree tests are made at every sampled time; they count as decided only if all agree.
        results, shown = [], None
        for sample in facts["longitudes"]:
            if name == "graha_degree_between":
                deg = sample[node["graha"]] % 30.0
                results.append(node["from_degree"] <= deg < node["to_degree"])
                value_now = round(deg, 4)
            else:
                a, b = node["grahas"]
                sep = abs((sample[a] - sample[b] + 180.0) % 360.0 - 180.0)
                results.append(sep <= node["orb"])
                value_now = round(sep, 4)
            shown = value_now if len(facts["longitudes"]) == 1 or sample is facts["longitudes"][len(facts["longitudes"]) // 2] else shown
        key = "degree_in_sign" if name == "graha_degree_between" else "separation_degrees"
        if len(set(results)) > 1:
            return _leaf(node, UNKNOWN, {key: shown}, _unstable("this degree test", facts))
        return _leaf(node, TRUE if results[0] else FALSE, {key: shown})

    # rule_ref
    outcome, reason = resolve_rule(node["rule"])
    value = {"present": TRUE, "absent": FALSE, "cancelled": FALSE}.get(outcome, UNKNOWN)
    return _leaf(node, value, {"rule": node["rule"], "outcome": outcome}, reason if value == UNKNOWN else None)


def evaluate_node(node: dict, facts: dict, resolve_rule) -> dict:
    if "pred" in node:
        return _predicate(node, facts, resolve_rule)
    children = [evaluate_node(c, facts, resolve_rule) for c in node["args"]]
    values = [c["value"] for c in children]
    op = node["op"]
    if op == "not":
        value = {TRUE: FALSE, FALSE: TRUE, UNKNOWN: UNKNOWN}[values[0]]
    elif not values:
        return {"op": op, "value": UNKNOWN, "children": [], "reason": "empty condition list: nothing to test"}
    elif op == "all":
        value = FALSE if FALSE in values else UNKNOWN if UNKNOWN in values else TRUE
    else:
        value = TRUE if TRUE in values else UNKNOWN if UNKNOWN in values else FALSE
    return {"op": op, "value": value, "children": children}


def evaluate_rule(condition: dict, exceptions: list[dict], facts: dict, resolve_rule) -> dict:
    """Outcome of one rule version.

    present        conditions hold and no exception applies
    cancelled      conditions hold but a listed exception applies
    absent         conditions do not hold
    indeterminate  the chart cannot decide (a condition, or an exception that would matter, is unknown)
    """
    cond = evaluate_node(condition, facts, resolve_rule)
    traces = []
    if cond["value"] == TRUE:
        for ex in exceptions:
            t = evaluate_node(ex["condition"], facts, resolve_rule)
            traces.append({"label": ex["label"], "value": t["value"], "trace": t})
    fired = [t["label"] for t in traces if t["value"] == TRUE]
    open_ = [t["label"] for t in traces if t["value"] == UNKNOWN]
    if cond["value"] == FALSE:
        outcome = "absent"
    elif cond["value"] == UNKNOWN:
        outcome = "indeterminate"
    elif fired:
        outcome = "cancelled"
    elif open_:
        outcome = "indeterminate"
    else:
        outcome = "present"
    return {"outcome": outcome, "condition_value": cond["value"], "condition_trace": cond,
            "exceptions": traces, "exceptions_applied": fired, "exceptions_undecided": open_}


def unknown_reasons(trace: dict) -> list[str]:
    """Every distinct reason an evaluation tree gave for an unknown value."""
    out = []
    if trace.get("reason") and trace["value"] == UNKNOWN:
        out.append(trace["reason"])
    for child in trace.get("children", []):
        for r in unknown_reasons(child):
            if r not in out:
                out.append(r)
    return out
