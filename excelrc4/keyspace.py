# -*- coding: utf-8 -*-
"""Keyspace driver: split the 2^40 search across one or more GPUs."""

import json
import os
import threading
import time

from .kernel import KERNEL_SOURCE, STRIDE
from .opencl import KernelRunner, list_devices

KEYSPACE = 1 << 40


DEFAULT_WORKGROUP = 32


def choose_workgroup(device, runner=None, override=None):
    """Work-group size: an explicit override, else a conservative default.

    NVIDIA hardware executes in 32-wide warps and the RC4 S-box costs 260 bytes
    of local memory per thread, so 32 is a good default. Use :func:`tune` to
    find the optimum for a specific card (it varies by generation).
    """
    if override:
        return int(override)
    limits = [device.local_mem // STRIDE, device.max_work_group,
              getattr(device, "max_work_item", 256)]
    if runner is not None:
        limits.append(runner.max_kernel_work_group)
    cap = max(1, min(int(x) for x in limits))
    size = DEFAULT_WORKGROUP
    while size > cap and size > 1:
        size //= 2
    return size


class FoundKey(Exception):
    def __init__(self, k5, index, device):
        super().__init__("key found")
        self.k5 = k5
        self.index = index
        self.device = device


class Searcher:
    def __init__(self, filepass, devices=None, start=0, end=KEYSPACE, chunk=1 << 26,
                 checkpoint=None, found_path="found.json", workgroup=None, workgroups=None,
                 quiet=False, build_options=b"-cl-fast-relaxed-math"):
        self.fp = filepass
        self.devices = devices if devices is not None else list_devices()
        if not self.devices:
            raise RuntimeError("no OpenCL GPU found")
        self.start, self.end = int(start), int(end)
        self.chunk = int(chunk)
        self.checkpoint = checkpoint
        self.found_path = found_path
        self.workgroup = workgroup
        self.workgroups = workgroups or {}
        self.quiet = quiet
        self.build_options = build_options
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.found = None
        self.counters = {d.index: 0 for d in self.devices}
        self.t0 = time.time()
        self._runners = []

    # ------------------------------------------------------------------ utils
    def log(self, msg):
        if not self.quiet:
            print(msg, flush=True)

    def _split(self):
        n = len(self.devices)
        span = self.end - self.start
        per = span // n
        ranges = []
        for i in range(n):
            lo = self.start + per * i
            hi = self.end if i == n - 1 else lo + per
            ranges.append((self.devices[i], lo, hi))
        return ranges

    def _load_checkpoint(self, ranges):
        if not self.checkpoint or not os.path.exists(self.checkpoint):
            return ranges
        try:
            with open(self.checkpoint) as fh:
                data = json.load(fh)
            if data.get("start") != self.start or data.get("end") != self.end:
                return ranges
            saved = {r["device"]: r["base"] for r in data.get("ranges", [])}
            out = []
            for dev, lo, hi in ranges:
                base = max(lo, saved.get(dev.index, lo))
                out.append((dev, base, hi))
            self.log("resuming from checkpoint %s" % self.checkpoint)
            return out
        except Exception:
            return ranges

    def _save_checkpoint(self, ranges):
        if not self.checkpoint:
            return
        payload = {"start": self.start, "end": self.end, "ts": time.time(),
                   "ranges": [{"device": dev.index, "base": base} for dev, base, _ in ranges]}
        tmp = self.checkpoint + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(payload, fh)
        os.replace(tmp, self.checkpoint)

    def _save_found(self, k5, index, device):
        payload = {"k5": k5.hex(), "index": index, "device": device,
                   "elapsed": time.time() - self.t0}
        with open(self.found_path, "w") as fh:
            json.dump(payload, fh, indent=2)
        return payload

    # ----------------------------------------------------------------- worker
    def _worker(self, dev, base, limit, ranges):
        runner = KernelRunner(dev, KERNEL_SOURCE, "crack", self.build_options)
        wg = self.workgroups.get(dev.index) or choose_workgroup(dev, runner, self.workgroup)
        self._runners.append(runner)
        self.log("  device %d: workgroup=%d  local=%d bytes" % (dev.index, wg, wg * STRIDE))

        buf_v = runner.buffer(self.fp.encrypted_verifier)
        buf_h = runner.buffer(self.fp.encrypted_verifier_hash)
        buf_found = runner.buffer(b"\x00" * 32, readonly=False)

        chunk = max(wg, (self.chunk // wg) * wg)
        try:
            while base < limit and not self.stop.is_set():
                n = min(chunk, limit - base)
                n = (n // wg) * wg
                if n == 0:
                    break
                runner.set_mem_arg(0, buf_v)
                runner.set_mem_arg(1, buf_h)
                runner.set_scalar_arg(2, base, __import__("ctypes").c_ulonglong)
                runner.set_scalar_arg(3, limit, __import__("ctypes").c_ulonglong)
                runner.set_mem_arg(4, buf_found)
                runner.set_local_arg(5, wg * STRIDE)
                runner.launch(n, wg)
                runner.finish()

                hit = runner.read(buf_found, 32)
                if hit[0] == 1:
                    k5 = bytes(hit[4 + 4 * i] for i in range(5))
                    import struct as _struct
                    exact = _struct.unpack_from("<II", hit, 24)
                    index = exact[0] | (exact[1] << 32)
                    with self.lock:
                        if self.found is None:
                            self.found = (k5, index, dev.index)
                            self._save_found(k5, index, dev.index)
                    self.stop.set()
                    return

                base += n
                with self.lock:
                    self.counters[dev.index] += n
                    ranges[dev.index] = (dev, base, limit)
                if self.checkpoint:
                    with self.lock:
                        self._save_checkpoint(list(ranges))
        except Exception as exc:      # pragma: no cover - driver dependent
            self.log("  device %d stopped: %s" % (dev.index, exc))
            self.stop.set()

    # ------------------------------------------------------------------- main
    def run(self):
        ranges = self._load_checkpoint(self._split())
        self.log("keyspace %d .. %d  (%.2f%% of 2^40)" %
                 (self.start, self.end, 100.0 * (self.end - self.start) / KEYSPACE))
        threads = []
        for i, (dev, base, hi) in enumerate(ranges):
            t = threading.Thread(target=self._worker, args=(dev, base, hi, ranges), daemon=True)
            t.start()
            threads.append(t)

        last = time.time()
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(0.5)
                now = time.time()
                if now - last >= 5.0 and not self.stop.is_set():
                    last = now
                    with self.lock:
                        done = sum(self.counters.values())
                        bases = {d.index: b for d, b, _ in ranges}
                    elapsed = now - self.t0
                    speed = done / elapsed if elapsed else 0
                    remaining = (self.end - self.start) - done
                    eta = remaining / speed if speed else 0
                    pct = 100.0 * (done + (self.start - 0)) / KEYSPACE
                    self.log("  %6.2f%%  %8.1f MH/s  elapsed %dm  eta %dm  %s" % (
                        pct, speed / 1e6, elapsed / 60, eta / 60,
                        " ".join("d%d=%d" % (k, v) for k, v in sorted(bases.items()))))
        except KeyboardInterrupt:
            self.log("\ninterrupted - progress saved to %s" % self.checkpoint)
            self.stop.set()
        for t in threads:
            t.join(timeout=5)

        if self.found:
            k5, index, dev = self.found
            return {"k5": k5.hex(), "index": index, "device": dev,
                    "elapsed": time.time() - self.t0}
        return None


def tune(device, candidates=(16, 32, 64, 128, 256), seconds=2.0):
    """Benchmark several work-group sizes and return (best_wg, best_speed)."""
    best_wg, best_speed = None, 0.0
    for wg in candidates:
        if wg * STRIDE > device.local_mem or wg > device.max_work_group:
            continue
        try:
            speed, used = benchmark(device, seconds_per_device=seconds, workgroup=wg)
        except Exception:
            continue
        if speed > best_speed:
            best_wg, best_speed = used, speed
    return best_wg or DEFAULT_WORKGROUP, best_speed


def benchmark(device, seconds_per_device=3.0, workgroup=None):
    """Measure candidates/second on one device over a fixed slice."""
    from .opencl import KernelRunner
    runner = KernelRunner(device, KERNEL_SOURCE, "crack")
    wg = choose_workgroup(device, runner, workgroup)
    buf_v = runner.buffer(b"\x00" * 16)
    buf_h = runner.buffer(b"\x01" * 16)
    buf_found = runner.buffer(b"\x00" * 32, readonly=False)
    total, chunk = 0, max(wg, 1 << 20)
    t0 = time.time()
    base = 0
    import ctypes
    while time.time() - t0 < seconds_per_device:
        runner.set_mem_arg(0, buf_v)
        runner.set_mem_arg(1, buf_h)
        runner.set_scalar_arg(2, base, ctypes.c_ulonglong)
        runner.set_scalar_arg(3, KEYSPACE, ctypes.c_ulonglong)
        runner.set_mem_arg(4, buf_found)
        runner.set_local_arg(5, wg * STRIDE)
        runner.launch(chunk, wg)
        runner.finish()
        base += chunk
        total += chunk
    elapsed = time.time() - t0
    return total / elapsed, wg
