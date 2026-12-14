"""Windows scanner: reads hardware and firmware data through PowerShell CIM queries."""
import base64
import json
import os
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ElementTree
from datetime import datetime
from typing import Any, Iterable, List, Optional, Tuple

from argus.scanners.found import emit_found
from argus.smbios import FirmwareInfo, parse_smbios, same_hardware_name
from argus.models import Battery, Disk, IdentityMismatch, ProgressCallback, RamModule, ScanError, SpecReport, ignore_progress

BYTES_PER_GB_BINARY = 1024 ** 3  # RAM is sold in binary gigabytes
BYTES_PER_GB_DECIMAL = 1000 ** 3  # drive makers use decimal gigabytes
SCAN_TIMEOUT_SECONDS = 120
BATTERY_REPORT_TIMEOUT_SECONDS = 60
BATTERY_XML_FIELDS = ("DesignCapacity", "FullChargeCapacity", "CycleCount")
CREATE_NO_WINDOW = 0x08000000  # keeps a black console window from flashing up
STEP_PREFIX, STEP_SUFFIX, DATA_PREFIX, JSON_PREFIX = "@@STEP ", "@@", "@@DATA@@", "@@JSON@@"  # markers the PowerShell script prints so Argus can follow it
# The scan steps in the order the PowerShell script runs them: script step name, then the message shown in the scan terminal.
SCAN_STEPS = [
    ("smbios", "Reading the BIOS tables (the real hardware names)"),
    ("computer", "Reading computer make and model"),
    ("bios", "Reading BIOS, motherboard and serial number"),
    ("cpu", "Reading processor"),
    ("ram", "Reading memory sticks"),
    ("os", "Reading Windows version"),
    ("gpu", "Reading graphics"),
    ("disks", "Reading drives and health counters (the slowest step)"),
    ("battery", "Reading battery"),
    ("license", "Checking Windows activation"),
]
# Which "found" topics to show when the data of a script step arrives (see scanners/found.py).
STEP_TOPICS = {"smbios": (), "computer": ("machine",), "bios": ("bios",), "cpu": ("cpu",), "ram": ("memory",), "os": ("system",), "gpu": ("graphics",),
               "disks": ("drives",), "battery": ("battery",), "license": ("license",)}
EXTERNAL_BUS_TYPE = "USB"  # skipped so the USB stick Argus runs from is not listed as a drive

LICENSE_STATUS_NAMES = {
    0: "Unlicensed",
    1: "Licensed (activated)",
    2: "Out-of-box grace period",
    3: "Out-of-tolerance grace period",
    4: "Non-genuine grace period",
    5: "Notification mode",
    6: "Extended grace period",
}

