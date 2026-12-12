"""Group backtest: the personal backtest's fixed rule, pooled over every persona who agreed to research use,
with a shuffled-birth control.

Who is included: personas with an active 'research_participation' consent, birth data in their latest version,
and life events that are current (not superseded or retracted), not disputed, dated to the day, and in a domain
the rule covers. Each event is mapped to a backtest domain (career and business -> career, finance -> money,
relationships -> marriage, education, property, travel-relocation -> travel, wellness-habits -> health).

Statistic: total fits H across all events, against the expected total E = sum of each event's chance share
(computed exactly from that person's dasha dates). The exact one-sided p-value comes from the Poisson-binomial
distribution of H under "no effect".

Shuffled-birth control: the events of each person are scored against another person's chart (a random
derangement), many times. A real effect tied to the right chart should make the true excess (H - E) larger than
almost all shuffled excesses; an artefact of the method (for example, events clustering at ages when certain
periods are common) would show up in the shuffles too. The control's p-value is the share of shuffles whose excess
is at least the true one.
"""
from __future__ import annotations

import json
import random
from datetime import date, datetime, time, timezone

from core import db
from core.errors import invalid
from services import backtest as BT
from services import charts

DOMAIN_MAP = {"career": "career", "business": "career", "finance": "money", "relationships": "marriage", "education": "education",
              "property": "property", "travel-relocation": "travel", "wellness-habits": "health"}
MIN_EVENTS, MIN_PEOPLE = 20, 2


