"""heatclock core: fit a phone's heating curve and predict throttling.

Model: Newton's law of heating/cooling for a lumped thermal mass

    T(t) = T_eq + A * exp(-t / tau)

T_eq is the equilibrium temperature the phone is heading for under the
current workload, tau is the thermal time constant (how fast it gets
there), and A = T(0) - T_eq.  Given tau the model is linear in
(T_eq, A), so we grid-search tau and solve the 2-parameter least
squares exactly for each candidate.  No third-party dependencies.
"""
from __future__ import annotations

import csv
import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

TIME_ALIASES = ("time", "timestamp", "elapsed", "elapsed_s", "seconds", "t", "时间", "时长")
TEMP_ALIASES = ("temp", "temperature", "temp_c", "battery_temp", "battery_temperature",
                "soc_temp", "cpu_temp", "温度", "电池温度", "机身温度")
FPS_ALIASES = ("fps", "frame_rate", "framerate", "帧率")
POWER_ALIASES = ("power", "power_w", "watts", "功耗", "功率")
FREQ_ALIASES = ("freq", "frequency", "cpu_freq", "gpu_freq", "频率")


@dataclass
class Sample:
    t: float                 # seconds from start
    temp: float              # degrees C
    fps: float | None = None
    power: float | None = None
    freq: float | None = None


@dataclass
class Fit:
    t_eq: float              # equilibrium temperature (C)
    tau: float               # thermal time constant (s)
    a: float                 # T(0) - T_eq
    rmse: float
    r2: float
    n: int
    duration: float
    confidence: str          # high / medium / low
    notes: list[str] = field(default_factory=list)

    def predict(self, t: float) -> float:
        return self.t_eq + self.a * math.exp(-t / self.tau)

    def crossing_time(self, threshold: float) -> float | None:
        """Seconds from log start when T reaches threshold, or None.

        None means the fitted curve never reaches it (equilibrium is on
        the safe side).  0.0 means it was already past it at t=0.
        """
        start = self.predict(0.0)
        if self.a < 0:  # heating up towards t_eq
            if start >= threshold:
                return 0.0
            if self.t_eq <= threshold:
                return None
        else:  # cooling down towards t_eq
            if start <= threshold:
                return 0.0
            if self.t_eq >= threshold:
                return None
        ratio = (threshold - self.t_eq) / self.a
        if ratio <= 0:
            return None
        return -self.tau * math.log(ratio)


def _pick(row: dict, aliases) -> str | None:
    lower = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    for name in aliases:
        if name in lower and lower[name] not in (None, ""):
            return lower[name]
    return None


def _parse_time(raw: str, first_dt: datetime | None) -> tuple[float, datetime | None]:
    raw = str(raw).strip()
    try:
        value = float(raw)
    except ValueError:
        value = None
    if value is not None:
        # Heuristic: epoch milliseconds / seconds, or plain elapsed.
        if value > 1e11:      # epoch ms
            value /= 1000.0
        if value > 1e9:       # epoch s -> relative handled by caller offset
            return value, first_dt
        return value, first_dt
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%H:%M:%S",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            dt = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        if first_dt is None:
            return 0.0, dt
        return (dt - first_dt).total_seconds(), first_dt
    raise ValueError(f"unparseable time value: {raw!r}")


def parse_csv(path: str | Path) -> list[Sample]:
    """Read a temperature log CSV with flexible column names/units.

    Temperature values above 100 are treated as tenths of a degree
    (Android BatteryManager reports battery temperature that way).
    Times may be elapsed seconds, epoch s/ms, or clock timestamps.
    """
    samples: list[Sample] = []
    first_dt: datetime | None = None
    epoch_offset: float | None = None
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("empty CSV (no header row)")
        for row in reader:
            temp_raw = _pick(row, TEMP_ALIASES)
            time_raw = _pick(row, TIME_ALIASES)
            if temp_raw is None or time_raw is None:
                continue
            try:
                temp = float(str(temp_raw).strip().rstrip("°C℃"))
            except ValueError:
                continue
            if temp > 100:  # tenths of a degree, e.g. 435 -> 43.5 C
                temp /= 10.0
            t, first_dt = _parse_time(time_raw, first_dt)
            if t > 1e9:  # epoch seconds
                if epoch_offset is None:
                    epoch_offset = t
                t -= epoch_offset

            def opt(aliases):
                raw = _pick(row, aliases)
                if raw is None:
                    return None
                try:
                    return float(str(raw).strip())
                except ValueError:
                    return None

            samples.append(Sample(t=t, temp=temp, fps=opt(FPS_ALIASES),
                                  power=opt(POWER_ALIASES), freq=opt(FREQ_ALIASES)))
    if len(samples) < 5:
        raise ValueError(f"need at least 5 usable rows, got {len(samples)} "
                         "(check time/temperature column names)")
    samples.sort(key=lambda s: s.t)
    t0 = samples[0].t
    for s in samples:
        s.t -= t0
    # Drop duplicate timestamps (keep first) so fits stay well-posed.
    deduped: list[Sample] = []
    for s in samples:
        if deduped and abs(s.t - deduped[-1].t) < 1e-9:
            continue
        deduped.append(s)
    return deduped


