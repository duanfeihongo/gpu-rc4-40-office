# -*- coding: utf-8 -*-
"""Thin ctypes binding to the system OpenCL runtime (no dependencies).

Only the handful of entry points needed to run one kernel are wrapped.
Works with the OpenCL runtime shipped by the NVIDIA driver on Windows,
Linux and macOS.
"""

import ctypes
import ctypes.util
import os
import platform
import sys

from ctypes import (POINTER, byref, c_char_p, c_int, c_size_t, c_uint,
                    c_ulonglong, c_void_p)

# ---------------------------------------------------------------- constants
CL_DEVICE_TYPE_GPU = 1 << 2
CL_MEM_READ_ONLY = 1 << 0
CL_MEM_READ_WRITE = 1 << 1
CL_MEM_COPY_HOST_PTR = 1 << 2

CL_DEVICE_NAME = 0x102B
CL_DEVICE_VENDOR = 0x102C
CL_DEVICE_VERSION = 0x102F
CL_DRIVER_VERSION = 0x102D
CL_DEVICE_MAX_COMPUTE_UNITS = 0x1002
CL_DEVICE_MAX_WORK_GROUP_SIZE = 0x1004
CL_DEVICE_MAX_WORK_ITEM_SIZES = 0x1005
CL_DEVICE_LOCAL_MEM_SIZE = 0x1015
CL_DEVICE_GLOBAL_MEM_SIZE = 0x101F
CL_KERNEL_WORK_GROUP_SIZE = 0x11B0
CL_PROGRAM_BUILD_LOG = 0x1183


class OpenCLError(RuntimeError):
    pass


def _load_library():
    system = platform.system()
    candidates = []
    if system == "Windows":
        candidates = ["OpenCL.dll", "opencl.dll"]
    elif system == "Darwin":
        candidates = ["/System/Library/Frameworks/OpenCL.framework/OpenCL"]
    else:
        candidates = ["libOpenCL.so.1", "libOpenCL.so"]
        found = ctypes.util.find_library("OpenCL")
        if found:
            candidates.insert(0, found)
    last = None
    for name in candidates:
        try:
            return ctypes.WinDLL(name) if system == "Windows" else ctypes.CDLL(name)
        except OSError as exc:      # pragma: no cover - depends on host
            last = exc
    raise OpenCLError(
        "OpenCL runtime not found (%s). Install the GPU vendor driver; "
        "on Linux you may also need the ICD loader (ocl-icd)." % last)


_SIGNATURES = {
    "clGetPlatformIDs": ([c_uint, POINTER(c_void_p), POINTER(c_uint)], c_int),
    "clGetDeviceIDs": ([c_void_p, c_ulonglong, c_uint, POINTER(c_void_p), POINTER(c_uint)], c_int),
    "clGetDeviceInfo": ([c_void_p, c_uint, c_size_t, c_void_p, POINTER(c_size_t)], c_int),
    "clCreateContext": ([c_void_p, c_uint, POINTER(c_void_p), c_void_p, c_void_p, POINTER(c_int)], c_void_p),
    "clCreateCommandQueue": ([c_void_p, c_void_p, c_ulonglong, POINTER(c_int)], c_void_p),
    "clCreateProgramWithSource": ([c_void_p, c_uint, POINTER(c_char_p), POINTER(c_size_t),
                                   POINTER(c_int)], c_void_p),
    "clBuildProgram": ([c_void_p, c_uint, POINTER(c_void_p), c_char_p, c_void_p, c_void_p], c_int),
    "clGetProgramBuildInfo": ([c_void_p, c_void_p, c_uint, c_size_t, c_void_p, POINTER(c_size_t)], c_int),
    "clCreateKernel": ([c_void_p, c_char_p, POINTER(c_int)], c_void_p),
    "clGetKernelWorkGroupInfo": ([c_void_p, c_void_p, c_uint, c_size_t, c_void_p,
                                  POINTER(c_size_t)], c_int),
    "clCreateBuffer": ([c_void_p, c_ulonglong, c_size_t, c_void_p, POINTER(c_int)], c_void_p),
    "clSetKernelArg": ([c_void_p, c_uint, c_size_t, c_void_p], c_int),
    "clEnqueueNDRangeKernel": ([c_void_p, c_void_p, c_uint, POINTER(c_size_t), POINTER(c_size_t),
                                POINTER(c_size_t), c_uint, c_void_p, c_void_p], c_int),
    "clEnqueueWriteBuffer": ([c_void_p, c_void_p, c_uint, c_size_t, c_size_t, c_void_p, c_uint,
                              c_void_p, c_void_p], c_int),
    "clEnqueueReadBuffer": ([c_void_p, c_void_p, c_uint, c_size_t, c_size_t, c_void_p, c_uint,
                             c_void_p, c_void_p], c_int),
    "clFinish": ([c_void_p], c_int),
}

