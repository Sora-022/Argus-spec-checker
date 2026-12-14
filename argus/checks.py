"""Cross-check rules: compare values from different hardware sources and flag anything that disagrees."""
import re
from typing import List

from argus.models import Finding, SpecReport

RED, WARN, INFO = "red", "warn", "info"

PLACEHOLDER_VALUES = {
    "", "none", "n/a", "unknown", "0", "default string", "system serial number", "system product name",
    "to be filled by o.e.m.", "to be filled by oem", "not applicable", "123456789", "serial number",
}
INTEL_TIER_RE = re.compile(r"\bi([3579])[- ]\d", re.IGNORECASE)
RYZEN_TIER_RE = re.compile(r"ryzen\s*([3579])\b", re.IGNORECASE)
CLOCK_IN_NAME_RE = re.compile(r"@\s*(\d+(?:\.\d+)?)\s*GHz", re.IGNORECASE)
# Smallest core count each tier has ever shipped with, so fewer cores means the name is wrong
MIN_CORES_INTEL = {"9": 6}
MIN_CORES_RYZEN = {"5": 4, "7": 4, "9": 8}

MHZ_PER_GHZ = 1000
CLOCK_TOLERANCE = 0.15  # name clock vs reported clock may differ by 15% before we warn
RAM_OS_ABOVE_MODULES_TOLERANCE = 1.02  # the OS can never see more RAM than is installed
RAM_RESERVED_ALLOWANCE = 0.25  # integrated graphics may reserve up to 25% of the installed RAM
WINDOWS_11_FIRST_BUILD = 22000
DISK_WEAR_RED, DISK_WEAR_WARN = 80, 50
DISK_HOURS_WARN = 20000
BATTERY_RED_PERCENT, BATTERY_WARN_PERCENT, BATTERY_IMPLAUSIBLE_PERCENT = 60, 80, 110
BATTERY_CYCLES_WARN = 1000


# this function checks that the CPU name agrees with the core count and the clock speed
def _check_cpu(report: SpecReport) -> List[Finding]:
    findings = []
    name = report.cpu_name
    intel, ryzen = INTEL_TIER_RE.search(name), RYZEN_TIER_RE.search(name)
    minimum = MIN_CORES_INTEL.get(intel.group(1)) if intel else MIN_CORES_RYZEN.get(ryzen.group(1)) if ryzen else None
    if minimum and report.cpu_cores and report.cpu_cores < minimum:
        findings.append(Finding(RED, "CPU name does not match its core count",
                                f'Name says "{name}" but the hardware reports only {report.cpu_cores} cores (expected at least {minimum}). The name may have been edited.'))
    clock = CLOCK_IN_NAME_RE.search(name)
    if clock and report.cpu_base_mhz:
        named_mhz = float(clock.group(1)) * MHZ_PER_GHZ
        if abs(named_mhz - report.cpu_base_mhz) / named_mhz > CLOCK_TOLERANCE:
            findings.append(Finding(WARN, "CPU clock in the name differs from the reported clock",
                                    f"Name says {named_mhz:.0f} MHz, hardware reports {report.cpu_base_mhz} MHz. Verify the exact CPU model."))
    return findings


# this function compares the RAM the OS sees with the memory sticks the firmware reports
def _check_ram(report: SpecReport) -> List[Finding]:
    installed = sum(module.capacity_gb for module in report.ram_modules)
    if not report.ram_modules:
        if report.platform == "windows":
            return [Finding(INFO, "Memory sticks could not be read", "Only the OS-reported total is available. Run as Administrator and retry.")]
        return []
    if report.ram_os_total_gb > installed * RAM_OS_ABOVE_MODULES_TOLERANCE:
        return [Finding(RED, "OS reports more RAM than is installed",
                        f"OS sees {report.ram_os_total_gb:.1f} GB but the sticks add up to {installed:.1f} GB.")]
    if report.ram_os_total_gb < installed * (1 - RAM_RESERVED_ALLOWANCE):
        return [Finding(WARN, "OS sees much less RAM than is installed",
                        f"OS sees {report.ram_os_total_gb:.1f} GB but the sticks add up to {installed:.1f} GB. A stick may be faulty or the memory is shared with graphics.")]
    return []


