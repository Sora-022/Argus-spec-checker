"""Reads the BIOS (SMBIOS) tables: the computer's own description of itself, written by the firmware.

Unlike the names Windows keeps in its registry, these tables cannot be edited from inside Windows, so Argus trusts them first
and flags any name that Windows reports differently.
"""
import re
import struct
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterator, List, Optional, Tuple

from argus.checks import PLACEHOLDER_VALUES

TYPE_BIOS, TYPE_SYSTEM, TYPE_BOARD, TYPE_PROCESSOR, TYPE_END = 0, 1, 2, 4, 127
PROCESSOR_TYPE_CENTRAL = 3  # the "processor type" value of a normal CPU (not a math or video processor)
STATUS_SOCKET_POPULATED = 0x40  # bit of the processor status byte that says a CPU is really in the socket
UNUSABLE_TEXT = PLACEHOLDER_VALUES | {"not specified", "o.e.m.", "oem", "system version", "base board version", "chassis version"}
NOISE_RE = re.compile(r"\(r\)|\(tm\)|\(c\)|\u00ae|\u2122|\u00a9")
MODEL_WORD_RE = re.compile(r"[a-z]*\d[a-z0-9-]*")  # a word with a digit in it, such as i5-8250u or 3500u
SPEED_SUFFIXES = ("ghz", "mhz")


# this class is one CPU as described by the BIOS
@dataclass(frozen=True)
class FirmwareProcessor:
    name: str
    manufacturer: str
    max_speed_mhz: int
    cores: int
    threads: int


# this class is everything Argus reads from the BIOS tables
@dataclass
class FirmwareInfo:
    bios_vendor: str = ""
    bios_version: str = ""
    bios_date: str = ""  # as year-month-day when it can be read
    system_manufacturer: str = ""
    system_model: str = ""
    system_serial: str = ""
    board_manufacturer: str = ""
    board_model: str = ""
    processors: List[FirmwareProcessor] = field(default_factory=list)


# this function walks through the raw table and yields each structure as (type number, its fixed bytes, its text strings); a damaged table just stops early
def _structures(data: bytes) -> Iterator[Tuple[int, bytes, List[str]]]:
    offset = 0
    while offset + 4 <= len(data):
        structure_type, length = data[offset], data[offset + 1]
        if length < 4 or offset + length > len(data):
            return
        fixed = data[offset:offset + length]
        position = offset + length
        strings: List[str] = []
        if data[position:position + 2] == b"\x00\x00":
            next_offset = position + 2
        else:
            while position < len(data) and data[position] != 0:
                end = data.find(b"\x00", position)
                if end == -1:
                    return
                strings.append(data[position:end].decode("ascii", errors="replace"))
                position = end + 1
            next_offset = position + 1
        yield structure_type, fixed, strings
        if structure_type == TYPE_END:
            return
        offset = next_offset


# this function reads one text field: the byte at the offset is a 1-based number pointing into the strings; 0, a bad number or a placeholder text gives an empty text
def _text(fixed: bytes, strings: List[str], offset: int) -> str:
    if offset >= len(fixed):
        return ""
    index = fixed[offset]
    if index == 0 or index > len(strings):
        return ""
    value = " ".join(strings[index - 1].split())
    return "" if value.casefold() in UNUSABLE_TEXT else value


# this function reads a 1-byte number at an offset, or 0 when the structure is too short
def _byte(fixed: bytes, offset: int) -> int:
    return fixed[offset] if offset < len(fixed) else 0


# this function reads a 2-byte little-endian number at an offset, or 0 when the structure is too short
def _word(fixed: bytes, offset: int) -> int:
    return struct.unpack_from("<H", fixed, offset)[0] if offset + 2 <= len(fixed) else 0


# this function turns the BIOS date (month/day/year) into year-month-day, or leaves it as it is when it has another form
def _iso_date(text: str) -> str:
    try:
        return datetime.strptime(text, "%m/%d/%Y").strftime("%Y-%m-%d")
    except ValueError:
        return text


# this function reads one processor structure; it returns None for a socket with no CPU in it or for something that is not a normal CPU
def _processor(fixed: bytes, strings: List[str]) -> Optional[FirmwareProcessor]:
    if _byte(fixed, 0x05) != PROCESSOR_TYPE_CENTRAL:
        return None
    if len(fixed) > 0x18 and not fixed[0x18] & STATUS_SOCKET_POPULATED:
        return None
    cores, threads = _byte(fixed, 0x23), _byte(fixed, 0x25)
    if cores == 0xFF:  # the newer layout keeps big counts in a 2-byte field
        cores = _word(fixed, 0x2A)
    if threads == 0xFF:
        threads = _word(fixed, 0x2E)
    return FirmwareProcessor(name=_text(fixed, strings, 0x10), manufacturer=_text(fixed, strings, 0x07), max_speed_mhz=_word(fixed, 0x14), cores=cores, threads=threads)


# this function reads the BIOS, computer, motherboard and processor structures out of the raw table; anything it cannot read stays empty
def parse_smbios(data: bytes) -> FirmwareInfo:
    info = FirmwareInfo()
    seen = set()
    for structure_type, fixed, strings in _structures(data):
        if structure_type in (TYPE_BIOS, TYPE_SYSTEM, TYPE_BOARD) and structure_type in seen:
            continue  # only the first of each is the real one
        if structure_type == TYPE_BIOS:
            info.bios_vendor, info.bios_version = _text(fixed, strings, 0x04), _text(fixed, strings, 0x05)
            info.bios_date = _iso_date(_text(fixed, strings, 0x08))
        elif structure_type == TYPE_SYSTEM:
            info.system_manufacturer, info.system_model, info.system_serial = _text(fixed, strings, 0x04), _text(fixed, strings, 0x05), _text(fixed, strings, 0x07)
        elif structure_type == TYPE_BOARD:
            info.board_manufacturer, info.board_model = _text(fixed, strings, 0x04), _text(fixed, strings, 0x05)
        elif structure_type == TYPE_PROCESSOR:
            processor = _processor(fixed, strings)
            if processor:
                info.processors.append(processor)
        seen.add(structure_type)
    return info


# this function makes a name comparable: lower case, without (R), (TM) and similar marks, with single spaces
def _normalized(text: str) -> str:
    return " ".join(NOISE_RE.sub(" ", text.casefold()).split())


# this function lists the model words of a name (words with a digit in them, such as i5-8250u), leaving out clock speeds
def _model_words(text: str) -> set:
    return {word for word in MODEL_WORD_RE.findall(text) if not word.endswith(SPEED_SUFFIXES)}


# this function says whether Windows' name for a part agrees with the BIOS name (equal, one inside the other, or sharing every model word); a BIOS name with no model word cannot be judged, so it counts as agreeing
def same_hardware_name(firmware_name: str, windows_name: str) -> bool:
    first, second = _normalized(firmware_name), _normalized(windows_name)
    if not first or not second or first == second or first in second or second in first:
        return True
    words = _model_words(first)
    return not words or words <= _model_words(second)
