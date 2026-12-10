"""Ashtakoota Guna Milan: the 36-point comparison of two birth Moons used in North Indian matching.

Inputs are the sidereal longitudes of the two Moons. The tradition assigns the roles of bride (kanya)
and groom (vara) and three kootas (Varna, Tara direction, Gana) are not symmetric; the roles are taken
as given by the user and reported.

Rule pack ("North Indian common", as in widely used panchangs and software):
- Varna (1): Moon-sign varna; 1 if the groom's varna is equal to or higher than the bride's.
- Vashya (2): the classical vashya list of signs: 2 for the same sign or a mutual vashya pair,
  1 when one sign is vashya to the other, 0 otherwise.
- Tara (3): count of nakshatras each way, reduced by 9; remainders 3, 5 and 7 are unfavourable;
  1.5 points for each favourable direction.
- Yoni (4): nakshatra animal pairs, 14 x 14 table (4 same, 0 sworn enemies).
- Graha Maitri (5): natural friendship of the two Moon-sign lords.
- Gana (6): Deva / Manushya / Rakshasa table.
- Bhakoot (7): 0 when the signs are 2/12, 5/9 or 6/8 from each other, else 7.
- Nadi (8): 0 for the same nadi, else 8.
Sources differ by a point in a few cells (Vashya, Gana); exceptions that cancel a dosha are not
evaluated. This is the tradition's arithmetic, not a forecast about a relationship.
"""
from __future__ import annotations

from .constants import NAKSHATRAS, RASHIS, SIGN_LORDS

NAK_SPAN = 360.0 / 27.0

VARNA_OF_SIGN = ["Kshatriya", "Vaishya", "Shudra", "Brahmin", "Kshatriya", "Vaishya",
                 "Shudra", "Brahmin", "Kshatriya", "Vaishya", "Shudra", "Brahmin"]
VARNA_RANK = {"Brahmin": 4, "Kshatriya": 3, "Vaishya": 2, "Shudra": 1}

VASHYA = {0: {4, 7}, 1: {3, 6}, 2: {5}, 3: {7, 8}, 4: {6}, 5: {2, 11}, 6: {5, 9}, 7: {3}, 8: {11}, 9: {0, 10},
          10: {0}, 11: {9}}

YONIS = ["Horse", "Elephant", "Sheep", "Serpent", "Dog", "Cat", "Rat", "Cow", "Buffalo", "Tiger", "Deer",
         "Monkey", "Mongoose", "Lion"]
YONI_OF_NAK = ["Horse", "Elephant", "Sheep", "Serpent", "Serpent", "Dog", "Cat", "Sheep", "Cat", "Rat", "Rat", "Cow",
               "Buffalo", "Tiger", "Buffalo", "Tiger", "Deer", "Deer", "Dog", "Monkey", "Mongoose", "Monkey", "Lion",
               "Horse", "Lion", "Cow", "Elephant"]
YONI_TABLE = [
    [4, 2, 2, 3, 2, 2, 2, 1, 0, 1, 3, 3, 2, 1],
    [2, 4, 3, 3, 2, 2, 2, 2, 3, 1, 2, 3, 2, 0],
    [2, 3, 4, 2, 1, 2, 1, 3, 3, 1, 2, 0, 3, 1],
    [3, 3, 2, 4, 2, 1, 1, 1, 1, 2, 2, 2, 0, 2],
    [2, 2, 1, 2, 4, 2, 1, 2, 2, 1, 0, 2, 1, 1],
    [2, 2, 2, 1, 2, 4, 0, 2, 2, 1, 3, 3, 2, 1],
    [2, 2, 1, 1, 1, 0, 4, 2, 2, 2, 2, 2, 1, 2],
    [1, 2, 3, 1, 2, 2, 2, 4, 3, 0, 3, 2, 2, 1],
    [0, 3, 3, 1, 2, 2, 2, 3, 4, 1, 2, 2, 2, 1],
    [1, 1, 1, 2, 1, 1, 2, 0, 1, 4, 1, 1, 2, 1],
    [3, 2, 2, 2, 0, 3, 2, 3, 2, 1, 4, 2, 2, 1],
    [3, 3, 0, 2, 2, 3, 2, 2, 2, 1, 2, 4, 3, 2],
    [2, 2, 3, 0, 1, 2, 1, 2, 2, 2, 2, 3, 4, 2],
    [1, 0, 1, 2, 1, 1, 2, 1, 1, 1, 1, 2, 2, 4],
]

