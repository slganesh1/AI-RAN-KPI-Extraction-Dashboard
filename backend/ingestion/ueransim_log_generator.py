"""
UERANSIM Log Generator — produces realistic gNB/UE log files that the
UERANSIMBridge can parse. Runs in the background and appends new lines
every 10 seconds, simulating a live 5G NR simulation.

Log format matches actual UERANSIM v3.2.x output so the bridge regex
patterns work without modification.
"""

import asyncio
import logging
import random
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

LOG_DIR = Path("/app/data/ueransim_logs")

# Two simulated UEs with persistent state
_ues = [
    {"imsi": "999700000000001", "cell": "gnb1", "rsrp": -88.0, "sinr": 9.0, "dl_mbps": 42.0, "registered": False},
    {"imsi": "999700000000002", "cell": "gnb1", "rsrp": -94.0, "sinr": 6.5, "dl_mbps": 28.0, "registered": False},
]

_stats = {
    "lines_written": 0,
    "running": False,
    "started_at": None,
    "pdu_sessions": 0,
    "ho_events": 0,
}


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("[%Y-%m-%d %H:%M:%S.%f")[:-3] + "]"


def _drift(val: float, sigma: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, val + random.gauss(0, sigma))), 2)


def _write_gnb_line(f, line: str):
    f.write(f"{_ts()} [rrc] [info] {line}\n")
    f.flush()
    _stats["lines_written"] += 1


def _write_ue_line(f, line: str):
    f.write(f"{_ts()} [nas] [info] {line}\n")
    f.flush()
    _stats["lines_written"] += 1


async def _generate_loop():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    gnb_log = LOG_DIR / "gnb.log"
    ue1_log = LOG_DIR / "ue1.log"
    ue2_log = LOG_DIR / "ue2.log"
    ue_logs = [ue1_log, ue2_log]

    tick = 0

    with open(gnb_log, "a") as gf, \
         open(ue1_log, "a") as u1f, \
         open(ue2_log, "a") as u2f:

        ue_files = [u1f, u2f]

        # Initial startup — cell=[NCI] format matches bridge _CELL_ID pattern cleanly
        _write_gnb_line(gf, "gNB started, cell=[gnb1], MCC: 999, MNC: 70, TAC: 1")
        _write_gnb_line(gf, "NG Setup procedure is successful")

        while _stats["running"]:
            tick += 1

            # UE registration on first tick
            for i, ue in enumerate(_ues):
                uf = ue_files[i]
                if not ue["registered"]:
                    _write_ue_line(uf, f"UE[{i+1}] Initial Registration to cell gnb-1")
                    _write_gnb_line(gf, f"UE[{i+1}] registered")
                    _write_ue_line(uf, f"PDU Session[1] type IPv4 established, APN: internet")
                    ue["registered"] = True
                    _stats["pdu_sessions"] += 1

                # Measurement report every tick
                ue["rsrp"] = _drift(ue["rsrp"], 1.5, -120, -65)
                ue["sinr"] = _drift(ue["sinr"], 1.0, -5, 30)
                ue["dl_mbps"] = _drift(ue["dl_mbps"], 3.0, 0.5, 150)

                _write_ue_line(uf,
                    f"Measurement report cell=[{ue['cell']}]: "
                    f"RSRP={ue['rsrp']} dBm SINR={ue['sinr']} dB RSRQ=-12.5"
                )
                _write_ue_line(uf,
                    f"PDCP cell=[{ue['cell']}] DL-throughput={ue['dl_mbps']} Mbps "
                    f"UL-throughput={round(ue['dl_mbps'] * 0.3, 2)} Mbps"
                )

            # Occasional handover event (every ~60 ticks = 10 min)
            if tick % 60 == 0:
                _write_gnb_line(gf, "Handover initiated for UE[1] cell=[gnb1] to cell=[gnb2]")
                if random.random() > 0.15:
                    _write_gnb_line(gf, "Handover completed successfully UE[1] cell=[gnb2]")
                else:
                    _write_gnb_line(gf, "Handover failed for UE[1] cell=[gnb1]")
                _stats["ho_events"] += 1

            # Occasional PDU drop (every ~120 ticks)
            if tick % 120 == 0:
                _write_ue_line(ue_files[0], "PDU session failed, cause: radio link failure")
                await asyncio.sleep(2)
                _write_ue_line(ue_files[0], "PDU Session[2] type IPv4 established, APN: internet")
                _stats["pdu_sessions"] += 1

            # Periodic cell load report from gNB
            active_ues = sum(1 for u in _ues if u["registered"])
            _write_gnb_line(gf, f"cell=[gnb1] active-UEs={active_ues} PRB-utilization={20 + active_ues * 15}%")

            await asyncio.sleep(10)

    logger.info("[UERANSIMGen] Generator stopped")


_task: asyncio.Task = None


async def start_generator():
    global _task
    if _stats["running"]:
        return {"status": "already_running"}
    _stats["running"] = True
    _stats["started_at"] = datetime.utcnow().isoformat()
    _stats["lines_written"] = 0
    # Reset UE registration state
    for ue in _ues:
        ue["registered"] = False
    _task = asyncio.create_task(_generate_loop())
    logger.info("[UERANSIMGen] Log generator started")
    return {"status": "started"}


async def stop_generator():
    global _task
    _stats["running"] = False
    if _task and not _task.done():
        _task.cancel()
    logger.info("[UERANSIMGen] Log generator stopped")
    return {"status": "stopped"}


def get_status() -> dict:
    return {
        "running": _stats["running"],
        "started_at": _stats.get("started_at"),
        "lines_written": _stats["lines_written"],
        "pdu_sessions": _stats["pdu_sessions"],
        "ho_events": _stats["ho_events"],
        "log_dir": str(LOG_DIR),
        "log_files": ["gnb.log", "ue1.log", "ue2.log"],
    }
