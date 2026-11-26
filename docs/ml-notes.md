# ML / method notes (Luca: workstreams A–E)

Running log of method choices and why. Feeds the report's Methods section.

## Problem framing

BattLeDIM leaks are mostly **not repaired**: e.g. p257 is active from 2018-01-08 to the
end of 2019, and 4 of the 23 leaks active in 2019 started in 2018. Almost every
timestamp therefore has *some* active leak, so a per-timestamp "any leak active" label
is ~always 1 and carries no information.

We therefore treat detection as **change detection on leak onsets**, like the
BattLeDIM competition did.

## Decisions (confirmed 2026-11-26)

| Decision | Choice | Why |
|---|---|---|
| Train / test split | Calibrate on 2018, evaluate on 2019, never shuffle across time | Natural split of the dataset; avoids look-ahead leakage. |
| Test targets | The **19 leaks that start in 2019** (the 4 carried over from 2018 are not targets) | A carried-over leak started before the test period, so there is no onset to detect. |
| Scoring | **Event-level, full window**: a leak is detected if an alarm *episode* starts in `[start, end]`. Delay = first such episode start − leak start. Episodes that start outside every new-leak window are **false alarms**, reported per week. Event precision / recall / F1 from these counts. | Matches the competition's rule; delay captures "how fast", false alarms per week capture operator cost. |
| Alarm episodes | Consecutive alarm timesteps are merged into one episode; a new episode needs a gap (cool-down). | One leak should count as one alarm, not thousands of timesteps. |
| Normal-behaviour reference | **Rolling**: compare each period to a trailing reference window (previous 1–2 weeks, same time of day). The leak-free week (2018-01-01 to 01-08) only sets initial thresholds. | A model fitted once on the leak-free week would see 2019 as abnormal all year (leaks accumulate). A rolling reference turns a new leak into a step change and then adapts to it as the "new normal", as a real utility would after flagging it. |
| Detectors | Threshold baseline (required comparison), CUSUM on pressure residuals, Isolation Forest on residual features | All unsupervised → no need for leak labels in training (only 14 leaks in 2018). CUSUM accumulates small persistent shifts → suited to incipient leaks. Isolation Forest is a standard multivariate anomaly detector. |

## Data notes

- `leaks_2018.yaml` is real YAML (`leakages:` list of comma-separated strings, first item a header comment).
- `leaks_2019.yaml` is **not** YAML: a comment line then 23 plain comma-separated lines. Both are parsed line by line with the same function.
- Columns: `linkID, startTime, endTime, leakDiameter (m), leakType, peakTime`.

## AI-use log

Tool: Claude (Anthropic), used through the Claude app connected to the repo.
Every item below was reviewed and run by Luca; results were checked against the data.

| File / function | What the AI did |
|---|---|
| `docs/ml-notes.md` | Drafted the decision table from options Luca chose. |
| `pyproject.toml`, `requirements.txt` | Lowered Python to 3.10; added `wntr`, `networkx`. |
