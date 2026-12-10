# Vidya modules (v0.29.0)

What each module calculates, which convention it follows, and where its boundary is. Every module
works without AI and costs nothing. Where it helps, a module also shows passages from the owner's
own library (`GET /api/v1/knowledge/topic`), filtered by book subject or title.

| Module | Where | What is calculated | Convention / source | Boundary |
|---|---|---|---|---|
| Kundali additions | Kundali tab | Equal bhava (Lagna degree = middle of 1st bhava); Mangal Dosha from Lagna, Moon and Venus under the 1-4-7-8-12 and 1-2-4-7-8-12 lists; each graha's natural relation to its sign lord; birth-time accuracy (exact, approximate = ±30 min, unknown = whole day) with what stays reliable | Parashari natural friendship | Mangal Dosha cancellations are not evaluated |
| Panchang time windows | Kundali tab, Panchang card | Solar noon (Sun's meridian transit), day length, Rahu Kalam, Yamaganda, Gulika Kalam, Abhijit Muhurta, 8 day + 8 night Choghadiya | Common North Indian panchang rules (`astrology_engine/muhurta.py`) | The tradition's classification, not a forecast |
| Guna Milan | Milan tab, `POST /api/v1/matching` | Ashtakoota 36 points: Varna, Vashya, Tara, Yoni, Graha Maitri, Gana, Bhakoot, Nadi; Nadi/Bhakoot dosha; each chart's Mangal Dosha; conversation points per koota | "North Indian common" rule pack (`astrology_engine/matching.py`); sources differ by a point in some cells | Not a verdict on a relationship; dosha cancellations not evaluated |
| Numerology | Kundali tab, Numerology card | Destiny/Expression, Soul Urge, Personality (Pythagorean or Chaldean, never mixed); Life Path (Bhagyank), Moolank; Lo Shu grid with counts, missing numbers and the eight planes | Stated in the response | Sums by convention; no meaning claimed |
| Vastu | Vastu tab, `POST /api/v1/vastu/evaluate` | 3 x 3 plan turned by a 0-359 degree bearing; 8 directions + Brahmasthan; room-by-room score (preferred 2, acceptable 1, discouraged 0) for home, office or shop; Pancha Tattva map; no-demolition remedies; daylight and airflow notes | Common modern Vastu placement conventions (`services/vastu.py`) | Not a measure of health, wealth or safety |
| Lal Kitab | Lal Kitab tab, `POST /api/v1/lal-kitab` | House chart with Mesha fixed as the 1st house; pakka ghar of each graha; zero-cost everyday habits per graha | Pakka ghar as commonly listed in commentaries | Lal Kitab's own judgements and upay are not reproduced (in copyright to 2042); passages appear when the owner adds their copies with subject "Lal Kitab". The habits are ordinary good habits, not upay |
| Palm and face | Hast & Mukh tab | Clickable palm (6 mounts, 4 lines) and face zones (Lalata, Bhru-madhya, Nasika, Hanuka), each with what the tradition discusses and passages from Cheiro, Benham or Brihat Samhita in the library; optional photo preview after an explicit consent tick | `services/samudrika.py` | Photo stays in the browser tab, never uploaded or analysed. Palm lines do not measure lifespan or health; physiognomy is not supported by evidence |
| Big Five and habits | Mann & Aadat tab | 10 IPIP items, two per trait, reverse-keyed; trait means and share of scale; if-then habit plans; daily done/not-done with a reflection; streaks | IPIP Big-Five Factor Markers (public domain); implementation intentions | Not clinical; no norms or percentiles claimed. Results and logs are stored for the owner only (migration 0021) |
| Ratna | Ratna tab, `GET /api/v1/ratna` | Nine traditional gems with mineral species, formula, Mohs hardness, refractive index, specific gravity, common treatments and imitations; zero-cost practices per graha (shown first by default) | Standard gemmological reference values | No evidence that gems change fortune or health; buy only with an independent lab report |

## "Training the AI"

The AI providers' models cannot be retrained by this app. What improves over time is the app's own
knowledge: books added to the library (searched by every module and by "Ask your books"), rules and
claims extracted from them by AI and reviewed by the owner, and the outcome feedback loop already in
the Feedback tab, which scores rules against what actually happened. Nothing is changed without the
owner's review.
