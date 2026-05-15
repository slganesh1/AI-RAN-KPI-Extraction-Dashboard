"""
Realistic RAN KPI synthetic data generator.
Mimics Ericsson, Nokia, and Huawei PM export formats.
Injects realistic fault scenarios for demo/POC.
"""

import random
import math
import json
import csv
import os
from datetime import datetime, timedelta
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────

VENDORS = ["ericsson", "nokia", "huawei"]
NUM_CELLS = 20          # cells per vendor
HOURS = 48              # 48h of data at 15-min granularity
INTERVAL_MIN = 15
OUTPUT_DIR = Path(__file__).parent

# Cell definitions: cell_id → scenario
SCENARIOS = {
    "NORMAL": 0.6,         # 60% cells normal
    "CONGESTION": 0.15,    # 15% congestion
    "COVERAGE_ISSUE": 0.1, # 10% coverage hole
    "RADIO_INSTABILITY": 0.1,
    "VOLTE_DEGRADATION": 0.05,
}

# ── KPI baseline values per scenario ─────────────────────────────────────────

BASELINES = {
    "NORMAL": {
        "rsrp_dbm":              {"mean": -85, "std": 5},
        "sinr_db":               {"mean": 12,  "std": 3},
        "prb_utilization_pct":   {"mean": 45,  "std": 10},
        "bler_pct":              {"mean": 3,   "std": 1},
        "harq_retx_rate_pct":    {"mean": 8,   "std": 2},
        "rlc_retx_rate_pct":     {"mean": 0.3, "std": 0.1},
        "handover_failure_rate": {"mean": 1.5, "std": 0.5},
        "handover_latency_ms":   {"mean": 30,  "std": 5},
        "cssr_pct":              {"mean": 99.5,"std": 0.2},
        "drop_call_rate_pct":    {"mean": 0.2, "std": 0.05},
        "user_throughput_dl_mbps":{"mean": 45, "std": 10},
        "spectral_efficiency_bps_hz":{"mean": 3.5,"std": 0.3},
        "cell_availability_pct": {"mean": 99.9,"std": 0.05},
        "volte_mos_score":       {"mean": 4.2, "std": 0.15},
        "video_buffering_rate_pct":{"mean": 0.5,"std": 0.2},
    },
    "CONGESTION": {
        "rsrp_dbm":              {"mean": -88, "std": 5},
        "sinr_db":               {"mean": 3,   "std": 2},     # LOW
        "prb_utilization_pct":   {"mean": 88,  "std": 5},     # HIGH
        "bler_pct":              {"mean": 8,   "std": 2},
        "harq_retx_rate_pct":    {"mean": 18,  "std": 3},
        "rlc_retx_rate_pct":     {"mean": 0.8, "std": 0.2},
        "handover_failure_rate": {"mean": 3.5, "std": 1},
        "handover_latency_ms":   {"mean": 55,  "std": 10},
        "cssr_pct":              {"mean": 97.5,"std": 0.5},
        "drop_call_rate_pct":    {"mean": 0.7, "std": 0.1},
        "user_throughput_dl_mbps":{"mean": 18, "std": 5},
        "spectral_efficiency_bps_hz":{"mean": 2.1,"std": 0.3},
        "cell_availability_pct": {"mean": 99.8,"std": 0.1},
        "volte_mos_score":       {"mean": 3.6, "std": 0.2},
        "video_buffering_rate_pct":{"mean": 3.0,"std": 0.5},
    },
    "COVERAGE_ISSUE": {
        "rsrp_dbm":              {"mean": -113,"std": 4},      # WEAK
        "sinr_db":               {"mean": -1,  "std": 2},      # VERY LOW
        "prb_utilization_pct":   {"mean": 60,  "std": 10},
        "bler_pct":              {"mean": 22,  "std": 5},      # HIGH
        "harq_retx_rate_pct":    {"mean": 28,  "std": 4},      # HIGH
        "rlc_retx_rate_pct":     {"mean": 1.5, "std": 0.3},
        "handover_failure_rate": {"mean": 6.5, "std": 1.5},    # HIGH
        "handover_latency_ms":   {"mean": 80,  "std": 15},
        "cssr_pct":              {"mean": 94.0,"std": 1.0},
        "drop_call_rate_pct":    {"mean": 1.5, "std": 0.3},
        "user_throughput_dl_mbps":{"mean": 8,  "std": 3},
        "spectral_efficiency_bps_hz":{"mean": 1.2,"std": 0.2},
        "cell_availability_pct": {"mean": 99.5,"std": 0.2},
        "volte_mos_score":       {"mean": 2.8, "std": 0.3},
        "video_buffering_rate_pct":{"mean": 7.0,"std": 1.0},
    },
    "RADIO_INSTABILITY": {
        "rsrp_dbm":              {"mean": -95, "std": 8},
        "sinr_db":               {"mean": 6,   "std": 4},
        "prb_utilization_pct":   {"mean": 55,  "std": 12},
        "bler_pct":              {"mean": 12,  "std": 3},
        "harq_retx_rate_pct":    {"mean": 20,  "std": 4},
        "rlc_retx_rate_pct":     {"mean": 2.5, "std": 0.5},   # HIGH
        "handover_failure_rate": {"mean": 4.0, "std": 1.0},
        "handover_latency_ms":   {"mean": 65,  "std": 20},
        "cssr_pct":              {"mean": 96.5,"std": 0.8},
        "drop_call_rate_pct":    {"mean": 0.9, "std": 0.2},
        "user_throughput_dl_mbps":{"mean": 22, "std": 8},
        "spectral_efficiency_bps_hz":{"mean": 2.5,"std": 0.4},
        "cell_availability_pct": {"mean": 99.6,"std": 0.15},
        "volte_mos_score":       {"mean": 3.3, "std": 0.3},
        "video_buffering_rate_pct":{"mean": 4.0,"std": 0.8},
    },
    "VOLTE_DEGRADATION": {
        "rsrp_dbm":              {"mean": -92, "std": 5},
        "sinr_db":               {"mean": 4,   "std": 2},
        "prb_utilization_pct":   {"mean": 65,  "std": 10},
        "bler_pct":              {"mean": 7,   "std": 2},
        "harq_retx_rate_pct":    {"mean": 12,  "std": 3},
        "rlc_retx_rate_pct":     {"mean": 0.6, "std": 0.15},
        "handover_failure_rate": {"mean": 2.5, "std": 0.5},
        "handover_latency_ms":   {"mean": 40,  "std": 8},
        "cssr_pct":              {"mean": 98.5,"std": 0.3},
        "drop_call_rate_pct":    {"mean": 0.4, "std": 0.1},
        "user_throughput_dl_mbps":{"mean": 30, "std": 8},
        "spectral_efficiency_bps_hz":{"mean": 2.8,"std": 0.3},
        "cell_availability_pct": {"mean": 99.8,"std": 0.08},
        "volte_mos_score":       {"mean": 2.5, "std": 0.4},   # LOW
        "video_buffering_rate_pct":{"mean": 1.5,"std": 0.4},
    },
}

