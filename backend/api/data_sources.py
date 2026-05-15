"""
Data Sources API — manage folder watcher, SNMP receiver, and Kafka consumer/producer.
"""

import asyncio
from fastapi import APIRouter, Depends, HTTPException
from typing import Optional
from pydantic import BaseModel

from api.auth import get_current_user, User

router = APIRouter()


# ── Folder Watcher ─────────────────────────────────────────────────────────────

@router.post("/folder-watcher/start")
async def start_folder_watcher(
    interval: int = 15,
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.folder_watcher import folder_watcher
    await folder_watcher.start(interval_seconds=interval)
    return {"status": "started", "interval_seconds": interval}


@router.post("/folder-watcher/stop")
async def stop_folder_watcher(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.folder_watcher import folder_watcher
    await folder_watcher.stop()
    return {"status": "stopped"}


@router.get("/folder-watcher/status")
async def folder_watcher_status(current_user: User = Depends(get_current_user)):
    from ingestion.folder_watcher import folder_watcher
    return folder_watcher.status()


# ── SNMP Receiver ──────────────────────────────────────────────────────────────

@router.post("/snmp/start")
async def start_snmp_receiver(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.snmp_receiver import snmp_receiver
    await snmp_receiver.start()
    return {"status": "started", "port": snmp_receiver._port}


@router.post("/snmp/stop")
async def stop_snmp_receiver(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.snmp_receiver import snmp_receiver
    await snmp_receiver.stop()
    return {"status": "stopped"}


@router.get("/snmp/status")
async def snmp_status(current_user: User = Depends(get_current_user)):
    from ingestion.snmp_receiver import snmp_receiver
    return snmp_receiver.status()


class SNMPTestTrap(BaseModel):
    vendor: str
    cell_id: str
    kpis: dict


@router.post("/snmp/test-trap")
async def send_test_trap(
    trap: SNMPTestTrap,
    current_user: User = Depends(get_current_user),
):
    """Inject a test trap directly without UDP (bypasses socket for dev testing)."""
    import json
    from ingestion.snmp_receiver import snmp_receiver
    data = json.dumps({"vendor": trap.vendor, "cell_id": trap.cell_id, "kpis": trap.kpis}).encode()
    await snmp_receiver._handle_trap(data, "127.0.0.1")
    return {"status": "injected", "vendor": trap.vendor, "cell_id": trap.cell_id}


# ── Kafka Consumer / Producer ──────────────────────────────────────────────────

@router.post("/kafka/start")
async def start_kafka_consumer(
    topic: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    from ingestion.kafka_consumer import kafka_manager
    await kafka_manager.start(topic=topic)
    return {"status": "started", "topic": topic or "default"}


@router.post("/kafka/stop")
async def stop_kafka_consumer(current_user: User = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    from ingestion.kafka_consumer import kafka_manager
    await kafka_manager.stop()
    return {"status": "stopped"}


@router.get("/kafka/status")
async def kafka_consumer_status(current_user: User = Depends(get_current_user)):
    from ingestion.kafka_consumer import kafka_manager
    return kafka_manager.status()


@router.post("/kafka/producer/start")
async def start_kafka_producer(
    interval: int = 30,
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.kafka_producer import kafka_producer
    await kafka_producer.start(interval_seconds=interval)
    return {"status": "started", "interval_seconds": interval}


@router.post("/kafka/producer/stop")
async def stop_kafka_producer(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.kafka_producer import kafka_producer
    await kafka_producer.stop()
    return {"status": "stopped"}


@router.get("/kafka/producer/status")
async def kafka_producer_status(current_user: User = Depends(get_current_user)):
    from ingestion.kafka_producer import kafka_producer
    return kafka_producer.status()


class KafkaTestMessage(BaseModel):
    cell_id: str
    vendor: str
    kpis: Optional[dict] = None


@router.post("/kafka/send")
async def kafka_send_message(
    msg: KafkaTestMessage,
    current_user: User = Depends(get_current_user),
):
    """Send a single test message to Kafka."""
    from ingestion.kafka_producer import kafka_producer
    ok = await kafka_producer.send_single(msg.cell_id, msg.vendor, msg.kpis)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to send message to Kafka")
    return {"status": "sent", "cell_id": msg.cell_id, "vendor": msg.vendor}


# ── UERANSIM Bridge ────────────────────────────────────────────────────────────

@router.post("/ueransim/start")
async def start_ueransim(
    interval: int = 30,
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    # Start log generator first (writes log files), then start bridge to read them
    from ingestion.ueransim_log_generator import start_generator
    from ingestion.ueransim_bridge import ueransim_bridge
    await start_generator()
    await asyncio.sleep(3)   # let generator write initial lines
    await ueransim_bridge.start(interval=interval)
    return {"status": "started", "interval_seconds": interval, "mode": "log_simulator"}


@router.post("/ueransim/stop")
async def stop_ueransim(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.ueransim_log_generator import stop_generator
    from ingestion.ueransim_bridge import ueransim_bridge
    await stop_generator()
    await ueransim_bridge.stop()
    return {"status": "stopped"}


@router.get("/ueransim/status")
async def ueransim_status(current_user: User = Depends(get_current_user)):
    from ingestion.ueransim_bridge import ueransim_bridge
    from ingestion.ueransim_log_generator import get_status as gen_status
    bridge = ueransim_bridge.status()
    bridge["generator"] = gen_status()
    return bridge


# ── Live KPI Simulator ────────────────────────────────────────────────────────

@router.post("/simulator/start")
async def start_simulator(
    interval: int = 30,
    current_user: User = Depends(get_current_user),
):
    """Start the built-in Live KPI Simulator (no external infra needed)."""
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.kpi_simulator import kpi_simulator
    await kpi_simulator.start(interval_seconds=interval)
    return {"status": "started", "interval_seconds": interval, "cells": kpi_simulator.status()["cells"]}


@router.post("/simulator/stop")
async def stop_simulator(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    from ingestion.kpi_simulator import kpi_simulator
    await kpi_simulator.stop()
    return {"status": "stopped"}


@router.get("/simulator/status")
async def simulator_status(current_user: User = Depends(get_current_user)):
    from ingestion.kpi_simulator import kpi_simulator
    return kpi_simulator.status()


# ── Combined Status ────────────────────────────────────────────────────────────

@router.get("/status")
async def all_sources_status(current_user: User = Depends(get_current_user)):
    """Return combined status of all data sources."""

    def safe_status(fn):
        try:
            return fn()
        except Exception as exc:
            return {"running": False, "error": str(exc)}

    from ingestion.folder_watcher import folder_watcher
    from ingestion.snmp_receiver import snmp_receiver
    from ingestion.kafka_consumer import kafka_manager
    from ingestion.kafka_producer import kafka_producer
    from ingestion.kpi_simulator import kpi_simulator

    try:
        from ingestion.ueransim_bridge import ueransim_bridge
        from ingestion.ueransim_log_generator import get_status as gen_status
        bridge = ueransim_bridge.status()
        bridge["generator"] = gen_status()
    except Exception as exc:
        bridge = {"running": False, "error": str(exc)}

    return {
        "folder_watcher": safe_status(folder_watcher.status),
        "snmp": safe_status(snmp_receiver.status),
        "kafka_consumer": safe_status(kafka_manager.status),
        "kafka_producer": safe_status(kafka_producer.status),
        "ueransim": bridge,
        "simulator": safe_status(kpi_simulator.status),
    }
