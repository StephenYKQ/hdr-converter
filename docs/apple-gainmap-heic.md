# Apple Gain Map HEIC

Two separate output choices are available on macOS 15+:

| UI option | Gain map | GUI filename | CLI format |
| --- | --- | --- | --- |
| Adaptive HDR HEIC | ISO 21496-1 RGB | `name.heic` | `apple_gainmap` |
| Apple Gain Map HEIC | Legacy Apple single-channel | `name.legacy.heic` | `apple_gainmap_legacy` |

RGB Adaptive HDR is the choice for matching the current Ultra HDR look. It also
supports B&W SDR / color HDR. Legacy mode supports the older Apple gain-map
representation, but cannot preserve per-channel HDR color changes or negative
gains (HDR pixels darker than their SDR counterparts). Both use the same SDR
base from the existing Ultra HDR pipeline. Playback on older Apple devices has
not been verified; the exporter itself requires macOS 15+.

## Adaptive HDR conversion

1. Apply the same decoding, grading, primaries conversion and resizing as Ultra HDR.
2. Encode the current Ultra HDR rendition with all selected JPEG / gain-map settings.
3. Decode its SDR base and gain-map samples using ImageIO and Core Image.
4. Retain its color space and ISO metadata, including channel parameters, gamma,
   offsets and headroom. Write the pair as HEIC with `kCGImageAuxiliaryDataTypeISOGainMap`.
5. Reopen the HEIC and check the dimensions and presence of a readable ISO gain map.

No new SDR tone map or image-dependent headroom estimate is introduced. Quality,
Gain Map Scale, Gain Map Gamma, HDR Peak, SDR White, B&W SDR Base and Force RGB
Gain Map retain their meaning from Ultra HDR.

ImageIO encodes the RGB map with 4:2:0 chroma. For full-size gain maps the writer
duplicates samples to twice their width and height before encoding, which keeps
chroma resolution at the source map's resolution. Reduced gain maps retain their
original sampling grid to keep interpolation aligned with the JPEG. Full-size
maps therefore use more memory and can produce larger files; source map dimensions
above 16384 per side must be reduced with Gain Map Scale.

## Legacy Apple conversion

The legacy writer decodes both renditions of the current Ultra HDR reference into
extended linear Display P3. It calculates the HDR/SDR luminance ratio in strips,
then encodes a single 8-bit gain channel using Apple's Rec.709-like curve. The
headroom includes the maximum positive luminance ratio, with MakerApple keys 33
and 48 written using the corresponding piecewise mapping. Core Image supplies
the Apple legacy XMP metadata; ImageIO attaches it to the original SDR CGImage.
The output is checked for `kCGImageAuxiliaryDataTypeHDRGainMap` and the original
image dimensions.

Legacy mode supports Quality, Gain Map Scale, HDR Peak, SDR White, primaries,
grading and resizing. Gain Map Gamma is fixed by the Apple representation. B&W
SDR and Force RGB Gain Map are rejected by the CLI/API for legacy mode; select RGB
Adaptive HDR for those effects. The GUI displays only the relevant legacy controls.

## Validation

The native integration test uses synthetic PQ ramps and saturated patches,
including high-contrast colored highlights. It compares JPEG and HEIC using the
same Apple decoder in extended linear Display P3, at SDR, full HDR, and a display
headroom of 2. It checks all ISO channel metadata, the content headroom, dimensions,
no-overwrite behavior and temporary-file cleanup. Legacy checks also cover auxiliary
metadata, actual HDR highlight boosts, scaled maps, odd dimensions and black input.

Measured on Apple Silicon, macOS 15.7.3, at quality 95:

| Case | SDR PSNR | HDR PSNR | Headroom 2 PSNR |
| --- | ---: | ---: | ---: |
| Default RGB | 54.17 dB | 56.33 dB | 57.20 dB |
| Gain Map Scale 4, Gamma 1.7, Peak 2000, SDR White 203 | 53.98 dB | 55.57 dB | 55.71 dB |
| B&W SDR / color HDR | 55.00 dB | 52.77 dB | 53.60 dB |
| Resize to 65 × 41 | 50.88 dB | 52.53 dB | 52.72 dB |
| BT.2020 input with LGGO adjustments | 54.15 dB | 58.88 dB | 57.84 dB |

Legacy results on the same colored fixture (quality 95):

| Legacy case | SDR PSNR | HDR PSNR | Headroom 2 PSNR |
| --- | ---: | ---: | ---: |
| Full-size map | 54.17 dB | 39.32 dB | 29.37 dB |
| Gain Map Scale 4 | 54.17 dB | 34.11 dB | 28.69 dB |
| Resize to 65 × 41 | 50.88 dB | 37.49 dB | 26.35 dB |

The lower legacy scores reflect its single-channel reconstruction and its
different headroom adaptation, in addition to HEIC compression. It is offered as
a separate compatibility choice and does not provide the same fidelity as RGB.

PSNR is calculated in linear RGB with `max(1, peak of the reference)` as the signal
range. These are compression comparisons for these fixtures, not a guarantee for
all images or viewing applications. HEIC encoding and chroma sampling are lossy;
output pixels are not guaranteed to be identical. A physical HDR display / iPhone
Photos visual comparison has not been performed.

Run native checks in a graphical macOS environment with native codec access:

```bash
scripts/build_apple_gainmap_writer.sh
HDR_CONVERTER_NATIVE_TESTS=1 uv run python -m unittest discover -s tests -v
```

`tests/native/inspect_gainmap.swift` only supports the offline integration checks.
It is not bundled in the application. Detailed results are written to the ignored
`artifacts/heic-comparison.json` file.

## Reference

The ImageIO auxiliary-image export approach, legacy curve and MakerApple mapping were adapted from
[chemharuka/toGainMapHDR](https://github.com/chemharuka/toGainMapHDR), MIT,
commit `5dba4e2bbc06e02c3b02f4ed7ecd78f8fe1b1b02`. Required attribution and the
license copy are in `THIRD_PARTY_NOTICES.md` and `licenses/toGainMapHDR/LICENSE`.

Apple describes ISO Adaptive HDR and RGB gain maps in
[WWDC24: Use HDR for dynamic image experiences in your app](https://developer.apple.com/videos/play/wwdc2024/10177/).
The older single-channel format is documented in
[Applying Apple HDR effect to your photos](https://developer.apple.com/documentation/appkit/applying-apple-hdr-effect-to-your-photos).