# Vendor-specific counter name maps
COUNTER_NAMES = {
    "ericsson": {
        "rsrp_dbm": "pmRsrpPuschBased",
        "sinr_db": "pmSinrPuschBased",
        "prb_utilization_pct": "pmPrbUsedDlPct",
        "bler_pct": "pmBlerDl",
        "harq_retx_rate_pct": "pmHarqRetxDlPct",
        "rlc_retx_rate_pct": "pmRlcRetxDlPct",
        "handover_failure_rate": "pmHoExeFailPct",
        "handover_latency_ms": "pmHoExeDurAvg",
        "cssr_pct": "pmRrcConnEstabSuccPct",
        "drop_call_rate_pct": "pmErabRelAbnPct",
        "user_throughput_dl_mbps": "pmPdcpThroughputDlMbps",
        "spectral_efficiency_bps_hz": "pmMacSeDl",
        "cell_availability_pct": "pmCellAvailPct",
        "volte_mos_score": "pmVolteMos",
        "video_buffering_rate_pct": "pmVideoBuffRatePct",
    },
    "nokia": {
        "rsrp_dbm": "RSRP_LEVEL_AVG",
        "sinr_db": "SINR_LEVEL_AVG",
        "prb_utilization_pct": "PRB_UTIL_DL",
        "bler_pct": "BLER_DL",
        "harq_retx_rate_pct": "HARQ_RETX_RATE",
        "rlc_retx_rate_pct": "RLC_RETX_RATE",
        "handover_failure_rate": "HO_EXEC_FAIL_RATE",
        "handover_latency_ms": "HO_EXEC_DURATION",
        "cssr_pct": "RRC_SETUP_SUCC_RATE",
        "drop_call_rate_pct": "ERAB_DROP_RATE",
        "user_throughput_dl_mbps": "TPUT_DL_MBPS",
        "spectral_efficiency_bps_hz": "MAC_SE_DL",
        "cell_availability_pct": "CELL_AVAIL_RATE",
        "volte_mos_score": "VOLTE_MOS",
        "video_buffering_rate_pct": "VIDEO_BUFF_RATE",
    },
    "huawei": {
        "rsrp_dbm": "RF.rsrpAvg",
        "sinr_db": "RF.sinrAvg",
        "prb_utilization_pct": "RRU.PrbUsedDlPct",
        "bler_pct": "HARQ.BlerDl",
        "harq_retx_rate_pct": "HARQ.RetxRateDl",
        "rlc_retx_rate_pct": "RLC.RetxRateDl",
        "handover_failure_rate": "HO.ExecFailRate",
        "handover_latency_ms": "HO.ExecDelay",
        "cssr_pct": "RRC.SetupSuccRate",
        "drop_call_rate_pct": "ERAB.AbnRelRate",
        "user_throughput_dl_mbps": "PDCP.ThroughputDl",
        "spectral_efficiency_bps_hz": "SE.DL",
        "cell_availability_pct": "Cell.AvailRate",
        "volte_mos_score": "VoLTE.MOS",
        "video_buffering_rate_pct": "Video.BuffRate",
    },
}


