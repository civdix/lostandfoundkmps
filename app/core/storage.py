import io
import uuid
from pathlib import Path
from typing import Protocol

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import settings


class StorageValidationError(ValueError):
    """Raised when an uploaded file fails extension, MIME, size, or image checks."""


class StorageBackend(Protocol):
    """Storage interface designed so S3 can replace local filesystem storage later."""

    def save_image(self, file: UploadFile, subfolder: str = "items") -> str: ...
    def delete_file(self, relative_path: str) -> None: ...


class LocalStorageBackend:
    """Local filesystem storage backend with strict image validation."""

    def __init__(self, base_dir: Path | None = None):
        self.base_dir = base_dir or settings.upload_path
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_image(self, file: UploadFile, subfolder: str = "items") -> str:
        if not file or not file.filename:
            raise StorageValidationError("No file provided.")

        ext = Path(file.filename).suffix.lower()
        if ext not in settings.ALLOWED_IMAGE_EXTENSIONS:
            raise StorageValidationError(
                "Invalid image format. Allowed formats: JPG, JPEG, PNG, WEBP."
            )

        content_type = (file.content_type or "").lower()
        if content_type and content_type not in settings.ALLOWED_IMAGE_MIME_TYPES:
            raise StorageValidationError(
                "Invalid file MIME type. Only JPG, PNG, and WEBP images are allowed."
            )

        data = file.file.read(settings.MAX_UPLOAD_SIZE + 1)
        if not data:
            raise StorageValidationError("Uploaded file is empty.")
        if len(data) > settings.MAX_UPLOAD_SIZE:
            max_mb = settings.MAX_UPLOAD_SIZE // (1024 * 1024)
            raise StorageValidationError(f"Image exceeds maximum size of {max_mb} MB.")

        # Verify actual image binary content using Pillow to prevent disguised executables
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
                detected_format = (img.format or "").upper()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise StorageValidationError("Uploaded file is not a valid image.") from exc

        format_map = {
            "JPEG": ".jpg",
            "PNG": ".png",
            "WEBP": ".webp",
        }
        if detected_format not in format_map:
            raise StorageValidationError("Unsupported image content.")

        safe_ext = format_map[detected_format]
        target_dir = self.base_dir / subfolder
        target_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{uuid.uuid4().hex}{safe_ext}"
        destination = target_dir / filename
        destination.write_bytes(data)

        return f"{subfolder}/{filename}"

    def delete_file(self, relative_path: str) -> None:
        if not relative_path:
            return
        candidate = (self.base_dir / relative_path).resolve()
        if str(candidate).startswith(str(self.base_dir.resolve())) and candidate.is_file():
            candidate.unlink(missing_ok=True)


storage_backend = LocalStorageBackend()
