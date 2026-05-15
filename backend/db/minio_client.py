"""
MinIO Client — raw file storage for uploaded PM exports (CSV, XML).

Buckets:
  ran-raw-uploads/     → original vendor files as uploaded
  ran-processed/       → parsed and normalized records (JSON)
  ran-reports/         → generated RCA PDF/JSON reports
  ran-models/          → exported ML model artifacts (backup)
"""

import io
import json
import logging
from datetime import datetime
from typing import Optional, BinaryIO

from minio import Minio
from minio.error import S3Error

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

BUCKETS = [
    "ran-raw-uploads",
    "ran-processed",
    "ran-reports",
    "ran-models",
]


class MinIOClient:
    def __init__(self):
        self._client: Optional[Minio] = None

    def _get_client(self) -> Minio:
        if self._client is None:
            # Parse endpoint from URL (remove scheme)
            endpoint = settings.minio_endpoint.replace("http://", "").replace("https://", "")
            self._client = Minio(
                endpoint,
                access_key=settings.minio_access_key,
                secret_key=settings.minio_secret_key,
                secure=False,
            )
            self._ensure_buckets()
        return self._client

    def _ensure_buckets(self):
        """Create buckets if they don't exist."""
        for bucket in BUCKETS:
            try:
                if not self._client.bucket_exists(bucket):
                    self._client.make_bucket(bucket)
                    logger.info(f"MinIO bucket created: {bucket}")
            except S3Error as e:
                logger.error(f"Could not create bucket {bucket}: {e}")

    # ── Raw file upload ────────────────────────────────────────────────────────

    def upload_raw_file(
        self,
        file_content: bytes,
        filename: str,
        vendor: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """
        Store original uploaded file.
        Returns the object path (key) in MinIO.
        """
        client = self._get_client()
        ts = datetime.utcnow().strftime("%Y/%m/%d")
        object_name = f"{ts}/{vendor}/{filename}"

        client.put_object(
            bucket_name="ran-raw-uploads",
            object_name=object_name,
            data=io.BytesIO(file_content),
            length=len(file_content),
            content_type=content_type,
            metadata={
                "vendor": vendor,
                "uploaded_at": datetime.utcnow().isoformat(),
                "original_filename": filename,
            },
        )
        logger.info(f"MinIO upload: ran-raw-uploads/{object_name} ({len(file_content)} bytes)")
        return object_name

    # ── Processed records storage ─────────────────────────────────────────────

    def store_processed_records(
        self, records: list[dict], vendor: str, source_filename: str
    ) -> str:
        """Store parsed + normalized records as JSON."""
        client = self._get_client()
        ts = datetime.utcnow().strftime("%Y/%m/%d/%H%M%S")
        object_name = f"{ts}/{vendor}/{source_filename}.json"

        content = json.dumps(records, default=str).encode("utf-8")
        client.put_object(
            bucket_name="ran-processed",
            object_name=object_name,
            data=io.BytesIO(content),
            length=len(content),
            content_type="application/json",
        )
        return object_name

    # ── RCA report storage ────────────────────────────────────────────────────

    def store_rca_report(self, report: dict) -> str:
        """Store RCA JSON report for audit trail."""
        client = self._get_client()
        report_id = report.get("report_id", f"rca_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}")
        object_name = f"{report.get('cell_id', 'unknown')}/{report_id}.json"

        content = json.dumps(report, default=str, indent=2).encode("utf-8")
        client.put_object(
            bucket_name="ran-reports",
            object_name=object_name,
            data=io.BytesIO(content),
            length=len(content),
            content_type="application/json",
        )
        logger.info(f"RCA report stored: ran-reports/{object_name}")
        return object_name

    # ── Model artifact storage ────────────────────────────────────────────────

    def upload_model_artifact(self, local_path: str, model_name: str) -> str:
        """Upload trained model file to MinIO for backup."""
        client = self._get_client()
        ts = datetime.utcnow().strftime("%Y/%m/%d")
        object_name = f"{ts}/{model_name}"

        client.fput_object(
            bucket_name="ran-models",
            object_name=object_name,
            file_path=local_path,
        )
        logger.info(f"Model artifact uploaded: ran-models/{object_name}")
        return object_name

    # ── Retrieval ─────────────────────────────────────────────────────────────

    def get_raw_file(self, object_name: str) -> bytes:
        client = self._get_client()
        response = client.get_object("ran-raw-uploads", object_name)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def list_uploads(self, vendor: Optional[str] = None, prefix: str = "") -> list[dict]:
        """List raw uploaded files, optionally filtered by vendor."""
        client = self._get_client()
        full_prefix = f"{prefix}/{vendor}/" if vendor else prefix
        objects = client.list_objects("ran-raw-uploads", prefix=full_prefix, recursive=True)
        return [
            {
                "object_name": obj.object_name,
                "size": obj.size,
                "last_modified": obj.last_modified.isoformat() if obj.last_modified else None,
            }
            for obj in objects
        ]

    # ── Health check ──────────────────────────────────────────────────────────

    def ping(self) -> bool:
        try:
            self._get_client()
            return True
        except Exception:
            return False


# Singleton — only initialised when first used (MinIO optional for POC)
_minio_client: Optional[MinIOClient] = None


def get_minio_client() -> Optional[MinIOClient]:
    """
    Returns MinIO client if configured, None otherwise.
    MinIO is optional — the system works without it (files just aren't archived).
    """
    global _minio_client
    if not getattr(settings, "minio_endpoint", None):
        return None
    if _minio_client is None:
        _minio_client = MinIOClient()
    return _minio_client
