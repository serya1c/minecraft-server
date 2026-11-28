"""Ресурсы контейнера: CPU, память, диск."""
import os
import shutil
import time


def _read(path, default=0):
    try:
        return int(open(path).read().strip())
    except Exception:
        return default


def cpu_percent(interval=0.2):
    def snap():
        with open("/proc/stat") as fh:
            parts = fh.readline().split()[1:]
        vals = [int(x) for x in parts]
        idle = vals[3] + vals[4]
        return sum(vals), idle
    t1, i1 = snap()
    time.sleep(interval)
    t2, i2 = snap()
    dt, di = t2 - t1, i2 - i1
    if dt <= 0:
        return 0.0
    return round(100.0 * (dt - di) / dt, 1)


def memory():
    total = _read("/proc/meminfo")
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1)
        info[k] = int(v.strip().split()[0]) * 1024
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    return {"total": total, "used": total - avail, "percent": round(100.0 * (total - avail) / total, 1) if total else 0}


def disk(path="/data"):
    try:
        u = shutil.disk_usage(path)
        return {"total": u.total, "used": u.used, "free": u.free, "percent": round(100.0 * u.used / u.total, 1)}
    except OSError:
        return {"total": 0, "used": 0, "free": 0, "percent": 0}


def snapshot(path="/data"):
    return {"cpu": cpu_percent(), "memory": memory(), "disk": disk(path)}


def load_average():
    try:
        return [round(x, 2) for x in os.getloadavg()]
    except OSError:
        return [0, 0, 0]
