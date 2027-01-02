"""Native Django 5+ Cloudinary media storage backend.

Activated automatically in config/settings.py when CLOUDINARY_URL (or
CLOUDINARY_CLOUD_NAME + CLOUDINARY_API_KEY + CLOUDINARY_API_SECRET) is set.
Local development continues using Django's FileSystemStorage when unset.
"""
import os
import posixpath
import secrets

import cloudinary
import cloudinary.uploader
import cloudinary.utils
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.text import slugify


def _configure_cloudinary() -> None:
    if os.environ.get("CLOUDINARY_URL"):
        cloudinary.config(secure=True)
        return
    cloud_name = os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.environ.get("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.environ.get("CLOUDINARY_API_SECRET", "").strip()
    if cloud_name and api_key and api_secret:
        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )


@deconstructible
class CloudinaryMediaStorage(Storage):
    """Store uploaded ImageField assets in Cloudinary and serve via HTTPS CDN."""

    def __init__(self, folder_prefix: str = "sbh"):
        self.folder_prefix = folder_prefix.strip("/") or "sbh"
        _configure_cloudinary()

    def _save(self, name: str, content) -> str:
        _configure_cloudinary()
        if hasattr(content, "seek"):
            content.seek(0)

        # Keep folder + stem concise so the returned public_id always stays
        # well below ImageField's default max_length=100.
        norm = name.replace("\\", "/").lstrip("/")
        parts = [p for p in norm.split("/") if p]
        filename = parts[-1] if parts else "image"
        stem, _ext = os.path.splitext(filename)
        safe_stem = f"{(slugify(stem) or 'img')[:23]}-{secrets.token_hex(4)}"

        sub = slugify(parts[-2])[:32] if len(parts) >= 2 else "products"
        folder = posixpath.join(self.folder_prefix, sub)

        result = cloudinary.uploader.upload(
            content,
            folder=folder,
            public_id=safe_stem,
            resource_type="image",
            unique_filename=True,
            overwrite=False,
        )
        return str(result["public_id"])

    def url(self, name: str) -> str:
        _configure_cloudinary()
        if not name:
            return ""
        if name.startswith(("http://", "https://")):
            return name
        built, _opts = cloudinary.utils.cloudinary_url(
            name,
            secure=True,
            resource_type="image",
            fetch_format="auto",
            quality="auto",
        )
        return built

    def exists(self, name: str) -> bool:
        return False

    def delete(self, name: str) -> None:
        if not name:
            return
        _configure_cloudinary()
        try:
            cloudinary.uploader.destroy(name, resource_type="image", invalidate=True)
        except Exception:
            pass