_LIB = None
_BOUND = {}


def _lib():
    """Load the OpenCL runtime on first use, so `--help` works without a driver."""
    global _LIB
    if _LIB is None:
        _LIB = _load_library()
    return _LIB


def _f(name):
    fn = _BOUND.get(name)
    if fn is None:
        fn = getattr(_lib(), name)
        argtypes, restype = _SIGNATURES[name]
        fn.argtypes = argtypes
        fn.restype = restype
        _BOUND[name] = fn
    return fn


def clGetPlatformIDs(*a):
    return _f("clGetPlatformIDs")(*a)


def clGetDeviceIDs(*a):
    return _f("clGetDeviceIDs")(*a)


def clGetDeviceInfo(*a):
    return _f("clGetDeviceInfo")(*a)


def clCreateContext(*a):
    return _f("clCreateContext")(*a)


def clCreateCommandQueue(*a):
    return _f("clCreateCommandQueue")(*a)


def clCreateProgramWithSource(*a):
    return _f("clCreateProgramWithSource")(*a)


def clBuildProgram(*a):
    return _f("clBuildProgram")(*a)


def clGetProgramBuildInfo(*a):
    return _f("clGetProgramBuildInfo")(*a)


def clCreateKernel(*a):
    return _f("clCreateKernel")(*a)


def clGetKernelWorkGroupInfo(*a):
    return _f("clGetKernelWorkGroupInfo")(*a)


def clCreateBuffer(*a):
    return _f("clCreateBuffer")(*a)


def clSetKernelArg(*a):
    return _f("clSetKernelArg")(*a)


def clEnqueueNDRangeKernel(*a):
    return _f("clEnqueueNDRangeKernel")(*a)


def clEnqueueWriteBuffer(*a):
    return _f("clEnqueueWriteBuffer")(*a)


def clEnqueueReadBuffer(*a):
    return _f("clEnqueueReadBuffer")(*a)


def clFinish(*a):
    return _f("clFinish")(*a)


def _check(err, what):
    if err != 0:
        raise OpenCLError("%s failed (CL error %d)" % (what, err))


def _info(device, param, ctype):
    size = c_size_t(0)
    _check(clGetDeviceInfo(device, param, 0, None, byref(size)), "clGetDeviceInfo(size)")
    buf = ctypes.create_string_buffer(size.value)
    _check(clGetDeviceInfo(device, param, size, buf, None), "clGetDeviceInfo")
    return ctype.from_buffer_copy(buf.raw)


def _info_str(device, param):
    size = c_size_t(0)
    _check(clGetDeviceInfo(device, param, 0, None, byref(size)), "clGetDeviceInfo(size)")
    buf = ctypes.create_string_buffer(size.value)
    _check(clGetDeviceInfo(device, param, size, buf, None), "clGetDeviceInfo")
    return buf.value.decode("utf-8", "replace").strip("\x00")


