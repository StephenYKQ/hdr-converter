# HDR Converter

A desktop tool for grading PQ HDR still images and exporting Ultra HDR JPEG, Apple Adaptive HDR HEIC, Apple Gain Map HEIC, or single-frame PQ HEVC MP4.

English | [简体中文](README_SC.md)

![HDR Converter interface](docs/GUI.png)

## ✨ Features

- **Four output choices**: Ultra HDR JPEG, Adaptive HDR HEIC, Apple Gain Map, or single-frame PQ HEVC MP4.
- **Wide input support**: TIFF, PNG, JPEG, BMP, WebP, JPEG 2000, JPEG XL, TGA, QOI, Radiance HDR, OpenEXR, AVIF and GIF (first frame).
- **Primaries controls**: Lift, Gamma, Gain and Offset, with numeric entry, mouse-wheel adjustment, draggable controls and individual reset.
- **Color-space selection**: Display P3-D65 PQ or BT.2020 PQ. The transfer function is fixed to PQ (ST 2084).
- **Resize controls**: Set width or height in pixels or percentages, with a locked aspect ratio or independent dimensions.
- **HEVC settings**: Match input primaries or choose BT.2020/P3-D65, select Main10 or Main10 4:2:2, and choose Full or Video data levels.
- **Two Apple HEIC formats**: On macOS 15+, choose Adaptive HDR or the legacy Apple Gain Map format.
- **Batch workflow**: Drag and drop files, reuse decoded image data, cancel queued work, and follow per-file export logs.

The interface is intentionally compact and does not include an image preview.

## 📦 Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/) for installing the Python dependencies
- FFmpeg with `libx265` and `zscale` support for HEVC export
- A compatible `libultrahdr` runtime for Ultra HDR JPEG export (the repository includes prebuilt runtime libraries for macOS and Windows)
- macOS 15+ for Apple HEIC export; the source checkout builds its small ImageIO/Core Image writer with `swiftc` on first use

## 🚀 Quick start

The v1.1.0 release provides source code. Build the standalone macOS app locally using the instructions below.

```bash
uv sync
uv run python gui.py
```

On macOS 15+, the CLI can select either Apple HEIC format explicitly:

```bash
uv run python convert.py input.tif output.heic --input-color-space p3 --output-format apple_gainmap
uv run python convert.py input.tif output.legacy.heic --input-color-space p3 --output-format apple_gainmap_legacy
```

On macOS, `run_gui.command` launches the GUI from an existing `.venv` or `.venv-mac` environment. It does not create the environment or install dependencies.

The macOS app bundle is built for Apple Silicon with:

```bash
scripts/build_apple_gainmap_writer.sh
.venv-mac/bin/pyinstaller --noconfirm HDRConverter.spec
```

The build writes `dist/HDR Converter.app`. Building the Apple Gain Map writer requires Xcode Command Line Tools. The spec expects FFmpeg and FFprobe at `/opt/homebrew/bin/ffmpeg` and `/opt/homebrew/bin/ffprobe` and bundles them into the app. Review their licenses and source-availability requirements before redistributing a built app.

## 🖼️ Image processing

HDR Converter reads the source pixel values without applying an ICC transform or changing the input transfer function. It applies the Lift, Gamma, Gain and Offset controls, maps the selected primaries into the output pipeline, and exports the requested format. The current pipeline accepts PQ (ST 2084) input only.

For HEVC MP4, the output is a single-frame PQ video. It defaults to the input primaries and Full data levels; BT.2020, P3-D65, Main10, Main10 4:2:2, and Video levels are available as options. The encoder writes HDR10 mastering-display and content-light metadata and verifies the completed file.

For Ultra HDR JPEG, the output contains an SDR base image and an HDR gain map, with ISO 21496-1 metadata and legacy `hdrgm:` XMP for compatibility.

Adaptive HDR HEIC preserves the SDR base, RGB gain-map samples and ISO parameters from the Ultra HDR output (macOS 15+ / iOS 18+). Apple Gain Map is the legacy format: it keeps the SDR base and uses a monochrome map with Apple's MakerNote/XMP metadata. Legacy mode can change saturated highlight colors and darker HDR regions because it has one luminance channel and supports positive boosts only. HEIC recompression is lossy. See [HEIC validation and compatibility](docs/apple-gainmap-heic.md) for measured results and limitations.

