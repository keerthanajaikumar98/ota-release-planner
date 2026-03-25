# OTA Release Planner

**[→ Live Demo](https://keerthanajaikumar98.github.io/ota-release-planner/)**

A CLI tool that generates staged OTA firmware rollout plans from a device inventory CSV.

Built as a portfolio project by a Technical Product Manager to demonstrate how fleet management concepts — canary rings, risk gating, rollback thresholds — can be operationalized in code.

---

## The problem it solves

When you're shipping firmware to thousands of edge devices, you don't push to everyone at once. You need a staged rollout:

```
canary (1%)  →  early-ring (10%)  →  general (50%)  →  full (100%)
```

...with risk gates between each stage. But which devices go in canary? What's the rollback trigger? Which devices should be excluded entirely? This tool answers those questions automatically.

---

## Quick start

```bash
git clone https://github.com/keerthanajaikumar98/ota-release-planner.git
cd ota-release-planner
python plan.py --devices data/devices.csv --target 2.2.0
```

No dependencies required — pure Python 3.8+.

---

## Usage

```
python plan.py --devices FILE --target VERSION [--verbose] [--json]

arguments:
  --devices FILE      Path to device inventory CSV
  --target VERSION    Target firmware version (e.g. 2.2.0)
  --verbose           Show per-device risk flags and full device lists
  --json              Output as JSON (pipe-friendly)
```

### Examples

```bash
# Standard plan
python plan.py --devices data/devices.csv --target 2.2.0

# Full per-device risk breakdown
python plan.py --devices data/devices.csv --target 2.2.0 --verbose

# Pipe JSON to a Slack webhook or dashboard
python plan.py --devices data/devices.csv --target 2.2.0 --json | jq '.cohorts[0]'
```

---

## Sample output

```
──────────────────────────────────────────────────────────────
  OTA ROLLOUT PLAN  →  firmware 2.2.0
  Generated 2026-03-24  ·  30 devices in fleet
──────────────────────────────────────────────────────────────

  Total fleet size:                        30
  Eligible for update:                     30
  Excluded (long offline):                 0
  Stages in plan:                          4
  Est. completion:                         2026-03-30

  WARNINGS
  !  11 device(s) are 2+ minor versions behind — recommend manual validation.

  ROLLOUT STAGES

  ◆  Stage 1: CANARY                              1% of fleet
     ░░░░░░░░░░░░░░░░░░░░  1 device
     DEV-004
     ↓  wait 24h — monitor error rates before proceeding

  ◈  Stage 2: EARLY-RING                          10% of fleet
     ██░░░░░░░░░░░░░░░░░░  3 devices
     DEV-006  DEV-008  DEV-014
     ↓  wait 48h — monitor error rates before proceeding

  ...

  ROLLBACK POLICY

  canary        Rollback if >1 device(s) report errors within 24h window
  early-ring    Rollback if >1 device(s) report errors within 48h window
  general       Rollback if >1 device(s) report errors within 72h window
```

---

## Device CSV format

```csv
device_id,firmware_version,region,last_seen,device_type,customer_tier
DEV-001,2.1.0,us-east,2026-03-23,guardian-pro,enterprise
DEV-002,2.0.3,us-west,2026-03-10,guardian-lite,standard
```

| Field | Description |
|---|---|
| `device_id` | Unique device identifier |
| `firmware_version` | Current firmware (semver) |
| `region` | Deployment region |
| `last_seen` | Last heartbeat date (YYYY-MM-DD) |
| `device_type` | Hardware model |
| `customer_tier` | `enterprise` or `standard` |

---

## How risk scoring works

Each device is scored before cohort assignment:

| Signal | Risk points |
|---|---|
| Enterprise customer | +3 |
| Pro hardware model | +1 |
| Offline 7–29 days | +2 |
| Offline 30+ days | Excluded from rollout entirely |
| 2+ minor versions behind | Warning flagged; manual validation recommended |

Devices are sorted lowest-risk first, so canary always gets the safest devices. Enterprise devices are pushed toward later stages by default.

---

## Rollback policy

Each cohort has a rollback trigger threshold calculated as:

```
rollback_trigger = max(1, floor(cohort_device_count × 5%))
```

If more than that many devices report errors within the stage's monitoring window, the plan recommends halting the rollout.

---

## Project structure

```
ota-release-planner/
├── plan.py                  # CLI entry point
├── ota_planner/
│   ├── __init__.py
│   ├── planner.py           # Core logic: device loading, risk scoring, plan building
│   └── renderer.py          # Terminal output (color + JSON)
├── data/
│   └── devices.csv          # Sample device inventory (30 devices)
└── tests/
    └── test_planner.py      # 19 unit tests
```

---

## Running tests

```bash
pip install pytest
python -m pytest tests/ -v
```

---

## PM context

This project models the OTA rollout workflow I've worked with across connected hardware products. The core decisions it automates — cohort sizing, risk-based device ordering, enterprise customer protection, rollback triggers — are the same decisions that get made manually in spreadsheets at most companies.

The `--json` flag is intentional: in a real system, this output would feed into a deployment dashboard, a Slack approval workflow, or a CI/CD gate. This tool is the planner layer that sits upstream of that execution.

---

## What's next

- [ ] `--dry-run` flag to preview without generating a plan file
- [ ] Region-based cohort splitting (roll out us-east before eu-west)
- [ ] Integration with fleet-anomaly-detector output as device input
- [ ] YAML config for custom rollout percentages and wait times

---

## Related projects

- [`fleet-anomaly-detector`](https://github.com/keerthanajaikumar98/fleet-anomaly-detector) — surfaces offline, low-battery, and firmware-drift issues from telemetry data
- [`fleet-incident-triage-agent`](https://github.com/keerthanajaikumar98/fleet-incident-triage-agent) — LangChain agent that reads error logs and drafts incident summaries
