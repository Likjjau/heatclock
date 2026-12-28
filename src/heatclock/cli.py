"""heatclock CLI: analyze / compare phone temperature logs."""
from __future__ import annotations

import argparse
import json
import sys

from .core import analyze, compare, fit_heating_curve, parse_csv, what_if


def _fmt_crossing(seconds: float | None, threshold: float) -> str:
    if seconds is None:
        return f"never reaches {threshold:.0f}°C (equilibrium is below it)"
    if seconds == 0:
        return f"already at/above {threshold:.0f}°C when the log starts"
    return f"reaches {threshold:.0f}°C at ~{seconds / 60:.1f} min into the session"


def _print_report(name: str, r: dict) -> None:
    fit = r["fit"]
    print(f"== {name} ==")
    print(f"log: {r['samples']} samples over {r['duration_s'] / 60:.1f} min, "
          f"{r['temp_start_c']:.1f}°C -> {r['temp_end_c']:.1f}°C "
          f"(max {r['temp_max_c']:.1f}°C)")
    print(f"temp curve: {r['sparkline']}")
    print(f"equilibrium (where it is heading): {fit['t_eq_c']:.1f}°C")
    print(f"thermal time constant tau: {fit['tau_s'] / 60:.1f} min "
          f"(~63% of the way there in one tau)")
    print(f"fit quality: R²={fit['r2']:.3f}, RMSE={fit['rmse_c']:.2f}°C, "
          f"confidence={fit['confidence']}")
    for note in fit["notes"]:
        print(f"  note: {note}")
    print(_fmt_crossing(r["crossing_s"], r["threshold_c"]))
    preds = "  ".join(f"{k}={v:.1f}°C" for k, v in r["predicted_temp_c"].items())
    print(f"predicted temperature: {preds}")
    thr = r["throttle"]
    if thr:
        print(f"throttling detected: FPS {thr['baseline_fps']:.0f} -> "
              f"{thr['fps_after_median']:.0f} (-{thr['drop_pct']:.0f}%) starting "
              f"~{thr['onset_s'] / 60:.1f} min at {thr['onset_temp_c']:.1f}°C")
    elif r["fps_at_equilibrium"] is not None:
        print(f"no sustained FPS drop yet; FPS-vs-temp trend suggests "
              f"~{r['fps_at_equilibrium']:.0f} FPS at equilibrium")
    if "power_w_median" in r:
        print(f"median power draw: {r['power_w_median']:.1f} W")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="heatclock",
        description="Fit a phone heating curve from a short temperature log "
                    "and predict when it will throttle.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_an = sub.add_parser("analyze", help="analyze one CSV log")
    p_an.add_argument("csv")
    p_an.add_argument("--threshold", type=float, default=43.0,
                      help="throttle threshold in °C (default 43)")
    p_an.add_argument("--ambient", type=float, default=25.0,
                      help="room temperature in °C, for --what-if (default 25)")
    p_an.add_argument("--what-if", type=float, action="append", default=[],
                      metavar="SCALE",
                      help="heat-input scale to simulate, e.g. 0.8 for "
                           "'20%% less heat' (fps cap, cooler, unplug). Repeatable.")
    p_an.add_argument("--json", action="store_true")
    p_an.add_argument("--markdown", action="store_true")

    p_cmp = sub.add_parser("compare", help="compare two logs (A vs B, e.g. bare vs cooler)")
    p_cmp.add_argument("csv_a")
    p_cmp.add_argument("csv_b")
    p_cmp.add_argument("--threshold", type=float, default=43.0)
    p_cmp.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "analyze":
            samples = parse_csv(args.csv)
            result = analyze(samples, threshold=args.threshold, ambient=args.ambient)
            scenarios = []
            if args.what_if:
                fit = fit_heating_curve(samples)
                scenarios = [what_if(fit, args.ambient, s, args.threshold)
                             for s in args.what_if]
                result["what_if"] = scenarios
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            elif args.markdown:
                fit = result["fit"]
                print(f"# heatclock report: {args.csv}\n")
                print(f"- Equilibrium temperature: **{fit['t_eq_c']:.1f}°C** "
                      f"(tau {fit['tau_s'] / 60:.1f} min, R² {fit['r2']:.3f}, "
                      f"confidence {fit['confidence']})")
                print(f"- {_fmt_crossing(result['crossing_s'], args.threshold)}")
                for sc in scenarios:
                    print(f"- Heat ×{sc['power_scale']:.2f}: equilibrium "
                          f"{sc['t_eq_c']:.1f}°C, "
                          f"{_fmt_crossing(sc['crossing_s'], args.threshold)}")
            else:
                _print_report(args.csv, result)
                for sc in scenarios:
                    print(f"what-if heat ×{sc['power_scale']:.2f}: equilibrium "
                          f"{sc['t_eq_c']:.1f}°C, "
                          f"{_fmt_crossing(sc['crossing_s'], args.threshold)}")
            return 0

        # compare
        ra = analyze(parse_csv(args.csv_a), threshold=args.threshold)
        rb = analyze(parse_csv(args.csv_b), threshold=args.threshold)
        delta = compare(ra, rb)
        if args.json:
            print(json.dumps({"a": ra, "b": rb, "delta": delta},
                             ensure_ascii=False, indent=2))
        else:
            _print_report(f"A: {args.csv_a}", ra)
            print()
            _print_report(f"B: {args.csv_b}", rb)
            print()
            print(f"== B vs A ==")
            print(f"equilibrium: {delta['t_eq_delta_c']:+.1f}°C, "
                  f"tau: {delta['tau_delta_s'] / 60:+.1f} min")
            if delta["b_never_crosses"]:
                print(f"B never reaches {args.threshold:.0f}°C; A did at "
                      f"~{delta['crossing_a_s'] / 60:.1f} min")
            elif delta["crossing_gain_s"] is not None:
                print(f"time to {args.threshold:.0f}°C: "
                      f"{delta['crossing_gain_s'] / 60:+.1f} min")
        return 0
    except (ValueError, FileNotFoundError) as exc:
        print(f"heatclock: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
