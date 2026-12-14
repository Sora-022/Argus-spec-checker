"""macOS scanner (EXPERIMENTAL, not yet tested on a real Mac): uses system_profiler, ioreg and sw_vers."""
import json
import plistlib
import re
import subprocess
from typing import List, Optional

from argus.scanners.found import emit_found
from argus.models import Battery, Disk, ProgressCallback, ScanError, SpecReport, ignore_progress

BYTES_PER_GB_DECIMAL = 1000 ** 3
COMMAND_TIMEOUT_SECONDS = 60
PERCENT_CEILING = 100  # a "capacity" at or below this is a percentage, not real mAh
PROFILER_TYPES = ["SPHardwareDataType", "SPStorageDataType", "SPDisplaysDataType"]


# this function runs one command and returns its output text, or raises ScanError with the reason
def _run(command: List[str]) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS, check=True).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise ScanError(f"Command failed: {' '.join(command)} ({error})") from error


# this function reads a size like "16 GB" and returns the number of gigabytes
def _gb_from_text(text: str) -> float:
    match = re.match(r"\s*(\d+(?:\.\d+)?)\s*(GB|TB)", text or "", re.IGNORECASE)
    if not match:
        return 0.0
    return float(match.group(1)) * (1000 if match.group(2).upper() == "TB" else 1)


# this function reads the core count, which is "proc 8:6:2" on Apple Silicon and a plain number on Intel
def _cores_from(value) -> int:
    if isinstance(value, int):
        return value
    match = re.match(r"proc\s+(\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


# this function reads battery capacity and cycles from the AppleSmartBattery ioreg plist
def _parse_battery(entries: Optional[list]) -> Optional[Battery]:
    if not entries:
        return None
    entry = entries[0]
    raw_max = entry.get("AppleRawMaxCapacity", entry.get("MaxCapacity"))
    if raw_max is not None and raw_max <= PERCENT_CEILING:
        raw_max = None
    return Battery(design_capacity=entry.get("DesignCapacity"), full_capacity=raw_max, cycle_count=entry.get("CycleCount"))


# this function turns the collected macOS command outputs into a SpecReport (pure, so it can be tested)
def parse_macos(raw: dict) -> SpecReport:
    hardware = (raw.get("profiler", {}).get("SPHardwareDataType") or [{}])[0]
    report = SpecReport(
        platform="macos",
        cpu_source="cpu",
        manufacturer="Apple",
        model=f"{hardware.get('machine_name', '')} ({hardware.get('machine_model', '')})".strip(),
        serial=hardware.get("serial_number", ""),
        bios_version=hardware.get("boot_rom_version", ""),
        cpu_name=hardware.get("chip_type") or hardware.get("cpu_type", ""),
        cpu_cores=_cores_from(hardware.get("number_processors")),
        ram_os_total_gb=_gb_from_text(hardware.get("physical_memory", "")),
        gpus=[item.get("sppci_model", "") for item in raw.get("profiler", {}).get("SPDisplaysDataType", []) if item.get("sppci_model")],
        battery=_parse_battery(raw.get("battery")),
    )
    versions = dict(line.split(":", 1) for line in raw.get("sw_vers", "").splitlines() if ":" in line)
    report.os_name = f"{versions.get('ProductName', 'macOS').strip()} {versions.get('ProductVersion', '').strip()}".strip()
    report.os_build = versions.get("BuildVersion", "").strip()
    seen = set()
    for volume in raw.get("profiler", {}).get("SPStorageDataType", []):
        drive = volume.get("physical_drive") or {}
        name = drive.get("device_name")
        if not name or name in seen or drive.get("is_internal_disk") != "yes":
            continue
        seen.add(name)
        report.disks.append(Disk(model=name.strip(), size_gb=round(volume.get("size_in_bytes", 0) / BYTES_PER_GB_DECIMAL, 1),
                                 media_type=str(drive.get("medium_type", "Unknown")).upper(), health=drive.get("smart_status", "Unknown")))
    report.scan_notes.append("macOS support is experimental. Activation Lock and Find My cannot be read here, so use the Checklist tab.")
    return report


# this function scans the current Mac, reporting progress and each result as it is found, and returns a SpecReport
def scan(progress: ProgressCallback = ignore_progress) -> SpecReport:
    progress("Reading hardware, storage and graphics (the slowest step)", 0.0)
    profiler = json.loads(_run(["system_profiler", "-json", *PROFILER_TYPES]))
    emit_found(progress, ("machine", "bios", "cpu", "memory", "graphics", "drives"), parse_macos({"profiler": profiler}), 0.6)
    progress("Reading battery", 0.7)
    try:
        battery = plistlib.loads(_run(["ioreg", "-rn", "AppleSmartBattery", "-a"]).encode())
    except (ScanError, plistlib.InvalidFileException, ValueError):
        battery = None  # desktops have no battery, so this is normal
    emit_found(progress, ("battery",), parse_macos({"profiler": profiler, "battery": battery}), 0.85)
    progress("Reading macOS version", 0.9)
    versions = _run(["sw_vers"])
    emit_found(progress, ("system",), parse_macos({"profiler": profiler, "sw_vers": versions}), 0.95)
    return parse_macos({"profiler": profiler, "battery": battery, "sw_vers": versions})
