import csv
import math
import random

import pytest

from heatclock.cli import main
from heatclock.core import (Sample, analyze, compare, detect_throttle,
                            fit_heating_curve, parse_csv, sparkline, what_if)


def synth(t_eq=48.0, tau=600.0, start=32.0, minutes=12, step=5,
          noise=0.0, fps_hot=None, seed=1):
    rng = random.Random(seed)
    out = []
    for t in range(0, minutes * 60 + 1, step):
        temp = t_eq + (start - t_eq) * math.exp(-t / tau) + rng.gauss(0, noise)
        fps = None
        if fps_hot is not None:
            fps = 120.0 if temp < 43 else max(fps_hot, 120 - (temp - 43) * 18)
        out.append(Sample(t=float(t), temp=temp, fps=fps))
    return out


def test_fit_recovers_known_curve():
    fit = fit_heating_curve(synth(noise=0.1))
    assert fit.t_eq == pytest.approx(48.0, abs=1.0)
    assert fit.tau == pytest.approx(600, rel=0.25)
    assert fit.r2 > 0.95
    assert fit.confidence in ("high", "medium")


def test_crossing_time_matches_analytic():
    # T=48-16*exp(-t/600); T=43 -> exp(-t/600)=5/16 -> t=600*ln(16/5)
    fit = fit_heating_curve(synth())
    expected = 600 * math.log(16 / 5)
    assert fit.crossing_time(43.0) == pytest.approx(expected, rel=0.05)


def test_never_crosses_when_equilibrium_below_threshold():
    fit = fit_heating_curve(synth(t_eq=41.0, tau=480))
    assert fit.crossing_time(43.0) is None


def test_already_hot_returns_zero():
    fit = fit_heating_curve(synth(start=45.0))
    assert fit.crossing_time(43.0) == 0.0


def test_short_log_low_confidence_note():
    fit = fit_heating_curve(synth(minutes=2))
    assert fit.confidence == "low"
    assert fit.notes


def test_detect_throttle_onset():
    thr = detect_throttle(synth(fps_hot=80, minutes=20))
    assert thr is not None
    assert thr["baseline_fps"] == pytest.approx(120, abs=2)
    assert thr["drop_pct"] > 15
    assert 40 < thr["onset_temp_c"] < 47


def test_no_throttle_when_fps_holds():
    samples = synth(t_eq=41.0, tau=480)
    for s in samples:
        s.fps = 120.0
    assert detect_throttle(samples) is None


def test_what_if_less_heat_lowers_equilibrium_and_delays_crossing():
    fit = fit_heating_curve(synth())
    base = fit.crossing_time(43.0)
    cooler = what_if(fit, ambient=25.0, power_scale=0.8, threshold=43.0)
    assert cooler["t_eq_c"] == pytest.approx(25 + (fit.t_eq - 25) * 0.8)
    assert cooler["crossing_s"] is None or cooler["crossing_s"] > base


def test_compare_cooler_wins():
    a = analyze(synth(fps_hot=80))
    b = analyze(synth(t_eq=41.0, tau=480))
    delta = compare(a, b)
    assert delta["t_eq_delta_c"] < -5
    assert delta["b_never_crosses"] is True


def test_parse_csv_aliases_and_tenths_of_degree(tmp_path):
    path = tmp_path / "log.csv"
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["时间", "电池温度", "帧率"])
        for i in range(10):
            w.writerow([i * 10, 320 + i * 5, 120])  # 32.0C, 32.5C, ...
    samples = parse_csv(path)
    assert samples[0].temp == pytest.approx(32.0)
    assert samples[0].fps == 120
    assert samples[-1].t == 90


def test_parse_csv_clock_timestamps(tmp_path):
    path = tmp_path / "log.csv"
    path.write_text("timestamp,temp\n"
                    "2026-12-29 00:00:00,32.0\n"
                    "2026-12-29 00:01:00,33.0\n"
                    "2026-12-29 00:02:00,34.0\n"
                    "2026-12-29 00:03:00,35.0\n"
                    "2026-12-29 00:04:00,36.0\n")
    samples = parse_csv(path)
    assert samples[-1].t == 240


def test_parse_csv_too_few_rows(tmp_path):
    path = tmp_path / "log.csv"
    path.write_text("time,temp\n0,32\n10,33\n")
    with pytest.raises(ValueError):
        parse_csv(path)


def test_sparkline_shape():
    line = sparkline([float(i) for i in range(100)], width=20)
    assert len(line) == 20
    assert line[0] == "▁" and line[-1] == "█"


def test_cli_analyze_and_compare(tmp_path, capsys):
    for name, kwargs in (("bare.csv", dict(fps_hot=80)),
                         ("cooler.csv", dict(t_eq=41.0, tau=480))):
        with open(tmp_path / name, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["elapsed_s", "battery_temp", "fps"])
            for s in synth(**kwargs):
                w.writerow([s.t, f"{s.temp:.2f}", s.fps or 120])
    assert main(["analyze", str(tmp_path / "bare.csv"),
                 "--what-if", "0.8"]) == 0
    out = capsys.readouterr().out
    assert "equilibrium" in out and "what-if" in out
    assert main(["compare", str(tmp_path / "bare.csv"),
                 str(tmp_path / "cooler.csv")]) == 0
    assert "never reaches" in capsys.readouterr().out
    assert main(["analyze", str(tmp_path / "missing.csv")]) == 2