# Reads firmware, SMART and battery-controller data, not registry display names.
# Each query fails on its own without stopping the rest, and each step announces itself so the scan terminal can show progress.
POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
function Step($name) { [Console]::Out.WriteLine('@@STEP ' + $name + '@@'); [Console]::Out.Flush() }
function Emit($keys) { $part = @{}; foreach ($key in $keys) { $part[$key] = $out[$key] }; [Console]::Out.WriteLine('@@DATA@@' + ($part | ConvertTo-Json -Depth 4 -Compress)); [Console]::Out.Flush() }
$out = @{}
Step 'smbios'
$tables = @(Get-CimInstance -Namespace root\wmi -ClassName MSSmBios_RawSMBiosTables)[0]
$out['smbios'] = if ($tables -and $tables.SMBiosData) { [Convert]::ToBase64String([byte[]]$tables.SMBiosData) } else { $null }
Emit @('smbios')
Step 'computer'
$out['computer'] = Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model, TotalPhysicalMemory
Emit @('computer')
Step 'bios'
$out['bios'] = Get-CimInstance Win32_BIOS | Select-Object Manufacturer, SerialNumber, SMBIOSBIOSVersion, @{Name='ReleaseDate'; Expression={ if ($_.ReleaseDate) { $_.ReleaseDate.ToString('yyyy-MM-dd') } }}
$out['board'] = Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer, Product
Emit @('bios', 'board')
Step 'cpu'
$out['cpu'] = @(Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed)
Emit @('cpu')
Step 'ram'
$out['ram'] = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity, Speed)
Emit @('ram')
Step 'os'
$out['os'] = Get-CimInstance Win32_OperatingSystem | Select-Object Caption, BuildNumber
Emit @('os')
Step 'gpu'
$out['gpu'] = @(Get-CimInstance Win32_VideoController | Select-Object Name)
Emit @('gpu')
Step 'disks'
$out['disks'] = @(Get-PhysicalDisk | ForEach-Object {
    $rel = $_ | Get-StorageReliabilityCounter
    [pscustomobject]@{ Model = $_.FriendlyName; Size = $_.Size; MediaType = [string]$_.MediaType; BusType = [string]$_.BusType; Health = [string]$_.HealthStatus; Wear = $rel.Wear; PowerOnHours = $rel.PowerOnHours }
})
Emit @('disks')
Step 'battery'
$out['battery_design'] = @(Get-CimInstance -Namespace root\wmi -ClassName BatteryStaticData | Select-Object DesignedCapacity)
$out['battery_full'] = @(Get-CimInstance -Namespace root\wmi -ClassName BatteryFullChargedCapacity | Select-Object FullChargedCapacity)
$out['battery_cycles'] = @(Get-CimInstance -Namespace root\wmi -ClassName BatteryCycleCount | Select-Object CycleCount)
Emit @('battery_design', 'battery_full', 'battery_cycles')
Step 'license'
$out['license'] = @(Get-CimInstance SoftwareLicensingProduct | Where-Object { $_.PartialProductKey -and $_.Name -like 'Windows*' } | Select-Object Name, LicenseStatus)
Emit @('license')
[Console]::Out.WriteLine('@@JSON@@' + ($out | ConvertTo-Json -Depth 4 -Compress)); [Console]::Out.Flush()
"""


# this function reads the lines the PowerShell script prints: it reports each step and each "found" result through progress, and returns the scan data plus any other output
def read_scan_output(lines: Iterable[str], progress: ProgressCallback) -> Tuple[Optional[dict], List[str]]:
    messages = dict(SCAN_STEPS)
    step_names = [name for name, _message in SCAN_STEPS]
    scan_data: Optional[dict] = None
    partial_data: dict = {}
    current_step = ""
    other_lines: List[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith(STEP_PREFIX) and line.endswith(STEP_SUFFIX):
            name = line[len(STEP_PREFIX):-len(STEP_SUFFIX)]
            if name in messages:
                current_step = name
                progress(messages[name], step_names.index(name) / len(step_names))
        elif line.startswith(DATA_PREFIX):
            try:
                partial_data.update(json.loads(line[len(DATA_PREFIX):]))
            except json.JSONDecodeError:
                continue  # a damaged progress line only costs its "found" message; the final data line decides the result
            if current_step:
                emit_found(progress, STEP_TOPICS[current_step], parse_windows(partial_data), step_names.index(current_step) / len(step_names))
        elif line.startswith(JSON_PREFIX):
            try:
                scan_data = json.loads(line[len(JSON_PREFIX):])
            except json.JSONDecodeError:
                other_lines.append("The scan data was cut off or unreadable.")
        elif line:
            other_lines.append(line)
    return scan_data, other_lines


# this function stops a PowerShell scan that ran too long and remembers that it was stopped
def _stop_scan(process: subprocess.Popen, timed_out: threading.Event) -> None:
    timed_out.set()
    process.kill()


# this function runs the PowerShell script, follows its output line by line for progress, and returns the scan data as a dictionary
def _run_powershell(progress: ProgressCallback) -> dict:
    command = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", POWERSHELL_SCRIPT]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=CREATE_NO_WINDOW)
    except OSError as error:
        raise ScanError(f"Could not run PowerShell: {error}") from error
    timed_out = threading.Event()
    timer = threading.Timer(SCAN_TIMEOUT_SECONDS, _stop_scan, args=(process, timed_out))
    timer.start()
    try:
        scan_data, other_lines = read_scan_output(process.stdout, progress)
        process.wait()
    finally:
        timer.cancel()
    if timed_out.is_set():
        raise ScanError("The scan took too long and was stopped.")
    if scan_data is None:
        raise ScanError("PowerShell returned unreadable data. " + " ".join(other_lines[-3:]))
    progress("Reading finished, checking the results", 1.0)
    return scan_data


# this function turns a PowerShell value (missing, single object, or list) into a plain list
def _as_list(value: Any) -> List[dict]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


# this function returns the first item of a PowerShell value as a dictionary, or an empty one
def _first(value: Any) -> dict:
    items = _as_list(value)
    return items[0] if items else {}


# this function reads battery capacity and cycle count from the three battery WMI results
def _parse_battery(raw: dict) -> Optional[Battery]:
    design = _first(raw.get("battery_design")).get("DesignedCapacity")
    full = _first(raw.get("battery_full")).get("FullChargedCapacity")
    if design is None and full is None:
        return None
    return Battery(
        design_capacity=design,
        full_capacity=full,
        cycle_count=_first(raw.get("battery_cycles")).get("CycleCount"),
    )


# this function decodes the BIOS tables the PowerShell script sent (as base64 text); it returns None when they are missing, damaged or empty
def _read_firmware(encoded: object) -> Optional[FirmwareInfo]:
    if not isinstance(encoded, str) or not encoded:
        return None
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:
        return None
    firmware = parse_smbios(data)
    return firmware if (firmware.processors or firmware.system_model or firmware.bios_version) else None


# this function replaces the names Windows reports with the ones in the BIOS tables, which cannot be edited from inside Windows, and records every name that differs
def _apply_firmware(report: SpecReport, encoded: object) -> None:
    firmware = _read_firmware(encoded)
    processor = firmware.processors[0] if firmware and firmware.processors and firmware.processors[0].name else None
    if processor is None:
        report.cpu_source = "windows"
        report.scan_notes.append("The BIOS tables could not be read (run Argus as Administrator), so the processor name comes from Windows and could have been edited." if firmware is None
                                 else "The BIOS has no processor name, so the name from Windows could not be checked.")
    if firmware is None:
        return
    windows_machine = f"{report.manufacturer} {report.model}".strip()
    windows_board = f"{report.board_manufacturer} {report.board_model}".strip()
    comparisons = [("Computer model", f"{firmware.system_manufacturer} {firmware.system_model}".strip(), windows_machine),
                   ("BIOS version", firmware.bios_version, report.bios_version),
                   ("Motherboard", f"{firmware.board_manufacturer} {firmware.board_model}".strip(), windows_board)]
    if processor:
        comparisons.insert(0, ("Processor name", processor.name, report.cpu_name))
        report.cpu_name, report.cpu_source = processor.name, "bios"
    report.manufacturer, report.model = firmware.system_manufacturer or report.manufacturer, firmware.system_model or report.model
    report.serial = firmware.system_serial or report.serial
    report.bios_vendor, report.bios_version, report.bios_date = firmware.bios_vendor or report.bios_vendor, firmware.bios_version or report.bios_version, firmware.bios_date or report.bios_date
    report.board_manufacturer, report.board_model = firmware.board_manufacturer or report.board_manufacturer, firmware.board_model or report.board_model
    for label, trusted, windows in comparisons:
        if trusted and windows and not same_hardware_name(trusted, windows):
            report.identity_mismatches.append(IdentityMismatch(label, trusted, windows))


# this function converts the raw PowerShell dictionary into a SpecReport (pure, so it can be tested)
def parse_windows(raw: dict) -> SpecReport:
    computer, bios, cpu, os_info = _first(raw.get("computer")), _first(raw.get("bios")), _first(raw.get("cpu")), _first(raw.get("os"))
    board = _first(raw.get("board"))
    report = SpecReport(
        platform="windows",
        os_name=(os_info.get("Caption") or "").strip(),
        os_build=str(os_info.get("BuildNumber") or ""),
        manufacturer=(computer.get("Manufacturer") or "").strip(),
        model=(computer.get("Model") or "").strip(),
        serial=(bios.get("SerialNumber") or "").strip(),
        bios_version=(bios.get("SMBIOSBIOSVersion") or "").strip(),
        bios_vendor=(bios.get("Manufacturer") or "").strip(),
        bios_date=(bios.get("ReleaseDate") or "").strip(),
        board_manufacturer=(board.get("Manufacturer") or "").strip(),
        board_model=(board.get("Product") or "").strip(),
        cpu_name=" ".join((cpu.get("Name") or "").split()),
        cpu_cores=sum(item.get("NumberOfCores") or 0 for item in _as_list(raw.get("cpu"))),
        cpu_threads=sum(item.get("NumberOfLogicalProcessors") or 0 for item in _as_list(raw.get("cpu"))),
        cpu_base_mhz=cpu.get("MaxClockSpeed"),
        ram_os_total_gb=round((computer.get("TotalPhysicalMemory") or 0) / BYTES_PER_GB_BINARY, 2),
        ram_modules=[
            RamModule(round((stick.get("Capacity") or 0) / BYTES_PER_GB_BINARY, 2), stick.get("Speed"))
            for stick in _as_list(raw.get("ram"))
        ],
        gpus=[gpu["Name"] for gpu in _as_list(raw.get("gpu")) if gpu.get("Name")],
        battery=_parse_battery(raw),
    )
    for disk in _as_list(raw.get("disks")):
        if disk.get("BusType") == EXTERNAL_BUS_TYPE:
            continue
        report.disks.append(
            Disk(
                model=(disk.get("Model") or "Unknown").strip(),
                size_gb=round((disk.get("Size") or 0) / BYTES_PER_GB_DECIMAL, 1),
                media_type=disk.get("MediaType") or "Unknown",
                health=disk.get("Health") or "Unknown",
                wear_percent=disk.get("Wear"),
                power_on_hours=disk.get("PowerOnHours"),
            )
        )
    licenses = _as_list(raw.get("license"))
    if licenses:
        report.activation = LICENSE_STATUS_NAMES.get(licenses[0].get("LicenseStatus"), "Unknown")
    else:
        report.activation = "Unknown (could not read licence)"
    if any(disk.wear_percent is None for disk in report.disks):
        report.scan_notes.append("Some drive health counters were not readable. Run Argus as Administrator.")
    _apply_firmware(report, raw.get("smbios"))
    return report


# this function scans the current Windows computer, reporting progress as it goes, and returns a SpecReport
def scan(progress: ProgressCallback = ignore_progress) -> SpecReport:
    return parse_windows(_run_powershell(progress))


# this function reads the capacity numbers out of a powercfg battery report (XML bytes)
def parse_battery_report(xml_data: bytes) -> Battery:
    try:
        root = ElementTree.fromstring(xml_data)
    except ElementTree.ParseError as error:
        raise ScanError(f"The battery report could not be read: {error}") from error
    values = {}
    for element in root.iter():
        name = element.tag.rsplit("}", 1)[-1]  # the report uses an XML namespace, so drop it
        text = (element.text or "").strip()
        if name in BATTERY_XML_FIELDS and name not in values and text.isdigit():
            values[name] = int(text)
    if "DesignCapacity" not in values or "FullChargeCapacity" not in values:
        raise ScanError("The battery report has no capacity numbers. This computer may have no battery.")
    return Battery(design_capacity=values["DesignCapacity"], full_capacity=values["FullChargeCapacity"], cycle_count=values.get("CycleCount"))


# this function asks Windows (powercfg) for a battery report in a temporary folder and returns the battery readings
def read_battery_report() -> Battery:
    with tempfile.TemporaryDirectory() as folder:  # the folder and the report are deleted when this block ends
        report_path = os.path.join(folder, "battery.xml")
        command = ["powercfg", "/batteryreport", "/xml", "/output", report_path]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=BATTERY_REPORT_TIMEOUT_SECONDS, creationflags=CREATE_NO_WINDOW)
            if result.returncode != 0:
                raise ScanError(f"powercfg could not make a battery report: {(result.stderr or result.stdout).strip()}")
            with open(report_path, "rb") as handle:
                return parse_battery_report(handle.read())
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ScanError(f"Could not run powercfg: {error}") from error


# this function stores the battery readings in the report and adds a note saying where they came from
def apply_battery_report(report: SpecReport, battery: Battery) -> None:
    report.battery = battery
    report.scan_notes.append(f"Battery data came from a Windows battery report (powercfg), made at {datetime.now():%H:%M}.")
