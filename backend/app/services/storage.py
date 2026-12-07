"""Document storage abstraction: local volume or S3-compatible object storage."""
from __future__ import annotations

import hashlib
import mimetypes
import re
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings


class StorageError(RuntimeError):
    pass


class LocalStorage:
    name = "local"

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not str(path).startswith(str(self.root)):
            raise StorageError("Invalid storage key")
        return path

    def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise StorageError(f"Object not found: {key}")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()

    def check(self) -> str:
        probe = f"_healthcheck/{uuid.uuid4().hex}"
        self.put(probe, b"ok")
        self.delete(probe)
        return f"Local storage writable at {self.root}"


class S3Storage:
    name = "s3"

    def __init__(self, bucket: str, prefix: str = "", endpoint_url: str | None = None, region: str | None = None,
                 access_key_id: str | None = None, secret_access_key: str | None = None):
        import boto3

        self.bucket = bucket
        self.prefix = prefix or ""
        self.client = boto3.client("s3", endpoint_url=endpoint_url or None, region_name=region or None,
                                   aws_access_key_id=access_key_id or None,
                                   aws_secret_access_key=secret_access_key or None)

    def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        extra = {"ContentType": content_type} if content_type else {}
        self.client.put_object(Bucket=self.bucket, Key=self.prefix + key, Body=data, ServerSideEncryption="AES256",
                               **extra)

    def get(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self.prefix + key)["Body"].read()
        except Exception as exc:  # noqa: BLE001
            raise StorageError(str(exc)) from exc

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self.prefix + key)

    def check(self) -> str:
        self.client.head_bucket(Bucket=self.bucket)
        return f"Bucket '{self.bucket}' reachable"


def get_storage(db: Session | None = None):
    if db is not None:
        from app.services.settings_service import get_integration

        integ = get_integration(db, "storage")
        cfg, sec = integ["config"], integ["secrets"]
        if cfg.get("backend") == "s3" and cfg.get("bucket"):
            return S3Storage(cfg["bucket"], cfg.get("prefix", ""), cfg.get("endpoint_url"), cfg.get("region"),
                             sec.get("access_key_id"), sec.get("secret_access_key"))
    return LocalStorage(settings.storage_dir)


_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    name = Path(name or "file").name
    stem, dot, ext = name.rpartition(".")
    cleaned = _SAFE.sub("_", stem if dot else name)[:120] or "file"
    return f"{cleaned}.{_SAFE.sub('', ext)[:10]}" if dot else cleaned


def make_key(folder: str, filename: str) -> str:
    return f"{folder}/{uuid.uuid4().hex}_{safe_filename(filename)}"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guess_type(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


ALLOWED_UPLOAD_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".doc", ".docx", ".xls", ".xlsx", ".txt", ".md"}


def validate_upload(filename: str, data: bytes, allowed: set[str] | None = None) -> None:
    ext = Path(filename or "").suffix.lower()
    if ext not in (allowed or ALLOWED_UPLOAD_EXT):
        raise StorageError(f"File type '{ext or 'unknown'}' is not allowed")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise StorageError(f"File exceeds {settings.max_upload_mb} MB")
    if not data:
        raise StorageError("File is empty")
    if ext == ".pdf" and not data[:1024].lstrip().startswith(b"%PDF"):
        raise StorageError("File is not a valid PDF")
