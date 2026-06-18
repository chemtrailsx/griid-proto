"""Storage package — MinIO / S3-compatible object storage utilities."""

from app.storage.minio_client import MinIOClient, minio_client

__all__ = ["minio_client", "MinIOClient"]
