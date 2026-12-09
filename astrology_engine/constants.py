"""Shared constants for the astrology engine."""

RASHIS = [
    "Mesha", "Vrishabha", "Mithuna", "Karka", "Simha", "Kanya",
    "Tula", "Vrishchika", "Dhanu", "Makara", "Kumbha", "Meena",
]
RASHIS_EN = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]

NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
    "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
    "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana",
    "Dhanishta", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada",
    "Revati",
]
NAKSHATRA_SPAN = 360.0 / 27.0  # 13 deg 20 min
PADA_SPAN = NAKSHATRA_SPAN / 4.0  # 3 deg 20 min

# Vimshottari order (starting from Ashwini's lord) and Mahadasha years.
VIMSHOTTARI = [
    ("Ketu", 7), ("Shukra", 20), ("Surya", 6), ("Chandra", 10), ("Mangala", 7),
    ("Rahu", 18), ("Guru", 16), ("Shani", 19), ("Budha", 17),
]
VIMSHOTTARI_TOTAL_YEARS = 120

# Sign-level dignity only (rashi index 0 = Mesha). Exact exaltation degrees
# and Moolatrikona ranges are NOT applied in this version.
EXALTATION = {"Surya": 0, "Chandra": 1, "Mangala": 9, "Budha": 5,
              "Guru": 3, "Shukra": 11, "Shani": 6}
OWN_SIGNS = {"Surya": {4}, "Chandra": {3}, "Mangala": {0, 7}, "Budha": {2, 5},
             "Guru": {8, 11}, "Shukra": {1, 6}, "Shani": {9, 10}}

# Lord of each rashi (index 0 = Mesha). The seven-planet lordship scheme is shared by the
# Parashari, Jaimini and KP schools; co-lordship of Rahu/Ketu used by some authors is not applied.
SIGN_LORDS = ["Mangala", "Shukra", "Budha", "Chandra", "Surya", "Budha",
              "Shukra", "Mangala", "Guru", "Shani", "Shani", "Guru"]

# Parashari graha drishti (full aspects), counted in whole signs from the aspecting graha with
# its own sign as 1. Every graha aspects the 7th; Mangala also the 4th and 8th, Guru the 5th and
# 9th, Shani the 3rd and 10th. Partial (quarter, half, three-quarter) aspects are not modelled.
# Aspects of Rahu and Ketu are stated differently by different authors and are not assigned.
GRAHA_DRISHTI = {"Surya": (7,), "Chandra": (7,), "Budha": (7,), "Shukra": (7,),
                 "Mangala": (4, 7, 8), "Guru": (5, 7, 9), "Shani": (3, 7, 10)}
