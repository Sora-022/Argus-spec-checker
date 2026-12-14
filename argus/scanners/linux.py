"""Linux scanner: reads lscpu, /proc, /sys, lsblk and (when run as root) dmidecode."""
import json
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from argus.scanners.found import emit_found
from argus.models import Battery, Disk, ProgressCallback, RamModule, SpecReport, ignore_progress

BYTES_PER_GB_DECIMAL = 1000 ** 3
KB_PER_GB_BINARY = 1024 ** 2
COMMAND_TIMEOUT_SECONDS = 60
DMI_FIELDS = {"vendor": "sys_vendor", "model": "product_name", "serial": "product_serial", "bios": "bios_version", "bios_vendor": "bios_vendor", "bios_date": "bios_date",
              "board_vendor": "board_vendor", "board_model": "board_name"}
USB_TRANSPORT = "usb"  # skipped so the USB stick Argus runs from is not listed as a drive


# this function runs a command and returns its output, or an empty string when it is missing or fails
def _run_optional(command: List[str]) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS).stdout
    except (OSError, subprocess.SubprocessError):
        return ""  # many tools need root or are not installed, the report notes what is missing


# this function reads a text file and returns its stripped content, or an empty string if unreadable
def _read_text(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


# this function flattens lscpu's nested JSON into a simple field-name to value dictionary
def _flatten_lscpu(text: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    try:
        entries = json.loads(text).get("lscpu", [])
    except json.JSONDecodeError:
        return result
    for entry in entries:
        result[entry.get("field", "").rstrip(":")] = entry.get("data", "")
        for child in entry.get("children", []):
            result[child.get("field", "").rstrip(":")] = child.get("data", "")
    return result


# this function reads the installed memory sticks from dmidecode's text output
def _parse_dmi_memory(text: str) -> List[RamModule]:
    modules = []
    for block in text.split("Memory Device")[1:]:
        size = re.search(r"Size:\s*(\d+)\s*(MB|GB)", block)
        if not size:
            continue  # "No Module Installed" slot
        speed = re.search(r"Configured Memory Speed:\s*(\d+)|Speed:\s*(\d+)", block)
        capacity = float(size.group(1)) / (1024 if size.group(2) == "MB" else 1)
        modules.append(RamModule(capacity, int(next(group for group in speed.groups() if group)) if speed else None))
    return modules


# this function reads battery capacity from the /sys values, which use either energy_* or charge_* names
def _parse_battery(values: Dict[str, Optional[int]]) -> Optional[Battery]:
    design = values.get("energy_full_design") or values.get("charge_full_design")
    full = values.get("energy_full") or values.get("charge_full")
    if not design and not full:
        return None
    return Battery(design_capacity=design, full_capacity=full, cycle_count=values.get("cycle_count"))


# this function turns the collected Linux command outputs into a SpecReport (pure, so it can be tested)
def parse_linux(raw: dict) -> SpecReport:
    cpu, dmi, os_release = _flatten_lscpu(raw.get("lscpu", "")), raw.get("dmi", {}), raw.get("os_release", {})
    meminfo = re.search(r"MemTotal:\s*(\d+)\s*kB", raw.get("meminfo", ""))
    report = SpecReport(
        platform="linux",
        cpu_source="cpu",
        os_name=os_release.get("PRETTY_NAME", "Linux"),
        manufacturer=dmi.get(DMI_FIELDS["vendor"], ""),
        model=dmi.get(DMI_FIELDS["model"], ""),
        serial=dmi.get(DMI_FIELDS["serial"], ""),
        bios_version=dmi.get(DMI_FIELDS["bios"], ""),
        bios_vendor=dmi.get(DMI_FIELDS["bios_vendor"], ""),
        bios_date=dmi.get(DMI_FIELDS["bios_date"], ""),
        board_manufacturer=dmi.get(DMI_FIELDS["board_vendor"], ""),
        board_model=dmi.get(DMI_FIELDS["board_model"], ""),
        cpu_name=cpu.get("Model name", ""),
        cpu_cores=int(cpu.get("Core(s) per socket", 0) or 0) * int(cpu.get("Socket(s)", 1) or 1),
        cpu_threads=int(cpu.get("CPU(s)", 0) or 0),
        ram_os_total_gb=round(int(meminfo.group(1)) / KB_PER_GB_BINARY, 2) if meminfo else 0.0,
        ram_modules=_parse_dmi_memory(raw.get("dmidecode_memory", "")),
        gpus=[line.split(": ", 1)[-1] for line in raw.get("lspci", "").splitlines() if re.search(r"VGA|3D|Display", line)],
        battery=_parse_battery(raw.get("battery", {})),
    )
    for device in json.loads(raw.get("lsblk") or '{"blockdevices": []}').get("blockdevices", []):
        size_bytes = int(device.get("size") or 0)
        if device.get("type") != "disk" or device.get("tran") == USB_TRANSPORT or size_bytes == 0:
            continue  # size 0 means an empty virtual device such as an unplugged card reader slot
        rotational = device.get("rota") in (True, 1, "1")
        report.disks.append(Disk(model=(device.get("model") or "Unknown").strip(), size_gb=round(size_bytes / BYTES_PER_GB_DECIMAL, 1),
                                 media_type="HDD" if rotational else "SSD"))
    if not report.serial or not report.ram_modules:
        report.scan_notes.append("Serial and memory sticks need root. Run with sudo for the full report.")
    report.scan_notes.append("Drive SMART health is not read on Linux yet. Use smartctl by hand if needed.")
    return report


# this function scans the current Linux computer, reporting progress and each result as it is found, and returns a SpecReport
def scan(progress: ProgressCallback = ignore_progress) -> SpecReport:
    raw: dict = {}
    progress("Reading processor", 0.0)
    raw["lscpu"] = _run_optional(["lscpu", "-J"])
    emit_found(progress, ("cpu",), parse_linux(raw), 0.15)
    progress("Reading memory", 0.2)
    raw["meminfo"] = _read_text(Path("/proc/meminfo"))
    raw["dmidecode_memory"] = _run_optional(["dmidecode", "-t", "memory"])
    emit_found(progress, ("memory",), parse_linux(raw), 0.35)
    progress("Reading firmware (make, model, BIOS, motherboard, serial)", 0.4)
    raw["dmi"] = {name: _read_text(Path("/sys/class/dmi/id") / name) for name in DMI_FIELDS.values()}
    emit_found(progress, ("machine", "bios"), parse_linux(raw), 0.55)
    progress("Reading drives", 0.6)
    raw["lsblk"] = _run_optional(["lsblk", "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TYPE,TRAN"])
    emit_found(progress, ("drives",), parse_linux(raw), 0.7)
    progress("Reading graphics", 0.75)
    raw["lspci"] = _run_optional(["lspci"])
    emit_found(progress, ("graphics",), parse_linux(raw), 0.85)
    progress("Reading battery and system", 0.9)
    power_dir = Path("/sys/class/power_supply/BAT0")
    raw["battery"] = {name: int(text) for name in ("energy_full_design", "energy_full", "charge_full_design", "charge_full", "cycle_count")
                      if (text := _read_text(power_dir / name)).isdigit()}
    os_release = dict(line.split("=", 1) for line in _read_text(Path("/etc/os-release")).splitlines() if "=" in line)
    raw["os_release"] = {key: value.strip('"') for key, value in os_release.items()}
    emit_found(progress, ("battery", "system"), parse_linux(raw), 0.95)
    return parse_linux(raw)
