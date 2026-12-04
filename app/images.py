"""Shared picture handling for uploads: check the file really is a picture, turn it upright, drop all metadata.

Used for meme pictures (app/memes.py) and players' hunt photos (app/photos.py)."""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
MAX_PIXELS = 40_000_000  # refuse "decompression bomb" images before decoding them


def load_upright(data: bytes, max_bytes: int) -> Image.Image:
    """Opens an uploaded PNG/JPEG/WebP, applies the phone's rotation flag and returns plain pixels
    (RGB, or RGBA when the picture has transparency). Raises ValueError with a readable message."""
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > max_bytes:
        raise ValueError(f"The file is larger than {max_bytes // (1024 * 1024)} MB.")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise ValueError("Only PNG, JPEG or WebP pictures are accepted.")
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("The picture has too many pixels.")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("This file is not a readable picture.")
    img = ImageOps.exif_transpose(img)  # respect the rotation flag before the metadata is dropped
    return img.convert("RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB")
