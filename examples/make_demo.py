#!/usr/bin/env python3
"""Generate two synthetic logs: bare phone vs clip-on cooler.

Bare:  T_eq=48C, tau=600s, starts 32C, FPS 120 -> ~82 after throttling.
Cooler: T_eq=41C, tau=480s, starts 32C, FPS holds ~118.
Then try:
    heatclock analyze demo_bare.csv --what-if 0.85 --what-if 0.7
    heatclock compare demo_bare.csv demo_cooler.csv
"""
import csv
import math
import random

random.seed(20261229)


def write(path, t_eq, tau, start, minutes=12, fps_hot=None):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["elapsed_s", "battery_temp", "fps", "power_w"])
        for t in range(0, minutes * 60 + 1, 5):
            temp = t_eq + (start - t_eq) * math.exp(-t / tau)
            temp += random.gauss(0, 0.15)
            if fps_hot is None or temp < 43:
                fps = 120 + random.gauss(0, 1.5)
            else:  # throttled: fps sags as it gets hotter
                fps = max(fps_hot, 120 - (temp - 43) * 18) + random.gauss(0, 2)
            w.writerow([t, f"{temp:.2f}", f"{fps:.1f}", f"{6.5 + random.gauss(0, 0.3):.2f}"])
    print("wrote", path)


if __name__ == "__main__":
    write("demo_bare.csv", t_eq=48.0, tau=600, start=32.0, minutes=15, fps_hot=80)
    write("demo_cooler.csv", t_eq=41.0, tau=480, start=32.0, minutes=15)