def clamp(value, min_val, max_val):
    return max(min_val, min(max_val, value))


def add_time_of_day_effect(kpi_name, base_value, hour):
    """Add realistic time-of-day patterns (busy hours 8-10, 12-14, 18-21)."""
    busy_hours = list(range(8, 11)) + list(range(12, 15)) + list(range(18, 22))
    multiplier = 1.0

    if hour in busy_hours:
        if kpi_name == "prb_utilization_pct":
            multiplier = 1.3
        elif kpi_name == "user_throughput_dl_mbps":
            multiplier = 0.8
        elif kpi_name in ("bler_pct", "harq_retx_rate_pct"):
            multiplier = 1.2

    return base_value * multiplier


def generate_kpi_value(kpi_name, scenario, timestamp):
    baseline = BASELINES[scenario][kpi_name]
    value = random.gauss(baseline["mean"], baseline["std"])

    hour = timestamp.hour
    value = add_time_of_day_effect(kpi_name, value, hour)

    # Clamp to realistic bounds
    bounds = {
        "rsrp_dbm":               (-130, -60),
        "sinr_db":                (-10, 30),
        "prb_utilization_pct":    (0, 100),
        "bler_pct":               (0, 50),
        "harq_retx_rate_pct":     (0, 50),
        "rlc_retx_rate_pct":      (0, 10),
        "handover_failure_rate":  (0, 20),
        "handover_latency_ms":    (5, 200),
        "cssr_pct":               (80, 100),
        "drop_call_rate_pct":     (0, 10),
        "user_throughput_dl_mbps":(0.5, 150),
        "spectral_efficiency_bps_hz":(0.5, 6),
        "cell_availability_pct":  (90, 100),
        "volte_mos_score":        (1.0, 5.0),
        "video_buffering_rate_pct":(0, 30),
    }
    lo, hi = bounds.get(kpi_name, (-1e9, 1e9))
    return round(clamp(value, lo, hi), 3)


def assign_scenarios(num_cells):
    """Assign a scenario to each cell based on probability distribution."""
    cells = {}
    scenarios_list = list(SCENARIOS.keys())
    weights = list(SCENARIOS.values())
    for i in range(num_cells):
        cell_id = f"CELL_{i+1:03d}"
        cells[cell_id] = random.choices(scenarios_list, weights=weights)[0]
    return cells


def generate_ericsson_xml(cells, start_time, hours, interval_min, output_path):
    """Generate Ericsson PM XML file (3GPP TS 32.401 format)."""
    timestamps = [
        start_time + timedelta(minutes=i * interval_min)
        for i in range(int(hours * 60 / interval_min))
    ]

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<measCollecFile xmlns="http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec">')
    lines.append(f'  <fileHeader fileFormatVersion="32.435 V10.0" vendorName="Ericsson" dnPrefix="SubNetwork=ONRM_ROOT_MO,SubNetwork=LTE"/>')
    lines.append('  <measData>')

    for cell_id, scenario in cells.items():
        lines.append(f'    <managedElement localDn="MeContext={cell_id},ManagedElement=1,ENodeBFunction=1,EUtranCellFDD={cell_id}"/>')
        lines.append('    <measInfo>')
        lines.append('      <job jobId="PM_RAN_KPI"/>')

        for ts in timestamps:
            lines.append(f'      <granPeriod duration="PT{interval_min}M" endTime="{ts.isoformat()}Z"/>')
            lines.append('      <measTypes>')
            kpi_keys = list(COUNTER_NAMES["ericsson"].keys())
            counter_names = [COUNTER_NAMES["ericsson"][k] for k in kpi_keys]
            lines.append('        ' + ' '.join(counter_names))
            lines.append('      </measTypes>')
            values = [str(generate_kpi_value(k, scenario, ts)) for k in kpi_keys]
            lines.append(f'      <measValue measObjLdn="{cell_id}">')
            lines.append('        <measResults>' + ' '.join(values) + '</measResults>')
            lines.append('      </measValue>')

        lines.append('    </measInfo>')

    lines.append('  </measData>')
    lines.append('</measCollecFile>')

    with open(output_path, "w") as f:
        f.write("\n".join(lines))
    print(f"  [Ericsson] XML → {output_path}")


