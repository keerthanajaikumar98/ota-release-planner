#!/usr/bin/env python3
"""
ota-planner — CLI tool for generating staged OTA firmware rollout plans.

Usage:
    python plan.py --devices data/devices.csv --target 2.2.0
    python plan.py --devices data/devices.csv --target 2.2.0 --verbose
    python plan.py --devices data/devices.csv --target 2.2.0 --json
"""

import argparse
import sys
from pathlib import Path

from ota_planner import load_devices, build_rollout_plan, render_plan


def parse_args():
    parser = argparse.ArgumentParser(
        prog="ota-planner",
        description="Generate a staged OTA firmware rollout plan from a device inventory CSV.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  python plan.py --devices data/devices.csv --target 2.2.0
  python plan.py --devices data/devices.csv --target 2.2.0 --verbose
  python plan.py --devices data/devices.csv --target 2.2.0 --json > plan.json
  python plan.py --devices data/devices.csv --target 2.2.0 --json | jq '.cohorts[0]'
        """,
    )
    parser.add_argument(
        "--devices", "-d",
        required=True,
        metavar="FILE",
        help="Path to device inventory CSV (see data/devices.csv for format)",
    )
    parser.add_argument(
        "--target", "-t",
        required=True,
        metavar="VERSION",
        help="Target firmware version to roll out (e.g. 2.2.0)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Show per-device risk flags and full device lists",
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        dest="output_json",
        help="Output plan as JSON (pipe-friendly, suppresses color output)",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    csv_path = Path(args.devices)
    if not csv_path.exists():
        print(f"Error: device file not found: {csv_path}", file=sys.stderr)
        sys.exit(1)

    try:
        devices = load_devices(csv_path)
    except Exception as e:
        print(f"Error reading device file: {e}", file=sys.stderr)
        sys.exit(1)

    if not devices:
        print("Error: no devices found in CSV.", file=sys.stderr)
        sys.exit(1)

    plan = build_rollout_plan(devices, target_firmware=args.target)
    render_plan(plan, verbose=args.verbose, output_json=args.output_json)


if __name__ == "__main__":
    main()