class DeviceInfo:
    """A GPU reported by the platform layer."""

    def __init__(self, platform_index, index, handle):
        self.platform_index = platform_index
        self.index = index
        self.handle = handle
        self.name = _info_str(handle, CL_DEVICE_NAME)
        self.vendor = _info_str(handle, CL_DEVICE_VENDOR)
        self.version = _info_str(handle, CL_DEVICE_VERSION)
        self.compute_units = _info(handle, CL_DEVICE_MAX_COMPUTE_UNITS, c_uint).value
        self.max_work_group = _info(handle, CL_DEVICE_MAX_WORK_GROUP_SIZE, c_size_t).value
        self.local_mem = _info(handle, CL_DEVICE_LOCAL_MEM_SIZE, c_ulonglong).value
        self.global_mem = _info(handle, CL_DEVICE_GLOBAL_MEM_SIZE, c_ulonglong).value
        raw = ctypes.create_string_buffer(3 * 8)
        size = c_size_t(0)
        _check(clGetDeviceInfo(handle, CL_DEVICE_MAX_WORK_ITEM_SIZES, 24, raw, byref(size)),
               "clGetDeviceInfo(work item sizes)")
        self.max_work_item = ctypes.cast(raw, POINTER(c_size_t))[0]

    def __str__(self):
        return ("[%d] %s (%s, %d CU, %d KB local, %.1f GB)"
                % (self.index, self.name, self.vendor, self.compute_units,
                   self.local_mem // 1024, self.global_mem / (1024 ** 3)))


def list_devices():
    """Return every GPU visible to the OpenCL platform layer."""
    num_platforms = c_uint(0)
    if clGetPlatformIDs(0, None, byref(num_platforms)) != 0 or num_platforms.value == 0:
        raise OpenCLError("no OpenCL platform found")
    platforms = (c_void_p * num_platforms.value)()
    _check(clGetPlatformIDs(num_platforms, platforms, None), "clGetPlatformIDs")

    devices, index = [], 0
    for p in range(num_platforms.value):
        count = c_uint(0)
        if clGetDeviceIDs(platforms[p], CL_DEVICE_TYPE_GPU, 0, None, byref(count)) != 0:
            continue
        if count.value == 0:
            continue
        handles = (c_void_p * count.value)()
        _check(clGetDeviceIDs(platforms[p], CL_DEVICE_TYPE_GPU, count, handles, None),
               "clGetDeviceIDs")
        for h in handles:
            devices.append(DeviceInfo(p, index, h))
            index += 1
    return devices


class KernelRunner:
    """One context/queue/kernel bound to a single device."""

    def __init__(self, device_info, source, kernel_name, build_options=b"-cl-fast-relaxed-math"):
        self.info = device_info
        self.device = device_info.handle
        err = c_int(0)
        self.context = clCreateContext(None, 1, byref(c_void_p(self.device)), None, None, byref(err))
        _check(err.value, "clCreateContext")
        self.queue = clCreateCommandQueue(self.context, self.device, 0, byref(err))
        _check(err.value, "clCreateCommandQueue")

        src = source.encode()
        src_ptr = c_char_p(src)
        self.program = clCreateProgramWithSource(self.context, 1, byref(src_ptr), None, byref(err))
        _check(err.value, "clCreateProgramWithSource")

        rc = clBuildProgram(self.program, 1, byref(c_void_p(self.device)), build_options, None, None)
        if rc != 0:
            size = c_size_t(0)
            clGetProgramBuildInfo(self.program, self.device, CL_PROGRAM_BUILD_LOG, 0, None, byref(size))
            buf = ctypes.create_string_buffer(size.value + 1)
            clGetProgramBuildInfo(self.program, self.device, CL_PROGRAM_BUILD_LOG, size, buf, None)
            raise OpenCLError("kernel build failed:\n" + buf.value.decode("utf-8", "replace"))

        self.kernel = clCreateKernel(self.program, kernel_name.encode(), byref(err))
        _check(err.value, "clCreateKernel")

        wg = c_size_t(0)
        _check(clGetKernelWorkGroupInfo(self.kernel, self.device, CL_KERNEL_WORK_GROUP_SIZE,
                                        ctypes.sizeof(c_size_t), byref(wg), None),
               "clGetKernelWorkGroupInfo")
        self.max_kernel_work_group = wg.value

    # ------------------------------------------------------------- buffers
    def buffer(self, data=b"", size=None, readonly=True):
        err = c_int(0)
        n = len(data) if size is None else size
        flags = CL_MEM_READ_ONLY if readonly else CL_MEM_READ_WRITE
        buf = clCreateBuffer(self.context, flags, n, None, byref(err))
        _check(err.value, "clCreateBuffer")
        if data:
            self.write(buf, data)
        return buf

    def write(self, buf, data):
        payload = ctypes.create_string_buffer(bytes(data), len(data))
        _check(clEnqueueWriteBuffer(self.queue, buf, 1, 0, len(data),
                                    ctypes.cast(payload, c_void_p), 0, None, None),
               "clEnqueueWriteBuffer")

    def read(self, buf, size):
        out = ctypes.create_string_buffer(size)
        _check(clEnqueueReadBuffer(self.queue, buf, 1, 0, size, out, 0, None, None),
               "clEnqueueReadBuffer")
        return out.raw

    # -------------------------------------------------------------- launch
    def set_mem_arg(self, index, buf):
        _check(clSetKernelArg(self.kernel, index, ctypes.sizeof(c_void_p), byref(c_void_p(buf))),
               "clSetKernelArg")

    def set_scalar_arg(self, index, value, ctype):
        v = ctype(value)
        _check(clSetKernelArg(self.kernel, index, ctypes.sizeof(ctype), byref(v)),
               "clSetKernelArg")

    def set_local_arg(self, index, nbytes):
        _check(clSetKernelArg(self.kernel, index, c_size_t(nbytes), None), "clSetKernelArg(local)")

    def launch(self, global_size, local_size):
        g = c_size_t(global_size)
        l = c_size_t(local_size)
        _check(clEnqueueNDRangeKernel(self.queue, self.kernel, 1, None, byref(g), byref(l),
                                      0, None, None), "clEnqueueNDRangeKernel")

    def finish(self):
        _check(clFinish(self.queue), "clFinish")
