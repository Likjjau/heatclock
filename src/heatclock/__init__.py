"""heatclock — predict phone thermal throttling from a short temperature log."""
from .core import (Fit, Sample, analyze, compare, detect_throttle,
                   fit_heating_curve, parse_csv, what_if)

__version__ = "0.1.0"
__all__ = ["Fit", "Sample", "analyze", "compare", "detect_throttle",
           "fit_heating_curve", "parse_csv", "what_if", "__version__"]
