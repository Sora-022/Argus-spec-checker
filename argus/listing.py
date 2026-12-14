"""Builds a ready-to-post sales ad from the scan and checklist, in English or Taglish."""
from dataclasses import dataclass
from typing import Optional

from argus.checklist import ChecklistSummary
from argus.keyboard_test import KeyboardResult
from argus.models import SpecReport
from argus.report import bios_text, board_text

ENGLISH, TAGLISH = "English", "Taglish"
LANGUAGES = (ENGLISH, TAGLISH)
PESO_SIGN = "\u20b1"

LABELS = {
    ENGLISH: {
        "for_sale": "FOR SALE", "specs": "Specs", "cpu": "Processor", "ram": "Memory", "storage": "Storage",
        "graphics": "Graphics", "battery": "Battery health", "os": "Operating system", "bios": "BIOS", "board": "Motherboard", "keyboard": "Keyboard",
        "seller": "Seller", "meetup": "Meet-up", "contact": "Contact", "payment": "Payment", "warranty": "Warranty",
        "keyboard_all": "all {total} keys tested, every key works", "keyboard_partial": "{tested} of {total} keys tested",
        "all_ok": "Tested and working. Every checked item passed.", "issues": "Known issues", "minor": "Minor flaws",
        "unchecked": "Some items were not tested.", "price": "Price", "notes": "Notes",
    },
    TAGLISH: {
        "for_sale": "FOR SALE", "specs": "Specs", "cpu": "Processor", "ram": "RAM", "storage": "Storage",
        "graphics": "Graphics", "battery": "Battery health", "os": "Operating system", "bios": "BIOS", "board": "Motherboard", "keyboard": "Keyboard",
        "seller": "Nagbebenta", "meetup": "Meet-up", "contact": "Contact", "payment": "Bayad", "warranty": "Warranty",
        "keyboard_all": "lahat ng {total} keys na-test at gumagana", "keyboard_partial": "{tested} sa {total} keys ang na-test",
        "all_ok": "Tested na at gumagana lahat ng na-check.", "issues": "Mga issue (honest tayo)", "minor": "Maliliit na sira",
        "unchecked": "May ilang hindi pa na-test.", "price": "Presyo", "notes": "Paalala",
    },
}


# this class holds the seller details that are added to the end of every listing; empty fields are left out
@dataclass(frozen=True)
class SellerDetails:
    name: str = ""
    meetup: str = ""
    contact: str = ""
    payment: str = ""
    warranty: str = ""


# this function reads the price the user typed (like "18,500" or "\u20b118500") and returns it as a number
def parse_price(text: str) -> float:
    cleaned = text.replace(PESO_SIGN, "").replace(",", "").replace("PHP", "").strip()
    try:
        price = float(cleaned)
    except ValueError as error:
        raise ValueError("Enter the price as a number, for example 18500.") from error
    if price < 0:
        raise ValueError("The price cannot be negative.")
    return price


# this function formats a number as Philippine pesos, for example 18500 becomes the peso sign and 18,500
def format_price_php(amount: float) -> str:
    return f"{PESO_SIGN}{amount:,.0f}"


# this function writes the sales listing with the specs, BIOS, motherboard, keyboard result and the seller details; the serial number is left out on purpose so buyers cannot misuse it
def build_listing(report: SpecReport, summary: ChecklistSummary, price_php: float, language: str, extra_notes: str = "", keyboard: Optional[KeyboardResult] = None, seller: Optional[SellerDetails] = None) -> str:
    labels = LABELS[language]
    storage = ", ".join(f"{disk.size_gb:g} GB {disk.media_type}" for disk in report.disks) or "n/a"
    ram_gb = sum(module.capacity_gb for module in report.ram_modules) or report.ram_os_total_gb
    lines = [f"{labels['for_sale']}: {report.manufacturer} {report.model}".rstrip(), "", f"{labels['specs']}:"]
    lines.append(f"- {labels['cpu']}: {report.cpu_name}")
    lines.append(f"- {labels['ram']}: {ram_gb:g} GB")
    lines.append(f"- {labels['storage']}: {storage}")
    if report.gpus:
        lines.append(f"- {labels['graphics']}: {', '.join(report.gpus)}")
    if report.battery and report.battery.health_percent is not None:
        lines.append(f"- {labels['battery']}: {report.battery.health_percent:g}%")
    lines.append(f"- {labels['os']}: {report.os_name}")
    if report.bios_vendor or report.bios_version:
        lines.append(f"- {labels['bios']}: {bios_text(report)}")
    if report.board_manufacturer or report.board_model:
        lines.append(f"- {labels['board']}: {board_text(report)}")
    if keyboard is not None and keyboard.tested:  # a keyboard that was never tested is not mentioned, so the ad claims nothing
        wording = labels["keyboard_all"] if keyboard.tested >= keyboard.total else labels["keyboard_partial"]
        lines.append(f"- {labels['keyboard']}: " + wording.format(tested=keyboard.tested, total=keyboard.total))
    lines.append("")
    if summary.failed:
        lines.append(f"{labels['issues']}:")
        lines += [f"- {item.issue}" for item in summary.failed]
    if summary.fair:
        if summary.failed:
            lines.append("")
        lines.append(f"{labels['minor']}:")
        lines += [f"- {item.fair_issue}" for item in summary.fair]
    if not summary.failed and not summary.fair:
        lines.append(labels["all_ok"])
    if summary.unchecked_count:
        lines.append(labels["unchecked"])
    lines += ["", f"{labels['price']}: {format_price_php(price_php)}"]
    if extra_notes.strip():
        lines += ["", f"{labels['notes']}: {extra_notes.strip()}"]
    if seller is not None:
        fields = (("seller", seller.name), ("meetup", seller.meetup), ("contact", seller.contact), ("payment", seller.payment), ("warranty", seller.warranty))
        seller_lines = [f"{labels[key]}: {value.strip()}" for key, value in fields if value.strip()]
        if seller_lines:
            lines += [""] + seller_lines
    return "\n".join(lines)
