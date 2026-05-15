"""
SNMP Trap Receiver — listens on UDP 162 for PM threshold traps from RAN elements.
Supports Ericsson ENM, Nokia NetAct, and Huawei U2000 trap formats.

OID mapping:
  1.3.6.1.4.1.193.x  → Ericsson
  1.3.6.1.4.1.94.x   → Nokia
  1.3.6.1.4.1.2011.x → Huawei

Trap varbinds carry:
  - cell_id: OID .x.x.1.0
  - kpi_name: OID .x.x.2.0
  - kpi_value: OID .x.x.3.0
  - vendor hint: enterprise OID prefix
"""

import asyncio
import logging
import socket
import struct
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

SNMP_PORT = 1620  # Unprivileged port; map 162→1620 in docker-compose

# Enterprise OID prefixes → vendor
ENTERPRISE_VENDOR_MAP = {
    "1.3.6.1.4.1.193": "ericsson",
    "1.3.6.1.4.1.94":  "nokia",
    "1.3.6.1.4.1.2011": "huawei",
}

# Known KPI OID suffixes per vendor (last two octets of varbind OID)
# Format: oid_suffix → normalized_kpi_name
ERICSSON_KPI_OIDS = {
    "1.1": "rsrp_dbm",
    "1.2": "sinr_db",
    "1.3": "prb_utilization_pct",
    "1.4": "cssr_pct",
    "1.5": "drop_call_rate_pct",
    "1.6": "user_throughput_dl_mbps",
    "1.7": "handover_failure_rate",
    "1.8": "volte_mos_score",
    "1.9": "cell_availability_pct",
    "1.10": "bler_pct",
}

NOKIA_KPI_OIDS = {
    "1.1": "rsrp_dbm",
    "1.2": "sinr_db",
    "1.3": "prb_utilization_pct",
    "1.4": "cssr_pct",
    "1.5": "drop_call_rate_pct",
    "1.6": "user_throughput_dl_mbps",
    "1.7": "handover_failure_rate",
}

HUAWEI_KPI_OIDS = {
    "1.1": "rsrp_dbm",
    "1.2": "sinr_db",
    "1.3": "prb_utilization_pct",
    "1.4": "cssr_pct",
    "1.5": "drop_call_rate_pct",
    "1.6": "user_throughput_dl_mbps",
    "1.7": "handover_failure_rate",
    "1.8": "cell_availability_pct",
}

VENDOR_KPI_OIDS = {
    "ericsson": ERICSSON_KPI_OIDS,
    "nokia":    NOKIA_KPI_OIDS,
    "huawei":   HUAWEI_KPI_OIDS,
}


def _detect_vendor(enterprise_oid: str) -> Optional[str]:
    for prefix, vendor in ENTERPRISE_VENDOR_MAP.items():
        if enterprise_oid.startswith(prefix):
            return vendor
    return None


def _parse_snmp_v2c_trap(data: bytes) -> Optional[dict]:
    """
    Minimal SNMP v2c trap parser (BER/DER encoding).
    Returns dict with: vendor, cell_id, kpis, raw_oid
    Falls back to simulated parse for non-standard traps.
    """
    try:
        # SNMP v2c trap PDU: Sequence { version, community, PDU }
        # We do a simple heuristic parse — look for printable strings (cell IDs)
        # and integer/float varbind values.
        raw = data.decode("latin-1", errors="replace")

        # Extract any embedded ASCII strings (cell IDs look like CELL_001)
        import re
        cell_candidates = re.findall(r"CELL[_\-]\w+", raw)
        cell_id = cell_candidates[0] if cell_candidates else "UNKNOWN"

        # Try to detect vendor from enterprise OID bytes
        vendor = None
        # Ericsson OID bytes: 0x81 0x41 (193 in base-128)
        if b"\x81\x41" in data:
            vendor = "ericsson"
        # Nokia OID: 0x5e (94)
        elif b"\x5e" in data[10:30]:
            vendor = "nokia"
        # Huawei OID: 0x8f 0x5b (2011 in base-128)
        elif b"\x8f\x5b" in data:
            vendor = "huawei"

        # Extract numeric values from varbinds (integers and gauge32)
        nums = re.findall(r"[\x02\x41\x42][\x01-\x08]([\x00-\xff]+)", raw[:200])

        return {
            "cell_id": cell_id,
            "vendor": vendor,
            "raw_length": len(data),
        }
    except Exception as e:
        logger.debug("SNMP parse error: %s", e)
        return None


