"""A stable label shared by the interactive checkout and the scheduler."""
import os
import platform
import re
import socket
import tempfile
import uuid
from pathlib import Path

DEVICE_FILE = Path.home() / ".config" / "token-tracker" / "device"


def validate_device(name: str) -> str:
    name = name.strip()
    if not re.fullmatch(r"[\w][\w. -]{0,63}", name):
        raise ValueError("Use a device label of 1–64 letters, digits, spaces, dots, _ or -.")
    return name


def get_device() -> str:
    """Read-only, including during previews. Persist the result only after sync."""
    try:
        return validate_device(DEVICE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass

    host = socket.gethostname().split(".")[0]
    # Keep already published IDs when upgrading these Windows installations.
    for legacy in ("Jerry-de-ROG", "XR4Empathy"):
        if host.casefold() == legacy.casefold():
            return legacy
    # Don't publish a new machine's hostname or merge unrelated MacBooks.
    prefix = {"Darwin": "mac", "Windows": "pc"}.get(platform.system(), "host")
    # A generic hostname like MacBook-Pro can belong to many physical devices.
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def set_device(name: str) -> str:
    name = validate_device(name)
    DEVICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=DEVICE_FILE.parent,
                                     delete=False) as tmp:
        tmp.write(name + "\n")
    try:
        os.replace(tmp.name, DEVICE_FILE)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return name


def display_name(key: str) -> str:
    """Short public labels. The original key stays intact for historical merges."""
    return {"Jerrys-MacBook-Pro-403.local": "MacBook Pro", "Jerry-de-ROG": "ROG"}.get(key, key)


def display_names(keys) -> dict:
    """Keep different IDs distinguishable even if a user chooses a legacy alias."""
    labels = {}
    used = set()
    for key in sorted(set(keys)):
        base = display_name(key)
        label = base
        index = 1
        while label in used:
            index += 1
            label = f"{base} ({index})"
        used.add(label)
        labels[key] = label
    return labels
