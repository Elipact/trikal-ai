# Towards automatic, measured predictions (roadmap, 2026-12-12)

The goal the owner set: an advanced, fully automatic astrology-based AI that predicts with high accuracy,
built on real data, real calculation and references. This document says what that requires and in what
order, so that "high accuracy" is something the app *measures* rather than claims.

## Where things stand

- **Calculation is accurate and checked.** Planet positions within 0.7″ of NASA JPL Horizons, Panchang end
  times within seconds, Lagna within 1.3″ of a textbook formula, equinoxes and moon phases within a minute
  (`docs/research/accuracy_check.md`, 27/27).
- **Predictive accuracy of the traditional rules is not established.** Published controlled tests have not
  found astrologers or rules beating chance: Carlson's double-blind test (*Nature* 318, 1985), the
  "time twins" study of people born minutes apart (Dean and Kelly, *Journal of Consciousness Studies*
  10, 2003), and the Gauquelin replications. That does not settle every question, but it means the app must
  start from "unknown" and earn every claim with data.
- **The tools to measure already exist:** the Forecast Registry (pre-registered, immutable forecasts with
  a probability and a deadline, Brier score, calibration), the experiment protocols (pre-registered arms,
  paired comparison), and now the personal backtest (dated events against dasha periods, exact chance share,
  binomial test, Bonferroni).

## The order of work

1. **Collect real outcomes, with consent.** Each person adds dated life events (job, marriage, move,
   illness, loss) and, going forward, records whether forecasts came true. Without outcomes there is nothing
   to learn from and nothing to measure. Target: thousands of dated events across hundreds of consenting people.
2. **Pre-register before looking.** Every rule to be tested (for example "career events fall in periods of
   the 10th lord") is written down with its exact definition before the data are opened. The personal
   backtest already works this way; extend it to many people.
3. **Always compare with a baseline.** A prediction is only useful if it beats what is known without
   astrology: age, season, base rates of the event in the population. Every model has a baseline arm.
4. **Controls that rule out artefacts.**
   - Shuffled birth data: run the same pipeline on charts with birth dates shuffled between people. Any
     "signal" that survives shuffling is an artefact.
   - Time twins: people born close together should show the same predictions; check whether their lives differ.
   - Birth-time sensitivity: report how predictions change within the stated birth-time uncertainty.
5. **Learn only on the past, test on the future.** Fit any weights on events before a cut-off date; score
   only on events after it (time-split, never random-split). Freeze the model before scoring.
6. **Report honestly.** Brier score and its skill against the baseline, calibration plots, confidence
   intervals by bootstrap over people, and how many rules were tried (multiple-comparison correction).
7. **Only then automate.** A model that beats its baseline on held-out future data, with controls passing,
   can run automatically: the scheduler makes forecasts on a fixed day, stores them before the outcome,
   reminds people at the deadline and scores them. If it stops beating the baseline, it is switched off.

## Where AI helps (and where it must not)

- **Helps:** reading the library and citing passages for every rule (Ask your books); turning a book's rule
  into a precise, testable definition for review; explaining a chart in plain words; translating; spotting
  contradictions between sources; drafting the pre-registration text.
- **Must not:** invent rules or numbers; state a probability that was not produced by a scored model; hide
  that a reading is traditional. Language models are fluent but not calibrated forecasters; their
  probabilities must be scored in the registry like anyone else's.

## Concrete next features (suggested)

1. **Group backtest.** Run the personal backtest across all consenting personas, with the shuffled-birth
   control and a single pre-registered report. This is the first real accuracy study the app can do.
2. **Event entry made easy.** A life-timeline screen with big icons ("naukri lagi", "shaadi hui",
   "ghar badla") so people add dated events in seconds; optional photos of documents stay on the device.
3. **Forecast assistant.** For a chosen question, show the base rate, the traditional periods that apply,
   and ask the person to set a probability; record it automatically; remind and score at the deadline.
4. **Rectification by events (spec §15).** Fit the birth time within its uncertainty to the dated events, with
   some events held back to check the fit, and a shuffled control.
5. **Shadbala, Vimshopaka, Ashtottari and Chara dasha**, each checked against a published worked example
   before release (B. V. Raman, *Graha and Bhava Balas*; K. N. Rao for Chara dasha).
6. **PDF report file** with Devanagari fonts and citations (spec §28).
7. **Neural multilingual search** for the library, so a Hindi question finds an English passage (needs the
   owner's approval to download a model).
8. **Muhurta by purpose** (marriage, travel, griha pravesh) once a cited rule set is chosen.

## What "high accuracy" will mean here

A forecast method will be called accurate only when, on future events it never saw, it beats the baseline
by a margin larger than chance, with the shuffled-birth control showing no such margin. Until then the
app shows calculations, traditional readings and honest uncertainty, and keeps measuring.
