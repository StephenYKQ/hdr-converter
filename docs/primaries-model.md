# Source-code-domain Primaries

The UI presents Lift 0.00, Gamma 0.00, Gain 1.00 and Offset 25.00.
One wheel detent changes Lift/Gamma/Gain by 0.01 and Offset by 1.00.
The control strip also supports horizontal dragging, at four pixels per step.

## Evidence and scope

Blackmagic's training manuals document the display defaults and qualitative
response, but do not disclose a complete numerical implementation:
https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-18-Beginners-Guide.pdf

The implemented reconstruction follows Thatcher Freeman's DaVinci LGGO DCTL:
https://github.com/thatcherfreeman/utility-dctls/blob/main/Utilities/DaVinci%20LGGO.dctl
https://github.com/thatcherfreeman/utility-dctls#davinci-lggo-dctl

Its stated scope is Resolve global Primaries with **Lum Mix = 0**. The empirical
Offset scale is 0.00733137392 per UI unit. This is not a claim of exact matching
to Blackmagic's proprietary implementation, Resolve's default luminance mixer,
or every Resolve version. The MIT attribution is in THIRD_PARTY_NOTICES.md.

## Mapping and algorithm

For displayed values L, Gamma, G, O:

- l = 2 L
- o = (O - 25) * 0.00733137392
- p = 1 - 4 Gamma when Gamma <= 0; otherwise p = 1 / (1 + 4 Gamma)
- d = 1 - l + G l
- slope = G (1 - l) / d
- intercept = G l / d + o
- z = slope x + intercept
- y = copysign(abs(z)^p, z)

The affine form is algebraically equivalent to the DCTL's black/white-point
form away from singularities and avoids its removable divisions by zero.
Combinations with abs(d) < 1e-7 are rejected. Signed values and values above
one remain unclipped at this stage. Neutral settings return the original array.
The same curve is applied to each RGB sample; Alpha is separate.

`grading.map_primaries` owns UI calibration; `grading.apply_primaries` applies
the mapped coefficients. Neither function reads metadata or performs EOTF,
primaries conversion, tone mapping or resampling.

## Processing

Decode native samples -> normalize storage range -> LGGO -> existing PQ pipeline.
All inputs are explicitly P3-D65 or BT.2020 **PQ**. File extensions, ICC profiles,
and bit depth never silently select sRGB, HLG or linear interpretations.
TIFF uses tifffile; other formats use imagecodecs. ICC metadata remains in the
decoded record without automatic application. Source files are never rewritten.
At default settings, native RGB16 TIFF uses the previous normalization and
color conversion, verified bit-for-bit in regression tests. Resizing and Alpha
composition occur in linear light only after LGGO. No image preview exists.

## Further calibration

Export a 16-bit neutral ramp and RGB ramps from the target Resolve version,
with global Primaries and Lum Mix=0. Measure isolated +/- parameter steps and
combined settings, including negatives and headroom. Fit only map_primaries,
record the Resolve version, project color management and residual errors.
No measured Resolve exports were supplied in this task; the existing tests
verify the documented reconstruction, not independent Resolve equivalence.
