"""
Core OTA rollout planning logic.
Handles device classification, risk scoring, cohort assignment, and plan generation.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
import re


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

OFFLINE_WARN_DAYS = 7       # flag device if not seen in this many days
OFFLINE_EXCLUDE_DAYS = 30   # exclude from canary if not seen in this many days
LEGACY_VERSION_GAPS = 2     # versions behind = "legacy" (needs extra scrutiny)

ROLLOUT_STAGES = [
    {"name": "canary",      "pct": 1,   "wait_hours": 24},
    {"name": "early-ring",  "pct": 10,  "wait_hours": 48},
    {"name": "general",     "pct": 50,  "wait_hours": 72},
    {"name": "full",        "pct": 100, "wait_hours": 0},
]

ROLLBACK_THRESHOLD_PCT = 5   # if >5% of a cohort errors, recommend rollback


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class Device:
    device_id: str
    firmware_version: str
    region: str
    last_seen: date
    device_type: str
    customer_tier: str

    # computed fields
    days_offline: int = 0
    risk_flags: list[str] = field(default_factory=list)
    risk_score: int = 0       # 0 = low, higher = more caution needed
    excluded: bool = False    # excluded from rollout entirely
    cohort: Optional[str] = None

    def __post_init__(self):
        self.days_offline = (date.today() - self.last_seen).days
        self._compute_risk()

    def _compute_risk(self):
        score = 0

        if self.days_offline >= OFFLINE_EXCLUDE_DAYS:
            self.risk_flags.append(f"offline {self.days_offline}d — excluded from rollout")
            self.excluded = True
            return

        if self.days_offline >= OFFLINE_WARN_DAYS:
            self.risk_flags.append(f"offline {self.days_offline}d")
            score += 2

        if self.customer_tier == "enterprise":
            self.risk_flags.append("enterprise customer")
            score += 3

        if self.device_type == "guardian-pro":
            self.risk_flags.append("pro hardware")
            score += 1

        self.risk_score = score


@dataclass
class RolloutCohort:
    stage_name: str
    stage_pct: int
    devices: list[Device]
    wait_hours: int
    notes: list[str] = field(default_factory=list)

    @property
    def device_count(self):
        return len(self.devices)

    @property
    def rollback_trigger(self):
        threshold = max(1, int(self.device_count * ROLLBACK_THRESHOLD_PCT / 100))
        return threshold


@dataclass
class RolloutPlan:
    target_firmware: str
    current_date: date
    total_devices: int
    excluded_devices: list[Device]
    cohorts: list[RolloutCohort]
    warnings: list[str] = field(default_factory=list)

    @property
    def eligible_devices(self):
        return self.total_devices - len(self.excluded_devices)

    def estimated_completion(self) -> date:
        total_hours = sum(c.wait_hours for c in self.cohorts)
        return self.current_date + timedelta(hours=total_hours)


# ---------------------------------------------------------------------------
# Version utilities
# ---------------------------------------------------------------------------

def parse_version(v: str) -> tuple[int, ...]:
    """Parse semver string into comparable tuple."""
    parts = re.split(r"[.\-]", v.strip())
    result = []
    for p in parts:
        try:
            result.append(int(p))
        except ValueError:
            pass
    return tuple(result)


def version_gap(current: str, target: str) -> int:
    """Return how many minor versions behind current is from target."""
    c = parse_version(current)
    t = parse_version(target)
    if len(c) < 2 or len(t) < 2:
        return 0
    # Compare minor version difference (index 1)
    return max(0, t[1] - c[1])


# ---------------------------------------------------------------------------
# Plan builder
# ---------------------------------------------------------------------------

def load_devices(csv_path: Path) -> list[Device]:
    devices = []
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            last_seen = datetime.strptime(row["last_seen"].strip(), "%Y-%m-%d").date()
            devices.append(Device(
                device_id=row["device_id"].strip(),
                firmware_version=row["firmware_version"].strip(),
                region=row["region"].strip(),
                last_seen=last_seen,
                device_type=row["device_type"].strip(),
                customer_tier=row["customer_tier"].strip(),
            ))
    return devices


def build_rollout_plan(devices: list[Device], target_firmware: str) -> RolloutPlan:
    today = date.today()
    warnings = []

    # Split excluded vs eligible
    excluded = [d for d in devices if d.excluded]
    eligible = [d for d in devices if not d.excluded]

    # Skip devices already on target firmware
    needs_update = [d for d in eligible if d.firmware_version != target_firmware]
    already_current = [d for d in eligible if d.firmware_version == target_firmware]

    if not needs_update:
        warnings.append("All eligible devices are already on target firmware.")
        return RolloutPlan(
            target_firmware=target_firmware,
            current_date=today,
            total_devices=len(devices),
            excluded_devices=excluded,
            cohorts=[],
            warnings=warnings,
        )

    # Flag any legacy-version devices (large version gap)
    legacy = [d for d in needs_update if version_gap(d.firmware_version, target_firmware) >= LEGACY_VERSION_GAPS]
    if legacy:
        warnings.append(
            f"{len(legacy)} device(s) are {LEGACY_VERSION_GAPS}+ minor versions behind — "
            "recommend manual validation before inclusion in canary."
        )

    # Sort eligible devices: lowest risk first for canary, enterprise last
    sorted_devices = sorted(needs_update, key=lambda d: (d.risk_score, d.customer_tier == "enterprise"))

    # Assign cohorts
    cohorts: list[RolloutCohort] = []
    total = len(sorted_devices)
    assigned = 0

    for i, stage in enumerate(ROLLOUT_STAGES):
        if i == len(ROLLOUT_STAGES) - 1:
            # Final stage gets all remaining
            cohort_devices = sorted_devices[assigned:]
        else:
            count = max(1, int(total * stage["pct"] / 100))
            cohort_devices = sorted_devices[assigned: assigned + count]

        if not cohort_devices:
            continue

        notes = []
        enterprise_in_cohort = [d for d in cohort_devices if d.customer_tier == "enterprise"]
        if enterprise_in_cohort and stage["name"] == "canary":
            notes.append(
                f"⚠  {len(enterprise_in_cohort)} enterprise device(s) in canary — "
                "consider swapping for standard-tier devices if possible."
            )

        offline_in_cohort = [d for d in cohort_devices if d.days_offline >= OFFLINE_WARN_DAYS]
        if offline_in_cohort:
            notes.append(
                f"{len(offline_in_cohort)} device(s) were last seen "
                f">{OFFLINE_WARN_DAYS}d ago — monitor closely post-update."
            )

        cohorts.append(RolloutCohort(
            stage_name=stage["name"],
            stage_pct=stage["pct"],
            devices=cohort_devices,
            wait_hours=stage["wait_hours"],
            notes=notes,
        ))
        assigned += len(cohort_devices)

    if already_current:
        warnings.append(
            f"{len(already_current)} device(s) already on {target_firmware} — excluded from plan."
        )

    return RolloutPlan(
        target_firmware=target_firmware,
        current_date=today,
        total_devices=len(devices),
        excluded_devices=excluded,
        cohorts=cohorts,
        warnings=warnings,
    )
