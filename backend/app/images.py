"""Обработка фото: поворот по EXIF, WebP 1280px + превью 400px, перцептивный хэш для поиска дублей."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageOps

try:  # фото с iPhone приходят в HEIC
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

Image.MAX_IMAGE_PIXELS = 60_000_000
BIG, THUMB = 1280, 400


class BadImage(ValueError):
    pass


def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)
    m = np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * n)) * np.sqrt(2 / n)
    m[0] /= np.sqrt(2)
    return m


_D32 = _dct_matrix(32)


def phash(im: Image.Image) -> str:
    """pHash: 32×32 в градациях серого → DCT → 8×8 низких частот → бит «выше медианы».

    Хэш устойчив к пересжатию, смене размера, лёгкой цветокоррекции и обрезке в несколько процентов по краям —
    так ловятся «украденные» фото из чужих объявлений.
    """
    g = np.asarray(im.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    d = _D32 @ g @ _D32.T
    low = d[:8, :8].flatten()
    med = np.median(low[1:])
    bits = low > med
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def _webp(im: Image.Image, side: int, q: int) -> bytes:
    im = im.copy()
    im.thumbnail((side, side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=q, method=5)
    return buf.getvalue()


def process(data: bytes) -> dict:
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:
        raise BadImage("не удалось открыть изображение") from e
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, "white")
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
    elif im.mode == "L":
        im = im.convert("RGB")
    w, h = im.size
    if min(w, h) < 300:
        raise BadImage("фото слишком маленькое: нужно от 300 px по короткой стороне")
    big = _webp(im, BIG, 82)
    thumb = _webp(ImageOps.fit(im, (THUMB, THUMB), Image.Resampling.LANCZOS), THUMB, 78)
    scale = min(1.0, BIG / max(w, h))
    return {"big": big, "thumb": thumb, "width": round(w * scale), "height": round(h * scale), "phash": phash(im)}
