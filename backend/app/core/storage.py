"""Private file storage. Files are opened only through links that stop working after a while.

"folder" is for development. "s3" is any service that speaks Amazon S3's format.
"""

import hashlib
import hmac
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import boto3
from botocore.config import Config

from app.core.config import settings

TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
# Not a secret: only development uses a folder, and the settings refuse it anywhere else.
LOCAL_KEY = b"development only"


class Storage(Protocol):
    def put(self, name: str, data: bytes) -> None: ...

    def link(self, name: str) -> str: ...


class FolderStorage:
    def put(self, name: str, data: bytes) -> None:
        folder = Path(settings.storage_folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)

    def link(self, name: str) -> str:
        expires = str(int(time.time()) + settings.image_link_minutes * 60)
        query = urlencode({"expires": expires, "signature": _sign(name, expires)})
        return f"/v1/images/{name}?{query}"

    def open(self, name: str, expires: str, signature: str) -> bytes | None:
        """None if the link is wrong or has expired."""
        if not hmac.compare_digest(_sign(name, expires).encode(), signature.encode()):
            return None
        if int(expires) <= time.time():
            return None
        return (Path(settings.storage_folder) / name).read_bytes()


@lru_cache(maxsize=1)
def _connect(endpoint: str, region: str, access_key: str, secret_key: str) -> Any:
    """Slow to make and safe to share between threads, so it is kept."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=region,
        aws_access_key_id=access_key or None,
        aws_secret_access_key=secret_key or None,
        config=Config(
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=20,
            retries={"total_max_attempts": 2},
            s3={"addressing_style": "path"} if endpoint else {},
        ),
    )


class BucketStorage:
    def __init__(self) -> None:
        self._client = _connect(
            settings.storage_endpoint,
            settings.storage_region,
            settings.storage_access_key,
            settings.storage_secret_key.get_secret_value(),
        )

    def put(self, name: str, data: bytes) -> None:
        self._client.put_object(
            Bucket=settings.storage_bucket,
            Key=f"images/{name}",
            Body=data,
            ContentType=TYPES[Path(name).suffix],
        )

    def link(self, name: str) -> str:
        link: str = self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.storage_bucket, "Key": f"images/{name}"},
            ExpiresIn=settings.image_link_minutes * 60,
        )
        return link


def open_storage() -> Storage:
    return BucketStorage() if settings.storage == "s3" else FolderStorage()


def links_to(images: dict[str, str]) -> dict[str, str]:
    """A short-lived link for each image. Give it only the images this person may see."""
    if not images:
        return {}
    storage = open_storage()
    return {name: storage.link(stored) for name, stored in images.items()}


def _sign(name: str, expires: str) -> str:
    return hmac.new(LOCAL_KEY, f"{name}:{expires}".encode(), hashlib.sha256).hexdigest()
