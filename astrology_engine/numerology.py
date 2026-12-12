"""Name and birth-date numbers by two stated letter tables. Calculation only.

Numerology has no single standard. The two tables below are the ones most often printed:
- "pythagorean": A=1 ... I=9, J=1 ... R=9, S=1 ... Z=8 (letters numbered 1-9 in alphabetical order).
- "chaldean": 1 AIJQY, 2 BKR, 3 CGLS, 4 DMT, 5 EHNX, 6 UVW, 7 OZ, 8 FP (no letter has 9).
Only the Latin letters A-Z are counted. A name written in another script is not transliterated
here, because the spelling chosen changes the number. No meaning is attached to any number.
"""
from __future__ import annotations

from datetime import date

CHALDEAN_GROUPS = {1: "AIJQY", 2: "BKR", 3: "CGLS", 4: "DMT", 5: "EHNX", 6: "UVW", 7: "OZ", 8: "FP"}
TABLES = {
    "pythagorean": {chr(65 + i): i % 9 + 1 for i in range(26)},
    "chaldean": {letter: value for value, letters in CHALDEAN_GROUPS.items() for letter in letters},
}
VOWELS = set("AEIOU")
MASTER_NUMBERS = (11, 22, 33)


def reduction_steps(n: int) -> list[int]:
    """n, then the sum of its digits, and so on down to one digit. [29, 11, 2] for 29."""
    if n < 0:
        raise ValueError("n must not be negative")
    steps = [n]
    while steps[-1] > 9:
        steps.append(sum(int(c) for c in str(steps[-1])))
    return steps


def _number(total: int) -> dict:
    steps = reduction_steps(total)
    return {"total": total, "reduction_steps": steps, "single_digit": steps[-1],
            "master_number_on_the_way": next((s for s in steps if s in MASTER_NUMBERS), None)}


def name_numbers(name: str, system: str = "pythagorean") -> dict:
    if system not in TABLES:
        raise ValueError(f"Unknown system {system!r}; use one of {sorted(TABLES)}")
    table = TABLES[system]
    letters, ignored = [], []
    for ch in name:
        up = ch.upper()
        if up in table:
            letters.append({"letter": up, "value": table[up], "vowel": up in VOWELS})
        elif ch.isalpha():
            ignored.append(ch)
    if not letters:
        raise ValueError("The name has no Latin letters A-Z; other scripts are not transliterated")
    return {
        "system": system, "letters": letters,
        "ignored_letters": ignored,
        "all_letters": {"traditional_name": "Destiny / Expression (Namank)", **_number(sum(x["value"] for x in letters))},
        "vowels": {"traditional_name": "Soul Urge (Heart's Desire)", **_number(sum(x["value"] for x in letters if x["vowel"]))},
        "consonants": {"traditional_name": "Personality", **_number(sum(x["value"] for x in letters if not x["vowel"]))},
        "conventions": ["Only A-Z are counted; spaces, digits and punctuation are skipped.",
                        "A, E, I, O, U are the vowels; Y is counted as a consonant (authors differ).",
                        "Some authors stop reducing at 11, 22 or 33; both the single digit and any such "
                        "number met on the way are reported."],
    }


def birth_numbers(d: date) -> dict:
    digits = [int(c) for c in d.strftime("%d%m%Y")]
    return {
        "date": d.isoformat(), "calendar": "Gregorian date as entered",
        "day_number": {"traditional_name": "Moolank", **_number(d.day)},
        "full_date_number": {"traditional_name": "Life Path (Bhagyank)", **_number(sum(digits))},
        "conventions": ["Day number: the day of the month reduced to one digit.",
                        "Full-date number: all digits of DD MM YYYY added, then reduced. Reducing day, month "
                        "and year separately first gives the same single digit, but can pass through different "
                        "intermediate numbers."],
    }


