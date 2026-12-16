"""Stream local usage into hourly snapshots. Only collect_local includes project labels."""

import io
import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    from compression import zstd as _zstd  # Python 3.14+
except ImportError:
    try:
        import zstandard as _zstd
    except ImportError:
        _zstd = None

CLAUDE_DIR = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
CODEX_DIR = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"
TT_QUEUE = Path.home() / ".tokentracker" / "tracker" / "queue.jsonl"
UTC = timezone.utc
FIELDS = ("input_tokens", "cached_input_tokens", "cache_creation_input_tokens", "output_tokens")


def _count(value):
    try:
        return max(0, int(value or 0))
    except (ValueError, TypeError, OverflowError):
        return 0


def _text(value, default=""):
    return value.strip() if isinstance(value, str) and value.strip() else default


def _obj(value):
    return value if isinstance(value, dict) else {}


def _timestamp(value):
    try:
        dt = datetime.fromisoformat(_text(value).replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        return None


def _project(path, fallback):
    parts = [p for p in _text(path).replace("\\", "/").split("/") if p]
    return "/".join(parts[-2:]) or fallback


class _Buckets:
    def __init__(self, device, source, since, local):
        self.device = device
        self.source = source
        self.since = since.astimezone(UTC) if since else None
        self.local = local
        self.rows = {}

    def add(self, model, ts, project, parts, *, requests=1, total=0):
        total = max(total, sum(parts))
        if not total or (self.since and ts < self.since):
            return
        # The queue already contains distinct :00 and :30 intervals.
        if self.source != "antigravity":
            if self.local:
                ts = ts.astimezone()
            ts = ts.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
        hour = ts.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        key = (model, hour, project if self.local else None)
        row = self.rows.get(key)
        # Each queue entry replaces the previous snapshot for the same interval.
        if row is None or self.source == "antigravity":
            row = self.rows[key] = {
                "source": self.source, "model": model, "hour_start": hour, "device": self.device,
                **dict.fromkeys(FIELDS, 0), "total_tokens": 0, "conversations": 0,
            }
            if self.local:
                row["project"] = project
        for field, n in zip(FIELDS, parts):
            row[field] += n
        row["total_tokens"] += total
        row["conversations"] += requests


@contextmanager
def _open(path):
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            yield stream
    elif _zstd is not None:
        with _zstd.open(path, "rb") as stream:
            # compression.zstd (3.14+) hands back a buffered ZstdFile, but the
            # zstandard package hands back a raw reader that implements
            # readinto() and not readline(): iterating it raises
            # io.UnsupportedOperation, a subclass of OSError, so _entries
            # counted every compressed rollout as unreadable (250 of 255 files
            # on Windows/Python 3.10). Wrap only the raw variant.
            yield stream if isinstance(stream, io.BufferedIOBase) else io.BufferedReader(stream)
    else:
        # Older Python installations can use a local zstd executable, without
        # installing packages in system Python or unpacking sessions to disk.
        with subprocess.Popen(["zstd", "-qdc", "--", str(path)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            with proc.stdout as stream:
                yield stream
            if proc.wait():
                raise OSError("zstd decompression failed")


def _entries(files, markers):
    unreadable = 0
    missing_zstd = 0
    compressed_supported = _zstd is not None or shutil.which("zstd")
    errors = (OSError, EOFError) + ((_zstd.ZstdError,) if _zstd else ())
    for path in files:
        if path.suffix == ".zst" and not compressed_supported:
            missing_zstd += 1
            continue
        try:
            with _open(path) as stream:
                for line in stream:
                    # Most of each rollout is non-usage data, including large
                    # media attachments. Skip decoding unrelated lines.
                    if not any(marker in line for marker in markers):
                        continue
                    try:
                        entry = json.loads(line)
                    except (ValueError, RecursionError):
                        continue  # incomplete last line while a session is active
                    if isinstance(entry, dict):
                        yield path, entry
        except errors:
            unreadable += 1
    if unreadable:
        print(f"Warning: {unreadable} unreadable usage file(s).", file=sys.stderr)
    if missing_zstd:
        print(f"Warning: skipped {missing_zstd} compressed Codex files. "
              "Use Python 3.14+, install zstandard or add zstd to PATH.", file=sys.stderr)


def parse_claude_sessions(device, *, since=None, local=False) -> list[dict]:
    buckets = _Buckets(device, "claude-code", since, local)
    messages = {}
    for path, entry in _entries(sorted(CLAUDE_DIR.rglob("*.jsonl")), (b'"usage"',)):
        msg = _obj(entry.get("message"))
        usage = _obj(msg.get("usage"))
        model = _text(msg.get("model"), "unknown")
        if msg.get("role") != "assistant" or model.startswith("<") or not usage:
            continue
        parts = tuple(_count(usage.get(k)) for k in (
            "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"
        ))
        ts = _timestamp(entry.get("timestamp"))
        if ts is None or not any(parts):
            continue
        project = _project(entry.get("cwd"), path.relative_to(CLAUDE_DIR).parts[0]) if local else ""
        msg_id = _text(msg.get("id")) or _text(entry.get("uuid"))
        if not msg_id:
            buckets.add(model, ts, project, parts)
            continue
        # A streamed response can occur repeatedly, in more than one file.
        # Retain its most complete usage snapshot under its original timestamp.
        previous = messages.get(msg_id)
        if previous is None:
            messages[msg_id] = (model, ts, project, parts)
        else:
            if sum(previous[3]) >= sum(parts):
                model, parts = previous[0], previous[3]
            messages[msg_id] = (model, min(previous[1], ts), previous[2], parts)
    for message in messages.values():
        buckets.add(*message)
    return list(buckets.rows.values())


def _codex_parts(usage):
    # Cached and cache-write inputs are part of input_tokens. Reasoning is
    # included in output_tokens. Older rollouts may report only total_tokens.
    input_total = _count(usage.get("input_tokens"))
    cached = _count(usage.get("cached_input_tokens"))
    written = _count(usage.get("cache_write_input_tokens"))
    output = _count(usage.get("output_tokens"))
    parts = (max(0, input_total - cached - written), cached, written, output)
    return parts if any(parts) else (_count(usage.get("total_tokens")), 0, 0, 0)


def parse_codex_sessions(device, *, since=None, local=False) -> list[dict]:
    buckets = _Buckets(device, "codex", since, local)
    files = (path for folder in (CODEX_DIR, CODEX_DIR.parent / "archived_sessions")
             for pattern in ("*.jsonl", "*.jsonl.zst") for path in folder.rglob(pattern))
    # Sort by rollout filename, never the archive directory name. Original
    # events must win over their re-timestamped replays, even outside 'since'.
    files = sorted(files, key=lambda path: path.name.removesuffix(".zst"))
    markers = (b'"token_count"', b'"turn_context"', b'"thread_settings_applied"', b'"session_meta"')
    seen = set()
    families = {}
    current_file = None
    pending = []

    def flush(label):
        for event in pending:
            buckets.add(label, *event)
        pending.clear()

    for path, entry in _entries(files, markers):
        if path != current_file:
            flush("codex-openai")
            current_file = path
            family = path.name.split(".jsonl")[0]
            project = "Codex Workspace"
            model = None
        payload = _obj(entry.get("payload"))
        kind = entry.get("type")
        if kind == "session_meta":
            sid = _text(payload.get("id")) or _text(payload.get("session_id"), family)
            parent = _text(payload.get("forked_from_id"))
            family = families.get(parent, parent) if parent else sid
            families[sid] = family
            if local:
                project = _project(payload.get("cwd"), project)
        label = None
        if kind in ("turn_context", "session_meta"):
            label = _text(payload.get("model"))
        elif payload.get("type") == "thread_settings_applied":
            label = _text(_obj(payload.get("thread_settings")).get("model"))
        if label:
            model = label
            flush(model)
        if kind != "event_msg" or payload.get("type") != "token_count":
            continue
        info = _obj(payload.get("info"))
        parts = _codex_parts(_obj(info.get("last_token_usage")))
        ts = _timestamp(entry.get("timestamp"))
        if ts is None or not any(parts):
            continue

        # Fork/resume copies can have different timestamps. Match their
        # cumulative and per-turn counters, scoped to the original thread.
        # Without a cumulative counter keep equal-sized independent turns.
        cumulative = _count(_obj(info.get("total_token_usage")).get("total_tokens"))
        key = (family, cumulative or ts, parts)
        if key in seen:
            continue
        seen.add(key)
        if model:
            buckets.add(model, ts, project, parts)
        else:
            pending.append((ts, project, parts))
    # A changing config.toml must never relabel old unlabeled sessions.
    flush("codex-openai")
    return list(buckets.rows.values())


def parse_antigravity_sessions(device, *, refresh=False, since=None, local=False) -> list[dict]:
    buckets = _Buckets(device, "antigravity", since, local)
    if refresh:
        command = shutil.which("tokentracker-cli")
        if command:
            try:
                subprocess.run([command, "sync", "--auto"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30, check=True)
            except (OSError, subprocess.SubprocessError):
                print("Warning: TokenTracker refresh failed. Reading existing queue.", file=sys.stderr)
        else:
            print("Warning: tokentracker-cli unavailable. Reading existing queue.", file=sys.stderr)

    if TT_QUEUE.exists():
        for _, entry in _entries([TT_QUEUE], (b'"antigravity"',)):
            if entry.get("source") != "antigravity":
                continue
            ts = _timestamp(entry.get("hour_start"))
            if ts is None or ts.minute not in (0, 30) or ts.second or ts.microsecond:
                continue
            parts = tuple(_count(entry.get(k)) for k in FIELDS)
            buckets.add(_text(entry.get("model"), "unknown"), ts, "Antigravity Workspace", parts,
                        requests=_count(entry.get("conversation_count", entry.get("conversations"))),
                        total=_count(entry.get("total_tokens")))
    return list(buckets.rows.values())


def collect(device: str, *, refresh: bool = False, since=None) -> list[dict]:
    """Return publishable snapshots. No paths, session IDs or project names."""
    return (parse_claude_sessions(device, since=since)
            + parse_codex_sessions(device, since=since)
            + parse_antigravity_sessions(device, refresh=refresh, since=since))


def collect_local(device: str, *, since=None) -> list[dict]:
    """Return project-level aggregates for local display only."""
    return (parse_claude_sessions(device, since=since, local=True)
            + parse_codex_sessions(device, since=since, local=True)
            + parse_antigravity_sessions(device, since=since, local=True))