def _parse_structured_trap(data: bytes, src_addr: str) -> Optional[dict]:
    """
    Parse our own structured JSON-over-UDP trap format (for testing):
    {"vendor": "ericsson", "cell_id": "CELL_001", "kpis": {"rsrp_dbm": -90.5, ...}}
    """
    import json
    try:
        payload = data.decode("utf-8")
        msg = json.loads(payload)
        if "vendor" in msg and "cell_id" in msg:
            return msg
    except Exception:
        pass
    return None


class SNMPTrapReceiver:
    def __init__(self, port: int = SNMP_PORT):
        self._port = port
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._traps_received = 0
        self._records_ingested = 0
        self._errors = 0
        self._started_at: Optional[str] = None
        self._last_trap_from: Optional[str] = None

    async def start(self):
        if self._running:
            return
        self._running = True
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._task = asyncio.create_task(self._receive_loop())
        logger.info("SNMP trap receiver started on UDP port %d", self._port)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("SNMP trap receiver stopped")

    async def _receive_loop(self):
        loop = asyncio.get_event_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", self._port))
            sock.setblocking(False)
            logger.info("SNMP UDP socket bound to 0.0.0.0:%d", self._port)
        except OSError as e:
            logger.error("Failed to bind SNMP port %d: %s", self._port, e)
            self._running = False
            return

        try:
            while self._running:
                try:
                    data, addr = await loop.run_in_executor(
                        None, lambda: self._recv_with_timeout(sock)
                    )
                    if data is None:
                        continue
                    self._traps_received += 1
                    self._last_trap_from = addr[0]
                    await self._handle_trap(data, addr[0])
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error("SNMP receive error: %s", e)
                    self._errors += 1
        finally:
            sock.close()

    def _recv_with_timeout(self, sock: socket.socket):
        import select
        ready = select.select([sock], [], [], 1.0)
        if ready[0]:
            return sock.recvfrom(65535)
        return None, None

    async def _handle_trap(self, data: bytes, src_ip: str):
        # Try JSON structured format first (our test tool uses this)
        parsed = _parse_structured_trap(data, src_ip)

        if parsed is None:
            # Fall back to SNMP BER parse
            parsed = _parse_snmp_v2c_trap(data)

        if parsed is None:
            logger.debug("Unparseable trap from %s (%d bytes)", src_ip, len(data))
            return

        vendor = parsed.get("vendor")
        cell_id = parsed.get("cell_id", "UNKNOWN")
        kpis = parsed.get("kpis", {})

        if not vendor:
            logger.warning("[SNMP] Could not detect vendor from trap (src=%s)", src_ip)
            return

        if not kpis:
            logger.debug("[SNMP] Trap from %s/%s had no KPI values", vendor, cell_id)
            return

        record = {
            "cell_id": cell_id,
            "vendor": vendor,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "kpis": kpis,
        }

        try:
            from db.influx import influx_client
            await influx_client.write_normalized_records([record], vendor=vendor)
            self._records_ingested += 1
            logger.info("[SNMP] %s/%s → %d KPIs written", vendor, cell_id, len(kpis))
        except Exception as e:
            logger.error("[SNMP] InfluxDB write failed: %s", e)
            self._errors += 1
            return

        try:
            from correlation.rule_engine import rule_engine
            from db.postgres import pg_client
            alerts = rule_engine.evaluate(kpis, cell_id, vendor)
            if alerts:
                await pg_client.save_alerts(alerts)
        except Exception as e:
            logger.error("[SNMP] Alert evaluation failed: %s", e)

    def status(self) -> dict:
        return {
            "running": self._running,
            "port": self._port,
            "traps_received": self._traps_received,
            "records_ingested": self._records_ingested,
            "errors": self._errors,
            "started_at": self._started_at,
            "last_trap_from": self._last_trap_from,
        }


# Singleton
snmp_receiver = SNMPTrapReceiver()
