# HEVC export controls

The application exports one PQ HEVC I-frame in an MP4 container, one second
at 1 fps, with mastering-display and content-light metadata. By default the
output primaries match the selected input primaries and data levels are Full.
Choose BT.2020 or P3-D65 primaries, Main10 4:2:0 or Main10 4:2:2, and Full or
Video data levels. Odd dimensions are extended at the edge to satisfy the
selected chroma subsampling. FFprobe verifies the resulting stream and frame.

The UI uses Deliver-style terminology documented in Blackmagic's Colorist
Guide to DaVinci Resolve 20 (printed pages 438-439):
https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Colorist-Guide.pdf

- Encoding Profile: Main10 4:2:0 or Main10 4:2:2.
- Data Levels: Full (default) or Video.
- Color Space: Match Input (default), BT.2020, or P3-D65.
- Quality / Automatic: Best, High, Medium, Low.
- Quality / Restrict to: bitrate in Kb/s.

The encoder is **x265**, not Resolve's native/Apple/NVIDIA encoder. The
Automatic labels are application quality presets: Best=CRF8, High=CRF16,
Medium=CRF23, Low=CRF28. They do not claim to reproduce Resolve's quality
algorithm. Resolve's Automatic quality implementation is not public.
Restrict to sets x265 target bitrate and VBV max rate to the requested value,
with a 2-second VBV buffer. Codec headers and a single I-frame can make the
file's total bits per second exceed the target; this is not a strict file-size
limit. Frame rate, key-frame interval and frame reordering have no useful
choices for a single-frame export and are fixed rather than exposed.

JPEG controls (including Gain Map settings) are absent from HEVC mode. HEVC
controls are absent from JPEG mode. Hidden edits are ignored when collecting
settings, preventing irrelevant validation errors.
