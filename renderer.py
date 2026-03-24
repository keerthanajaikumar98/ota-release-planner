"""
Terminal output renderer for rollout plans.
Handles both rich colored output and plain text fallback.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

from .planner import RolloutPlan, RolloutCohort, Device


# ---------------------------------------------------------------------------
# ANSI color helpers (no external deps)
# ---------------------------------------------------------------------------

def _supports_color() -> bool:
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"

BLACK   = "\033[30m"
RED     = "\033[31m"
GREEN   = "\033[32m"
YELLOW  = "\033[33m"
BLUE    = "\033[34m"
MAGENTA = "\033[35m"
CYAN    = "\033[36m"
WHITE   = "\033[37m"

BG_RED    = "\033[41m"
BG_GREEN  = "\033[42m"
BG_YELLOW = "\033[43m"
BG_BLUE   = "\033[44m"


def c(text: str, *codes: str) -> str:
    if not _supports_color():
        return text
    return "".join(codes) + text + RESET


def bar(filled: int, total: int = 20, fill_char: str = "█", empty_char: str = "░") -> str:
    n = round(filled / 100 * total) if total else 0
    return fill_char * n + empty_char * (total - n)


STAGE_COLORS = {
    "canary":      YELLOW,
    "early-ring":  CYAN,
    "general":     BLUE,
    "full":        GREEN,
}

STAGE_ICONS = {
    "canary":     "◆",
    "early-ring": "◈",
    "general":    "●",
    "full":       "★",
}


# ---------------------------------------------------------------------------
# Main render functions
# ---------------------------------------------------------------------------

def render_plan(plan: RolloutPlan, verbose: bool = False, output_json: bool = False) -> None:
    if output_json:
        _render_json(plan)
        return
    _render_header(plan)
    _render_summary(plan)
    if plan.warnings:
        _render_warnings(plan.warnings)
    if not plan.cohorts:
        print()
        return
    _render_cohorts(plan, verbose=verbose)
    _render_timeline(plan)
    _render_rollback_policy(plan)
    _render_footer(plan)


def _render_header(plan: RolloutPlan) -> None:
    width = 62
    print()
    print(c("─" * width, DIM))
    title = f"  OTA ROLLOUT PLAN  →  firmware {plan.target_firmware}"
    print(c(f"{title}", BOLD, WHITE))
    print(c(f"  Generated {plan.current_date}  ·  {plan.total_devices} devices in fleet", DIM))
    print(c("─" * width, DIM))


def _render_summary(plan: RolloutPlan) -> None:
    print()
    eligible = plan.eligible_devices
    excluded = len(plan.excluded_devices)
    needs_update = sum(c.device_count for cohort in plan.cohorts for c in [cohort])

    rows = [
        ("Total fleet size",      str(plan.total_devices)),
        ("Eligible for update",   c(str(eligible), GREEN, BOLD)),
        ("Excluded (long offline)", c(str(excluded), RED if excluded else DIM)),
        ("Stages in plan",        str(len(plan.cohorts))),
        ("Est. completion",       str(plan.estimated_completion())),
    ]
    for label, value in rows:
        print(f"  {c(label + ':', DIM):<40} {value}")
    print()


def _render_warnings(warnings: list[str]) -> None:
    print(c("  WARNINGS", BOLD, YELLOW))
    for w in warnings:
        print(f"  {c('!', YELLOW, BOLD)}  {w}")
    print()


def _render_cohorts(plan: RolloutPlan, verbose: bool) -> None:
    print(c("  ROLLOUT STAGES", BOLD, WHITE))
    print()

    cumulative_pct = 0
    for i, cohort in enumerate(plan.cohorts):
        cumulative_pct += cohort.stage_pct if i == 0 else (cohort.stage_pct - (plan.cohorts[i-1].stage_pct if i > 0 else 0))
        color = STAGE_COLORS.get(cohort.stage_name, WHITE)
        icon  = STAGE_ICONS.get(cohort.stage_name, "•")

        # Stage header
        stage_label = f"{icon}  Stage {i+1}: {cohort.stage_name.upper()}"
        pct_label   = f"{cohort.stage_pct}% of fleet"
        print(f"  {c(stage_label, color, BOLD):<52} {c(pct_label, DIM)}")

        # Progress bar
        filled = cohort.stage_pct
        print(f"     {c(bar(filled), color)}  {cohort.device_count} devices")

        # Device list (always show, truncate if not verbose)
        device_ids = [d.device_id for d in cohort.devices]
        display_ids = device_ids if verbose else device_ids[:5]
        id_str = "  ".join(display_ids)
        if not verbose and len(device_ids) > 5:
            id_str += f"  {c(f'(+{len(device_ids)-5} more)', DIM)}"
        print(f"     {c(id_str, DIM)}")

        # Per-device risk flags (verbose only)
        if verbose:
            for d in cohort.devices:
                if d.risk_flags:
                    flags = ", ".join(d.risk_flags)
                    print(f"       {c(d.device_id, CYAN)}: {c(flags, YELLOW)}")

        # Cohort notes / warnings
        for note in cohort.notes:
            print(f"     {c(note, YELLOW)}")

        # Wait time
        if cohort.wait_hours > 0:
            print(f"     {c(f'↓  wait {cohort.wait_hours}h — monitor error rates before proceeding', DIM)}")

        print()


def _render_timeline(plan: RolloutPlan) -> None:
    print(c("  TIMELINE", BOLD, WHITE))
    print()
    current = plan.current_date
    for i, cohort in enumerate(plan.cohorts):
        color = STAGE_COLORS.get(cohort.stage_name, WHITE)
        icon  = STAGE_ICONS.get(cohort.stage_name, "•")
        print(f"  {c(str(current), DIM)}   {c(icon, color)}  {c(cohort.stage_name, color)}  "
              f"({cohort.device_count} devices)")
        if cohort.wait_hours:
            current += timedelta(hours=cohort.wait_hours)
    print()


def _render_rollback_policy(plan: RolloutPlan) -> None:
    print(c("  ROLLBACK POLICY", BOLD, WHITE))
    print()
    for cohort in plan.cohorts:
        trigger = cohort.rollback_trigger
        color   = STAGE_COLORS.get(cohort.stage_name, WHITE)
        print(f"  {c(cohort.stage_name, color):<20}  "
              f"Rollback if >{trigger} device(s) report errors "
              f"within {cohort.wait_hours}h window")
    print()


def _render_footer(plan: RolloutPlan) -> None:
    width = 62
    print(c("─" * width, DIM))
    if plan.excluded_devices:
        print(c(f"  {len(plan.excluded_devices)} device(s) excluded from this rollout:", DIM))
        for d in plan.excluded_devices:
            flags = "; ".join(d.risk_flags)
            print(f"  {c(d.device_id, DIM)}  {c(flags, RED)}")
        print()


# ---------------------------------------------------------------------------
# JSON output
# ---------------------------------------------------------------------------

def _render_json(plan: RolloutPlan) -> None:
    output = {
        "target_firmware": plan.target_firmware,
        "generated_date": str(plan.current_date),
        "total_devices": plan.total_devices,
        "eligible_devices": plan.eligible_devices,
        "excluded_count": len(plan.excluded_devices),
        "estimated_completion": str(plan.estimated_completion()),
        "warnings": plan.warnings,
        "cohorts": [
            {
                "stage": c.stage_name,
                "pct_of_fleet": c.stage_pct,
                "device_count": c.device_count,
                "wait_hours": c.wait_hours,
                "rollback_trigger_count": c.rollback_trigger,
                "device_ids": [d.device_id for d in c.devices],
                "notes": c.notes,
            }
            for c in plan.cohorts
        ],
        "excluded_devices": [
            {
                "device_id": d.device_id,
                "firmware": d.firmware_version,
                "days_offline": d.days_offline,
                "reason": "; ".join(d.risk_flags),
            }
            for d in plan.excluded_devices
        ],
    }
    print(json.dumps(output, indent=2))