def _fit_for_tau(samples: list[Sample], tau: float) -> tuple[float, float, float]:
    """Least squares for T = t_eq + a*exp(-t/tau); returns (t_eq, a, sse)."""
    xs = [math.exp(-s.t / tau) for s in samples]
    ys = [s.temp for s in samples]
    n = len(samples)
    sx, sy = sum(xs), sum(ys)
    sxx = sum(x * x for x in xs)
    sxy = sum(x * y for x, y in zip(xs, ys))
    det = n * sxx - sx * sx
    if abs(det) < 1e-12:
        return sy / n, 0.0, float("inf")
    t_eq = (sy * sxx - sx * sxy) / det
    a = (n * sxy - sx * sy) / det
    sse = sum((y - (t_eq + a * x)) ** 2 for x, y in zip(xs, ys))
    return t_eq, a, sse


def fit_heating_curve(samples: list[Sample]) -> Fit:
    duration = samples[-1].t - samples[0].t
    if duration <= 0:
        raise ValueError("log has zero duration")
    # Grid-search tau from 20 s to 4 h, log-spaced, then refine locally.
    best: tuple[float, float, float, float] | None = None  # sse, tau, t_eq, a
    lo, hi, steps = math.log(20), math.log(4 * 3600), 240
    for i in range(steps + 1):
        tau = math.exp(lo + (hi - lo) * i / steps)
        t_eq, a, sse = _fit_for_tau(samples, tau)
        if best is None or sse < best[0]:
            best = (sse, tau, t_eq, a)
    assert best is not None
    for _ in range(3):  # local refinement around the winner
        _, tau0, _, _ = best
        for factor in (0.9, 0.95, 0.98, 1.02, 1.05, 1.1):
            tau = tau0 * factor
            t_eq, a, sse = _fit_for_tau(samples, tau)
            if sse < best[0]:
                best = (sse, tau, t_eq, a)
    sse, tau, t_eq, a = best
    ys = [s.temp for s in samples]
    mean_y = statistics.fmean(ys)
    sst = sum((y - mean_y) ** 2 for y in ys)
    r2 = 1.0 - sse / sst if sst > 0 else 0.0
    rmse = math.sqrt(sse / len(samples))

    notes: list[str] = []
    coverage = duration / tau  # how much of the curve we actually saw
    if r2 >= 0.9 and coverage >= 0.8:
        confidence = "high"
    elif r2 >= 0.7 and coverage >= 0.35:
        confidence = "medium"
    else:
        confidence = "low"
    if coverage < 0.35:
        notes.append("log is short compared with the fitted time constant; "
                     "equilibrium estimate is an extrapolation")
    if r2 < 0.7:
        notes.append("workload was probably not steady (menus, loading screens, "
                     "charging changes all bend the curve)")
    if t_eq > 75:
        notes.append("fitted equilibrium is implausibly hot; treat the exact "
                     "number with suspicion, the direction is still useful")
    return Fit(t_eq=t_eq, tau=tau, a=a, rmse=rmse, r2=r2, n=len(samples),
               duration=duration, confidence=confidence, notes=notes)


