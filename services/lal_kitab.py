"""Lal Kitab house chart from a calculated Kundali, plus everyday habits by graha.

What is calculated: Lal Kitab counts houses from a fixed Mesha first house, so a graha's house is the
number of the sign it occupies (Mesha = 1 ... Meena = 12). Each graha's "pakka ghar" (permanent house)
is compared with where it sits.

What is not invented: Lal Kitab's own judgements and remedies (upay), and its special notions such as
sleeping or blind planets and debts (rin), come from Pt. Roop Chand Joshi's five volumes (1939-1952),
which are in copyright until 2042. They are not reproduced here. When the owner adds their own copies
to the library with subject "Lal Kitab", the matching passages are shown next to each house.

The habits listed are ordinary, zero-cost good habits matched to each graha's general significations
(karakatva) in Jyotish. They are not Lal Kitab upay and are labelled so.
"""
from __future__ import annotations

from astrology_engine.constants import RASHIS

PAKKA_GHAR = {"Surya": [1], "Chandra": [4], "Mangala": [3, 8], "Budha": [7], "Guru": [2, 5, 9, 11], "Shukra": [7],
              "Shani": [8, 10], "Rahu": [12], "Ketu": [6]}
PAKKA_GHAR_NOTE = ("Pakka ghar as commonly listed in Lal Kitab commentaries: Surya 1, Guru 2, Mangala 3, Chandra 4, Guru 5, "
                   "Ketu 6, Shukra and Budha 7, Mangala and Shani 8, Guru 9, Shani 10, Guru 11, Rahu 12. Check it against "
                   "your own volumes.")

HABITS = {
    "Surya": {"signifies": "father, authority, vitality, self-respect",
              "habits": ["Wake at a fixed time and get ten minutes of morning daylight.",
                         "Keep one promise to yourself each day.", "Show respect to elders and your father in words."]},
    "Chandra": {"signifies": "mother, mind, emotions, rest",
                "habits": ["Keep a regular sleep time.", "Drink water through the day.", "Call or sit with your mother or a "
                           "mother figure."]},
    "Mangala": {"signifies": "siblings, courage, energy, property",
                "habits": ["Twenty minutes of physical exercise.", "Settle one pending task you have been avoiding.",
                           "Speak to a brother or sister without arguing."]},
    "Budha": {"signifies": "speech, learning, trade, friends",
              "habits": ["Say only what you can stand behind; keep small promises.", "Read for fifteen minutes.",
                         "Keep accounts of what you spend."]},
    "Guru": {"signifies": "teachers, wisdom, children, guidance",
             "habits": ["Teach or explain something to someone.", "Thank a teacher or mentor.", "Keep your word on time."]},
    "Shukra": {"signifies": "spouse, comforts, beauty, harmony",
               "habits": ["Keep your living space tidy.", "Say one appreciative thing to your partner or family.",
                          "Spend a little time on music, art or nature."]},
    "Shani": {"signifies": "work, discipline, servants, patience",
              "habits": ["Be on time.", "Treat helpers and workers fairly and thank them.", "Finish one boring but needed job."]},
    "Rahu": {"signifies": "obsession, the unfamiliar, sudden change",
             "habits": ["Limit news and social media to set times.", "Avoid deciding anything big while agitated."]},
    "Ketu": {"signifies": "detachment, spirituality, letting go",
             "habits": ["Sit quietly for five minutes.", "Give away one thing you do not use."]},
}


def chart(kundali: dict) -> dict:
    houses = {h: [] for h in range(1, 13)}
    placed = []
    for g in kundali["grahas"]:
        house = g["rashi_index"]  # Mesha is always the 1st house
        houses[house].append(g["name"])
        pakka = PAKKA_GHAR.get(g["name"], [])
        placed.append({"graha": g["name"], "house": house, "rashi": g["rashi"], "pakka_ghar": pakka,
                       "in_pakka_ghar": house in pakka, "signifies": HABITS[g["name"]]["signifies"],
                       "everyday_habits": HABITS[g["name"]]["habits"]})
    return {
        "category": "TRADITIONAL CALCULATION",
        "convention": "Lal Kitab chart: houses are counted from a fixed Mesha first house (house = sign number); the Lagna "
                      "is shown separately.",
        "lagna": {"rashi": kundali["lagna"]["rashi"], "house_in_lal_kitab_chart": kundali["lagna"]["rashi_index"]},
        "houses": [{"house": h, "sign": RASHIS[h - 1], "grahas": houses[h]} for h in range(1, 13)],
        "grahas": placed, "pakka_ghar_note": PAKKA_GHAR_NOTE,
        "habits_note": "The habits are ordinary zero-cost good habits matched to each graha's general significations in "
                       "Jyotish. They are not Lal Kitab upay.",
        "not_reproduced": "Lal Kitab's own judgements, upay, and notions such as sleeping or blind planets and debts (rin) "
                          "come from the five original volumes (1939-1952), which are in copyright. Add your copies to the "
                          "library with subject 'Lal Kitab' to see their passages here.",
    }