# Natural (naisargika) friendship, Parashara.
FRIENDS = {"Surya": {"Chandra", "Mangala", "Guru"}, "Chandra": {"Surya", "Budha"},
           "Mangala": {"Surya", "Chandra", "Guru"}, "Budha": {"Surya", "Shukra"},
           "Guru": {"Surya", "Chandra", "Mangala"}, "Shukra": {"Budha", "Shani"}, "Shani": {"Budha", "Shukra"}}
ENEMIES = {"Surya": {"Shukra", "Shani"}, "Chandra": set(), "Mangala": {"Budha"}, "Budha": {"Chandra"},
           "Guru": {"Budha", "Shukra"}, "Shukra": {"Surya", "Chandra"}, "Shani": {"Surya", "Chandra", "Mangala"}}

GANA_OF_NAK = ["Deva", "Manushya", "Rakshasa", "Manushya", "Deva", "Manushya", "Deva", "Deva", "Rakshasa", "Rakshasa",
               "Manushya", "Manushya", "Deva", "Rakshasa", "Deva", "Rakshasa", "Deva", "Rakshasa", "Rakshasa", "Manushya",
               "Manushya", "Deva", "Rakshasa", "Rakshasa", "Manushya", "Manushya", "Deva"]
GANA_SCORE = {("Deva", "Deva"): 6, ("Deva", "Manushya"): 6, ("Deva", "Rakshasa"): 1,
              ("Manushya", "Deva"): 5, ("Manushya", "Manushya"): 6, ("Manushya", "Rakshasa"): 0,
              ("Rakshasa", "Deva"): 1, ("Rakshasa", "Manushya"): 0, ("Rakshasa", "Rakshasa"): 6}  # (groom, bride)

NADI_OF_NAK = ["Adi", "Madhya", "Antya", "Antya", "Madhya", "Adi", "Adi", "Madhya", "Antya", "Antya", "Madhya", "Adi",
               "Adi", "Madhya", "Antya", "Antya", "Madhya", "Adi", "Adi", "Madhya", "Antya", "Antya", "Madhya", "Adi",
               "Adi", "Madhya", "Antya"]

MAX = {"Varna": 1, "Vashya": 2, "Tara": 3, "Yoni": 4, "Graha Maitri": 5, "Gana": 6, "Bhakoot": 7, "Nadi": 8}
LOOKS_AT = {
    "Varna": "temperament and outlook, by the Moon sign's varna",
    "Vashya": "mutual attraction and influence between the two Moon signs",
    "Tara": "the birth stars counted from each other: wellbeing in the tradition's terms",
    "Yoni": "the nakshatra animal pairs: physical and instinctive compatibility in the tradition's terms",
    "Graha Maitri": "friendship of the two Moon-sign lords: mental wavelength",
    "Gana": "temperament group of the birth stars (Deva, Manushya, Rakshasa)",
    "Bhakoot": "the distance between the two Moon signs: the tradition links it to family welfare",
    "Nadi": "the nadi of the birth stars: the tradition gives it the most weight",
}
TALK_ABOUT = {
    "Varna": "How each of you likes to set priorities and make decisions.",
    "Vashya": "Who tends to lead and who follows, and whether that suits you both.",
    "Tara": "How you support each other in stressful periods.",
    "Yoni": "Expectations about affection and personal space.",
    "Graha Maitri": "How you talk through disagreements; what helps each of you feel understood.",
    "Gana": "Pace and temperament: how each of you reacts when tired or provoked.",
    "Bhakoot": "Money, family obligations and plans for a household.",
    "Nadi": "Health habits, routines and family health history worth sharing openly.",
}


