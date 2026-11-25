from __future__ import annotations

import mimetypes
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config as BotoConfig

from app.core.config import get_settings


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, data: bytes, content_type: str) -> str:
        suffix = mimetypes.guess_extension(content_type) or ".bin"
        filename = f"{uuid.uuid4().hex}{suffix}"
        (self.root / filename).write_bytes(data)
        return f"/uploads/{filename}"

    def read(self, path: str) -> bytes:
        if not path.startswith("/uploads/"):
            raise FileNotFoundError(path)
        file_path = (self.root / path.removeprefix("/uploads/")).resolve()
        if self.root not in file_path.parents:
            raise FileNotFoundError(path)
        return file_path.read_bytes()

    def delete(self, path: str) -> None:
        if not path.startswith("/uploads/"):
            return
        file_path = (self.root / path.removeprefix("/uploads/")).resolve()
        if self.root in file_path.parents:
            file_path.unlink(missing_ok=True)


class S3Storage:
    def __init__(self):
        settings = get_settings()
        if not settings.storage_bucket:
            raise ValueError("STORAGE_BUCKET 未配置")
        self.bucket = settings.storage_bucket
        self.prefix = settings.storage_prefix.strip("/")
        self.public_base_url = settings.storage_public_base_url.rstrip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint_url or None,
            aws_access_key_id=settings.storage_access_key or None,
            aws_secret_access_key=settings.storage_secret_key or None,
            region_name=settings.storage_region or None,
            config=BotoConfig(signature_version="s3v4"),
        )

    def _key(self, filename: str) -> str:
        return f"{self.prefix}/{filename}" if self.prefix else filename

    def save(self, data: bytes, content_type: str) -> str:
        suffix = mimetypes.guess_extension(content_type) or ".bin"
        filename = f"{uuid.uuid4().hex}{suffix}"
        key = self._key(filename)
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        if self.public_base_url:
            return f"{self.public_base_url}/{key}"
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=3600,
        )

    def _key_from_path(self, path: str) -> str:
        parsed = urlparse(path)
        key = parsed.path.lstrip("/")
        if self.prefix and self.prefix in key:
            return key[key.index(self.prefix) :]
        return key

    def read(self, path: str) -> bytes:
        response = self.client.get_object(
            Bucket=self.bucket,
            Key=self._key_from_path(path),
        )
        return response["Body"].read()

    def delete(self, path: str) -> None:
        self.client.delete_object(
            Bucket=self.bucket,
            Key=self._key_from_path(path),
        )


@lru_cache
def get_storage():
    settings = get_settings()
    if settings.storage_provider.lower() == "s3":
        return S3Storage()
    return LocalStorage(Path(settings.upload_dir))
