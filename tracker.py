#!/usr/bin/env python3
"""Token usage tracker for Claude Code and other AI coding tools."""

import io
import json
import os
import sys
import argparse
import socket
import subprocess
import platform
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

# 与 sync.py 一致：Codex 的 rollout 多为 .jsonl.zst，缺 zstandard 时降级跳过而非崩溃。
try:
    import zstandard as _zstd
except ImportError:
    _zstd = None

def _canonical_device() -> str:
    """与 sync.py 保持一致：macOS 优先用 scutil LocalHostName（跨网络稳定）。"""
    if platform.system() == "Darwin":
        try:
            name = subprocess.check_output(
                ["scutil", "--get", "LocalHostName"],
                stderr=subprocess.DEVNULL, timeout=2,
            ).decode().strip()
            if name:
                return name + ".local"
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            pass
    h = socket.gethostname()
    if "MacBook" in h or h.startswith("Mac.") or h == "Mac":
        return "Jerrys-MacBook-Pro-403.local"
    if platform.system() == "Darwin":
        return "Jerrys-MacBook-Pro-403.local"
    return h


DEVICE = _canonical_device()

# ── Pricing (USD per 1M tokens) ─────────────────────────────────────────────
# 价格核对日期：2026-12-15。来源见各分组注释。cache_write 为 5 分钟 TTL 档，
# cache_read 为缓存命中价。三个脚本的这张表必须保持一致。
# ── Pricing (USD per 1M tokens) ─────────────────────────────────────────────
# 价格核对日期：2026-12-15。来源见各分组注释。cache_write 为 5 分钟 TTL 档，
# cache_read 为缓存命中价。三个脚本的这张表必须保持一致。
PRICING = {
    # ── Anthropic（platform.claude.com/docs/en/about-claude/pricing，2026-12-15 查）
    "claude-fable-5-2":          {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.2},
    "claude-fable-5-1":          {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 0.25},
    "claude-fable-5":            {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 1.00},
    "claude-opus-5-5":           {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.2},
    "claude-opus-5":             {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-8":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-7":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-6":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-5":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-sonnet-5-5":         {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "claude-sonnet-5":           {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.2},
    "claude-sonnet-4-6":         {"input": 3.00, "output": 15.00, "cache_write": 3.75, "cache_read": 0.3},
    "claude-sonnet-4-5":         {"input": 3.00, "output": 15.00, "cache_write": 3.75, "cache_read": 0.3},
    "claude-haiku-5-5":          {"input": 0.5, "output": 2.5, "cache_write": 0.625, "cache_read": 0.05},
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.1},
    "claude-haiku-4-5":          {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.1},
    # ── OpenAI（developers.openai.com/api/docs/pricing，Standard 短上下文）
    "gpt-6.3-astra":             {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.4},
    "gpt-6.2-astra":             {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.4},
    "gpt-6.2-sol":               {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-6.1-sol":               {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-6.1-terra":             {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.05},
    "gpt-6-astra":               {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 1.00},
    "gpt-6-sol":                 {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.2},
    "gpt-6-luna":                {"input": 0.1, "output": 0.5, "cache_write": 0.125, "cache_read": 0.01},
    "gpt-5.6-sol":               {"input": 5.00, "output": 30.00, "cache_write": 6.25, "cache_read": 0.5},
    "gpt-5.6-terra":             {"input": 2.00, "output": 12.00, "cache_write": 2.5, "cache_read": 0.2},
    "gpt-5.6-luna":              {"input": 0.2, "output": 1.2, "cache_write": 0.25, "cache_read": 0.02},
    "gpt-5.5":                   {"input": 5.00, "output": 30.00, "cache_write": 0.00, "cache_read": 0.5},
    "gpt-5.4":                   {"input": 2.5, "output": 15.00, "cache_write": 0.00, "cache_read": 0.25},
    "gpt-5.4-mini":              {"input": 0.75, "output": 4.5, "cache_write": 0.00, "cache_read": 0.075},
    "gpt-5.4-nano":              {"input": 0.2, "output": 1.25, "cache_write": 0.00, "cache_read": 0.02},
    "gpt-5.2":                   {"input": 1.75, "output": 14.00, "cache_write": 0.00, "cache_read": 0.175},
    "gpt-5.1":                   {"input": 1.25, "output": 10.00, "cache_write": 0.00, "cache_read": 0.125},
    "codex-auto-review":         {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-4.1":                   {"input": 2.00, "output": 8.00, "cache_write": 0.00, "cache_read": 0.5},
    "gpt-4.1-mini":              {"input": 0.4, "output": 1.6, "cache_write": 0.00, "cache_read": 0.1},
    "gpt-4o":                    {"input": 2.5, "output": 10.00, "cache_write": 0.00, "cache_read": 1.25},
    "gpt-4o-mini":               {"input": 0.15, "output": 0.6, "cache_write": 0.00, "cache_read": 0.075},
    "o3":                        {"input": 10.00, "output": 40.00, "cache_write": 0.00, "cache_read": 2.5},
    "o4-mini":                   {"input": 1.1, "output": 4.4, "cache_write": 0.00, "cache_read": 0.275},
    # ── Gemini（aistudio.google.com/docs/pricing，Paid/Standard）
    "gemini-4-carbon":           {"input": 4.00, "output": 20.00, "cache_write": 0.00, "cache_read": 0.2},
    "gemini-4-neon":             {"input": 3.00, "output": 15.00, "cache_write": 0.00, "cache_read": 0.15},
    "gemini-4-hydrogen":         {"input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.075},
    "gemini-4-argon":            {"input": 4.00, "output": 20.00, "cache_write": 0.00, "cache_read": 0.2},
    "gemini-3.8-flash":          [
        {"from": "2026-01-01", "input": 0.75, "output": 3.75, "cache_write": 0.00, "cache_read": 0.075},
        {"from": "2027-01-01", "input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.15},
    ],
    "gemini-3.6-flash":          [
        {"from": "2026-01-01", "input": 0.75, "output": 3.75, "cache_write": 0.00, "cache_read": 0.075},
        {"from": "2027-01-01", "input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.15},
    ],
    "gemini-3.5-flash":          {"input": 1.5, "output": 9.00, "cache_write": 0.375, "cache_read": 0.15},
    "gemini-3.1-pro":            {"input": 2.00, "output": 12.00, "cache_write": 0.5, "cache_read": 0.2},
    "gemini-2.5-pro":            {"input": 1.25, "output": 10.00, "cache_write": 0.3125, "cache_read": 0.125},
    "gemini-2.5-flash":          {"input": 0.3, "output": 2.5, "cache_write": 0.075, "cache_read": 0.03},
    "gemini-2.0-pro":            {"input": 1.25, "output": 5.00, "cache_write": 0.3125, "cache_read": 0.125},
    "gemini-2.0-flash":          {"input": 0.075, "output": 0.3, "cache_write": 0.01875, "cache_read": 0.01875},
}

import re as _re

def _normalize_model(model: str) -> str:
    """Normalize model name: replace dots between digits only when they appear
    at the end of the string (version suffix), e.g. claude-opus-4.6 → claude-opus-4-6.
    Leaves OpenAI/Gemini dots like gpt-5.5 and gemini-3.5-flash untouched.
    """
    if not model.startswith("claude-"):
        return model
    return _re.sub(r'(?<=\d)\.(?=\d+$)', '-', model)


def _price_row(model: str, when=None) -> dict:
    """Resolve the price dict for `model` effective at `when`.

    PRICING[model] is either a flat dict (one price for all time) or a list of
    effective-dated tiers [{"from": "YYYY-MM-DD", ...}, ...]. For a list we pick
    the tier whose `from` is the latest date <= `when`. `when` accepts a datetime,
    an ISO string (e.g. hour_start), or None (→ latest/current price).
    """
    model = _normalize_model(model)
    entry = PRICING.get(model)
    if entry is None:
        for key, val in PRICING.items():
            if model.startswith(key) or key.startswith(model.split("-20")[0]):
                entry = val
                break
    if entry is None:
        return {}
    if isinstance(entry, dict):
        return entry
    # effective-dated tiers
    if when is None:
        day = "9999-12-31"
    elif isinstance(when, str):
        day = when[:10]
    else:  # datetime / date
        day = when.strftime("%Y-%m-%d")
    tiers = sorted(entry, key=lambda t: t.get("from", ""))
    chosen = tiers[0]
    for t in tiers:
        if t.get("from", "") <= day:
            chosen = t
        else:
            break
    return chosen


def get_price(model: str, kind: str, when=None) -> float:
    """Return price per 1M tokens for a model+kind at `when`, falling back to family match."""
    return _price_row(model, when).get(kind, 0.0)


# ── Data structures ───────────────────────────────────────────────────────────
@dataclass
class UsageRecord:
    timestamp: datetime
    project: str
    session_id: str
    model: str
    device: str = "unknown"
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def cost(self) -> float:
        m = 1_000_000
        return (
            self.input_tokens      * get_price(self.model, "input",       self.timestamp) / m +
            self.output_tokens     * get_price(self.model, "output",      self.timestamp) / m +
            self.cache_write_tokens * get_price(self.model, "cache_write", self.timestamp) / m +
            self.cache_read_tokens  * get_price(self.model, "cache_read",  self.timestamp) / m
        )

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_write_tokens + self.cache_read_tokens


@dataclass
class AggRow:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost: float = 0.0
    requests: int = 0

    def add(self, rec: UsageRecord):
        self.input_tokens      += rec.input_tokens
        self.output_tokens     += rec.output_tokens
        self.cache_write_tokens += rec.cache_write_tokens
        self.cache_read_tokens  += rec.cache_read_tokens
        self.cost              += rec.cost
        self.requests          += 1

    @property
    def total_tokens(self):
        return self.input_tokens + self.output_tokens + self.cache_write_tokens + self.cache_read_tokens


# ── Claude Code parser ────────────────────────────────────────────────────────
CLAUDE_DIR = Path.home() / ".claude" / "projects"
CODEX_DIR = Path.home() / ".codex" / "sessions"
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"

def project_slug_to_name(slug: str) -> str:
    """Convert -Users-foo-bar-project to ~/bar/project."""
    path = slug.replace("-", "/").lstrip("/")
    home = str(Path.home()).lstrip("/")
    if path.startswith(home):
        path = "~" + path[len(home):]
    # Keep only last 2 components for readability
    parts = path.split("/")
    return "/".join(parts[-2:]) if len(parts) > 2 else path

def path_to_project_name(path_str: str) -> str:
    if not path_str:
        return "Codex Workspace"
    path = path_str
    home = str(Path.home())
    if path.startswith(home):
        path = "~" + path[len(home):]
    parts = [p for p in path.split("/") if p]
    return "/".join(parts[-2:]) if len(parts) > 2 else path

def _int_token(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0

def _codex_default_model() -> str:
    if not CODEX_CONFIG.exists():
        return "codex-openai"
    try:
        with open(CODEX_CONFIG, encoding="utf-8") as f:
            for line in f:
                m = _re.match(r'^\s*model\s*=\s*["\']([^"\']+)["\']', line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return "codex-openai"

def _codex_usage_parts(usage: dict) -> Optional[tuple[int, int, int, int]]:
    input_total = _int_token(usage.get("input_tokens"))
    cached = _int_token(usage.get("cached_input_tokens"))
    output = _int_token(usage.get("output_tokens"))
    total = _int_token(usage.get("total_tokens"))

    if input_total or cached or output:
        uncached_input = max(input_total - cached, 0)
        return uncached_input, cached, 0, output

    # Older/imported Codex records can expose only total_tokens. Preserve the
    # total in the schema even though the input/output split is unavailable.
    if total:
        return total, 0, 0, 0

    return None

TT_QUEUE   = Path.home() / ".tokentracker" / "tracker" / "queue.jsonl"

def parse_antigravity_sessions(since: Optional[datetime] = None) -> list[UsageRecord]:
    records: list[UsageRecord] = []
    if not TT_QUEUE.exists():
        return records

    try:
        with open(TT_QUEUE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if rec.get("source") != "antigravity":
                    continue

                # Parse timestamp from hour_start
                hour_start = rec.get("hour_start")
                if not hour_start:
                    continue
                try:
                    ts = datetime.fromisoformat(hour_start.replace("Z", "+00:00"))
                except ValueError:
                    ts = datetime.now(timezone.utc)

                if since and ts < since:
                    continue

                # Check for zero tokens
                if (rec.get("input_tokens", 0) == 0
                        and rec.get("cached_input_tokens", 0) == 0
                        and rec.get("cache_creation_input_tokens", 0) == 0
                        and rec.get("output_tokens", 0) == 0):
                    continue

                urec = UsageRecord(
                    timestamp=ts,
                    project="Antigravity Workspace",
                    session_id="hourly-bucket",
                    model=rec.get("model", "unknown"),
                    device=rec.get("device", DEVICE),
                    input_tokens=rec.get("input_tokens", 0),
                    output_tokens=rec.get("output_tokens", 0),
                    cache_write_tokens=rec.get("cache_creation_input_tokens", 0),
                    cache_read_tokens=rec.get("cached_input_tokens", 0),
                )
                records.append(urec)
    except Exception as e:
        print(f"  解析 TokenTracker 队列时出错: {e}")

    return records


def parse_claude_sessions(since: Optional[datetime] = None) -> list[UsageRecord]:
    records: list[UsageRecord] = []
    if not CLAUDE_DIR.exists():
        return records

    seen_msg_ids: set = set()  # 按 message.id 去重

    for project_dir in CLAUDE_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        project_name = project_slug_to_name(project_dir.name)
        for jsonl_file in project_dir.glob("*.jsonl"):
            session_id = jsonl_file.stem
            try:
                with open(jsonl_file, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            entry = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        msg = entry.get("message", {})
                        if msg.get("role") != "assistant":
                            continue
                        usage = msg.get("usage")
                        if not usage:
                            continue
                        model = msg.get("model", "unknown")
                        # 跳过无实际 token 的合成条目
                        if not model or model.startswith("<") or (
                            usage.get("input_tokens", 0) == 0
                            and usage.get("output_tokens", 0) == 0
                            and usage.get("cache_creation_input_tokens", 0) == 0
                            and usage.get("cache_read_input_tokens", 0) == 0
                        ):
                            continue

                        # 同一条消息可能在 JSONL 里出现多次，只取第一次
                        msg_id = msg.get("id")
                        if msg_id and msg_id in seen_msg_ids:
                            continue
                        if msg_id:
                            seen_msg_ids.add(msg_id)

                        ts_str = entry.get("timestamp")
                        if ts_str:
                            try:
                                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                            except ValueError:
                                ts = datetime.now(timezone.utc)
                        else:
                            ts = datetime.now(timezone.utc)

                        if since and ts < since:
                            continue

                        rec = UsageRecord(
                            timestamp=ts,
                            project=project_name,
                            session_id=session_id,
                            model=model,
                            device=DEVICE,
                            input_tokens=usage.get("input_tokens", 0),
                            output_tokens=usage.get("output_tokens", 0),
                            cache_write_tokens=usage.get("cache_creation_input_tokens", 0),
                            cache_read_tokens=usage.get("cache_read_input_tokens", 0),
                        )
                        records.append(rec)
            except (OSError, PermissionError):
                continue

    return records


def _codex_session_files() -> list:
    """所有 Codex 会话文件（含 .jsonl.zst 与 archived_sessions/）。详见 sync.py 同名函数。"""
    files: list = []
    for d in (CODEX_DIR, CODEX_DIR.parent / "archived_sessions"):
        if d.exists():
            files.extend(d.rglob("*.jsonl"))
            files.extend(d.rglob("*.jsonl.zst"))
    return sorted(files, key=lambda f: str(f)[:-4] if str(f).endswith(".zst") else str(f))


def _codex_open(path: Path):
    """按文本行打开会话文件，.zst 透明解压；缺 zstandard 时返回 None。"""
    if path.name.endswith(".zst"):
        if _zstd is None:
            return None
        fh = open(path, "rb")
        try:
            return io.TextIOWrapper(
                _zstd.ZstdDecompressor().stream_reader(fh),
                encoding="utf-8", errors="replace",
            )
        except Exception:
            fh.close()
            raise
    return open(path, encoding="utf-8", errors="replace")


def _codex_entry_model(entry: dict):
    """单条事件里的模型名。Codex 不在 session_meta 记模型，而是写在 turn_context 与
    thread_settings_applied 上，且 /model 切换后会再写一条。详见 sync.py 同名函数。"""
    payload = entry.get("payload") or {}
    if entry.get("type") == "turn_context":
        m = payload.get("model")
        if isinstance(m, str) and m:
            return m
    if payload.get("type") == "thread_settings_applied":
        m = (payload.get("thread_settings") or {}).get("model")
        if isinstance(m, str) and m:
            return m
    return None


def parse_codex_sessions(since: Optional[datetime] = None) -> list[UsageRecord]:
    records: list[UsageRecord] = []
    if not CODEX_DIR.exists():
        return records

    fallback_model = _codex_default_model()
    seen_events: set[tuple[str, str, int, int]] = set()
    skipped_compressed = 0

    for session_file in _codex_session_files():
        name = session_file.name
        if name.endswith(".jsonl.zst"):
            session_id = name[:-len(".jsonl.zst")]
        elif name.endswith(".jsonl"):
            session_id = name[:-len(".jsonl")]
        else:
            session_id = session_file.stem
        project_name = "Codex Workspace"
        model = None
        pending: list = []          # model 事件之前的 token_count，待回填

        def emit(mdl, ts, parts):
            input_tokens, cache_read_tokens, cache_write_tokens, output_tokens = parts
            records.append(UsageRecord(
                timestamp=ts,
                project=project_name,
                session_id=session_id,
                model=mdl,
                device=DEVICE,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_write_tokens=cache_write_tokens,
                cache_read_tokens=cache_read_tokens,
            ))

        try:
            stream = _codex_open(session_file)
        except (OSError, PermissionError):
            continue
        if stream is None:
            skipped_compressed += 1
            continue

        try:
            with stream as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if entry.get("type") == "session_meta":
                        payload = entry.get("payload", {}) or {}
                        session_id = payload.get("id") or session_id
                        project_name = path_to_project_name(payload.get("cwd", ""))
                        continue

                    found = _codex_entry_model(entry)
                    if found:
                        model = found
                        for ts, parts in pending:
                            emit(model, ts, parts)
                        pending = []
                        continue

                    payload = entry.get("payload", {}) or {}
                    if entry.get("type") != "event_msg" or payload.get("type") != "token_count":
                        continue

                    # Codex 有时会写 "info": null（只带 rate_limits 的事件）。
                    # payload.get("info", {}) 的默认值仅在键缺失时生效，值为 null 仍会拿到 None。
                    info = payload.get("info") or {}
                    usage = info.get("last_token_usage") or {}
                    parts = _codex_usage_parts(usage)
                    if not parts:
                        continue

                    ts_str = entry.get("timestamp")
                    if ts_str:
                        try:
                            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        except ValueError:
                            ts = datetime.now(timezone.utc)
                    else:
                        ts = datetime.now(timezone.utc)

                    if since and ts < since:
                        continue

                    event_key = (
                        session_id,
                        ts.isoformat(),
                        _int_token(usage.get("total_tokens")),
                        _int_token((info.get("total_token_usage") or {}).get("total_tokens")),
                    )
                    if event_key in seen_events:
                        continue
                    seen_events.add(event_key)

                    if model is None:
                        pending.append((ts, parts))
                    else:
                        emit(model, ts, parts)
        except (OSError, PermissionError):
            continue
        except Exception as exc:
            print(f"  跳过无法读取的会话文件 {name}: {exc}", file=sys.stderr)
            continue

        for ts, parts in pending:
            emit(fallback_model, ts, parts)

    if skipped_compressed:
        print(f"  ⚠️  跳过 {skipped_compressed} 个压缩会话文件（pip install zstandard）", file=sys.stderr)

    return records


# ── Display helpers ───────────────────────────────────────────────────────────
try:
    from rich.console import Console
    from rich.table import Table
    from rich import box
    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False

def fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)

def fmt_cost(c: float) -> str:
    if c < 0.01:
        return f"${c:.4f}"
    return f"${c:.2f}"

def print_table_plain(title: str, headers: list[str], rows: list[list]):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")
    widths = [max(len(str(r[i])) for r in ([headers] + rows)) for i in range(len(headers))]
    fmt = "  " + "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("  " + "  ".join("─" * w for w in widths))
    for row in rows:
        print(fmt.format(*[str(x) for x in row]))

def print_table(title: str, headers: list[str], rows: list[list]):
    if not HAS_RICH:
        print_table_plain(title, headers, rows)
        return
    t = Table(title=title, box=box.SIMPLE_HEAD, show_edge=False)
    right_cols = {"Input", "Output", "CacheW", "CacheR", "Total", "Requests", "Cost"}
    for h in headers:
        t.add_column(h, justify="right" if h in right_cols else "left")
    for row in rows:
        t.add_row(*[str(x) for x in row])
    console.print(t)


# ── Views ─────────────────────────────────────────────────────────────────────
def view_daily(records: list[UsageRecord], days: int):
    agg: dict[str, AggRow] = defaultdict(AggRow)
    for r in records:
        day = r.timestamp.astimezone().strftime("%Y-%m-%d")
        agg[day].add(r)

    rows = []
    for day in sorted(agg.keys(), reverse=True)[:days]:
        a = agg[day]
        rows.append([day, fmt_tokens(a.input_tokens), fmt_tokens(a.output_tokens),
                     fmt_tokens(a.cache_write_tokens), fmt_tokens(a.cache_read_tokens),
                     fmt_tokens(a.total_tokens), a.requests, fmt_cost(a.cost)])

    print_table("Daily Usage", ["Date", "Input", "Output", "CacheW", "CacheR", "Total", "Requests", "Cost"], rows)


def view_projects(records: list[UsageRecord]):
    agg: dict[str, AggRow] = defaultdict(AggRow)
    for r in records:
        agg[r.project].add(r)

    rows = sorted(agg.items(), key=lambda x: x[1].cost, reverse=True)
    table_rows = [[p, fmt_tokens(a.input_tokens), fmt_tokens(a.output_tokens),
                   fmt_tokens(a.cache_write_tokens), fmt_tokens(a.cache_read_tokens),
                   fmt_tokens(a.total_tokens), a.requests, fmt_cost(a.cost)]
                  for p, a in rows]
    print_table("By Project", ["Project", "Input", "Output", "CacheW", "CacheR", "Total", "Requests", "Cost"], table_rows)


def view_models(records: list[UsageRecord]):
    agg: dict[str, AggRow] = defaultdict(AggRow)
    for r in records:
        agg[r.model].add(r)

    rows = sorted(agg.items(), key=lambda x: x[1].cost, reverse=True)
    table_rows = [[m, fmt_tokens(a.input_tokens), fmt_tokens(a.output_tokens),
                   fmt_tokens(a.cache_write_tokens), fmt_tokens(a.cache_read_tokens),
                   fmt_tokens(a.total_tokens), a.requests, fmt_cost(a.cost)]
                  for m, a in rows]
    print_table("By Model", ["Model", "Input", "Output", "CacheW", "CacheR", "Total", "Requests", "Cost"], table_rows)


def view_devices(records: list[UsageRecord]):
    agg: dict[str, AggRow] = defaultdict(AggRow)
    for r in records:
        agg[r.device].add(r)

    rows = sorted(agg.items(), key=lambda x: x[1].cost, reverse=True)
    table_rows = [[d, fmt_tokens(a.input_tokens), fmt_tokens(a.output_tokens),
                   fmt_tokens(a.cache_write_tokens), fmt_tokens(a.cache_read_tokens),
                   fmt_tokens(a.total_tokens), a.requests, fmt_cost(a.cost)]
                  for d, a in rows]
    print_table("By Device", ["Device", "Input", "Output", "CacheW", "CacheR", "Total", "Requests", "Cost"], table_rows)


def view_summary(records: list[UsageRecord]):
    total = AggRow()
    for r in records:
        total.add(r)

    print(f"\n  Total requests  : {total.requests:,}")
    print(f"  Input tokens    : {fmt_tokens(total.input_tokens)}")
    print(f"  Output tokens   : {fmt_tokens(total.output_tokens)}")
    print(f"  Cache write     : {fmt_tokens(total.cache_write_tokens)}")
    print(f"  Cache read      : {fmt_tokens(total.cache_read_tokens)}")
    print(f"  Total tokens    : {fmt_tokens(total.total_tokens)}")
    print(f"  Estimated cost  : {fmt_cost(total.cost)}")
    print()


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Track token usage across AI coding tools",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python tracker.py                  # Last 7 days summary
  python tracker.py --days 30        # Last 30 days
  python tracker.py --today          # Today only
  python tracker.py --all            # All time
  python tracker.py --projects       # Break down by project
  python tracker.py --models         # Break down by model
  python tracker.py --projects --models --days 30
        """,
    )
    parser.add_argument("--days",     type=int, default=7,  help="Show last N days (default: 7)")
    parser.add_argument("--today",    action="store_true",  help="Today only")
    parser.add_argument("--all",      action="store_true",  help="All time (ignores --days)")
    parser.add_argument("--projects", action="store_true",  help="Show breakdown by project")
    parser.add_argument("--models",   action="store_true",  help="Show breakdown by model")
    parser.add_argument("--devices",  action="store_true",  help="Show breakdown by device")
    args = parser.parse_args()

    # Determine time window
    now = datetime.now(timezone.utc)
    if args.all:
        since = None
        window_label = "all time"
    elif args.today:
        local_today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        since = local_today.astimezone(timezone.utc)
        window_label = "today"
    else:
        since = now - timedelta(days=args.days)
        window_label = f"last {args.days} days"

    print(f"\n  AI Token Tracker — {window_label}")
    print(f"  Source: Claude Code ({CLAUDE_DIR}), Codex ({CODEX_DIR}), Antigravity ({TT_QUEUE if TT_QUEUE.exists() else 'not found'})")

    records = parse_claude_sessions(since=since)
    records.extend(parse_codex_sessions(since=since))
    antigravity_records = parse_antigravity_sessions(since=since)
    records.extend(antigravity_records)

    if not records:
        print("\n  No usage data found for this period.\n")
        return

    view_summary(records)
    view_daily(records, days=9999 if args.all else (1 if args.today else args.days))

    if args.projects:
        view_projects(records)

    if args.models:
        view_models(records)

    if args.devices:
        view_devices(records)

    if not args.projects and not args.models and not args.devices:
        # Always show models in default view as a bonus
        view_models(records)


if __name__ == "__main__":
    main()
