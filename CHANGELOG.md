# Changelog

## 0.1.0 — 2026-12-29
- Initial release.
- Fit Newton's heating curve `T(t) = T_eq + A·exp(-t/tau)` to a phone
  temperature CSV log (flexible column names, °C or tenths-of-degree,
  elapsed/epoch/clock timestamps).
- Predict equilibrium temperature, time to a throttle threshold, and
  temperature at 10/30/60/120 minutes, with fit-quality confidence.
- Detect sustained FPS-drop throttling onset and estimate FPS at
  equilibrium from the FPS-vs-temperature trend.
- `--what-if SCALE` heat-input scenarios (fps cap, cooler, unplug).
- `compare` two logs (bare vs cooler, case on/off, before/after update).
- Text, JSON, and Markdown reports. Zero dependencies.
