# Review of five open-source astrology projects (2026-12-11)

Five repositories were read in full (source, data tables, tests). Nothing from them was run, installed or
copied. Formulas are facts, so features were re-implemented from their classical or mathematical
definitions and checked independently.

| Repository | Licence | What it is | Used for |
|---|---|---|---|
| g-battaglia/kerykeion | AGPL-3.0, dual with a commercial licence | Western library; its own ephemeris package; GeoNames lookups by default | Feature list: moon phase, aspects with orbs, element balance, synastry, composite, progressions |
| katelouie/stellium | AGPL-3.0-or-later | Western/Hellenistic library; Indian chart drawings only | Feature list; showed the global sidereal-mode race also present here |
| VedAstro/VedAstro.Python | MIT | A client for a paid web service; every call sends birth date, time and place to the server; self-updates on import; some docstrings cite decompiled JHora internals | Names of classical techniques only. Not used as a service |
| diliprk/VedicAstro | none in the repository (MIT only in metadata) | KP calculations on flatlib | KP feature list; its sub-lord table has three typing errors and its nakshatra span is 13.332° |
| 0xStarcat/CircularNatalHoroscopeJS | Unlicense | JavaScript tropical chart maths | Orb table and wheel design ideas; its Placidus equals Topocentric and its "sidereal" is a fixed 24.1° |

## Added in v0.32

- **KP:** star, sub and sub-sub lords by exact arithmetic; the 249 divisions; sidereal Placidus cusps
  (Porphyry beyond 66° latitude); cuspal houses; four-level significators; ruling planets; horary 1-249
  solved on sidereal time (Lagna error under 0.01″). KP old and new ayanamshas.
- **Ashtakavarga:** BAV and SAV from the BPHS tables (totals 48, 49, 39, 54, 56, 52, 39 = 337).
- **Upagrahas:** Dhuma to Upaketu (BPHS ch. 3) and Kala, Mrityu, Ardhaprahara, Yamaghantaka, Gulika, Mandi.
- **States and yogas:** combustion (retrograde distances for Mercury and Venus), Baladi avastha, Gandanta,
  Kaal Sarp, Kartari, Vargottama; Arudha padas with the BPHS exceptions; Tarabala and Chandrabala functions.
- **Moon phase** in the Panchang.
- **Western:** tropical positions (Sun to Pluto, node, Lilith), 11 house systems including Sripati,
  aspects with orbs (closest match, applying or separating), element and modality balance, Part of Fortune and
  Spirit, synastry inter-aspects, composite, Davison, secondary progressions and solar arc.
- **More ayanamshas:** KP new, True Chitra, Yukteshwar, J. N. Bhasin.
- **Fix:** Swiss Ephemeris keeps the sidereal mode in global state; calculations now hold a lock so parallel
  requests with different ayanamshas cannot mix.

## Not added, and why

- Death timing, medical, earthquake predictions and appearance-based rectification (VedAstro server): no
  evidence base and real potential for harm.
- Any remote calculation service: birth data would leave the user's server.
- Shadbala and Bhava Bala: many components and conventions differ between authors; to be added only with each
  component checked against a published worked example.
- Fixed stars and Chiron: need Swiss Ephemeris data files this installation does not ship.
- Relationship "scores" (Discepolo and others): arbitrary weightings.
