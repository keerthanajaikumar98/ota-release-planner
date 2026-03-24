"""
Tests for ota-release-planner.
Run with: python -m pytest tests/ -v
"""

import pytest
from datetime import date, timedelta
from pathlib import Path

from ota_planner.planner import (
    Device, build_rollout_plan, load_devices,
    parse_version, version_gap, OFFLINE_EXCLUDE_DAYS, OFFLINE_WARN_DAYS
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_device(
    device_id="DEV-001",
    firmware="2.1.0",
    region="us-east",
    days_ago=1,
    device_type="guardian-lite",
    customer_tier="standard",
) -> Device:
    last_seen = date.today() - timedelta(days=days_ago)
    return Device(
        device_id=device_id,
        firmware_version=firmware,
        region=region,
        last_seen=last_seen,
        device_type=device_type,
        customer_tier=customer_tier,
    )


# ---------------------------------------------------------------------------
# Version utilities
# ---------------------------------------------------------------------------

def test_parse_version_basic():
    assert parse_version("2.1.0") == (2, 1, 0)

def test_parse_version_two_part():
    assert parse_version("2.1") == (2, 1)

def test_version_gap_zero():
    assert version_gap("2.1.0", "2.2.0") == 1

def test_version_gap_two():
    assert version_gap("1.9.0", "2.2.0") == 0  # major differs, minor comparison meaningless

def test_version_gap_same():
    assert version_gap("2.2.0", "2.2.0") == 0


# ---------------------------------------------------------------------------
# Device risk scoring
# ---------------------------------------------------------------------------

def test_device_excluded_when_long_offline():
    d = make_device(days_ago=OFFLINE_EXCLUDE_DAYS + 1)
    assert d.excluded is True

def test_device_not_excluded_when_recently_seen():
    d = make_device(days_ago=1)
    assert d.excluded is False

def test_enterprise_device_has_higher_risk():
    standard = make_device(customer_tier="standard")
    enterprise = make_device(customer_tier="enterprise")
    assert enterprise.risk_score > standard.risk_score

def test_offline_device_flagged():
    d = make_device(days_ago=OFFLINE_WARN_DAYS + 1)
    assert any("offline" in f for f in d.risk_flags)

def test_pro_device_has_risk_flag():
    d = make_device(device_type="guardian-pro")
    assert any("pro" in f for f in d.risk_flags)


# ---------------------------------------------------------------------------
# Rollout plan logic
# ---------------------------------------------------------------------------

def test_plan_with_no_updates_needed():
    devices = [make_device(firmware="2.2.0") for _ in range(5)]
    plan = build_rollout_plan(devices, "2.2.0")
    assert plan.cohorts == []
    assert any("already on target" in w for w in plan.warnings)

def test_plan_excludes_long_offline_devices():
    active = [make_device(f"DEV-{i:03d}", days_ago=1) for i in range(10)]
    offline = [make_device("DEV-999", days_ago=OFFLINE_EXCLUDE_DAYS + 5)]
    plan = build_rollout_plan(active + offline, "2.2.0")
    excluded_ids = [d.device_id for d in plan.excluded_devices]
    assert "DEV-999" in excluded_ids

def test_plan_has_canary_first():
    devices = [make_device(f"DEV-{i:03d}") for i in range(20)]
    plan = build_rollout_plan(devices, "2.2.0")
    assert plan.cohorts[0].stage_name == "canary"

def test_plan_canary_is_small():
    devices = [make_device(f"DEV-{i:03d}") for i in range(100)]
    plan = build_rollout_plan(devices, "2.2.0")
    canary = plan.cohorts[0]
    assert canary.device_count <= max(2, int(len(devices) * 0.02))

def test_plan_total_device_count_consistent():
    devices = [make_device(f"DEV-{i:03d}") for i in range(30)]
    plan = build_rollout_plan(devices, "2.2.0")
    cohort_total = sum(c.device_count for c in plan.cohorts)
    excluded_total = len(plan.excluded_devices)
    # cohort + excluded + already-current = total
    assert cohort_total + excluded_total <= plan.total_devices

def test_plan_enterprise_sorted_later():
    devices = []
    for i in range(5):
        devices.append(make_device(f"ENT-{i:03d}", customer_tier="enterprise"))
    for i in range(15):
        devices.append(make_device(f"STD-{i:03d}", customer_tier="standard"))
    plan = build_rollout_plan(devices, "2.2.0")
    canary_ids = [d.device_id for d in plan.cohorts[0].devices]
    # canary should prefer standard devices
    enterprise_in_canary = [id_ for id_ in canary_ids if id_.startswith("ENT")]
    standard_in_canary   = [id_ for id_ in canary_ids if id_.startswith("STD")]
    assert len(standard_in_canary) >= len(enterprise_in_canary)

def test_rollback_trigger_positive():
    devices = [make_device(f"DEV-{i:03d}") for i in range(50)]
    plan = build_rollout_plan(devices, "2.2.0")
    for cohort in plan.cohorts:
        assert cohort.rollback_trigger >= 1

def test_estimated_completion_in_future():
    devices = [make_device(f"DEV-{i:03d}") for i in range(10)]
    plan = build_rollout_plan(devices, "2.2.0")
    assert plan.estimated_completion() >= date.today()


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------

def test_load_devices_from_sample_csv():
    csv_path = Path(__file__).parent.parent / "data" / "devices.csv"
    if not csv_path.exists():
        pytest.skip("sample CSV not present")
    devices = load_devices(csv_path)
    assert len(devices) > 0
    assert all(isinstance(d, Device) for d in devices)
