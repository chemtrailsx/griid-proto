"""
MinIO client utility wrapping the official ``minio`` SDK.

Provides four public helpers:
  - upload_image      — put bytes into a bucket under a given key
  - get_presigned_url — generate a time-limited GET URL
  - delete_object     — remove an object from a bucket
  - ensure_bucket     — create a bucket if it does not already exist

All operations are performed through a single, lazily-initialised ``Minio``
instance so the SDK connection can be configured once from ``settings``.
"""

from __future__ import annotations

import io
import logging
from datetime import timedelta
from typing import BinaryIO

from minio import Minio
from minio.error import S3Error

from app.core.config import settings

logger = logging.getLogger(__name__)


class MinIOClient:
    """Thin wrapper around the ``minio.Minio`` SDK client.

    Instantiate via the module-level ``minio_client`` singleton or create a
    fresh instance for testing by passing explicit constructor arguments.
    """

    def __init__(
        self,
        endpoint: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        secure: bool | None = None,
    ) -> None:
        self._endpoint = endpoint or settings.minio_endpoint
        self._access_key = access_key or settings.minio_access_key
        self._secret_key = secret_key or settings.minio_secret_key
        self._secure = secure if secure is not None else settings.minio_secure

        self._client = Minio(
            endpoint=self._endpoint,
            access_key=self._access_key,
            secret_key=self._secret_key,
            secure=self._secure,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def upload_image(
        self,
        bucket: str,
        key: str,
        data: bytes | BinaryIO,
        content_type: str = "image/png",
    ) -> str:
        """Upload image bytes (or a file-like object) to *bucket* under *key*.

        Returns the full object path ``{bucket}/{key}`` on success.

        Args:
            bucket:       Target bucket name.
            key:          Object key (path within the bucket).
            data:         Raw bytes or a binary file-like object.
            content_type: MIME type stored as object metadata.

        Raises:
            S3Error: On any MinIO / S3 protocol error.
        """
        self.ensure_bucket(bucket)

        if isinstance(data, bytes):
            stream: BinaryIO = io.BytesIO(data)
            length = len(data)
        else:
            # Seek to end to determine size, then rewind.
            stream = data
            stream.seek(0, 2)
            length = stream.tell()
            stream.seek(0)

        self._client.put_object(
            bucket_name=bucket,
            object_name=key,
            data=stream,
            length=length,
            content_type=content_type,
        )
        logger.debug("Uploaded object: %s/%s (%d bytes)", bucket, key, length)
        return f"{bucket}/{key}"

    def get_presigned_url(
        self,
        bucket: str,
        key: str,
        expires_seconds: int = 3600,
    ) -> str:
        """Return a pre-signed GET URL valid for *expires_seconds* seconds.

        Args:
            bucket:          Source bucket name.
            key:             Object key to generate a URL for.
            expires_seconds: Link lifetime in seconds (default: 1 hour).

        Returns:
            A fully-qualified HTTPS/HTTP URL string.

        Raises:
            S3Error: On any MinIO / S3 protocol error.
        """
        url: str = self._client.presigned_get_object(
            bucket_name=bucket,
            object_name=key,
            expires=timedelta(seconds=expires_seconds),
        )
        return url

    def delete_object(self, bucket: str, key: str) -> None:
        """Remove the object identified by *key* from *bucket*.

        This is a no-op if the object does not exist (MinIO returns success
        for deletes of non-existent objects when versioning is disabled).

        Args:
            bucket: Target bucket name.
            key:    Object key to delete.

        Raises:
            S3Error: On any MinIO / S3 protocol error.
        """
        self._client.remove_object(bucket_name=bucket, object_name=key)
        logger.debug("Deleted object: %s/%s", bucket, key)

    def ensure_bucket(self, bucket_name: str) -> None:
        """Create *bucket_name* if it does not already exist.

        Idempotent — calling this multiple times for the same bucket is safe.

        Args:
            bucket_name: Name of the bucket to ensure exists.

        Raises:
            S3Error: On any MinIO / S3 protocol error other than
                     ``BucketAlreadyOwnedByYou``.
        """
        try:
            if not self._client.bucket_exists(bucket_name):
                self._client.make_bucket(bucket_name)
                logger.info("Created MinIO bucket: %s", bucket_name)
            else:
                logger.debug("MinIO bucket already exists: %s", bucket_name)
        except S3Error as exc:
            # BucketAlreadyOwnedByYou can race in concurrent startup scenarios;
            # treat it as success.
            if exc.code == "BucketAlreadyOwnedByYou":
                logger.debug("Bucket already owned: %s", bucket_name)
            else:
                raise


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------
minio_client = MinIOClient()
