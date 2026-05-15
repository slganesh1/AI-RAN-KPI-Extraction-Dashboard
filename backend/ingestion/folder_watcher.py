"""
PM File Folder Watcher — watches vendor drop directories for new files.
Ericsson drops A*.xml, Nokia drops *.csv (netact_*), Huawei drops *.csv (u2000_*)
Simulates what happens when real RAN OSS pushes PM exports to an SFTP share.
"""

import asyncio
import io
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

WATCH_DIRS = {
    "ericsson": Path("/app/data/watch/ericsson"),
    "nokia":    Path("/app/data/watch/nokia"),
    "huawei":   Path("/app/data/watch/huawei"),
}

VENDOR_EXTENSIONS = {
    "ericsson": {".xml"},
    "nokia":    {".csv"},
    "huawei":   {".csv"},
}


class FolderWatcherManager:
    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._seen: set[str] = set()
        self._files_processed = 0
        self._errors = 0
        self._started_at: Optional[str] = None
        self._last_file: Optional[str] = None

    def _ensure_dirs(self):
        for path in WATCH_DIRS.values():
            path.mkdir(parents=True, exist_ok=True)

    async def start(self, interval_seconds: int = 15):
        if self._running:
            return
        self._ensure_dirs()
        self._running = True
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._task = asyncio.create_task(self._watch_loop(interval_seconds))
        logger.info("Folder watcher started — scanning every %ds", interval_seconds)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Folder watcher stopped")

    async def _watch_loop(self, interval: int):
        while self._running:
            try:
                await self._scan_all()
            except Exception as e:
                logger.error("Folder watcher scan error: %s", e)
                self._errors += 1
            await asyncio.sleep(interval)

    async def _scan_all(self):
        for vendor, watch_dir in WATCH_DIRS.items():
            if not watch_dir.exists():
                continue
            exts = VENDOR_EXTENSIONS[vendor]
            for fpath in sorted(watch_dir.iterdir()):
                if fpath.suffix.lower() not in exts:
                    continue
                key = str(fpath)
                if key in self._seen:
                    continue
                # Mark seen before processing to avoid re-processing on error
                self._seen.add(key)
                logger.info("[Watcher] New file detected: %s (vendor=%s)", fpath.name, vendor)
                try:
                    await self._ingest_file(fpath, vendor)
                    self._files_processed += 1
                    self._last_file = fpath.name
                    # Move to processed subfolder
                    processed_dir = watch_dir / "processed"
                    processed_dir.mkdir(exist_ok=True)
                    fpath.rename(processed_dir / fpath.name)
                except Exception as e:
                    logger.error("[Watcher] Failed to ingest %s: %s", fpath.name, e)
                    self._errors += 1

    async def _ingest_file(self, fpath: Path, vendor: str):
        from db.influx import influx_client
        from db.postgres import pg_client
        from correlation.rule_engine import rule_engine

        content = fpath.read_bytes()

        if fpath.suffix.lower() == ".xml":
            from ingestion.xml_parser import EricssomXMLParser
            records = EricssomXMLParser().parse(io.BytesIO(content))
        else:
            from ingestion.csv_parser import VendorCSVParser
            records = VendorCSVParser(vendor=vendor).parse(
                io.StringIO(content.decode("utf-8"))
            )

        if not records:
            logger.warning("[Watcher] %s parsed 0 records", fpath.name)
            return

        written = await influx_client.write_normalized_records(records, vendor=vendor)

        all_alerts = []
        for rec in records[-100:]:
            alerts = rule_engine.evaluate(rec.get("kpis", {}), rec.get("cell_id", "UNKNOWN"), vendor)
            all_alerts.extend(alerts)

        if all_alerts:
            await pg_client.save_alerts(all_alerts)

        logger.info("[Watcher] %s → %d records, %d points, %d alerts",
                    fpath.name, len(records), written, len(all_alerts))

    def status(self) -> dict:
        return {
            "running": self._running,
            "files_processed": self._files_processed,
            "errors": self._errors,
            "started_at": self._started_at,
            "last_file": self._last_file,
            "watch_dirs": {v: str(p) for v, p in WATCH_DIRS.items()},
        }


folder_watcher = FolderWatcherManager()
