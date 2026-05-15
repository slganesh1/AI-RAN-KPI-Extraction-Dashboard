# UERANSIM Setup Guide

## Architecture

```
UERANSIM gNB ──NGAP/N2──► Open5GS AMF/SMF/UPF (5G Core)
UERANSIM UE1 ──RRC──────► UERANSIM gNB
UERANSIM UE2 ──RRC──────► UERANSIM gNB
                                │
                          log files
                                │
                    ueransim_bridge.py
                                │
                          InfluxDB (ran_kpis)
                                │
                    AI-RAN KPI Dashboard
```

## Step 1 — Start all containers

```bash
docker compose -f docker-compose.yml -f docker-compose.ueransim.yml up -d
```

This adds 5 containers:
- `ran_open5gs`      — 5G Core (AMF, SMF, UPF, UDM, PCF, AUSF, NRF)
- `ran_mongo`        — subscriber database for Open5GS
- `ran_ueransim_gnb` — simulated 5G base station (gNB)
- `ran_ueransim_ue1` — simulated UE #1 (IMSI 999700000000001)
- `ran_ueransim_ue2` — simulated UE #2 (IMSI 999700000000002)

## Step 2 — Register subscribers in Open5GS WebUI

Open http://localhost:9999 (admin / 1423)

Add subscriber for each UE:
| Field   | Value                            |
|---------|----------------------------------|
| IMSI    | 999700000000001                  |
| Key     | 465B5CE8B199B49FAA5F0A2EE238A6BC |
| OPc     | E8ED289DEBA952E4283B54E88E6183CA |
| APN     | internet                         |
| SST     | 1                                |

Repeat for IMSI 999700000000002.

## Step 3 — Verify UERANSIM is running

```bash
# gNB should say "NG Setup procedure is successful"
docker logs ran_ueransim_gnb --tail 20

# UE should say "PDU Session establishment is successful"
docker logs ran_ueransim_ue1 --tail 20
docker logs ran_ueransim_ue2 --tail 20
```

## Step 4 — Start the bridge

In the dashboard → Data Sources tab → UERANSIM Bridge → **Start Bridge**

Or via API:
```bash
curl -X POST http://localhost:8000/api/data-sources/ueransim/start \
     -H "Authorization: Bearer <token>"
```

## Step 5 — Verify KPI data

```bash
# Should show ueransim vendor cells
curl http://localhost:8000/api/kpi/cells -H "Authorization: Bearer <token>"
```

## KPIs extracted from UERANSIM logs

| KPI | Source |
|-----|--------|
| `rsrp_dbm` | UE measurement reports |
| `sinr_db` | UE measurement reports |
| `user_throughput_dl_mbps` | PDCP layer DL throughput |
| `prb_utilization_pct` | active UE count / cell capacity |
| `cssr_pct` | RRC setup success / total attempts |
| `drop_call_rate_pct` | PDU session failures / total |
| `handover_failure_rate` | HO failures / HO initiations |
| `cell_availability_pct` | gNB uptime tracking |
| `volte_mos_score` | derived from SINR (ITU-T E-model) |

## Troubleshooting

**gNB says "NG setup failed"**
- Open5GS AMF is not reachable — wait 10s for it to start
- Check: `docker logs ran_open5gs | grep amf`

**UE says "Initial Registration failed"**
- Subscriber not registered in Open5GS WebUI
- Check IMSI/Key/OPc match the values above

**Bridge shows "Log directory not found"**
- Run Step 1 first; the `ueransim_logs` Docker volume must exist
- Check: `docker volume ls | grep ueransim`

**No KPI data appearing**
- Check bridge status in Data Sources tab
- Check: `docker logs ran_ueransim_ue1 | grep -i rsrp`
