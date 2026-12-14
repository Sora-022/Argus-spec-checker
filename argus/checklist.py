"""Manual inspection checklist for used units, with the failures that count as red flags."""
from dataclasses import dataclass
from typing import Dict, List

PASS, FAIR, FAIL, NOT_CHECKED = "pass", "fair", "fail", "not_checked"


# this class is one thing to check by hand, and whether failing it is a deal-breaker red flag
@dataclass(frozen=True)
class ChecklistItem:
    key: str
    group: str
    text: str  # what a good unit looks like
    issue: str  # what to call it when it fails, used in the sales listing
    red_flag_if_failed: bool = False
    fair_issue: str = ""  # wording when it is only fair (minor flaw); empty means Fair is not offered


ITEMS: List[ChecklistItem] = [
    ChecklistItem("body_damage", "Body", "No cracks, deep dents or bent hinges; lid opens and closes smoothly", "Body damage (cracks, dents or hinge problem)", fair_issue="Minor scuffs or scratches on the body"),
    ChecklistItem("liquid", "Body", "No liquid damage (sticky keys, stains, corrosion near ports)", "Signs of liquid damage", True),
    ChecklistItem("screws", "Body", "Screws are all present and not stripped (stripped means past repairs)", "Missing or stripped screws (opened before)"),
    ChecklistItem("pixels", "Screen", "No dead pixels, lines or burn-in (test white, black and red full screens)", "Screen has dead pixels, lines or burn-in", fair_issue="A few small marks or pixel spots on the screen"),
    ChecklistItem("brightness", "Screen", "Brightness control works, no flicker, backlight bleed is minor", "Brightness or backlight problem", fair_issue="Slight backlight bleed or uneven brightness"),
    ChecklistItem("keys", "Input", "Every key types correctly", "Some keys do not work", fair_issue="A few keys are worn or shiny"),
    ChecklistItem("trackpad", "Input", "Trackpad, click buttons and multi-touch work", "Trackpad problem", fair_issue="Trackpad has light wear or sticks a little"),
    ChecklistItem("ports", "Ports", "USB, HDMI and audio jack all work", "A port does not work", fair_issue="A port is loose but still works"),
    ChecklistItem("charger", "Ports", "Charging port works and the charger actually charges the battery", "Charging problem", fair_issue="Charges slowly or the cable needs holding in place"),
    ChecklistItem("wireless", "Wireless", "Wi-Fi connects and Bluetooth finds devices", "Wi-Fi or Bluetooth problem", fair_issue="Wi-Fi or Bluetooth drops sometimes"),
    ChecklistItem("av", "Audio and camera", "Speakers, microphone and webcam work", "Speaker, microphone or webcam problem", fair_issue="Speaker, microphone or webcam is weak but works"),
    ChecklistItem("cooling", "Cooling", "Fan spins, no grinding noise, no overheating after 5 minutes of load", "Fan noise or overheating", fair_issue="Fan is a little loud under load"),
    ChecklistItem("bios_lock", "Locks", "No BIOS/UEFI password", "BIOS/UEFI password is set", True),
    ChecklistItem("mdm_lock", "Locks", "No company/school management (MDM, Intune, domain) or Apple Activation Lock / Find My", "Locked by company/school management or Activation Lock", True),
    ChecklistItem("account_lock", "Locks", "Windows or Apple account is signed out and not tied to the seller", "Still signed in to the seller's account", True),
    ChecklistItem("drive_size", "Storage", "Drive size in Argus matches the sticker, box or listing", "Drive size does not match the sticker or box"),
    ChecklistItem("serial_match", "Paperwork", "Serial number on the sticker matches the serial Argus shows", "Sticker serial does not match the real serial", True),
    ChecklistItem("ownership", "Paperwork", "Seller can show proof of ownership (receipt, ID, warranty card)", "No proof of ownership", True),
]


# this class is the tally of a finished checklist: what failed, what was only fair, which failures are red flags, and what was skipped
@dataclass
class ChecklistSummary:
    passed_count: int
    failed: List[ChecklistItem]
    fair: List[ChecklistItem]
    red_flags: List[ChecklistItem]
    unchecked_count: int


# this function counts the results of the checklist, where results maps item key to pass/fair/fail/not_checked
def summarize(results: Dict[str, str]) -> ChecklistSummary:
    failed = [item for item in ITEMS if results.get(item.key) == FAIL]
    fair = [item for item in ITEMS if results.get(item.key) == FAIR]
    passed_count = sum(1 for item in ITEMS if results.get(item.key) == PASS)
    unchecked_count = len(ITEMS) - passed_count - len(failed) - len(fair)
    return ChecklistSummary(
        passed_count=passed_count,
        failed=failed,
        fair=fair,
        red_flags=[item for item in failed if item.red_flag_if_failed],
        unchecked_count=unchecked_count,
    )
