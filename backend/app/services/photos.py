"""Normalize untrusted listing images before storing them with the station."""

from base64 import b64decode
from io import BytesIO
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps


def normalize(encoded: str) -> bytes:
    try:
        raw = b64decode(encoded, validate=True)
        if len(raw) > 5 * 1024**2:
            raise ValueError
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 20_000_000 or getattr(
                image, "is_animated", False
            ):
                raise ValueError
            image.thumbnail((1440, 1440))
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.info.clear()
            out = BytesIO()
            clean.save(out, "JPEG", quality=85)
            return out.getvalue()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(
            422, "Choose a still JPEG, PNG or WebP up to 5 MB and 20 megapixels."
        ) from exc


def save(db, station, encoded):
    if encoded is None:
        db.execute("DELETE FROM station_photos WHERE station=?", (station,))
        return
    db.execute(
        """INSERT INTO station_photos(station,revision,jpeg) VALUES(?,?,?)
           ON CONFLICT(station) DO UPDATE SET revision=excluded.revision,jpeg=excluded.jpeg""",
        (station, uuid4().hex, normalize(encoded)),
    )