See [the primaries model](docs/primaries-model.md) and [HEVC export controls](docs/hevc-export.md) for implementation details.

## 📁 Project files

```text
hdr-converter/
├── assets/                 # App icon source and macOS icon
├── docs/                   # Color model, export notes and GUI screenshot
├── libultrahdr/            # Vendored Ultra HDR encoder source
├── licenses/               # Third-party license copies
├── scripts/                # Native-library and Apple Gain Map build helpers
├── tests/                  # Pipeline and GUI checks
├── tools/                  # Conversion and diagnostic utilities
├── gui.py                  # Desktop interface
├── processing.py           # Grading and output pipeline
├── exporter.py             # Ultra HDR JPEG and HEVC export
├── apple_gainmap.py        # Apple-compatible ISO Gain Map HEIC export
├── image_io.py             # Still-image decoding and cache
├── HDRConverter.spec       # Apple Silicon macOS app build
├── README.md
└── README_SC.md
```

Large local test-image collections, generated exports, virtual environments and build outputs are excluded by `.gitignore`.

## 🔄 Changelog

### v1.1.0 (2026-12-05)

- Adds Adaptive HDR HEIC and Apple Gain Map HEIC exports on macOS.
- Adds HEVC input-matching/BT.2020/P3-D65 output, Main10 4:2:2, and selectable Full/Video levels.
- Supports resize dimensions in pixels or percentages with a single controlling axis when aspect ratio is locked.
- Shows all format settings, unifies layouts and Gain Map labels, uses ST2084 input labels, and clears the window title.
- Improves button responsiveness and avoids layout shifts when switching formats or enabling Resize.

### v1.0.0 (2026-12-03)

- First public release as HDR Converter.
- Extends the upstream PQ TIFF to Ultra HDR JPEG converter with desktop grading and batch export, broader still-image input support, resizing and HEVC Main10 PQ output.
- Provides English and Simplified Chinese documentation.

## 📚 Project lineage and acknowledgements

HDR Converter is based on [OwenYou/hdr-tiff-to-uhdr-jpg](https://github.com/OwenYou/hdr-tiff-to-uhdr-jpg), which provides the original PQ TIFF to Ultra HDR JPEG pipeline and its `libultrahdr` integration. This project extends that work with the desktop interface, additional image decoders, Lift/Gamma/Gain/Offset grading, resizing, HEVC Main10 PQ export, and batch-processing features described above. HDR Converter is an independent project and is not affiliated with the upstream author.

The upstream repository did not contain a `LICENSE` file when checked for this release. Acknowledging the source does not grant permission to redistribute it. Confirm the applicable license or obtain permission from the upstream author before publishing the derived source. This repository does not add a license for upstream-derived code.

The Resolve-style Lift/Gamma/Gain/Offset model and empirical Offset scale are adapted from [DaVinci LGGO.dctl](https://github.com/thatcherfreeman/utility-dctls/blob/main/Utilities/DaVinci%20LGGO.dctl), under the MIT License; details and required notice are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

`libultrahdr` is licensed under Apache-2.0. See its included license files, [NOTICE.md](NOTICE.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for source modifications and bundled-component notes.

The ImageIO/Core Image auxiliary-image export approach is adapted from [chemharuka/toGainMapHDR](https://github.com/chemharuka/toGainMapHDR), under the MIT License. Its license copy and the attribution are in `licenses/toGainMapHDR/` and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## 🤝 Contributing

Suggestions, bug reports and improvements are welcome. Please include your operating system, Python version, input format and relevant export log when reporting a problem. Do not attach private or copyrighted test images unless you have permission to share them.

## 👨‍💻 Author

**Stephen Yang Kaiqi 杨锴埼**

- Website: [stecage.com](https://stecage.com)
- GitHub: [StephenYKQ](https://github.com/StephenYKQ)

AI assistance: OpenAI Codex assisted with the v1.0.0 release documentation and project rebranding, and the v1.1.0 Apple Adaptive and Legacy Gain Map HEIC implementation.