# this function checks each drive for failed health, heavy wear, and long use
def _check_disks(report: SpecReport) -> List[Finding]:
    if not report.disks:
        return [Finding(WARN, "No internal drive found", "The scan did not list any internal drive.")]
    findings = []
    for disk in report.disks:
        label = f"{disk.model} ({disk.size_gb:g} GB)"
        if disk.health.lower() not in ("healthy", "unknown", "verified", "passed"):
            findings.append(Finding(RED, f"Drive health is not healthy: {label}", f"Reported health: {disk.health}."))
        if disk.wear_percent is not None and disk.wear_percent >= DISK_WEAR_RED:
            findings.append(Finding(RED, f"Drive is almost worn out: {label}", f"{disk.wear_percent}% of its life is used."))
        elif disk.wear_percent is not None and disk.wear_percent >= DISK_WEAR_WARN:
            findings.append(Finding(WARN, f"Drive wear is moderate: {label}", f"{disk.wear_percent}% of its life is used."))
        if disk.power_on_hours is not None and disk.power_on_hours >= DISK_HOURS_WARN:
            findings.append(Finding(WARN, f"Drive has long use: {label}", f"{disk.power_on_hours} power-on hours."))
    return findings


# this function judges battery health from the controller's design and full-charge capacity
def _check_battery(report: SpecReport) -> List[Finding]:
    battery = report.battery
    if battery is None or battery.health_percent is None:
        return [Finding(INFO, "Battery health not available", "No battery found or the controller did not report capacity.")]
    findings, health = [], battery.health_percent
    if health > BATTERY_IMPLAUSIBLE_PERCENT:
        findings.append(Finding(WARN, "Battery capacity reading looks implausible",
                                f"Full capacity is {health}% of design. The reading may be wrong or tampered with."))
    elif health < BATTERY_RED_PERCENT:
        findings.append(Finding(RED, "Battery is badly worn", f"Only {health}% of the original capacity is left."))
    elif health < BATTERY_WARN_PERCENT:
        findings.append(Finding(WARN, "Battery is worn", f"{health}% of the original capacity is left."))
    if battery.cycle_count is not None and battery.cycle_count >= BATTERY_CYCLES_WARN:
        findings.append(Finding(WARN, "High battery cycle count", f"{battery.cycle_count} charge cycles."))
    return findings


# this function flags blank or factory-placeholder serial, make, and model values
def _check_identity(report: SpecReport) -> List[Finding]:
    findings = []
    if report.serial.strip().lower() in PLACEHOLDER_VALUES:
        findings.append(Finding(RED, "Serial number is blank or a placeholder",
                                "Real laptops carry a unique serial. This can mean a replaced board or a re-flashed BIOS. Compare with the sticker and box."))
    if report.model.strip().lower() in PLACEHOLDER_VALUES or report.manufacturer.strip().lower() in PLACEHOLDER_VALUES:
        findings.append(Finding(WARN, "Make or model is blank or a placeholder", "This is common on custom-built PCs but unusual on laptops."))
    return findings


# this function checks the Windows build number and licence state against the edited-name tricks
def _check_windows(report: SpecReport) -> List[Finding]:
    findings = []
    build = int(report.os_build) if report.os_build.isdigit() else None
    caption = report.os_name.lower()
    if build is not None and "windows 11" in caption and build < WINDOWS_11_FIRST_BUILD:
        findings.append(Finding(RED, "Windows version name does not match its build",
                                f'Shown as "{report.os_name}" but build {build} is older than Windows 11. The name may have been edited.'))
    elif build is not None and "windows 10" in caption and build >= WINDOWS_11_FIRST_BUILD:
        findings.append(Finding(WARN, "Windows version name looks outdated",
                                f"Build {build} is Windows 11 even though the name says Windows 10. Usually a display quirk."))
    if not report.activation.startswith("Licensed"):
        findings.append(Finding(WARN, "Windows is not confirmed as activated", f"Licence state: {report.activation or 'unknown'}."))
    return findings


# this function turns every name that Windows reports differently from the BIOS into a red flag, and warns when the processor name could not be checked at all
def _check_firmware_identity(report: SpecReport) -> List[Finding]:
    findings = [Finding(RED, f"{mismatch.label} does not match the BIOS",
                        f'Windows reports "{mismatch.windows}" but the BIOS says "{mismatch.trusted}". Argus shows the BIOS value. '
                        "Someone may have edited the name in the registry to make the computer look better than it is.") for mismatch in report.identity_mismatches]
    if report.platform == "windows" and report.cpu_source == "windows":
        findings.append(Finding(WARN, "Processor name could not be checked against the BIOS",
                                "Run Argus as Administrator so it can read the BIOS tables. Until then the name comes from Windows and could have been edited."))
    return findings


# this function runs every cross-check and returns findings with the most serious first
def run_all_checks(report: SpecReport) -> List[Finding]:
    findings = _check_identity(report) + _check_firmware_identity(report) + _check_cpu(report) + _check_ram(report) + _check_disks(report) + _check_battery(report)
    if report.platform == "windows":
        findings += _check_windows(report)
    order = {RED: 0, WARN: 1, INFO: 2}
    return sorted(findings, key=lambda finding: order[finding.severity])
