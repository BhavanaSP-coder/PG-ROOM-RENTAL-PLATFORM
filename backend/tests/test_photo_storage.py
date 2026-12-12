"""Resident photos are validated and written outside the relational database."""
import base64
import dataclasses
from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image

from app.config import settings
from app.services import photo_storage


def test_photo_write_and_read_use_private_filesystem_path(tmp_path, monkeypatch):
    monkeypatch.setattr(photo_storage, "settings", dataclasses.replace(settings, photo_storage_dir=tmp_path))
    image_bytes = BytesIO()
    Image.new("RGB", (1, 1), "white").save(image_bytes, format="PNG")
    png = image_bytes.getvalue()
    path, media_type = photo_storage.save_data_url("data:image/png;base64," + base64.b64encode(png).decode())
    assert path and media_type == "image/png"
    assert photo_storage.read_photo(path) == png
    assert list(tmp_path.iterdir()) == [tmp_path / path]


def test_photo_declared_type_must_match_file_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(photo_storage, "settings", dataclasses.replace(settings, photo_storage_dir=tmp_path))
    jpeg_header_as_png = base64.b64encode(b"\xff\xd8\xffnot-a-png").decode()
    with pytest.raises(HTTPException) as error:
        photo_storage.save_data_url("data:image/png;base64," + jpeg_header_as_png)
    assert "not a valid" in error.value.detail


def test_photo_size_limit_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(photo_storage, "settings", dataclasses.replace(settings, photo_storage_dir=tmp_path))
    oversized = b"\x89PNG\r\n\x1a\n" + b"x" * 1_400_000
    payload = base64.b64encode(oversized).decode()
    with pytest.raises(HTTPException) as error:
        photo_storage.save_data_url("data:image/png;base64," + payload)
    assert "smaller than 1.4 MB" in error.value.detail
