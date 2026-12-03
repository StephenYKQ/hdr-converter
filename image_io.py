"""Decode sample codes once, without ICC, transfer, orientation or bit-depth edits."""
from dataclasses import dataclass
from pathlib import Path
from collections import OrderedDict
import threading
import numpy as np
import tifffile
import imagecodecs
from PIL import Image

SUPPORTED_EXTENSIONS = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp",
                        ".webp", ".jp2", ".j2k", ".jxl", ".tga", ".qoi", ".hdr", ".exr",
                        ".avif", ".gif"}


def inspect_image(path, cache=None):
    """Read dimensions and on-disk size without decoding ordinary image pixels.

    Less common codecs fall back to the shared decode cache so export can
    reuse those samples. Never invokes ICC or transfer-function conversion.
    """
    path = Path(path)
    size = path.stat().st_size
    if path.suffix.lower() in {'.tif', '.tiff'}:
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            return page.imagewidth, page.imagelength, size
    try:
        with Image.open(path) as image:
            return *image.size, size
    except (OSError, SyntaxError):
        image = cache.get(path) if cache is not None else decode_image(path)
        return *image.size, size


@dataclass(frozen=True)
class DecodedImage:
    pixels: np.ndarray
    alpha: np.ndarray | None
    metadata: dict
    path: Path
    associated_alpha: bool = False

    @property
    def size(self):
        return self.pixels.shape[1], self.pixels.shape[0]

    @property
    def nbytes(self):
        return self.pixels.nbytes + (self.alpha.nbytes if self.alpha is not None else 0)

    def normalized(self):
        # Float64 keeps 32-bit integer code values distinct through LGGO.
        work_dtype = np.float64 if self.pixels.dtype.kind == 'u' and self.pixels.dtype.itemsize >= 4 else np.float32
        a = self.pixels.astype(work_dtype)
        if self.pixels.dtype.kind == "u":
            a *= work_dtype(1.0 / np.iinfo(self.pixels.dtype).max)
        elif self.pixels.dtype.kind == "b":
            pass
        elif self.pixels.dtype.kind != "f":
            raise ValueError(f"Unsupported signed integer samples: {self.pixels.dtype}")
        return np.ascontiguousarray(a)

    def normalized_alpha(self):
        if self.alpha is None:
            return None
        work_dtype = np.float64 if self.alpha.dtype.kind == 'u' and self.alpha.dtype.itemsize >= 4 else np.float32
        a = self.alpha.astype(work_dtype)
        if self.alpha.dtype.kind == "u":
            a *= work_dtype(1.0 / np.iinfo(self.alpha.dtype).max)
        return np.clip(a[..., None], 0., 1.)


def decode_image(path: str | Path) -> DecodedImage:
    path = Path(path).resolve()
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported still-image format: {ext}")
    metadata = {}
    associated = False
    if ext in {".tif", ".tiff"}:
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            if int(page.photometric) not in (1, 2):
                raise ValueError("TIFF must contain RGB or MINISBLACK grayscale samples.")
            arr = page.asarray()
            if page.planarconfig == 2:
                arr = np.moveaxis(arr, 0, -1)
            associated = bool(page.extrasamples and int(page.extrasamples[0]) == 1)
            metadata = {"icc_profile": page.tags[34675].value if 34675 in page.tags else None,
                        "description": page.description, "photometric": int(page.photometric),
                        "bits_per_sample": page.bitspersample}
    else:
        data = path.read_bytes()
        decoders = {".png": imagecodecs.png_decode, ".jpg": imagecodecs.jpeg_decode,
                    ".jpeg": imagecodecs.jpeg_decode, ".bmp": imagecodecs.bmp_decode,
                    ".webp": imagecodecs.webp_decode, ".jp2": imagecodecs.jpeg2k_decode,
                    ".j2k": imagecodecs.jpeg2k_decode, ".jxl": imagecodecs.jpegxl_decode,
                    ".tga": imagecodecs.tga_decode, ".qoi": imagecodecs.qoi_decode,
                    ".hdr": imagecodecs.rgbe_decode, ".exr": imagecodecs.exr_decode,
                    ".avif": imagecodecs.avif_decode, ".gif": imagecodecs.gif_decode}
        arr = decoders[ext](data)
        # Read headers only: Image.open does not decode/load RGB pixels here.
        try:
            with Image.open(path) as im:
                metadata = dict(im.info)
                metadata["source_mode"] = im.mode
                # Animated formats intentionally use the first still frame.
                if im.mode == "CMYK":
                    raise ValueError("CMYK JPEG must be converted to RGB before import.")
        except (OSError, SyntaxError):
            pass
    if arr.ndim == 2:
        arr = arr[..., None]
    if arr.ndim != 3 or arr.shape[-1] not in (1, 2, 3, 4):
        raise ValueError(f"Unsupported channel layout: {arr.shape}")
    if arr.dtype.kind not in "ufb" or (arr.dtype.kind == "f" and not np.isfinite(arr).all()):
        raise ValueError(f"Unsupported sample type or non-finite samples: {arr.dtype}")
    alpha = arr[..., -1] if arr.shape[-1] in (2, 4) else None
    rgb = arr[..., :1] if arr.shape[-1] in (1, 2) else arr[..., :3]
    if rgb.shape[-1] == 1:
        rgb = np.repeat(rgb, 3, axis=-1)
    rgb = np.ascontiguousarray(rgb)
    rgb.flags.writeable = False
    if alpha is not None:
        alpha = np.ascontiguousarray(alpha)
        alpha.flags.writeable = False
    return DecodedImage(rgb, alpha, metadata, path, associated)


class DecodeCache:
    """Bounded raw-sample LRU for repeated exports, keyed by file revision."""
    def __init__(self, max_bytes=512 * 1024 * 1024):
        self.max_bytes = max_bytes
        self._items = OrderedDict()
        self._lock = threading.Lock()

    def get(self, path):
        path = Path(path).resolve()
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            image = decode_image(path)
            self._items[key] = image
            # Keep the active image, even if larger than the budget.
            while len(self._items) > 1 and sum(x.nbytes for x in self._items.values()) > self.max_bytes:
                self._items.popitem(last=False)
            return image
