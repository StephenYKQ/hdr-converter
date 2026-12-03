"""Resolve-style global Primaries. UI mapping is deliberately separate from math.

Model: Thatcher Freeman's empirically reconstructed DaVinci LGGO, Lum Mix=0.
See docs/primaries-model.md and THIRD_PARTY_NOTICES.md. Not a claim of exact
Blackmagic implementation or of matching Resolve's default luminance mixer.
"""
from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class Primaries:
    lift: float = 0.0
    gamma: float = 0.0
    gain: float = 1.0
    offset: float = 25.0

    def validate(self):
        limits = {"lift": (-1., 1.), "gamma": (-1., 1.),
                  "gain": (0., 10.), "offset": (-100., 100.)}
        for name, (lo, hi) in limits.items():
            v = getattr(self, name)
            if not math.isfinite(v) or not lo <= v <= hi:
                raise ValueError(f"{name} must be between {lo:g} and {hi:g}.")

    @property
    def neutral(self):
        return self == Primaries()


@dataclass(frozen=True)
class GradeCoefficients:
    slope: float
    intercept: float
    exponent: float


def map_primaries(ui: Primaries) -> GradeCoefficients:
    ui.validate()
    lift = 2.0 * ui.lift
    # Algebraic simplification of black/white-point form avoids 1/gain and
    # 1/(1-lift), including their removable singularities at gain=0, lift=1.
    denominator = 1.0 - lift + ui.gain * lift
    if abs(denominator) < 1e-7:
        raise ValueError("Singular Lift/Gain response. Adjust Lift or Gain.")
    slope = ui.gain * (1.0 - lift) / denominator
    intercept = ui.gain * lift / denominator + (ui.offset - 25.) * 0.00733137392
    exponent = 1.0 - 4.0 * ui.gamma if ui.gamma <= 0 else 1.0 / (1.0 + 4.0 * ui.gamma)
    return GradeCoefficients(slope, intercept, exponent)


def apply_primaries(rgb: np.ndarray, ui: Primaries) -> np.ndarray:
    """Normalized source RGB codes -> graded codes. No transfer/gamut or clamp.

    Identical scalar curve for R/G/B, without per-channel or chroma controls.
    Alpha is kept outside this function. Neutral returns the input unchanged.
    """
    c = map_primaries(ui)
    if ui.neutral:
        return rgb
    z = rgb * np.float32(c.slope) + np.float32(c.intercept)
    result = np.copysign(np.power(np.abs(z), np.float32(c.exponent)), z)
    if not np.isfinite(result).all():
        raise ValueError("Grading exceeds the floating-point range. Reduce the parameters.")
    return result