# ---- Lo Shu grid -------------------------------------------------------------------------------------
# The 3 x 3 magic square (every row, column and diagonal adds to 15), as laid out in Chinese and in
# Indian numerology books: 4 9 2 / 3 5 7 / 8 1 6.
LO_SHU = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]
PLANES = [  # (name used in many numerology books, numbers)
    ("Mental plane (top row)", (4, 9, 2)), ("Emotional plane (middle row)", (3, 5, 7)),
    ("Practical plane (bottom row)", (8, 1, 6)), ("Thought plane (left column)", (4, 3, 8)),
    ("Will plane (middle column)", (9, 5, 1)), ("Action plane (right column)", (2, 7, 6)),
    ("Determination diagonal", (4, 5, 6)), ("Compassion / spiritual diagonal", (2, 5, 8)),
]


def lo_shu(d: date, add_moolank_bhagyank: bool = True) -> dict:
    """Digit counts of the birth date placed on the Lo Shu square. Zeros are not placed. Many Indian
    books also add the day number (Moolank) and the full-date number (Bhagyank); that is a choice."""
    digits = [int(c) for c in d.strftime("%d%m%Y") if c != "0"]
    added = []
    if add_moolank_bhagyank:
        b = birth_numbers(d)
        added = [b["day_number"]["single_digit"], b["full_date_number"]["single_digit"]]
    counts = {n: 0 for n in range(1, 10)}
    for n in digits + added:
        counts[n] += 1
    planes = [{"name": name, "numbers": list(nums), "present": [n for n in nums if counts[n]],
               "complete": all(counts[n] for n in nums), "empty": not any(counts[n] for n in nums)} for name, nums in PLANES]
    return {"date": d.isoformat(), "digits_from_date": digits, "added_numbers": added,
            "grid": [[{"number": n, "count": counts[n]} for n in row] for row in LO_SHU],
            "counts": counts, "missing": [n for n in range(1, 10) if not counts[n]],
            "repeated": [n for n in range(1, 10) if counts[n] > 1], "planes": planes,
            "conventions": ["Digits of DD MM YYYY are placed; zeros have no cell and are skipped.",
                            "Adding Moolank and Bhagyank is common in Indian books, not in all; switch it off to see the date "
                            "digits alone.", "Plane names differ between authors."],
            "category": "TRADITIONAL CALCULATION"}


# ---- further numbers ---------------------------------------------------------------------------------
KARMIC_DEBT = (13, 14, 16, 19)


def personal_cycles(d: date, on: date) -> dict:
    """Personal year / month / day for the date ``on`` (the usual Western-numerology rule: birth day +
    birth month + the current calendar year, then add the month and day)."""
    py = _number(sum(int(c) for c in f"{d.day}{d.month}{on.year}"))
    pm = _number(py["single_digit"] + on.month)
    pd = _number(pm["single_digit"] + on.day)
    return {"for_date": on.isoformat(), "personal_year": py, "personal_month": pm, "personal_day": pd,
            "rule": "Personal year = digits of birth day + birth month + current year; month adds the month; day adds the day."}


def further_numbers(d: date | None, name_result: dict | None, on: date) -> dict:
    out: dict = {}
    if d:
        out["birthday_number"] = {"value": d.day, "note": "The day of the month as it is (1-31), read on its own in many books."}
        out.update(personal_cycles(d, on))
        lp = birth_numbers(d)["full_date_number"]
    if d and name_result:
        dest = name_result["all_letters"]
        out["maturity_number"] = {**_number(lp["single_digit"] + dest["single_digit"]),
                                  "rule": "Life Path + Destiny, reduced."}
    debts = []
    sources = []
    if d:
        sources += [("Moolank (day)", birth_numbers(d)["day_number"]), ("Life Path", lp)]
    if name_result:
        sources += [("Destiny", name_result["all_letters"]), ("Soul Urge", name_result["vowels"]),
                    ("Personality", name_result["consonants"])]
    for label, n in sources:
        hit = [s for s in n["reduction_steps"] if s in KARMIC_DEBT]
        if hit:
            debts.append({"in": label, "number": hit[0]})
    out["karmic_debt"] = debts
    out["karmic_debt_rule"] = "13, 14, 16 or 19 met while reducing a core number (a convention of Western numerology books)."
    return out
