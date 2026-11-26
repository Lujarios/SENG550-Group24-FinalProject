# Findings and lessons learned (Luca: workstreams A–E)

A running log of things we learned along the way. Each has the evidence and why it
matters. Meant as raw material for the presentation/report. Numbers come from the
VM tests unless marked otherwise and will be refreshed from the final run.

---

## 1. Scoring over the whole leak lifetime is almost meaningless here

**What happened.** We first adopted the BattLeDIM competition rule: a leak counts as
detected if any alarm falls between its start and its end. Our simple night-flow
baseline then "detected" 17 of 19 new 2019 leaks, which looked too good.

**Evidence.** Many leaks are never repaired, so **95% of all 2019 hours lie inside
some new leak's lifetime**. Scoring *random* alarms with the same rule:

| Detection window | 20 random alarms | 40 random alarms |
|---|---|---|
| Whole lifetime (competition rule) | 15.8 / 19 | 18.3 / 19 |
| 14 days after onset | 9.6 / 19 | 14.3 / 19 |
| 7 days after onset | **6.2 / 19** | 9.8 / 19 |

**Decision.** Primary metric = detection **within 7 days of the leak onset**. Every
result table also shows the **chance level**: how many leaks the same number of
randomly placed alarms would catch. Whole-lifetime numbers are kept as a secondary
column for comparison with the competition.

**Lesson.** Always score a random baseline under your evaluation rule. A metric that
random guessing nearly maxes out can't rank methods.

## 2. "Normal" keeps changing, so the model must use a rolling reference

Leaks accumulate (14 in 2018, 19 more in 2019, many never fixed): mean reservoir
inflow rises from ~202 m³/h (2018) to ~251 m³/h (2019). The only leak-free data is
2018-01-01 → 01-08. A model fitted once on that week would flag all of 2019 as
abnormal. We compare every day with the **previous 14 days** instead, so a new leak
is a step change and an old leak becomes the new normal.

## 3. Predict each pressure sensor from the others, not from a daily profile

Daily demand swings move all 33 pressure sensors together. Comparing a sensor with
its own usual daily curve leaves that shared swing in the residual. Predicting it
from the *other* sensors cancels it, and the leak's *local* effect stands out.
One-day response at the nearest sensor (z-score):

| Leak | Daily-profile residual | Predicted-from-others residual |
|---|---|---|
| p523 (abrupt) | −3.6 | −7.5 |
| p827 (abrupt) | −4.3 | −32.9 |
| p142 (abrupt) | −1.1 | −14.3 |

## 4. Plain least squares is unstable: ridge regression fixes it

Pressure sensors are strongly correlated, so plain least squares gives huge,
unstable weights. Ridge regression adds a penalty α·‖b‖². Over 2018 (Feb–Dec):

| α | median z std | 99.9th pct of \|z\| (median sensor) |
|---|---|---|
| 0 (plain OLS) | 2.16 | 28.3 |
| 1 | 2.00 | 21.1 |
| **10 (chosen)** | 1.56 | 12.4 |
| 100 | 1.17 | 6.6 (but small leaks vanish: p710 −12 → −1.8) |

**Failed idea worth mentioning.** Adding the pump flow and tank level as extra
predictors made it far worse (median z std 2 → 34): on days when the pump state
barely varies within the reference window, the fit extrapolates wildly.

## 5. There is a ceiling on what sensor data alone can see

Share of 2019 leaks whose strongest signal (within 7 days of onset) beats the
99.9th percentile of normal hours: **4–6 of 19**, depending on the transform. Only
9–16 beat the 99th percentile. Small, slow leaks (e.g. p280, p653, about 1 cm
diameter) barely move any sensor. This is consistent with the competition, where the
strongest teams used a calibrated hydraulic model.

## 6. Leaks are persistent, noise is spiky: smooth over a few hours

A trailing 6-hour mean of the z-scores raised CUSUM from 6/19 (chance ~3) to 12/19
(chance 8.5), with a 7 h median delay and all 9 abrupt leaks found. A 24 h mean was
too slow for the 7-day window. (VM test, 2018 calibration → 2019 test, measured
with the earlier best-F1 calibration; see #9.)

## 7. Data quality: clean because simulated, with one real-looking trap

No missing values, gaps, duplicates or stuck sensors in 25M readings (BattLeDIM is
simulated). But `PUMP_1` reads exactly 0 for 39% of 2018: that's the pump being
off, not a sensor fault. A naive "zeros = missing" rule would have deleted real data.

## 8. Same ID, two sensors

Node `n1` carries both a pressure sensor and an AMR demand meter, as do several
others. A `sensors` table keyed on the node name would silently merge them, so the
schema uses a numeric `sensor_id` plus `UNIQUE (sensor_type, element_id)`.

## 9. Tuning on 13 leaks is fragile: calibrate to a false-alarm budget instead

**What happened.** Thresholds were first chosen as "best F1 on 2018". 2018 has only
13 usable leaks, so the winner jumped around: the same CUSUM caught 12/19 leaks on
hourly data but 4/19 on 15-minute data, only because a different threshold
happened to win on 2018.

**Decision.** Calibrate to a **false-alarm budget**: lower the threshold step by
step from the top while 2018 stays at ≤ 0.25 false alarms/week (≈ one wasted crew
call-out a month). False alarms are far more numerous than leaks, so the rate is
a steadier target, and it's how a utility would actually decide. Across 60/30/15-min
data, CUSUM then stays at 12–14/19 and Isolation Forest at 11–13/19.

**Side lesson.** 2019 always ends up with *more* false alarms than the 2018 budget
(e.g. CUSUM 0.65/week): 2019 has more simultaneous leaks, so more change overall.
A budget set on one year is not a guarantee for the next.

**Lesson.** With few positive examples, tune on what you have many of (false alarms),
not on what you have few of (leaks).

## 10. A 6× speed-up from computing XᵀX once per day

The ridge fits originally built XᵀX separately for each of the 33 sensors every day.
Every sensor's normal equations are sub-blocks of the *same* XᵀX, so it's now
computed once per day. Identical results (max difference ~1e-11); 2.5× faster on
hourly data, **6.1× faster on 5-minute data** (13.0 s → 2.1 s for two years). The
remaining per-sensor solve still grows quickly with sensor count (each sensor is
predicted from all others): 33 sensors 0.8 s vs 115 sensors 10.5 s (hourly).

## 11. 25M readings, but very little of it shows a leak

**Evidence** (5-min pressure data):
- Only **3.8%** of 2018 readings fall in the first day after one of the 14 leak
  onsets (26.8% within the first week). That's the only part that shows "a leak
  has just started".
- In the first day of a 2019 leak, the most affected pressure sensor drops by a
  median of **0.17 m**, about **0.3%** of typical pressure (~47 m). The normal
  within-day swing is ~**1.7 m**, so a typical leak is ~10× smaller than everyday
  variation.
- **6 of the 19** test leaks (slow-growing, incipient) move no sensor by even
  1 cm in their first day.
- With 14 example leaks, a supervised classifier isn't realistic. The detectors model
  *normal* behaviour, and the leaks are only used to set the alarm threshold.

**Lesson.** Big data volume ≠ lots of signal. The volume matters for the
engineering (ingest, storage, query speed); the detection problem is limited by
how few, small and slow the leak events are. Beating chance at < 1 false alarm per
week is meaningful under those conditions.
