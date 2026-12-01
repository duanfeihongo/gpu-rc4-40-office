#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Recover the 40-bit RC4 key of an Excel 97-2003 workbook.

    python crack.py secret.xls
    python crack.py secret.xls --list-devices
    python crack.py secret.xls --bench
    python crack.py secret.xls --devices 0,1 --chunk 134217728

The key space is exactly 2^40 (~1.1e12) candidates, so the run is bounded:
a GTX 1050 Ti finishes in about 3.5 hours, an RTX 4060 in well under an hour.
"""

import argparse
import os
import sys
import time

from excelrc4.biff import find_filepass, workbook_stream
from excelrc4.decrypt import make_hash_from_file
from excelrc4.keyspace import KEYSPACE, Searcher, benchmark
from excelrc4.opencl import OpenCLError, list_devices


def human(seconds):
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%dh%02dm" % (h, m)
    if m:
        return "%dm%02ds" % (m, s)
    return "%ds" % s


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Recover the 40-bit RC4 key of an Excel 97-2003 (.xls) workbook.")
    ap.add_argument("file", help="encrypted .xls file")
    ap.add_argument("--list-devices", action="store_true", help="show OpenCL GPUs and exit")
    ap.add_argument("--bench", action="store_true", help="benchmark each GPU and exit")
    ap.add_argument("--devices", default="", help="comma separated device indices (default: all)")
    ap.add_argument("--start", type=lambda s: int(s, 0), default=0, help="first key index (default 0)")
    ap.add_argument("--end", type=lambda s: int(s, 0), default=KEYSPACE,
                    help="one past the last key index (default 2^40)")
    ap.add_argument("--chunk", type=lambda s: int(s, 0), default=1 << 26,
                    help="candidates per kernel launch (default 2^26)")
    ap.add_argument("--workgroup", type=int, default=None, help="override OpenCL work-group size")
    ap.add_argument("--checkpoint", default=None, help="checkpoint file (default <file>.ckpt.json)")
    ap.add_argument("--found", default=None, help="where to write the key (default <file>.key.json)")
    ap.add_argument("--tune", action="store_true",
                    help="benchmark several work-group sizes first and pick the fastest")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    try:
        stream = workbook_stream(args.file)
    except FileNotFoundError:
        ap.error("file not found: %s" % args.file)

    info = find_filepass(stream)
    if info is None:
        print("This workbook is not encrypted - nothing to do.")
        return 0
    if not info.is_rc4_40:
        print("Unsupported encryption: version %s (this tool handles RC4 40-bit, i.e. 1.1)."
              % (info.version,))
        return 2

    print("File      : %s" % os.path.basename(args.file))
    print("Encryption: RC4 40-bit (v%d.%d)" % info.version)
    print("Salt      : %s" % info.salt.hex())
    print("hashcat   : %s" % make_hash_from_file(args.file))
    print()

    try:
        devices = list_devices()
    except OpenCLError as exc:
        print("OpenCL error: %s" % exc)
        return 2
    if not devices:
        print("No OpenCL GPU found. Install the vendor driver (NVIDIA/AMD/Intel).")
        return 2

    if args.devices:
        wanted = [int(x) for x in args.devices.split(",") if x.strip()]
        devices = [d for d in devices if d.index in wanted]
        if not devices:
            print("No matching device index.")
            return 2

    for dev in list_devices():
        print("  %s" % dev)
    print()

    if args.list_devices:
        return 0

    if args.bench:
        for dev in devices:
            speed, wg = benchmark(dev, workgroup=args.workgroup)
            print("  device %d: %.1f MH/s (workgroup %d) -> full 2^40 in %s"
                  % (dev.index, speed / 1e6, wg, human(KEYSPACE / speed)))
        return 0

    workgroups = {}
    if args.tune:
        from excelrc4.keyspace import tune
        for dev in devices:
            wg, speed = tune(dev)
            workgroups[dev.index] = wg
            print("  device %d: tuned work-group %d (%.1f MH/s -> 2^40 in %s)"
                  % (dev.index, wg, speed / 1e6, human(KEYSPACE / speed)))
        print()

    checkpoint = args.checkpoint or (args.file + ".ckpt.json")
    found_path = args.found or (args.file + ".key.json")

    searcher = Searcher(info, devices=devices, start=args.start, end=args.end,
                        chunk=args.chunk, checkpoint=checkpoint, found_path=found_path,
                        workgroup=args.workgroup, workgroups=workgroups, quiet=False)
    t0 = time.time()
    result = searcher.run()
    elapsed = time.time() - t0

    if result:
        print()
        print("FOUND  k5 = %s" % result["k5"])
        print("       index = %d (%.2f%% of the key space)"
              % (result["index"], 100.0 * result["index"] / KEYSPACE))
        print("       time  = %s on device %d" % (human(elapsed), result["device"]))
        print()
        print("Next: python unlock.py \"%s\" --key %s -o \"%s\""
              % (args.file, result["k5"], os.path.splitext(args.file)[0] + "_unlocked.xls"))
        print("(the password itself is not recoverable - only this key)")
        return 0

    print()
    print("Key space exhausted - no key found. The file may use a different scheme")
    print("(e.g. RC4 CryptoAPI / AES, which are used by .xls saved by newer Office).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
