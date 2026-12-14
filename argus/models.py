"""Shared data structures that every scanner fills and every other module reads."""
from dataclasses import dataclass, field
from typing import Callable, List, Optional


# a progress message that starts with this is a "found" line (a result), shown indented under the step that produced it
FOUND_PREFIX = "+ "


# this is the type of a progress callback: it receives a short message and how far along the scan is (0.0 to 1.0)
ProgressCallback = Callable[[str, float], None]


# this function is the default progress callback: it ignores every message
def ignore_progress(message: str, fraction: float) -> None:
    return None


# this class is raised when a hardware scan cannot be completed, so the GUI can show the reason
class ScanError(Exception):
    pass


# this class holds one installed memory stick as read from firmware
@dataclass
class RamModule:
    capacity_gb: float
    speed_mhz: Optional[int] = None


# this class holds one physical storage drive and its health data
@dataclass
class Disk:
    model: str
    size_gb: float
    media_type: str = "Unknown"  # "SSD", "HDD" or "Unknown"
    health: str = "Unknown"
    wear_percent: Optional[int] = None  # percent of life used, higher is worse
    power_on_hours: Optional[int] = None


# this class holds battery capacity readings taken from the battery controller
@dataclass
class Battery:
    design_capacity: Optional[float] = None
    full_capacity: Optional[float] = None
    cycle_count: Optional[int] = None

    # this property gives how much of the original capacity is left, as a percent
    @property
    def health_percent(self) -> Optional[float]:
        if not self.design_capacity or not self.full_capacity:
            return None
        return round(self.full_capacity / self.design_capacity * 100, 1)


# this class records one value that Windows reports differently from the BIOS: what it is, the BIOS value (trusted) and the Windows value
@dataclass(frozen=True)
class IdentityMismatch:
    label: str
    trusted: str
    windows: str


# this class is the complete result of scanning one computer
@dataclass
class SpecReport:
    platform: str = ""  # "windows", "macos" or "linux"
    os_name: str = ""
    os_build: str = ""
    manufacturer: str = ""
    model: str = ""
    serial: str = ""
    bios_version: str = ""
    bios_vendor: str = ""
    bios_date: str = ""
    board_manufacturer: str = ""
    board_model: str = ""
    cpu_name: str = ""
    cpu_cores: int = 0
    cpu_threads: int = 0  # 0 means unknown
    cpu_base_mhz: Optional[int] = None
    cpu_source: str = ""  # where the processor name came from: "bios" (verified), "windows" (not verified, could be edited) or "cpu" (read from the CPU itself by the system)
    identity_mismatches: List[IdentityMismatch] = field(default_factory=list)
    ram_os_total_gb: float = 0.0
    ram_modules: List[RamModule] = field(default_factory=list)
    disks: List[Disk] = field(default_factory=list)
    gpus: List[str] = field(default_factory=list)
    battery: Optional[Battery] = None
    activation: str = ""  # Windows licence state, empty when not applicable
    scan_notes: List[str] = field(default_factory=list)


# this class is one result from the cross-checks: "red" is a serious problem, "warn" needs a look, "info" is a note
@dataclass
class Finding:
    severity: str
    title: str
    detail: str
