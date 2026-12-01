#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Benchmark every OpenCL GPU against the crack kernel.

    python bench.py               # human readable table
    python bench.py --md          # markdown table (paste into README/issues)
    python bench.py --json        # machine readable
    python bench.py --tune        # also try several work-group sizes
"""

import argparse
import json
import sys

from excelrc4.keyspace import KEYSPACE, benchmark, tune
from excelrc4.opencl import OpenCLError, list_devices


def human(seconds):
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%dh%02dm" % (h, m)
    if m:
        return "%dm%02ds" % (m, s)
    return "%ds" % s


def main(argv=None):
    ap = argparse.ArgumentParser(description="Benchmark OpenCL GPUs on the RC4-40 kernel.")
    ap.add_argument("--md", action="store_true", help="print a Markdown table")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--seconds", type=float, default=3.0, help="seconds per device (default 3)")
    ap.add_argument("--tune", action="store_true", help="also probe several work-group sizes")
    args = ap.parse_args(argv)

    try:
        devices = list_devices()
    except OpenCLError as exc:
        print("OpenCL error: %s" % exc, file=sys.stderr)
        return 2
    if not devices:
        print("No OpenCL GPU found. Install the vendor driver.", file=sys.stderr)
        return 2

    rows = []
    for dev in devices:
        speed, wg = benchmark(dev, seconds_per_device=args.seconds)
        if args.tune:
            best_wg, best_speed = tune(dev, seconds=max(1.0, args.seconds / 1.5))
            if best_speed > speed:
                speed, wg = best_speed, best_wg
        rows.append({
            "name": dev.name,
            "vendor": dev.vendor,
            "compute_units": dev.compute_units,
            "local_mem_kb": dev.local_mem // 1024,
            "workgroup": wg,
            "mh_per_s": round(speed / 1e6, 1),
            "full_seconds": round(KEYSPACE / speed),
            "average_seconds": round(KEYSPACE / speed / 2),
        })

    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0

    if args.md:
        print("| GPU | CU | Work-group | Speed | Full 2^40 | Average |")
        print("|---|---|---|---|---|---|")
        for r in rows:
            print("| %s | %d | %d | %.1f MH/s | %s | %s |" % (
                r["name"], r["compute_units"], r["workgroup"], r["mh_per_s"],
                human(r["full_seconds"]), human(r["average_seconds"])))
        return 0

    width = max(len(r["name"]) for r in rows) + 2
    print("%-*s %4s %4s %12s %12s %12s" %
          (width, "GPU", "CU", "WG", "Speed", "Full 2^40", "Average"))
    print("-" * (width + 44))
    for r in rows:
        print("%-*s %4d %4d %9.1f MH/s %12s %12s" % (
            width, r["name"], r["compute_units"], r["workgroup"], r["mh_per_s"],
            human(r["full_seconds"]), human(r["average_seconds"])))
    print()
    print("Average = expected time (keys are uniformly distributed, so half the space).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
