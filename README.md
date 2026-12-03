# HDR Converter

A desktop tool for grading PQ HDR still images and exporting them as Ultra HDR JPEG or single-frame HEVC Main10 MP4.

English | [简体中文](README_SC.md)

![HDR Converter interface](docs/GUI.png)

## ✨ Features

- **Two output formats**: Ultra HDR JPEG with an ISO 21496-1 gain map, or HEVC Main10 PQ MP4.
- **Wide input support**: TIFF, PNG, JPEG, BMP, WebP, JPEG 2000, JPEG XL, TGA, QOI, Radiance HDR, OpenEXR, AVIF and GIF (first frame).
- **Primaries controls**: Lift, Gamma, Gain and Offset, with numeric entry, mouse-wheel adjustment, draggable controls and individual reset.
- **Color-space selection**: Display P3-D65 PQ or BT.2020 PQ. The transfer function is fixed to PQ (ST 2084).
- **Resize controls**: Set output dimensions and optionally preserve the source aspect ratio. Turn resizing off to keep the source dimensions.
- **Format-specific settings**: JPEG quality and gain-map controls, or HEVC quality and bitrate controls.
- **Batch workflow**: Drag and drop files, reuse decoded image data, cancel queued work, and follow per-file export logs.

The interface is intentionally compact and does not include an image preview.

## 📦 Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/) for installing the Python dependencies
- FFmpeg with `libx265` and `zscale` support for HEVC export
- A compatible `libultrahdr` runtime for Ultra HDR JPEG export (the repository includes prebuilt runtime libraries for macOS and Windows)

## 🚀 Quick start

The v1.0.0 release provides source code. Prebuilt standalone app downloads are not included.

```bash
uv sync
uv run python gui.py
```

On macOS, `run_gui.command` launches the GUI from an existing `.venv` or `.venv-mac` environment. It does not create the environment or install dependencies.

The macOS app bundle is built for Apple Silicon with:

```bash
.venv-mac/bin/pyinstaller --noconfirm HDRConverter.spec
```

The build writes `dist/HDR Converter.app`. The spec expects FFmpeg and FFprobe at `/opt/homebrew/bin/ffmpeg` and `/opt/homebrew/bin/ffprobe` and bundles them into the app. Review their licenses and source-availability requirements before redistributing a built app.

## 🖼️ Image processing

HDR Converter reads the source pixel values without applying an ICC transform or changing the input transfer function. It applies the Lift, Gamma, Gain and Offset controls, maps the selected primaries into the output pipeline, and exports the requested format. The current pipeline accepts PQ (ST 2084) input only.

For HEVC MP4, the output is a single frame using the Main10 profile, BT.2020 primaries, PQ transfer and BT.2020 non-constant-luminance matrix. The encoder writes HDR10 mastering-display and content-light metadata and verifies the completed file.

For Ultra HDR JPEG, the output contains an SDR base image and an HDR gain map, with ISO 21496-1 metadata and legacy `hdrgm:` XMP for compatibility.

See [the primaries model](docs/primaries-model.md) and [HEVC export controls](docs/hevc-export.md) for implementation details.

## 📁 Project files

```text
hdr-converter/
├── assets/                 # App icon source and macOS icon
├── docs/                   # Color model, export notes and GUI screenshot
├── libultrahdr/            # Vendored Ultra HDR encoder source
├── scripts/                # Native-library build helpers
├── tests/                  # Pipeline and GUI checks
├── tools/                  # Conversion and diagnostic utilities
├── gui.py                  # Desktop interface
├── processing.py           # Grading and output pipeline
├── exporter.py             # Ultra HDR JPEG and HEVC export
├── image_io.py             # Still-image decoding and cache
├── HDRConverter.spec       # Apple Silicon macOS app build
├── README.md
└── README_SC.md
```

Large local test-image collections, generated exports, virtual environments and build outputs are excluded by `.gitignore`.

## 🔄 Changelog

### v1.0.0 (2026-12-03)

- First public release as HDR Converter.
- Extends the upstream PQ TIFF to Ultra HDR JPEG converter with desktop grading and batch export, broader still-image input support, resizing and HEVC Main10 PQ output.
- Provides English and Simplified Chinese documentation.

## 📚 Project lineage and acknowledgements

HDR Converter is based on [OwenYou/hdr-tiff-to-uhdr-jpg](https://github.com/OwenYou/hdr-tiff-to-uhdr-jpg), which provides the original PQ TIFF to Ultra HDR JPEG pipeline and its `libultrahdr` integration. This project extends that work with the desktop interface, additional image decoders, Lift/Gamma/Gain/Offset grading, resizing, HEVC Main10 PQ export, and batch-processing features described above. HDR Converter is an independent project and is not affiliated with the upstream author.

The upstream repository did not contain a `LICENSE` file when checked for this release. Acknowledging the source does not grant permission to redistribute it. Confirm the applicable license or obtain permission from the upstream author before publishing the derived source. This repository does not add a license for upstream-derived code.

The Resolve-style Lift/Gamma/Gain/Offset model and empirical Offset scale are adapted from [DaVinci LGGO.dctl](https://github.com/thatcherfreeman/utility-dctls/blob/main/Utilities/DaVinci%20LGGO.dctl), under the MIT License; details and required notice are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

`libultrahdr` is licensed under Apache-2.0. See its included license files, [NOTICE.md](NOTICE.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for source modifications and bundled-component notes.

## 🤝 Contributing

Suggestions, bug reports and improvements are welcome. Please include your operating system, Python version, input format and relevant export log when reporting a problem. Do not attach private or copyrighted test images unless you have permission to share them.

## 👨‍💻 Author

**Stephen Yang Kaiqi 杨锴埼**

- Website: [stecage.com](https://stecage.com)
- GitHub: [StephenYKQ](https://github.com/StephenYKQ)

AI assistance: OpenAI Codex assisted with preparing the v1.0.0 release documentation and project rebranding.
