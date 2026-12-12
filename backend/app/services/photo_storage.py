"""Private filesystem storage for resident support and maintenance photos."""
import base64
from io import BytesIO
import os
import warnings
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

from ..config import settings

_FORMATS = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}


def save_data_url(data_url: str | None) -> tuple[str | None, str]:
    if not data_url:
        return None, ""
    try:
        header, encoded = data_url.split(",", 1)
        declared_type = header.removeprefix("data:").split(";", 1)[0]
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        raise HTTPException(422, "The uploaded image could not be read.") from None
    if len(raw) > 1_400_000:
        raise HTTPException(422, "Image must be smaller than 1.4 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as image:
                image_format = image.format
                if image.width * image.height > 20_000_000:
                    raise HTTPException(422, "Image dimensions must be smaller than 20 megapixels.")
                image.verify()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, "The uploaded file is not a valid JPG, PNG or WebP image.") from None
    actual_type, extension = _FORMATS.get(image_format, (None, None))
    if actual_type != declared_type:
        raise HTTPException(422, "The uploaded file is not a valid JPG, PNG or WebP image.")
    relative = f"{uuid4().hex}{extension}"
    root = settings.photo_storage_dir.resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    descriptor = os.open(root / relative, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as photo_file:
        photo_file.write(raw)
    return relative, actual_type


def read_photo(relative: str) -> bytes:
    root = settings.photo_storage_dir.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise FileNotFoundError("Stored photo is missing.")
    return path.read_bytes()


def legacy_photo(data_url: str) -> tuple[bytes, str]:
    header, encoded = data_url.split(",", 1)
    return base64.b64decode(encoded, validate=True), header.removeprefix("data:").split(";", 1)[0]
