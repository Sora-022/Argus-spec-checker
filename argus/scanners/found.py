"""Turns scan results into short 'found' lines for the scan terminal, one topic at a time."""
from typing import Iterable, List

from argus.models import FOUND_PREFIX, ProgressCallback, SpecReport
from argus.report import bios_text, board_text


MISMATCH_LABELS = {"machine": ("Computer model",), "bios": ("BIOS version", "Motherboard"), "cpu": ("Processor name",)}  # which mismatches belong to which topic


# this function writes a warning line for every name of this topic that Windows reports differently from the BIOS
def _mismatch_lines(topic: str, report: SpecReport) -> List[str]:
    return [f'WARNING: Windows reports a different {mismatch.label.lower()}: "{mismatch.windows}" (Argus shows the BIOS value)'
            for mismatch in report.identity_mismatches if mismatch.label in MISMATCH_LABELS.get(topic, ())]


# this function describes what a scan found for one topic (machine, bios, cpu, memory, system, graphics, drives, battery, license) as short lines of text
def describe_found(topic: str, report: SpecReport) -> List[str]:
    if topic == "machine":
        return ["Machine: " + (f"{report.manufacturer} {report.model}".strip() or "not available")] + _mismatch_lines(topic, report)
    if topic == "bios":
        return [f"BIOS: {bios_text(report)}", f"Motherboard: {board_text(report)}", f"Serial number: {report.serial or 'not available'}"] + _mismatch_lines(topic, report)
    if topic == "cpu":
        threads = f" / {report.cpu_threads} threads" if report.cpu_threads else ""
        lines = [f"Processor: {report.cpu_name or 'not available'} ({report.cpu_cores} cores{threads})"] + _mismatch_lines(topic, report)
        if report.cpu_source == "bios":
            lines.append("Verified from the BIOS tables")
        elif report.cpu_source == "windows":
            lines.append("Not verified: the BIOS tables could not be read")
        return lines
    if topic == "memory":
        if report.ram_modules:
            sticks = " + ".join(f"{module.capacity_gb:g} GB" for module in report.ram_modules)
            return [f"Memory: {sum(module.capacity_gb for module in report.ram_modules):g} GB ({sticks})"]
        return [f"Memory: {report.ram_os_total_gb:g} GB (as seen by the OS)"]
    if topic == "system":
        return [f"System: {report.os_name or 'not available'} (build {report.os_build or 'unknown'})"]
    if topic == "graphics":
        return ["Graphics: " + (", ".join(report.gpus) or "not available")]
    if topic == "drives":
        if not report.disks:
            return ["Drive: none found"]
        return [f"Drive: {disk.model}, {disk.size_gb:g} GB {disk.media_type}, health {disk.health}" + (f", wear {disk.wear_percent}%" if disk.wear_percent is not None else "")
                for disk in report.disks]
    if topic == "battery":
        if report.battery and report.battery.health_percent is not None:
            cycles = f", {report.battery.cycle_count} cycles" if report.battery.cycle_count is not None else ""
            return [f"Battery: {report.battery.health_percent:g}% health{cycles}"]
        return ["Battery: no reading (the Run battery report button can try again)"]
    if topic == "license":
        return [f"Windows licence: {report.activation}"] if report.activation else []
    return []


# this function sends the found lines of the given topics through the progress callback, marked so the scan terminal can indent them
def emit_found(progress: ProgressCallback, topics: Iterable[str], report: SpecReport, fraction: float) -> None:
    for topic in topics:
        for text in describe_found(topic, report):
            progress(FOUND_PREFIX + text, fraction)
