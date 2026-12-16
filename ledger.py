"""Read and reconcile UTC usage snapshots. Never put per-session data in Git."""
import json
import os
import tempfile
import warnings
from collections import defaultdict
from datetime import datetime
from pathlib import Path

TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "cache_creation_input_tokens",
                "output_tokens")
COUNTERS = TOKEN_FIELDS + ("total_tokens", "conversations")
LABELS = ("source", "model", "hour_start", "device")
COLUMNS = LABELS + COUNTERS


def _key(row):
    return row["hour_start"], row["source"], row["model"], row["device"]


def _validated(records):
    """Fail closed on malformed rows, unexpected private fields or conflicting keys."""
    result = {}
    for line, row in enumerate(records, start=1):
        if not isinstance(row, dict) or row.keys() != set(COLUMNS):
            raise ValueError(f"Usage row {line} has missing or unexpected fields")
        if any(not isinstance(row[k], str) or not row[k].strip() or
               not row[k].isprintable() for k in LABELS):
            raise ValueError(f"Invalid usage label at row {line}")
        if any(type(row[k]) is not int or row[k] < 0 for k in COUNTERS):
            raise ValueError(f"Invalid counter at row {line}")
        if row["total_tokens"] < sum(row[k] for k in TOKEN_FIELDS):
            raise ValueError(f"Inconsistent total at row {line}")
        stamp = row["hour_start"]
        if len(stamp) != 24:
            raise ValueError(f"Expected UTC bucket at row {line}")
        time = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:00.000Z")
        if time.minute not in (0, 30):
            raise ValueError(f"Invalid bucket interval at row {line}")
        if row["source"] == "claude-code" and time.minute == 30:
            # A retired importer duplicated Claude usage into half-hour buckets.
            # Antigravity legitimately reports both :00 and :30.
            continue
        key = _key(row)
        if key in result and result[key] != row:
            raise ValueError(f"Conflicting snapshots for {key}")
        result[key] = row
    return [result[key] for key in sorted(result)]


def load_records(path: Path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return _validated(json.loads(line) for line in stream if line.strip())


def _groups(rows):
    groups = defaultdict(dict)
    for r in rows:
        groups[r["hour_start"], r["source"], r["device"]][r["model"]] = r
    return groups


def _covers(current, previous):
    return all(sum(r[k] for r in current) >= sum(r[k] for r in previous)
               for k in COUNTERS)


def merge_records(existing: list, incoming: list) -> list:
    """Merge scans, not increments. A local log may expire while its backup survives."""
    previous, scans = _groups(_validated(existing)), _groups(_validated(incoming))
    # A changed machine label on the same logs would double every historical hour.
    fingerprints = {}
    for (hour, source, device), models in previous.items():
        for model, row in models.items():
            sig = tuple(row[k] for k in COUNTERS)
            fingerprints[hour, source, model, sig] = device

    partial = 0
    for (hour, source, device), fresh in scans.items():
        key = hour, source, device
        old = previous[key]
        for model, row in fresh.items():
            sig = tuple(row[k] for k in COUNTERS)
            owner = fingerprints.get((hour, source, model, sig))
            if owner and owner != device and row["total_tokens"] and model not in old:
                raise ValueError(f"Duplicate {source} usage at {hour} on {owner!r} and "
                                 f"{device!r}. Check --device before syncing.")
            fingerprints[hour, source, model, sig] = device

        if source == "codex" and old:
            # Old versions assigned the entire hour to one configured model.
            # Replace all its labels together only if the scan covers the hour.
            # Appending individual new labels would count the same events twice.
            if _covers(fresh.values(), old.values()):
                previous[key] = fresh
            else:
                # A partial scan cannot prove a new label isn't a reclassification.
                # Keep the complete snapshot until the source logs are available.
                partial += 1
        else:
            for model, row in fresh.items():
                if model not in old or _covers([row], [old[model]]):
                    old[model] = row
                else:
                    partial += 1
    if partial:
        warnings.warn(f"Retained {partial} larger historical snapshots where local "
                      "logs were incomplete or counters decreased.", stacklevel=2)
    return sorted((r for group in previous.values() for r in group.values()), key=_key)


def write_records(path: Path, records: list) -> None:
    path = Path(path)
    rows = _validated(records)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=path.parent, delete=False)
    try:
        with handle:
            for row in rows:
                handle.write(json.dumps({k: row[k] for k in COLUMNS}, ensure_ascii=False) + "\n")
        os.replace(handle.name, path)
    finally:
        Path(handle.name).unlink(missing_ok=True)