def poisson_binomial_tail(k: int, ps: list[float]) -> float:
    """P(sum of independent Bernoulli(p_i) >= k), exact by dynamic programming."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for i, v in enumerate(dist):
            nxt[i] += v * (1 - p)
            nxt[i + 1] += v * p
        dist = nxt
    return min(1.0, sum(dist[k:])) if k < len(dist) else 0.0


class _Person:
    def __init__(self, pid: str, birth: dict, today: date):
        self.pid = pid
        self.birth = birth
        natal = charts.calculate(birth)
        self.from_lagna = natal["birth_time_confidence"]["lagna"] == "reliable"
        self.ads = BT._antardashas(natal)
        born = birth["birth_date"]
        self.start = datetime(born.year + 16, born.month, min(born.day, 28), tzinfo=timezone.utc)
        self.end = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
        self.linked = {d: BT.linked_grahas(natal, BT.DOMAINS[d], self.from_lagna) for d in set(DOMAIN_MAP.values())}
        span = (self.end - self.start).total_seconds()
        self.share = {d: (sum(((min(b, self.end) - max(a, self.start)).total_seconds() for a, b, _, lord in self.ads
                                if lord in L and b > self.start and a < self.end), 0.0) / span if span > 0 else 0.0)
                      for d, L in self.linked.items()}

    def score(self, on: date, domain: str) -> tuple[bool, float] | None:
        t = datetime(on.year, on.month, on.day, 12, tzinfo=timezone.utc)
        if not (self.start <= t < self.end):
            return None
        lord = next((a for a0, b0, _, a in self.ads if a0 <= t < b0), None)
        return lord in self.linked[domain], self.share[domain]


def _birth(data: dict) -> dict | None:
    b = (data or {}).get("birth")
    if not b or not b.get("birth_date") or b.get("latitude") is None:
        return None
    acc = b.get("birth_time_accuracy") or ("exact" if b.get("birth_time") else "unknown")
    return {"birth_date": date.fromisoformat(b["birth_date"]), "birth_time": time.fromisoformat(b.get("birth_time") or "12:00:00"),
            "timezone": b.get("timezone") or "Asia/Kolkata", "latitude": float(b["latitude"]), "longitude": float(b["longitude"]),
            "fold": b.get("fold"), "ayanamsha": b.get("ayanamsha") or "lahiri", "node_type": b.get("node_type") or "mean",
            "birth_time_uncertainty_minutes": 0, "birth_time_accuracy": acc}


def collect(conn, owner_id: str) -> tuple[list[tuple[str, dict, list[tuple[date, str]]]], dict]:
    skipped = {"no_research_consent": 0, "no_birth_data": 0, "no_usable_events": 0}
    people = []
    for p in db.rows(conn, "SELECT id FROM personas WHERE owner_id=?", (owner_id,)):
        pid = p["id"]
        if not db.one(conn, "SELECT 1 AS x FROM consents WHERE persona_id=? AND purpose='research_participation' AND revoked_at IS NULL", (pid,)):
            skipped["no_research_consent"] += 1
            continue
        v = db.one(conn, "SELECT data FROM persona_versions WHERE persona_id=? ORDER BY version_no DESC LIMIT 1", (pid,))
        birth = _birth(json.loads(v["data"])) if v else None
        if not birth:
            skipped["no_birth_data"] += 1
            continue
        evs = [(date.fromisoformat(r["date_start"][:10]), DOMAIN_MAP[r["domain"]]) for r in db.rows(
            conn, "SELECT domain, date_start FROM life_events WHERE persona_id=? AND superseded_at IS NULL AND retraction_reason IS NULL "
                  "AND evidence_state != 'disputed' AND date_precision='day' AND date_start IS NOT NULL", (pid,))
            if r["domain"] in DOMAIN_MAP]
        if not evs:
            skipped["no_usable_events"] += 1
            continue
        people.append((pid, birth, evs))
    return people, skipped


def analyse(people: list[tuple[str, dict, list[tuple[date, str]]]], today: date, shuffles: int = 200, seed: int = 1) -> dict:
    persons = [(_Person(pid, birth, today), evs) for pid, birth, evs in people]
    fits, ps, by_domain = 0, [], {}
    for person, evs in persons:
        for on, dom in evs:
            s = person.score(on, dom)
            if s is None:
                continue
            fits += s[0]
            ps.append(s[1])
            d = by_domain.setdefault(dom, {"events": 0, "fits": 0, "expected": 0.0})
            d["events"] += 1
            d["fits"] += s[0]
            d["expected"] += s[1]
    n, expected = len(ps), sum(ps)
    out = {"people": len(persons), "events": n, "fits": fits, "expected_by_chance": round(expected, 2),
           "excess": round(fits - expected, 2), "p_value": round(poisson_binomial_tail(fits, ps), 4) if n else None,
           "by_domain": {k: {**v, "expected": round(v["expected"], 2)} for k, v in by_domain.items()}}
    if len(persons) >= MIN_PEOPLE and n:
        rng = random.Random(seed)
        true_excess, beat = fits - expected, 0
        for _ in range(shuffles):
            order = list(range(len(persons)))
            while True:
                rng.shuffle(order)
                if all(i != j for i, j in enumerate(order)):
                    break
            f = e = 0.0
            for i, (_, evs) in enumerate(persons):
                target = persons[order[i]][0]
                for on, dom in evs:
                    s = target.score(on, dom)
                    if s is not None:
                        f += s[0]
                        e += s[1]
            beat += (f - e) >= true_excess
        out["shuffled_control"] = {"shuffles": shuffles, "p_value": round((beat + 1) / (shuffles + 1), 4), "seed": seed}
    enough = n >= MIN_EVENTS and len(persons) >= MIN_PEOPLE
    if not enough:
        out["verdict"] = f"not enough data (need at least {MIN_EVENTS} usable events from {MIN_PEOPLE} or more people)"
    elif out["p_value"] < 0.05 and out["shuffled_control"]["p_value"] < 0.05:
        out["verdict"] = "fits exceed chance and the shuffled-birth control (both p < 0.05); replicate on new data before trusting it"
    elif out["p_value"] < 0.05:
        out["verdict"] = "fits exceed chance but not the shuffled-birth control: likely an artefact, not tied to the right chart"
    else:
        out["verdict"] = "no more fits than chance"
    return out


def run(conn, owner_id: str, today: date | None = None, shuffles: int = 200, seed: int = 1) -> dict:
    if not 0 <= shuffles <= 1000:
        raise invalid("shuffles must be 0 to 1000", "shuffles")
    today = today or date.today()
    people, skipped = collect(conn, owner_id)
    out = analyse(people, today, shuffles, seed)
    return {"category": "GROUP BACKTEST", **out, "skipped_personas": skipped, "rule": BT.__doc__.split(
        "The rule is fixed in advance (written below, not tuned to the data):")[1].split("Chance level:")[0].strip(),
        "method": __doc__.split("Statistic:")[1].strip(),
        "boundary": "This is a study design, not a verdict on astrology. Results depend on who agreed to take part and how events "
                    "were recorded. Any positive finding must be repeated on new people before it is trusted."}
