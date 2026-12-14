"""Turns a SpecReport and its findings into plain text for the Scan tab and for saving."""
from typing import List, Tuple

from argus.models import Finding, SpecReport

SEVERITY_LABELS = {"red": "RED FLAG", "warn": "WARNING", "info": "NOTE"}
BATTERY_CARD_TITLE = "BATTERY"
CPU_SOURCE_TEXT = {"bios": "Verified from the BIOS", "windows": "From Windows only, not verified", "cpu": "Read from the CPU itself"}


# this function describes the BIOS as "vendor version (release date)", or "not available"
def bios_text(report: SpecReport) -> str:
    name = " ".join(part for part in (report.bios_vendor, report.bios_version) if part)
    if not name:
        return "not available"
    return f"{name} ({report.bios_date})" if report.bios_date else name


# this function describes the motherboard as "maker model", or "not available"
def board_text(report: SpecReport) -> str:
    return " ".join(part for part in (report.board_manufacturer, report.board_model) if part) or "not available"


# this function describes one memory stick or all sticks together as readable text
def _ram_text(report: SpecReport) -> str:
    if not report.ram_modules:
        return f"{report.ram_os_total_gb:g} GB (as seen by the OS)"
    sticks = " + ".join(f"{module.capacity_gb:g} GB" + (f" @ {module.speed_mhz} MHz" if module.speed_mhz else "") for module in report.ram_modules)
    return f"{sum(module.capacity_gb for module in report.ram_modules):g} GB installed ({sticks}), OS sees {report.ram_os_total_gb:g} GB"


# this function builds the full scan report as text, with findings first so problems are seen immediately (hide_serial leaves the serial number out)
def format_report(report: SpecReport, findings: List[Finding], hide_serial: bool = False) -> str:
    lines = ["ARGUS SPEC REPORT", "=" * 40, ""]
    lines.append("CROSS-CHECK RESULTS")
    if findings:
        lines += [f"[{SEVERITY_LABELS[item.severity]}] {item.title}\n    {item.detail}" for item in findings]
    else:
        lines.append("No mismatches found.")
    lines += ["", "SPECS"]
    lines.append(f"Machine:   {report.manufacturer} {report.model}".rstrip())
    serial = "left out (see Settings)" if hide_serial else (report.serial or "not available")
    lines.append(f"Serial:    {serial}")
    lines.append(f"BIOS:      {bios_text(report)}")
    lines.append(f"Board:     {board_text(report)}")
    cpu_extra = f"{report.cpu_cores} cores" + (f" / {report.cpu_threads} threads" if report.cpu_threads else "")
    lines.append(f"CPU:       {report.cpu_name} ({cpu_extra})")
    if report.cpu_source in CPU_SOURCE_TEXT:
        lines.append(f"           {CPU_SOURCE_TEXT[report.cpu_source]}")
    lines.append(f"RAM:       {_ram_text(report)}")
    for disk in report.disks:
        wear = f", wear {disk.wear_percent}%" if disk.wear_percent is not None else ""
        hours = f", {disk.power_on_hours} h on" if disk.power_on_hours is not None else ""
        lines.append(f"Storage:   {disk.model} {disk.size_gb:g} GB {disk.media_type}, health {disk.health}{wear}{hours}")
    lines.append(f"Graphics:  {', '.join(report.gpus) or 'not available'}")
    if report.battery and report.battery.health_percent is not None:
        cycles = f", {report.battery.cycle_count} cycles" if report.battery.cycle_count is not None else ""
        lines.append(f"Battery:   {report.battery.health_percent}% health{cycles}")
    else:
        lines.append("Battery:   not available")
    lines.append(f"OS:        {report.os_name} (build {report.os_build})".rstrip())
    if report.activation:
        lines.append(f"Licence:   {report.activation}")
    lines += [f"Note:      {note}" for note in report.scan_notes]
    return "\n".join(lines)


# this function gives the seven spec cards (title, text) shown on the Scan tab
def build_spec_cards(report: SpecReport) -> List[Tuple[str, str]]:
    threads = f" / {report.cpu_threads} threads" if report.cpu_threads else ""
    if report.ram_modules:
        memory = f"{sum(module.capacity_gb for module in report.ram_modules):g} GB installed\nOS sees {report.ram_os_total_gb:g} GB"
    else:
        memory = f"{report.ram_os_total_gb:g} GB (as seen by the OS)"
    storage = "\n".join(f"{disk.size_gb:g} GB {disk.media_type} \u00b7 {disk.health}" for disk in report.disks) or "not found"
    if report.battery and report.battery.health_percent is not None:
        cycles = f"\n{report.battery.cycle_count} cycles" if report.battery.cycle_count is not None else ""
        battery = f"{report.battery.health_percent:g}% health{cycles}"
    else:
        battery = "Not available"
    system = f"{report.os_name}\nBuild {report.os_build}" + (f"\n{report.activation}" if report.activation else "")
    return [
        ("PROCESSOR", f"{report.cpu_name}\n{report.cpu_cores} cores{threads}" + (f"\n{CPU_SOURCE_TEXT[report.cpu_source]}" if report.cpu_source in CPU_SOURCE_TEXT else "")),
        ("MEMORY", memory),
        ("STORAGE", storage),
        ("GRAPHICS", "\n".join(report.gpus) or "not available"),
        ("SYSTEM", system),
        ("BIOS AND BOARD", f"BIOS: {bios_text(report)}\nBoard: {board_text(report)}\nSerial: {report.serial or 'not available'}"),
        (BATTERY_CARD_TITLE, battery),
    ]