def generate_nokia_csv(cells, start_time, hours, interval_min, output_path):
    """Generate Nokia NetAct CSV export format."""
    timestamps = [
        start_time + timedelta(minutes=i * interval_min)
        for i in range(int(hours * 60 / interval_min))
    ]

    fieldnames = ["PERIOD_START_TIME", "MOID", "VENDOR"] + list(COUNTER_NAMES["nokia"].values())

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for cell_id, scenario in cells.items():
            for ts in timestamps:
                row = {
                    "PERIOD_START_TIME": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "MOID": f"PLMN-PLMN/LNBTS-{cell_id}/LNCEL-{cell_id}",
                    "VENDOR": "Nokia",
                }
                for kpi_name, counter in COUNTER_NAMES["nokia"].items():
                    row[counter] = generate_kpi_value(kpi_name, scenario, ts)
                writer.writerow(row)

    print(f"  [Nokia]    CSV → {output_path}")


def generate_huawei_csv(cells, start_time, hours, interval_min, output_path):
    """Generate Huawei U2000 CSV export format."""
    timestamps = [
        start_time + timedelta(minutes=i * interval_min)
        for i in range(int(hours * 60 / interval_min))
    ]

    fieldnames = ["Start Time", "Cell Name", "eNodeB Name", "Vendor"] + list(COUNTER_NAMES["huawei"].values())

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for cell_id, scenario in cells.items():
            for ts in timestamps:
                row = {
                    "Start Time": ts.strftime("%Y/%m/%d %H:%M"),
                    "Cell Name": cell_id,
                    "eNodeB Name": f"eNB_{cell_id[:8]}",
                    "Vendor": "Huawei",
                }
                for kpi_name, counter in COUNTER_NAMES["huawei"].items():
                    row[counter] = generate_kpi_value(kpi_name, scenario, ts)
                writer.writerow(row)

    print(f"  [Huawei]   CSV → {output_path}")


def save_scenario_metadata(all_cells, output_path):
    """Save ground-truth scenario labels for validation."""
    with open(output_path, "w") as f:
        json.dump(all_cells, f, indent=2)
    print(f"  [Meta]     Scenarios → {output_path}")


def main():
    print("=" * 60)
    print("  RAN KPI Synthetic Data Generator")
    print("=" * 60)

    start_time = datetime.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=HOURS)

    all_cell_scenarios = {}
    for vendor in VENDORS:
        cells = assign_scenarios(NUM_CELLS)
        # prefix cell IDs with vendor
        prefixed = {f"{vendor.upper()}_{k}": v for k, v in cells.items()}
        all_cell_scenarios.update(prefixed)

        vendor_dir = OUTPUT_DIR / vendor
        vendor_dir.mkdir(exist_ok=True)

        ts_str = start_time.strftime("%Y%m%d%H%M")

        if vendor == "ericsson":
            generate_ericsson_xml(
                cells, start_time, HOURS, INTERVAL_MIN,
                vendor_dir / f"A{ts_str}_ericsson_ran_kpi.xml"
            )
        elif vendor == "nokia":
            generate_nokia_csv(
                cells, start_time, HOURS, INTERVAL_MIN,
                vendor_dir / f"nokia_netact_{ts_str}.csv"
            )
        elif vendor == "huawei":
            generate_huawei_csv(
                cells, start_time, HOURS, INTERVAL_MIN,
                vendor_dir / f"huawei_u2000_{ts_str}.csv"
            )

    save_scenario_metadata(all_cell_scenarios, OUTPUT_DIR / "cell_scenarios.json")

    print()
    print("Summary:")
    from collections import Counter
    counts = Counter(all_cell_scenarios.values())
    for scenario, count in sorted(counts.items()):
        print(f"  {scenario:<22} {count} cells")
    print(f"\nTotal: {sum(counts.values())} cells × {VENDORS} vendors")
    print(f"Time range: {start_time.isoformat()}Z → {datetime.utcnow().isoformat()}Z")
    print(f"Granularity: {INTERVAL_MIN} min  |  {HOURS}h total")
    print("=" * 60)


if __name__ == "__main__":
    main()