def detect_throttle(samples: list[Sample], drop: float = 0.15,
                    sustain_s: float = 30.0) -> dict | None:
    """First sustained FPS drop of `drop` vs the early baseline."""
    fps_samples = [s for s in samples if s.fps]
    if len(fps_samples) < 20:
        return None
    head = max(5, len(fps_samples) // 10)
    baseline = statistics.median(s.fps for s in fps_samples[:head])
    if baseline <= 0:
        return None
    limit = baseline * (1 - drop)
    run_start: Sample | None = None
    for s in fps_samples:
        if s.fps <= limit:
            if run_start is None:
                run_start = s
            elif s.t - run_start.t >= sustain_s:
                after = [x.fps for x in fps_samples if x.t >= run_start.t]
                return {
                    "onset_s": run_start.t,
                    "onset_temp_c": run_start.temp,
                    "baseline_fps": baseline,
                    "fps_after_median": statistics.median(after),
                    "drop_pct": 100.0 * (1 - statistics.median(after) / baseline),
                }
        else:
            run_start = None
    return None


def fps_at_temperature(samples: list[Sample], temp: float) -> float | None:
    """Linear FPS-vs-temperature regression evaluated at `temp`."""
    pts = [(s.temp, s.fps) for s in samples if s.fps]
    if len(pts) < 20:
        return None
    xs = [p[0] for p in pts]
    if max(xs) - min(xs) < 2.0:
        return None
    n = len(pts)
    sx, sy = sum(xs), sum(p[1] for p in pts)
    sxx = sum(x * x for x in xs)
    sxy = sum(x * y for x, y in pts)
    det = n * sxx - sx * sx
    if abs(det) < 1e-12:
        return None
    slope = (n * sxy - sx * sy) / det
    intercept = (sy - slope * sx) / n
    if slope >= 0:  # fps does not fall with temperature in this log
        return None
    return max(0.0, intercept + slope * temp)


def what_if(fit: Fit, ambient: float, power_scale: float,
            threshold: float) -> dict:
    """Rescale the heat input and recompute equilibrium / crossing.

    Equilibrium rise above ambient is proportional to dissipated power
    in the lumped model, so T_eq' = ambient + (T_eq - ambient) * scale.
    Tau (set by mass and surface) is kept.  This is an estimate for
    comparing options (fps cap, brightness, cooler, stop charging),
    not a promise: give it a scale you measured or believe.
    """
    new_eq = ambient + (fit.t_eq - ambient) * power_scale
    start = fit.predict(0.0)
    clone = Fit(t_eq=new_eq, tau=fit.tau, a=start - new_eq, rmse=fit.rmse,
                r2=fit.r2, n=fit.n, duration=fit.duration,
                confidence=fit.confidence)
    return {
        "power_scale": power_scale,
        "t_eq_c": new_eq,
        "crossing_s": clone.crossing_time(threshold),
    }


def sparkline(values: list[float], width: int = 48) -> str:
    if not values:
        return ""
    blocks = "▁▂▃▄▅▆▇█"
    if len(values) > width:
        step = len(values) / width
        values = [values[int(i * step)] for i in range(width)]
    lo, hi = min(values), max(values)
    span = hi - lo or 1.0
    return "".join(blocks[min(7, int((v - lo) / span * 8))] for v in values)


def analyze(samples: list[Sample], threshold: float = 43.0,
            ambient: float = 25.0) -> dict:
    fit = fit_heating_curve(samples)
    crossing = fit.crossing_time(threshold)
    result = {
        "samples": len(samples),
        "duration_s": fit.duration,
        "temp_start_c": samples[0].temp,
        "temp_end_c": samples[-1].temp,
        "temp_max_c": max(s.temp for s in samples),
        "fit": {
            "t_eq_c": fit.t_eq,
            "tau_s": fit.tau,
            "rmse_c": fit.rmse,
            "r2": fit.r2,
            "confidence": fit.confidence,
            "notes": fit.notes,
        },
        "threshold_c": threshold,
        "crossing_s": crossing,
        "predicted_temp_c": {
            f"{m}min": fit.predict(m * 60) for m in (10, 30, 60, 120)
        },
        "throttle": detect_throttle(samples),
        "fps_at_equilibrium": fps_at_temperature(samples, fit.t_eq),
        "sparkline": sparkline([s.temp for s in samples]),
    }
    powers = [s.power for s in samples if s.power]
    if powers:
        result["power_w_median"] = statistics.median(powers)
    return result


def compare(a: dict, b: dict) -> dict:
    """Compare two analyze() results (e.g. bare phone vs cooler)."""
    def cross(r):
        return r["crossing_s"]
    ca, cb = cross(a), cross(b)
    gain = None
    if ca is not None and cb is not None:
        gain = cb - ca
    return {
        "t_eq_delta_c": b["fit"]["t_eq_c"] - a["fit"]["t_eq_c"],
        "tau_delta_s": b["fit"]["tau_s"] - a["fit"]["tau_s"],
        "crossing_gain_s": gain,
        "crossing_a_s": ca,
        "crossing_b_s": cb,
        "b_never_crosses": cb is None and ca is not None,
    }
