"""Chart analysis by stated classical rules: exact dignity, planetary friendship, the twelve houses and yogas.

Sources: Brihat Parashara Hora Shastra (BPHS) ch. 3 (exaltation degrees, moolatrikona, natural and
temporary friendship, five-fold friendship), ch. 11-12 and 24 (houses and their lords), ch. 34-41
(yogas); Phaladeepika ch. 6 (lunar yogas, Pancha Mahapurusha). Each yoga is reported with the exact
rule applied, because books state some of them in more than one way. Cancellations are not judged.
Nothing here says what will happen; it is the tradition's classification of a calculated chart.
"""
from __future__ import annotations

from .constants import EXALTATION, OWN_SIGNS, RASHIS, SIGN_LORDS
from .matching import ENEMIES, FRIENDS

SEVEN = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani"]
DEEP_EXALTATION = {"Surya": 10, "Chandra": 33, "Mangala": 298, "Budha": 165, "Guru": 95, "Shukra": 357, "Shani": 200}  # degrees
MOOLATRIKONA = {"Surya": (4, 0, 20), "Chandra": (1, 3, 30), "Mangala": (0, 0, 12), "Budha": (5, 15, 20), "Guru": (8, 0, 10),
                "Shukra": (6, 0, 15), "Shani": (10, 0, 20)}  # sign index, from degree, to degree
KENDRA, TRIKONA, DUSTHANA = (1, 4, 7, 10), (1, 5, 9), (6, 8, 12)
BENEFICS, MALEFICS = {"Guru", "Shukra", "Budha", "Chandra"}, {"Surya", "Mangala", "Shani", "Rahu", "Ketu"}
ASPECTS = {"Surya": (7,), "Chandra": (7,), "Budha": (7,), "Shukra": (7,), "Mangala": (4, 7, 8), "Guru": (5, 7, 9), "Shani": (3, 7, 10)}
KARAKA = {1: ["Surya"], 2: ["Guru"], 3: ["Mangala"], 4: ["Chandra", "Budha"], 5: ["Guru"], 6: ["Mangala", "Shani"], 7: ["Shukra"],
          8: ["Shani"], 9: ["Guru", "Surya"], 10: ["Surya", "Budha", "Guru", "Shani"], 11: ["Guru"], 12: ["Shani"]}
HOUSE_THEMES = {1: "self, body, nature", 2: "money, family, speech", 3: "courage, siblings, effort", 4: "home, mother, comfort",
                5: "children, learning, creativity", 6: "health, work, debts, rivals", 7: "partnership, marriage, trade",
                8: "sudden change, research, longevity", 9: "fortune, dharma, teachers", 10: "career, status, action",
                11: "gains, friends, wishes", 12: "expenses, rest, faraway places"}
MAHAPURUSHA = {"Mangala": "Ruchaka", "Budha": "Bhadra", "Guru": "Hamsa", "Shukra": "Malavya", "Shani": "Sasa"}


