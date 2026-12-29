import json
import os
import re
import shutil
import subprocess
import sys
import time

if sys.platform.startswith("android"):
    sys.platform = "linux"
if "bsd" in sys.platform:
    sys.platform = "linux"

if sys.platform != "linux":
    import psutil


def get_ram_stats():
    """Get private, resident and peak RAM usage in MB"""
    if sys.platform == "linux":
        stats = {}
        for path in ("/proc/self/status", "/proc/self/smaps_rollup"):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.startswith(("VmRSS:", "VmHWM:", "Private_Dirty:")):
                        key, value = line.split()[:2]
                        stats[key.rstrip(":")] = int(value) / 1024
        private_mb = stats.get("Private_Dirty", 0)
        return private_mb, stats.get("VmRSS", 0), stats.get("VmHWM", 0)
    process = psutil.Process()
    info = process.memory_full_info()
    peak = info.peak_wset if sys.platform == "win32" else 0
    private = getattr(info, "uss", 0)
    return private / 1048576, info.rss / 1048576, peak / 1048576


class CPUUsage:
    """CPU usage measurement class."""

    def __init__(self):
        self.last_cpu = time.process_time()
        self.last_wall = time.perf_counter()
        self.cpu_count = os.cpu_count() or 1

    def get(self):
        """Get average CPU usage normalized across all CPU cores."""
        now_cpu = time.process_time()
        now_wall = time.perf_counter()
        elapsed_cpu = now_cpu - self.last_cpu
        elapsed_wall = now_wall - self.last_wall
        self.last_cpu = now_cpu
        self.last_wall = now_wall
        if elapsed_wall <= 0:
            return 0.0
        return (elapsed_cpu / elapsed_wall) * 100 / self.cpu_count



def get_system_stats(ping_address="1.1.1.1", ping_count=3):
    """Get system stats: RAM, CPU, 1.1.1.1 ping time"""
    if sys.platform != "linux":
        return None, None, None, None

    # ram
    with open("/proc/meminfo") as f:
        meminfo = f.read()
    def parse_kb(key):
        match = re.search(rf"^{key}:\s+(\d+)\s+kB", meminfo, re.MULTILINE)
        return int(match.group(1)) if match else 0
    ram_available = round(parse_kb("MemAvailable") / 1024, 2)
    ram_total = round(parse_kb("MemTotal") / 1024, 2)
    ram_used = round(ram_total - ram_available, 2)

    # cpu usage
    try:
        def read_cpu_times():
            with open("/proc/stat") as f:
                line = f.readline()
            fields = line.split()
            total = sum(int(x) for x in fields[1:])
            idle = int(fields[4])
            return total, idle
        total1, idle1 = read_cpu_times()
        time.sleep(0.5)
        total2, idle2 = read_cpu_times()
        delta_total = total2 - total1
        delta_idle = idle2 - idle1
        cpu_used = round((1 - delta_idle / delta_total) * 100, 2) if delta_total else 0.0
    except PermissionError:
        cpu_used = None

    # ping
    try:
        result = subprocess.run(
            ["ping", "-c", str(ping_count), "-W", "2", ping_address],
            capture_output=True, text=True, timeout=ping_count*3, check=True,
        ) # rtt min/avg/max/mdev
        match = re.search(r"rtt .* = [\d.]+/([\d.]+)/", result.stdout)   # match avg
        ping = float(match.group(1)) if match else None
    except Exception:
        ping = None

    # uptime
    result = subprocess.run(["uptime", "-p"], capture_output=True, text=True, shell=False, check=True)
    uptime = result.stdout.strip()[3:]

    return ram_used, ram_total, cpu_used, ping, uptime


def get_termux_battery():
    """Get termux battery percentage """
    if not shutil.which("termux-battery-status"):
        return None, None, None, None, None
    try:
        result = subprocess.run(["termux-battery-status"], capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        return data["status"].capitalize(), data.get("percentage", 0), round(data.get("voltage", 0) / 1000, 2), int(data.get("current", 0) / 1000), data.get("temperature", 0)
    except Exception:
        return None, None, None, None, None
