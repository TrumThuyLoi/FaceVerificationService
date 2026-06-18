#!/usr/bin/env python3
"""Ensure MinIO buckets exist — CI and local integration-api (PLAN 10.2)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.services.image_storage_service import ImageStorageService


def main() -> int:
    settings = get_settings()
    storage = ImageStorageService(settings)
    client = storage._get_client()
    for bucket in (storage.bucket_verify, storage.bucket_register, storage.bucket_drivers):
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
        print(f"OK  {bucket}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: MinIO init failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