def _sign(lon: float) -> int:
    return int(lon % 360 // 30)


def _from(a: int, b: int) -> int:
    """House number of sign b counted from sign a (a = 1)."""
    return (b - a) % 12 + 1


# ---- dignity --------------------------------------------------------------------------------------

def dignity(name: str, lon: float) -> dict:
    if name not in DEEP_EXALTATION:
        return {"status": "not assigned", "note": "Rahu and Ketu dignities differ between schools."}
    s, deg = _sign(lon), lon % 30
    dist = abs((lon - DEEP_EXALTATION[name] + 180) % 360 - 180)
    strength = round(100 * (1 - dist / 180), 1)  # Uchcha bala as a percentage (BPHS ch. 27: arc from the debilitation point)
    mt = MOOLATRIKONA[name]
    if s == EXALTATION[name]:
        status = "exalted"
    elif s == mt[0] and mt[1] <= deg < mt[2]:
        status = "moolatrikona"
    elif s in OWN_SIGNS[name]:
        status = "own sign"
    elif s == (EXALTATION[name] + 6) % 12:
        status = "debilitated"
    else:
        lord = SIGN_LORDS[s]
        status = "friend's sign" if lord in FRIENDS[name] else "enemy's sign" if lord in ENEMIES[name] else "neutral sign"
    return {"status": status, "exaltation_strength_percent": strength,
            "deep_exaltation": f"{DEEP_EXALTATION[name] % 30}° {RASHIS[DEEP_EXALTATION[name] // 30]}"}


# ---- friendship --------------------------------------------------------------------------------------

def natural(a: str, b: str) -> str:
    return "friend" if b in FRIENDS[a] else "enemy" if b in ENEMIES[a] else "neutral"


def friendship(grahas: list[dict]) -> list[dict]:
    """Five-fold (panchadha) friendship: natural friendship combined with temporary friendship, where
    grahas in the 2nd, 3rd, 4th, 10th, 11th or 12th sign from each other are temporary friends."""
    sign = {g["name"]: _sign(g["longitude"]) for g in grahas}
    combine = {("friend", "friend"): "great friend", ("friend", "enemy"): "neutral", ("neutral", "friend"): "friend",
               ("neutral", "enemy"): "enemy", ("enemy", "friend"): "neutral", ("enemy", "enemy"): "great enemy"}
    out = []
    for a in SEVEN:
        row = {"graha": a, "with": {}}
        for b in SEVEN:
            if a == b:
                continue
            temp = "friend" if _from(sign[a], sign[b]) in (2, 3, 4, 10, 11, 12) else "enemy"
            row["with"][b] = {"natural": natural(a, b), "temporary": temp, "combined": combine[(natural(a, b), temp)]}
        out.append(row)
    return out


# ---- houses ---------------------------------------------------------------------------------------------

def aspects_on(grahas: list[dict]) -> dict[int, list[str]]:
    """Signs (0-11) -> grahas casting a full Parashari aspect on them."""
    out: dict[int, list[str]] = {s: [] for s in range(12)}
    for g in grahas:
        if g["name"] in ASPECTS:
            for n in ASPECTS[g["name"]]:
                out[(_sign(g["longitude"]) + n - 1) % 12].append(g["name"])
    return out


def houses(natal: dict, sav_by_house: list[int] | None = None) -> list[dict]:
    lagna = _sign(natal["lagna"]["longitude"])
    grahas = natal["grahas"]
    pos = {g["name"]: _sign(g["longitude"]) for g in grahas}
    asp = aspects_on(grahas)
    out = []
    for h in range(1, 13):
        s = (lagna + h - 1) % 12
        lord = SIGN_LORDS[s]
        lord_house = _from(lagna, pos[lord])
        occupants = [g["name"] for g in grahas if pos[g["name"]] == s]
        aspected = asp[s]
        plus, minus = [], []
        if lord_house in KENDRA or lord_house in TRIKONA:
            plus.append(f"lord {lord} in house {lord_house} (kendra/trikona)")
        if lord_house in DUSTHANA and h not in DUSTHANA:
            minus.append(f"lord {lord} in house {lord_house} (dusthana)")
        if lord_house == h:
            plus.append(f"lord {lord} in its own house")
        ld = dignity(lord, next(g["longitude"] for g in grahas if g["name"] == lord))["status"]
        if ld in ("exalted", "moolatrikona", "own sign"):
            plus.append(f"lord {lord} {ld}")
        elif ld == "debilitated":
            minus.append(f"lord {lord} debilitated")
        b_in = [x for x in occupants + aspected if x in ("Guru", "Shukra")]
        m_in = [x for x in occupants + aspected if x in ("Shani", "Mangala", "Rahu", "Ketu") and x != lord]
        if b_in:
            plus.append("Guru/Shukra occupy or aspect: " + ", ".join(sorted(set(b_in))))
        if m_in:
            minus.append("malefics occupy or aspect: " + ", ".join(sorted(set(m_in))))
        sav = sav_by_house[h - 1] if sav_by_house else None
        if sav is not None and sav >= 28:
            plus.append(f"Ashtakavarga {sav} points")
        elif sav is not None and sav < 25:
            minus.append(f"Ashtakavarga {sav} points")
        tone = "supported" if len(plus) > len(minus) else "needs care" if len(minus) > len(plus) else "mixed"
        out.append({"house": h, "rashi": RASHIS[s], "lord": lord, "lord_in_house": lord_house, "lord_dignity": ld,
                    "occupants": occupants, "aspected_by": aspected, "karaka": KARAKA[h], "themes": HOUSE_THEMES[h],
                    "ashtakavarga": sav, "supports": plus, "challenges": minus, "tone": tone})
    return out


HOUSE_RULE = ("Rule of thumb from the classical texts: a house is helped when its lord sits in a kendra (1, 4, 7, 10) or "
              "trikona (1, 5, 9), in its own house, or in exaltation, own sign or moolatrikona; when Guru or Shukra occupy or "
              "aspect it; and when its Ashtakavarga is 28 or more. It is strained when its lord sits in 6, 8 or 12, is "
              "debilitated, when Shani, Mangala, Rahu or Ketu occupy or aspect it, or its Ashtakavarga is under 25. The "
              "tone is the larger side; it is a tally, not a prediction.")


# ---- yogas -------------------------------------------------------------------------------------------------

def yogas(natal: dict, lagna_reliable: bool = True) -> list[dict]:
    grahas = natal["grahas"]
    pos = {g["name"]: _sign(g["longitude"]) for g in grahas}
    lon = {g["name"]: g["longitude"] for g in grahas}
    lagna = _sign(natal["lagna"]["longitude"])
    moon = pos["Chandra"]
    out = []

    def add(name, present, rule, who=(), needs_lagna=False):
        if needs_lagna and not lagna_reliable:
            return
        if present:
            out.append({"name": name, "rule": rule, "grahas": list(who)})

    # From the Moon (no birth time needed beyond the Moon's sign)
    add("Gajakesari", _from(moon, pos["Guru"]) in KENDRA, "Guru in a kendra (1, 4, 7, 10) from the Moon", ["Guru", "Chandra"])
    add("Budhaditya", pos["Surya"] == pos["Budha"], "Surya and Budha in the same sign", ["Surya", "Budha"])
    add("Chandra-Mangala", pos["Chandra"] == pos["Mangala"], "Chandra and Mangala in the same sign", ["Chandra", "Mangala"])
    others = [p for p in ("Mangala", "Budha", "Guru", "Shukra", "Shani")]
    second = [p for p in others if _from(moon, pos[p]) == 2]
    twelfth = [p for p in others if _from(moon, pos[p]) == 12]
    add("Sunapha", second and not twelfth, "a graha other than Surya, Rahu, Ketu in the 2nd from the Moon", second)
    add("Anapha", twelfth and not second, "a graha other than Surya, Rahu, Ketu in the 12th from the Moon", twelfth)
    add("Durudhara", second and twelfth, "grahas (not Surya, Rahu, Ketu) in both the 2nd and 12th from the Moon", second + twelfth)
    add("Kemadruma", not second and not twelfth and not [p for p in others if _from(moon, pos[p]) in KENDRA],
        "no graha (not Surya, Rahu, Ketu) in the 2nd, 12th or a kendra from the Moon", ["Chandra"])
    add("Adhi", all(_from(moon, pos[p]) in (6, 7, 8) for p in ("Guru", "Shukra", "Budha")),
        "Guru, Shukra and Budha all in the 6th, 7th or 8th from the Moon", ["Guru", "Shukra", "Budha"])
    for p, name in MAHAPURUSHA.items():
        own = pos[p] == EXALTATION[p] or pos[p] in OWN_SIGNS[p]
        add(f"{name} (Pancha Mahapurusha)", own and _from(lagna, pos[p]) in KENDRA,
            f"{p} in its own or exaltation sign and in a kendra from the Lagna", [p], needs_lagna=True)
    lord_of = {h: SIGN_LORDS[(lagna + h - 1) % 12] for h in range(1, 13)}

    def linked(a: str, b: str) -> str | None:
        if a == b:
            return None
        if pos[a] == pos[b]:
            return "together"
        if _from(pos[a], pos[b]) == 7:
            return "facing each other (7th)"
        if SIGN_LORDS[pos[a]] == b and SIGN_LORDS[pos[b]] == a:
            return "sign exchange"
        return None

    for p in SEVEN:
        owns = [h for h in range(1, 13) if lord_of[h] == p]
        if any(h in (4, 7, 10) for h in owns) and any(h in (5, 9) for h in owns):
            add("Yogakaraka", True, f"{p} rules both a kendra and a trikona (houses {', '.join(map(str, owns))})", [p], needs_lagna=True)
    seen = set()
    for k in KENDRA:
        for t in TRIKONA:
            a, b = lord_of[k], lord_of[t]
            how = linked(a, b)
            if how and (a, b) not in seen and (b, a) not in seen:
                seen.add((a, b))
                add("Raja yoga", True, f"lord of house {k} ({a}) and lord of house {t} ({b}) {how}", [a, b], needs_lagna=True)
    seen = set()
    for w in (2, 11):
        for t in (1, 5, 9):
            a, b = lord_of[w], lord_of[t]
            how = linked(a, b)
            if how and (a, b) not in seen and (b, a) not in seen:
                seen.add((a, b))
                add("Dhana yoga", True, f"lord of house {w} ({a}) and lord of house {t} ({b}) {how}", [a, b], needs_lagna=True)
    for h, name in ((6, "Harsha"), (8, "Sarala"), (12, "Vimala")):
        lord = lord_of[h]
        add(f"{name} (Viparita Raja)", _from(lagna, pos[lord]) in DUSTHANA, f"lord of house {h} ({lord}) in house 6, 8 or 12",
            [lord], needs_lagna=True)
    for p in SEVEN:
        if pos[p] == (EXALTATION[p] + 6) % 12:
            disp, exl = SIGN_LORDS[pos[p]], SIGN_LORDS[EXALTATION[p]]
            hit = [x for x in (disp, exl) if _from(lagna, pos[x]) in KENDRA or _from(moon, pos[x]) in KENDRA]
            add("Neecha Bhanga", bool(hit), f"{p} is debilitated, and {', '.join(hit)} (lord of its sign or of its exaltation "
                f"sign) is in a kendra from the Lagna or the Moon", [p, *hit], needs_lagna=True)
    done = set()
    for a in SEVEN:
        b = SIGN_LORDS[pos[a]]
        if b != a and b in pos and SIGN_LORDS[pos[b]] == a and (b, a) not in done:
            done.add((a, b))
            add("Parivartana", True, f"{a} and {b} are in each other's signs", [a, b])
    tenth = [(lagna + 9) % 12, (moon + 9) % 12]
    amala = [p for p in ("Guru", "Shukra", "Budha") if pos[p] in tenth]
    add("Amala", amala, "a natural benefic (Guru, Shukra, Budha) in the 10th from the Lagna or the Moon", amala, needs_lagna=True)
    return out
