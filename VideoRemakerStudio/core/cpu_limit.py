# -*- coding: utf-8 -*-
"""
Giới hạn CPU cho toàn bộ tool bằng Job Object của Windows (chặn CỨNG, do Windows đảm bảo).
- Gắn tiến trình tool vào 1 Job có CPU rate control HARD_CAP -> tool + mọi tiến trình con
  (ffmpeg, ffprobe...) tạo ra sau đó CỘNG LẠI không vượt quá X% tổng CPU của máy.
- KILL_ON_JOB_CLOSE: tool bị tắt/đóng đột ngột -> Windows tắt luôn các ffmpeg con (không còn chạy ngầm).
GPU (NVENC) không bị ảnh hưởng.
"""

import ctypes
import os
from ctypes import wintypes

DEFAULT_CPU_LIMIT_PERCENT = 40

_JobObjectExtendedLimitInformation = 9
_JobObjectCpuRateControlInformation = 15
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x1
_JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x4


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
    _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]


_job_handle = None      # giữ handle suốt đời tool (đóng handle = tắt job)
active_limit = None     # % đang áp dụng (None = chưa giới hạn)


def apply_cpu_limit(percent: int = DEFAULT_CPU_LIMIT_PERCENT):
    """Giới hạn tổng CPU của tool + tiến trình con ở mức percent% (1-100). Trả về (thành công, thông báo)."""
    global _job_handle, active_limit
    if os.name != "nt":
        return False, "Chỉ hỗ trợ Windows"
    if _job_handle is not None:
        return True, f"đã giới hạn {active_limit}%"
    try:
        percent = int(max(5, min(100, percent)))
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.GetCurrentProcess.restype = wintypes.HANDLE

        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False, f"CreateJobObject lỗi {ctypes.get_last_error()}"

        ext = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        ext.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, _JobObjectExtendedLimitInformation, ctypes.byref(ext), ctypes.sizeof(ext)):
            return False, f"Đặt KILL_ON_JOB_CLOSE lỗi {ctypes.get_last_error()}"

        cpu = _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
        cpu.ControlFlags = _JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | _JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
        cpu.CpuRate = percent * 100  # đơn vị: 1/100 phần trăm tổng CPU của máy
        if not k32.SetInformationJobObject(job, _JobObjectCpuRateControlInformation, ctypes.byref(cpu), ctypes.sizeof(cpu)):
            return False, f"Đặt giới hạn CPU lỗi {ctypes.get_last_error()}"

        if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
            return False, f"Gắn tiến trình vào Job lỗi {ctypes.get_last_error()}"
        _job_handle, active_limit = job, percent
        return True, f"giới hạn {percent}% CPU"
    except Exception as e:
        return False, str(e)
