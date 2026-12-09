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
        "all_letters": _number(sum(x["value"] for x in letters)),
        "vowels": _number(sum(x["value"] for x in letters if x["vowel"])),
        "consonants": _number(sum(x["value"] for x in letters if not x["vowel"])),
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
        "full_date_number": {"traditional_name": "Bhagyank", **_number(sum(digits))},
        "conventions": ["Day number: the day of the month reduced to one digit.",
                        "Full-date number: all digits of DD MM YYYY added, then reduced. Reducing day, month "
                        "and year separately first gives the same single digit, but can pass through different "
                        "intermediate numbers."],
    }
