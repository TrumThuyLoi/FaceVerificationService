"""Validate uploaded image files (AGENT.md — Never Trust Client Input)."""

from fastapi import UploadFile

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "application/octet-stream",
}


def _extension(filename: str | None) -> str:
    if not filename or "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower()


async def validate_image_upload(
    file: UploadFile,
    *,
    max_size_mb: int,
) -> bool:
    """Return True when file passes type and size checks."""
    ext = _extension(file.filename)
    if f".{ext}" not in ALLOWED_EXTENSIONS:
        return False

    content_type = (file.content_type or "").lower()
    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        return False

    max_bytes = max_size_mb * 1024 * 1024
    data = await file.read()
    await file.seek(0)
    if len(data) == 0 or len(data) > max_bytes:
        return False

    return True
