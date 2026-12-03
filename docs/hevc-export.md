# HEVC export controls

The application exports a single HEVC Main10 I-frame in an MP4 container,
one second at 1 fps, hvc1, 10-bit YUV 4:2:0, Video levels, BT.2020/PQ,
with mastering-display and content-light metadata. Odd dimensions are
extended by one edge pixel to satisfy 4:2:0. The existing conversion script's
zscale color conversion and ffprobe verification are reused.

The UI uses Deliver-style terminology documented in Blackmagic's Colorist
Guide to DaVinci Resolve 20 (printed pages 438-439):
https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Colorist-Guide.pdf

- Encoding Profile: Main10 (fixed).
- Data Levels: Video (fixed).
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

JPEG controls (including Gainmap settings) are absent from HEVC mode. HEVC
controls are absent from JPEG mode. Hidden edits are ignored when collecting
settings, preventing irrelevant validation errors.