def moon_facts(moon_longitude: float) -> dict:
    sign = int(moon_longitude // 30) % 12
    nak = int(moon_longitude // NAK_SPAN) % 27
    pada = int((moon_longitude % NAK_SPAN) // (NAK_SPAN / 4)) + 1
    return {"longitude": round(moon_longitude % 360, 6), "rashi_index": sign + 1, "rashi": RASHIS[sign],
            "rashi_lord": SIGN_LORDS[sign], "nakshatra_index": nak + 1, "nakshatra": NAKSHATRAS[nak], "pada": pada,
            "varna": VARNA_OF_SIGN[sign], "yoni": YONI_OF_NAK[nak], "gana": GANA_OF_NAK[nak], "nadi": NADI_OF_NAK[nak]}


def _relation(a: str, b: str) -> str:
    return "friend" if b in FRIENDS[a] else "enemy" if b in ENEMIES[a] else "neutral"


def _maitri(lord_b: str, lord_g: str) -> float:
    if lord_b == lord_g:
        return 5.0
    pair = sorted([_relation(lord_b, lord_g), _relation(lord_g, lord_b)])
    return {("friend", "friend"): 5.0, ("friend", "neutral"): 4.0, ("neutral", "neutral"): 3.0,
            ("enemy", "friend"): 1.0, ("enemy", "neutral"): 0.5, ("enemy", "enemy"): 0.0}[tuple(pair)]


def _tara_good(from_nak: int, to_nak: int) -> bool:
    count = (to_nak - from_nak) % 27 + 1
    return count % 9 not in (3, 5, 7)


def milan(bride_moon: float, groom_moon: float) -> dict:
    b, g = moon_facts(bride_moon), moon_facts(groom_moon)
    bs, gs = b["rashi_index"] - 1, g["rashi_index"] - 1
    bn, gn = b["nakshatra_index"] - 1, g["nakshatra_index"] - 1
    scores: dict[str, float] = {}
    detail: dict[str, str] = {}

    scores["Varna"] = 1.0 if VARNA_RANK[g["varna"]] >= VARNA_RANK[b["varna"]] else 0.0
    detail["Varna"] = f"bride {b['varna']}, groom {g['varna']}"

    if bs == gs:
        scores["Vashya"], detail["Vashya"] = 2.0, "same sign"
    else:
        one, two = gs in VASHYA[bs], bs in VASHYA[gs]
        scores["Vashya"] = 2.0 if one and two else 1.0 if one or two else 0.0
        detail["Vashya"] = "mutual" if one and two else "one-sided" if one or two else "neither sign is vashya to the other"

    good_bg, good_gb = _tara_good(bn, gn), _tara_good(gn, bn)
    scores["Tara"] = 1.5 * good_bg + 1.5 * good_gb
    detail["Tara"] = (f"bride to groom: {(gn - bn) % 27 + 1} ({'favourable' if good_bg else 'unfavourable'}); "
                      f"groom to bride: {(bn - gn) % 27 + 1} ({'favourable' if good_gb else 'unfavourable'})")

    scores["Yoni"] = float(YONI_TABLE[YONIS.index(b["yoni"])][YONIS.index(g["yoni"])])
    detail["Yoni"] = f"{b['yoni']} and {g['yoni']}"

    scores["Graha Maitri"] = _maitri(b["rashi_lord"], g["rashi_lord"])
    detail["Graha Maitri"] = (f"{b['rashi_lord']} sees {g['rashi_lord']} as {_relation(b['rashi_lord'], g['rashi_lord'])}; "
                              f"{g['rashi_lord']} sees {b['rashi_lord']} as {_relation(g['rashi_lord'], b['rashi_lord'])}"
                              if b["rashi_lord"] != g["rashi_lord"] else "same lord")

    scores["Gana"] = float(GANA_SCORE[(g["gana"], b["gana"])])
    detail["Gana"] = f"bride {b['gana']}, groom {g['gana']}"

    d1, d2 = (gs - bs) % 12 + 1, (bs - gs) % 12 + 1
    bad = {d1, d2} in ({2, 12}, {5, 9}, {6, 8})
    scores["Bhakoot"] = 0.0 if bad else 7.0
    detail["Bhakoot"] = f"signs {d1}/{d2} from each other" + (" (Bhakoot dosha)" if bad else "")

    scores["Nadi"] = 0.0 if b["nadi"] == g["nadi"] else 8.0
    detail["Nadi"] = f"bride {b['nadi']}, groom {g['nadi']}" + (" (Nadi dosha)" if b["nadi"] == g["nadi"] else "")

    total = sum(scores.values())
    kootas = [{"koota": k, "score": scores[k], "max": MAX[k], "detail": detail[k], "looks_at": LOOKS_AT[k],
               "talk_about": TALK_ABOUT[k]} for k in MAX]
    return {
        "category": "TRADITIONAL CALCULATION",
        "bride": b, "groom": g, "kootas": kootas, "total": total, "max": 36,
        "band": ("below 18: the tradition calls this a weak match" if total < 18 else
                 "18 to 24: the tradition calls this acceptable" if total <= 24 else
                 "25 to 32: the tradition calls this good" if total <= 32 else "above 32: the tradition calls this very good"),
        "doshas": [k for k in ("Nadi", "Bhakoot") if scores[k] == 0],
        "rule_pack": "North Indian common (see the module notes); sources differ by a point in a few cells",
        "not_evaluated": ["Exceptions that cancel Nadi or Bhakoot dosha (for example the same rashi lord)",
                          "Mangal Dosha of each chart (see each Kundali)", "Dashakoota (South Indian) matching"],
        "boundary": "Guna Milan is a traditional arithmetic on the two birth Moons. It does not measure or predict how a "
                    "relationship will go; communication, shared values and mutual respect matter far more. Use the "
                    "'talk about' points as conversation starters, not verdicts.",
    }
