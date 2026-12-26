#!/usr/bin/env python3
"""
AirSensePro Pi Agent — MQ Sensor Clean-Air Calibration.

Run this script AFTER the 24-48 hour burn-in period for all MQ sensors.
Place the sensor station in clean outdoor air (or a well-ventilated room
away from cooking, solvents, exhaust, etc.) and let this script sample
for several minutes to compute each sensor's R0 (clean-air baseline
resistance).

Usage:
    python calibrate.py [--minutes 5] [--samples-per-second 2]

The result is written to calibration.json in the pi-agent directory.
"""
import argparse
import json
import time
import sys
import statistics
from pathlib import Path

# Allow running as a script from the pi-agent directory
sys.path.insert(0, str(Path(__file__).parent))


def main():
    parser = argparse.ArgumentParser(description="Calibrate MQ sensors in clean air")
    parser.add_argument("--minutes", type=int, default=5,
                        help="Duration to sample in minutes (default: 5)")
    parser.add_argument("--samples-per-second", type=float, default=2,
                        help="Readings per second (default: 2)")
    args = parser.parse_args()

    total_samples = int(args.minutes * 60 * args.samples_per_second)
    interval = 1.0 / args.samples_per_second

    print("=" * 60)
    print("  AirSensePro MQ Sensor Calibration")
    print("=" * 60)
    print()
    print("  PREREQUISITES:")
    print("  1. All MQ sensors must have completed 24-48 hours of")
    print("     continuous burn-in (heaters powered on).")
    print("  2. The sensor station must be in CLEAN AIR — outdoors")
    print("     or in a well-ventilated room, away from cooking,")
    print("     chemicals, exhaust, smoke, etc.")
    print()
    print(f"  Sampling for {args.minutes} minutes ({total_samples} readings)...")
    print()

    from config import VOLTAGE_DIVIDER_RATIO, MQ_RL
    from mq import voltage_to_rs, MQ135_CLEAN_AIR_RATIO, MQ7_CLEAN_AIR_RATIO, MQ2_CLEAN_AIR_RATIO

    try:
        from sensors import read_ads1115_voltages
    except Exception as e:
        print(f"  ERROR: Cannot import sensor drivers: {e}")
        print("  Make sure you're running on the Raspberry Pi with all")
        print("  CircuitPython libraries installed.")
        sys.exit(1)

    mq135_rs_list = []
    mq7_rs_list = []
    mq2_rs_list = []

    for i in range(total_samples):
        adc = read_ads1115_voltages()

        # Correct for voltage divider
        ratio = VOLTAGE_DIVIDER_RATIO
        for ch, rs_list in [(0, mq135_rs_list), (1, mq7_rs_list), (2, mq2_rs_list)]:
            raw_v = adc.get(f"a{ch}_voltage")
            if raw_v is not None and ratio > 0:
                corrected_v = raw_v / ratio
                rs = voltage_to_rs(corrected_v, MQ_RL)
                if rs is not None:
                    rs_list.append(rs)

        progress = int((i + 1) / total_samples * 40)
        sys.stdout.write(f"\r  [{'█' * progress}{'░' * (40 - progress)}] {i + 1}/{total_samples}")
        sys.stdout.flush()
        time.sleep(interval)

    print("\n")

    # Compute R0 = Rs_clean / clean_air_ratio
    results = {}
    for name, rs_list, clean_ratio in [
        ("mq135", mq135_rs_list, MQ135_CLEAN_AIR_RATIO),
        ("mq7", mq7_rs_list, MQ7_CLEAN_AIR_RATIO),
        ("mq2", mq2_rs_list, MQ2_CLEAN_AIR_RATIO),
    ]:
        if len(rs_list) < 10:
            print(f"  WARNING: {name.upper()} — only {len(rs_list)} valid readings. Check wiring.")
            results[f"{name}_r0"] = None
        else:
            rs_median = statistics.median(rs_list)
            r0 = round(rs_median / clean_ratio, 4)
            results[f"{name}_r0"] = r0
            print(f"  {name.upper()}: median Rs = {rs_median:.2f} kΩ, "
                  f"clean-air ratio = {clean_ratio}, R0 = {r0:.4f} kΩ "
                  f"({len(rs_list)} valid samples)")

    # Save
    cal_path = Path(__file__).parent / "calibration.json"
    results["calibrated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    results["samples"] = total_samples
    results["duration_minutes"] = args.minutes

    with open(cal_path, "w") as f:
        json.dump(results, f, indent=2)

    print()
    print(f"  Calibration saved to {cal_path}")
    print()
    print("  Update .env with these values, or leave calibration.json in place —")
    print("  the agent reads it automatically on startup.")
    print()


if __name__ == "__main__":
    main()
